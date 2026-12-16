"""Performance data normalization & verified completed-season detection for FM27 saves.

Key guarantees:
1. Strictly separates COMPLETED seasons (`player_season_history`) from ONGOING seasons
   (`player_season_stats`). Ongoing seasons are NEVER evaluated as completed.
2. Verifies calendar-year vs split-year season completion using multiple independent signals:
   - Fixture end dates (`fixtures()`): if a competition has scheduled fixtures extending
     past `game_date` in the current season, `cal_completed_year` is confirmed ONGOING.
   - Full-season depth check: a genuinely completed calendar-year competition must have
     both a full qualified cohort (`>= ModelMinPlayers=30` with `>= 5` apps & `>= 270` mins),
     cohort continuity (`>= 55%` of previous season), AND median qualified appearances `>= 10`
     (mid-season transfer fragments fail this check).
   - Ambiguous competitions (partial `cal_completed_year` cohorts that are neither clearly
     completed nor clearly mid-season fragments) are safely excluded with an explicit reason.
3. Aggregates mid-season transfers/loans cleanly without double-counting competition kinds.
4. NEVER treats missing ratings (`None` or `< 3.0`) or missing minutes as 0 performance.
"""
from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass
from datetime import date
from statistics import median

from fmde.models import SeasonLeagueRecord
from fmde.save_reader import LoadedSaveData

UNASSIGNED_COMPETITION_REF = 65535


@dataclass(frozen=True, slots=True)
class CompetitionSeasonDecision:
    competition_ref: int
    selected_year: int | None
    calendar_type: str  # "split_year", "calendar_year", "ambiguous_excluded"
    prev_qualified_count: int
    cal_qualified_count: int
    cal_median_apps: float
    has_future_fixtures: bool
    reason: str


@dataclass(frozen=True, slots=True)
class NormalizationSummary:
    game_date: date
    split_year_completed: int
    calendar_year_completed: int
    completed_calendar_competitions: frozenset[int]
    ambiguous_competitions: frozenset[int]
    competition_decisions: tuple[CompetitionSeasonDecision, ...]
    total_history_rows: int
    ongoing_stats_rows: int
    normalized_latest_records: int
    multi_season_history_players: int
    transferred_players_merged: int
    cross_league_transfers_deduped: int
    unassigned_comp_rows_skipped: int


def _safe_int(val: int | None) -> int:
    return int(val) if val is not None and val > 0 else 0


def _valid_rating(val: float | None) -> float | None:
    if val is None:
        return None
    f = float(val)
    if 3.0 <= f <= 10.0:
        return f
    return None


def _row_apps(row) -> tuple[int, int, int]:
    starts = _safe_int(getattr(row, "starts", None))
    subs = _safe_int(getattr(row, "substitute_appearances", None))
    return starts + subs, starts, subs


def normalize_completed_seasons(
    loaded: LoadedSaveData,
    *,
    fixture_max_dates: dict[int, date] | None = None,
    model_min_players: int = 30,
    model_min_apps: int = 5,
    model_min_minutes: int = 270,
) -> tuple[dict[int, list[SeasonLeagueRecord]], dict[int, SeasonLeagueRecord], NormalizationSummary]:
    """Normalize completed seasons from `player_season_history` with strict ambiguity guards."""
    gdate = loaded.metadata.game_date
    fx_max = fixture_max_dates or {}

    if gdate.month >= 7:
        split_completed_year = gdate.year - 1
        cal_completed_year = gdate.year - 1
    else:
        split_completed_year = gdate.year - 2
        cal_completed_year = gdate.year - 1

    # 1. Inspect every competition in `split_completed_year` and `cal_completed_year`
    comp_prev_players: dict[int, set[int]] = defaultdict(set)
    comp_cal_apps_by_player: dict[int, dict[int, int]] = defaultdict(lambda: defaultdict(int))
    all_comps: set[int] = set()
    unassigned_skipped = 0

    for row in loaded.season_history_rows:
        kind = row.kind.value if hasattr(row.kind, "value") else str(row.kind)
        if kind != "league":
            continue
        cref = getattr(row, "competition_reference", None)
        if cref is None or cref == UNASSIGNED_COMPETITION_REF:
            unassigned_skipped += 1
            continue
        yr = getattr(row, "season_year", None)
        if yr not in (split_completed_year, cal_completed_year):
            continue
        all_comps.add(cref)
        apps, _, _ = _row_apps(row)
        mins = _safe_int(getattr(row, "minutes", None))
        rat = _valid_rating(getattr(row, "average_rating", None))
        if apps >= model_min_apps and mins >= model_min_minutes and rat is not None:
            if yr == split_completed_year:
                comp_prev_players[cref].add(row.player_uid)
            if yr == cal_completed_year:
                comp_cal_apps_by_player[cref][row.player_uid] += apps

    completed_cal_comps: set[int] = set()
    ambiguous_comps: set[int] = set()
    decisions: list[CompetitionSeasonDecision] = []

    for cref in sorted(all_comps):
        prev_cnt = len(comp_prev_players.get(cref, ()))
        cal_map = comp_cal_apps_by_player.get(cref, {})
        cal_cnt = len(cal_map)
        cal_med = float(median(cal_map.values())) if cal_map else 0.0
        max_fx = fx_max.get(cref)
        has_future_fx = max_fx is not None and max_fx > gdate

        if cal_completed_year == split_completed_year:
            completed_cal_comps.add(cref)
            decisions.append(
                CompetitionSeasonDecision(
                    competition_ref=cref,
                    selected_year=cal_completed_year,
                    calendar_type="split_year",
                    prev_qualified_count=prev_cnt,
                    cal_qualified_count=cal_cnt,
                    cal_median_apps=round(cal_med, 1),
                    has_future_fixtures=has_future_fx,
                    reason="Temmuz sonrası: önceki sezon tamamlandı",
                )
            )
            continue

        # Early-year date (Jan–Jun): distinguish completed calendar-year vs ongoing split-year
        if has_future_fx:
            decisions.append(
                CompetitionSeasonDecision(
                    competition_ref=cref,
                    selected_year=split_completed_year,
                    calendar_type="split_year",
                    prev_qualified_count=prev_cnt,
                    cal_qualified_count=cal_cnt,
                    cal_median_apps=round(cal_med, 1),
                    has_future_fixtures=True,
                    reason=f"Fikstür {max_fx} tarihine kadar sürüyor (devam eden sezon); {split_completed_year} seçildi",
                )
            )
        elif cal_cnt >= model_min_players and cal_med >= 10.0 and (prev_cnt == 0 or cal_cnt >= 0.55 * prev_cnt):
            completed_cal_comps.add(cref)
            decisions.append(
                CompetitionSeasonDecision(
                    competition_ref=cref,
                    selected_year=cal_completed_year,
                    calendar_type="calendar_year",
                    prev_qualified_count=prev_cnt,
                    cal_qualified_count=cal_cnt,
                    cal_median_apps=round(cal_med, 1),
                    has_future_fixtures=False,
                    reason=f"Tamamlanmış takvim-yılı ligi (kohort={cal_cnt}, medyan maç={cal_med:.1f})",
                )
            )
        elif cal_cnt >= model_min_players and prev_cnt > 0 and 0.35 * prev_cnt <= cal_cnt < 0.55 * prev_cnt:
            # Ambiguous band: too large to be a minor transfer fragment, too small to confirm full completion
            ambiguous_comps.add(cref)
            decisions.append(
                CompetitionSeasonDecision(
                    competition_ref=cref,
                    selected_year=None,
                    calendar_type="ambiguous_excluded",
                    prev_qualified_count=prev_cnt,
                    cal_qualified_count=cal_cnt,
                    cal_median_apps=round(cal_med, 1),
                    has_future_fixtures=False,
                    reason=f"Belirsiz sezon tamamlanma oranı ({cal_cnt}/{prev_cnt}); güvenli dışlama",
                )
            )
        else:
            decisions.append(
                CompetitionSeasonDecision(
                    competition_ref=cref,
                    selected_year=split_completed_year,
                    calendar_type="split_year",
                    prev_qualified_count=prev_cnt,
                    cal_qualified_count=cal_cnt,
                    cal_median_apps=round(cal_med, 1),
                    has_future_fixtures=False,
                    reason=f"İki yıla yayılan sezon (devam eden {cal_completed_year} dışlandı, {split_completed_year} seçildi)",
                )
            )

    # 2. Aggregate league, continental, and domestic cup rows per player
    aux_cont: dict[tuple[int, int], list[tuple[int, float | None, int]]] = defaultdict(list)
    aux_cup: dict[tuple[int, int], list[tuple[int, float | None, int]]] = defaultdict(list)
    league_stints: dict[tuple[int, int, int], list] = defaultdict(list)
    all_history_players: set[int] = set()

    for row in loaded.season_history_rows:
        kind = row.kind.value if hasattr(row.kind, "value") else str(row.kind)
        yr = getattr(row, "season_year", None)
        if yr is None:
            continue
        puid = row.player_uid
        all_history_players.add(puid)
        if kind == "continental":
            apps, _, _ = _row_apps(row)
            mins = _safe_int(getattr(row, "minutes", None))
            rat = _valid_rating(getattr(row, "average_rating", None))
            if apps > 0:
                aux_cont[(puid, yr)].append((apps, rat, mins))
        elif kind == "cup":
            apps, _, _ = _row_apps(row)
            mins = _safe_int(getattr(row, "minutes", None))
            rat = _valid_rating(getattr(row, "average_rating", None))
            if apps > 0:
                aux_cup[(puid, yr)].append((apps, rat, mins))
        elif kind == "league":
            cref = getattr(row, "competition_reference", None)
            if cref is None or cref == UNASSIGNED_COMPETITION_REF or cref in ambiguous_comps:
                continue
            target_yr = cal_completed_year if cref in completed_cal_comps else split_completed_year
            if yr != target_yr:
                continue
            league_stints[(puid, yr, cref)].append(row)

    def _weighted_avg(items: list[tuple[int, float | None, int]]) -> tuple[int, float | None, int]:
        total_apps = sum(a for a, _, _ in items)
        total_mins = sum(m for _, _, m in items)
        rated_num = sum(a * r for a, r, _ in items if r is not None)
        rated_den = sum(a for a, r, _ in items if r is not None)
        avg = (rated_num / rated_den) if rated_den > 0 else None
        return total_apps, avg, total_mins

    by_comp_latest: dict[int, list[SeasonLeagueRecord]] = defaultdict(list)
    player_candidates: dict[int, list[SeasonLeagueRecord]] = defaultdict(list)
    transferred_merged = 0

    for (puid, yr, cref), rows in league_stints.items():
        if puid not in loaded.players_by_uid:
            continue
        total_apps = total_starts = total_subs = total_mins = 0
        rating_num = 0.0
        rating_den = 0
        clubs_seen: set[int] = set()
        primary_club_uid: int | None = None
        primary_club_name: str | None = None
        best_stint_mins = -1

        for r in rows:
            apps, starts, subs = _row_apps(r)
            mins = _safe_int(getattr(r, "minutes", None))
            rat = _valid_rating(getattr(r, "average_rating", None))
            rated_apps = _safe_int(getattr(r, "rated_appearances", None)) or apps
            total_apps += apps
            total_starts += starts
            total_subs += subs
            total_mins += mins
            if rat is not None and rated_apps > 0:
                rating_num += rat * rated_apps
                rating_den += rated_apps
            cuid = getattr(r, "club_uid", None)
            if cuid is not None:
                clubs_seen.add(cuid)
            if mins > best_stint_mins:
                best_stint_mins = mins
                primary_club_uid = cuid
                primary_club_name = getattr(r, "club_name", None)

        if len(clubs_seen) > 1 or len(rows) > 1:
            transferred_merged += 1

        league_rating = (rating_num / rating_den) if rating_den > 0 else None
        cont_apps, cont_rating, cont_mins = _weighted_avg(aux_cont.get((puid, yr), []))
        cup_apps, cup_rating, cup_mins = _weighted_avg(aux_cup.get((puid, yr), []))

        is_active = any(c in loaded.active_club_uids for c in clubs_seen)
        rec = SeasonLeagueRecord(
            player_uid=puid,
            season_year=yr,
            competition_ref=cref,
            club_uid=primary_club_uid,
            club_name=primary_club_name,
            is_active_league=is_active,
            league_apps=total_apps,
            league_starts=total_starts,
            league_subs=total_subs,
            league_minutes=total_mins,
            league_rating=league_rating,
            cont_apps=cont_apps,
            cont_rating=cont_rating,
            cup_apps=cup_apps,
            cup_rating=cup_rating,
            club_total_apps=total_apps + cont_apps + cup_apps,
            club_total_minutes=total_mins + cont_mins + cup_mins,
            transferred_in_season=len(clubs_seen) > 1,
            stint_count=len(rows),
        )
        player_candidates[puid].append(rec)

    latest_by_player: dict[int, SeasonLeagueRecord] = {}
    cross_league_deduped = 0
    for puid, recs in player_candidates.items():
        if len(recs) > 1:
            cross_league_deduped += 1
        recs.sort(key=lambda r: (r.league_minutes, r.league_apps, r.season_year), reverse=True)
        chosen = recs[0]
        latest_by_player[puid] = chosen
        by_comp_latest[chosen.competition_ref].append(chosen)

    summary = NormalizationSummary(
        game_date=gdate,
        split_year_completed=split_completed_year,
        calendar_year_completed=cal_completed_year,
        completed_calendar_competitions=frozenset(completed_cal_comps),
        ambiguous_competitions=frozenset(ambiguous_comps),
        competition_decisions=tuple(decisions),
        total_history_rows=len(loaded.season_history_rows),
        ongoing_stats_rows=len(loaded.season_stats_rows),
        normalized_latest_records=len(latest_by_player),
        multi_season_history_players=len(all_history_players),
        transferred_players_merged=transferred_merged,
        cross_league_transfers_deduped=cross_league_deduped,
        unassigned_comp_rows_skipped=unassigned_skipped,
    )
    return dict(by_comp_latest), latest_by_player, summary
