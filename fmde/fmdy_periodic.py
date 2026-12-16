"""Faithful Periodic FMDY PA Engine (ported from `ocobayhan/FMDY`, commit ed0f3869, GPL-3.0).

Implements FMDY's complete multi-period state machine in strictly **PA-ONLY** mode:
  - `MakeWindow` (cumulative snapshot deltas + transfer/club-change rebase)
  - `Windows` (rolling last 4 windows, `WindowDecay = 0.6`, up to `FormMatches = 10`)
  - `BuildModel` + `TeamModel` + `FloorCa` + `BandBalance` + `GroupBalance` + `BalanceShift`
  - `CatchUpFactor` (`IntervalDays = 18`, `MatchesPerUpdate = 2.0`, `MaxCatchUp = 8`, `FirstRun` guard)
  - `Acc` (`AccDecay = 0.5`, `StreakNearDecay = 0.8`, direction reversal reset)
  - `Streak` (`StreakMult`, `StreakMult2`, `StreakQuality = 0.3`)
  - `RunCap` (`allowed + RunCapMargin = 1` after `RunCapMinApps = 8`)
  - `SeasonCap = 12`, `StarHard`, `Standing`, `AbsHard`, `UpBlockCa = 190`
  - `Reconcile` (end-of-season reconciliation, `ReconcileMinApps = 10`, `ReconcileRampStep = 0.02`)
  - `YoungPaTwoWay` (`PaDropMaxAge = 24`, `PaCutMode = 2`, `TrialNet` / `PaCut`), Ceiling Breakthrough,
    and `RollSeason` (`BadSeasonNet = -3`, 2 bad -> -2 PA, 3+ bad -> -3 PA)

Hard Invariant:
  - Real FM `CA` and player attributes are NEVER modified.
  - `virtual_season_net` is tracked purely in SQLite state and NEVER mixed with FM's natural CA changes.
"""
from __future__ import annotations

import copy
import math
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import date

from fmde.fmdy_pa import (
    FMDYSettings,
    LeagueModel,
    _band,
    balance_shift,
    build_league_model,
    with_europe,
)
from fmde.models import PlayerPAEvaluation, PlayerRecord, PosGroup, SeasonLeagueRecord


@dataclass
class PeriodWindow:
    apps: int
    minutes: int
    rating: float
    benched: bool = False
    injured: bool = False
    cont_apps: int = 0
    club_apps: int = 0
    cup_apps: int = 0
    cup_rating: float = 0.0


@dataclass
class PeriodicPlayerState:
    """Persistent per-player FMDY state across periodic updates within a career branch."""

    # Cumulative baseline from previous snapshot (for MakeWindow delta calculation)
    apps: int = 0
    minutes: int = 0
    rating_sum: float = 0.0
    cont_apps: int = 0
    club_apps: int = 0
    cup_apps: int = 0
    cup_rating_sum: float = 0.0
    club_uid: int | None = None

    # Rolling performance windows (newest first, max 4)
    windows: list[PeriodWindow] = field(default_factory=list)

    # FMDY accumulator, streak, and virtual season tracking
    acc: float = 0.0
    virtual_season_net: int = 0
    streak_count: int = 0
    streak_dir: int = 0
    streak_near: int = 0
    streak_sum: float = 0.0

    # Season-long expectation & league totals (for Reconcile and RunCap)
    season_exp_sum: float = 0.0
    season_exp_apps: int = 0
    season_league_apps: int = 0
    season_league_rating_sum: float = 0.0

    # PA sync & RollSeason state
    trial_net: int = 0
    pa_cut: int = 0
    season_pa_raised: int = 0
    bad_seasons: int = 0
    last_season_year: int | None = None
    last_reconcile_date: str | None = None


@dataclass
class PeriodicLeagueResult:
    evaluations: list[PlayerPAEvaluation]
    updated_states: dict[int, PeriodicPlayerState]
    window_days: int
    season_end: bool
    first_ever: bool
    reconciled_count: int


def make_window(
    rec: SeasonLeagueRecord,
    st: PeriodicPlayerState,
    s: FMDYSettings,
    *,
    is_baseline_only: bool = False,
) -> PeriodWindow | None:
    """Exact port of `Engine.MakeWindow` (Engine.cs:353-394) using cumulative snapshot deltas."""
    if is_baseline_only:
        return None
    # Intra-league club change (transfer/loan) resets cumulative baseline cleanly
    if st.club_uid is not None and rec.club_uid is not None and st.club_uid != rec.club_uid:
        return None

    apps = rec.league_apps - st.apps
    cont = max(0, rec.cont_apps - st.cont_apps)
    if apps < 0:
        return None  # Counter went backwards (transfer or new season) -> rebase
    if apps == 0 and cont == 0:
        return None  # Did not play in this window

    rating = 0.0
    if apps > 0:
        if rec.league_rating is None or rec.league_rating < 3.0:
            return None
        rating = (rec.league_rating * rec.league_apps - st.rating_sum) / apps
        if math.isnan(rating) or rating < 3.0 or rating > 10.0:
            return None

    minutes = max(0, rec.club_total_minutes - st.minutes)
    cup = 0
    cup_rating = 0.0
    if s.domestic_cup and rec.cup_apps > st.cup_apps and rec.cup_rating is not None and rec.cup_rating >= 3.0:
        cup = rec.cup_apps - st.cup_apps
        cup_rating = (rec.cup_rating * rec.cup_apps - st.cup_rating_sum) / cup
        if math.isnan(cup_rating) or cup_rating < 3.0 or cup_rating > 10.0:
            cup = 0
            cup_rating = 0.0

    club_apps = (rec.club_total_apps - st.club_apps) if (rec.club_total_apps > 0 and st.club_apps > 0) else (apps + cont + cup)
    benched = minutes > 0 and club_apps > 0 and (minutes / max(1, club_apps)) < s.benched_minutes_per_app

    return PeriodWindow(
        apps=apps,
        minutes=minutes,
        rating=rating,
        benched=benched,
        injured=False,
        cont_apps=cont,
        club_apps=max(1, club_apps),
        cup_apps=cup,
        cup_rating=cup_rating,
    )


def roll_season_state(st: PeriodicPlayerState, s: FMDYSettings) -> int:
    """Exact port of `Engine.RollSeason` (Engine.cs:1260-1280). Returns RollSeason PA drop (0, -2, -3)."""
    st.bad_seasons = (st.bad_seasons + 1) if st.virtual_season_net <= s.bad_season_net else 0
    pa_drop = (-3 if st.bad_seasons >= 3 else -2) if st.bad_seasons >= 2 else 0

    st.virtual_season_net = 0
    st.apps = 0
    st.minutes = 0
    st.rating_sum = 0.0
    st.cont_apps = 0
    st.club_apps = 0
    st.cup_apps = 0
    st.cup_rating_sum = 0.0
    st.acc = 0.0
    st.windows.clear()
    st.streak_count = 0
    st.streak_dir = 0
    st.streak_near = 0
    st.streak_sum = 0.0
    st.season_exp_sum = 0.0
    st.season_exp_apps = 0
    st.season_league_apps = 0
    st.season_league_rating_sum = 0.0
    st.season_pa_raised = 0
    return pa_drop


def run_periodic_league_update(
    league_records: list[tuple[PlayerRecord, SeasonLeagueRecord]],
    prev_states: dict[int, PeriodicPlayerState],
    *,
    current_date: date,
    prev_update_date: date | None,
    season_year: int,
    update_months: int = 2,
    season_end: bool = False,
    settings: FMDYSettings | None = None,
) -> PeriodicLeagueResult:
    """Run one faithful periodic FMDY update cycle in PA-ONLY mode.

    When `prev_update_date is None`, treats this as `first_ever = True` (no catch-up).
    If a player's `prev_state.last_season_year != season_year` and was previously tracked,
    automatically executes `roll_season_state` first.
    """
    s = copy.deepcopy(settings or FMDYSettings())
    first_ever = prev_update_date is None
    if prev_update_date is not None:
        window_days = max(1, (current_date - prev_update_date).days)
    else:
        season_start = date(current_date.year if current_date.month >= 7 else current_date.year - 1, 7, 1)
        window_days = max(30, (current_date - season_start).days)

    two_month = update_months >= 2
    work_states: dict[int, PeriodicPlayerState] = {}
    rollover_pa_drops: dict[int, int] = {}
    played_now: set[int] = set()

    # Step 1: Rollover (if new season) + MakeWindow from cumulative snapshot deltas
    for player, rec in league_records:
        st = copy.deepcopy(prev_states.get(player.uid, PeriodicPlayerState()))
        if st.last_season_year is not None and st.last_season_year != season_year:
            # Handle skipped seasons: if gap > 1, reset bad_seasons per FMDY
            if season_year - st.last_season_year > 1:
                st.bad_seasons = 0
            drop = roll_season_state(st, s)
            if drop < 0:
                rollover_pa_drops[player.uid] = drop
        st.last_season_year = season_year

        win = make_window(rec, st, s, is_baseline_only=False)
        if win is not None:
            if win.apps > 0:
                st.season_league_apps += win.apps
                st.season_league_rating_sum += win.rating * win.apps
            st.windows.insert(0, win)
            if len(st.windows) > 4:
                del st.windows[4:]
            played_now.add(player.uid)

        # Update cumulative baseline for next period
        st.apps = rec.league_apps
        st.minutes = rec.club_total_minutes
        st.rating_sum = (rec.league_rating * rec.league_apps) if (rec.league_rating is not None and rec.league_rating >= 3.0) else st.rating_sum
        st.cont_apps = rec.cont_apps
        st.club_apps = rec.club_total_apps
        if rec.cup_apps == 0 or (rec.cup_rating is not None and rec.cup_rating >= 3.0):
            st.cup_apps = rec.cup_apps
            st.cup_rating_sum = (rec.cup_rating * rec.cup_apps) if rec.cup_rating is not None else 0.0
        st.club_uid = rec.club_uid
        work_states[player.uid] = st

    # Step 2: Build FMDY LeagueModel (using real FM CA, read-only)
    model = build_league_model(league_records, s)

    @dataclass
    class _Proposal:
        player: PlayerRecord
        rec: SeasonLeagueRecord
        st: PeriodicPlayerState
        expected: float | None = None
        form: float | None = None
        diff: float | None = None
        league_diff: float | None = None
        matches: int = 0
        form_minutes: int = 0
        delta_ca_virtual: int = 0
        delta_pa: int = 0
        eligible: bool = False
        reasons: list[str] = field(default_factory=list)

    proposals: list[_Proposal] = []
    eligible_list: list[_Proposal] = []

    # Step 3: Evaluate each player over rolling windows (Engine.cs:397-503)
    for player, rec in league_records:
        st = work_states[player.uid]
        pr = _Proposal(player=player, rec=rec, st=st)
        proposals.append(pr)

        if player.is_retired or player.ca <= 0:
            pr.reasons.append("emekli veya geçersiz CA")
            continue
        if player.pa is None or player.pa <= 0 or player.pa > 200 or player.pa_range_code is not None:
            pr.reasons.append("özel/negatif PA (güvenli red)")
            continue

        # Apply RollSeason PA drop if triggered on season rollover
        if player.uid in rollover_pa_drops:
            drop = max(rollover_pa_drops[player.uid], player.ca - player.pa)
            if drop < 0:
                pr.delta_pa += drop
                pr.reasons.append(f"üst üste {st.bad_seasons} kötü sezon: PA {drop:+d}")

        if player.uid not in played_now or not st.windows:
            pr.reasons.append("bu dönemde oynamadı")
            continue
        if st.windows[0].benched:
            pr.reasons.append("bu dönem çoğunlukla yedek (<30 dk/maç)")
            continue

        w_sum = r_sum = league_full = cont_full = cup_full = 0.0
        league_credit = cup_credit = 0.0
        decay = 1.0
        for w in st.windows:
            if w.injured or w.benched:
                continue
            per_app = (w.minutes / max(1, w.club_apps)) if w.minutes > 0 else 90.0
            full = min(1.0, per_app / 75.0)
            wt = w.apps * full * decay
            r_sum += w.rating * wt
            w_sum += wt
            league_full += w.apps * full
            cont_full += w.cont_apps * full
            if s.domestic_cup and w.cup_apps > 0 and w.cup_rating >= 3.0:
                cw = w.cup_apps * full * s.cup_weight
                r_sum += w.cup_rating * cw * decay
                w_sum += cw * decay
                cup_credit += w.cup_apps * s.match_credit(per_app)
                cup_full += cw
            league_credit += w.apps * s.match_credit(per_app)
            pr.matches += w.apps
            pr.form_minutes += w.minutes
            decay *= s.window_decay
            if league_full + cont_full + cup_full >= s.form_matches:
                break

        if w_sum > 0:
            pr.form = r_sum / w_sum

        exp = model.expected(player.pos_group, min(player.ca, s.expect_cap_ca), rec.club_uid)
        if exp is None:
            pr.reasons.append("lig modeli kurulamadı")
            continue
        if rec.club_total_apps > 0 and rec.club_total_minutes > 0:
            exp -= s.minutes_expect_k * (s.minute_shortfall(rec.club_total_minutes, rec.club_total_apps) - model.mean_shortfall)

        pr.expected = exp
        if pr.form is not None:
            pr.diff = pr.league_diff = pr.form - exp

        # Continental blend
        if rec.cont_apps >= s.cont_min_apps and rec.cont_rating is not None and pr.league_diff is not None:
            c_exp = model.cont_expected(min(player.ca, s.expect_cap_ca))
            if c_exp is not None:
                c_diff = rec.cont_rating - c_exp
                cw = min(s.cont_weight * rec.cont_apps, w_sum * s.cont_max_share / (1.0 - s.cont_max_share))
                pr.diff = with_europe(pr.league_diff, max(1e-6, w_sum), cw, c_diff, None, s)

        total_credit = league_credit + cup_credit
        if total_credit < s.min_matches - 1e-9 or pr.form_minutes < s.min_minutes:
            pr.reasons.append(f"yetersiz dönem maç/dakika (kredi={total_credit:.1f}, dk={pr.form_minutes})")
            continue
        if league_full < s.min_league_matches or pr.diff is None:
            pr.reasons.append("yetersiz tam lig maçı")
            continue

        pr.eligible = True
        eligible_list.append(pr)

    # Three-layer FMDY balance (BandBalance -> GroupBalance -> BalanceShift)
    if s.band_balance and model.ca_sd > 0:
        bands: dict[int, list[_Proposal]] = defaultdict(list)
        for pr in eligible_list:
            bands[_band((pr.player.ca - model.all_stats[1]) / model.ca_sd)].append(pr)
        for members in bands.values():
            if len(members) < s.band_min_players:
                continue
            ds = sorted(m.diff for m in members if m.diff is not None)
            med = ds[len(ds) // 2]
            for m in members:
                m.diff -= med
                m.expected += med

    for grp in (PosGroup.GK, PosGroup.DEF, PosGroup.MID, PosGroup.ATT):
        if not (s.gk_balance if grp == PosGroup.GK else s.group_balance):
            continue
        members = [m for m in eligible_list if m.player.pos_group == grp]
        gs = balance_shift([m.diff for m in members if m.diff is not None], s, s.gk_balance_min)
        if gs != 0.0:
            for m in members:
                m.diff -= gs
                m.expected += gs

    ls = balance_shift([m.diff for m in eligible_list if m.diff is not None], s, 30)
    if ls != 0.0:
        for m in eligible_list:
            m.diff -= ls
            m.expected += ls

    # Step 4: Periodic Apply (Acc, Streak, CatchUpFactor, RunCap, SeasonCap=12, StarHard)
    for pr in eligible_list:
        p = pr.player
        st = pr.st
        diff = pr.diff
        assert diff is not None
        abs_d = abs(diff)
        if abs_d <= s.deadband:
            if not two_month and st.streak_count > 0 and st.streak_near + 1 < 2:
                st.streak_near += 1
                st.acc *= 0.8  # StreakNearDecay
            else:
                st.streak_count = 0
                st.streak_near = 0
                st.streak_sum = 0.0
                st.acc *= s.acc_decay
            pr.reasons.append("beklentiye yakın (ölü bölge)")
        else:
            strength = min(s.max_strength, (abs_d - s.deadband) / (s.full_diff - s.deadband))
            step = s.min_step + (1.0 - s.min_step) * strength
            up = diff > 0
            age = p.age if p.age is not None else 25
            step *= (s.age_up(age) if up else s.age_down(age)) * s.step_scale

            # Streak (Engine.cs:773-791)
            direction = 1 if up else -1
            if st.streak_count > 0 and st.streak_dir == direction:
                st.streak_count += 1
                st.streak_sum += abs_d
            else:
                st.streak_count = 1
                st.streak_dir = direction
                st.streak_sum = abs_d
            st.streak_near = 0
            mults = (1.0, 1.15, 1.30, 1.45) if two_month else (1.0, 1.10, 1.20, 1.30)
            streak = mults[min(st.streak_count, len(mults)) - 1] if (two_month or abs(st.virtual_season_net) < 4) else 1.0
            if two_month and st.streak_count >= 2:
                q = max(0.0, min(1.0, (st.streak_sum / st.streak_count - 0.12) / 0.10))
                streak *= 1.0 + q * 0.30
            if up and p.pa is not None and p.ca + 1 >= p.pa:
                streak = min(streak, 1.0)
            step *= streak

            # CatchUpFactor (Engine.cs:811-819)
            by_days = window_days / max(1, s.interval_days)
            by_apps = max(1.0, st.windows[0].apps / s.matches_per_update)
            catch_up_factor = 1.0 if first_ever else max(1.0, min(float(s.max_catch_up), min(by_days, by_apps)))
            catch_up = int(math.ceil(catch_up_factor - 1e-9))

            if (up and st.acc < 0) or ((not up) and st.acc > 0):
                st.acc = 0.0
            st.acc += (step if up else -step) * catch_up_factor

            # RunCap (Engine.cs:828-844)
            run_cap = 10**9
            if pr.rec.league_apps >= 8 and pr.expected is not None and pr.rec.league_rating is not None:
                sd = (pr.rec.league_rating - pr.expected) if up else -(pr.rec.league_rating - pr.expected)
                allowed_rc = (1 + int(math.floor((sd - s.deadband) / s.reconcile_ramp_step))) if sd > s.deadband else 1
                run_cap = allowed_rc + 1  # RunCapMargin = 1

            league_hard = (1.0 - s.standing((p.ca - model.all_stats[1]) / model.ca_sd)) if model.ca_sd > 0 else 0.0
            star_hard_v = max(league_hard, s.abs_hard(p.ca))

            changes = 0
            while changes < catch_up:
                chg = 1 if st.acc > 0 else -1
                net = st.virtual_season_net + pr.delta_ca_virtual
                away = net == 0 or (1 if net > 0 else -1) == chg
                need = s.season_need(abs(net)) if away else 1.0
                if chg > 0 and p.ca >= s.up_block_ca:
                    st.acc = 0.0
                    pr.reasons.append(f"CA {s.up_block_ca}+: artış kapalı")
                    break
                if chg > 0:
                    h_up = max(league_hard, s.abs_hard_up(p.ca))
                    n_next = abs(net + chg)
                    hard = s.star_hard_2_high if (n_next == 2 and p.ca >= 180) else s.star_hard(n_next)
                    if h_up > 0:
                        need *= 1.0 + h_up * hard
                elif star_hard_v > 0:
                    need *= 1.0 + star_hard_v * s.star_hard(abs(net + chg))

                if abs(st.acc) < need:
                    if changes == 0:
                        pr.reasons.append(f"birikim ({abs(st.acc):.2f}/{need:.2f})")
                    break
                if abs(net + chg) > s.season_cap:
                    st.acc = chg * need * 0.99
                    pr.reasons.append("sezon tavanına ulaştı (SeasonCap=12)")
                    break
                if (1 if (net + chg) > 0 else -1) == chg and abs(net + chg) > run_cap:
                    st.acc = chg * min(abs(st.acc), need * 0.9)
                    pr.reasons.append("sezon içi tavan (RunCap)")
                    break

                # Ceiling breakthrough PA rise (Engine.cs:894-904)
                eff_pa = (p.pa or 200) + pr.delta_pa
                if chg > 0 and (p.ca + pr.delta_ca_virtual + 1) > eff_pa:
                    if eff_pa < 200:
                        pr.delta_pa += 1
                        st.season_pa_raised += 1
                        if age <= s.pa_drop_max_age:
                            st.pa_cut -= 1
                        pr.reasons.append("tavan kırılımı: PA +1")
                    else:
                        st.acc = 0.5
                        break

                st.acc -= chg * need
                pr.delta_ca_virtual += chg
                changes += 1

        # Record season-long expectation & update virtual_season_net
        if pr.expected is not None and st.windows and st.windows[0].apps > 0:
            st.season_exp_sum += pr.expected * st.windows[0].apps
            st.season_exp_apps += st.windows[0].apps
        st.virtual_season_net += pr.delta_ca_virtual

    # Step 5: Season-End Reconcile (Engine.cs:515-590)
    reconciled_cnt = 0
    if season_end:
        for pr in proposals:
            p = pr.player
            st = pr.st
            if p.ca <= 0 or p.pa is None or pr.expected is None:
                continue
            sl_apps = st.season_league_apps if st.season_league_apps > pr.rec.league_apps else pr.rec.league_apps
            sl_rat = (st.season_league_rating_sum / st.season_league_apps) if st.season_league_apps > pr.rec.league_apps else (pr.rec.league_rating or 0.0)
            if sl_apps < s.reconcile_min_apps or sl_rat < 3.0:
                continue
            exp_season = (st.season_exp_sum / st.season_exp_apps) if st.season_exp_apps > 0 else pr.expected
            season_diff = sl_rat - exp_season
            net = st.virtual_season_net
            target = net
            if abs(season_diff) <= s.deadband:
                target = max(-1, min(1, net))
                if season_diff >= s.reconcile_sign_band and target < 0:
                    target = 0
                elif season_diff <= -s.reconcile_sign_band and target > 0:
                    target = 0
            elif season_diff > 0 and net < 0:
                target = 0
            elif season_diff < 0 and net > 0:
                target = 0
            if abs(season_diff) > s.deadband and (1 if target > 0 else (-1 if target < 0 else 0)) == (1 if season_diff > 0 else -1):
                allowed = 1 + int(math.floor((abs(season_diff) - s.deadband) / s.reconcile_ramp_step))
                if abs(target) > allowed:
                    target = (1 if target > 0 else -1) * allowed
            fix = target - net
            if fix != 0:
                if fix > 0 and p.ca >= s.up_block_ca:
                    fix = 0
                if fix != 0:
                    pr.delta_ca_virtual += fix
                    st.virtual_season_net += fix
                    st.acc = 0.0
                    st.last_reconcile_date = current_date.isoformat()
                    reconciled_cnt += 1
                    pr.reasons.append(f"sezon sonu uzlaştırma ({fix:+d})")

    # Step 6: Step 3c Young Two-Way PA Sync (Engine.cs:254-280)
    evaluations: list[PlayerPAEvaluation] = []
    for pr in proposals:
        p = pr.player
        st = pr.st
        age = p.age if p.age is not None else 25
        if p.pa is not None and 1 <= p.pa <= 200 and p.ca > 0 and not p.is_retired:
            young = age <= s.pa_drop_max_age
            if s.pa_cut_mode == 2 and young:
                st.trial_net += pr.delta_ca_virtual
                desired = -st.trial_net if s.young_pa_two_way else max(0, -st.trial_net)
                adj = st.pa_cut - desired
                cur_pa = p.pa + pr.delta_pa
                if adj < 0:
                    adj = -min(-adj, max(0, cur_pa - p.ca))
                else:
                    adj = min(adj, 200 - cur_pa)
                if adj != 0:
                    pr.delta_pa += adj
                    st.pa_cut -= adj
                    pr.reasons.append(f"genç iki yönlü PA ({adj:+d})")

        # Final hard PA-ONLY clamp: 1 <= new_pa <= 200 and new_pa >= ca
        if p.pa is not None and 1 <= p.pa <= 200 and p.ca > 0:
            new_pa = max(p.ca, min(200, p.pa + pr.delta_pa))
            final_delta = new_pa - p.pa
        else:
            new_pa = p.pa
            final_delta = 0

        status = (
            "skipped"
            if not pr.eligible and final_delta == 0
            else ("evaluated_up" if final_delta > 0 else ("evaluated_down" if final_delta < 0 else "evaluated_unchanged"))
        )
        evaluations.append(
            PlayerPAEvaluation(
                uid=p.uid,
                unique_id=p.unique_id,
                name=p.name,
                age=p.age,
                club_name=pr.rec.club_name or p.club_name,
                pos_group=p.pos_group,
                is_newgen=p.is_newgen,
                season_year=season_year,
                competition_ref=pr.rec.competition_ref,
                is_active_league=pr.rec.is_active_league,
                ca=p.ca,
                old_pa=p.pa,
                new_pa=new_pa,
                delta_pa=final_delta,
                virtual_season_net=st.virtual_season_net,
                league_apps=pr.rec.league_apps,
                league_minutes=pr.rec.league_minutes,
                league_rating=round(pr.rec.league_rating, 3) if pr.rec.league_rating is not None else None,
                expected_rating=round(pr.expected, 4) if pr.expected is not None else None,
                diff=round(pr.diff, 4) if pr.diff is not None else None,
                status=status,
                reason="; ".join(pr.reasons) if pr.reasons else "dönemsel değerlendirme",
            )
        )

    return PeriodicLeagueResult(
        evaluations=evaluations,
        updated_states=work_states,
        window_days=window_days,
        season_end=season_end,
        first_ever=first_ever,
        reconciled_count=reconciled_cnt,
    )
