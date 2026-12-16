"""FMD-011.4 — Youth, Reserve & Ambiguous Competition Performance Module (Design §5–6).

Rules:
  - ONLY evaluates players who were truly SKIPPED by the professional engine.
    Players evaluated by the professional engine (even with 0 PA delta) are NEVER re-evaluated here.
  - Separate OLS + team + position model per competition (reusing `evaluate_league_cohort` without
    pooling small leagues or fabricating models when sample < `youth_min_model_players`).
  - Dynamic competition weight for verified official youth/reserve leagues:
      `w = clamp(youth_weight_base * sqrt(mean_comp_ca / 100.0), youth_weight_min, youth_weight_max)`
    applied symmetrically to positive and negative PA changes.
  - Verified friendlies (`category == "verified_friendly"`) produce strictly 0 PA (activity-only).
  - Unseparated `non_competitive` (`category == "ambiguous_non_comp"`) only runs when
    `enable_ambiguous_youth_friendly=True`, scaled symmetrically by `ambiguous_weight` (0.05 or 0.10).
"""
from __future__ import annotations

import math
from collections import defaultdict
from dataclasses import dataclass

from fmde.fmdy_pa import FMDYSettings, evaluate_league_cohort
from fmde.models import PlayerRecord, SeasonLeagueRecord
from fmde.v2.config import FMDEV2Config
from fmde.v2.models import YouthCompetitionRecord


@dataclass(frozen=True, slots=True)
class YouthEvalResult:
    player_uid: int
    category: str  # "official_youth", "official_reserve", "ambiguous_non_comp"
    competition_uid: int
    competition_name: str
    mean_comp_ca: float
    weight_used: float
    unweighted_delta: int
    raw_scaled_delta: float
    delta_pa: int
    diff: float | None
    expected_rating: float | None
    reason: str


def compute_dynamic_competition_weight(mean_comp_ca: float, cfg: FMDEV2Config) -> float:
    """Design §5 experimental dynamic weight: `clamp(base * sqrt(mean_CA / 100), min, max)`."""
    if mean_comp_ca <= 0:
        return cfg.youth_weight_min
    raw = cfg.youth_weight_base * math.sqrt(mean_comp_ca / 100.0)
    return round(max(cfg.youth_weight_min, min(cfg.youth_weight_max, raw)), 4)


def compute_dynamic_ambiguous_weight(
    apps: int, minutes: int, data_months: float, cfg: FMDEV2Config
) -> float:
    """FMD-012.1 §2 dynamic weight for unseparated `non_competitive` matches (%5-%40).

    credit = apps * min(1, avg_minutes / 75)
    annual_credit = credit * 12 / data_months
    weight = clamp(ceil(annual_credit / 5) * 0.05, 0.05, 0.40)
    """
    if not cfg.ambiguous_dynamic_weight_enabled:
        return cfg.ambiguous_weight
    if apps <= 0 or minutes <= 0:
        return cfg.ambiguous_weight_min
    avg_min = minutes / float(apps)
    credit = apps * min(1.0, avg_min / 75.0)
    eff_months = max(1.0, min(12.0, data_months))
    annual_credit = credit * (12.0 / eff_months)
    step = max(1.0, cfg.ambiguous_credit_step)
    raw = math.ceil(annual_credit / step) * 0.05
    return round(max(cfg.ambiguous_weight_min, min(cfg.ambiguous_weight_max, raw)), 4)


def evaluate_youth_and_reserve_v2(
    players_by_uid: dict[int, PlayerRecord],
    youth_records: list[YouthCompetitionRecord],
    pro_evaluated_uids: set[int],
    cfg: FMDEV2Config,
    *,
    ambiguous_data_months: float = 12.0,
) -> dict[int, YouthEvalResult]:
    """Evaluate verified official youth/reserve (and optional ambiguous) competitions for pro-SKIPPED players."""
    if not (cfg.enable_youth_reserve or cfg.enable_ambiguous_youth_friendly):
        return {}

    # Group records by (category, competition_uid), excluding verified friendlies and pro-evaluated players
    cohorts: dict[tuple[str, int], list[tuple[PlayerRecord, YouthCompetitionRecord]]] = defaultdict(list)
    seen_player_comp: set[tuple[int, str, int]] = set()
    for rec in youth_records:
        if rec.player_uid in pro_evaluated_uids:
            continue
        if rec.category == "verified_friendly":
            continue
        if rec.category in ("official_youth", "official_reserve") and not cfg.enable_youth_reserve:
            continue
        if rec.category == "ambiguous_non_comp" and not cfg.enable_ambiguous_youth_friendly:
            continue
        p = players_by_uid.get(rec.player_uid)
        if p is None or p.ca <= 0 or p.is_retired or p.pa is None or p.pa <= 0 or p.pa > 200:
            continue
        dedup_k = (rec.player_uid, rec.category, rec.competition_uid)
        if dedup_k in seen_player_comp:
            continue
        seen_player_comp.add(dedup_k)
        cohorts[(rec.category, rec.competition_uid)].append((p, rec))

    s = FMDYSettings(
        reconcile_ramp_step=cfg.reconcile_ramp_step,
        deadband=cfg.deadband,
        season_cap=cfg.virtual_season_cap,
        up_block_ca=cfg.up_block_ca,
        model_min_sample=cfg.youth_min_model_players,
        model_min_players=cfg.youth_min_model_players,
        model_min_apps=cfg.youth_min_apps,
        model_min_minutes=cfg.youth_min_minutes,
        benched_minutes_per_app=cfg.youth_min_minutes_per_app,
    )

    # Priority: official_reserve / official_youth before ambiguous_non_comp; single best path per player!
    priority = {"official_reserve": 0, "official_youth": 1, "ambiguous_non_comp": 2}
    results: dict[int, YouthEvalResult] = {}

    for (cat, comp_uid), pairs in sorted(cohorts.items(), key=lambda kv: (priority.get(kv[0][0], 9), kv[0][1])):
        # Compute real mean CA of valid players in this competition (no duplicate players)
        valid_cas = [p.ca for p, _ in pairs if 1 <= p.ca <= 200]
        if len(valid_cas) < cfg.youth_min_model_players:
            continue  # Never fabricate regression for small cohorts!
        mean_ca = sum(valid_cas) / len(valid_cas)
        comp_weight = compute_dynamic_competition_weight(mean_ca, cfg)

        league_pairs: list[tuple[PlayerRecord, SeasonLeagueRecord]] = []
        rec_by_uid: dict[int, YouthCompetitionRecord] = {}
        comp_name = pairs[0][1].competition_name
        for p, rec in pairs:
            if p.uid in results:
                continue  # Already evaluated by higher-priority official youth/reserve cohort!
            rec_by_uid[p.uid] = rec
            slr = SeasonLeagueRecord(
                player_uid=p.uid,
                season_year=rec.season_year,
                competition_ref=comp_uid,
                club_uid=rec.club_uid,
                club_name=p.club_name,
                is_active_league=True,
                league_apps=rec.apps,
                league_starts=rec.starts,
                league_subs=rec.subs,
                league_minutes=rec.minutes,
                league_rating=rec.average_rating,
                cont_apps=0,
                cont_rating=None,
                cup_apps=0,
                cup_rating=None,
                club_total_apps=rec.apps,
                club_total_minutes=rec.minutes,
                transferred_in_season=False,
                stint_count=1,
            )
            league_pairs.append((p, slr))

        if len(league_pairs) < cfg.youth_min_model_players:
            continue

        evals = evaluate_league_cohort(league_pairs, s, bad_seasons_map={})
        for ev in evals:
            if ev.status == "skipped" or ev.uid in results:
                continue
            p = players_by_uid[ev.uid]
            rec_u = rec_by_uid.get(ev.uid)
            if cat == "ambiguous_non_comp" and rec_u is not None:
                weight = compute_dynamic_ambiguous_weight(rec_u.apps, rec_u.minutes, ambiguous_data_months, cfg)
            else:
                weight = comp_weight
            raw_scaled = ev.delta_pa * weight
            # Symmetric rounding around 0 (round half away from zero avoids directional bias)
            if raw_scaled > 0:
                scaled_int = int(math.floor(raw_scaled + 0.5))
            elif raw_scaled < 0:
                scaled_int = -int(math.floor(abs(raw_scaled) + 0.5))
            else:
                scaled_int = 0

            # Enforce CA <= PA <= 200
            if p.pa is not None:
                new_pa = max(p.ca, min(200, p.pa + scaled_int))
                scaled_int = new_pa - p.pa

            lbl = "resmi altyapı" if cat == "official_youth" else ("resmi rezerv" if cat == "official_reserve" else "ayrıştırılamayan altyapı/hazırlık")
            results[ev.uid] = YouthEvalResult(
                player_uid=ev.uid,
                category=cat,
                competition_uid=comp_uid,
                competition_name=comp_name,
                mean_comp_ca=round(mean_ca, 1),
                weight_used=weight,
                unweighted_delta=ev.delta_pa,
                raw_scaled_delta=round(raw_scaled, 4),
                delta_pa=scaled_int,
                diff=ev.diff,
                expected_rating=ev.expected_rating,
                reason=f"{lbl} ({comp_name}, ort.CA={mean_ca:.1f}, w={weight:.3f}, ham {ev.delta_pa:+d} → {scaled_int:+d})",
            )

    return results
