"""UI-Ready Seasonal & Periodic PA Evolution Service (v0.7.0).

Uses `PlayerDataProvider` (`OfflineSaveDataProvider` now; ready for `LiveGameDataProvider` in FMD-007).
Supports all 7 update modes (`seasonal`, `monthly`, `bimonthly`, `quarterly`, `semiannual_6m`,
`semiannual_mid_end`, `historical_multi`, `custom_date_range`) with strict PA-ONLY invariants,
honest data-sufficiency checks, snapshot persistence, and overlap protection.
"""
from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path
from typing import Callable

from fmde.career import CareerIdentity
from fmde.data_provider import OfflineSaveDataProvider, PlayerDataProvider
from fmde.fmdy_pa import FMDYSettings, evaluate_all_players
from fmde.fmdy_periodic import PeriodicPlayerState, run_periodic_league_update
from fmde.models import PAEdit, PARewriteReport, PlayerPAEvaluation, SaveMetadata, SeasonLeagueRecord
from fmde.normalizer import NormalizationSummary, normalize_completed_seasons
from fmde.period_manager import (
    PeriodSufficiencyReport,
    check_period_sufficiency,
    evaluate_historical_multi_seasons,
    list_available_completed_years,
    list_period_runs,
    load_periodic_states,
    save_periodic_states_and_run,
)
from fmde.save_reader import LoadedSaveData, sha256_file
from fmde.save_writer import write_pa_edits
from fmde.state_store import ALGORITHM_VERSION, BranchResolution, SeasonStateStore


class AnalysisCancelledError(RuntimeError):
    """Raised when the user cancels an in-progress save analysis."""


class SourceFileChangedError(RuntimeError):
    """Raised when the source .fm save file changed on disk after analysis."""


@dataclass(frozen=True)
class SeasonPreviewResult:
    metadata: SaveMetadata
    input_sha256: str
    career: CareerIdentity
    branch: BranchResolution
    normalization: NormalizationSummary
    all_evaluations: list[PlayerPAEvaluation]
    applicable_changes: list[PlayerPAEvaluation]
    skipped_duplicate_season_count: int
    next_roll_state: dict[int, tuple[int, int, int]]
    impact_profile: str
    processed_seasons: list[tuple[int, int]] = field(default_factory=list)
    player_history_by_uid: dict[int, list[dict]] = field(default_factory=dict)
    # v0.7.0 multi-period & historical fields
    period_mode: str = "seasonal"
    sufficiency: PeriodSufficiencyReport | None = None
    available_completed_years: list[int] = field(default_factory=list)
    selected_historical_years: list[int] = field(default_factory=list)
    period_runs_history: list[dict] = field(default_factory=list)
    next_periodic_states: dict[int, PeriodicPlayerState] = field(default_factory=dict)
    world_old_mean_pa: float = 0.0
    world_new_mean_pa: float = 0.0
    # v0.8.0 Live mode fields
    tx_mode: str = "offline"
    live_session_token: str | None = None
    live_storefront: str | None = None
    live_manager_name: str | None = None
    live_club_name: str | None = None


@dataclass(frozen=True)
class SeasonApplyResult:
    tx_id: str
    career: CareerIdentity
    branch: BranchResolution
    rewrite_report: PARewriteReport
    output_sha256: str
    committed_changes_count: int
    skipped_duplicate_season_count: int
    user_excluded_count: int


def suggest_output_filename(preview: SeasonPreviewResult) -> str:
    stem = preview.metadata.path.stem
    yr = preview.metadata.game_date.year
    return f"{stem} - FMDE - {yr}.fm"


def _build_current_season_league_records(loaded: LoadedSaveData) -> dict[int, list[SeasonLeagueRecord]]:
    """Build per-league SeasonLeagueRecord lists from ongoing `player_season_stats` for periodic snapshots."""
    gdate = loaded.metadata.game_date
    cur_yr = gdate.year if gdate.month >= 7 else gdate.year - 1
    by_comp: dict[int, list[SeasonLeagueRecord]] = defaultdict(list)

    # Group auxiliary cup/continental rows from current season_stats
    aux_cup: dict[int, tuple[int, float | None, int]] = {}
    aux_cont: dict[int, tuple[int, float | None, int]] = {}
    for r in loaded.season_stats_rows:
        kind = r.kind.value if hasattr(r.kind, "value") else str(r.kind)
        apps = int(getattr(r, "starts", 0) or 0) + int(getattr(r, "substitute_appearances", 0) or 0)
        mins = int(getattr(r, "minutes", 0) or 0)
        rat = getattr(r, "average_rating", None)
        rat_f = float(rat) if (rat is not None and 3.0 <= float(rat) <= 10.0) else None
        if kind == "cup" and apps > 0:
            aux_cup[r.player_uid] = (apps, rat_f, mins)
        elif kind == "continental" and apps > 0:
            aux_cont[r.player_uid] = (apps, rat_f, mins)

    # Use player's club_uid nation/active cluster or fallback competition bucket 1 for league-wide model
    seen_uid: set[int] = set()
    for r in loaded.season_stats_rows:
        kind = r.kind.value if hasattr(r.kind, "value") else str(r.kind)
        if kind != "league" or r.player_uid in seen_uid or r.player_uid not in loaded.players_by_uid:
            continue
        seen_uid.add(r.player_uid)
        starts = int(getattr(r, "starts", 0) or 0)
        subs = int(getattr(r, "substitute_appearances", 0) or 0)
        apps = starts + subs
        mins = int(getattr(r, "minutes", 0) or 0)
        rat = getattr(r, "average_rating", None)
        rat_f = float(rat) if (rat is not None and 3.0 <= float(rat) <= 10.0) else None
        cuid = getattr(r, "club_uid", None)
        cname = getattr(r, "club_name", None)
        c_apps, c_rat, c_mins = aux_cup.get(r.player_uid, (0, None, 0))
        ct_apps, ct_rat, ct_mins = aux_cont.get(r.player_uid, (0, None, 0))
        # Group by active (1) vs passive (2) pool if competition_ref not present on current season_stats
        pool_id = 1 if (cuid in loaded.active_club_uids) else 2
        by_comp[pool_id].append(
            SeasonLeagueRecord(
                player_uid=r.player_uid,
                season_year=cur_yr,
                competition_ref=pool_id,
                club_uid=cuid,
                club_name=cname,
                is_active_league=(cuid in loaded.active_club_uids) if cuid else False,
                league_apps=apps,
                league_starts=starts,
                league_subs=subs,
                league_minutes=mins,
                league_rating=rat_f,
                cont_apps=ct_apps,
                cont_rating=ct_rat,
                cup_apps=c_apps,
                cup_rating=c_rat,
                club_total_apps=apps + c_apps + ct_apps,
                club_total_minutes=mins + c_mins + ct_mins,
                transferred_in_season=False,
                stint_count=1,
            )
        )
    return dict(by_comp)


class SeasonalEvolutionService:
    """Orchestrates seasonal, periodic, and historical PA workflows for CLI and Desktop UI."""

    def __init__(self, state_db_path: str | Path | None = None) -> None:
        self.store = SeasonStateStore(state_db_path) if state_db_path else None

    def preview_season(
        self,
        save_path: str | Path,
        *,
        impact: str = "standard",
        explicit_career_id: str | None = None,
        explicit_branch_id: str | None = None,
        period_mode: str = "seasonal",
        historical_count: int | None = None,
        historical_years: list[int] | None = None,
        custom_start: date | None = None,
        custom_end: date | None = None,
        provider: PlayerDataProvider | None = None,
        progress_cb: Callable[[int, str], None] | None = None,
        cancel_check: Callable[[], bool] | None = None,
    ) -> SeasonPreviewResult:
        """Execute read-only analysis for any supported mode (ZERO state mutation on disk)."""
        def _progress(pct: int, msg: str) -> None:
            if cancel_check and cancel_check():
                raise AnalysisCancelledError("Analiz kullanıcı tarafından iptal edildi.")
            if progress_cb:
                progress_cb(pct, msg)

        data_provider = provider or OfflineSaveDataProvider(save_path)
        _progress(5, "Kaynak kayıt dosyasının SHA-256 özeti hesaplanıyor...")
        input_sha = data_provider.fingerprint()

        _progress(15, "FM sürümü, kariyer kimliği ve fikstür tarihleri okunuyor...")
        career, fixture_max = data_provider.detect_career_and_fixtures(
            explicit_career_id=explicit_career_id
        )

        _progress(30, "Oyuncular, sezon istatistikleri ve geçmiş veriler okunuyor...")
        loaded = data_provider.load_all()

        _progress(55, "Kariyer dalı, dönem geçmişi ve veri yeterliliği kontrol ediliyor...")
        if self.store is not None:
            branch = self.store.resolve_branch(
                career.career_id,
                input_sha,
                loaded.metadata.game_date,
                explicit_branch_id=explicit_branch_id,
            )
            applied_keys = self.store.get_applied_season_keys(career.career_id, branch.branch_id)
            prev_roll = self.store.get_roll_season_map(career.career_id, branch.branch_id)
            processed_seasons = self.store.get_processed_seasons(career.career_id, branch.branch_id)
            period_runs = list_period_runs(self.store, career.career_id, branch.branch_id)
            prev_periodic, prev_snap_date = load_periodic_states(self.store, career.career_id, branch.branch_id)
        else:
            branch = BranchResolution(
                career_id=career.career_id,
                branch_id=explicit_branch_id or "ephemeral",
                parent_tx_id=None,
                lineage_mode="stateless_dry_run",
                notes="Kalıcı durum veritabanı belirtilmedi (salt önizleme)",
            )
            applied_keys = set()
            prev_roll = {}
            processed_seasons = []
            period_runs = []
            prev_periodic, prev_snap_date = {}, None

        avail_years = list_available_completed_years(loaded)
        by_comp, _, norm_summary = normalize_completed_seasons(loaded, fixture_max_dates=fixture_max)

        # Load match_stats only if custom_date_range selected
        match_stats_rows = None
        if period_mode == "custom_date_range" and isinstance(data_provider, OfflineSaveDataProvider):
            import warnings
            import fmsave

            with warnings.catch_warnings():
                warnings.simplefilter("ignore")
                with fmsave.open(data_provider.path) as s_ms:
                    match_stats_rows = list(s_ms.player_match_stats())

        sufficiency = check_period_sufficiency(
            loaded,
            period_mode,
            store=self.store,
            career_id=career.career_id,
            branch_id=branch.branch_id,
            custom_start=custom_start,
            custom_end=custom_end,
            match_stats_rows=match_stats_rows,
        )

        # Compact per-player historical league summary for Player Detail UI
        hist_by_uid: dict[int, list[dict]] = defaultdict(list)
        for row in loaded.season_history_rows:
            kind = row.kind.value if hasattr(row.kind, "value") else str(row.kind)
            if kind != "league":
                continue
            starts = int(getattr(row, "starts", 0) or 0)
            subs = int(getattr(row, "substitute_appearances", 0) or 0)
            mins = int(getattr(row, "minutes", 0) or 0)
            rat = getattr(row, "average_rating", None)
            hist_by_uid[row.player_uid].append(
                {
                    "season_year": getattr(row, "season_year", None),
                    "club_name": getattr(row, "club_name", None) or "-",
                    "competition_ref": getattr(row, "competition_reference", None),
                    "apps": starts + subs,
                    "minutes": mins,
                    "rating": round(float(rat), 2) if rat is not None and float(rat) >= 3.0 else None,
                    "goals": int(getattr(row, "goals", 0) or 0),
                    "assists": int(getattr(row, "assists", 0) or 0),
                }
            )
        for uid_k in hist_by_uid:
            hist_by_uid[uid_k].sort(key=lambda x: (x["season_year"] or 0, x["minutes"]), reverse=True)

        settings = FMDYSettings().apply_impact(impact)
        _progress(80, f"FMDY PA algoritması çalıştırılıyor ({period_mode})...")

        all_evals: list[PlayerPAEvaluation] = []
        next_roll: dict[int, tuple[int, int, int]] = {}
        next_periodic: dict[int, PeriodicPlayerState] = {}
        selected_hist_yrs: list[int] = []

        if period_mode == "seasonal":
            all_evals, next_roll = evaluate_all_players(
                loaded.players, by_comp, settings, roll_season_state=prev_roll
            )
        elif period_mode == "historical_multi":
            if historical_years:
                selected_hist_yrs = [y for y in sorted(set(historical_years)) if y in avail_years]
            elif historical_count and historical_count > 0:
                selected_hist_yrs = avail_years[-historical_count:]
            else:
                selected_hist_yrs = avail_years
            all_evals, _ = evaluate_historical_multi_seasons(loaded, selected_hist_yrs, settings)
        elif period_mode in ("monthly", "bimonthly", "quarterly", "semiannual_6m", "semiannual_mid_end"):
            cur_by_comp = _build_current_season_league_records(loaded)
            gdate = loaded.metadata.game_date
            cur_yr = gdate.year if gdate.month >= 7 else gdate.year - 1
            upd_months = 1 if period_mode == "monthly" else (2 if period_mode == "bimonthly" else (3 if period_mode == "quarterly" else 6))
            is_season_end = (period_mode == "semiannual_mid_end" and gdate.month in (5, 6))
            if sufficiency.status_label == "ILK_SNAPSHOT_GEREKLI":
                # Build baseline states without fabricating a diff!
                for recs in cur_by_comp.values():
                    for rec in recs:
                        next_periodic[rec.player_uid] = PeriodicPlayerState(
                            apps=rec.league_apps,
                            minutes=rec.club_total_minutes,
                            rating_sum=(rec.league_rating * rec.league_apps) if rec.league_rating else 0.0,
                            cont_apps=rec.cont_apps,
                            club_apps=rec.club_total_apps,
                            cup_apps=rec.cup_apps,
                            cup_rating_sum=(rec.cup_rating * rec.cup_apps) if rec.cup_rating else 0.0,
                            club_uid=rec.club_uid,
                            last_season_year=cur_yr,
                        )
                all_evals = [
                    PlayerPAEvaluation(
                        uid=p.uid, unique_id=p.unique_id, name=p.name, age=p.age, club_name=p.club_name,
                        pos_group=p.pos_group, is_newgen=p.is_newgen, season_year=cur_yr, competition_ref=None,
                        is_active_league=(p.club_uid in loaded.active_club_uids) if p.club_uid else False,
                        ca=p.ca, old_pa=p.pa, new_pa=p.pa, delta_pa=0, virtual_season_net=0,
                        league_apps=0, league_minutes=0, league_rating=None, expected_rating=None, diff=None,
                        status="skipped", reason="İlk dönemsel anlık görüntü (snapshot) bekleniyor",
                    )
                    for p in loaded.players
                ]
            elif sufficiency.supported:
                seen_uids: set[int] = set()
                for pool_id, recs in sorted(cur_by_comp.items()):
                    pairs = [(loaded.players_by_uid[r.player_uid], r) for r in recs if r.player_uid in loaded.players_by_uid]
                    res_p = run_periodic_league_update(
                        pairs,
                        prev_periodic,
                        current_date=gdate,
                        prev_update_date=prev_snap_date,
                        season_year=cur_yr,
                        update_months=upd_months,
                        season_end=is_season_end,
                        settings=settings,
                    )
                    all_evals.extend(res_p.evaluations)
                    seen_uids.update(e.uid for e in res_p.evaluations)
                    next_periodic.update(res_p.updated_states)
                for p in loaded.players:
                    if p.uid not in seen_uids:
                        all_evals.append(
                            PlayerPAEvaluation(
                                uid=p.uid, unique_id=p.unique_id, name=p.name, age=p.age, club_name=p.club_name,
                                pos_group=p.pos_group, is_newgen=p.is_newgen, season_year=cur_yr, competition_ref=None,
                                is_active_league=False, ca=p.ca, old_pa=p.pa, new_pa=p.pa, delta_pa=0,
                                virtual_season_net=0, league_apps=0, league_minutes=0, league_rating=None,
                                expected_rating=None, diff=None, status="skipped", reason="mevcut sezonda lig verisi yok",
                            )
                        )
            else:
                all_evals = [
                    PlayerPAEvaluation(
                        uid=p.uid, unique_id=p.unique_id, name=p.name, age=p.age, club_name=p.club_name,
                        pos_group=p.pos_group, is_newgen=p.is_newgen, season_year=None, competition_ref=None,
                        is_active_league=False, ca=p.ca, old_pa=p.pa, new_pa=p.pa, delta_pa=0,
                        virtual_season_net=0, league_apps=0, league_minutes=0, league_rating=None,
                        expected_rating=None, diff=None, status="skipped", reason=sufficiency.reason,
                    )
                    for p in loaded.players
                ]
        elif period_mode == "custom_date_range":
            if sufficiency.supported and match_stats_rows and custom_start and custom_end:
                # Aggregate verified match stats in [custom_start, custom_end]
                agg_m: dict[int, list] = defaultdict(list)
                for r in match_stats_rows:
                    dt = getattr(r, "date", None)
                    rat = getattr(r, "rating", None)
                    if dt and custom_start <= dt <= custom_end and rat is not None and rat >= 3.0:
                        agg_m[r.player_uid].append(r)
                custom_recs: list[SeasonLeagueRecord] = []
                for puid, rows in agg_m.items():
                    if puid not in loaded.players_by_uid:
                        continue
                    p = loaded.players_by_uid[puid]
                    apps = len(rows)
                    mins = sum(int(getattr(x, "minutes", 0) or 0) for x in rows)
                    avg_r = sum(float(x.rating) for x in rows) / apps
                    custom_recs.append(
                        SeasonLeagueRecord(
                            player_uid=puid, season_year=custom_end.year, competition_ref=9001,
                            club_uid=p.club_uid, club_name=p.club_name, is_active_league=True,
                            league_apps=apps, league_starts=apps, league_subs=0, league_minutes=mins,
                            league_rating=avg_r, cont_apps=0, cont_rating=None, cup_apps=0, cup_rating=None,
                            club_total_apps=apps, club_total_minutes=mins, transferred_in_season=False, stint_count=1,
                        )
                    )
                all_evals, _ = evaluate_all_players(loaded.players, {9001: custom_recs}, settings)
            else:
                all_evals = [
                    PlayerPAEvaluation(
                        uid=p.uid, unique_id=p.unique_id, name=p.name, age=p.age, club_name=p.club_name,
                        pos_group=p.pos_group, is_newgen=p.is_newgen, season_year=None, competition_ref=None,
                        is_active_league=False, ca=p.ca, old_pa=p.pa, new_pa=p.pa, delta_pa=0,
                        virtual_season_net=0, league_apps=0, league_minutes=0, league_rating=None,
                        expected_rating=None, diff=None, status="skipped", reason=sufficiency.reason,
                    )
                    for p in loaded.players
                ]

        applicable: list[PlayerPAEvaluation] = []
        skipped_dups = 0
        for ev in all_evals:
            if ev.season_year is None or ev.competition_ref is None:
                continue
            if period_mode == "seasonal" and (ev.uid, ev.season_year, ev.competition_ref) in applied_keys:
                skipped_dups += 1
                continue
            if ev.delta_pa == 0 or ev.new_pa is None:
                continue
            applicable.append(ev)

        valid_old = [e.old_pa for e in all_evals if e.old_pa is not None and e.old_pa > 0]
        app_map = {e.uid: e.new_pa for e in applicable if e.new_pa is not None}
        valid_new = [app_map.get(e.uid, e.old_pa) for e in all_evals if e.old_pa is not None and e.old_pa > 0]
        w_old = round(sum(valid_old) / len(valid_old), 3) if valid_old else 0.0
        w_new = round(sum(valid_new) / len(valid_new), 3) if valid_new else 0.0

        _progress(100, "Analiz tamamlandı.")
        return SeasonPreviewResult(
            metadata=loaded.metadata,
            input_sha256=input_sha,
            career=career,
            branch=branch,
            normalization=norm_summary,
            all_evaluations=all_evals,
            applicable_changes=applicable,
            skipped_duplicate_season_count=skipped_dups,
            next_roll_state=next_roll,
            impact_profile=impact,
            processed_seasons=processed_seasons,
            player_history_by_uid=dict(hist_by_uid),
            period_mode=period_mode,
            sufficiency=sufficiency,
            available_completed_years=avail_years,
            selected_historical_years=selected_hist_yrs,
            period_runs_history=period_runs,
            next_periodic_states=next_periodic,
            world_old_mean_pa=w_old,
            world_new_mean_pa=w_new,
        )

    def save_baseline_snapshot(self, preview: SeasonPreviewResult) -> int:
        """Persist initial baseline snapshot for periodic modes without modifying any `.fm` file."""
        if self.store is None:
            raise ValueError("Kalıcı durum veritabanı yapılandırılmamış.")
        if not preview.next_periodic_states:
            raise ValueError("Kaydedilecek başlangıç anlık görüntüsü (snapshot) bulunamadı.")
        self.store.ensure_career(preview.career)
        save_periodic_states_and_run(
            self.store,
            tx_id="baseline_snapshot",
            career_id=preview.career.career_id,
            branch_id=preview.branch.branch_id,
            period_mode=preview.period_mode,
            period_start=preview.metadata.game_date,
            period_end=preview.metadata.game_date,
            data_source="periodic_snapshot",
            reconciled=False,
            states=preview.next_periodic_states,
        )
        return len(preview.next_periodic_states)

    def apply_season(
        self,
        preview: SeasonPreviewResult,
        output_path: str | Path,
        *,
        excluded_uids: set[int] | None = None,
        verify_all_frames: bool = True,
        allow_overwrite_existing: bool = False,
        csv_report_path: str | None = None,
        json_report_path: str | None = None,
        progress_cb: Callable[[int, str], None] | None = None,
        writer_fn=write_pa_edits,
    ) -> SeasonApplyResult:
        """Execute Steps 9–12 transactionally after user confirmation."""
        def _progress(pct: int, msg: str) -> None:
            if progress_cb:
                progress_cb(pct, msg)

        out_path = Path(output_path).resolve()
        if out_path == preview.metadata.path.resolve():
            raise ValueError("Orijinal kayıt dosyasının üzerine yazılamaz.")
        if not allow_overwrite_existing and out_path.exists():
            raise FileExistsError(f"Hedef dosya zaten mevcut (üzerine yazma engellendi): {out_path}")

        _progress(10, "Kaynak dosyanın analiz sonrası değişmediği doğrulanıyor...")
        current_sha = sha256_file(preview.metadata.path)
        if current_sha != preview.input_sha256:
            raise SourceFileChangedError(
                "Analiz tamamlandıktan sonra kaynak kayıt dosyası diskte değişti. "
                "Güvenlik gereği yazma iptal edildi; lütfen kaydı yeniden analiz edin."
            )

        excluded = excluded_uids or set()
        selected_changes = [ev for ev in preview.applicable_changes if ev.uid not in excluded]
        user_excluded_cnt = len(preview.applicable_changes) - len(selected_changes)

        if not selected_changes:
            raise ValueError(
                f"Uygulanacak yeni PA değişikliği bulunamadı "
                f"(tekrar sezon: {preview.skipped_duplicate_season_count}, kullanıcı istisnası: {user_excluded_cnt})."
            )

        evaluated_count = sum(1 for e in preview.all_evaluations if e.status != "skipped")
        tx_id = "stateless"
        if self.store is not None:
            _progress(20, "SQLite işlem kaydı (PENDING) açılıyor...")
            tx_id = self.store.begin_transaction(
                identity=preview.career,
                branch=preview.branch,
                input_path=preview.metadata.path,
                input_sha256=preview.input_sha256,
                output_path=out_path,
                game_date=preview.metadata.game_date,
                impact_profile=preview.impact_profile,
                players_evaluated=evaluated_count,
            )

        try:
            edits = [
                PAEdit(uid=ev.uid, new_pa=ev.new_pa, expected_unique_id=ev.unique_id, reason=ev.reason)
                for ev in selected_changes
                if ev.new_pa is not None
            ]
            _progress(35, f"{len(edits)} oyuncu için yalnızca PA değerleri yeni dosyaya yazılıyor...")
            rep = writer_fn(preview.metadata.path, out_path, edits, verify_all_frames=verify_all_frames)
            _progress(85, "Yeni kayıt dosyasının SHA-256 özeti ve bütünlüğü doğrulanıyor...")
            output_sha = sha256_file(out_path)

            committed_cnt = len(edits)
            if self.store is not None:
                _progress(92, "İşlem geçmişi, dönem durumu ve RollSeason SQLite veritabanına kaydediliyor...")
                applied_keys = self.store.get_applied_season_keys(
                    preview.career.career_id, preview.branch.branch_id
                )
                filtered_roll = {
                    ev.uid: preview.next_roll_state[ev.uid]
                    for ev in preview.all_evaluations
                    if ev.uid in preview.next_roll_state
                    and ev.uid not in excluded
                    and ev.season_year is not None
                    and ev.competition_ref is not None
                    and (ev.uid, ev.season_year, ev.competition_ref) not in applied_keys
                }
                committed_cnt = self.store.commit_transaction(
                    tx_id=tx_id,
                    career_id=preview.career.career_id,
                    branch_id=preview.branch.branch_id,
                    output_sha256=output_sha,
                    applied_evals=selected_changes,
                    roll_updates=filtered_roll,
                    old_mean_pa=preview.world_old_mean_pa,
                    new_mean_pa=preview.world_new_mean_pa,
                    csv_report_path=csv_report_path,
                    json_report_path=json_report_path,
                )
                if preview.next_periodic_states and preview.sufficiency:
                    save_periodic_states_and_run(
                        self.store,
                        tx_id=tx_id,
                        career_id=preview.career.career_id,
                        branch_id=preview.branch.branch_id,
                        period_mode=preview.period_mode,
                        period_start=preview.sufficiency.period_start or preview.metadata.game_date,
                        period_end=preview.sufficiency.period_end or preview.metadata.game_date,
                        data_source="periodic_snapshot",
                        reconciled=(preview.period_mode == "semiannual_mid_end" and preview.metadata.game_date.month in (5, 6)),
                        states=preview.next_periodic_states,
                    )
            _progress(100, "PA güncellemesi başarıyla tamamlandı ve doğrulandı.")
        except Exception as exc:
            if self.store is not None:
                self.store.fail_transaction(tx_id, f"{type(exc).__name__}: {exc}")
            raise

        return SeasonApplyResult(
            tx_id=tx_id,
            career=preview.career,
            branch=preview.branch,
            rewrite_report=rep,
            output_sha256=output_sha,
            committed_changes_count=committed_cnt,
            skipped_duplicate_season_count=preview.skipped_duplicate_season_count,
            user_excluded_count=user_excluded_cnt,
        )
