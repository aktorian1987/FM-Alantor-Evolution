"""FMD-012 — Unified FMDE Algorithm v2.0 Engine (`fmde_v2.0`).

Integrates all user-confirmed v2.0 rules cleanly:
  1. Professional Performance Core (`reconcile_ramp_step=0.05`, `deadband=0.08`, `SeasonCap=12`)
  2. Proportional short-period scaling (`period_fraction = package_cap / 12.0` — NEVER double-scaled)
  3. Youth / Reserve / Ambiguous Competition Evaluation (only for pro-SKIPPED players; 10% default ambiguous)
  4. Potential Breakthrough Bonus (linear 20%->0% across PA-CA 0..10 on positive base PA, capped by package_cap)
  5. Revised Per-Season Activity Decay (`-5 PA/year` base, age & minutes multipliers)
  6. Revised Injury Relief ONLY (`final_activity_loss = base_loss * (1 - 0.40 * injury_ratio)`)
     — independent injury PA penalty REMOVED from v2.0 (§10)!
  7. RollSeason (`1st=0, 2nd=-2, 3rd+=-3`, completed seasons only, excluded from activity/injury)
  8. Package/Season ±cap + hard `CA <= PA <= 200` invariant.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date

from fmde.models import PlayerRecord, SeasonLeagueRecord
from fmde.normalizer import NormalizationSummary, normalize_completed_seasons
from fmde.save_reader import LoadedSaveData
from fmde.v2.activity import evaluate_player_activity_v2, round_half_away
from fmde.v2.breakthrough import compute_potential_breakthrough
from fmde.v2.budget import reconcile_shared_pa_budget
from fmde.v2.config import FMDEV2Config
from fmde.v2.injury import evaluate_player_injury_v2, merge_injury_intervals
from fmde.v2.models import (
    PlayerActivityContext,
    V2PlayerEvaluation,
    V2PlayerSeasonState,
    YouthCompetitionRecord,
)
from fmde.v2.professional import evaluate_professional_v2, evaluate_substitutes_v2
from fmde.v2.youth_reserve import evaluate_youth_and_reserve_v2


@dataclass(frozen=True, slots=True)
class V2RunResult:
    config: FMDEV2Config
    game_date: date
    normalization: NormalizationSummary | None
    evaluations: list[V2PlayerEvaluation]
    next_states: dict[int, V2PlayerSeasonState]
    package_cap: int = 12

    @property
    def summary(self) -> dict:
        ev = [e for e in self.evaluations if e.status != "skipped"]
        sk = [e for e in self.evaluations if e.status == "skipped"]
        ups = [e for e in ev if e.final_delta_pa > 0]
        dns = [e for e in ev if e.final_delta_pa < 0]
        zeros = [e for e in ev if e.final_delta_pa == 0]
        cap = max(self.package_cap, max((abs(e.final_delta_pa) for e in ev), default=12))
        freq = {str(d): sum(1 for e in ev if e.final_delta_pa == d) for d in range(-cap, cap + 1)}
        valid_old = [e.old_pa for e in self.evaluations if e.old_pa and 1 <= e.old_pa <= 200]
        valid_new = [e.new_pa for e in self.evaluations if e.new_pa and 1 <= e.new_pa <= 200]
        tiers = {
            f"PA_{th}+": {
                "before": sum(1 for x in valid_old if x >= th),
                "after": sum(1 for x in valid_new if x >= th),
            }
            for th in (130, 150, 170, 180, 190)
        }
        return {
            "total_players": len(self.evaluations),
            "evaluated": len(ev),
            "skipped": len(sk),
            "up": len(ups),
            "down": len(dns),
            "unchanged": len(zeros),
            "package_cap": self.package_cap,
            "plus_12": freq.get("12", 0),
            "minus_12": freq.get("-12", 0),
            "max_pos": max((e.final_delta_pa for e in ups), default=0),
            "max_neg": min((e.final_delta_pa for e in dns), default=0),
            "total_gained": sum(e.final_delta_pa for e in ups),
            "total_lost": sum(abs(e.final_delta_pa) for e in dns),
            "net_pa": sum(e.final_delta_pa for e in ev),
            "mean_abs_delta_eval": round(sum(abs(e.final_delta_pa) for e in ev) / max(1, len(ev)), 4),
            "world_mean_pa_before": round(sum(valid_old) / max(1, len(valid_old)), 4),
            "world_mean_pa_after": round(sum(valid_new) / max(1, len(valid_new)), 4),
            "mechanism_totals": {
                "pro_net": sum(e.pro_delta for e in ev),
                "sub_net": sum(e.sub_delta for e in ev),
                "sub_pos": sum(e.sub_delta for e in ev if e.sub_delta > 0),
                "sub_neg": sum(e.sub_delta for e in ev if e.sub_delta < 0),
                "youth_net": sum(e.youth_delta for e in ev),
                "reserve_net": sum(e.reserve_delta for e in ev),
                "ambiguous_net": sum(e.ambiguous_delta for e in ev),
                "breakthrough_total": sum(e.breakthrough_delta for e in ev),
                "activity_total": sum(e.activity_delta for e in ev),
                "injury_relief_total": round(sum(e.injury_relief_amount for e in ev), 2),
                "injury_total": sum(e.injury_delta for e in ev),
                "roll_season_total": sum(e.roll_season_delta for e in ev),
            },
            "tiers": tiers,
            "freq": freq,
        }


class FMDEV2Engine:
    """Unified, configurable, strictly read-only FMDE v2.0 evaluation engine."""

    def __init__(self, config: FMDEV2Config | None = None) -> None:
        self.cfg = config or FMDEV2Config()

    def evaluate_loaded_data(
        self,
        loaded: LoadedSaveData,
        *,
        fixture_max_dates: dict[int, date] | None = None,
        youth_records: list[YouthCompetitionRecord] | None = None,
        activity_contexts: dict[int, PlayerActivityContext] | None = None,
        prev_states: dict[int, V2PlayerSeasonState] | None = None,
        season_year_override: int | None = None,
        package_cap: int | None = None,
        period_fraction: float = 1.0,
        allow_roll_season: bool = True,
        ambiguous_data_months: float = 12.0,
    ) -> V2RunResult:
        """Evaluate all players in `LoadedSaveData` (works identically for Offline & Live)."""
        by_comp, _, norm = normalize_completed_seasons(loaded, fixture_max_dates=fixture_max_dates)
        default_season = season_year_override if season_year_override is not None else norm.split_year_completed
        return self.evaluate_normalized(
            players=loaded.players,
            by_comp=by_comp,
            game_date=loaded.metadata.game_date,
            default_season_year=default_season,
            normalization=norm,
            youth_records=youth_records,
            activity_contexts=activity_contexts,
            prev_states=prev_states,
            package_cap=package_cap,
            period_fraction=period_fraction,
            allow_roll_season=allow_roll_season,
        )

    def evaluate_normalized(
        self,
        *,
        players: list[PlayerRecord],
        by_comp: dict[int, list[SeasonLeagueRecord]],
        game_date: date,
        default_season_year: int,
        normalization: NormalizationSummary | None = None,
        youth_records: list[YouthCompetitionRecord] | None = None,
        activity_contexts: dict[int, PlayerActivityContext] | None = None,
        prev_states: dict[int, V2PlayerSeasonState] | None = None,
        package_cap: int | None = None,
        period_fraction: float = 1.0,
        allow_roll_season: bool = True,
        ambiguous_data_months: float = 12.0,
    ) -> V2RunResult:
        cfg = self.cfg
        p_by_uid = {p.uid: p for p in players}
        prior_map = prev_states or {}
        act_map = activity_contexts or {}
        eff_cap = package_cap if package_cap is not None else cfg.real_pa_season_cap
        eff_frac = max(1.0 / 12.0, min(1.0, period_fraction))

        # Extract prior RollSeason map from V2PlayerSeasonState (never carries old budget lock!)
        roll_in: dict[int, tuple[int, int]] = {
            uid: (st.bad_seasons, st.last_roll_season_year)
            for uid, st in prior_map.items()
            if st.last_roll_season_year is not None
        }

        # Step 1: Professional Performance Core (full-season FMDY reference, scaled ONCE by eff_frac)
        pro_map, next_roll_map = evaluate_professional_v2(players, by_comp, cfg, roll_season_state=roll_in)
        pro_evaluated_uids = {uid for uid, ev in pro_map.items() if ev.status != "skipped"}

        # Step 1b: Alternative Substitute Performance Path (Priority #2 — ONLY benched <30 min/app players!)
        sub_map = evaluate_substitutes_v2(players, by_comp, pro_map, cfg, period_fraction=eff_frac)
        perf_covered_uids = pro_evaluated_uids | set(sub_map.keys())

        # Step 2: Youth / Reserve / Ambiguous (Priority #3-#4 — ONLY players skipped by pro AND sub!)
        youth_map = evaluate_youth_and_reserve_v2(
            p_by_uid,
            youth_records or [],
            perf_covered_uids,
            cfg,
            ambiguous_data_months=ambiguous_data_months,
        )

        evaluations: list[V2PlayerEvaluation] = []
        next_states: dict[int, V2PlayerSeasonState] = {}

        for p in players:
            pro_ev = pro_map.get(p.uid)
            sub_pair = sub_map.get(p.uid)
            yr_ev = youth_map.get(p.uid)
            ctx = act_map.get(p.uid)
            st_prev = prior_map.get(p.uid) or V2PlayerSeasonState(player_uid=p.uid, season_year=default_season_year)

            # Determine single mutually-exclusive performance path (Pro > Sub > Youth/Reserve > Ambiguous)
            pro_delta = sub_delta = youth_delta = reserve_delta = ambiguous_delta = 0
            eval_path = "skipped"
            perf_evaluated = False
            season_yr = default_season_year
            comp_ref: int | None = None
            vnet = 0
            diff = None
            exp_rat = None
            lg_rat = None
            lg_apps = 0
            lg_mins = 0
            tot_apps = 0
            tot_mins = 0
            pt_rel: float | None = None
            raw_pro_d = 0
            reasons: list[str] = []
            conf = "KESIN" if eff_frac >= 0.999 else "YAKLASIK"

            if pro_ev is not None and pro_ev.status != "skipped":
                perf_evaluated = True
                eval_path = "professional"
                lg_apps = pro_ev.league_apps
                lg_mins = pro_ev.league_minutes
                tot_apps = pro_ev.club_total_apps if pro_ev.club_total_apps > 0 else lg_apps
                tot_mins = pro_ev.club_total_minutes if pro_ev.club_total_minutes > 0 else lg_mins
                pt_rel = cfg.playing_time_reliability(tot_mins, eff_frac)
                raw_pro_d = pro_ev.delta_pa if eff_frac >= 0.999 else round_half_away(pro_ev.delta_pa * eff_frac)
                # Single combined scaling (eff_frac * pt_rel), rounded ONCE without intermediate rounding!
                if eff_frac >= 0.999 and pt_rel >= 0.999999:
                    pro_delta = pro_ev.delta_pa
                else:
                    pro_delta = round_half_away(pro_ev.delta_pa * eff_frac * pt_rel)
                if p.pa is not None:
                    pro_delta = max(p.ca, min(200, p.pa + pro_delta)) - p.pa
                season_yr = pro_ev.season_year or default_season_year
                comp_ref = pro_ev.competition_ref
                vnet = pro_ev.virtual_season_net
                diff = pro_ev.diff
                exp_rat = pro_ev.expected_rating
                lg_rat = pro_ev.league_rating
                reasons.append(pro_ev.reason)
                if pt_rel < 0.999999 and pro_ev.delta_pa != 0:
                    reasons.append(f"süre güvenilirliği (%{int(round(pt_rel * 100))}, {tot_mins} dk): {raw_pro_d:+d} → {pro_delta:+d}")
                elif eff_frac < 0.999 and pro_ev.delta_pa != 0:
                    reasons.append(f"dönem ölçeği (×{eff_frac:.2f}): {pro_ev.delta_pa:+d} → {pro_delta:+d}")
            elif sub_pair is not None:
                sub_ev, eff_sub_w, sub_rel = sub_pair
                perf_evaluated = True
                eval_path = "substitute"
                lg_apps = sub_ev.league_apps
                lg_mins = sub_ev.league_minutes
                tot_apps = sub_ev.club_total_apps if sub_ev.club_total_apps > 0 else lg_apps
                tot_mins = sub_ev.club_total_minutes if sub_ev.club_total_minutes > 0 else lg_mins
                pt_rel = sub_rel
                raw_pro_d = sub_ev.delta_pa if eff_frac >= 0.999 else round_half_away(sub_ev.delta_pa * eff_frac)
                # Single combined scaling (eff_frac * min(sub_weight, rel)), rounded ONCE!
                sub_delta = round_half_away(sub_ev.delta_pa * eff_frac * eff_sub_w)
                if p.pa is not None:
                    sub_delta = max(p.ca, min(200, p.pa + sub_delta)) - p.pa
                season_yr = sub_ev.season_year or default_season_year
                comp_ref = sub_ev.competition_ref
                vnet = sub_ev.virtual_season_net
                diff = sub_ev.diff
                exp_rat = sub_ev.expected_rating
                lg_rat = sub_ev.league_rating
                reasons.append(
                    f"alternatif yedek performansı (%{int(round(eff_sub_w*100))} ağırlık, "
                    f"ham {sub_ev.delta_pa:+d} → {sub_delta:+d}) | {sub_ev.reason}"
                )
            elif yr_ev is not None:
                perf_evaluated = True
                eval_path = yr_ev.category
                comp_ref = yr_ev.competition_uid
                diff = yr_ev.diff
                exp_rat = yr_ev.expected_rating
                scaled_yr = yr_ev.delta_pa if eff_frac >= 0.999 else round_half_away(yr_ev.delta_pa * eff_frac)
                if yr_ev.category == "official_youth":
                    youth_delta = scaled_yr
                elif yr_ev.category == "official_reserve":
                    reserve_delta = scaled_yr
                else:
                    ambiguous_delta = scaled_yr
                    conf = "YAKLASIK"
                reasons.append(yr_ev.reason)

            base_perf_delta = pro_delta + sub_delta + youth_delta + reserve_delta + ambiguous_delta

            # Step 3: Potential Breakthrough (ONLY on positive base PA, capped by eff_cap)
            bt_res = compute_potential_breakthrough(
                ca=p.ca,
                old_pa=p.pa,
                base_positive_pa=max(0, base_perf_delta),
                already_applied_pos_season=st_prev.pos_perf_applied,
                cfg=cfg,
                source_path=eval_path,
                package_cap=eff_cap,
            )
            if bt_res.bonus_applied > 0:
                reasons.append(bt_res.reason)

            # Step 4: Injury handling
            #   - v2.0 default (`enable_injury=False`): NO independent injury PA penalty (§10)!
            #   - Verified realized injury days are passed into Activity for relief ONLY!
            if ctx and ctx.verified_injury_intervals:
                _, inj_days = merge_injury_intervals(ctx.verified_injury_intervals)
            else:
                inj_days = 0

            if cfg.enable_injury:
                # Legacy opt-in path (only if explicitly enabled by old research scripts)
                inj_res = evaluate_player_injury_v2(
                    p,
                    ctx.verified_injury_intervals if ctx else (),
                    has_unverified_duration_records=ctx.has_unverified_duration_injury if ctx else False,
                    state=st_prev,
                    cfg=cfg,
                )
                inj_delta = inj_res.delta_pa
                inj_days = inj_res.verified_days
                if inj_delta < 0 or inj_res.has_unverified_records:
                    reasons.append(inj_res.reason)
            else:
                inj_delta = 0

            # Step 5: Revised Activity Decay + Injury Relief (ONLY when NOT evaluated by performance!)
            act_res = evaluate_player_activity_v2(
                p,
                ctx,
                st_prev,
                evaluated_by_performance=perf_evaluated,
                verified_injury_days=inj_days,
                cfg=cfg,
            )
            if not perf_evaluated and act_res.eligible:
                eval_path = "activity"
                conf = act_res.data_confidence
                reasons.append(act_res.reason)
            elif not perf_evaluated and inj_delta < 0:
                eval_path = "injury_only"
            elif not perf_evaluated:
                skip_r = pro_ev.reason if pro_ev is not None else "tamamlanmış sezon lig istatistiği bulunamadı"
                if act_res.reason and act_res.reason not in skip_r:
                    reasons.append(f"{skip_r} | {act_res.reason}")
                else:
                    reasons.append(skip_r)
                conf = act_res.data_confidence if ctx is not None else "BELIRSIZ"

            # Step 6: RollSeason (completed seasons only!) + Package ±cap + CA..200
            bad_cnt = next_roll_map[p.uid][0] if (allow_roll_season and p.uid in next_roll_map) else 0
            if eval_path == "skipped" or p.pa is None or p.pa <= 0 or p.pa > 200 or p.ca <= 0 or p.is_retired:
                final_delta = 0
                new_pa = p.pa
                roll_delta = 0
                raw_total = 0.0
                unapplied = 0.0
                conflict = False
                status = "skipped"
                next_st = V2PlayerSeasonState(
                    player_uid=p.uid,
                    season_year=season_yr,
                    season_net_applied=st_prev.season_net_applied,
                    pos_perf_applied=st_prev.pos_perf_applied,
                    bad_seasons=st_prev.bad_seasons,
                    last_roll_season_year=st_prev.last_roll_season_year,
                )
            else:
                bud = reconcile_shared_pa_budget(
                    ca=p.ca,
                    old_pa=p.pa,
                    base_perf_delta=base_perf_delta,
                    breakthrough_delta=bt_res.bonus_applied,
                    activity_delta=act_res.delta_pa,
                    injury_delta=inj_delta,
                    consecutive_bad_pro_seasons=bad_cnt,
                    state=st_prev,
                    cfg=cfg,
                    package_cap=eff_cap,
                    allow_roll_season=allow_roll_season,
                )
                roll_delta = bud.roll_season_delta
                raw_total = float(bud.raw_total)
                final_delta = bud.final_delta_pa
                new_pa = bud.new_pa
                unapplied = float(bud.unapplied_due_to_caps)
                conflict = bud.ca_budget_conflict
                if roll_delta < 0:
                    reasons.append(f"RollSeason (üst üste {bad_cnt} kötü sezon): PA {roll_delta:+d}")
                if conflict:
                    reasons.append(bud.conflict_note)
                status = (
                    "evaluated_up"
                    if final_delta > 0
                    else ("evaluated_down" if final_delta < 0 else "evaluated_unchanged")
                )
                next_st = V2PlayerSeasonState(
                    player_uid=p.uid,
                    season_year=season_yr,
                    season_net_applied=bud.new_season_net,
                    pos_perf_applied=bud.new_pos_perf_applied,
                    pro_applied=st_prev.pro_applied + pro_delta,
                    youth_applied=st_prev.youth_applied + youth_delta,
                    reserve_applied=st_prev.reserve_applied + reserve_delta,
                    ambiguous_applied=st_prev.ambiguous_applied + ambiguous_delta,
                    breakthrough_applied=st_prev.breakthrough_applied + bt_res.bonus_applied,
                    activity_applied=st_prev.activity_applied + act_res.delta_pa,
                    injury_applied=st_prev.injury_applied + inj_delta,
                    roll_season_applied=st_prev.roll_season_applied + roll_delta,
                    bad_seasons=next_roll_map[p.uid][0] if p.uid in next_roll_map else st_prev.bad_seasons,
                    last_roll_season_year=next_roll_map[p.uid][1] if p.uid in next_roll_map else st_prev.last_roll_season_year,
                )

            next_states[p.uid] = next_st
            evaluations.append(
                V2PlayerEvaluation(
                    uid=p.uid,
                    unique_id=p.unique_id or p.uid,
                    name=p.name,
                    age=p.age,
                    club_name=p.club_name,
                    pos_group=p.pos_group,
                    season_year=season_yr if status != "skipped" else None,
                    competition_ref=comp_ref,
                    ca=p.ca,
                    old_pa=p.pa,
                    new_pa=new_pa,
                    pro_delta=pro_delta,
                    youth_delta=youth_delta,
                    reserve_delta=reserve_delta,
                    ambiguous_delta=ambiguous_delta,
                    breakthrough_delta=bt_res.bonus_applied,
                    activity_delta=act_res.delta_pa,
                    injury_delta=inj_delta,
                    roll_season_delta=roll_delta,
                    raw_total_delta=raw_total,
                    unapplied_due_to_caps=unapplied,
                    final_delta_pa=final_delta,
                    evaluation_path=eval_path,
                    data_confidence=conf,
                    status=status,
                    reason=" | ".join(r for r in reasons if r),
                    virtual_season_net=vnet,
                    diff=diff,
                    expected_rating=exp_rat,
                    league_rating=lg_rat,
                    league_apps=lg_apps,
                    league_minutes=lg_mins,
                    verified_injury_days=act_res.verified_injury_days or inj_days,
                    inactivity_months=act_res.effective_months,
                    base_activity_loss=act_res.base_activity_loss,
                    injury_relief_amount=act_res.injury_relief_amount,
                    injury_ratio=act_res.injury_ratio,
                    sub_delta=sub_delta,
                    total_apps=tot_apps,
                    total_minutes=tot_mins,
                    playing_time_reliability=pt_rel,
                    raw_pro_delta=raw_pro_d,
                    breakthrough_raw=bt_res.bonus_raw,
                    breakthrough_unapplied=float(bt_res.unapplied_cap) + bt_res.unapplied_rounding,
                    ca_budget_conflict=conflict,
                )
            )

        return V2RunResult(
            config=cfg,
            game_date=game_date,
            normalization=normalization,
            evaluations=evaluations,
            next_states=next_states,
            package_cap=eff_cap,
        )
