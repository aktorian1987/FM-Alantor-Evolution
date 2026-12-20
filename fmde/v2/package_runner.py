"""FMD-012 — Unified v2.0 Package Runner (Works identically on Live & Offline LoadedSaveData).

Executes ANY of the 12 user-controlled development packages (`1m`, `2m`, `3m`, `6m`,
`half_season`, `full_season`, `1y`, `2y`, `3y`, `5y`, `custom_range`, `all_career`):
  - Single completed season (`full_season`, `1y`):
      * Performs read-only prior-season RollSeason lookback (§11) without needing prior FMDE runs.
      * Evaluates professional, youth/reserve/ambiguous (10% default), breakthrough, revised
        per-season activity (`-5/yr`), and injury relief (`0.40 * ratio`).
  - Short / half-season packages (`1m`, `2m`, `3m`, `6m`, `half_season`, short `custom_range`):
      * Evaluates ongoing season stats (if sufficient) OR falls back to latest completed season,
        proportionally scaled ONCE by `package_cap / 12.0` (`±1, ±2, ±3, ±6`), never counting
        partial seasons as completed bad seasons for RollSeason.
  - Multi-season packages (`2y`, `3y`, `5y`, `all_career`, long `custom_range`):
      * Evaluates each completed season chronologically with historical age adjustment,
        per-season independent `±12` cap, per-season activity evaluation, and RollSeason
        progression across the seasons inside the package.
  - Every run is completely independent of prior State Store season budgets (§4).
"""
from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass, replace
from datetime import date

from fmde.models import PlayerRecord, SeasonLeagueRecord
from fmde.normalizer import UNASSIGNED_COMPETITION_REF
from fmde.save_reader import LoadedSaveData
from fmde.v2.config import FMDEV2Config
from fmde.v2.engine import FMDEV2Engine, V2RunResult
from fmde.v2.historical_models import (
    clamp_active_injury_intervals,
    extract_completed_seasons_by_year,
)
from fmde.v2.models import (
    InjuryInterval,
    PlayerActivityContext,
    V2PlayerEvaluation,
    V2PlayerSeasonState,
    YouthCompetitionRecord,
)
from fmde.v2.packages import (
    DevelopmentPackage,
    PackageResolution,
    PeriodMode,
    resolve_user_evaluation_plan,
)
from fmde.v2.balance import ProtectiveBalanceReport, apply_gain_first_protective_balance
from fmde.v2.professional import evaluate_professional_v2


@dataclass(frozen=True, slots=True)
class V2PackageRunResult:
    plan: PackageResolution
    config: FMDEV2Config
    game_date: date
    seasons_evaluated: tuple[int, ...]
    evaluations: list[V2PlayerEvaluation]
    per_season_summaries: list[dict]
    summary: dict
    math_reconciliation_errors: int
    protective_balance: ProtectiveBalanceReport | None = None


def _build_ongoing_comp_map(loaded: LoadedSaveData) -> tuple[dict[int, list[SeasonLeagueRecord]], dict[int, dict]]:
    """Build League SeasonLeagueRecord map & player activity totals from ongoing `season_stats_rows`."""
    gdate = loaded.metadata.game_date
    cur_yr = gdate.year if gdate.month >= 7 else gdate.year - 1

    league_rows: dict[tuple[int, int], list] = defaultdict(list)
    cup_rows: dict[int, list] = defaultdict(list)
    cont_rows: dict[int, list] = defaultdict(list)
    act_totals: dict[int, dict] = defaultdict(lambda: {"minutes": 0, "apps": 0, "friendly_minutes": 0, "youth_minutes": 0, "has_row": False})

    for r in loaded.season_stats_rows:
        uid = r.player_uid
        kind = r.kind.value if hasattr(r.kind, "value") else str(r.kind)
        starts = max(0, int(getattr(r, "starts", 0) or 0))
        subs = max(0, int(getattr(r, "substitute_appearances", 0) or 0))
        mins = max(0, int(getattr(r, "minutes", 0) or 0))
        apps = starts + subs
        if kind in ("overall", "calendar_year_overall", "calendar_year_international"):
            continue  # Never double-count overlapping aggregate rows!
        act_totals[uid]["has_row"] = True
        act_totals[uid]["minutes"] += mins
        act_totals[uid]["apps"] += apps
        if kind in ("friendly", "non_competitive"):
            act_totals[uid]["friendly_minutes"] += mins
        if kind == "league":
            cref = getattr(r, "competition_reference", None)
            if cref is not None and cref != UNASSIGNED_COMPETITION_REF:
                league_rows[(uid, cref)].append(r)
        elif kind == "cup":
            cup_rows[uid].append(r)
        elif kind == "continental":
            cont_rows[uid].append(r)

    per_uid: dict[int, list[SeasonLeagueRecord]] = defaultdict(list)
    for (uid, cref), rows in league_rows.items():
        starts = sum(max(0, int(getattr(x, "starts", 0) or 0)) for x in rows)
        subs = sum(max(0, int(getattr(x, "substitute_appearances", 0) or 0)) for x in rows)
        mins = sum(max(0, int(getattr(x, "minutes", 0) or 0)) for x in rows)
        apps = starts + subs
        wr, wd = 0.0, 0
        for x in rows:
            ra = getattr(x, "average_rating", None)
            if ra is not None and 3.0 <= float(ra) <= 10.0:
                w = max(1, max(0, int(getattr(x, "starts", 0) or 0)) + max(0, int(getattr(x, "substitute_appearances", 0) or 0)))
                wr += float(ra) * w
                wd += w
        avg = (wr / wd) if wd > 0 else None

        cr = cup_rows.get(uid, [])
        c_apps = sum(max(0, int(getattr(x, "starts", 0) or 0)) + max(0, int(getattr(x, "substitute_appearances", 0) or 0)) for x in cr)
        c_mins = sum(max(0, int(getattr(x, "minutes", 0) or 0)) for x in cr)
        cwr, cwd = 0.0, 0
        for x in cr:
            ra = getattr(x, "average_rating", None)
            if ra is not None and 3.0 <= float(ra) <= 10.0:
                w = max(1, max(0, int(getattr(x, "starts", 0) or 0)) + max(0, int(getattr(x, "substitute_appearances", 0) or 0)))
                cwr += float(ra) * w
                cwd += w
        c_avg = (cwr / cwd) if cwd > 0 else None

        kr = cont_rows.get(uid, [])
        k_apps = sum(max(0, int(getattr(x, "starts", 0) or 0)) + max(0, int(getattr(x, "substitute_appearances", 0) or 0)) for x in kr)
        k_mins = sum(max(0, int(getattr(x, "minutes", 0) or 0)) for x in kr)
        kwr, kwd = 0.0, 0
        for x in kr:
            ra = getattr(x, "average_rating", None)
            if ra is not None and 3.0 <= float(ra) <= 10.0:
                w = max(1, max(0, int(getattr(x, "starts", 0) or 0)) + max(0, int(getattr(x, "substitute_appearances", 0) or 0)))
                kwr += float(ra) * w
                kwd += w
        k_avg = (kwr / kwd) if kwd > 0 else None

        per_uid[uid].append(
            SeasonLeagueRecord(
                player_uid=uid,
                season_year=cur_yr,
                competition_ref=cref,
                club_uid=getattr(rows[-1], "club_uid", None),
                club_name=getattr(rows[-1], "club_name", None),
                is_active_league=True,
                league_apps=apps,
                league_starts=starts,
                league_subs=subs,
                league_minutes=mins,
                league_rating=avg,
                cont_apps=k_apps,
                cont_rating=k_avg,
                cup_apps=c_apps,
                cup_rating=c_avg,
                club_total_apps=apps + c_apps + k_apps,
                club_total_minutes=mins + c_mins + k_mins,
                transferred_in_season=len(rows) > 1,
                stint_count=len(rows),
            )
        )

    comp_map: dict[int, list[SeasonLeagueRecord]] = defaultdict(list)
    for uid, recs in per_uid.items():
        best = max(recs, key=lambda x: (x.league_minutes, x.league_apps))
        comp_map[best.competition_ref].append(best)
    return dict(comp_map), dict(act_totals)


def _compute_readonly_rollseason_lookback(
    players: list[PlayerRecord],
    prior_years: list[int],
    by_year_comp: dict[int, dict[int, list[SeasonLeagueRecord]]],
    cfg: FMDEV2Config,
) -> dict[int, V2PlayerSeasonState]:
    """Compute read-only prior consecutive bad-season streaks for single-season RollSeason (§11)."""
    if not prior_years or not cfg.enable_roll_season:
        return {}
    roll_map: dict[int, tuple[int, int]] = {}
    latest_yr = prior_years[-1] + 1
    for yr in prior_years[-3:]:
        yb = max(0, latest_yr - yr)
        adj_players = [
            replace(p, age=max(14, p.age - yb) if p.age is not None else None)
            for p in players
        ]
        _, next_rm = evaluate_professional_v2(adj_players, by_year_comp.get(yr, {}), cfg, roll_season_state=roll_map)
        roll_map = {u: (int(v[0]), v[1]) for u, v in next_rm.items()}
    return {
        uid: V2PlayerSeasonState(
            player_uid=uid,
            season_year=latest_yr,
            bad_seasons=int(val[0]),
            last_roll_season_year=val[1],
        )
        for uid, val in roll_map.items()
        if int(val[0]) > 0
    }


def _extract_non_competitive_records_for_season(
    loaded: LoadedSaveData,
    *,
    season_year: int | None,
    use_ongoing: bool,
) -> list[YouthCompetitionRecord]:
    """Extract unseparated `non_competitive` records for dynamic 5%-40% evaluation (FMD-012.1 §2)."""
    rows_src = loaded.season_stats_rows if use_ongoing else loaded.season_history_rows
    by_uid: dict[int, list] = defaultdict(list)
    for r in rows_src:
        kind = r.kind.value if hasattr(r.kind, "value") else str(r.kind)
        if kind != "non_competitive":
            continue
        if not use_ongoing and getattr(r, "season_year", None) != season_year:
            continue
        by_uid[r.player_uid].append(r)

    out: list[YouthCompetitionRecord] = []
    yr_val = season_year or loaded.metadata.game_date.year
    for uid, rlist in by_uid.items():
        starts = sum(max(0, int(getattr(x, "starts", 0) or 0)) for x in rlist)
        subs = sum(max(0, int(getattr(x, "substitute_appearances", 0) or 0)) for x in rlist)
        mins = sum(max(0, int(getattr(x, "minutes", 0) or 0)) for x in rlist)
        apps = starts + subs
        if apps <= 0 or mins <= 0:
            continue
        wr, wd = 0.0, 0
        for x in rlist:
            ra = getattr(x, "average_rating", None)
            if ra is not None and 3.0 <= float(ra) <= 10.0:
                w = max(1, max(0, int(getattr(x, "starts", 0) or 0)) + max(0, int(getattr(x, "substitute_appearances", 0) or 0)))
                wr += float(ra) * w
                wd += w
        avg = (wr / wd) if wd > 0 else None
        out.append(
            YouthCompetitionRecord(
                player_uid=uid,
                season_year=yr_val,
                competition_uid=0,
                competition_name="Altyapı/Hazırlık (non_competitive)",
                category="ambiguous_non_comp",
                club_uid=getattr(rlist[-1], "club_uid", None),
                apps=apps,
                starts=starts,
                subs=subs,
                minutes=mins,
                average_rating=avg,
                is_verified_official=False,
            )
        )
    return out


def _get_modeled_competitions(comp_map: dict[int, list[SeasonLeagueRecord]]) -> set[int]:
    """Return competition_refs with >=20 qualified players (active/simulated leagues only!)."""
    return {
        cref
        for cref, recs in comp_map.items()
        if sum(1 for r in recs if r.league_apps >= 5 and r.league_minutes >= 270 and r.league_rating is not None) >= 20
    }


def _build_activity_contexts_for_season(
    players: list[PlayerRecord],
    *,
    season_year: int | None,
    player_hist_summary: dict[int, dict[int, dict]],
    ongoing_totals: dict[int, dict] | None,
    modeled_comps: set[int],
    active_injuries_clamped: dict[int, tuple[InjuryInterval, ...]],
    unverified_injury_uids: set[int],
    season_fraction: float,
    period_days: float,
    injury_data_verified: bool = True,
) -> dict[int, PlayerActivityContext]:
    """Construct verified activity & injury-relief contexts.

    Strict FMD-012.1 protections:
      - Missing history row -> NEVER treated as 0 minutes (`has_match_opportunity_evidence=False`).
      - Unassigned (`65535`) or unmodeled/passive league -> NEVER penalized for missing minutes!
      - All verified minutes (league + cup + continental + non_competitive + international) are included.
      - When `injury_data_verified=False`, players without verified injury intervals are protected
        from unfair inactivity PA penalties (`has_unverified_duration_injury=True`).
    """
    out: dict[int, PlayerActivityContext] = {}
    for p in players:
        ivs = active_injuries_clamped.get(p.uid, ())
        has_unver_inj = ((p.uid in unverified_injury_uids) or (not injury_data_verified)) and (len(ivs) == 0)

        if ongoing_totals is not None:
            ot = ongoing_totals.get(p.uid)
            has_ev = bool(ot and ot["has_row"])
            mins = ot["minutes"] if ot else 0
            f_mins = ot["friendly_minutes"] if ot else 0
            y_mins = ot["youth_minutes"] if ot else 0
        elif season_year is not None:
            hm = player_hist_summary.get(p.uid, {}).get(season_year)
            # Only treat as verified match-opportunity if player belongs to a modeled active league!
            has_ev = bool(hm is not None and bool(hm.get("comp_refs", set()) & modeled_comps))
            mins = hm["minutes"] if hm else 0
            f_mins = 0
            y_mins = 0
        else:
            has_ev = False
            mins = f_mins = y_mins = 0

        is_fa = p.club_uid is None
        out[p.uid] = PlayerActivityContext(
            player_uid=p.uid,
            unique_total_minutes=mins,
            friendly_minutes=f_mins,
            youth_reserve_minutes=y_mins,
            is_free_agent=is_fa,
            inactivity_months_verified=(12.0 * season_fraction) if (is_fa and has_ev and mins == 0) else None,
            is_offseason_or_not_started=False,
            has_match_opportunity_evidence=has_ev,
            verified_injury_intervals=ivs,
            has_unverified_duration_injury=has_unver_inj,
            season_fraction=season_fraction,
            period_days=period_days,
        )
    return out


def _clamp_injuries_to_season_window(
    active_injuries_raw: dict[int, list[tuple[date, date]]] | None,
    season_year: int,
    game_date: date,
) -> dict[int, tuple[InjuryInterval, ...]]:
    """Clamp verified injury intervals strictly to a completed season window (`yr-07-01 .. (yr+1)-06-30`)."""
    if not active_injuries_raw:
        return {}
    win_start = date(season_year, 7, 1)
    win_end = min(game_date, date(season_year + 1, 6, 30))
    if win_end < win_start:
        return {}
    out: dict[int, tuple[InjuryInterval, ...]] = {}
    for uid, ivs in active_injuries_raw.items():
        clamped: list[InjuryInterval] = []
        for d1, d2 in ivs:
            if d1 is None or d2 is None or d2 < d1:
                continue
            c1 = max(d1, win_start)
            c2 = min(d2, win_end)
            if c1 <= c2:
                clamped.append(InjuryInterval(start_date=c1, end_date=c2, source="verified_season"))
        if clamped:
            out[uid] = tuple(clamped)
    return out


def run_v2_package(
    loaded: LoadedSaveData,
    *,
    package: DevelopmentPackage = DevelopmentPackage.FULL_SEASON,
    mode: PeriodMode = PeriodMode.DEVELOPMENT_PACKAGE,
    manual_start_date: date | None = None,
    custom_end_date: date | None = None,
    config: FMDEV2Config | None = None,
    youth_records: list[YouthCompetitionRecord] | None = None,
    active_injuries_raw: dict[int, list[tuple[date, date]]] | None = None,
    unverified_injury_uids: set[int] | None = None,
    injury_data_verified: bool = True,
    verified_injury_seasons: set[int] | None = None,
    last_committed_date: date | None = None,
    committed_seasons: set[int] | None = None,
    match_stats_player_pct: float = 0.0,
) -> V2PackageRunResult:
    """Run any of the 12 FMDE v2.0 development packages on Live or Offline LoadedSaveData."""
    cfg = config or FMDEV2Config()
    gdate = loaded.metadata.game_date
    completed_years, by_year_comp, player_hist_summary = extract_completed_seasons_by_year(loaded)
    ongoing_comp, ongoing_totals = _build_ongoing_comp_map(loaded)
    has_ongoing = sum(len(v) for v in ongoing_comp.values()) >= 200

    plan = resolve_user_evaluation_plan(
        mode=mode,
        game_date=gdate,
        available_completed_seasons=completed_years,
        package=package,
        manual_start_date=manual_start_date,
        custom_end_date=custom_end_date,
        has_prior_snapshot=False,
        last_committed_date=last_committed_date,
        committed_seasons=committed_seasons,
        match_stats_player_pct=match_stats_player_pct,
        ongoing_stats_available=has_ongoing,
    )
    # Injury coverage verification rules (FMAE-011.3 A1):
    #   - Ongoing live window: verified iff caller passed `injury_data_verified=True` AND `active_injuries_raw is not None`.
    #   - Completed past season `yr`: verified ONLY iff `injury_data_verified=True` AND `active_injuries_raw is not None`
    #     AND `verified_injury_seasons` explicitly includes `yr` (NEVER assumed from calendar year or oldest injury date!).
    ongoing_inj_verified = bool(injury_data_verified and active_injuries_raw is not None)
    ver_hist_seasons = verified_injury_seasons if (injury_data_verified and active_injuries_raw is not None and verified_injury_seasons) else frozenset()

    def _season_injury_context(yr: int) -> tuple[dict[int, tuple[InjuryInterval, ...]], set[int], bool]:
        if yr in ver_hist_seasons:
            return _clamp_injuries_to_season_window(active_injuries_raw, yr, gdate), unver_inj, True
        return {}, set(), False

    if not injury_data_verified:
        extra_note = "Sakatlık verisi doğrulanamadığı için inaktivite PA cezası güvenlik gereği koruma altına alındı."
        if extra_note not in plan.missing_data_notes:
            plan = replace(plan, missing_data_notes=(*plan.missing_data_notes, extra_note))

    clamped_inj: dict[int, tuple[InjuryInterval, ...]] = {
        uid: clamp_active_injury_intervals(ivs, gdate)
        for uid, ivs in (active_injuries_raw or {}).items()
    }
    unver_inj = unverified_injury_uids or set()
    engine = FMDEV2Engine(cfg)

    # Case A: Sub-season / short package (`1m`, `2m`, `3m`, `6m`, `half_season`, short `custom_range`)
    if plan.period_fraction < 0.999 and not plan.blocked_by_default:
        use_ongoing = has_ongoing and plan.uses_ongoing_season
        if use_ongoing:
            comp_map = ongoing_comp
            s_yr = gdate.year if gdate.month >= 7 else gdate.year - 1
            modeled = _get_modeled_competitions(comp_map)
            act_ctx = _build_activity_contexts_for_season(
                loaded.players,
                season_year=None,
                player_hist_summary=player_hist_summary,
                ongoing_totals=ongoing_totals,
                modeled_comps=modeled,
                active_injuries_clamped=clamped_inj if ongoing_inj_verified else {},
                unverified_injury_uids=unver_inj if ongoing_inj_verified else set(),
                season_fraction=plan.period_fraction,
                period_days=365.0 * plan.period_fraction,
                injury_data_verified=ongoing_inj_verified,
            )
            eff_youth = youth_records if youth_records is not None else _extract_non_competitive_records_for_season(
                loaded, season_year=s_yr, use_ongoing=True
            )
            # Ongoing season elapsed months (Aug -> game_date, clamped 3..12) so we NEVER over-annualize!
            ambig_months = max(3.0, min(12.0, plan.period_fraction * 12.0))
        else:
            s_yr = plan.target_completed_seasons[-1]
            comp_map = by_year_comp.get(s_yr, {})
            modeled = _get_modeled_competitions(comp_map)
            s_inj, s_unver, s_inj_ver = _season_injury_context(s_yr)
            act_ctx = _build_activity_contexts_for_season(
                loaded.players,
                season_year=s_yr,
                player_hist_summary=player_hist_summary,
                ongoing_totals=None,
                modeled_comps=modeled,
                active_injuries_clamped=s_inj,
                unverified_injury_uids=s_unver,
                season_fraction=plan.period_fraction,
                period_days=365.0 * plan.period_fraction,
                injury_data_verified=s_inj_ver,
            )
            eff_youth = youth_records if youth_records is not None else _extract_non_competitive_records_for_season(
                loaded, season_year=s_yr, use_ongoing=False
            )
            # Full completed season data -> data_months=12.0 (NEVER double-annualize approximate data!)
            ambig_months = 12.0

        res = engine.evaluate_normalized(
            players=loaded.players,
            by_comp=comp_map,
            game_date=gdate,
            default_season_year=s_yr,
            youth_records=eff_youth,
            activity_contexts=act_ctx,
            prev_states=None,
            package_cap=plan.package_max_cap,
            period_fraction=plan.period_fraction,
            allow_roll_season=False,  # Partial season NEVER triggers RollSeason (§11)
            ambiguous_data_months=ambig_months,
        )
        bal_evals, bal_rep = apply_gain_first_protective_balance(res.evaluations, plan.package_max_cap)
        bal_res = V2RunResult(cfg, gdate, res.normalization, bal_evals, res.next_states, plan.package_max_cap)
        s = bal_res.summary
        s["protective_balance"] = bal_rep.to_dict()
        math_err = _check_summary_math(s)
        return V2PackageRunResult(
            plan=plan,
            config=cfg,
            game_date=gdate,
            seasons_evaluated=(s_yr,),
            evaluations=bal_evals,
            per_season_summaries=[{"season_year": s_yr, **s}],
            summary=s,
            math_reconciliation_errors=math_err,
            protective_balance=bal_rep,
        )

    # Case B: Single completed season (`full_season`, `1y`)
    target_seasons = list(plan.target_completed_seasons)
    if len(target_seasons) == 1:
        yr = target_seasons[0]
        prior_years = [y for y in completed_years if y < yr]
        lookback_states = _compute_readonly_rollseason_lookback(loaded.players, prior_years, by_year_comp, cfg)
        comp_yr = by_year_comp.get(yr, {})
        modeled = _get_modeled_competitions(comp_yr)
        s_inj, s_unver, s_inj_ver = _season_injury_context(yr)
        act_ctx = _build_activity_contexts_for_season(
            loaded.players,
            season_year=yr,
            player_hist_summary=player_hist_summary,
            ongoing_totals=None,
            modeled_comps=modeled,
            active_injuries_clamped=s_inj,
            unverified_injury_uids=s_unver,
            season_fraction=1.0,
            period_days=365.0,
            injury_data_verified=s_inj_ver,
        )
        eff_youth = youth_records if youth_records is not None else _extract_non_competitive_records_for_season(
            loaded, season_year=yr, use_ongoing=False
        )
        res = engine.evaluate_normalized(
            players=loaded.players,
            by_comp=comp_yr,
            game_date=gdate,
            default_season_year=yr,
            youth_records=eff_youth,
            activity_contexts=act_ctx,
            prev_states=lookback_states,
            package_cap=cfg.real_pa_season_cap,
            period_fraction=1.0,
            allow_roll_season=True,
            ambiguous_data_months=12.0,
        )
        bal_evals, bal_rep = apply_gain_first_protective_balance(res.evaluations, cfg.real_pa_season_cap)
        bal_res = V2RunResult(cfg, gdate, res.normalization, bal_evals, res.next_states, cfg.real_pa_season_cap)
        s = bal_res.summary
        s["protective_balance"] = bal_rep.to_dict()
        math_err = _check_summary_math(s)
        return V2PackageRunResult(
            plan=plan,
            config=cfg,
            game_date=gdate,
            seasons_evaluated=(yr,),
            evaluations=bal_evals,
            per_season_summaries=[{"season_year": yr, **s}],
            summary=s,
            math_reconciliation_errors=math_err,
            protective_balance=bal_rep,
        )

    # Case C: Multi-season chronological package (`2y`, `3y`, `5y`, `all_career`, long `custom_range`)
    if not target_seasons:
        warn_note = "Seçilen tarih aralığı/paket için doğrulanmış geçmiş sezon verisi bulunamadı; yanıltıcı tam analiz üretilmedi."
        if warn_note not in plan.missing_data_notes:
            plan = replace(
                plan,
                missing_data_notes=(*plan.missing_data_notes, warn_note),
                blocked_by_default=True,
            )
        empty_s = V2RunResult(cfg, gdate, None, [], {}, plan.package_max_cap).summary
        return V2PackageRunResult(plan, cfg, gdate, (), [], [], empty_s, 0)

    latest_ref_yr = target_seasons[-1]
    initial_pa = {p.uid: p.pa for p in loaded.players}
    running_pa = dict(initial_pa)
    carry_roll: dict[int, V2PlayerSeasonState] = {}

    # Accumulate per-mechanism sums across the chronological seasons
    acc_pro: dict[int, int] = defaultdict(int)
    acc_raw_pro: dict[int, int] = defaultdict(int)
    acc_sub: dict[int, int] = defaultdict(int)
    acc_youth: dict[int, int] = defaultdict(int)
    acc_res: dict[int, int] = defaultdict(int)
    acc_amb: dict[int, int] = defaultdict(int)
    acc_bt: dict[int, int] = defaultdict(int)
    acc_act: dict[int, int] = defaultdict(int)
    acc_base_act: dict[int, float] = defaultdict(float)
    acc_inj_rel: dict[int, float] = defaultdict(float)
    acc_roll: dict[int, int] = defaultdict(int)
    acc_raw: dict[int, float] = defaultdict(float)
    acc_unapp: dict[int, float] = defaultdict(float)
    last_ev: dict[int, V2PlayerEvaluation] = {}
    ever_evaluated: set[int] = set()

    per_season_summaries: list[dict] = []
    math_errors = 0

    for yr in target_seasons:
        yb = max(0, latest_ref_yr - yr)
        season_players = [
            replace(p, age=max(14, p.age - yb) if p.age is not None else None, pa=running_pa[p.uid])
            for p in loaded.players
        ]
        # Independent ±12 season budget per season; carry ONLY RollSeason streak!
        season_prev = {
            uid: V2PlayerSeasonState(
                player_uid=uid,
                season_year=yr,
                bad_seasons=st.bad_seasons,
                last_roll_season_year=st.last_roll_season_year,
            )
            for uid, st in carry_roll.items()
        }
        # Only use injury intervals & Inactivity for seasons explicitly verified for injury coverage (FMAE-011.3 A1)
        inj_for_yr, unver_for_yr, inj_ver_for_yr = _season_injury_context(yr)
        comp_yr = by_year_comp.get(yr, {})
        modeled = _get_modeled_competitions(comp_yr)
        act_ctx = _build_activity_contexts_for_season(
            season_players,
            season_year=yr,
            player_hist_summary=player_hist_summary,
            ongoing_totals=None,
            modeled_comps=modeled,
            active_injuries_clamped=inj_for_yr,
            unverified_injury_uids=unver_for_yr,
            season_fraction=1.0,
            period_days=365.0,
            injury_data_verified=inj_ver_for_yr,
        )
        eff_youth = (
            youth_records
            if (youth_records is not None and yr == latest_ref_yr)
            else _extract_non_competitive_records_for_season(loaded, season_year=yr, use_ongoing=False)
        )
        res = engine.evaluate_normalized(
            players=season_players,
            by_comp=comp_yr,
            game_date=gdate,
            default_season_year=yr,
            youth_records=eff_youth,
            activity_contexts=act_ctx,
            prev_states=season_prev,
            package_cap=cfg.real_pa_season_cap,
            period_fraction=1.0,
            allow_roll_season=True,
            ambiguous_data_months=12.0,
        )
        s = res.summary
        math_errors += _check_summary_math(s)
        per_season_summaries.append({"season_year": yr, **s})

        for ev in res.evaluations:
            if ev.status != "skipped":
                ever_evaluated.add(ev.uid)
                if ev.final_delta_pa != 0 and ev.new_pa is not None:
                    running_pa[ev.uid] = ev.new_pa
                acc_pro[ev.uid] += ev.pro_delta
                acc_raw_pro[ev.uid] += ev.raw_pro_delta
                acc_sub[ev.uid] += ev.sub_delta
                acc_youth[ev.uid] += ev.youth_delta
                acc_res[ev.uid] += ev.reserve_delta
                acc_amb[ev.uid] += ev.ambiguous_delta
                acc_bt[ev.uid] += ev.breakthrough_delta
                acc_act[ev.uid] += ev.activity_delta
                acc_base_act[ev.uid] += ev.base_activity_loss
                acc_inj_rel[ev.uid] += ev.injury_relief_amount
                acc_roll[ev.uid] += ev.roll_season_delta
                acc_raw[ev.uid] += ev.raw_total_delta
                acc_unapp[ev.uid] += ev.unapplied_due_to_caps
            last_ev[ev.uid] = ev
        carry_roll = res.next_states

    # Build consolidated multi-season player evaluations
    final_evals: list[V2PlayerEvaluation] = []
    for p in loaded.players:
        old_p = initial_pa[p.uid]
        new_p = running_pa[p.uid]
        le = last_ev.get(p.uid)
        if p.uid not in ever_evaluated or old_p is None or new_p is None:
            final_evals.append(
                V2PlayerEvaluation(
                    uid=p.uid, unique_id=p.unique_id or p.uid, name=p.name, age=p.age,
                    club_name=p.club_name, pos_group=p.pos_group, season_year=None,
                    competition_ref=le.competition_ref if le else None, ca=p.ca, old_pa=old_p, new_pa=old_p,
                    pro_delta=0, youth_delta=0, reserve_delta=0, ambiguous_delta=0,
                    breakthrough_delta=0, activity_delta=0, injury_delta=0, roll_season_delta=0,
                    raw_total_delta=0.0, unapplied_due_to_caps=0.0, final_delta_pa=0,
                    evaluation_path="skipped", data_confidence="BELIRSIZ", status="skipped",
                    reason=le.reason if le else "değerlendirilebilir sezon bulunamadı",
                )
            )
            continue
        delta = new_p - old_p
        st_str = "evaluated_up" if delta > 0 else ("evaluated_down" if delta < 0 else "evaluated_unchanged")
        final_evals.append(
            V2PlayerEvaluation(
                uid=p.uid, unique_id=p.unique_id or p.uid, name=p.name, age=p.age,
                club_name=p.club_name, pos_group=p.pos_group, season_year=latest_ref_yr,
                competition_ref=le.competition_ref if le else None, ca=p.ca, old_pa=old_p, new_pa=new_p,
                pro_delta=acc_pro[p.uid], youth_delta=acc_youth[p.uid], reserve_delta=acc_res[p.uid],
                ambiguous_delta=acc_amb[p.uid], breakthrough_delta=acc_bt[p.uid],
                activity_delta=acc_act[p.uid], injury_delta=0, roll_season_delta=acc_roll[p.uid],
                raw_total_delta=round(acc_raw[p.uid], 2), unapplied_due_to_caps=round(acc_unapp[p.uid], 2),
                final_delta_pa=delta,
                evaluation_path=le.evaluation_path if le else "professional",
                data_confidence="YAKLASIK",
                status=st_str,
                reason=f"{len(target_seasons)} sezon kronolojik ({target_seasons[0]}–{target_seasons[-1]}): {delta:+d} PA | " + (le.reason if le else ""),
                league_apps=le.league_apps if le else 0,
                league_minutes=le.league_minutes if le else 0,
                league_rating=le.league_rating if le else None,
                expected_rating=le.expected_rating if le else None,
                diff=le.diff if le else None,
                verified_injury_days=le.verified_injury_days if le else 0,
                base_activity_loss=round(acc_base_act[p.uid], 2),
                injury_relief_amount=round(acc_inj_rel[p.uid], 2),
                sub_delta=acc_sub[p.uid],
                total_apps=le.total_apps if le else 0,
                total_minutes=le.total_minutes if le else 0,
                playing_time_reliability=le.playing_time_reliability if le else None,
                raw_pro_delta=acc_raw_pro[p.uid],
            )
        )

    bal_evals, bal_rep = apply_gain_first_protective_balance(final_evals, plan.package_max_cap)
    cum_res = V2RunResult(cfg, gdate, None, bal_evals, carry_roll, plan.package_max_cap)
    cum_s = cum_res.summary
    cum_s["protective_balance"] = bal_rep.to_dict()
    math_errors += _check_summary_math(cum_s)
    return V2PackageRunResult(
        plan=plan,
        config=cfg,
        game_date=gdate,
        seasons_evaluated=tuple(target_seasons),
        evaluations=bal_evals,
        per_season_summaries=per_season_summaries,
        summary=cum_s,
        math_reconciliation_errors=math_errors,
        protective_balance=bal_rep,
    )


def _check_summary_math(s: dict) -> int:
    """Return 0 if summary metrics and frequency histogram reconcile 100%, else 1."""
    freq = s["freq"]
    f_sum = sum(freq.values())
    f_up = sum(v for k, v in freq.items() if int(k) > 0)
    f_dn = sum(v for k, v in freq.items() if int(k) < 0)
    f_net = sum(int(k) * v for k, v in freq.items())
    if f_sum != s["evaluated"] or f_up != s["up"] or f_dn != s["down"] or f_net != s["net_pa"]:
        return 1
    return 0
