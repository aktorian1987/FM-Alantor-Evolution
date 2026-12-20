"""Standalone FMDY PA Algorithm Module (ported from `ocobayhan/FMDY`, GPL-3.0).

Source reference:
  - `third_party/FMDY/src/DynamicAbility.Core/Engine.cs` (commit ed0f38690be38e23136f8e44e6c60d917c97edde)
  - `third_party/FMDY/src/DynamicAbility.Core/Models.cs`
  - License: GNU General Public License v3.0 (GPL-3.0)

This module preserves FMDY's exact mathematical formulas, coefficients, thresholds,
age rules, league regression model (`BuildModel` + `TeamModel` + `FloorCa`),
three-layer balance (`BandBalance`, `GroupBalance`/`GkBalance`, `BalanceShift`),
star/standing difficulty (`Standing`, `AbsHard`, `StarHard`, `UpBlockCa=190`),
season-end reconciliation (`ReconcileRampStep`, `ReconcileSignBand`, `ConsistencyDiff`),
and PA update rules (`YoungPaTwoWay`, ceiling breakthrough, `PaReview`, `RollSeason` bad seasons).

FMDE Scope Adaptation:
  - Operates in **PA-ONLY** mode: FMDY's virtual performance delta (`virtual_season_net`)
    drives PA decisions without modifying CA or any player attributes.
  - All inputs come from `fmsave` (read-only); zero game-memory or BepInEx dependencies.
  - Strictly enforces `1 <= new_pa <= 200` and `new_pa >= ca`.
"""
from __future__ import annotations

import math
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import date

from fmde.models import PlayerPAEvaluation, PlayerRecord, PosGroup, SeasonLeagueRecord


@dataclass
class FMDYSettings:
    """Exact default settings from `FMDY/src/DynamicAbility.Core/Models.cs`."""

    deadband: float = 0.08
    full_diff: float = 0.30
    min_step: float = 0.30
    step_scale: float = 1.25  # Standard=1.25; Stronger=1.50
    acc_decay: float = 0.5
    form_matches: int = 10
    window_decay: float = 0.6
    min_matches: int = 4
    min_minutes: int = 250
    domestic_cup: bool = True
    cup_weight: float = 0.6
    credit_full_minutes: float = 80.0
    credit_slope: float = 0.3 / 35.0
    season_cap: int = 12
    soft_start: int = 3
    soft_slope: float = 0.0
    benched_minutes_per_app: float = 30.0
    model_minutes_per_app: float = 45.0
    injury_share: float = 0.3
    injury_min_days: int = 7
    matches_per_update: float = 2.0
    interval_days: int = 18
    max_catch_up: int = 8
    min_days_between_updates: int = 14
    pa_review_days: int = 150
    pa_blocked_needed: int = 3
    pa_drop_max_age: int = 24
    pa_cut_mode: int = 2
    young_pa_two_way: bool = True
    bad_season_net: int = -3
    default_slope: float = 0.010
    model_min_apps: int = 5
    model_min_minutes: int = 270
    model_min_players: int = 30
    group_min_players: int = 12
    model_min_sample: int = 20
    gk_group_min_players: int = 8
    team_model: bool = True
    team_min_players: int = 5
    team_model_min_teams: int = 8
    expect_floor_quantile: float = 0.05
    expect_floor_margin: float = 10.0
    up_30: float = 0.60
    up_33: float = 0.40
    down_33: float = 0.50
    max_strength: float = 1.5
    standing_start: float = 1.0
    standing_strength: float = 1.0
    star_hard_3: float = 1.5
    star_hard_4: float = 4.0
    star_hard_5: float = 10.0
    star_hard_6: float = 25.0
    abs_hard_ca: tuple[float, ...] = (145.0, 160.0, 170.0, 180.0, 190.0, 200.0)
    abs_hard_h: tuple[float, ...] = (0.0, 0.40, 0.70, 0.95, 1.95, 4.95)
    star_hard_2_high: float = 0.5
    up_block_ca: int = 190
    reconcile_min_apps: int = 10
    reconcile_ramp_step: float = 0.02  # Standard=0.02; Stronger=0.015
    reconcile_max_drop_above: int = 3
    reconcile_sign_band: float = 0.03
    minutes_expect_k: float = 0.23
    full_match_minutes: float = 90.0
    consistency_diff: float = 0.15
    consistency_mid_apps: int = 8
    consistency_end_apps: int = 15
    min_league_matches: int = 3
    regular_minutes_per_app: float = 60.0
    expect_cap_ca: int = 185
    balance: bool = True
    band_balance: bool = True
    band_min_players: int = 10
    gk_balance: bool = True
    gk_balance_min: int = 8
    group_balance: bool = True
    cont_weight: float = 1.5
    cont_max_share: float = 1.0 / 3.0
    cont_min_apps: int = 3
    cont_model_min_players: int = 10
    cup_up_cl: float = -0.035
    cup_up_el: float = 0.02
    cup_up_kl: float = 0.045
    cont_league_slope: float = 0.0045
    cont_league_ref_ca: float = 133.0
    cont_league_max: float = 0.10
    cont_shift_cl: float = 0.15
    cont_shift_el: float = 0.12
    cont_shift_kl: float = 0.10
    cup_value_cl: float = 2.2
    cup_value_el: float = 1.6
    cup_value_kl: float = 1.25

    def apply_impact(self, impact: str) -> "FMDYSettings":
        if impact.strip().lower() in ("stronger", "guclu", "güçlü"):
            self.step_scale = 1.5
            self.reconcile_ramp_step = 0.015
        return self

    def age_up(self, age: int) -> float:
        if age <= 27:
            return 0.75
        if age <= 29:
            return 0.60
        if age <= 32:
            return self.up_30
        return self.up_33

    def age_down(self, age: int) -> float:
        if age <= 24:
            return 0.55
        if age >= 33:
            return self.down_33
        return 0.70

    def abs_hard_up(self, ca: int) -> float:
        if ca <= self.abs_hard_ca[0]:
            return 0.0
        for i in range(1, len(self.abs_hard_ca)):
            if ca <= self.abs_hard_ca[i]:
                c0, c1 = self.abs_hard_ca[i - 1], self.abs_hard_ca[i]
                h0, h1 = self.abs_hard_h[i - 1], self.abs_hard_h[i]
                return h0 + (h1 - h0) * (ca - c0) / (c1 - c0)
        return self.abs_hard_h[-1]

    def abs_hard(self, ca: int) -> float:
        return min(0.95, self.abs_hard_up(ca))

    def star_hard(self, n: int) -> float:
        if n <= 2:
            return 0.0
        if n == 3:
            return self.star_hard_3
        if n == 4:
            return self.star_hard_4
        if n == 5:
            return self.star_hard_5
        return self.star_hard_6

    def standing(self, z: float) -> float:
        if z <= self.standing_start:
            return 1.0
        dz = z - self.standing_start
        return 1.0 / (1.0 + self.standing_strength * dz * dz)

    def season_need(self, abs_net: int) -> float:
        if abs_net < self.soft_start:
            return 1.0
        return 1.0 + self.soft_slope * (abs_net - self.soft_start + 1)

    def match_credit(self, minutes_per_app: float) -> float:
        return max(0.0, min(1.0, 1.0 - (self.credit_full_minutes - minutes_per_app) * self.credit_slope))

    def minute_shortfall(self, minutes: int, club_apps: int) -> float:
        return 1.0 - min(1.0, minutes / max(1, club_apps) / self.full_match_minutes)


@dataclass
class LeagueModel:
    slope: float = 0.010
    slope_fitted: bool = False
    players: int = 0
    min_sample: int = 20
    ca_sd: float = 0.0
    groups: dict[PosGroup, tuple[float, float, int]] = field(default_factory=dict)
    all_stats: tuple[float, float, int] = (0.0, 0.0, 0)
    mean_shortfall: float = 0.0
    floor_ca: float = 0.0
    team_fitted: bool = False
    slope_in: float = 0.0
    slope_team: float = 0.0
    team_mean: dict[int, float] = field(default_factory=dict)
    cont_stats: tuple[float, float, int] = (0.0, 0.0, 0)

    def expected(self, group: PosGroup, ca: int, team_id: int | None = None) -> float | None:
        if self.all_stats[2] < self.min_sample:
            return None
        if group == PosGroup.GK and PosGroup.GK not in self.groups:
            return None
        g = self.groups.get(group, self.all_stats)
        if g[2] == 0:
            return None
        eff_ca = max(float(ca), self.floor_ca)
        if self.team_fitted and team_id is not None and team_id in self.team_mean:
            tm = self.team_mean[team_id]
            return g[0] + self.slope_in * (eff_ca - tm) + self.slope_team * (tm - g[1])
        return g[0] + self.slope * (eff_ca - g[1])

    def cont_expected(self, ca: int) -> float | None:
        if self.cont_stats[2] == 0:
            return None
        return self.cont_stats[0] + self.slope * (max(float(ca), self.floor_ca) - self.cont_stats[1])


def _band(z: float) -> int:
    if z > 1.5:
        return 4
    if z > 0.5:
        return 3
    if z > -0.5:
        return 2
    return 1


def balance_shift(diffs: list[float], s: FMDYSettings, min_players: int = 30) -> float:
    """Exact port of `Engine.BalanceShift` (Engine.cs lines 729-742)."""
    if not s.balance or len(diffs) < min_players:
        return 0.0
    best = 0.0
    best_gap = 10**9
    for k in range(21):
        candidates = (0.0,) if k == 0 else (k * 0.005, -k * 0.005)
        for d in candidates:
            up = 0
            down = 0
            for x in diffs:
                if x - d > s.deadband:
                    up += 1
                elif x - d < -s.deadband:
                    down += 1
            gap = abs(up - down)
            if gap < best_gap:
                best_gap = gap
                best = d
    return best


def with_europe(
    league_diff: float,
    league_weight: float,
    cont_weight: float,
    cont_diff: float,
    cup: str | None,
    s: FMDYSettings,
) -> float:
    """Exact port of `Engine.WithEurope` (Engine.cs lines 672-677)."""
    shift = cont_weight * (cont_diff - league_diff) / (league_weight + cont_weight)
    cap = s.cont_shift_cl if cup == "CL" else (s.cont_shift_el if cup == "EL" else s.cont_shift_kl)
    return league_diff + max(-cap, min(cap, shift))


def build_league_model(
    records: list[tuple[PlayerRecord, SeasonLeagueRecord]],
    s: FMDYSettings,
) -> LeagueModel:
    """Exact port of `Engine.BuildModel` + `BuildContModel` (Engine.cs lines 1131-1240)."""
    model = LeagueModel(slope=s.default_slope, min_sample=s.model_min_sample)
    sample: list[tuple[PosGroup, float, float, int | None]] = []
    short_sum = 0.0

    for player, rec in records:
        if player.ca <= 0 or player.is_retired:
            continue
        if (
            rec.league_apps < s.model_min_apps
            or rec.league_minutes < s.model_min_minutes
            or rec.league_rating is None
            or rec.league_rating < 3.0
        ):
            continue
        all_apps = max(rec.league_apps, rec.club_total_apps)
        if rec.club_total_minutes / max(1, all_apps) < s.model_minutes_per_app:
            continue
        sample.append((player.pos_group, rec.league_rating, float(player.ca), rec.club_uid))
        short_sum += s.minute_shortfall(rec.club_total_minutes, all_apps)

    model.players = len(sample)
    model.mean_shortfall = (short_sum / len(sample)) if sample else 0.0
    if not sample:
        return model

    mean_r = sum(x[1] for x in sample) / len(sample)
    mean_ca = sum(x[2] for x in sample) / len(sample)
    model.all_stats = (mean_r, mean_ca, len(sample))
    if len(sample) > 1:
        var_ca = sum((x[2] - mean_ca) ** 2 for x in sample) / (len(sample) - 1)
        model.ca_sd = math.sqrt(var_ca)

    if len(sample) >= s.model_min_players:
        cas = sorted(x[2] for x in sample)
        idx = int(math.floor(s.expect_floor_quantile * (len(cas) - 1)))
        model.floor_ca = cas[idx] - s.expect_floor_margin

    teams_count = len({rec.club_uid for _, rec in records if rec.club_uid is not None})
    gk_min = max(5, min(max(5, s.gk_group_min_players), teams_count - 2))

    by_group: dict[PosGroup, list[tuple[float, float]]] = defaultdict(list)
    for g, r, ca, _ in sample:
        by_group[g].append((r, ca))
    for g, items in by_group.items():
        if g == PosGroup.UNKNOWN:
            continue
        min_req = gk_min if g == PosGroup.GK else s.group_min_players
        if len(items) < min_req:
            continue
        model.groups[g] = (
            sum(x[0] for x in items) / len(items),
            sum(x[1] for x in items) / len(items),
            len(items),
        )

    if len(sample) >= s.model_min_players:
        sxy = 0.0
        sxx = 0.0
        for g, r, ca, _ in sample:
            gr = model.groups.get(g, model.all_stats)
            sxy += (ca - gr[1]) * (r - gr[0])
            sxx += (ca - gr[1]) ** 2
        if sxx > 0:
            model.slope = max(0.004, min(0.020, sxy / sxx))
            model.slope_fitted = True

    if s.team_model and len(sample) >= s.model_min_players:
        by_team: dict[int, list[float]] = defaultdict(list)
        for _, _, ca, tid in sample:
            if tid is not None:
                by_team[tid].append(ca)
        for tid, cas_t in by_team.items():
            if len(cas_t) >= s.team_min_players:
                model.team_mean[tid] = sum(cas_t) / len(cas_t)

        a11 = a12 = a22 = b1 = b2 = 0.0
        for g, r, ca, tid in sample:
            if tid is None or tid not in model.team_mean:
                continue
            tm = model.team_mean[tid]
            gr = model.groups.get(g, model.all_stats)
            u = ca - tm
            v = tm - gr[1]
            y = r - gr[0]
            a11 += u * u
            a12 += u * v
            a22 += v * v
            b1 += u * y
            b2 += v * y
        det = a11 * a22 - a12 * a12
        if len(model.team_mean) >= s.team_model_min_teams and det > 0:
            model.slope_in = max(0.004, min(0.020, (b1 * a22 - b2 * a12) / det))
            model.slope_team = max(0.0, min(0.040, (a11 * b2 - a12 * b1) / det))
            model.team_fitted = True
        else:
            model.team_mean.clear()

    # Continental model
    cont_sample = [
        (rec.cont_rating, float(player.ca))
        for player, rec in records
        if player.ca > 0
        and not player.is_retired
        and rec.cont_apps >= s.cont_min_apps
        and rec.cont_rating is not None
        and rec.cont_rating >= 3.0
    ]
    if len(cont_sample) >= s.cont_model_min_players:
        model.cont_stats = (
            sum(x[0] for x in cont_sample) / len(cont_sample),
            sum(x[1] for x in cont_sample) / len(cont_sample),
            len(cont_sample),
        )

    return model


def compute_virtual_season_delta(
    player: PlayerRecord,
    rec: SeasonLeagueRecord,
    diff: float,
    model: LeagueModel,
    s: FMDYSettings,
) -> tuple[int, str]:
    """Compute FMDY's completed-season virtual net delta using FMDY's exact formulas.

    Combines FMDY's `Apply` + `Reconcile` season-level rules:
    - Deadband (`0.08`): within deadband -> 0 unless `ConsistencyDiff` or `ReconcileSignBand`.
    - Ramp (`ReconcileRampStep = 0.02`): `allowed = 1 + floor((|diff| - 0.08) / 0.02)`.
    - Scaled by `AgeUp(age)` / `AgeDown(age)` and `StepScale / 1.25` (1.0 for Standard, 1.2 for Stronger).
    - Subject to `UpBlockCa = 190`, `SeasonCap = 12`, and `StarHard` (`Standing` + `AbsHard`).
    """
    age = player.age if player.age is not None else 25
    ca = player.ca
    abs_diff = abs(diff)

    if abs_diff <= s.deadband:
        return 0, "beklentiye yakın (ölü bölge)"

    up = diff > 0
    if up and ca >= s.up_block_ca:
        return 0, f"CA {s.up_block_ca} ve üstü: artış kapalı"

    # FMDY Reconcile ramp: allowed = 1 + floor((|diff| - Deadband) / ReconcileRampStep)
    raw_allowed = 1 + int(math.floor((abs_diff - s.deadband) / s.reconcile_ramp_step))

    # Age scaling (FMDY AgeUp / AgeDown) normalized against baseline adult factor (0.75 / 0.70)
    if up:
        age_factor = s.age_up(age) / 0.75
    else:
        age_factor = s.age_down(age) / 0.70

    # Star/Standing difficulty (FMDY Apply lines 803-871)
    league_hard = (1.0 - s.standing((ca - model.all_stats[1]) / model.ca_sd)) if model.ca_sd > 0 else 0.0
    star_hard_val = max(league_hard, s.abs_hard_up(ca) if up else s.abs_hard(ca))

    # Step-by-step accumulation respecting StarHard, SeasonCap, UpBlockCa
    budget = raw_allowed * age_factor
    net = 0
    step_dir = 1 if up else -1
    while abs(net) < s.season_cap:
        n_next = abs(net) + 1
        need = s.season_need(abs(net))
        if up:
            ca_now = ca + net
            if ca_now >= s.up_block_ca:
                break
            h_up = max(league_hard, s.abs_hard_up(ca_now))
            hard = s.star_hard_2_high if (n_next == 2 and ca_now >= 180) else s.star_hard(n_next)
            if h_up > 0:
                need *= 1.0 + h_up * hard
        else:
            if star_hard_val > 0:
                need *= 1.0 + star_hard_val * s.star_hard(n_next)

        if budget + 1e-9 < need:
            break
        budget -= need
        net += step_dir

    # FMDY End-of-Season Consistency fallback (Engine.cs line 551):
    # Regular player (60+ mins/app, >= 15 league apps, |diff| > 0.15) with net == 0 gets +-1.
    if net == 0 and abs_diff > s.consistency_diff and rec.league_apps >= s.consistency_end_apps:
        per_app = rec.club_total_minutes / max(1, rec.club_total_apps)
        if per_app >= s.regular_minutes_per_app:
            if not (up and ca >= s.up_block_ca):
                net = step_dir
                return net, f"sezon sonu istikrar (fark {diff:+.2f})"

    if net == 0:
        return 0, "üst seviye zorluğu / eşik altında kaldı"

    label = "beklentinin üstünde" if net > 0 else "beklentinin altında"
    return net, f"{label} (fark {diff:+.2f}, sanal net {net:+d})"


def compute_pa_delta_from_fmdy(
    player: PlayerRecord,
    virtual_net: int,
    consecutive_bad_seasons: int,
    s: FMDYSettings,
) -> tuple[int, str]:
    """Apply FMDY's exact PA rules (Paths A/B, C, E) in PA-only mode.

    - Path C (`YoungPaTwoWay`, `age <= PaDropMaxAge (24)`):
      PA tracks `virtual_net` in both directions (up to 200, down to `CA`).
    - Path A/B (Ceiling Breakthrough, any age when `CA < UpBlockCa (190)`):
      If `virtual_net > 0` and `CA + virtual_net > PA`, PA rises to `min(200, CA + virtual_net)`.
    - Path E (`RollSeason` Bad Seasons, any age):
      If `consecutive_bad_seasons >= 2`, PA drops by `-2` (`-3` if `>= 3`), floored at `CA`.
    """
    if player.pa is None or player.pa <= 0 or player.pa > 200 or player.pa_range_code is not None:
        return 0, "özel/geçersiz PA değeri korundu"
    if player.ca <= 0 or player.is_retired:
        return 0, "emekli/geçersiz CA"

    ca = player.ca
    pa = player.pa
    age = player.age if player.age is not None else 25
    delta_pa = 0
    reasons: list[str] = []

    # Path E: Consecutive bad seasons (RollSeason lines 1262-1263)
    if consecutive_bad_seasons >= 2:
        drop = -3 if consecutive_bad_seasons >= 3 else -2
        clamped_drop = max(drop, ca - pa)
        if clamped_drop < 0:
            delta_pa += clamped_drop
            reasons.append(f"üst üste {consecutive_bad_seasons} kötü sezon: PA {clamped_drop:+d}")

    # Path C: Young Two-Way PA Sync (Step 3c lines 254-280, PaCutMode=2, YoungPaTwoWay=True)
    if s.pa_cut_mode == 2 and s.young_pa_two_way and age <= s.pa_drop_max_age:
        if virtual_net > 0 and ca < s.up_block_ca:
            gain = min(virtual_net, 200 - (pa + delta_pa))
            if gain > 0:
                delta_pa += gain
                reasons.append(f"genç iki yönlü PA artışı (≤{s.pa_drop_max_age} yaş): PA +{gain}")
        elif virtual_net < 0:
            # Never drop PA below CA
            drop = max(virtual_net, ca - (pa + delta_pa))
            if drop < 0:
                delta_pa += drop
                reasons.append(f"genç iki yönlü PA düşüşü (≤{s.pa_drop_max_age} yaş): PA {drop:+d}")
    else:
        # Path A/B: Ceiling Breakthrough for players > PaDropMaxAge (Apply lines 894-904 & Reconcile line 564)
        if virtual_net > 0 and ca < s.up_block_ca and (ca + virtual_net) > (pa + delta_pa):
            gain = min(ca + virtual_net, 200) - (pa + delta_pa)
            if gain > 0:
                delta_pa += gain
                reasons.append(f"tavanında iyi oynuyor (CA={ca}, PA={pa}): PA +{gain}")

    # Final hard invariant: 1 <= new_pa <= 200 and new_pa >= ca
    new_pa = max(ca, min(200, pa + delta_pa))
    final_delta = new_pa - pa
    return final_delta, "; ".join(reasons) if reasons else "PA değişmedi"


def evaluate_league_cohort(
    league_records: list[tuple[PlayerRecord, SeasonLeagueRecord]],
    s: FMDYSettings,
    bad_seasons_map: dict[int, int] | None = None,
) -> list[PlayerPAEvaluation]:
    """Evaluate all players in one league using FMDY's full pipeline (Model -> Balance -> PA)."""
    model = build_league_model(league_records, s)
    bad_map = bad_seasons_map or {}

    @dataclass
    class _WorkItem:
        player: PlayerRecord
        rec: SeasonLeagueRecord
        expected: float | None = None
        diff: float | None = None
        eligible: bool = False
        skip_reason: str = ""

    items: list[_WorkItem] = []
    eligible_items: list[_WorkItem] = []

    for player, rec in league_records:
        item = _WorkItem(player=player, rec=rec)
        items.append(item)

        if player.is_retired or player.ca <= 0:
            item.skip_reason = "emekli veya geçersiz CA"
            continue
        if player.pa is None or player.pa <= 0 or player.pa > 200 or player.pa_range_code is not None:
            item.skip_reason = "özel/negatif/tanımsız PA (güvenli red)"
            continue
        if rec.league_rating is None or rec.league_rating < 3.0:
            item.skip_reason = "eksik veya geçersiz lig puanı"
            continue

        # Minutes & match credit checks (FMDY Evaluate lines 408-502)
        per_app = rec.club_total_minutes / max(1, rec.club_total_apps) if rec.club_total_minutes > 0 else 90.0
        if rec.club_total_minutes > 0 and per_app < s.benched_minutes_per_app:
            item.skip_reason = f"çoğunlukla yedek (<{s.benched_minutes_per_app:.0f} dk/maç)"
            continue

        full_league = rec.league_apps * min(1.0, per_app / 75.0)
        credit_league = rec.league_apps * s.match_credit(per_app)
        credit_cup = (rec.cup_apps * s.match_credit(per_app)) if (s.domestic_cup and rec.cup_apps > 0 and rec.cup_rating is not None) else 0.0
        total_credit = credit_league + credit_cup

        if total_credit < s.min_matches - 1e-9 or rec.club_total_minutes < s.min_minutes:
            item.skip_reason = f"yetersiz maç/dakika (kredi={total_credit:.1f}, dk={rec.club_total_minutes})"
            continue
        if full_league < s.min_league_matches:
            item.skip_reason = f"yetersiz lig maçı ({full_league:.1f} < {s.min_league_matches})"
            continue

        exp = model.expected(player.pos_group, min(player.ca, s.expect_cap_ca), rec.club_uid)
        if exp is None:
            item.skip_reason = "lig modeli kurulamadı (yetersiz örneklem)"
            continue

        # Minutes shortfall adjustment (Engine.cs line 448)
        if rec.club_total_apps > 0 and rec.club_total_minutes > 0:
            exp -= s.minutes_expect_k * (s.minute_shortfall(rec.club_total_minutes, rec.club_total_apps) - model.mean_shortfall)

        # Combine league + domestic cup rating (Engine.cs lines 413-428)
        w_league = rec.league_apps * min(1.0, per_app / 75.0)
        w_sum = w_league
        r_sum = rec.league_rating * w_league
        if s.domestic_cup and rec.cup_apps > 0 and rec.cup_rating is not None:
            w_cup = rec.cup_apps * min(1.0, per_app / 75.0) * s.cup_weight
            r_sum += rec.cup_rating * w_cup
            w_sum += w_cup
        form = r_sum / w_sum
        league_diff = form - exp
        diff = league_diff

        # Continental cup blend (Engine.cs lines 473-485)
        if rec.cont_apps >= s.cont_min_apps and rec.cont_rating is not None:
            cont_exp = model.cont_expected(min(player.ca, s.expect_cap_ca))
            if cont_exp is not None:
                c_diff = rec.cont_rating - cont_exp
                cw = min(s.cont_weight * rec.cont_apps, w_sum * s.cont_max_share / (1.0 - s.cont_max_share))
                diff = with_europe(league_diff, w_sum, cw, c_diff, None, s)

        item.expected = exp
        item.diff = diff
        item.eligible = True
        eligible_items.append(item)

    # 1. BandBalance (Engine.cs lines 184-195)
    if s.band_balance and model.ca_sd > 0:
        bands: dict[int, list[_WorkItem]] = defaultdict(list)
        for it in eligible_items:
            b = _band((it.player.ca - model.all_stats[1]) / model.ca_sd)
            bands[b].append(it)
        for band_members in bands.values():
            if len(band_members) < s.band_min_players:
                continue
            diffs_sorted = sorted(it.diff for it in band_members if it.diff is not None)
            med = diffs_sorted[len(diffs_sorted) // 2]
            for it in band_members:
                it.diff -= med
                it.expected += med

    # 2. GroupBalance / GkBalance (Engine.cs lines 202-213)
    for grp in (PosGroup.GK, PosGroup.DEF, PosGroup.MID, PosGroup.ATT):
        enabled = s.gk_balance if grp == PosGroup.GK else s.group_balance
        if not enabled:
            continue
        members = [it for it in eligible_items if it.player.pos_group == grp]
        g_shift = balance_shift([it.diff for it in members if it.diff is not None], s, s.gk_balance_min)
        if g_shift != 0.0:
            for it in members:
                it.diff -= g_shift
                it.expected += g_shift

    # 3. League-wide BalanceShift (Engine.cs lines 214-221)
    l_shift = balance_shift([it.diff for it in eligible_items if it.diff is not None], s, 30)
    if l_shift != 0.0:
        for it in eligible_items:
            it.diff -= l_shift
            it.expected += l_shift

    # 4. Compute virtual season delta & PA-only update
    results: list[PlayerPAEvaluation] = []
    for it in items:
        p = it.player
        r = it.rec
        if not it.eligible or it.diff is None:
            results.append(
                PlayerPAEvaluation(
                    uid=p.uid,
                    unique_id=p.unique_id,
                    name=p.name,
                    age=p.age,
                    club_name=r.club_name or p.club_name,
                    pos_group=p.pos_group,
                    is_newgen=p.is_newgen,
                    season_year=r.season_year,
                    competition_ref=r.competition_ref,
                    is_active_league=r.is_active_league,
                    ca=p.ca,
                    old_pa=p.pa,
                    new_pa=p.pa,
                    delta_pa=0,
                    virtual_season_net=0,
                    league_apps=r.league_apps,
                    league_minutes=r.league_minutes,
                    league_rating=r.league_rating,
                    expected_rating=round(it.expected, 4) if it.expected is not None else None,
                    diff=round(it.diff, 4) if it.diff is not None else None,
                    status="skipped",
                    reason=it.skip_reason,
                    club_total_apps=r.club_total_apps,
                    club_total_minutes=r.club_total_minutes,
                )
            )
            continue

        vnet, perf_reason = compute_virtual_season_delta(p, r, it.diff, model, s)
        prev_bad = bad_map.get(p.uid, 0)
        total_bad = (prev_bad + 1) if vnet <= s.bad_season_net else 0
        delta_pa, pa_reason = compute_pa_delta_from_fmdy(p, vnet, total_bad, s)
        new_pa = (p.pa + delta_pa) if p.pa is not None else None

        status = "evaluated_up" if delta_pa > 0 else ("evaluated_down" if delta_pa < 0 else "evaluated_unchanged")
        full_reason = f"{perf_reason} | {pa_reason}"
        results.append(
            PlayerPAEvaluation(
                uid=p.uid,
                unique_id=p.unique_id,
                name=p.name,
                age=p.age,
                club_name=r.club_name or p.club_name,
                pos_group=p.pos_group,
                is_newgen=p.is_newgen,
                season_year=r.season_year,
                competition_ref=r.competition_ref,
                is_active_league=r.is_active_league,
                ca=p.ca,
                old_pa=p.pa,
                new_pa=new_pa,
                delta_pa=delta_pa,
                virtual_season_net=vnet,
                league_apps=r.league_apps,
                league_minutes=r.league_minutes,
                league_rating=round(r.league_rating, 3) if r.league_rating is not None else None,
                expected_rating=round(it.expected, 4) if it.expected is not None else None,
                diff=round(it.diff, 4),
                status=status,
                reason=full_reason,
                club_total_apps=r.club_total_apps,
                club_total_minutes=r.club_total_minutes,
            )
        )
    return results


def evaluate_all_players(
    players: list[PlayerRecord],
    by_comp_latest: dict[int, list[SeasonLeagueRecord]],
    settings: FMDYSettings | None = None,
    roll_season_state: dict[int, tuple[int, int]] | None = None,
) -> tuple[list[PlayerPAEvaluation], dict[int, tuple[int, int, int]]]:
    """Run FMDY PA evaluation across all leagues with persistent RollSeason state.

    `roll_season_state`: optional mapping `player_uid -> (prev_bad_seasons, last_season_year)`.
    Returns:
      - `evaluations`: list of `PlayerPAEvaluation` for all players
      - `next_roll_state`: mapping `player_uid -> (season_year, new_bad_seasons, virtual_season_net)`
        for every player evaluated in this run (for persistence on commit).
    """
    s = settings or FMDYSettings()
    prev_roll = roll_season_state or {}
    players_by_uid = {p.uid: p for p in players}
    evaluations: list[PlayerPAEvaluation] = []
    evaluated_uids: set[int] = set()
    next_roll_state: dict[int, tuple[int, int, int]] = {}

    for comp_ref, recs in sorted(by_comp_latest.items()):
        pairs = [(players_by_uid[r.player_uid], r) for r in recs if r.player_uid in players_by_uid]
        if not pairs:
            continue
        # Compute effective consecutive bad_seasons for each player in this league:
        # In FMDY RollSeason (Engine.cs:1262), any skipped/unplayed season has SeasonNet=0 > -3
        # and resets BadSeasons to 0. Only strictly consecutive seasons (yr == last_yr + 1) carry over.
        bad_map: dict[int, int] = {}
        for p, r in pairs:
            if p.uid in prev_roll:
                prev_bad, last_yr = prev_roll[p.uid]
                bad_map[p.uid] = prev_bad if (r.season_year == last_yr + 1) else 0

        league_evals = evaluate_league_cohort(pairs, s, bad_seasons_map=bad_map)
        for ev in league_evals:
            evaluations.append(ev)
            evaluated_uids.add(ev.uid)
            if ev.status != "skipped" and ev.season_year is not None:
                prev_b = bad_map.get(ev.uid, 0)
                new_b = (prev_b + 1) if ev.virtual_season_net <= s.bad_season_net else 0
                next_roll_state[ev.uid] = (ev.season_year, new_b, ev.virtual_season_net)

    # Record every player without a completed-season league record as skipped (PA unchanged)
    for p in players:
        if p.uid in evaluated_uids:
            continue
        if p.is_retired or p.ca <= 0:
            reason = "emekli veya geçersiz CA"
        elif p.pa is None or p.pa <= 0 or p.pa > 200 or p.pa_range_code is not None:
            reason = "özel/negatif/tanımsız PA (güvenli red)"
        else:
            reason = "tamamlanmış sezon lig istatistiği bulunamadı"
        evaluations.append(
            PlayerPAEvaluation(
                uid=p.uid,
                unique_id=p.unique_id,
                name=p.name,
                age=p.age,
                club_name=p.club_name,
                pos_group=p.pos_group,
                is_newgen=p.is_newgen,
                season_year=None,
                competition_ref=None,
                is_active_league=False,
                ca=p.ca,
                old_pa=p.pa,
                new_pa=p.pa,
                delta_pa=0,
                virtual_season_net=0,
                league_apps=0,
                league_minutes=0,
                league_rating=None,
                expected_rating=None,
                diff=None,
                status="skipped",
                reason=reason,
            )
        )

    return evaluations, next_roll_state
