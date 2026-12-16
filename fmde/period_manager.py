"""Periodic State Persistence Helpers, Multi-Period Modes, and Historical Multi-Season Evaluation.

Supports all 7 update modes:
  - `seasonal`           : Latest completed season (PASS on all saves)
  - `monthly`            : 30-day snapshot-diff periodic FMDY update
  - `bimonthly`          : 60-day snapshot-diff periodic FMDY update (native FMDY cadence)
  - `quarterly`          : 90-day snapshot-diff periodic FMDY update
  - `semiannual_6m`      : 180-day snapshot-diff periodic FMDY update
  - `semiannual_mid_end` : Mid-season & season-end periodic FMDY update (with Reconcile at end)
  - `historical_multi`   : Chronological multi-season completed history (last 1..5 / all / selected)
  - `custom_date_range`  : Match-level `player_match_stats()` between `[start_date, end_date]`
"""
from __future__ import annotations

import json
from collections import defaultdict
from contextlib import closing
from dataclasses import asdict, dataclass
from datetime import date, datetime, timedelta, timezone
from typing import Iterable

from fmde.fmdy_pa import FMDYSettings, evaluate_all_players
from fmde.fmdy_periodic import (
    PeriodWindow,
    PeriodicPlayerState,
    run_periodic_league_update,
)
from fmde.models import PlayerPAEvaluation, PlayerRecord, SeasonLeagueRecord
from fmde.normalizer import UNASSIGNED_COMPETITION_REF
from fmde.save_reader import LoadedSaveData
from fmde.state_store import ALGORITHM_VERSION, SeasonStateStore

PERIOD_MODES_TR: dict[str, str] = {
    "seasonal": "Sezonluk (Son Tamamlanmış Sezon)",
    "monthly": "Aylık (30 Gün — Anlık Görüntü Farkı)",
    "bimonthly": "İki Aylık (60 Gün — FMDY Standart)",
    "quarterly": "Üç Aylık (90 Gün)",
    "semiannual_6m": "Altı Aylık (Her 6 Ayda Bir)",
    "semiannual_mid_end": "Altı Aylık (Sezon Ortası ve Sezon Sonu)",
    "historical_multi": "Geçmiş Sezonları Değerlendir",
    "custom_date_range": "Özel Tarih Aralığı (Maç Bazlı)",
}

PERIOD_MIN_DAYS: dict[str, int] = {
    "monthly": 28,
    "bimonthly": 55,
    "quarterly": 85,
    "semiannual_6m": 170,
    "semiannual_mid_end": 120,
}


@dataclass(frozen=True, slots=True)
class PeriodSufficiencyReport:
    mode: str
    supported: bool
    status_label: str  # "HAZIR", "ILK_SNAPSHOT_GEREKLI", "KISMI_VERI", "YETERSIZ_VERI", "ONAY_GEREKLI", "MUKERRER_DONEM"
    reason: str
    period_start: date | None
    period_end: date | None
    next_suggested_date: date | None
    eligible_player_estimate: int
    total_players: int
    requires_approx_confirmation: bool = False


def format_turkish_season(season_year: int, calendar_type: str = "split_year") -> str:
    """Format verified start-year season into Turkish (`2027/2028 Sezonu` or `2028 Sezonu`)."""
    if calendar_type == "calendar_year":
        return f"{season_year} Sezonu"
    return f"{season_year}/{season_year + 1} Sezonu"


def format_turkish_date(d: date | str | None) -> str:
    if d is None:
        return "-"
    if isinstance(d, str):
        try:
            d = date.fromisoformat(d[:10])
        except ValueError:
            return d
    return d.strftime("%d.%m.%Y")


def format_turkish_int(val: int) -> str:
    return f"{val:,}".replace(",", ".")


# =============================================================================
# SQLite Periodic State & Overlap Persistence Helpers
# =============================================================================
def get_career_default_period(store: SeasonStateStore, career_id: str) -> str:
    with closing(store._connect()) as conn:
        row = conn.execute(
            "SELECT default_period_mode FROM careers WHERE career_id = ?", (career_id,)
        ).fetchone()
        return (row["default_period_mode"] or "seasonal") if row else "seasonal"


def set_career_default_period(store: SeasonStateStore, career_id: str, mode: str) -> None:
    with closing(store._connect()) as conn:
        conn.execute(
            "UPDATE careers SET default_period_mode = ? WHERE career_id = ?", (mode, career_id)
        )
        conn.commit()


def list_period_runs(store: SeasonStateStore, career_id: str, branch_id: str) -> list[dict]:
    with closing(store._connect()) as conn:
        rows = conn.execute(
            """
            SELECT * FROM period_runs
            WHERE career_id = ? AND branch_id = ?
            ORDER BY period_end_date DESC, id DESC
            """,
            (career_id, branch_id),
        ).fetchall()
        return [dict(r) for r in rows]


def has_overlapping_period(
    store: SeasonStateStore,
    career_id: str,
    branch_id: str,
    start_date: date,
    end_date: date,
    data_source: str,
) -> dict | None:
    """Return conflicting period_run dict if `(start_date, end_date]` overlaps an existing committed period."""
    s_str = start_date.isoformat()
    e_str = end_date.isoformat()
    with closing(store._connect()) as conn:
        row = conn.execute(
            """
            SELECT * FROM period_runs
            WHERE career_id = ? AND branch_id = ? AND data_source = ?
              AND (
                  (period_start_date = ? AND period_end_date = ?)
                  OR (period_start_date < ? AND period_end_date > ?)
              )
            ORDER BY id DESC LIMIT 1
            """,
            (career_id, branch_id, data_source, s_str, e_str, e_str, s_str),
        ).fetchone()
        return dict(row) if row else None


def load_periodic_states(
    store: SeasonStateStore, career_id: str, branch_id: str
) -> tuple[dict[int, PeriodicPlayerState], date | None]:
    """Load persisted `PeriodicPlayerState` map and latest snapshot date for `(career_id, branch_id)`."""
    states: dict[int, PeriodicPlayerState] = {}
    latest_snap: date | None = None
    with closing(store._connect()) as conn:
        rows = conn.execute(
            "SELECT * FROM player_periodic_state WHERE career_id = ? AND branch_id = ?",
            (career_id, branch_id),
        ).fetchall()
        for r in rows:
            try:
                sd = date.fromisoformat(r["snapshot_date"])
                if latest_snap is None or sd > latest_snap:
                    latest_snap = sd
            except ValueError:
                pass
            raw_wins = json.loads(r["windows_json"] or "[]")
            wins = [PeriodWindow(**w) for w in raw_wins]
            states[int(r["player_uid"])] = PeriodicPlayerState(
                apps=int(r["apps"]),
                minutes=int(r["minutes"]),
                rating_sum=float(r["rating_sum"]),
                cont_apps=int(r["cont_apps"]),
                club_apps=int(r["club_apps"]),
                cup_apps=int(r["cup_apps"]),
                cup_rating_sum=float(r["cup_rating_sum"]),
                club_uid=r["club_uid"],
                windows=wins,
                acc=float(r["acc"]),
                virtual_season_net=int(r["virtual_season_net"]),
                streak_count=int(r["streak_count"]),
                streak_dir=int(r["streak_dir"]),
                streak_near=int(r["streak_near"]),
                streak_sum=float(r["streak_sum"]),
                trial_net=int(r["trial_net"]),
                pa_cut=int(r["pa_cut"]),
                season_pa_raised=int(r["season_pa_raised"]),
                bad_seasons=int(r["bad_seasons"]),
                last_season_year=r["season_year"],
                last_reconcile_date=r["last_reconcile_date"],
            )
    return states, latest_snap


def save_periodic_states_and_run(
    store: SeasonStateStore,
    *,
    tx_id: str,
    career_id: str,
    branch_id: str,
    period_mode: str,
    period_start: date,
    period_end: date,
    data_source: str,
    reconciled: bool,
    states: dict[int, PeriodicPlayerState],
) -> None:
    now = datetime.now(timezone.utc).isoformat()
    snap_str = period_end.isoformat()
    rows = [
        (
            career_id,
            branch_id,
            uid,
            st.last_season_year,
            snap_str,
            st.apps,
            st.minutes,
            st.rating_sum,
            st.cont_apps,
            st.club_apps,
            st.cup_apps,
            st.cup_rating_sum,
            st.club_uid,
            st.acc,
            st.virtual_season_net,
            st.streak_count,
            st.streak_dir,
            st.streak_near,
            st.streak_sum,
            st.trial_net,
            st.pa_cut,
            st.season_pa_raised,
            st.bad_seasons,
            st.last_reconcile_date,
            json.dumps([asdict(w) for w in st.windows], ensure_ascii=False),
            tx_id,
        )
        for uid, st in states.items()
    ]
    with closing(store._connect()) as conn:
        conn.execute(
            """
            INSERT INTO period_runs (
                tx_id, career_id, branch_id, period_mode, period_start_date,
                period_end_date, data_source, algorithm_version, reconciled, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                tx_id,
                career_id,
                branch_id,
                period_mode,
                period_start.isoformat(),
                snap_str,
                data_source,
                ALGORITHM_VERSION,
                1 if reconciled else 0,
                now,
            ),
        )
        if rows:
            conn.executemany(
                """
                INSERT INTO player_periodic_state (
                    career_id, branch_id, player_uid, season_year, snapshot_date,
                    apps, minutes, rating_sum, cont_apps, club_apps, cup_apps,
                    cup_rating_sum, club_uid, acc, virtual_season_net, streak_count,
                    streak_dir, streak_near, streak_sum, trial_net, pa_cut,
                    season_pa_raised, bad_seasons, last_reconcile_date, windows_json, updated_tx_id
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(career_id, branch_id, player_uid) DO UPDATE SET
                    season_year = excluded.season_year,
                    snapshot_date = excluded.snapshot_date,
                    apps = excluded.apps,
                    minutes = excluded.minutes,
                    rating_sum = excluded.rating_sum,
                    cont_apps = excluded.cont_apps,
                    club_apps = excluded.club_apps,
                    cup_apps = excluded.cup_apps,
                    cup_rating_sum = excluded.cup_rating_sum,
                    club_uid = excluded.club_uid,
                    acc = excluded.acc,
                    virtual_season_net = excluded.virtual_season_net,
                    streak_count = excluded.streak_count,
                    streak_dir = excluded.streak_dir,
                    streak_near = excluded.streak_near,
                    streak_sum = excluded.streak_sum,
                    trial_net = excluded.trial_net,
                    pa_cut = excluded.pa_cut,
                    season_pa_raised = excluded.season_pa_raised,
                    bad_seasons = excluded.bad_seasons,
                    last_reconcile_date = excluded.last_reconcile_date,
                    windows_json = excluded.windows_json,
                    updated_tx_id = excluded.updated_tx_id
                """,
                rows,
            )
        conn.commit()


# =============================================================================
# Mode Sufficiency & Historical Multi-Season Evaluation
# =============================================================================
def list_available_completed_years(loaded: LoadedSaveData) -> list[int]:
    """Return sorted list of completed season_years present in `player_season_history` (with >= 500 league rows)."""
    gdate = loaded.metadata.game_date
    max_split_yr = gdate.year - 1 if gdate.month >= 7 else gdate.year - 2
    counts: dict[int, int] = defaultdict(int)
    for r in loaded.season_history_rows:
        kind = r.kind.value if hasattr(r.kind, "value") else str(r.kind)
        if kind == "league" and r.season_year is not None and r.season_year <= max_split_yr:
            if getattr(r, "competition_reference", None) not in (None, UNASSIGNED_COMPETITION_REF):
                counts[int(r.season_year)] += 1
    return sorted(yr for yr, cnt in counts.items() if cnt >= 500)


def check_period_sufficiency(
    loaded: LoadedSaveData,
    mode: str,
    *,
    store: SeasonStateStore | None = None,
    career_id: str | None = None,
    branch_id: str = "main",
    custom_start: date | None = None,
    custom_end: date | None = None,
    match_stats_rows: list | None = None,
) -> PeriodSufficiencyReport:
    """Honest, evidence-based data sufficiency check for every update mode."""
    gdate = loaded.metadata.game_date
    total_p = len(loaded.players)

    if mode == "seasonal":
        yrs = list_available_completed_years(loaded)
        return PeriodSufficiencyReport(
            mode=mode,
            supported=bool(yrs),
            status_label="HAZIR" if yrs else "YETERSIZ_VERI",
            reason="Son tamamlanmış sezon verisi doğrulandı." if yrs else "Tamamlanmış sezon verisi bulunamadı.",
            period_start=None,
            period_end=gdate,
            next_suggested_date=date(gdate.year + (1 if gdate.month >= 7 else 0), 7, 1),
            eligible_player_estimate=total_p,
            total_players=total_p,
        )

    if mode == "historical_multi":
        yrs = list_available_completed_years(loaded)
        return PeriodSufficiencyReport(
            mode=mode,
            supported=len(yrs) >= 1,
            status_label="ONAY_GEREKLI" if len(yrs) >= 1 else "YETERSIZ_VERI",
            reason=(
                f"{len(yrs)} tamamlanmış sezon erişilebilir ({min(yrs)}–{max(yrs)}). "
                "Uyarı: .fm kaydı tarihsel CA/PA saklamadığından çok sezonlu değerlendirme yaklaşık moddur ve onay gerektirir."
                if yrs
                else "Geçmiş tamamlanmış sezon verisi bulunamadı."
            ),
            period_start=None,
            period_end=gdate,
            next_suggested_date=None,
            eligible_player_estimate=total_p,
            total_players=total_p,
            requires_approx_confirmation=True,
        )

    if mode == "custom_date_range":
        if not custom_start or not custom_end or custom_start >= custom_end:
            return PeriodSufficiencyReport(
                mode=mode,
                supported=False,
                status_label="YETERSIZ_VERI",
                reason="Geçerli bir başlangıç ve bitiş tarihi seçin.",
                period_start=custom_start,
                period_end=custom_end,
                next_suggested_date=None,
                eligible_player_estimate=0,
                total_players=total_p,
            )
        rows = match_stats_rows or []
        in_range = {
            r.player_uid
            for r in rows
            if getattr(r, "date", None) is not None
            and custom_start <= r.date <= custom_end
            and getattr(r, "rating", None) is not None
            and r.rating >= 3.0
        }
        if len(in_range) < 20:
            return PeriodSufficiencyReport(
                mode=mode,
                supported=False,
                status_label="YETERSIZ_VERI",
                reason=(
                    f"Seçilen tarih aralığında ({format_turkish_date(custom_start)}–{format_turkish_date(custom_end)}) "
                    f"yalnızca {len(in_range)} oyuncuda maç verisi var (en az 20 gerekir). "
                    "FM27 yalnızca detaylı simüle edilen ~%5 oyuncu için maç bazlı veri saklar."
                ),
                period_start=custom_start,
                period_end=custom_end,
                next_suggested_date=None,
                eligible_player_estimate=len(in_range),
                total_players=total_p,
            )
        return PeriodSufficiencyReport(
            mode=mode,
            supported=True,
            status_label="KISMI_VERI",
            reason=(
                f"Kısmi kapsam: {len(in_range)} / {total_p} oyuncu (%{len(in_range)/max(1,total_p)*100:.1f}) "
                "bu tarih aralığında doğrulanmış maç verisine sahip."
            ),
            period_start=custom_start,
            period_end=custom_end,
            next_suggested_date=None,
            eligible_player_estimate=len(in_range),
            total_players=total_p,
        )

    # Snapshot-based periodic modes (monthly, bimonthly, quarterly, semiannual_6m, semiannual_mid_end)
    min_days = PERIOD_MIN_DAYS.get(mode, 30)
    ss_league_uids = {
        r.player_uid
        for r in loaded.season_stats_rows
        if (r.kind.value if hasattr(r.kind, "value") else str(r.kind)) == "league"
        and getattr(r, "average_rating", None) is not None
    }
    prev_snap: date | None = None
    if store and career_id:
        _, prev_snap = load_periodic_states(store, career_id, branch_id)

    if prev_snap is None:
        return PeriodSufficiencyReport(
            mode=mode,
            supported=len(ss_league_uids) >= 30,
            status_label="ILK_SNAPSHOT_GEREKLI",
            reason=(
                f"Bu kariyerde önceki dönem anlık görüntüsü (snapshot) yok. "
                f"İlk çalıştırmada {format_turkish_int(len(ss_league_uids))} oyuncunun mevcut sezon temeli "
                f"({format_turkish_date(gdate)}) kaydedilir; sonraki kayıtta gerçek dönemsel fark hesaplanır."
            ),
            period_start=gdate,
            period_end=gdate,
            next_suggested_date=gdate + timedelta(days=min_days),
            eligible_player_estimate=len(ss_league_uids),
            total_players=total_p,
        )

    elapsed_days = (gdate - prev_snap).days
    if elapsed_days <= 0:
        return PeriodSufficiencyReport(
            mode=mode,
            supported=False,
            status_label="MUKERRER_DONEM",
            reason=(
                f"Son dönem anlık görüntüsü ({format_turkish_date(prev_snap)}) bu kayıt tarihinden "
                f"({format_turkish_date(gdate)}) daha ileri veya eşit. Önce oyunda ilerleyin."
            ),
            period_start=prev_snap,
            period_end=gdate,
            next_suggested_date=prev_snap + timedelta(days=min_days),
            eligible_player_estimate=0,
            total_players=total_p,
        )

    if store and career_id:
        conflict = has_overlapping_period(store, career_id, branch_id, prev_snap, gdate, "periodic_snapshot")
        if conflict:
            return PeriodSufficiencyReport(
                mode=mode,
                supported=False,
                status_label="MUKERRER_DONEM",
                reason=f"Bu tarih aralığı daha önce işlenmiş dönemle ({conflict['period_start_date']}..{conflict['period_end_date']}) çakışıyor.",
                period_start=prev_snap,
                period_end=gdate,
                next_suggested_date=prev_snap + timedelta(days=min_days),
                eligible_player_estimate=0,
                total_players=total_p,
            )

    return PeriodSufficiencyReport(
        mode=mode,
        supported=True,
        status_label="HAZIR",
        reason=(
            f"Önceki anlık görüntüden ({format_turkish_date(prev_snap)}) bu yana {elapsed_days} gün geçti. "
            f"{format_turkish_int(len(ss_league_uids))} oyuncu için FMDY dönemsel farkı hesaplanmaya hazır."
        ),
        period_start=prev_snap,
        period_end=gdate,
        next_suggested_date=gdate + timedelta(days=min_days),
        eligible_player_estimate=len(ss_league_uids),
        total_players=total_p,
    )


def evaluate_historical_multi_seasons(
    loaded: LoadedSaveData,
    selected_years: list[int],
    settings: FMDYSettings | None = None,
) -> tuple[list[PlayerPAEvaluation], dict[int, list[dict]]]:
    """Chronologically evaluate multiple completed seasons from `player_season_history`.

    - Computes accurate historical age per player (`yr - birth_date.year`, excluding unborn or `< 15` newgens).
    - Keeps track of per-season PA effects and cumulative PA change (`1 <= final_pa <= 200`, `final_pa >= ca`).
    - Clearly labels each change as approximate retrospective evaluation (since historical CA/PA is absent in `.fm`).
    """
    s = settings or FMDYSettings()
    ordered_years = sorted(set(selected_years))
    if not ordered_years:
        return [], {}

    # Build per-year league records
    running_pa: dict[int, int] = {
        p.uid: p.pa for p in loaded.players if p.pa is not None and 1 <= p.pa <= 200
    }
    per_player_breakdown: dict[int, list[dict]] = defaultdict(list)
    roll_state: dict[int, tuple[int, int]] = {}  # uid -> (bad_seasons, last_yr)

    for yr in ordered_years:
        by_comp: dict[int, list[SeasonLeagueRecord]] = defaultdict(list)
        stints: dict[tuple[int, int], list] = defaultdict(list)
        for r in loaded.season_history_rows:
            kind = r.kind.value if hasattr(r.kind, "value") else str(r.kind)
            if kind != "league" or r.season_year != yr:
                continue
            cref = getattr(r, "competition_reference", None)
            if cref is None or cref == UNASSIGNED_COMPETITION_REF:
                continue
            if r.player_uid not in loaded.players_by_uid:
                continue
            stints[(r.player_uid, cref)].append(r)

        # Build age-adjusted player snapshots for year `yr` (excluding unborn / age < 15!)
        yr_players: list[PlayerRecord] = []
        valid_uids_for_yr: set[int] = set()
        for p in loaded.players:
            if p.birth_date is not None:
                hist_age = yr - p.birth_date.year
            elif p.age is not None:
                hist_age = p.age - (loaded.metadata.game_date.year - yr)
            else:
                hist_age = None
            if hist_age is not None and hist_age < 15:
                continue  # Unborn or not yet in youth/senior football during `yr`
            cur_pa = running_pa.get(p.uid, p.pa)
            yr_players.append(
                PlayerRecord(
                    uid=p.uid,
                    unique_id=p.unique_id,
                    name=p.name,
                    age=hist_age,
                    birth_date=p.birth_date,
                    club_uid=p.club_uid,
                    club_name=p.club_name,
                    club_reputation=p.club_reputation,
                    natural_positions=p.natural_positions,
                    pos_group=p.pos_group,
                    ca=p.ca,
                    pa=cur_pa,
                    pa_range_code=p.pa_range_code,
                    on_loan=p.on_loan,
                    loan_parent_club_uid=p.loan_parent_club_uid,
                    is_newgen=p.is_newgen,
                    is_retired=p.is_retired,
                )
            )
            valid_uids_for_yr.add(p.uid)

        # Aggregate stints per player for year `yr` (pick primary league by minutes)
        cand_by_uid: dict[int, list[SeasonLeagueRecord]] = defaultdict(list)
        for (puid, cref), rows in stints.items():
            if puid not in valid_uids_for_yr:
                continue
            t_apps = t_starts = t_subs = t_mins = 0
            r_num = 0.0
            r_den = 0
            best_m = -1
            c_uid = None
            c_name = None
            for row in rows:
                st_a = int(getattr(row, "starts", 0) or 0)
                su_a = int(getattr(row, "substitute_appearances", 0) or 0)
                a = st_a + su_a
                m = int(getattr(row, "minutes", 0) or 0)
                rat = getattr(row, "average_rating", None)
                ra = int(getattr(row, "rated_appearances", 0) or 0) or a
                t_apps += a
                t_starts += st_a
                t_subs += su_a
                t_mins += m
                if rat is not None and 3.0 <= float(rat) <= 10.0 and ra > 0:
                    r_num += float(rat) * ra
                    r_den += ra
                if m > best_m:
                    best_m = m
                    c_uid = getattr(row, "club_uid", None)
                    c_name = getattr(row, "club_name", None)
            avg_r = (r_num / r_den) if r_den > 0 else None
            cand_by_uid[puid].append(
                SeasonLeagueRecord(
                    player_uid=puid,
                    season_year=yr,
                    competition_ref=cref,
                    club_uid=c_uid,
                    club_name=c_name,
                    is_active_league=(c_uid in loaded.active_club_uids) if c_uid else False,
                    league_apps=t_apps,
                    league_starts=t_starts,
                    league_subs=t_subs,
                    league_minutes=t_mins,
                    league_rating=avg_r,
                    cont_apps=0,
                    cont_rating=None,
                    cup_apps=0,
                    cup_rating=None,
                    club_total_apps=t_apps,
                    club_total_minutes=t_mins,
                    transferred_in_season=len(rows) > 1,
                    stint_count=len(rows),
                )
            )
        for puid, crecs in cand_by_uid.items():
            crecs.sort(key=lambda x: (x.league_minutes, x.league_apps), reverse=True)
            by_comp[crecs[0].competition_ref].append(crecs[0])

        evals_yr, next_roll = evaluate_all_players(yr_players, dict(by_comp), s, roll_season_state=roll_state)
        for uid_k, (syr, bcnt, _) in next_roll.items():
            roll_state[uid_k] = (bcnt, syr)
        for ev in evals_yr:
            if ev.status != "skipped" and ev.new_pa is not None:
                running_pa[ev.uid] = ev.new_pa
                per_player_breakdown[ev.uid].append(
                    {
                        "season_year": yr,
                        "age_in_season": ev.age,
                        "club": ev.club_name,
                        "comp_ref": ev.competition_ref,
                        "apps": ev.league_apps,
                        "rating": ev.league_rating,
                        "delta_pa": ev.delta_pa,
                        "pa_after": ev.new_pa,
                    }
                )

    # Assemble final cumulative evaluations across all players
    final_evals: list[PlayerPAEvaluation] = []
    last_yr = ordered_years[-1]
    for p in loaded.players:
        hist = per_player_breakdown.get(p.uid, [])
        orig_pa = p.pa
        if not hist or orig_pa is None or orig_pa <= 0:
            final_evals.append(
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
                    old_pa=orig_pa,
                    new_pa=orig_pa,
                    delta_pa=0,
                    virtual_season_net=0,
                    league_apps=0,
                    league_minutes=0,
                    league_rating=None,
                    expected_rating=None,
                    diff=None,
                    status="skipped",
                    reason="seçilen geçmiş sezonlarda yeterli veri yok veya henüz kariyer başlamamış",
                )
            )
            continue
        final_pa = max(p.ca, min(200, running_pa.get(p.uid, orig_pa)))
        total_delta = final_pa - orig_pa
        status = "evaluated_up" if total_delta > 0 else ("evaluated_down" if total_delta < 0 else "evaluated_unchanged")
        parts = [f"{h['season_year']}: {h['delta_pa']:+d}" for h in hist if h["delta_pa"] != 0]
        reason = f"Yaklaşık çok sezonlu ({len(hist)} sezon: {', '.join(parts) if parts else 'net 0'})"
        last_h = hist[-1]
        final_evals.append(
            PlayerPAEvaluation(
                uid=p.uid,
                unique_id=p.unique_id,
                name=p.name,
                age=p.age,
                club_name=p.club_name,
                pos_group=p.pos_group,
                is_newgen=p.is_newgen,
                season_year=last_yr,
                competition_ref=last_h["comp_ref"],
                is_active_league=(p.club_uid in loaded.active_club_uids) if p.club_uid else False,
                ca=p.ca,
                old_pa=orig_pa,
                new_pa=final_pa,
                delta_pa=total_delta,
                virtual_season_net=total_delta,
                league_apps=sum(h["apps"] for h in hist),
                league_minutes=0,
                league_rating=last_h["rating"],
                expected_rating=None,
                diff=None,
                status=status,
                reason=reason,
            )
        )
    return final_evals, dict(per_player_breakdown)
