"""Pure External Live Evolution Service (Option A — FMD-009/010).

Connects FMDE's shared FMDY PA engine (`fmde.fmdy_pa`, `fmde.fmdy_periodic`) and
shared SQLite history (`fmde.state_store`, `fmde.period_manager`) directly to
the running FM27 process via `LiveGameDataProvider` and `LiveFM27PAWriter` —
ZERO `.fm` save file required and ZERO in-game plugin injection.
"""
from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass
from datetime import date, timedelta
from pathlib import Path
from typing import Callable

from fmde.fmdy_pa import FMDYSettings, evaluate_all_players
from fmde.fmdy_periodic import PeriodicPlayerState, run_periodic_league_update
from fmde.live_memory import LiveConnectionError, LiveSessionStatus
from fmde.live_provider import LiveGameDataProvider
from fmde.live_writer import (
    LiveFM27PAWriter,
    LivePARollbackReport,
    LivePAUpdateTarget,
    LivePAWriteReport,
    WritableMemoryBackend,
)
from fmde.models import PlayerPAEvaluation, SeasonLeagueRecord
from fmde.normalizer import NormalizationSummary
from fmde.period_manager import (
    PERIOD_MIN_DAYS,
    PeriodSufficiencyReport,
    format_turkish_date,
    has_overlapping_period,
    list_period_runs,
    load_periodic_states,
    save_periodic_states_and_run,
)
from fmde.service import SeasonPreviewResult
from fmde.state_store import BranchResolution, SeasonStateStore

LIVE_STATUS_TEXT_TR: dict[str, str] = {
    "OYUN_BULUNAMADI": "Football Manager çalışmıyor.",
    "AKTIF_KARIYER_YOK": "Aktif kariyer yüklenmemiş.",
    "BAGLANIYOR": "Bağlantı kuruluyor...",
    "HAZIR": "Bağlantı başarılı.",
    "DESTEKLENMEYEN_SURUM": "Desteklenmeyen oyun sürümü.",
    "OTURUM_DEGISTI": "Oyun ilerletildi veya aktif kariyer değişti, yeniden analiz gerekli.",
    "BAGLANTI_KESILDI": "Bağlantı kesildi.",
    "TAMAMLANDI": "PA güncellemesi tamamlandı.",
    "KISMEN_BASARISIZ": "PA güncellemesi kısmen başarısız oldu.",
}


@dataclass(frozen=True, slots=True)
class LiveApplyResult:
    tx_id: str
    write_report: LivePAWriteReport
    committed_changes_count: int
    user_excluded_count: int


def _build_live_by_comp(
    players_by_uid: dict, stat_rows: list, season_year: int
) -> dict[int, list[SeasonLeagueRecord]]:
    aux_cup: dict[int, tuple[int, float | None, int]] = {}
    aux_cont: dict[int, tuple[int, float | None, int]] = {}
    aux_overall: dict[int, tuple[int, int]] = {}
    for r in stat_rows:
        k = r.kind.value if hasattr(r.kind, "value") else str(r.kind)
        apps = int(r.starts or 0) + int(r.substitute_appearances or 0)
        mins = int(r.minutes or 0)
        if k == "cup" and apps > 0:
            aux_cup[r.player_uid] = (apps, r.average_rating, mins)
        elif k == "continental" and apps > 0:
            aux_cont[r.player_uid] = (apps, r.average_rating, mins)
        elif k == "overall" and apps > 0:
            aux_overall[r.player_uid] = (apps, mins)

    by_comp: dict[int, list[SeasonLeagueRecord]] = defaultdict(list)
    seen: set[int] = set()
    for r in stat_rows:
        k = r.kind.value if hasattr(r.kind, "value") else str(r.kind)
        if k != "league" or r.player_uid in seen:
            continue
        comp = getattr(r, "competition_reference", None)
        if not comp:
            continue
        p = players_by_uid.get(r.player_uid)
        if p is None:
            continue
        seen.add(r.player_uid)
        apps = int(r.starts or 0) + int(r.substitute_appearances or 0)
        mins = int(r.minutes or 0)
        c_apps, c_rat, _ = aux_cup.get(r.player_uid, (0, None, 0))
        ct_apps, ct_rat, _ = aux_cont.get(r.player_uid, (0, None, 0))
        tot_apps, tot_mins = aux_overall.get(r.player_uid, (apps + c_apps + ct_apps, mins))
        by_comp[comp].append(
            SeasonLeagueRecord(
                player_uid=r.player_uid,
                season_year=season_year,
                competition_ref=comp,
                club_uid=p.club_uid,
                club_name=p.club_name,
                is_active_league=True,
                league_apps=apps,
                league_starts=int(r.starts or 0),
                league_subs=int(r.substitute_appearances or 0),
                league_minutes=mins,
                league_rating=r.average_rating,
                cont_apps=ct_apps,
                cont_rating=ct_rat,
                cup_apps=c_apps,
                cup_rating=c_rat,
                club_total_apps=tot_apps,
                club_total_minutes=tot_mins,
                transferred_in_season=False,
                stint_count=1,
            )
        )
    return dict(by_comp)


class LiveEvolutionService:
    """End-to-end pure external Live PA preview, snapshot, apply, and rollback service."""

    def __init__(
        self,
        state_db_path: str | Path,
        *,
        backend: WritableMemoryBackend | None = None,
        verify_rtti: bool = True,
    ) -> None:
        self.store = SeasonStateStore(state_db_path)
        self.backend = backend
        self.verify_rtti = verify_rtti

    def probe_status(self) -> LiveSessionStatus:
        prov = LiveGameDataProvider(backend=self.backend, verify_rtti=self.verify_rtti)
        try:
            return prov.probe_status()
        finally:
            if self.backend is None:
                prov.reader.close()

    def preview_live(
        self,
        *,
        period_mode: str = "seasonal",
        explicit_career_id: str | None = None,
        explicit_branch_id: str | None = None,
        progress_cb: Callable[[int, str], None] | None = None,
        cancel_cb: Callable[[], bool] | None = None,
    ) -> SeasonPreviewResult:
        """Strictly read-only pure live analysis; zero `.fm` files and zero SQLite mutation."""
        def _prog(pct: int, msg: str) -> None:
            if progress_cb:
                progress_cb(pct, msg)

        _prog(10, "Canlı FM27 oturumuna bağlanılıyor...")
        prov = LiveGameDataProvider(backend=self.backend, verify_rtti=self.verify_rtti)
        try:
            status = prov.probe_status()
            if status.status_code != "HAZIR" or status.profile is None:
                raise LiveConnectionError(status.status_code, status.message)
            _prog(30, f"Canlı oyuncular ve sezon istatistikleri okunuyor ({status.player_count:,} kayıt)...")
            loaded = prov.load_snapshot(cancel_cb=cancel_cb)
            career = prov.resolve_career_identity(explicit_career_id)
        finally:
            if self.backend is None:
                prov.reader.close()

        _prog(65, "Dönem yeterliliği ve FMDY PA algoritması hesaplanıyor...")
        gdate = loaded.metadata.game_date
        cur_season_yr = gdate.year if gdate.month >= 7 else gdate.year - 1
        branch_id = explicit_branch_id or "live_main"
        branch = BranchResolution(
            career_id=career.career_id,
            branch_id=branch_id,
            parent_tx_id=None,
            lineage_mode="live_session",
            notes="Canlı FM27 oturumu (Seçenek A — salt-okunur analiz).",
        )

        by_comp = _build_live_by_comp(loaded.players_by_uid, loaded.season_stats_rows, cur_season_yr)
        norm = NormalizationSummary(
            game_date=gdate,
            split_year_completed=cur_season_yr,
            calendar_year_completed=gdate.year,
            completed_calendar_competitions=frozenset(),
            ambiguous_competitions=frozenset(),
            competition_decisions=(),
            total_history_rows=0,
            ongoing_stats_rows=len(loaded.season_stats_rows),
            normalized_latest_records=sum(len(v) for v in by_comp.values()),
            multi_season_history_players=0,
            transferred_players_merged=0,
            cross_league_transfers_deduped=0,
            unassigned_comp_rows_skipped=0,
        )

        prev_states, last_snap_date = load_periodic_states(self.store, career.career_id, branch_id)
        runs_hist = list_period_runs(self.store, career.career_id, branch_id)
        applied_keys = self.store.get_applied_season_keys(career.career_id, branch_id)
        prev_roll = self.store.get_roll_season_map(career.career_id, branch_id)
        processed_seasons = self.store.get_processed_seasons(career.career_id, branch_id)
        settings = FMDYSettings()

        next_periodic_states: dict[int, PeriodicPlayerState] = {}
        next_roll: dict[int, tuple[int, int, int]] = {}
        evals: list[PlayerPAEvaluation] = []

        if period_mode in ("historical_multi", "custom_date_range"):
            suff = PeriodSufficiencyReport(
                mode=period_mode,
                supported=False,
                status_label="YETERSIZ_VERI",
                reason=(
                    "Tam Canlı modda geçmiş tamamlanmış sezonlar veya tarih aralıklı maç kayıtları "
                    "henüz harici bellekten okunmamaktadır. Bu modlar için 'Kayıt Dosyası' modunu kullanın."
                ),
                period_start=None,
                period_end=gdate,
                next_suggested_date=None,
                eligible_player_estimate=0,
                total_players=len(loaded.players),
            )
            evals = [
                PlayerPAEvaluation(
                    uid=p.uid, unique_id=p.unique_id, name=p.name, age=p.age,
                    club_name=p.club_name, pos_group=p.pos_group, is_newgen=p.is_newgen,
                    season_year=cur_season_yr, competition_ref=None, is_active_league=True,
                    ca=p.ca, old_pa=p.pa or 0, new_pa=p.pa or 0, delta_pa=0,
                    virtual_season_net=0, league_apps=0, league_minutes=0,
                    league_rating=None, expected_rating=None, diff=None,
                    status="skipped", reason=suff.reason,
                )
                for p in loaded.players
            ]
        elif period_mode == "seasonal":
            suff = PeriodSufficiencyReport(
                mode="seasonal",
                supported=bool(by_comp),
                status_label="HAZIR" if by_comp else "YETERSIZ_VERI",
                reason=(
                    f"Canlı sezon verisi doğrulandı ({sum(len(v) for v in by_comp.values()):,} oyuncu, "
                    f"{len(by_comp)} canlı lig)."
                    if by_comp else "Canlı lig performans verisi bulunamadı."
                ),
                period_start=None,
                period_end=gdate,
                next_suggested_date=date(gdate.year + (1 if gdate.month >= 7 else 0), 7, 1),
                eligible_player_estimate=sum(len(v) for v in by_comp.values()),
                total_players=len(loaded.players),
            )
            evals, next_roll = evaluate_all_players(loaded.players, by_comp, settings=settings, roll_season_state=prev_roll)
        else:
            # Periodic snapshot modes (monthly, bimonthly, quarterly, semiannual_6m, semiannual_mid_end)
            min_days = PERIOD_MIN_DAYS.get(period_mode, 28)
            if last_snap_date is None or not prev_states:
                suff = PeriodSufficiencyReport(
                    mode=period_mode,
                    supported=True,
                    status_label="ILK_SNAPSHOT_GEREKLI",
                    reason=(
                        f"Bu canlı kariyerde önceki dönem anlık görüntüsü yok. İlk çalıştırmada "
                        f"{sum(len(v) for v in by_comp.values()):,} oyuncunun canlı performans temeli "
                        f"({format_turkish_date(gdate)}) kaydedilir; oyunda ilerledikçe dönemsel fark hesaplanır."
                    ),
                    period_start=gdate,
                    period_end=gdate,
                    next_suggested_date=gdate + timedelta(days=min_days),
                    eligible_player_estimate=sum(len(v) for v in by_comp.values()),
                    total_players=len(loaded.players),
                )
                for recs in by_comp.values():
                    for rec in recs:
                        rsum = (rec.league_rating * rec.league_apps) if (rec.league_rating and rec.league_rating >= 3.0) else 0.0
                        next_periodic_states[rec.player_uid] = PeriodicPlayerState(
                            apps=rec.league_apps, minutes=rec.club_total_minutes, rating_sum=rsum,
                            cont_apps=rec.cont_apps, club_apps=rec.club_total_apps,
                            cup_apps=rec.cup_apps,
                            cup_rating_sum=(rec.cup_rating * rec.cup_apps) if rec.cup_rating else 0.0,
                            club_uid=rec.club_uid, last_season_year=cur_season_yr,
                        )
                evals = [
                    PlayerPAEvaluation(
                        uid=p.uid, unique_id=p.unique_id, name=p.name, age=p.age,
                        club_name=p.club_name, pos_group=p.pos_group, is_newgen=p.is_newgen,
                        season_year=cur_season_yr, competition_ref=None, is_active_league=True,
                        ca=p.ca, old_pa=p.pa or 0, new_pa=p.pa or 0, delta_pa=0,
                        virtual_season_net=0, league_apps=0, league_minutes=0,
                        league_rating=None, expected_rating=None, diff=None,
                        status="skipped", reason="İlk dönemsel anlık görüntü (snapshot) kaydı gerekli",
                    )
                    for p in loaded.players
                ]
            else:
                ov = has_overlapping_period(self.store, career.career_id, branch_id, last_snap_date, gdate, "live_season_stats_diff")
                days_diff = (gdate - last_snap_date).days
                if ov is not None or days_diff <= 0:
                    suff = PeriodSufficiencyReport(
                        mode=period_mode, supported=False, status_label="MUKERRER_DONEM",
                        reason=f"Bu dönem zaten işlenmiş veya oyun tarihi ({format_turkish_date(gdate)}) son anlık görüntüden ({format_turkish_date(last_snap_date)}) ileri değil.",
                        period_start=last_snap_date, period_end=gdate,
                        next_suggested_date=last_snap_date + timedelta(days=min_days),
                        eligible_player_estimate=0, total_players=len(loaded.players),
                    )
                elif days_diff < min_days:
                    suff = PeriodSufficiencyReport(
                        mode=period_mode, supported=False, status_label="YETERSIZ_VERI",
                        reason=f"Son güncellemeden yalnızca {days_diff} gün geçmiş (seçili periyot için en az {min_days} gün gerekir).",
                        period_start=last_snap_date, period_end=gdate,
                        next_suggested_date=last_snap_date + timedelta(days=min_days),
                        eligible_player_estimate=0, total_players=len(loaded.players),
                    )
                else:
                    suff = PeriodSufficiencyReport(
                        mode=period_mode, supported=True, status_label="HAZIR",
                        reason=f"Canlı dönemsel fark hazır ({format_turkish_date(last_snap_date)} – {format_turkish_date(gdate)}, {days_diff} gün).",
                        period_start=last_snap_date, period_end=gdate,
                        next_suggested_date=gdate + timedelta(days=min_days),
                        eligible_player_estimate=sum(len(v) for v in by_comp.values()),
                        total_players=len(loaded.players),
                    )
                    upd_months = {"monthly": 1, "bimonthly": 2, "quarterly": 3, "semiannual_6m": 6, "semiannual_mid_end": 6}.get(period_mode, 2)
                    season_end = gdate.month in (5, 6)
                    seen_ev: set[int] = set()
                    for comp_recs in by_comp.values():
                        pairs = [(loaded.players_by_uid[r.player_uid], r) for r in comp_recs if r.player_uid in loaded.players_by_uid]
                        if not pairs:
                            continue
                        res_p = run_periodic_league_update(
                            pairs, prev_states, current_date=gdate, prev_update_date=last_snap_date,
                            season_year=cur_season_yr, update_months=upd_months, season_end=season_end, settings=settings,
                        )
                        evals.extend(res_p.evaluations)
                        next_periodic_states.update(res_p.updated_states)
                        seen_ev.update(e.uid for e in res_p.evaluations)
                    for p in loaded.players:
                        if p.uid not in seen_ev:
                            evals.append(
                                PlayerPAEvaluation(
                                    uid=p.uid, unique_id=p.unique_id, name=p.name, age=p.age,
                                    club_name=p.club_name, pos_group=p.pos_group, is_newgen=p.is_newgen,
                                    season_year=cur_season_yr, competition_ref=None, is_active_league=False,
                                    ca=p.ca, old_pa=p.pa or 0, new_pa=p.pa or 0, delta_pa=0,
                                    virtual_season_net=0, league_apps=0, league_minutes=0,
                                    league_rating=None, expected_rating=None, diff=None,
                                    status="skipped", reason="canlı lig istatistiği yok",
                                )
                            )

        applicable: list[PlayerPAEvaluation] = []
        skipped_dups = 0
        for ev in evals:
            if period_mode == "seasonal" and ev.season_year is not None and (ev.uid, ev.season_year, ev.competition_ref) in applied_keys:
                skipped_dups += 1
                continue
            if ev.delta_pa != 0 and suff.supported and suff.status_label != "ILK_SNAPSHOT_GEREKLI":
                applicable.append(ev)

        valid_old = [e.old_pa for e in evals if e.old_pa and 1 <= e.old_pa <= 200]
        valid_new = [e.new_pa for e in evals if e.new_pa and 1 <= e.new_pa <= 200]
        old_mean = sum(valid_old) / max(1, len(valid_old))
        new_mean = sum(valid_new) / max(1, len(valid_new))

        _prog(100, "Canlı analiz tamamlandı (salt-okunur; oyuna hiçbir şey yazılmadı).")
        return SeasonPreviewResult(
            metadata=loaded.metadata,
            input_sha256=status.session_token or "live",
            career=career,
            branch=branch,
            normalization=norm,
            all_evaluations=evals,
            applicable_changes=applicable,
            skipped_duplicate_season_count=skipped_dups,
            next_roll_state=next_roll,
            impact_profile="Standard",
            processed_seasons=processed_seasons,
            period_mode=period_mode,
            sufficiency=suff,
            period_runs_history=runs_hist,
            next_periodic_states=next_periodic_states,
            world_old_mean_pa=old_mean,
            world_new_mean_pa=new_mean,
            tx_mode="live",
            live_session_token=status.session_token,
            live_storefront=status.profile.storefront,
            live_manager_name=career.manager_name,
            live_club_name=career.managed_club_name,
        )

    def save_live_baseline_snapshot(self, preview: SeasonPreviewResult) -> int:
        self.store.ensure_career(preview.career)
        save_periodic_states_and_run(
            self.store,
            tx_id=f"live_snap_{preview.metadata.game_date.isoformat()}",
            career_id=preview.career.career_id,
            branch_id=preview.branch.branch_id,
            period_mode="baseline_snapshot",
            period_start=preview.metadata.game_date,
            period_end=preview.metadata.game_date,
            data_source="live_season_stats_baseline",
            reconciled=False,
            states=preview.next_periodic_states,
        )
        return len(preview.next_periodic_states)

    def apply_live_season(
        self,
        preview: SeasonPreviewResult,
        *,
        excluded_uids: set[int] | None = None,
        user_confirmed: bool = False,
    ) -> LiveApplyResult:
        if not user_confirmed:
            raise PermissionError("Canlı PA güncellemesi için açık kullanıcı onayı zorunludur.")
        if not preview.live_session_token:
            raise LiveConnectionError("OTURUM_DEGISTI", "Geçerli canlı oturum bilgisi bulunamadı.")

        excl = excluded_uids or set()
        selected = [e for e in preview.applicable_changes if e.uid not in excl]
        targets = [
            LivePAUpdateTarget(
                uid=e.uid, name=e.name, expected_ca=e.ca, expected_old_pa=e.old_pa, new_pa=e.new_pa
            )
            for e in selected
        ]

        tx_id = self.store.begin_transaction(
            identity=preview.career,
            branch=preview.branch,
            input_path=preview.metadata.path,
            input_sha256=preview.live_session_token,
            output_path=preview.metadata.path,
            game_date=preview.metadata.game_date,
            impact_profile=preview.impact_profile,
            players_evaluated=len(preview.all_evaluations),
        )
        self.store.set_transaction_live_meta(
            tx_id,
            tx_mode="live",
            game_build=preview.metadata.build,
            period_mode=preview.period_mode,
            session_token=preview.live_session_token,
        )

        writer = LiveFM27PAWriter(backend=self.backend, verify_rtti=self.verify_rtti)
        try:
            rep = writer.apply_pa_updates(
                targets, expected_session_token=preview.live_session_token, user_confirmed=True
            )
        finally:
            if self.backend is None:
                writer.close()

        applied_uids = {it.uid for it in rep.items if it.status == "APPLIED"}
        applied_evals = [e for e in selected if e.uid in applied_uids]

        if rep.status_code == "TAMAMLANDI" and applied_evals:
            self.store.commit_transaction(
                tx_id=tx_id,
                career_id=preview.career.career_id,
                branch_id=preview.branch.branch_id,
                output_sha256=rep.session_token,
                applied_evals=applied_evals,
                roll_updates=preview.next_roll_state,
                old_mean_pa=preview.world_old_mean_pa,
                new_mean_pa=preview.world_new_mean_pa,
            )
            if preview.next_periodic_states and preview.sufficiency and preview.sufficiency.period_start:
                save_periodic_states_and_run(
                    self.store,
                    tx_id=tx_id,
                    career_id=preview.career.career_id,
                    branch_id=preview.branch.branch_id,
                    period_mode=preview.period_mode,
                    period_start=preview.sufficiency.period_start,
                    period_end=preview.metadata.game_date,
                    data_source="live_season_stats_diff",
                    reconciled=(preview.metadata.game_date.month in (5, 6)),
                    states=preview.next_periodic_states,
                )
        else:
            # Never record failed or partially failed runs as committed period advancement!
            self.store.fail_transaction(tx_id, rep.message)

        return LiveApplyResult(
            tx_id=tx_id,
            write_report=rep,
            committed_changes_count=len(applied_evals) if rep.status_code == "TAMAMLANDI" else 0,
            user_excluded_count=len(excl),
        )

    def rollback_live_transaction(self, tx_id: str, *, user_confirmed: bool = False) -> LivePARollbackReport:
        if not user_confirmed:
            raise PermissionError("Canlı geri alma için açık kullanıcı onayı zorunludur.")
        txs = [t for t in self.store.list_transactions(limit=200) if t["tx_id"] == tx_id]
        if not txs:
            return LivePARollbackReport("GERI_ALMA_REDDEDILDI", "İşlem kaydı bulunamadı.", 0, 0, 0, 0)
        tx = txs[0]
        if tx.get("tx_mode") != "live" or tx.get("status") != "COMMITTED":
            return LivePARollbackReport("GERI_ALMA_REDDEDILDI", "Yalnızca tamamlanmış (COMMITTED) Canlı işlemler geri alınabilir.", 0, 0, 0, 0)
        changes = self.store.get_transaction_changes(tx_id)
        if not changes:
            return LivePARollbackReport("GERI_ALMA_REDDEDILDI", "Geri alınacak oyuncu değişikliği kaydı yok.", 0, 0, 0, 0)

        items = [(int(c["player_uid"]), str(c.get("player_name") or f"UID_{c['player_uid']}"), int(c["old_pa"]), int(c["new_pa"])) for c in changes]
        writer = LiveFM27PAWriter(backend=self.backend, verify_rtti=self.verify_rtti)
        try:
            rep = writer.rollback_pa_updates(
                items, expected_session_token=tx.get("session_token"), user_confirmed=True
            )
        finally:
            if self.backend is None:
                writer.close()

        if rep.status_code == "GERI_ALINDI":
            self.store.mark_transaction_rolled_back(tx_id, rep.message)
        return rep
