"""FMD-011.2 — Professional Performance Core Wrapper for FMDE v2.0.

Reuses unmodified `fmde.fmdy_pa.evaluate_all_players` with v2.0's calibrated
`reconcile_ramp_step=0.05`, `deadband=0.08`, `season_cap=12` while leaving
production v1.0 (`FMDYSettings().reconcile_ramp_step == 0.02`) untouched.
"""
from __future__ import annotations

from fmde.fmdy_pa import FMDYSettings, evaluate_all_players
from fmde.models import PlayerPAEvaluation, PlayerRecord, SeasonLeagueRecord
from fmde.v2.config import FMDEV2Config


def build_v2_pro_settings(cfg: FMDEV2Config) -> FMDYSettings:
    """Create an isolated `FMDYSettings` configured for v2.0 professional evaluation."""
    return FMDYSettings(
        reconcile_ramp_step=cfg.reconcile_ramp_step,
        deadband=cfg.deadband,
        season_cap=cfg.virtual_season_cap,
        up_block_ca=cfg.up_block_ca,
        bad_season_net=cfg.bad_season_net,
    )


def evaluate_professional_v2(
    players: list[PlayerRecord],
    by_comp: dict[int, list[SeasonLeagueRecord]],
    cfg: FMDEV2Config,
    *,
    roll_season_state: dict[int, tuple[int, int]] | None = None,
) -> tuple[dict[int, PlayerPAEvaluation], dict[int, tuple[int, int, int]]]:
    """Run FMDY professional core WITHOUT RollSeason PA drop (RollSeason is handled in v2 budget)."""
    if not cfg.enable_professional:
        return {}, {}
    s = build_v2_pro_settings(cfg)
    # Pass empty roll_season_state into v1 core so RollSeason is cleanly accounted in v2's
    # shared ±12 PA budget (avoiding double-counting and ensuring RollSeason respects ±12!).
    evals, next_roll = evaluate_all_players(players, by_comp, s, roll_season_state={})
    # Recompute next bad_seasons using caller's actual roll_season_state + vnet <= bad_season_net
    prev = roll_season_state or {}
    merged_roll: dict[int, tuple[int, int, int]] = {}
    for ev in evals:
        if ev.status == "skipped" or ev.season_year is None:
            continue
        p_bad, p_yr = prev.get(ev.uid, (0, -1))
        if p_yr == ev.season_year - 1:
            new_bad = (p_bad + 1) if ev.virtual_season_net <= cfg.bad_season_net else 0
        else:
            # Missing season gap resets consecutive bad-season streak (FMDY rule)
            new_bad = 1 if ev.virtual_season_net <= cfg.bad_season_net else 0
        merged_roll[ev.uid] = (new_bad, ev.season_year, ev.virtual_season_net)
    return {e.uid: e for e in evals}, merged_roll


def evaluate_substitutes_v2(
    players: list[PlayerRecord],
    by_comp: dict[int, list[SeasonLeagueRecord]],
    pro_map: dict[int, PlayerPAEvaluation],
    cfg: FMDEV2Config,
) -> dict[int, tuple[PlayerPAEvaluation, int]]:
    """FMD-012.2 §3 — Alternative performance path for players skipped ONLY for `<30 min/app`.

    - Does NOT modify main FMDY rules or force subs into the OLS regression sample.
    - Reuses the exact league, team, CA, and position model with `min_minutes=250` and
      `min_matches=4` weighted credit preserved.
    - Scales positive & negative PA changes symmetrically by `cfg.substitute_perf_weight` (0.50).
    - Returns `{uid: (raw_sub_eval, weighted_delta_pa)}` for eligible benched players ONLY.
    """
    if not cfg.enable_substitute_perf or cfg.substitute_perf_weight <= 0.0:
        return {}

    benched_uids = {
        uid
        for uid, ev in pro_map.items()
        if ev.status == "skipped" and (ev.reason or "").startswith("çoğunlukla yedek")
    }
    if not benched_uids:
        return {}

    from fmde.v2.activity import round_half_away

    s_sub = FMDYSettings(
        reconcile_ramp_step=cfg.reconcile_ramp_step,
        deadband=cfg.deadband,
        season_cap=cfg.virtual_season_cap,
        up_block_ca=cfg.up_block_ca,
        bad_season_net=cfg.bad_season_net,
        benched_minutes_per_app=0.0,  # Lift ONLY the <30 min/app gate; keep 250m & 4-credit!
    )
    # Run cohort evaluation without changing the main pro_map; extract ONLY benched_uids!
    sub_evals, _ = evaluate_all_players(players, by_comp, s_sub, roll_season_state={})
    out: dict[int, tuple[PlayerPAEvaluation, int]] = {}
    for ev in sub_evals:
        if ev.uid not in benched_uids or ev.status == "skipped":
            continue
        scaled = round_half_away(ev.delta_pa * cfg.substitute_perf_weight)
        if ev.old_pa is not None:
            clamped = max(ev.ca, min(200, ev.old_pa + scaled))
            scaled = clamped - ev.old_pa
        out[ev.uid] = (ev, scaled)
    return out
