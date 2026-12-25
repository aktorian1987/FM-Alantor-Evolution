"""FMAE-CA-01 — Vanilla-Aware Hybrid Dynamic CA Engine (Option C).

Pure, UI-independent, deterministic engine supporting:
- 3 intensity profiles (LOW ±5, BALANCED ±10, HIGH ±15)
- 8 update frequencies with proportional period scaling & fractional carry accumulation
- Separate positive/negative annual budgets + duplicate period prevention
- Incremental seasonal minutes/rating extraction with safe fallback
- Observer separation (distinguishes natural vanilla CA drift from prior mod writes)
- Soft optional database balancing (never flips individual performance direction)
- Strict 1 <= new_ca <= pa invariant (NEVER mutates PA)
- Zero UID >= 2B newgen heuristic usage
"""
from __future__ import annotations

import hashlib
import math
from dataclasses import dataclass
from datetime import date

from fmde.ca_config import CAConfig, CAFrequency
from fmde.ca_state import CareerCAState, PlayerCAState


@dataclass(frozen=True, slots=True)
class CAPlayerInput:
    """Read-only player snapshot input at T0 (uses only verified FMAE data fields)."""

    unique_id: int
    name: str
    age: int | None
    ca: int
    pa: int | None
    club_reputation: int | None = None
    minutes: int | None = None
    average_rating: float | None = None
    injury_days: int = 0
    is_clubless: bool = False
    is_retired: bool = False
    is_cumulative_season_stats: bool = True  # True if minutes/rating are season-to-date totals


@dataclass(frozen=True, slots=True)
class PlayerCAEvaluation:
    """Immutable, auditable Dynamic CA evaluation result for one player."""

    unique_id: int
    name: str
    age: int | None
    old_ca: int
    old_pa: int | None
    proposed_ca: int
    delta_ca: int
    status: str  # "evaluated_up" | "evaluated_down" | "evaluated_unchanged" | "deferred_cooldown" | "skipped"
    reason_codes: tuple[str, ...]
    period_key: str
    eval_minutes: int | None
    eval_rating: float | None
    expected_rating: float | None
    diff: float | None
    reliability: float
    env_mult: float
    age_weight: float
    injury_relief: float
    vanilla_dca_observed: int | None
    observer_dampener: float
    raw_period_delta: float
    carry_before: float
    carry_after: float
    pos_budget_used_before: int
    pos_budget_used_after: int
    neg_budget_used_before: int
    neg_budget_used_after: int
    db_balance_scale: float


@dataclass(frozen=True, slots=True)
class CABatchResult:
    """Immutable batch result for deterministic preview or application."""

    config_version: str
    season_year: int
    period_key: str
    game_date: date | None
    evaluations: tuple[PlayerCAEvaluation, ...]
    db_balance_enabled: bool
    db_balance_scale_pos: float
    db_balance_scale_neg: float
    pre_balance_mean_delta: float
    post_balance_mean_delta: float

    @property
    def changed_count(self) -> int:
        return sum(1 for e in self.evaluations if e.delta_ca != 0)

    @property
    def up_count(self) -> int:
        return sum(1 for e in self.evaluations if e.delta_ca > 0)

    @property
    def down_count(self) -> int:
        return sum(1 for e in self.evaluations if e.delta_ca < 0)


def _clamp(x: float, lo: float, hi: float) -> float:
    return max(lo, min(hi, x))


def expected_rating(ca: int, club_rep: int | None, cfg: CAConfig) -> float:
    rep = club_rep if club_rep is not None else cfg.default_club_rep
    env_ca = 65.0 + (rep / 10000.0) * 105.0
    ca_base = cfg.exp_base_rating + cfg.exp_ca_slope * max(0.0, ca - cfg.exp_ca_pivot)
    env_shift = cfg.exp_env_slope * (ca - env_ca)
    return _clamp(ca_base + env_shift, cfg.exp_min_rating, cfg.exp_max_rating)


def playing_time_reliability(minutes: int | None, min_minutes: int, full_minutes: float) -> float:
    if minutes is None or minutes < min_minutes:
        return 0.0
    return _clamp(math.sqrt(minutes / full_minutes), 0.0, 1.0)


def compute_injury_relief(injury_days: int, cfg: CAConfig) -> float:
    if injury_days < cfg.injury_relief_start_days:
        return 1.0
    return _clamp(
        1.0 - (injury_days - cfg.injury_relief_start_days) / cfg.injury_relief_span_days,
        cfg.injury_relief_floor,
        1.0,
    )


def deterministic_micro_noise(seed: int, period_key: str, unique_id: int, scale: float) -> float:
    if scale <= 0.0:
        return 0.0
    digest = hashlib.sha256(f"{seed}:{period_key}:{unique_id}".encode("utf-8")).digest()
    u = int.from_bytes(digest[:4], "little") / 0xFFFFFFFF
    return (2.0 * u - 1.0) * scale


def _resolve_period_stats(
    inp: CAPlayerInput,
    st: PlayerCAState,
    season_year: int,
    min_minutes: int,
) -> tuple[int | None, float | None, list[str]]:
    """Resolve incremental minutes and rating for this period without double-counting prior matches."""
    notes: list[str] = []
    if inp.minutes is None or inp.average_rating is None:
        return None, None, ["missing_performance_data"]
    if not math.isfinite(inp.average_rating) or inp.average_rating <= 0.0:
        return None, None, ["invalid_rating"]

    if not inp.is_cumulative_season_stats or st.last_eval_season_year != season_year or st.last_eval_minutes <= 0:
        return inp.minutes, inp.average_rating, notes

    # Cumulative season stats: extract incremental delta since last evaluation in same season
    if inp.minutes < st.last_eval_minutes:
        # Season stat reset (e.g. June rollover) — treat current stats as fresh period
        notes.append("season_stats_reset_detected")
        return inp.minutes, inp.average_rating, notes

    delta_mins = inp.minutes - st.last_eval_minutes
    if delta_mins <= 0:
        return 0, inp.average_rating, ["no_new_minutes_since_last_eval"]

    # Attempt exact implied period rating; fall back safely to seasonal rating if noisy
    if st.last_eval_rating is not None and delta_mins >= min_minutes:
        implied = (inp.average_rating * inp.minutes - st.last_eval_rating * st.last_eval_minutes) / delta_mins
        if 4.5 <= implied <= 9.5:
            notes.append("incremental_rating_exact")
            return delta_mins, implied, notes
        notes.append("rating_fallback_seasonal_clamped")
        return delta_mins, inp.average_rating, notes

    notes.append("rating_fallback_seasonal")
    return delta_mins, inp.average_rating, notes


def _apply_budget_and_bounds(
    *,
    old_ca: int,
    old_pa: int,
    desired_int: int,
    pos_used: int,
    neg_used: int,
    annual_cap: int,
) -> tuple[int, int, int, list[str]]:
    """Apply separate positive/negative annual budgets and strict 1 <= new_ca <= old_pa bounds."""
    reasons: list[str] = []
    d = desired_int
    if d > 0:
        rem_pos = max(0, annual_cap - pos_used)
        if d > rem_pos:
            d = rem_pos
            reasons.append("annual_pos_budget_capped")
        headroom = max(0, old_pa - old_ca)
        if d > headroom:
            d = headroom
            reasons.append("pa_ceiling_capped")
        return d, pos_used + d, neg_used, reasons
    if d < 0:
        rem_neg = max(0, annual_cap - neg_used)
        if -d > rem_neg:
            d = -rem_neg
            reasons.append("annual_neg_budget_capped")
        floor_drop = max(0, old_ca - 1)
        if -d > floor_drop:
            d = -floor_drop
            reasons.append("ca_floor_capped")
        return d, pos_used, neg_used + (-d), reasons
    return 0, pos_used, neg_used, reasons


def _extract_integer_step(carry: float, is_full_season: bool) -> tuple[int, float]:
    """Extract integer CA change from fractional accumulator.

    - Full-season (SEASON_END / MANUAL): round to nearest int, carry cleared to 0.0.
    - Sub-annual (MONTHLY .. SEMIANNUAL): emit integer part once |carry| >= 1.0,
      preserving fractional remainder for subsequent periods so annual totals stay equivalent.
    """
    if is_full_season:
        return int(round(carry)), 0.0
    step = int(math.trunc(carry))
    return step, carry - step


def compute_dynamic_ca_batch(
    players: list[CAPlayerInput],
    *,
    cfg: CAConfig,
    state: CareerCAState,
    season_year: int,
    period_key: str,
    game_date: date | None = None,
    commit: bool = False,
) -> CABatchResult:
    """Evaluate Dynamic CA for a batch of players.

    - `commit=False` (default): strictly read-only deterministic preview (does NOT mutate `state`).
    - `commit=True`: commits updated budgets, carry, period_key, and observer baselines to `state`.
    """
    working_state = state if commit else state.clone()
    fprof = cfg.frequency_profile
    iprof = cfg.intensity_profile
    is_full_season = fprof.period_fraction >= 0.999
    annual_cap = iprof.annual_cap
    cooldown_days = cfg.effective_write_cooldown_days

    # Pass 1: Compute per-player pre-balance raw period deltas
    staged: list[dict] = []
    for inp in players:
        st = working_state.get_or_create(inp.unique_id)
        st.ensure_season(season_year)
        pos_b, neg_b = st.pos_budget_used, st.neg_budget_used
        carry_b = st.frac_carry
        vanilla_obs = st.observed_vanilla_delta(inp.ca)

        # Basic eligibility & safety gates
        if inp.is_retired or inp.ca < 1 or inp.ca > 200 or inp.pa is None or inp.pa < 1 or inp.pa > 200 or inp.ca > inp.pa:
            staged.append({"kind": "skip", "inp": inp, "st": st, "reason": ("ineligible_or_invalid_capa",), "vanilla": vanilla_obs})
            continue
        if period_key in st.applied_period_keys:
            staged.append({"kind": "skip", "inp": inp, "st": st, "reason": ("duplicate_period_blocked",), "vanilla": vanilla_obs})
            continue
        if inp.is_clubless:
            staged.append({"kind": "skip", "inp": inp, "st": st, "reason": ("clubless_vanilla_handles_decline",), "vanilla": vanilla_obs})
            continue

        eval_mins, eval_rat, stat_notes = _resolve_period_stats(inp, st, season_year, fprof.min_minutes)
        rel = playing_time_reliability(eval_mins, fprof.min_minutes, fprof.reliability_full_minutes)
        if eval_rat is None or rel == 0.0:
            r_codes = tuple(stat_notes) if stat_notes else ("insufficient_minutes",)
            staged.append({"kind": "skip", "inp": inp, "st": st, "reason": r_codes, "vanilla": vanilla_obs, "mins": eval_mins, "rat": eval_rat})
            continue

        exp = expected_rating(inp.ca, inp.club_reputation, cfg)
        diff = eval_rat - exp
        if abs(diff) <= cfg.deadzone:
            staged.append({
                "kind": "unchanged", "inp": inp, "st": st, "reason": tuple(stat_notes + ["within_deadzone"]),
                "vanilla": vanilla_obs, "mins": eval_mins, "rat": eval_rat, "exp": exp, "diff": diff, "rel": rel,
            })
            continue

        eff_diff = math.copysign(abs(diff) - cfg.deadzone, diff)
        rep = inp.club_reputation if inp.club_reputation is not None else cfg.default_club_rep
        env_mult = _clamp(cfg.env_mult_base + cfg.env_mult_slope * (rep / 10000.0), cfg.env_mult_min, cfg.env_mult_max)
        w_pos, w_neg = cfg.age_weights(inp.age)
        inj_rel = compute_injury_relief(inp.injury_days, cfg)

        if eff_diff > 0:
            age_w = w_pos
            annual_rate = eff_diff * cfg.k_pos * rel * env_mult * age_w * iprof.multiplier
        else:
            age_w = w_neg
            ca_neg_mult = cfg.elite_neg_mult if inp.ca >= cfg.elite_neg_ca_threshold else 1.0
            annual_rate = eff_diff * cfg.k_neg * rel * env_mult * age_w * ca_neg_mult * inj_rel * iprof.multiplier

        raw_period = annual_rate * fprof.period_fraction

        # Observer anti-double-reward / anti-double-penalty dampener (only when Observer history exists)
        obs_damp = 1.0
        obs_notes: list[str] = []
        if vanilla_obs is None:
            obs_notes.append("observer_no_history_first_run")
        elif raw_period > 0 and vanilla_obs >= fprof.observer_vanilla_threshold:
            obs_damp = cfg.observer_pos_dampen
            raw_period *= obs_damp
            obs_notes.append("observer_pos_dampened")
        elif raw_period < 0 and vanilla_obs <= -fprof.observer_vanilla_threshold:
            obs_damp = cfg.observer_neg_dampen
            raw_period *= obs_damp
            obs_notes.append("observer_neg_dampened")

        # Deterministic micro-randomness scaled by period_fraction so sub-annual runs don't add Nx noise
        if cfg.enable_micro_randomness:
            noise_scale = cfg.micro_noise_annual_scale * fprof.period_fraction
            raw_period += deterministic_micro_noise(cfg.deterministic_seed, period_key, inp.unique_id, noise_scale)

        staged.append({
            "kind": "active", "inp": inp, "st": st, "notes": stat_notes + obs_notes,
            "vanilla": vanilla_obs, "mins": eval_mins, "rat": eval_rat, "exp": exp, "diff": diff,
            "rel": rel, "env_mult": env_mult, "age_w": age_w, "inj_rel": inj_rel,
            "obs_damp": obs_damp, "raw_period": raw_period,
            "pos_b": pos_b, "neg_b": neg_b, "carry_b": carry_b,
        })

    # Pass 2: Optional soft database balancing (never flips individual performance sign!)
    active_raws = [item["raw_period"] for item in staged if item["kind"] == "active"]
    pre_mean = (sum(active_raws) / len(active_raws)) if active_raws else 0.0
    scale_pos = 1.0
    scale_neg = 1.0
    band = cfg.db_balance_soft_mean_band * fprof.period_fraction
    if cfg.db_balance_enabled and len(active_raws) >= 20:
        if pre_mean > band:
            sum_pos = sum(x for x in active_raws if x > 0)
            excess = (pre_mean - band) * len(active_raws)
            if sum_pos > 0:
                scale_pos = _clamp(1.0 - excess / sum_pos, cfg.db_balance_min_scale, 1.0)
        elif pre_mean < -band:
            sum_neg = sum(-x for x in active_raws if x < 0)
            excess = (-pre_mean - band) * len(active_raws)
            if sum_neg > 0:
                scale_neg = _clamp(1.0 - excess / sum_neg, cfg.db_balance_min_scale, 1.0)

    # Pass 3: Finalize integer deltas, cooldowns, budgets, and commit state if requested
    evals: list[PlayerCAEvaluation] = []
    post_deltas: list[int] = []
    for item in staged:
        inp: CAPlayerInput = item["inp"]
        st: PlayerCAState = item["st"]
        if item["kind"] in ("skip", "unchanged"):
            status = "skipped" if item["kind"] == "skip" else "evaluated_unchanged"
            evals.append(PlayerCAEvaluation(
                unique_id=inp.unique_id, name=inp.name, age=inp.age,
                old_ca=inp.ca, old_pa=inp.pa, proposed_ca=inp.ca, delta_ca=0,
                status=status, reason_codes=item["reason"], period_key=period_key,
                eval_minutes=item.get("mins"), eval_rating=item.get("rat"),
                expected_rating=item.get("exp"), diff=item.get("diff"),
                reliability=item.get("rel", 0.0), env_mult=1.0, age_weight=1.0,
                injury_relief=1.0, vanilla_dca_observed=item["vanilla"], observer_dampener=1.0,
                raw_period_delta=0.0, carry_before=st.frac_carry, carry_after=st.frac_carry,
                pos_budget_used_before=st.pos_budget_used, pos_budget_used_after=st.pos_budget_used,
                neg_budget_used_before=st.neg_budget_used, neg_budget_used_after=st.neg_budget_used,
                db_balance_scale=1.0,
            ))
            if commit and item["kind"] == "unchanged":
                st.applied_period_keys.add(period_key)
                if inp.minutes is not None:
                    st.last_eval_minutes = inp.minutes
                if inp.average_rating is not None:
                    st.last_eval_rating = inp.average_rating
                st.last_observed_ca = inp.ca
                st.last_mod_delta_ca = 0
            continue

        raw_p = item["raw_period"]
        bal_scale = scale_pos if raw_p > 0 else (scale_neg if raw_p < 0 else 1.0)
        scaled_raw = raw_p * bal_scale
        notes = list(item["notes"])
        if bal_scale < 0.9999:
            notes.append("db_balance_soft_scaled")

        new_carry = item["carry_b"] + scaled_raw
        days_since = st.days_since_last_write(game_date)
        in_cooldown = (cooldown_days > 0 and days_since is not None and days_since < cooldown_days)

        if in_cooldown:
            # Observation & fractional carry still accumulate; physical CA write deferred
            delta_int = 0
            carry_after = new_carry
            pos_after, neg_after = item["pos_b"], item["neg_b"]
            status = "deferred_cooldown"
            notes.append("write_deferred_cooldown")
        else:
            desired_int, carry_after = _extract_integer_step(new_carry, is_full_season)
            delta_int, pos_after, neg_after, bound_notes = _apply_budget_and_bounds(
                old_ca=inp.ca,
                old_pa=inp.pa,
                desired_int=desired_int,
                pos_used=item["pos_b"],
                neg_used=item["neg_b"],
                annual_cap=annual_cap,
            )
            notes.extend(bound_notes)
            if delta_int > 0:
                status = "evaluated_up"
            elif delta_int < 0:
                status = "evaluated_down"
            else:
                status = "evaluated_unchanged"

        post_deltas.append(delta_int)
        evals.append(PlayerCAEvaluation(
            unique_id=inp.unique_id, name=inp.name, age=inp.age,
            old_ca=inp.ca, old_pa=inp.pa, proposed_ca=inp.ca + delta_int, delta_ca=delta_int,
            status=status, reason_codes=tuple(notes), period_key=period_key,
            eval_minutes=item["mins"], eval_rating=item["rat"],
            expected_rating=round(item["exp"], 4), diff=round(item["diff"], 4),
            reliability=round(item["rel"], 4), env_mult=round(item["env_mult"], 4),
            age_weight=item["age_w"], injury_relief=round(item["inj_rel"], 4),
            vanilla_dca_observed=item["vanilla"], observer_dampener=item["obs_damp"],
            raw_period_delta=round(scaled_raw, 4),
            carry_before=round(item["carry_b"], 4), carry_after=round(carry_after, 4),
            pos_budget_used_before=item["pos_b"], pos_budget_used_after=pos_after,
            neg_budget_used_before=item["neg_b"], neg_budget_used_after=neg_after,
            db_balance_scale=round(bal_scale, 4),
        ))

        if commit:
            st.applied_period_keys.add(period_key)
            st.pos_budget_used = pos_after
            st.neg_budget_used = neg_after
            st.frac_carry = carry_after
            if inp.minutes is not None:
                st.last_eval_minutes = inp.minutes
            if inp.average_rating is not None:
                st.last_eval_rating = inp.average_rating
            st.last_observed_ca = inp.ca
            st.last_mod_delta_ca = delta_int
            if delta_int != 0 and game_date is not None:
                st.last_write_date = game_date

    post_mean = (sum(post_deltas) / len(post_deltas)) if post_deltas else 0.0
    return CABatchResult(
        config_version=cfg.config_version,
        season_year=season_year,
        period_key=period_key,
        game_date=game_date,
        evaluations=tuple(evals),
        db_balance_enabled=cfg.db_balance_enabled,
        db_balance_scale_pos=round(scale_pos, 4),
        db_balance_scale_neg=round(scale_neg, 4),
        pre_balance_mean_delta=round(pre_mean, 4),
        post_balance_mean_delta=round(post_mean, 4),
    )
