"""FMD-012 §13–§14 — Unified FMDE v2.0 Application Service (Live FM27 & Offline Saves).

Connects `run_v2_package` cleanly to:
  - Live FM27 (`27.2.0` & `27.2.1`) via `LiveGameDataProvider`, `LiveFM27Reader`, and `LivePAWriter`
  - Offline `.fm` saves via `SaveReader` and `SaveWriter`
  - `V2StateStore` for audit history & rollback (NEVER blocking intentional repeat package runs!)
  - Technical double-write / double-click transaction lock (`_inflight_tx_tokens`).
"""
from __future__ import annotations

import hashlib
import struct
import threading
import time
import uuid
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path
from typing import Any, Callable

from fmde.live_memory import LiveFM27Reader, LiveSessionStatus
from fmde.live_provider import LiveGameDataProvider
from fmde.live_writer import LiveFM27PAWriter, LivePAUpdateTarget, LivePAWriteReport
from fmde.models import PAEdit, PARewriteReport
from fmde.save_reader import LoadedSaveData, SaveReader
from fmde.save_writer import write_pa_edits
from fmde.v2.config import FMDEV2Config
from fmde.v2.package_runner import V2PackageRunResult, run_v2_package
from fmde.v2.packages import DevelopmentPackage, PeriodMode
from fmde.v2.state_store import V2StateStore


@dataclass(frozen=True, slots=True)
class V2PreviewBundle:
    tx_token: str
    source_kind: str  # "live" or "offline"
    source_path: Path | None
    career_id: str
    branch_id: str
    career_label: str
    game_version: str
    game_date: date
    total_players: int
    data_fingerprint: str
    loaded: LoadedSaveData
    live_status: LiveSessionStatus | None
    package_result: V2PackageRunResult
    telemetry: dict[str, Any] = field(default_factory=dict)


class FMDEV2Service:
    """Thread-safe application service for FMDE v2.0 (Live + Offline + Stateless FMAE)."""

    def __init__(self, state_db_path: str | Path | None = None) -> None:
        self.store = V2StateStore(state_db_path) if state_db_path is not None else None
        self._lock = threading.Lock()
        self._completed_tx_tokens: set[str] = set()
        self._inflight_tx_tokens: set[str] = set()

    def preview_live_stateless(
        self,
        *,
        package: DevelopmentPackage = DevelopmentPackage.FULL_SEASON,
        mode: PeriodMode = PeriodMode.DEVELOPMENT_PACKAGE,
        manual_start_date: date | None = None,
        custom_end_date: date | None = None,
        config: FMDEV2Config | None = None,
        provider: LiveGameDataProvider | None = None,
        cancel_cb: Callable[[], bool] | None = None,
        progress_cb: Callable[[int, str], None] | None = None,
    ) -> V2PreviewBundle:
        """Stateless live FM27 preview (requires ZERO SQLite DB, career tracking, or snapshots)."""
        return self.preview_live(
            package=package,
            mode=mode,
            manual_start_date=manual_start_date,
            custom_end_date=custom_end_date,
            config=config,
            provider=provider,
            cancel_cb=cancel_cb,
            progress_cb=progress_cb,
        )

    def apply_live_stateless(
        self,
        bundle: V2PreviewBundle,
        *,
        user_confirmed: bool,
        excluded_uids: set[int] | None = None,
        writer: LiveFM27PAWriter | None = None,
    ) -> LivePAWriteReport:
        """Stateless PA-only live apply with UID/CA/PA/session verification & double-click lock."""
        if not user_confirmed:
            raise PermissionError("Canlı oyuna PA yazmak için açık kullanıcı onayı gereklidir.")
        if bundle.source_kind != "live" or bundle.live_status is None or not bundle.live_status.session_token:
            raise ValueError("Canlı yazma için geçerli canlı önizleme ve oturum kimliği gereklidir.")

        self._acquire_tx(bundle.tx_token)
        succeeded = False
        lw = writer or LiveFM27PAWriter()
        try:
            excl = excluded_uids or set()
            edits = [
                LivePAUpdateTarget(
                    uid=e.uid,
                    name=e.name,
                    expected_ca=e.ca,
                    expected_old_pa=e.old_pa,
                    new_pa=e.new_pa,
                )
                for e in bundle.package_result.evaluations
                if e.final_delta_pa != 0 and e.old_pa is not None and e.new_pa is not None and e.uid not in excl
            ]
            if getattr(getattr(bundle.package_result, "plan", None), "blocked_by_default", False):
                raise ValueError("Doğrulanmış dönem verisi yok.")
            report = lw.apply_pa_updates(
                edits,
                expected_session_token=bundle.live_status.session_token,
                expected_game_date=bundle.game_date,
                user_confirmed=True,
            )
            succeeded = bool(report.applied_count or report.failed_count)
            if report.status_code != "TAMAMLANDI" or report.failed_count or report.skipped_count:
                raise RuntimeError(f"{report.status_code}: {report.message} (başarısız: {report.failed_count})")
            succeeded = True
            return report
        finally:
            if writer is None:
                lw.close()
            self._release_tx(bundle.tx_token, succeeded)

    def _compute_fingerprint(self, loaded: LoadedSaveData, source_kind: str) -> str:
        h = hashlib.sha256()
        h.update(f"{source_kind}|{loaded.metadata.game_date.isoformat()}|{len(loaded.players)}".encode("utf-8"))
        for p in loaded.players[:50]:
            h.update(f"|{p.uid}:{p.ca}:{p.pa}".encode("utf-8"))
        return h.hexdigest()[:24]

    def _derive_career_id(self, loaded: LoadedSaveData, source_kind: str, label: str) -> tuple[str, str]:
        h = hashlib.sha256(f"{label}|{loaded.metadata.db_version}".encode("utf-8")).hexdigest()[:16]
        return f"career_v2_{h}", f"{source_kind}_main"

    def preview_offline(
        self,
        save_path: str | Path,
        *,
        package: DevelopmentPackage = DevelopmentPackage.FULL_SEASON,
        mode: PeriodMode = PeriodMode.DEVELOPMENT_PACKAGE,
        manual_start_date: date | None = None,
        custom_end_date: date | None = None,
        config: FMDEV2Config | None = None,
    ) -> V2PreviewBundle:
        sp = Path(save_path).resolve()
        loaded = SaveReader(sp).load_all()
        career_label = sp.stem
        career_id, branch_id = self._derive_career_id(loaded, "offline", career_label)
        last_dt_s = self.store.get_last_committed_date(career_id, branch_id) if self.store is not None else None
        last_dt = date.fromisoformat(last_dt_s[:10]) if last_dt_s else None

        res = run_v2_package(
            loaded,
            package=package,
            mode=mode,
            manual_start_date=manual_start_date,
            custom_end_date=custom_end_date,
            config=config,
            last_committed_date=last_dt,
            match_stats_player_pct=5.0,
        )
        return V2PreviewBundle(
            tx_token=f"tx_{uuid.uuid4().hex[:14]}",
            source_kind="offline",
            source_path=sp,
            career_id=career_id,
            branch_id=branch_id,
            career_label=career_label,
            game_version=f"FM27 {loaded.metadata.build}",
            game_date=loaded.metadata.game_date,
            total_players=len(loaded.players),
            data_fingerprint=self._compute_fingerprint(loaded, "offline"),
            loaded=loaded,
            live_status=None,
            package_result=res,
        )

    def preview_live(
        self,
        *,
        package: DevelopmentPackage = DevelopmentPackage.FULL_SEASON,
        mode: PeriodMode = PeriodMode.DEVELOPMENT_PACKAGE,
        manual_start_date: date | None = None,
        custom_end_date: date | None = None,
        config: FMDEV2Config | None = None,
        provider: LiveGameDataProvider | None = None,
        cancel_cb: Callable[[], bool] | None = None,
        progress_cb: Callable[[int, str], None] | None = None,
    ) -> V2PreviewBundle:
        prov = provider or LiveGameDataProvider()
        try:
            loaded = prov.load_all(cancel_cb=cancel_cb, progress_cb=progress_cb)
            st = getattr(prov, "last_status", None) or prov.probe_status()
            if st.status_code != "HAZIR" or st.game_date != loaded.metadata.game_date:
                raise RuntimeError("OTURUM_DEGISTI")
        finally:
            if provider is None:
                prov.reader.close()
        if cancel_cb and cancel_cb():
            raise RuntimeError("IPTAL_EDILDI")
        if progress_cb:
            progress_cb(88, "analyzing")

        # Reuse single-pass injury data collected by prov (ZERO redundant reader or player loops!)
        active_inj: dict[int, list[tuple[date, date]]] = dict(getattr(prov, "last_active_injuries", {}) or {})
        unver_inj_uids: set[int] = set(getattr(prov, "last_unverified_injury_uids", set()) or set())
        inj_verified = bool(getattr(prov, "last_injury_verified", True))

        career_label = f"Canlı Kariyer ({st.profile.name if st.profile else 'FM27'})"
        career_id, branch_id = self._derive_career_id(loaded, "live", career_label)
        last_dt_s = self.store.get_last_committed_date(career_id, branch_id) if self.store is not None else None
        last_dt = date.fromisoformat(last_dt_s[:10]) if last_dt_s else None

        t_an0 = time.perf_counter()
        res = run_v2_package(
            loaded,
            package=package,
            mode=mode,
            manual_start_date=manual_start_date,
            custom_end_date=custom_end_date,
            config=config,
            active_injuries_raw=active_inj,
            unverified_injury_uids=unver_inj_uids,
            injury_data_verified=inj_verified,
            last_committed_date=last_dt,
            match_stats_player_pct=0.0,
        )
        analysis_sec = round(time.perf_counter() - t_an0, 3)

        ver_str = f"FM27 {st.profile.name} ({st.profile.storefront})" if st.profile else "FM27 Live"
        rstats = dict(getattr(prov, "last_read_stats", {}) or {})
        dsources = dict(getattr(prov, "last_data_sources", {}) or {})
        s = res.summary
        telemetry: dict[str, Any] = {
            "data_sources": dsources,
            "player_read_summary": {
                "scanned": rstats.get("scanned", len(loaded.players)),
                "valid": rstats.get("valid", len(loaded.players)),
                "skipped_rtti": rstats.get("skipped_rtti", 0),
                "skipped_invalid": rstats.get("skipped_invalid", 0),
                "duplicate_uid": rstats.get("duplicate_uid", 0),
            },
            "stats_coverage": {
                "current_season_league": rstats.get("with_league_stats", 0),
                "current_season_cup": rstats.get("with_cup_stats", 0),
                "current_season_continental": rstats.get("with_cont_stats", 0),
                "current_season_overall": rstats.get("with_overall_stats", 0),
                "history_players": rstats.get("history_players_with_history", 0),
                "history_rows": rstats.get("history_total_rows", len(loaded.season_history_rows)),
                "seasons_evaluated": list(res.seasons_evaluated),
            },
            "injury_coverage": {
                "active_injury_players": rstats.get("active_injury_players", len(active_inj)),
                "past_injury_players": rstats.get("past_injury_players", 0),
                "unverified_injury_players": rstats.get("unverified_injury_players", len(unver_inj_uids)),
                "injury_data_verified": inj_verified,
            },
            "timing": {
                "data_collection_seconds": float(getattr(prov, "last_collection_seconds", 0.0) or 0.0),
                "analysis_seconds": analysis_sec,
            },
            "evaluation_scope": {
                "selected_package": package.value,
                "effective_cap": res.plan.package_max_cap,
                "reliability": res.plan.reliability.value,
                "uses_ongoing_season": res.plan.uses_ongoing_season,
                "seasons_evaluated": list(res.seasons_evaluated),
                "missing_data_notes": list(res.plan.missing_data_notes),
            },
            "aggregate_pa_summary": {
                "total_players": s.get("total_players", len(loaded.players)),
                "evaluated": s.get("evaluated", 0),
                "up": s.get("up", 0),
                "down": s.get("down", 0),
                "unchanged": s.get("unchanged", 0),
                "skipped": s.get("skipped", 0),
                "total_gained": s.get("total_gained", 0),
                "total_lost": s.get("total_lost", 0),
                "net_pa": s.get("net_pa", 0),
            },
            "live_write_lock": {
                "live_write_verified": bool(st.profile and st.profile.live_write_verified),
                "live_write_enabled": bool(st.profile and st.profile.live_write_enabled),
                "apply_locked": not bool(st.profile and st.profile.live_write_enabled),
                "rollback_locked": not bool(st.profile and st.profile.live_write_enabled),
            },
        }
        return V2PreviewBundle(
            tx_token=f"tx_{uuid.uuid4().hex[:14]}",
            source_kind="live",
            source_path=None,
            career_id=career_id,
            branch_id=branch_id,
            career_label=career_label,
            game_version=ver_str,
            game_date=loaded.metadata.game_date,
            total_players=len(loaded.players),
            data_fingerprint=self._compute_fingerprint(loaded, "live"),
            loaded=loaded,
            live_status=st,
            package_result=res,
            telemetry=telemetry,
        )

    def _acquire_tx(self, tx_token: str) -> None:
        """Prevent accidental technical double-click / double-write of the SAME preview token."""
        with self._lock:
            if tx_token in self._completed_tx_tokens or tx_token in self._inflight_tx_tokens:
                raise RuntimeError(
                    "Bu önizleme işlemi zaten uygulandı veya halen uygulanıyor (çift tıklama koruması). "
                    "Aynı paketi tekrar uygulamak için yeni bir önizleme başlatın."
                )
            self._inflight_tx_tokens.add(tx_token)

    def _release_tx(self, tx_token: str, succeeded: bool) -> None:
        with self._lock:
            self._inflight_tx_tokens.discard(tx_token)
            if succeeded:
                self._completed_tx_tokens.add(tx_token)

    def apply_offline(
        self,
        bundle: V2PreviewBundle,
        output_path: str | Path,
        *,
        excluded_uids: set[int] | None = None,
    ) -> tuple[str, PARewriteReport]:
        """Apply previewed v2.0 PA-only changes to a NEW offline `.fm` copy (never overwrites original)."""
        if bundle.source_kind != "offline" or bundle.source_path is None:
            raise ValueError("Offline yazma için offline önizleme paketi gereklidir.")
        out_p = Path(output_path).resolve()
        if out_p == bundle.source_path.resolve():
            raise ValueError("Orijinal kayıt dosyasının üzerine yazılamaz; yeni bir dosya adı seçin.")

        self._acquire_tx(bundle.tx_token)
        succeeded = False
        try:
            excl = excluded_uids or set()
            edits = [
                PAEdit(uid=e.uid, new_pa=e.new_pa, expected_unique_id=e.unique_id, reason=e.reason)
                for e in bundle.package_result.evaluations
                if e.final_delta_pa != 0 and e.new_pa is not None and e.uid not in excl
            ]
            report = write_pa_edits(bundle.source_path, out_p, edits)

            s_yr = bundle.package_result.seasons_evaluated[-1] if bundle.package_result.seasons_evaluated else bundle.game_date.year
            run_id = self.store.commit_run(
                career_id=bundle.career_id,
                branch_id=bundle.branch_id,
                season_year=s_yr,
                period_key=f"{bundle.package_result.plan.package.value}_{bundle.game_date.isoformat()}",
                source_kind="offline",
                game_date=bundle.game_date.isoformat(),
                data_fingerprint=bundle.data_fingerprint,
                cfg=bundle.package_result.config,
                evaluations=[e for e in bundle.package_result.evaluations if e.uid not in excl],
                next_states={},
                allow_repeat=True,
                run_id_override=bundle.tx_token,
            )
            succeeded = True
            return run_id, report
        finally:
            self._release_tx(bundle.tx_token, succeeded)

    def apply_live(
        self,
        bundle: V2PreviewBundle,
        *,
        user_confirmed: bool,
        excluded_uids: set[int] | None = None,
        writer: LiveFM27PAWriter | None = None,
    ) -> tuple[str, LivePAWriteReport]:
        """Apply previewed v2.0 PA-only changes to active FM27 session with strict safety checks."""
        if not user_confirmed:
            raise PermissionError("Canlı oyuna PA yazmak için açık kullanıcı onayı gereklidir.")
        if bundle.source_kind != "live" or bundle.live_status is None or not bundle.live_status.session_token:
            raise ValueError("Canlı yazma için canlı önizleme paketi ve oturum kimliği gereklidir.")

        self._acquire_tx(bundle.tx_token)
        succeeded = False
        lw = writer or LiveFM27PAWriter()
        try:
            excl = excluded_uids or set()
            edits = [
                LivePAUpdateTarget(
                    uid=e.uid,
                    name=e.name,
                    expected_ca=e.ca,
                    expected_old_pa=e.old_pa,
                    new_pa=e.new_pa,
                )
                for e in bundle.package_result.evaluations
                if e.final_delta_pa != 0 and e.old_pa is not None and e.new_pa is not None and e.uid not in excl
            ]
            report = lw.apply_pa_updates(
                edits,
                expected_session_token=bundle.live_status.session_token,
                expected_game_date=bundle.game_date,
                user_confirmed=True,
            )
            succeeded = bool(report.applied_count or report.failed_count)
            if report.status_code != "TAMAMLANDI" or report.failed_count or report.skipped_count:
                raise RuntimeError(f"{report.status_code}: {report.message} (başarısız: {report.failed_count})")

            s_yr = bundle.package_result.seasons_evaluated[-1] if bundle.package_result.seasons_evaluated else bundle.game_date.year
            run_id = self.store.commit_run(
                career_id=bundle.career_id,
                branch_id=bundle.branch_id,
                season_year=s_yr,
                period_key=f"{bundle.package_result.plan.package.value}_{bundle.game_date.isoformat()}",
                source_kind="live",
                game_date=bundle.game_date.isoformat(),
                data_fingerprint=bundle.data_fingerprint,
                cfg=bundle.package_result.config,
                evaluations=[e for e in bundle.package_result.evaluations if e.uid not in excl],
                next_states={},
                allow_repeat=True,
                run_id_override=bundle.tx_token,
            )
            succeeded = True
            return run_id, report
        finally:
            if writer is None:
                lw.close()
            self._release_tx(bundle.tx_token, succeeded)
