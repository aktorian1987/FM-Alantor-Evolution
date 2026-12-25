"""FMAE-CA-03 — Persistent CareerCAState Store & Coordinated Desktop Preview/Apply Service.

Provides:
- `CAStateStore`: atomic per-career JSON persistence under FMAE app data dir (portable-safe,
  corrupt/missing/legacy-safe, career-isolated).
- `CoordinatedPreviewBundle`: wraps `V2PreviewBundle` with CA evaluation, CA/PA coordination,
  11-metric CA summary, and settings fingerprint for stale-preview detection.
- `run_coordinated_preview`: supports PA_ONLY, CA_ONLY, and CA_AND_PA on Live FM27 or offline saves.
- `build_write_targets_from_bundle`: produces `CAWriteTarget` list respecting user exclusions.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import statistics
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path
from typing import Callable

from fmde.ca_config import CAConfig, CAFrequency, CAIntensity
from fmde.ca_engine import CABatchResult, CAPlayerInput, PlayerCAEvaluation
from fmde.ca_state import CareerCAState
from fmde.ca_writer import CAWriteTarget
from fmde.coordinator import (
    CoordinatedBatchResult,
    CoordinatedPlayerResult,
    ExecutionMode,
    PAProposal,
    coordinate_ca_pa,
)
from fmde.live_provider import LiveGameDataProvider
from fmde.save_reader import LoadedSaveData
from fmde.v2.config import FMDEV2Config
from fmde.v2.packages import DevelopmentPackage
from fmde.v2.service import FMDEV2Service, V2PreviewBundle


def _safe_filename(career_id: str) -> str:
    cleaned = re.sub(r"[^A-Za-z0-9_.-]+", "_", career_id.strip())
    return (cleaned or "default_career")[:96]


class CAStateStore:
    """Atomic, per-career persistent JSON store for `CareerCAState`."""

    def __init__(self, state_dir: str | Path) -> None:
        self.state_dir = Path(state_dir)
        self.state_dir.mkdir(parents=True, exist_ok=True)
        self.last_load_warning: str | None = None

    def path_for_career(self, career_id: str) -> Path:
        return self.state_dir / f"{_safe_filename(career_id)}.json"

    def load(self, career_id: str) -> CareerCAState:
        """Load career state safely. Corrupt, missing, or legacy files fall back to clean state."""
        self.last_load_warning = None
        p = self.path_for_career(career_id)
        if not p.is_file():
            return CareerCAState(career_id=career_id)
        try:
            raw = json.loads(p.read_text(encoding="utf-8"))
            if not isinstance(raw, dict):
                raise ValueError("State JSON root must be an object")
            st = CareerCAState.from_dict(raw)
            if not st.career_id:
                st.career_id = career_id
            return st
        except Exception as exc:
            self.last_load_warning = f"Corrupt/unreadable CA state for {career_id}; reset safely ({exc})"
            return CareerCAState(career_id=career_id)

    def save(self, state: CareerCAState) -> Path:
        """Atomically persist `CareerCAState` via temp file + os.replace."""
        self.state_dir.mkdir(parents=True, exist_ok=True)
        target = self.path_for_career(state.career_id)
        tmp = target.with_suffix(".json.tmp")
        payload = json.dumps(state.to_dict(), ensure_ascii=False, indent=2)
        tmp.write_text(payload, encoding="utf-8")
        os.replace(tmp, target)
        return target


def _ca_age_bucket(age: int | None) -> str:
    if age is None or age < 0:
        return "unknown"
    if age <= 20:
        return "<=20"
    if age <= 23:
        return "21-23"
    if age <= 26:
        return "24-26"
    if age <= 29:
        return "27-29"
    if age <= 32:
        return "30-32"
    return "33+"


def build_ca_inputs_from_loaded(
    loaded: LoadedSaveData,
) -> tuple[list[CAPlayerInput], dict[int, int], dict[int, int]]:
    """Build `CAPlayerInput` list from `LoadedSaveData` using canonical `unique_id`.

    Returns `(ca_inputs, save_uid_to_canonical, canonical_to_save_uid)`.
    """
    save_uid_to_canonical: dict[int, int] = {}
    canonical_to_save_uid: dict[int, int] = {}
    for p in loaded.players:
        cuid = int(p.unique_id if p.unique_id is not None else p.uid)
        save_uid_to_canonical[int(p.uid)] = cuid
        canonical_to_save_uid[cuid] = int(p.uid)

    league_mins: dict[int, int] = defaultdict(int)
    league_r_num: dict[int, float] = defaultdict(float)
    league_r_den: dict[int, int] = defaultdict(int)

    for r in loaded.season_stats_rows:
        cuid = save_uid_to_canonical.get(int(r.player_uid))
        if cuid is None:
            continue
        kind = r.kind.value if hasattr(r.kind, "value") else str(r.kind)
        if kind != "league":
            continue
        mins = max(0, int(getattr(r, "minutes", 0) or 0))
        starts = max(0, int(getattr(r, "starts", 0) or 0))
        subs = max(0, int(getattr(r, "substitute_appearances", 0) or 0))
        apps = starts + subs
        league_mins[cuid] += mins
        ra = getattr(r, "average_rating", None)
        if ra is not None and 3.0 <= float(ra) <= 10.0:
            w = max(1, apps)
            league_r_num[cuid] += float(ra) * w
            league_r_den[cuid] += w

    ca_inputs: list[CAPlayerInput] = []
    for p in loaded.players:
        cuid = int(p.unique_id if p.unique_id is not None else p.uid)
        lm = league_mins.get(cuid, 0)
        lr = (league_r_num[cuid] / league_r_den[cuid]) if league_r_den.get(cuid, 0) > 0 else None
        club_rep = loaded.club_reputations.get(p.club_uid) if p.club_uid is not None else None
        ca_inputs.append(
            CAPlayerInput(
                unique_id=cuid,
                name=p.name,
                age=p.age,
                ca=int(p.ca),
                pa=int(p.pa) if p.pa is not None else None,
                club_reputation=club_rep,
                minutes=lm if lm > 0 else None,
                average_rating=lr,
                is_clubless=(p.club_uid is None),
                is_retired=bool(getattr(p, "is_retired", False)),
                is_cumulative_season_stats=True,
            )
        )
    return ca_inputs, save_uid_to_canonical, canonical_to_save_uid


def compute_ca_summary(
    ca_batch: CABatchResult | None,
    inputs_by_uid: dict[int, CAPlayerInput],
    coordinated: CoordinatedBatchResult | None = None,
) -> dict:
    """Compute all 11 CA summary metrics required by FMAE-CA-03 Insights/Reports."""
    if ca_batch is None:
        return {}
    evals = ca_batch.evaluations
    total = len(evals)
    eligible = [e for e in evals if e.status != "skipped"]
    skipped = total - len(eligible)

    # If coordinated (CA_AND_PA), reflect final coordinated delta_ca
    coord_map = {c.unique_id: c for c in coordinated.results} if coordinated is not None else {}

    def _eff_dca(e: PlayerCAEvaluation) -> int:
        c = coord_map.get(e.unique_id)
        return c.delta_ca if c is not None else e.delta_ca

    deltas = [_eff_dca(e) for e in eligible]
    up = sum(1 for d in deltas if d > 0)
    down = sum(1 for d in deltas if d < 0)
    unchanged = sum(1 for d in deltas if d == 0)
    mean_d = round(statistics.mean(deltas), 3) if deltas else 0.0
    max_gain = max(deltas) if deltas else 0
    max_loss = min(deltas) if deltas else 0
    total_gained = sum(d for d in deltas if d > 0)
    total_lost = sum(-d for d in deltas if d < 0)
    net_ca = total_gained - total_lost

    freq: dict[str, int] = defaultdict(int)
    for d in deltas:
        freq[str(d)] += 1

    valid_before = [inputs_by_uid[e.unique_id].ca for e in evals if 1 <= inputs_by_uid[e.unique_id].ca <= 200]
    valid_after = [
        (coord_map[e.unique_id].final_ca if e.unique_id in coord_map else e.proposed_ca)
        for e in evals
        if 1 <= inputs_by_uid[e.unique_id].ca <= 200
    ]
    mean_ca_before = round(statistics.mean(valid_before), 2) if valid_before else 0.0
    mean_ca_after = round(statistics.mean(valid_after), 2) if valid_after else 0.0

    pa_ceiling_capped = 0
    coord_capped = 0
    by_age: dict[str, list[int]] = defaultdict(list)
    by_elite: dict[str, list[int]] = defaultdict(list)

    for e in eligible:
        inp = inputs_by_uid[e.unique_id]
        dca = _eff_dca(e)
        by_age[_ca_age_bucket(inp.age)].append(dca)
        for th in (140, 160, 180):
            if inp.ca >= th:
                by_elite[f"CA {th}+"].append(dca)
        if "pa_ceiling_capped" in e.reason_codes or "capped_by_pa" in e.reason_codes:
            pa_ceiling_capped += 1
        c = coord_map.get(e.unique_id)
        if c is not None and c.coordination_notes:
            coord_capped += 1

    age_rows = []
    for k in ("<=20", "21-23", "24-26", "27-29", "30-32", "33+", "unknown"):
        v = by_age.get(k, [])
        if not v:
            continue
        age_rows.append({
            "group": k,
            "n": len(v),
            "up": sum(1 for x in v if x > 0),
            "down": sum(1 for x in v if x < 0),
            "unch": sum(1 for x in v if x == 0),
            "mean": round(statistics.mean(v), 3),
        })

    elite_rows = []
    for k in ("CA 140+", "CA 160+", "CA 180+"):
        v = by_elite.get(k, [])
        elite_rows.append({
            "group": k,
            "n": len(v),
            "up": sum(1 for x in v if x > 0),
            "down": sum(1 for x in v if x < 0),
            "unch": sum(1 for x in v if x == 0),
            "mean": round(statistics.mean(v), 3) if v else 0.0,
            "min": min(v) if v else 0,
            "max": max(v) if v else 0,
        })

    return {
        "total": total,
        "evaluated": len(eligible),
        "skipped": skipped,
        "up": up,
        "down": down,
        "unchanged": unchanged,
        "mean_delta": mean_d,
        "max_gain": max_gain,
        "max_loss": max_loss,
        "total_gained": total_gained,
        "total_lost": total_lost,
        "net_ca": net_ca,
        "world_mean_ca_before": mean_ca_before,
        "world_mean_ca_after": mean_ca_after,
        "freq": dict(sorted(freq.items(), key=lambda kv: int(kv[0]))),
        "pa_ceiling_capped": pa_ceiling_capped,
        "coord_capped": coord_capped,
        "db_balance_enabled": ca_batch.db_balance_enabled,
        "db_balance_scale_pos": round(ca_batch.db_balance_scale_pos, 4),
        "db_balance_scale_neg": round(ca_batch.db_balance_scale_neg, 4),
        "pre_balance_mean": round(ca_batch.pre_balance_mean_delta, 4),
        "post_balance_mean": round(ca_batch.post_balance_mean_delta, 4),
        "by_age": age_rows,
        "by_elite": elite_rows,
    }


def make_settings_fingerprint(
    *,
    enable_pa: bool,
    enable_ca: bool,
    pa_package: str,
    ca_intensity: str,
    ca_db_balance: bool,
    ca_frequency: str,
) -> str:
    raw = f"pa={enable_pa}|ca={enable_ca}|pkg={pa_package}|int={ca_intensity}|dbb={ca_db_balance}|freq={ca_frequency}"
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()[:16]


def derive_ca_period_key(game_date: date, freq: CAFrequency) -> tuple[int, str]:
    season_year = game_date.year if game_date.month >= 7 else game_date.year - 1
    if freq == CAFrequency.MONTHLY:
        return season_year, f"{season_year}:m{game_date.month:02d}"
    if freq == CAFrequency.BIMONTHLY:
        return season_year, f"{season_year}:bm{(game_date.month - 1) // 2 + 1}"
    if freq == CAFrequency.QUARTERLY:
        return season_year, f"{season_year}:q{(game_date.month - 1) // 3 + 1}"
    if freq in (CAFrequency.SEMIANNUAL, CAFrequency.TRANSFER_WINDOWS, CAFrequency.MID_AND_END_SEASON):
        half = "h1" if game_date.month in (7, 8, 9, 10, 11, 12) else "h2"
        return season_year, f"{season_year}:{freq.value}_{half}"
    if freq == CAFrequency.MANUAL:
        return season_year, f"{season_year}:manual_{game_date.isoformat()}"
    return season_year, f"{season_year}:season_end"


@dataclass(frozen=True, slots=True)
class CoordinatedPreviewBundle:
    """Unified preview bundle combining existing `V2PreviewBundle` with CA & coordination."""

    v2_bundle: V2PreviewBundle
    mode: ExecutionMode
    ca_config: CAConfig | None
    season_year: int
    ca_period_key: str
    ca_batch: CABatchResult | None
    coordinated: CoordinatedBatchResult | None
    coordinated_by_save_uid: dict[int, CoordinatedPlayerResult]
    ca_summary: dict
    settings_fingerprint: str
    state_warning: str | None = None


def run_coordinated_preview(
    *,
    mode: ExecutionMode,
    v2_service: FMDEV2Service,
    state_store: CAStateStore,
    pa_package: DevelopmentPackage = DevelopmentPackage.FULL_SEASON,
    v2_config: FMDEV2Config | None = None,
    ca_config: CAConfig | None = None,
    manual_start_date: date | None = None,
    custom_end_date: date | None = None,
    provider: LiveGameDataProvider | None = None,
    offline_save_path: str | Path | None = None,
    cancel_cb: Callable[[], bool] | None = None,
    progress_cb: Callable[[int, str], None] | None = None,
) -> CoordinatedPreviewBundle:
    """Run read-only preview for PA_ONLY, CA_ONLY, or CA_AND_PA without mutating CA state."""
    if offline_save_path is not None:
        v2_bundle = v2_service.preview_offline(
            offline_save_path,
            package=pa_package,
            manual_start_date=manual_start_date,
            custom_end_date=custom_end_date,
            config=v2_config,
        )
    else:
        v2_bundle = v2_service.preview_live_stateless(
            package=pa_package,
            manual_start_date=manual_start_date,
            custom_end_date=custom_end_date,
            config=v2_config,
            provider=provider,
            cancel_cb=cancel_cb,
            progress_cb=progress_cb,
        )

    eff_ca_cfg = ca_config or CAConfig()
    season_year, period_key = derive_ca_period_key(v2_bundle.game_date, eff_ca_cfg.frequency)
    fp = make_settings_fingerprint(
        enable_pa=mode in (ExecutionMode.PA_ONLY, ExecutionMode.CA_AND_PA),
        enable_ca=mode in (ExecutionMode.CA_ONLY, ExecutionMode.CA_AND_PA),
        pa_package=pa_package.value,
        ca_intensity=eff_ca_cfg.intensity.value,
        ca_db_balance=eff_ca_cfg.db_balance_enabled,
        ca_frequency=eff_ca_cfg.frequency.value,
    )

    if mode == ExecutionMode.PA_ONLY:
        return CoordinatedPreviewBundle(
            v2_bundle=v2_bundle,
            mode=mode,
            ca_config=None,
            season_year=season_year,
            ca_period_key=period_key,
            ca_batch=None,
            coordinated=None,
            coordinated_by_save_uid={},
            ca_summary={},
            settings_fingerprint=fp,
        )

    ca_inputs, save_to_can, can_to_save = build_ca_inputs_from_loaded(v2_bundle.loaded)
    inputs_by_uid = {inp.unique_id: inp for inp in ca_inputs}

    pa_proposals: dict[int, PAProposal] = {}
    if mode == ExecutionMode.CA_AND_PA:
        for ev in v2_bundle.package_result.evaluations:
            cuid = save_to_can.get(int(ev.uid))
            if cuid is not None and ev.old_pa is not None and ev.new_pa is not None:
                pa_proposals[cuid] = PAProposal(
                    unique_id=cuid,
                    old_pa=int(ev.old_pa),
                    proposed_pa=int(ev.new_pa),
                    reason=str(ev.reason),
                )

    st = state_store.load(v2_bundle.career_id)
    coord = coordinate_ca_pa(
        mode=mode,
        players_t0=ca_inputs,
        pa_proposals_t0=pa_proposals if mode == ExecutionMode.CA_AND_PA else None,
        ca_config=eff_ca_cfg,
        ca_state=st,
        season_year=season_year,
        period_key=period_key,
        game_date=v2_bundle.game_date,
        commit_ca_state=False,  # STRICTLY READ-ONLY PREVIEW
    )
    coord_by_save_uid: dict[int, CoordinatedPlayerResult] = {}
    for cr in coord.results:
        suid = can_to_save.get(cr.unique_id, cr.unique_id)
        coord_by_save_uid[suid] = cr

    ca_summary = compute_ca_summary(coord.ca_batch, inputs_by_uid, coord)
    return CoordinatedPreviewBundle(
        v2_bundle=v2_bundle,
        mode=mode,
        ca_config=eff_ca_cfg,
        season_year=season_year,
        ca_period_key=period_key,
        ca_batch=coord.ca_batch,
        coordinated=coord,
        coordinated_by_save_uid=coord_by_save_uid,
        ca_summary=ca_summary,
        settings_fingerprint=fp,
        state_warning=state_store.last_load_warning,
    )


def build_write_targets_from_bundle(
    bundle: CoordinatedPreviewBundle,
    excluded_save_uids: set[int] | frozenset[int],
) -> list[CAWriteTarget]:
    """Build `CAWriteTarget` list for `SafeLiveCAWriter.apply`, skipping excluded & unchanged."""
    targets: list[CAWriteTarget] = []
    if bundle.mode == ExecutionMode.PA_ONLY or bundle.coordinated is None:
        # Build PA_ONLY targets using canonical unique_id
        save_to_can = {
            int(p.uid): int(p.unique_id if p.unique_id is not None else p.uid)
            for p in bundle.v2_bundle.loaded.players
        }
        for ev in bundle.v2_bundle.package_result.evaluations:
            if ev.uid in excluded_save_uids:
                continue
            if ev.old_pa is None or ev.new_pa is None or ev.final_delta_pa == 0:
                continue
            if ev.ca < 1 or ev.ca > 200 or ev.new_pa < ev.ca or ev.new_pa > 200:
                continue
            cuid = save_to_can.get(int(ev.uid), int(ev.unique_id if ev.unique_id is not None else ev.uid))
            targets.append(
                CAWriteTarget(
                    unique_id=cuid,
                    name=ev.name,
                    expected_old_ca=int(ev.ca),
                    expected_old_pa=int(ev.old_pa),
                    target_ca=int(ev.ca),
                    target_pa=int(ev.new_pa),
                )
            )
        return targets

    for suid, cr in bundle.coordinated_by_save_uid.items():
        if suid in excluded_save_uids:
            continue
        if cr.old_pa is None or cr.final_pa is None:
            continue
        if cr.final_ca == cr.old_ca and cr.final_pa == cr.old_pa:
            continue
        ev = cr.ca_eval
        targets.append(
            CAWriteTarget(
                unique_id=cr.unique_id,
                name=cr.name,
                expected_old_ca=cr.old_ca,
                expected_old_pa=cr.old_pa,
                target_ca=cr.final_ca,
                target_pa=cr.final_pa,
                new_carry=ev.carry_after if ev is not None else None,
                eval_minutes=ev.eval_minutes if ev is not None else None,
                eval_rating=ev.eval_rating if ev is not None else None,
            )
        )
    return targets
