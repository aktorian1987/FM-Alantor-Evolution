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
    """Non-blocking background worker for FMAE-010 Global Potential Analysis aggregation.

    Uses a monotonic `generation` token so stale worker completions never overwrite newer states.
    """

    finished_ok = Signal(int, object, object)  # (generation, list[AnalyticsPlayerRow], GlobalAnalysisSummary)
    failed = Signal(int, str)

    def __init__(
        self,
        *,
        generation: int,
        bundle: V2PreviewBundle | None = None,
        rows: list | None = None,
        excluded_uids: set[int] | frozenset[int] | None = None,
        parent=None,
    ) -> None:
        super().__init__(parent)
        self._generation = generation
        self._bundle = bundle
        self._rows = rows
        self._excluded = frozenset(excluded_uids) if excluded_uids else frozenset()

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
            self.failed.emit(self._generation, f"{type(exc).__name__}: {exc}")
