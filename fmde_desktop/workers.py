"""Non-blocking QThread workers for FM Alantor Evolution (FMAE v1.0.0)."""
from __future__ import annotations

from PySide6.QtCore import QThread, Signal

from fmde.live_provider import LiveGameDataProvider
from fmde.v2.config import FMDEV2Config
from fmde.v2.packages import DevelopmentPackage
from fmde.v2.service import FMDEV2Service, V2PreviewBundle


class LiveProbeWorker(QThread):
    """Non-blocking background FM27 process & session probe (never freezes UI)."""

    probed = Signal(object)  # LiveSessionStatus

    def __init__(self, backend=None, parent=None) -> None:
        super().__init__(parent)
        self._backend = backend

    def run(self) -> None:
        try:
            prov = LiveGameDataProvider(backend=self._backend, verify_rtti=(self._backend is None))
            try:
                st = prov.probe_status()
            finally:
                prov.reader.close()
            self.probed.emit(st)
        except Exception as exc:
            from fmde.live_memory import LiveSessionStatus

            self.probed.emit(LiveSessionStatus(status_code="OYUN_BULUNAMADI", message=str(exc)))


class FMAELiveAnalyzeWorker(QThread):
    """Stateless live FM27 read-only v2.0 package analysis worker."""

    progress = Signal(int, str)
    finished_ok = Signal(object)  # V2PreviewBundle
    cancelled = Signal(str)
    failed = Signal(str)

    def __init__(
        self,
        *,
        package_code: str,
        v2_config: FMDEV2Config,
        manual_start=None,
        custom_end=None,
        service: FMDEV2Service | None = None,
        provider: LiveGameDataProvider | None = None,
        parent=None,
    ) -> None:
        super().__init__(parent)
        self._package_code = package_code
        self._v2_config = v2_config
        self._manual_start = manual_start
        self._custom_end = custom_end
        self._service = service or FMDEV2Service(None)
        self._provider = provider
        self._cancel_flag = False

    def request_cancel(self) -> None:
        self._cancel_flag = True

    def run(self) -> None:
        try:
            if self._cancel_flag:
                self.cancelled.emit("cancelled")
                return
            self.progress.emit(10, "live_read")
            pkg = DevelopmentPackage(self._package_code)
            bundle = self._service.preview_live_stateless(
                package=pkg,
                manual_start_date=self._manual_start,
                custom_end_date=self._custom_end,
                config=self._v2_config,
                provider=self._provider,
                cancel_cb=lambda: self._cancel_flag,
                progress_cb=lambda pct, stage: self.progress.emit(pct, stage),
            )
            if self._cancel_flag:
                self.cancelled.emit("cancelled")
                return
            self.progress.emit(100, "done")
            self.finished_ok.emit(bundle)
        except Exception as exc:
            if self._cancel_flag or "IPTAL_EDILDI" in str(exc):
                self.cancelled.emit("cancelled")
            else:
                self.failed.emit(f"{type(exc).__name__}: {exc}")
        finally:
            if isinstance(self._provider, LiveGameDataProvider):
                self._provider.reader.close()


class FMAELiveApplyWorker(QThread):
    """Stateless live FM27 PA-only writer worker with pre/post safety verification."""

    progress = Signal(int, str)
    finished_ok = Signal(object)  # LivePAWriteReport
    failed = Signal(str)

    def __init__(
        self,
        *,
        bundle: V2PreviewBundle,
        service: FMDEV2Service,
        excluded_uids: set[int],
        user_confirmed: bool = True,
        writer=None,
        parent=None,
    ) -> None:
        super().__init__(parent)
        self._bundle = bundle
        self._service = service
        self._excluded = set(excluded_uids)
        self._user_confirmed = user_confirmed
        self._writer = writer

    def run(self) -> None:
        try:
            self.progress.emit(40, "writing")
            report = self._service.apply_live_stateless(
                self._bundle,
                user_confirmed=self._user_confirmed,
                excluded_uids=self._excluded,
                writer=self._writer,
            )
            self.progress.emit(100, "done")
            self.finished_ok.emit(report)
        except Exception as exc:
            self.failed.emit(f"{type(exc).__name__}: {exc}")


class GlobalAnalyticsWorker(QThread):
    """Non-blocking background worker for FMAE-010 Global Potential Analysis & FMAE-016 Player Discovery.

    Uses monotonic `generation` / `analysis_generation` tokens so stale worker completions never
    overwrite newer states. Player Discovery is computed ONLY when `compute_discovery=True`
    (once per analysis generation, never on exclusion-only refreshes).
    """

    finished_ok = Signal(int, object, object)  # (generation, list[AnalyticsPlayerRow], GlobalAnalysisSummary)
    failed = Signal(int, str)
    discovery_ready = Signal(int, object)  # (analysis_generation, DiscoverySummary)
    discovery_failed = Signal(int, str)
    insights_ready = Signal(int, object)
    insights_failed = Signal(int)

    def __init__(
        self,
        *,
        generation: int,
        bundle: V2PreviewBundle | None = None,
        rows: list | None = None,
        excluded_uids: set[int] | frozenset[int] | None = None,
        analysis_generation: int = 0,
        compute_discovery: bool = False,
        prepare_insights: bool = False,
        parent=None,
    ) -> None:
        super().__init__(parent)
        self._generation = generation
        self._bundle = bundle
        self._rows = rows
        self._excluded = frozenset(excluded_uids) if excluded_uids else frozenset()
        self._analysis_generation = analysis_generation
        self._compute_discovery = bool(compute_discovery)
        self._prepare_insights = prepare_insights

    def run(self) -> None:
        try:
            from fmde.analytics import build_analytics_rows, compute_global_analysis

            rows = self._rows
            if rows is None:
                if self._bundle is None:
                    return
                rows = build_analytics_rows(self._bundle)
            summary = compute_global_analysis(rows, excluded_uids=self._excluded)
            self.finished_ok.emit(self._generation, rows, summary)
        except Exception as exc:
            err = f"{type(exc).__name__}: {exc}"
            self.failed.emit(self._generation, err)
            if self._compute_discovery:
                self.discovery_failed.emit(self._analysis_generation, err)
            if self._prepare_insights:
                self.insights_failed.emit(self._analysis_generation)
            return

        disc = None
        if self._compute_discovery and self._bundle is not None:
            try:
                from fmde.analytics import compute_player_discovery_from_bundle

                disc = compute_player_discovery_from_bundle(self._bundle, rows)
                self.discovery_ready.emit(self._analysis_generation, disc)
            except Exception as exc:
                self.discovery_failed.emit(self._analysis_generation, f"{type(exc).__name__}: {exc}")

        if self._prepare_insights and not self.isInterruptionRequested():
            from fmde.analytics import prepare_player_insights

            gen = self._analysis_generation
            try:
                index = prepare_player_insights(
                    self._bundle, analysis_generation=gen,
                    discovery=(gen, disc) if disc is not None else None,
                )
            except Exception:
                self.insights_failed.emit(gen)
            else:
                self.insights_ready.emit(gen, index)


class FMAECoordinatedAnalyzeWorker(QThread):
    """Non-blocking coordinated preview worker for PA_ONLY, CA_ONLY, and CA_AND_PA."""

    progress = Signal(int, str)
    finished_ok = Signal(object)  # CoordinatedPreviewBundle
    cancelled = Signal(str)
    failed = Signal(str)

    def __init__(
        self,
        *,
        mode,
        package_code: str,
        v2_config: FMDEV2Config,
        ca_config,
        state_store,
        manual_start=None,
        custom_end=None,
        service: FMDEV2Service | None = None,
        provider: LiveGameDataProvider | None = None,
        offline_save_path=None,
        parent=None,
    ) -> None:
        super().__init__(parent)
        self._mode = mode
        self._package_code = package_code
        self._v2_config = v2_config
        self._ca_config = ca_config
        self._state_store = state_store
        self._manual_start = manual_start
        self._custom_end = custom_end
        self._service = service or FMDEV2Service(None)
        self._provider = provider
        self._offline_save_path = offline_save_path
        self._cancel_flag = False

    def request_cancel(self) -> None:
        self._cancel_flag = True

    def run(self) -> None:
        try:
            if self._cancel_flag:
                self.cancelled.emit("cancelled")
                return
            from fmde.ca_store import run_coordinated_preview

            self.progress.emit(15, "live_read")
            pkg = DevelopmentPackage(self._package_code)
            bundle = run_coordinated_preview(
                mode=self._mode,
                v2_service=self._service,
                state_store=self._state_store,
                pa_package=pkg,
                v2_config=self._v2_config,
                ca_config=self._ca_config,
                manual_start_date=self._manual_start,
                custom_end_date=self._custom_end,
                provider=self._provider,
                offline_save_path=self._offline_save_path,
                cancel_cb=lambda: self._cancel_flag,
                progress_cb=lambda pct, stage: self.progress.emit(pct, stage),
            )
            if self._cancel_flag:
                self.cancelled.emit("cancelled")
                return
            self.progress.emit(100, "done")
            self.finished_ok.emit(bundle)
        except Exception as exc:
            if self._cancel_flag or "IPTAL_EDILDI" in str(exc):
                self.cancelled.emit("cancelled")
            else:
                self.failed.emit(f"{type(exc).__name__}: {exc}")
        finally:
            if isinstance(self._provider, LiveGameDataProvider):
                self._provider.reader.close()


class FMAECoordinatedApplyWorker(QThread):
    """Non-blocking SafeLiveCAWriter apply worker for CA_ONLY and CA_AND_PA."""

    progress = Signal(int, str)
    finished_ok = Signal(object)  # CAWriteReport
    failed = Signal(str)

    def __init__(
        self,
        *,
        bundle,
        excluded_uids: set[int],
        state_store,
        journal,
        adapter=None,
        user_confirmed: bool = True,
        parent=None,
    ) -> None:
        super().__init__(parent)
        self._bundle = bundle
        self._excluded = set(excluded_uids)
        self._state_store = state_store
        self._journal = journal
        self._adapter = adapter
        self._user_confirmed = user_confirmed

    def run(self) -> None:
        try:
            from fmde.ca_store import build_write_targets_from_bundle
            from fmde.ca_writer import FM27LiveTargetAdapter, SafeLiveCAWriter

            self.progress.emit(25, "preflight")
            targets = build_write_targets_from_bundle(self._bundle, self._excluded)
            v2b = self._bundle.v2_bundle
            if v2b.live_status is None or not v2b.live_status.session_token:
                raise RuntimeError("FM27 live session token is missing.")
            st = self._state_store.load(v2b.career_id)
            ad = self._adapter or FM27LiveTargetAdapter()
            writer = SafeLiveCAWriter(ad, self._journal)
            self.progress.emit(55, "writing")
            report = writer.apply(
                targets=targets,
                mode=self._bundle.mode,
                career_id=v2b.career_id,
                branch_id=v2b.branch_id,
                season_year=self._bundle.season_year,
                period_key=self._bundle.ca_period_key,
                expected_session_token=v2b.live_status.session_token,
                expected_game_date=v2b.game_date,
                state=st,
                user_confirmed=self._user_confirmed,
                state_persist_fn=self._state_store.save,
            )
            self.progress.emit(100, "done")
            self.finished_ok.emit(report)
        except Exception as exc:
            self.failed.emit(f"{type(exc).__name__}: {exc}")


class FMAECAUndoWorker(QThread):
    """Non-blocking verified same-session Undo worker."""

    finished_ok = Signal(object)  # CAUndoReport
    failed = Signal(str)

    def __init__(
        self,
        *,
        tx_id: str,
        career_id: str,
        state_store,
        journal,
        adapter=None,
        parent=None,
    ) -> None:
        super().__init__(parent)
        self._tx_id = tx_id
        self._career_id = career_id
        self._state_store = state_store
        self._journal = journal
        self._adapter = adapter

    def run(self) -> None:
        try:
            from fmde.ca_writer import FM27LiveTargetAdapter, SafeLiveCAWriter

            st = self._state_store.load(self._career_id)
            ad = self._adapter or FM27LiveTargetAdapter()
            writer = SafeLiveCAWriter(ad, self._journal)
            report = writer.undo_transaction(
                tx_id=self._tx_id,
                state=st,
                state_persist_fn=self._state_store.save,
            )
            self.finished_ok.emit(report)
        except Exception as exc:
            self.failed.emit(f"{type(exc).__name__}: {exc}")
