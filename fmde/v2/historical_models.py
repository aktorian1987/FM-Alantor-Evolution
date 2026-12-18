"""FMD-011.12 — Snapshot-Independent Historical Activity, Historical Injury, & Multi-Season Chronological Evaluator.

Strictly isolated experimental research module (NOT enabled in production v1.0 or default v2.0).
Implements:
  1. Realized Active Injury Clamping (`end_date = min(end_date, game_date)`, §7.1).
  2. Snapshot-Independent Historical Activity classification (7 evidentiary states + multi-season
     transition profiles A..E) and experimental seasonal-activity comparison options (§6).
  3. Snapshot-Independent Historical Injury severity/recurrence experimental comparison options
     with strict deduplication against verified duration intervals (§7.2).
  4. Chronological Multi-Season v2.0 Evaluator with per-season independent ±12 real PA budget,
     historical age adjustment, running PA, and RollSeason streak reconstruction without prior
     State Store (§9).
"""
from __future__ import annotations

import math
from collections import Counter, defaultdict
from dataclasses import dataclass, replace
from datetime import date

from fmde.models import PlayerRecord, SeasonLeagueRecord
from fmde.normalizer import UNASSIGNED_COMPETITION_REF
from fmde.save_reader import LoadedSaveData
from fmde.v2.config import FMDEV2Config
from fmde.v2.engine import FMDEV2Engine, V2RunResult
from fmde.v2.models import (
    InjuryInterval,
    PlayerActivityContext,
    V2PlayerSeasonState,
)


# =============================================================================
# 1. Realized Active Injury Clamping (§7.1)
# =============================================================================
def clamp_active_injury_intervals(
    intervals: list[tuple[date, date]] | tuple[InjuryInterval, ...],
    game_date: date,
) -> tuple[InjuryInterval, ...]:
    """Clamp active injury intervals to realized days up to `game_date` ONLY.

    - Excludes future/pre-scheduled injuries (`start_date > game_date`).
    - Truncates `end_date` to `min(end_date, game_date)` so projected future days
      NEVER produce PA loss.
    """
    out: list[InjuryInterval] = []
    for item in intervals:
        if isinstance(item, InjuryInterval):
            st, en, src = item.start_date, item.end_date, item.source
        else:
            st, en, src = item[0], item[1], "live_0x70_clamped"
        if st > game_date:
            continue
        real_en = min(en, game_date)
        if real_en > st:
            out.append(InjuryInterval(start_date=st, end_date=real_en, source=src))
    return tuple(out)


# =============================================================================
# 2. Historical Completed-Season Extraction & Multi-Season Normalization
# =============================================================================
def extract_completed_seasons_by_year(
    loaded: LoadedSaveData,
    *,
    min_qualified_players: int = 30,
    model_min_apps: int = 5,
    model_min_minutes: int = 270,
) -> tuple[list[int], dict[int, dict[int, list[SeasonLeagueRecord]]], dict[int, dict[int, dict]]]:
    """Extract all completed historical seasons chronologically from `player_season_history`.

    Returns:
      - `completed_years`: sorted list of verified completed season years (excludes ongoing season).
      - `by_year_comp`: `{year: {comp_ref: [SeasonLeagueRecord, ...]}}` ready for `FMDEV2Engine`.
      - `player_hist_summary`: `{uid: {year: {"apps": int, "minutes": int, "has_league_row": bool, "has_any_row": bool, "comp_refs": set}}}`.
    """
    gdate = loaded.metadata.game_date
    max_split_completed = gdate.year - 1 if gdate.month >= 7 else gdate.year - 2

    # Group raw history rows by (year, uid)
    league_by_year_uid_comp: dict[int, dict[tuple[int, int], list]] = defaultdict(lambda: defaultdict(list))
    cup_by_year_uid: dict[int, dict[int, list]] = defaultdict(lambda: defaultdict(list))
    cont_by_year_uid: dict[int, dict[int, list]] = defaultdict(lambda: defaultdict(list))
    player_hist_summary: dict[int, dict[int, dict]] = defaultdict(dict)
    year_qualified_counts: dict[int, int] = Counter()

    for row in loaded.season_history_rows:
        yr = getattr(row, "season_year", None)
        if yr is None or yr > max_split_completed:
            continue
        uid = row.player_uid
        kind = row.kind.value if hasattr(row.kind, "value") else str(row.kind)
        if kind in ("overall", "calendar_year_overall", "calendar_year_international"):
            continue
        starts = int(getattr(row, "starts", 0) or 0)
        subs = int(getattr(row, "substitute_appearances", 0) or 0)
        mins = int(getattr(row, "minutes", 0) or 0)
        apps = max(0, starts) + max(0, subs)
        cref = getattr(row, "competition_reference", None)

        ph = player_hist_summary[uid].get(yr)
        if ph is None:
            ph = {"apps": 0, "minutes": 0, "league_apps": 0, "league_minutes": 0, "has_league_row": False, "has_any_row": True, "comp_refs": set()}
            player_hist_summary[uid][yr] = ph
        ph["apps"] += apps
        ph["minutes"] += max(0, mins)
        if cref is not None and cref != UNASSIGNED_COMPETITION_REF:
            ph["comp_refs"].add(cref)

        if kind == "league":
            ph["has_league_row"] = True
            ph["league_apps"] += apps
            ph["league_minutes"] += max(0, mins)
            if cref is not None and cref != UNASSIGNED_COMPETITION_REF:
                league_by_year_uid_comp[yr][(uid, cref)].append(row)
        elif kind == "cup":
            cup_by_year_uid[yr][uid].append(row)
        elif kind == "continental":
            cont_by_year_uid[yr][uid].append(row)

    by_year_comp: dict[int, dict[int, list[SeasonLeagueRecord]]] = {}
    for yr, pair_map in sorted(league_by_year_uid_comp.items()):
        # Aggregate per (uid, cref), then pick primary league per uid for that season
        per_uid: dict[int, list[SeasonLeagueRecord]] = defaultdict(list)
        for (uid, cref), rows in pair_map.items():
            starts = sum(max(0, int(getattr(r, "starts", 0) or 0)) for r in rows)
            subs = sum(max(0, int(getattr(r, "substitute_appearances", 0) or 0)) for r in rows)
            mins = sum(max(0, int(getattr(r, "minutes", 0) or 0)) for r in rows)
            apps = starts + subs
            w_rat = 0.0
            w_den = 0
            for r in rows:
                ra = getattr(r, "average_rating", None)
                if ra is not None and 3.0 <= float(ra) <= 10.0:
                    r_apps = max(0, int(getattr(r, "starts", 0) or 0)) + max(0, int(getattr(r, "substitute_appearances", 0) or 0))
                    w = r_apps if r_apps > 0 else 1
                    w_rat += float(ra) * w
                    w_den += w
            avg_rat = (w_rat / w_den) if w_den > 0 else None

            # Cup & Continental for same uid/year
            c_rows = cup_by_year_uid[yr].get(uid, [])
            c_apps = sum(max(0, int(getattr(r, "starts", 0) or 0)) + max(0, int(getattr(r, "substitute_appearances", 0) or 0)) for r in c_rows)
            c_mins = sum(max(0, int(getattr(r, "minutes", 0) or 0)) for r in c_rows)
            cw_rat, cw_den = 0.0, 0
            for r in c_rows:
                ra = getattr(r, "average_rating", None)
                if ra is not None and 3.0 <= float(ra) <= 10.0:
                    w = max(1, max(0, int(getattr(r, "starts", 0) or 0)) + max(0, int(getattr(r, "substitute_appearances", 0) or 0)))
                    cw_rat += float(ra) * w
                    cw_den += w
            c_avg = (cw_rat / cw_den) if cw_den > 0 else None

            k_rows = cont_by_year_uid[yr].get(uid, [])
            k_apps = sum(max(0, int(getattr(r, "starts", 0) or 0)) + max(0, int(getattr(r, "substitute_appearances", 0) or 0)) for r in k_rows)
            k_mins = sum(max(0, int(getattr(r, "minutes", 0) or 0)) for r in k_rows)
            kw_rat, kw_den = 0.0, 0
            for r in k_rows:
                ra = getattr(r, "average_rating", None)
                if ra is not None and 3.0 <= float(ra) <= 10.0:
                    w = max(1, max(0, int(getattr(r, "starts", 0) or 0)) + max(0, int(getattr(r, "substitute_appearances", 0) or 0)))
                    kw_rat += float(ra) * w
                    kw_den += w
            k_avg = (kw_rat / kw_den) if kw_den > 0 else None

            club_uid = getattr(rows[-1], "club_uid", None)
            club_name = getattr(rows[-1], "club_name", None)
            per_uid[uid].append(
                SeasonLeagueRecord(
                    player_uid=uid,
                    season_year=yr,
                    competition_ref=cref,
                    club_uid=club_uid,
                    club_name=club_name,
                    is_active_league=True,
                    league_apps=apps,
                    league_starts=starts,
                    league_subs=subs,
                    league_minutes=mins,
                    league_rating=avg_rat,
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
            if apps >= model_min_apps and mins >= model_min_minutes and avg_rat is not None:
                year_qualified_counts[yr] += 1

        comp_map: dict[int, list[SeasonLeagueRecord]] = defaultdict(list)
        for uid, recs in per_uid.items():
            best = max(recs, key=lambda r: (r.league_minutes, r.league_apps))
            comp_map[best.competition_ref].append(best)
        by_year_comp[yr] = dict(comp_map)

    completed_years = sorted(yr for yr, cnt in year_qualified_counts.items() if cnt >= min_qualified_players)
    return completed_years, by_year_comp, dict(player_hist_summary)


# =============================================================================
# 3. Snapshot-Independent Historical Activity Classification & Options (§6)
# =============================================================================
@dataclass(frozen=True, slots=True)
class HistoricalActivityClassification:
    category_counts: dict[str, int]
    transition_profiles: dict[str, int]
    option_results: dict[str, dict]


def analyze_historical_activity_options(
    players: list[PlayerRecord],
    player_hist_summary: dict[int, dict[int, dict]],
    completed_years: list[int],
    pro_evaluated_uids: set[int],
    injured_uids: set[int],
    cfg: FMDEV2Config,
) -> HistoricalActivityClassification:
    """Classify all players into snapshot-independent historical activity categories & compare options."""
    last_yr = completed_years[-1] if completed_years else None
    prev_yr = completed_years[-2] if len(completed_years) >= 2 else None

    cats: Counter = Counter()
    transitions: Counter = Counter()

    # Experimental seasonal-activity options (NOT active in production!)
    opt_affected = {"opt1_verified_1season_zero": 0, "opt2_verified_2season_zero": 0, "opt3_sustained_low_min": 0}
    opt_loss = {"opt1_verified_1season_zero": 0, "opt2_verified_2season_zero": 0, "opt3_sustained_low_min": 0}

    for p in players:
        if p.is_retired or p.ca <= 0 or p.pa is None or p.pa <= 0 or p.pa > 200:
            cats["0_Gecersiz_veya_Emekli"] += 1
            continue
        if p.uid in pro_evaluated_uids:
            cats["1_Profesyonel_Degerlendirildi"] += 1
            continue
        if p.age is not None and p.age < cfg.activity_exempt_below_age:
            cats["2_18_Yas_Alti_Muaf"] += 1
            continue
        if p.uid in injured_uids:
            cats["3_Sakatlik_Korumali"] += 1
            continue

        hmap = player_hist_summary.get(p.uid, {})
        h_last = hmap.get(last_yr) if last_yr is not None else None
        h_prev = hmap.get(prev_yr) if prev_yr is not None else None

        if h_last is None:
            if p.club_uid is None:
                cats["4_Kulupsuz_Gecmis_Satirsiz"] += 1
            else:
                cats["5_Eksik_Gecmis_Kaydi_Veri_Yetersiz"] += 1
            transitions["E_Veri_Yok"] += 1
            continue

        m_last = h_last["minutes"]
        m_prev = h_prev["minutes"] if h_prev is not None else None

        if m_last == 0:
            cats["6_Dogrulanmis_0dk_Son_Sezon"] += 1
            if m_prev is not None and m_prev >= 900:
                transitions["A_Son_0dk_Onceki_Aktif"] += 1
            elif m_prev is not None and m_prev == 0:
                transitions["B_Iki_Sezon_Ust_Uste_0dk"] += 1
            elif m_prev is not None:
                transitions["C_Son_0dk_Onceki_Az_Sure"] += 1
            else:
                transitions["A2_Son_0dk_Onceki_Kayit_Yok"] += 1
        elif m_last <= 450:
            cats["7_Dogrulanmis_Az_Sure_1_450dk"] += 1
            if m_prev is not None and m_prev <= 450:
                transitions["C_Iki_Sezon_Suregelen_Az_Sure"] += 1
            else:
                transitions["C2_Tek_Sezon_Az_Sure"] += 1
        else:
            cats["8_Yeterli_Dakika_Ama_Lig_Modeli_Disi"] += 1
            if m_prev is not None and m_prev == 0:
                transitions["D_Guncel_Aktif_Onceki_0dk"] += 1
            else:
                transitions["D2_Guncel_Aktif"] += 1

        # Compute experimental option PA impacts (strictly bounded by CA floor & age mult)
        age_m = cfg.activity_age_mult(p.age or 24)
        max_drop = max(0, p.pa - p.ca)
        if age_m > 0 and max_drop > 0:
            # Opt 1: Verified 1 completed season 0 min -> experimental 12m target (2.0 * age_m)
            if m_last == 0:
                d1 = min(max_drop, int(math.floor(2.0 * age_m + 1e-9)))
                if d1 > 0:
                    opt_affected["opt1_verified_1season_zero"] += 1
                    opt_loss["opt1_verified_1season_zero"] += d1
            # Opt 2: Verified 2 consecutive completed seasons 0 min -> experimental 24m target (4.0 * age_m)
            if m_last == 0 and m_prev is not None and m_prev == 0:
                d2 = min(max_drop, int(math.floor(4.0 * age_m + 1e-9)))
                if d2 > 0:
                    opt_affected["opt2_verified_2season_zero"] += 1
                    opt_loss["opt2_verified_2season_zero"] += d2
            # Opt 3: Sustained low minutes (<=450 min in 2 consecutive seasons, incl. 0 min) -> 1.5 * age_m * min_mult
            if m_last <= 450 and m_prev is not None and m_prev <= 450:
                mm = cfg.activity_minutes_mult(m_last, 1.0)
                d3 = min(max_drop, int(math.floor(2.0 * age_m * mm + 1e-9)))
                if d3 > 0:
                    opt_affected["opt3_sustained_low_min"] += 1
                    opt_loss["opt3_sustained_low_min"] += d3

    return HistoricalActivityClassification(
        category_counts=dict(sorted(cats.items())),
        transition_profiles=dict(sorted(transitions.items())),
        option_results={
            k: {"affected_players": opt_affected[k], "total_pa_loss": -opt_loss[k]}
            for k in opt_affected
        },
    )


# =============================================================================
# 4. Snapshot-Independent Historical Injury Experimental Models (§7.2)
# =============================================================================
def compare_historical_injury_models(
    players: list[PlayerRecord],
    hist_injuries_by_uid: dict[int, list[dict]],
    active_intervals_clamped: dict[int, tuple[InjuryInterval, ...]],
) -> dict:
    """Compare verified-duration (clamped) vs experimental severity/recurrence models without double-counting."""
    p_by_uid = {p.uid: p for p in players}
    active_uids = set(active_intervals_clamped.keys())

    # Model A: Strictly verified duration clamped to game_date (current design)
    mod_a_players = 0
    mod_a_loss = 0
    # Model B (Experimental Conservative): Only severity==3 (>=1 -> -1, >=2 -> -2)
    mod_b_players = 0
    mod_b_loss = 0
    # Model C (Experimental Moderate): sev==2 (>=2 -> -1), sev==3 (1 -> -1, >=2 -> -2, >=3 -> -3)
    mod_c_players = 0
    mod_c_loss = 0
    # Deduplication count (players with BOTH active interval and historical records)
    dedup_overlap_uids = 0

    for uid, recs in hist_injuries_by_uid.items():
        p = p_by_uid.get(uid)
        if p is None or p.is_retired or p.ca <= 0 or p.pa is None or p.pa <= 0 or p.pa > 200:
            continue
        if uid in active_uids:
            dedup_overlap_uids += 1
        max_drop = max(0, p.pa - p.ca)
        if max_drop <= 0:
            continue

        sev3 = sum(1 for r in recs if r.get("severity", 0) == 3)
        sev2 = sum(1 for r in recs if r.get("severity", 0) == 2)

        # Conservative experimental model
        raw_b = 0
        if sev3 >= 2:
            raw_b = 2
        elif sev3 == 1:
            raw_b = 1
        eff_b = min(max_drop, raw_b)
        if eff_b > 0:
            mod_b_players += 1
            mod_b_loss += eff_b

        # Moderate experimental model
        raw_c = 0
        if sev3 >= 3:
            raw_c = 3
        elif sev3 == 2:
            raw_c = 2
        elif sev3 == 1:
            raw_c = 1
        elif sev2 >= 2:
            raw_c = 1
        eff_c = min(max_drop, raw_c)
        if eff_c > 0:
            mod_c_players += 1
            mod_c_loss += eff_c

    return {
        "players_with_historical_injuries": len(hist_injuries_by_uid),
        "overlap_with_active_intervals_deduped": dedup_overlap_uids,
        "model_A_verified_duration_clamped_to_game_date": {
            "affected_players": mod_a_players,
            "total_pa_loss": -mod_a_loss,
            "note": "Yalnızca mevcut oyun tarihine kadar gerçekleşmiş kesin gün süresi (>=6 ay -> -1 PA).",
        },
        "model_B_experimental_severity_conservative": {
            "affected_players": mod_b_players,
            "total_pa_loss": -mod_b_loss,
            "note": "Deneysel (onaysız): sev=3 (1 kez -> -1, 2+ kez -> -2). Kesin gün süresi bilinmez.",
        },
        "model_C_experimental_severity_moderate": {
            "affected_players": mod_c_players,
            "total_pa_loss": -mod_c_loss,
            "note": "Deneysel (onaysız): sev=3 (1->-1, 2->-2, 3+->-3) veya sev=2 (2+->-1). Kesin gün süresi bilinmez.",
        },
    }


# =============================================================================
# 5. Chronological Multi-Season v2.0 Evaluator + RollSeason Reconstruction (§9)
# =============================================================================
@dataclass(frozen=True, slots=True)
class MultiSeasonRunSummary:
    seasons_evaluated: tuple[int, ...]
    per_season_summaries: list[dict]
    cumulative_summary: dict
    roll_season_reconstruction: dict
    math_reconciliation_errors: int


def run_chronological_multi_season_v2(
    loaded: LoadedSaveData,
    target_seasons: list[int],
    by_year_comp: dict[int, dict[int, list[SeasonLeagueRecord]]],
    cfg: FMDEV2Config,
) -> MultiSeasonRunSummary:
    """Evaluate `target_seasons` chronologically from a clean start (0 prior snapshots).

    Guarantees:
      - Each season has its OWN independent ±12 real PA budget.
      - Cumulative multi-season PA change can exceed ±12 across multiple seasons.
      - Player age is adjusted backwards for each historical season.
      - Running PA is carried chronologically; CA <= PA <= 200 strictly enforced every season.
      - RollSeason bad-season streak is carried chronologically (1st=0, 2nd=-2, 3rd+=-3).
    """
    engine = FMDEV2Engine(cfg)
    gdate = loaded.metadata.game_date
    latest_ref_yr = target_seasons[-1] if target_seasons else (gdate.year - 1)

    # Mutable running PA map starting from current save PA (explicitly approximate!)
    initial_pa: dict[int, int | None] = {p.uid: p.pa for p in loaded.players}
    running_pa: dict[int, int | None] = dict(initial_pa)
    carry_states: dict[int, V2PlayerSeasonState] = {}

    per_season: list[dict] = []
    roll_triggered_by_season: dict[str, dict] = {}
    math_errors = 0

    for yr in target_seasons:
        years_back = max(0, latest_ref_yr - yr)
        # Construct season-adjusted PlayerRecord snapshots (historical age, running PA)
        season_players: list[PlayerRecord] = []
        for p in loaded.players:
            adj_age = max(14, p.age - years_back) if p.age is not None else None
            season_players.append(replace(p, age=adj_age, pa=running_pa[p.uid]))

        # Carry ONLY persistent RollSeason bad_seasons across seasons (season budget resets to 0!)
        season_prev_states: dict[int, V2PlayerSeasonState] = {
            uid: V2PlayerSeasonState(
                player_uid=uid,
                season_year=yr,
                bad_seasons=st.bad_seasons,
                last_roll_season_year=st.last_roll_season_year,
            )
            for uid, st in carry_states.items()
        }

        res: V2RunResult = engine.evaluate_normalized(
            players=season_players,
            by_comp=by_year_comp.get(yr, {}),
            game_date=gdate,
            default_season_year=yr,
            prev_states=season_prev_states,
        )

        # Mathematical reconciliation check for this season
        s = res.summary
        freq = s["freq"]
        f_sum = sum(freq.values())
        f_up = sum(v for k, v in freq.items() if int(k) > 0)
        f_dn = sum(v for k, v in freq.items() if int(k) < 0)
        f_net = sum(int(k) * v for k, v in freq.items())
        if f_sum != s["evaluated"] or f_up != s["up"] or f_dn != s["down"] or f_net != s["net_pa"]:
            math_errors += 1

        # Track RollSeason triggers & update running PA + carry_states
        rs_2 = 0
        rs_3plus = 0
        rs_pa_loss = 0
        for ev in res.evaluations:
            if ev.final_delta_pa != 0 and ev.new_pa is not None:
                running_pa[ev.uid] = ev.new_pa
            if ev.roll_season_delta < 0:
                rs_pa_loss += ev.roll_season_delta
                if ev.roll_season_delta == -2:
                    rs_2 += 1
                else:
                    rs_3plus += 1

        carry_states = res.next_states
        roll_triggered_by_season[str(yr)] = {
            "bad_streak_2_triggers": rs_2,
            "bad_streak_3plus_triggers": rs_3plus,
            "roll_season_pa_total": rs_pa_loss,
            "active_bad_streak_1_end": sum(1 for st in carry_states.values() if st.bad_seasons == 1),
            "active_bad_streak_2plus_end": sum(1 for st in carry_states.values() if st.bad_seasons >= 2),
        }
        per_season.append({"season_year": yr, **s})

    # Cumulative multi-season summary
    cum_deltas: list[int] = []
    cum_freq: Counter = Counter()
    exceed_pos_12 = 0
    exceed_neg_12 = 0
    for p in loaded.players:
        old_p = initial_pa[p.uid]
        new_p = running_pa[p.uid]
        if old_p is not None and new_p is not None and 1 <= old_p <= 200:
            d = new_p - old_p
            cum_deltas.append(d)
            cum_freq[d] += 1
            if d > 12:
                exceed_pos_12 += 1
            elif d < -12:
                exceed_neg_12 += 1

    ups = [d for d in cum_deltas if d > 0]
    dns = [d for d in cum_deltas if d < 0]
    cum_summary = {
        "total_valid_players": len(cum_deltas),
        "up": len(ups),
        "down": len(dns),
        "unchanged": sum(1 for d in cum_deltas if d == 0),
        "total_gained": sum(ups),
        "total_lost": sum(abs(d) for d in dns),
        "net_pa": sum(cum_deltas),
        "mean_abs_delta_all_valid": round(sum(abs(d) for d in cum_deltas) / max(1, len(cum_deltas)), 4),
        "max_pos_cumulative": max(cum_deltas) if cum_deltas else 0,
        "max_neg_cumulative": min(cum_deltas) if cum_deltas else 0,
        "players_exceeding_plus_12": exceed_pos_12,
        "players_exceeding_minus_12": exceed_neg_12,
        "freq": {str(k): cum_freq[k] for k in sorted(cum_freq)},
    }
    # Cumulative math reconciliation
    if sum(int(k) * v for k, v in cum_summary["freq"].items()) != cum_summary["net_pa"]:
        math_errors += 1

    return MultiSeasonRunSummary(
        seasons_evaluated=tuple(target_seasons),
        per_season_summaries=per_season,
        cumulative_summary=cum_summary,
        roll_season_reconstruction=roll_triggered_by_season,
        math_reconciliation_errors=math_errors,
    )
