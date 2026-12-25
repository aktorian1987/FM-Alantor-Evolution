"""LiveGameDataProvider (Read-Only Prototype for FMD-007).

Conforms to `fmde.data_provider.PlayerDataProvider` so FMDE's shared FMDY PA
algorithm (`fmde.fmdy_pa`, `fmde.fmdy_periodic`) and service layer work
identically across Offline (`.fm` save) and Live (`game_plugin.dll`) sources.

IMPORTANT ARCHITECTURAL FINDING (FMD-007):
  - External read-only memory access (`FMLibreEditor` layout) provides 100% of
    live `ACTUAL_PLAYER` entities (`UID`, `Name`, `DOB/Age`, `Newgen`, `CA`,
    `PA`, `Positions`, `Club`, `Current Date`, `GAME_UI.loads`).
  - External memory editors do NOT map live seasonal/match performance stats
    (`average_rating`, `appearances`, `minutes`, `season_history`).
  - Therefore, `LiveGameDataProvider` supports:
      1) Pure Live read-only mode (live entity snapshot; stats empty unless
         paired with a companion `.fm` save).
      2) Hybrid Live+Save read-only dry-run mode (reads live `UID`/`CA`/`PA`
         from running FM27 memory and joins seasonal/historical performance
         stats from the companion `.fm` save to run the shared FMDY PA engine
         and perform Live-vs-Offline field accuracy comparisons).
  - Live PA writing is intentionally DISABLED in FMD-007 (reserved for FMD-009).
"""
from __future__ import annotations

import hashlib
from dataclasses import dataclass
from datetime import date, timedelta
from pathlib import Path
from typing import Callable

from fmde.career import CareerIdentity
from fmde.data_provider import OfflineSaveDataProvider
from fmde.live_memory import LiveConnectionError, LiveFM27Reader, LiveSessionStatus, MemoryBackend
from fmde.models import PlayerRecord, SaveMetadata
from fmde.save_reader import LoadedSaveData


@dataclass(frozen=True, slots=True)
class LiveOfflineComparisonReport:
    """Field-by-field accuracy & coverage comparison between Live memory and Offline `.fm` save."""

    live_player_count: int
    offline_player_count: int
    matched_uid_count: int
    uid_match_pct: float
    ca_exact_match_count: int
    ca_match_pct: float
    pa_exact_match_count: int
    pa_match_pct: float
    club_match_count: int
    club_match_pct: float
    date_delta_days: int | None
    notes: str


class LiveGameDataProvider:
    """Read-only `PlayerDataProvider` backed by a running FM27 process (`game_plugin.dll`)."""

    source_kind: str = "live_memory"

    def __init__(
        self,
        *,
        backend: MemoryBackend | None = None,
        companion_save_path: str | Path | None = None,
        verify_rtti: bool = True,
    ) -> None:
        self.reader = LiveFM27Reader(backend=backend)
        self.companion_save_path = Path(companion_save_path).resolve() if companion_save_path else None
        self.verify_rtti = verify_rtti
        self.last_status: LiveSessionStatus | None = None
        self.last_read_stats: dict[str, int] = {}
        self.last_data_sources: dict[str, str] = {}
        self.last_active_injuries: dict[int, list[tuple[date, date]]] = {}
        self.last_past_injuries: dict[int, list[tuple[date, date]]] = {}
        self.last_unverified_injury_uids: set[int] = set()
        self.last_injury_verified: bool = False
        self.last_collection_seconds: float = 0.0

    def probe_status(self) -> LiveSessionStatus:
        self.last_status = self.reader.probe_status()
        return self.last_status

    def check_session_still_valid(self, expected_token: str) -> bool:
        """Detect if FM27 closed, loaded a different save, or advanced the date."""
        cur = self.reader.probe_status()
        self.last_status = cur
        return cur.status_code == "HAZIR" and cur.session_token == expected_token

    def fingerprint(self) -> str:
        st = self.last_status or self.probe_status()
        return st.session_token or st.status_code

    def read_metadata(self) -> SaveMetadata:
        st = self.last_status or self.probe_status()
        return SaveMetadata(
            path=Path(f"live://fm27/{st.profile.storefront if st.profile else 'unknown'}/{st.pid or 0}"),
            file_size=st.size_of_image or 0,
            game="FM27",
            build=st.profile.name if st.profile else "unknown",
            build_number=st.link_timestamp or 0,
            db_version=f"live-{st.profile.profile_file}" if st.profile else "live-unknown",
            game_date=st.game_date or date.today(),
            section_count=0,
        )

    def detect_career_and_fixtures(
        self, *, explicit_career_id: str | None = None
    ) -> tuple[CareerIdentity, dict[int, date]]:
        return self.resolve_career_identity(explicit_career_id), {}

    def load_all(
        self,
        cancel_cb: Callable[[], bool] | None = None,
        progress_cb: Callable[[int, str], None] | None = None,
    ) -> LoadedSaveData:
        return self.load_snapshot(cancel_cb=cancel_cb, progress_cb=progress_cb)

    def load_snapshot(
        self,
        cancel_cb: Callable[[], bool] | None = None,
        progress_cb: Callable[[int, str], None] | None = None,
    ) -> LoadedSaveData:
        import time

        t0 = time.perf_counter()
        status = self.probe_status()
        if status.status_code != "HAZIR" or status.profile is None:
            raise LiveConnectionError(status.status_code, status.message)
        if cancel_cb and cancel_cb():
            raise LiveConnectionError("IPTAL_EDILDI", "Canlı okuma kullanıcı tarafından iptal edildi.")

        snap = self.reader.read_full_snapshot_single_pass(
            status,
            verify_rtti=self.verify_rtti,
            include_dual_players=True,
            read_season_stats=True,
            read_per_player_injuries=True,
            cancel_cb=cancel_cb,
            progress_cb=progress_cb,
        )
        live_players = snap.players
        live_stat_rows = snap.stat_rows
        self.last_read_stats = dict(snap.stats)

        season_history_rows: list = []
        season_stats_rows: list = live_stat_rows
        active_club_uids: set[int] = {p.club_uid for p in live_players if p.club_uid is not None}
        club_reputations: dict[int, int] = {
            p.club_uid: p.club_reputation
            for p in live_players
            if p.club_uid is not None and p.club_reputation is not None
        }
        warnings: list[str] = []
        data_sources: dict[str, str] = {
            "players_and_stats": "VERIFIED",
            "playing_history": "UNVERIFIED",
            "active_injuries": "UNVERIFIED",
            "past_injuries": "UNVERIFIED",
        }

        if progress_cb:
            progress_cb(74, "live_read")

        if self.companion_save_path and self.companion_save_path.is_file():
            off = OfflineSaveDataProvider(self.companion_save_path).load_all()
            season_history_rows = off.season_history_rows
            data_sources["playing_history"] = "VERIFIED_COMPANION_SAVE"
            warnings.append(
                "Eşlik eden kayıt sağlandı: mevcut sezon performansı canlı bellekten (+0x108), "
                "geçmiş tamamlanmış sezon geçmişi referans kayıttan okundu."
            )
        else:
            psm_rva, psm_src = self.reader.resolve_player_stats_manager_rva(status)
            if psm_rva is not None:
                live_hist_rows, hist_stats = self.reader.read_playing_history_readonly(
                    status,
                    verify_rtti=self.verify_rtti,
                    precomputed_selectors=snap.history_selectors,
                    resolved_psm_rva=psm_rva,
                )
                season_history_rows = live_hist_rows
                self.last_read_stats.update({f"history_{k}": v for k, v in hist_stats.items()})
                data_sources["playing_history"] = psm_src if live_hist_rows else f"{psm_src}_EMPTY"
            else:
                self.last_read_stats.update({"history_players_with_history": 0, "history_total_rows": 0, "history_lists_total": 0})
                data_sources["playing_history"] = "UNVERIFIED"
            warnings.append(
                f"Tam Canlı Bellek Modu (tek geçişli salt-okunur): geçmiş sezon kaynağı={data_sources['playing_history']}."
            )

        if cancel_cb and cancel_cb():
            raise LiveConnectionError("IPTAL_EDILDI", "Canlı okuma kullanıcı tarafından iptal edildi.")
        if progress_cb:
            progress_cb(82, "live_read")

        # Unified platform-independent active injury standard (`ACTUAL_PLAYER + 0xF8 -> +0x00`),
        # distinguishing verified absence (null/empty holder) from unreadable memory.
        # Legacy `INJURY_MANAGER` reader is preserved for historical sev>=2 protection (`+0xD0`)
        # and as fallback if per-player injury holders are unreadable.
        valid_players = self.last_read_stats.get("valid", 0)
        unreadable_holders = self.last_read_stats.get("injury_holders_unreadable", 0)
        per_player_inj_readable = valid_players > 0 and (unreadable_holders / valid_players) < 0.05

        active_inj: dict[int, list[tuple[date, date]]] = {}
        past_inj: dict[int, list[tuple[date, date]]] = {}
        unver_inj_uids: set[int] = set()
        im_rva, im_src = self.reader.resolve_injury_manager_rva(status)

        if per_player_inj_readable:
            unver_inj_uids.update(getattr(snap, "unreadable_injury_uids", ()))
            active_inj = dict(snap.per_player_active_injuries)
            data_sources["active_injuries"] = "VERIFIED_PLAYER_OBJ"
            self.last_injury_verified = True
        elif im_rva is not None:
            active_inj, _ = self.reader.read_injury_intervals_readonly(
                status,
                verify_rtti=self.verify_rtti,
                precomputed_pidx_to_uid=snap.pidx_to_uid,
                resolved_im_rva=im_rva,
            )
            data_sources["active_injuries"] = im_src
            self.last_injury_verified = True
        else:
            data_sources["active_injuries"] = "UNVERIFIED"
            self.last_injury_verified = False

        # Historical injury records (`INJURY_MANAGER + 0xD0`) remain separate and verified only via INJURY_MANAGER.
        # Report ALL matched historical injury players separately from recent-12m severe (sev>=2) unverified-duration
        # protection so multi-year career history does not inflate current-season `unverified_injury_players`.
        if im_rva is not None:
            hist_recs, _ = self.reader.read_injury_history_readonly(status, resolved_im_rva=im_rva)
            all_past_uids: set[int] = set()
            gdate_ref = status.game_date
            cutoff = (gdate_ref - timedelta(days=365)) if gdate_ref is not None else None
            for r in hist_recs:
                u = snap.pidx_to_uid.get(r.player_row_id)
                if u is None:
                    continue
                all_past_uids.add(u)
                if r.severity_code >= 2:
                    if cutoff is None or r.injury_date is None or (cutoff <= r.injury_date <= gdate_ref):
                        unver_inj_uids.add(u)
            data_sources["past_injuries"] = im_src if hist_recs else "UNVERIFIED"
            self.last_read_stats["past_injury_players"] = len(all_past_uids)
        else:
            data_sources["past_injuries"] = "UNVERIFIED"
            self.last_read_stats["past_injury_players"] = 0

        self.last_read_stats["active_injury_players"] = len(active_inj)
        self.last_read_stats["unverified_injury_players"] = len(unver_inj_uids)
        self.last_active_injuries = active_inj
        self.last_past_injuries = past_inj
        self.last_unverified_injury_uids = unver_inj_uids
        self.last_data_sources = data_sources
        self.last_collection_seconds = round(time.perf_counter() - t0, 3)

        if not status.game_date or not status.session_token or not self.check_session_still_valid(status.session_token):
            raise LiveConnectionError("OTURUM_DEGISTI", "Okuma sırasında oturum değişti.")
        gdate = status.game_date
        meta = SaveMetadata(
            path=Path(f"live://fm27/{status.profile.storefront}/{status.pid}"),
            file_size=status.size_of_image or 0,
            game="FM27",
            build=status.profile.name,
            build_number=status.link_timestamp or 0,
            db_version=f"live-{status.profile.profile_file}",
            game_date=gdate,
            section_count=0,
        )
        return LoadedSaveData(
            metadata=meta,
            players=live_players,
            players_by_uid={p.uid: p for p in live_players},
            active_club_uids=active_club_uids,
            club_reputations=club_reputations,
            season_history_rows=season_history_rows,
            season_stats_rows=season_stats_rows,
            warnings=warnings,
        )

    def load_match_stats(self) -> list:
        if self.companion_save_path and self.companion_save_path.is_file():
            return OfflineSaveDataProvider(self.companion_save_path).load_match_stats()
        return []

    def resolve_career_identity(self, explicit_career_id: str | None = None) -> CareerIdentity:
        if explicit_career_id:
            return CareerIdentity(
                career_id=explicit_career_id,
                source="explicit_override",
                manager_staff_uid=None,
                manager_name=None,
                managed_club_name=None,
                game="FM27",
                db_version=self.last_status.profile.name if (self.last_status and self.last_status.profile) else "FM27-Live",
                confidence="explicit",
            )
        if self.companion_save_path and self.companion_save_path.is_file():
            return OfflineSaveDataProvider(self.companion_save_path).resolve_career_identity()
        st = self.last_status or self.probe_status()
        prof_name = st.profile.name if st.profile else "unknown"
        try:
            from fmde.career_identity import (
                CareerFingerprintRegistry,
                default_fmae_data_dir,
                sample_live_native_newgen_anchors,
            )

            anchors = sample_live_native_newgen_anchors(self.reader, st)
            reg = CareerFingerprintRegistry(default_fmae_data_dir() / "career_registry.json")
            res = reg.resolve_or_register(
                anchors,
                profile_name=prof_name,
                game_date_iso=st.game_date.isoformat() if st.game_date else None,
            )
            return CareerIdentity(
                career_id=res.career_id,
                source=res.source,
                manager_staff_uid=None,
                manager_name=None,
                managed_club_name=None,
                game="FM27",
                db_version=prof_name,
                confidence=res.confidence,
            )
        except Exception:
            pass
        sig = f"live|{prof_name}|{st.game_date.isoformat() if st.game_date else 'unknown'}"
        cid = "career_unverified_" + hashlib.sha256(sig.encode("utf-8")).hexdigest()[:12]
        return CareerIdentity(
            career_id=cid,
            source="live_session_signature",
            manager_staff_uid=None,
            manager_name=None,
            managed_club_name=None,
            game="FM27",
            db_version=st.profile.name if st.profile else "FM27-Live",
            confidence="medium",
        )

    def apply_pa_updates(self, updates: dict[int, int], *args, **kwargs):
        raise NotImplementedError(
            "Canlı PA yazma işlemi FMD-007 kapsamında güvenlik gereği KAPALIDIR. "
            "Gerçek canlı yazma FMD-009 aşamasında ayrı test kariyeri ve kullanıcı onayıyla etkinleştirilecektir."
        )


def compare_live_vs_offline(
    live_loaded: LoadedSaveData,
    offline_loaded: LoadedSaveData,
) -> LiveOfflineComparisonReport:
    """Compare live memory player records against an Offline `.fm` save snapshot (keyed by `unique_id`)."""
    live_map = {(p.unique_id or p.uid): p for p in live_loaded.players}
    off_map = {(p.unique_id or p.uid): p for p in offline_loaded.players}
    common_uids = set(live_map.keys()) & set(off_map.keys())
    n_common = len(common_uids)
    ca_ok = pa_ok = club_ok = 0
    for uid in common_uids:
        lp = live_map[uid]
        op = off_map[uid]
        if lp.ca == op.ca:
            ca_ok += 1
        if lp.pa == op.pa:
            pa_ok += 1
        if lp.club_uid == op.club_uid:
            club_ok += 1

    denom_uid = max(1, min(len(live_map), len(off_map)))
    denom_c = max(1, n_common)
    d_delta = (live_loaded.metadata.game_date - offline_loaded.metadata.game_date).days
    note = (
        "Aynı oyun içi tarihte birebir karşılaştırma."
        if d_delta == 0
        else f"Canlı oturum kayıt tarihinden {d_delta:+d} gün farklı; doğal gelişim/transfer farkları beklenir."
    )
    return LiveOfflineComparisonReport(
        live_player_count=len(live_map),
        offline_player_count=len(off_map),
        matched_uid_count=n_common,
        uid_match_pct=round(n_common / denom_uid * 100.0, 2),
        ca_exact_match_count=ca_ok,
        ca_match_pct=round(ca_ok / denom_c * 100.0, 2),
        pa_exact_match_count=pa_ok,
        pa_match_pct=round(pa_ok / denom_c * 100.0, 2),
        club_match_count=club_ok,
        club_match_pct=round(club_ok / denom_c * 100.0, 2),
        date_delta_days=d_delta,
        notes=note,
    )
