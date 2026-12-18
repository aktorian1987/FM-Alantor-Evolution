"""Controlled Live PA-Only Memory Writer & Safe Rollback Engine (FMD-009, GPL-3.0).

HARD SAFETY INVARIANTS:
  1. Writes ONLY the 2-byte `i16` Potential Ability field (`player_addr + 0x266`).
  2. NEVER writes to Current Ability (`+0x264`), player attributes (`+0x15F..+0x194`),
     or any other field.
  3. Requires explicit `user_confirmed=True` — never executes automatically.
  4. Refuses to write on unrecognized/unverified FM27 builds (`DESTEKLENMEYEN_SURUM`).
  5. Refuses to write if `session_token` changed since analysis (game advanced,
     career switched, or FM27 closed).
  6. Pre-write per-player verification: MSVC RTTI (`ACTUAL_PLAYER` or
     `ACTUAL_PLAYER_AND_NON_PLAYER`), `unique_id`, `current_ca`, `expected_old_pa`
     (`1..200`), `new_pa >= current_ca`, `1 <= new_pa <= 200`.
  7. Post-write immediate readback verification: `CA` unchanged, `PA == new_pa`,
     and full attribute block (`+0x15F..+0x194`) byte-for-byte identical.
  8. Safe Rollback: restores `old_pa` ONLY when session, RTTI, UID, and current
     `PA == applied_new_pa` are all verified.
"""
from __future__ import annotations

import ctypes
import ctypes.wintypes as wt
import struct
import time
from dataclasses import dataclass, field
from datetime import date
from typing import Protocol

from fmde.live_memory import (
    decode_fm_date,
    DUAL_PLAYER_RTTI_CLASS,
    PLAYER_RTTI_CLASS,
    LiveConnectionError,
    LiveFM27Reader,
    LiveSessionStatus,
    Win32ReadOnlyMemoryBackend,
)
from fmde.live_profiles import LiveBuildProfile, LiveObjectLayout, load_object_layout, load_windows_profiles

PROCESS_VM_READ = 0x0010
PROCESS_VM_WRITE = 0x0020
PROCESS_VM_OPERATION = 0x0008
PROCESS_QUERY_INFORMATION = 0x0400

ATTR_BLOCK_START = 0x15F
ATTR_BLOCK_LEN = 0x194 - 0x15F + 1  # 54 bytes covering all 54 FM27 attributes


@dataclass(frozen=True, slots=True)
class LivePAUpdateTarget:
    uid: int
    name: str
    expected_ca: int
    expected_old_pa: int
    new_pa: int


@dataclass(frozen=True, slots=True)
class LivePAUpdateItemResult:
    uid: int
    name: str
    old_pa: int
    new_pa: int
    status: str  # "APPLIED", "SKIPPED", "FAILED"
    reason: str
    player_addr: int | None = None


@dataclass
class LivePAWriteReport:
    status_code: str  # "TAMAMLANDI", "KISMEN_BASARISIZ", "BASARISIZ", "OTURUM_DEGISTI", "DESTEKLENMEYEN_SURUM"
    message: str
    build_name: str
    session_token: str
    requested_count: int
    applied_count: int
    skipped_count: int
    failed_count: int
    ca_unchanged_verified: bool
    attributes_unchanged_verified: bool
    elapsed_seconds: float
    items: list[LivePAUpdateItemResult] = field(default_factory=list)


@dataclass
class LivePARollbackReport:
    status_code: str  # "GERI_ALINDI", "KISMEN_GERI_ALINDI", "GERI_ALMA_REDDEDILDI"
    message: str
    requested_count: int
    restored_count: int
    skipped_count: int
    failed_count: int
    items: list[LivePAUpdateItemResult] = field(default_factory=list)


class WritableMemoryBackend(Protocol):
    """Memory backend supporting both read and controlled 2-byte PA writes."""

    def find_fm_process(self) -> tuple[int, str] | None: ...
    def open_readonly(self, pid: int) -> None: ...
    def open_readwrite(self, pid: int) -> None: ...
    def close(self) -> None: ...
    def find_module(self, pid: int, module_name: str) -> tuple[int, int] | None: ...
    def read_bytes(self, address: int, size: int) -> bytes | None: ...
    def write_bytes(self, address: int, data: bytes) -> bool: ...


class Win32ReadWriteMemoryBackend(Win32ReadOnlyMemoryBackend):
    """Real Windows Read/Write backend; write handle is opened ONLY during confirmed PA write."""

    def __init__(self) -> None:
        super().__init__()
        self._kernel32.WriteProcessMemory.argtypes = [
            wt.HANDLE, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_size_t, ctypes.POINTER(ctypes.c_size_t),
        ]
        self._kernel32.WriteProcessMemory.restype = wt.BOOL

    def open_readwrite(self, pid: int) -> None:
        self.close()
        flags = PROCESS_VM_READ | PROCESS_VM_WRITE | PROCESS_VM_OPERATION | PROCESS_QUERY_INFORMATION
        handle = self._kernel32.OpenProcess(flags, False, pid)
        if not handle:
            err = ctypes.get_last_error()
            raise LiveConnectionError(
                "ERISIM_REDDEDILDI",
                f"FM27 sürecine (PID {pid}) yazma erişimi sağlanamadı (Win32 hata kodu: {err}).",
            )
        self._handle = int(handle)

    def write_bytes(self, address: int, data: bytes) -> bool:
        # Hard guard: FMDE Live ONLY ever writes 2 bytes (i16 PA)!
        if len(data) != 2:
            raise ValueError(f"Güvenlik ihlali: FMDE Live yalnızca 2 baytlık PA yazabilir (istenen: {len(data)} bayt).")
        if not self._handle or address < 0x10000 or address >= 0x0000800000000000:
            return False
        buf = (ctypes.c_ubyte * 2).from_buffer_copy(data)
        written = ctypes.c_size_t(0)
        ok = self._kernel32.WriteProcessMemory(
            self._handle, ctypes.c_void_p(address), buf, 2, ctypes.byref(written)
        )
        return bool(ok and written.value == 2)


class LiveFM27PAWriter:
    """Controlled PA-only writer and rollback engine for a running FM27 session."""

    def __init__(
        self,
        backend: WritableMemoryBackend | None = None,
        profiles: list[LiveBuildProfile] | None = None,
        layout: LiveObjectLayout | None = None,
        verify_rtti: bool = True,
    ) -> None:
        self.backend: WritableMemoryBackend = backend or Win32ReadWriteMemoryBackend()
        self.profiles = profiles if profiles is not None else load_windows_profiles()
        self.layout = layout or load_object_layout()
        self.verify_rtti = verify_rtti or isinstance(self.backend, Win32ReadWriteMemoryBackend)
        self._reader = LiveFM27Reader(backend=self.backend, profiles=self.profiles, layout=self.layout)

    def close(self) -> None:
        self.backend.close()

    def _session_valid(self, st: LiveSessionStatus) -> bool:
        """Check the open handle without reopening it during a write batch."""
        if not st.game_date or not st.session_token or not st.profile or not st.module_base:
            return False
        if st.player_bounds is None:
            return not isinstance(self.backend, Win32ReadWriteMemoryBackend)
        base, profile = st.module_base, st.profile
        if not profile.current_date_rva or not profile.game_ui_rva or st.game_ui_loads is None:
            return False
        gui = self._reader._read_u64(base + profile.game_ui_rva)
        return bool(gui and self._reader._read_u64(gui + self.layout.game_ui_loads) == st.game_ui_loads
                    and decode_fm_date(self.backend.read_bytes(base + profile.current_date_rva, 4) or b"") == st.game_date
                    and self.backend.read_bytes(base + profile.players_rva, 16) == struct.pack("<QQ", *st.player_bounds))

    def _locate_player_addresses(
        self, status: LiveSessionStatus, wanted_uids: set[int]
    ) -> dict[int, tuple[int, int]]:
        """Single-pass scan returning `unique_id -> (player_addr, person_shift)` (0 on duplicate)."""
        assert status.module_base is not None and status.profile is not None
        lo = self.layout
        if (lo.player_ca, lo.player_pa, lo.player_uid, lo.player_person_shift_dual) != (0x264, 0x266, 0x294, 0xF8):
            raise LiveConnectionError("GECERSIZ_PROFIL", "PA yerleşimi doğrulanamadı.")
        pair = self.backend.read_bytes(status.module_base + status.profile.players_rva, 16)
        if not pair:
            raise LiveConnectionError("BAGLANTI_KESILDI", "Oyuncu dizisi okunamadı.")
        begin, end = struct.unpack("<QQ", pair)
        if not 0x10000 <= begin < end < 2**47 or begin % 8 or end % 8 or end - begin > 16_000_000:
            raise LiveConnectionError("BAGLANTI_KESILDI", "Oyuncu dizisi sınırları geçersiz.")
        ptr_bytes = self.backend.read_bytes(begin, end - begin)
        if not ptr_bytes:
            raise LiveConnectionError("BAGLANTI_KESILDI", "Oyuncu işaretçileri okunamadı.")

        lo = self.layout
        found: dict[int, tuple[int, int]] = {}
        duplicates: set[int] = set()
        for i in range(len(ptr_bytes) // 8):
            addr = struct.unpack_from("<Q", ptr_bytes, i * 8)[0]
            if not 0x10000 <= addr < 2**47 or addr % 8:
                continue
            shift = 0
            if self.verify_rtti and status.size_of_image:
                cls = self._reader._read_rtti(addr, status.module_base, status.size_of_image)
                if cls == PLAYER_RTTI_CLASS:
                    shift = 0
                elif cls == DUAL_PLAYER_RTTI_CLASS:
                    shift = lo.player_person_shift_dual
                else:
                    continue
            uid = self._reader._read_u32(addr + lo.player_uid + shift)
            if uid is None or uid not in wanted_uids:
                continue
            if uid in found:
                duplicates.add(uid)
            else:
                found[uid] = (addr, shift)
        for dup in duplicates:
            found.pop(dup, None)
        return found

    def apply_pa_updates(
        self,
        targets: list[LivePAUpdateTarget],
        *,
        expected_session_token: str,
        expected_game_date: date | None = None,
        user_confirmed: bool = False,
    ) -> LivePAWriteReport:
        """Apply PA-only updates to the running FM27 process with full pre/post verification."""
        if not user_confirmed:
            raise PermissionError("Canlı PA yazma işlemi için açık kullanıcı onayı (user_confirmed=True) zorunludur.")

        t0 = time.perf_counter()
        st = self._reader.probe_status()
        if st.status_code != "HAZIR" or st.profile is None or st.pid is None:
            return LivePAWriteReport(
                status_code=st.status_code,
                message=st.message,
                build_name=st.profile.name if st.profile else "unknown",
                session_token=st.session_token or "",
                requested_count=len(targets),
                applied_count=0,
                skipped_count=0,
                failed_count=len(targets),
                ca_unchanged_verified=True,
                attributes_unchanged_verified=True,
                elapsed_seconds=round(time.perf_counter() - t0, 3),
            )
        if not st.profile.live_write_enabled:
            return LivePAWriteReport(
                status_code="CANLI_YAZMA_KAPALI_BETA",
                message=(
                    f"{st.profile.name} için canlı PA yazma güvenlik nedeniyle kapalıdır "
                    "(yazma izni kapalı profil)."
                ),
                build_name=st.profile.name,
                session_token=st.session_token or "",
                requested_count=len(targets),
                applied_count=0,
                skipped_count=0,
                failed_count=len(targets),
                ca_unchanged_verified=True,
                attributes_unchanged_verified=True,
                elapsed_seconds=round(time.perf_counter() - t0, 3),
            )
        if st.session_token != expected_session_token:
            return LivePAWriteReport(
                status_code="OTURUM_DEGISTI",
                message=(
                    "Analizden sonra oyun ilerletilmiş veya aktif kariyer değişmiş. "
                    "Güvenlik gereği eski önizleme iptal edildi; lütfen yeniden analiz edin."
                ),
                build_name=st.profile.name,
                session_token=st.session_token or "",
                requested_count=len(targets),
                applied_count=0,
                skipped_count=0,
                failed_count=len(targets),
                ca_unchanged_verified=True,
                attributes_unchanged_verified=True,
                elapsed_seconds=round(time.perf_counter() - t0, 3),
            )
        if expected_game_date is not None and st.game_date != expected_game_date:
            return LivePAWriteReport(
                status_code="OTURUM_DEGISTI",
                message=(
                    f"Analizden sonra oyun tarihi değişmiş "
                    f"(beklenen: {expected_game_date.isoformat()}, güncel: {st.game_date.isoformat() if st.game_date else '-'}). "
                    "Güvenlik gereği yazma engellendi; lütfen yeniden analiz edin."
                ),
                build_name=st.profile.name,
                session_token=st.session_token or "",
                requested_count=len(targets),
                applied_count=0,
                skipped_count=0,
                failed_count=len(targets),
                ca_unchanged_verified=True,
                attributes_unchanged_verified=True,
                elapsed_seconds=round(time.perf_counter() - t0, 3),
            )

        # Open read-write handle ONLY after session & build verification passes
        self.backend.open_readwrite(st.pid)
        lo = self.layout
        wanted = {t.uid for t in targets}
        addr_map = self._locate_player_addresses(st, wanted)

        items: list[LivePAUpdateItemResult] = []
        applied = skipped = failed = 0
        ca_all_ok = True
        attr_all_ok = True

        if len(wanted) != len(targets) or wanted != addr_map.keys():
            return LivePAWriteReport("BASARISIZ", "Eksik veya mükerrer oyuncu.", st.profile.name,
                                     st.session_token or "", len(targets), 0, 0, len(targets), False, False, 0)
        for tgt in targets:
            if failed:
                skipped += 1
                items.append(LivePAUpdateItemResult(tgt.uid, tgt.name, tgt.expected_old_pa, tgt.new_pa,
                                                    "SKIPPED", "İşlem durduruldu"))
                continue
            if not 1 <= tgt.expected_ca <= 200 or tgt.new_pa < 1 or tgt.new_pa > 200 or tgt.expected_old_pa < 1 or tgt.expected_old_pa > 200:
                skipped += 1
                items.append(LivePAUpdateItemResult(tgt.uid, tgt.name, tgt.expected_old_pa, tgt.new_pa, "SKIPPED", "geçersiz veya özel PA aralığı"))
                continue
            if tgt.new_pa < tgt.expected_ca:
                skipped += 1
                items.append(LivePAUpdateItemResult(tgt.uid, tgt.name, tgt.expected_old_pa, tgt.new_pa, "SKIPPED", "yeni PA mevcut CA altında olamaz"))
                continue
            loc = addr_map.get(tgt.uid)
            if loc is None:
                failed += 1
                items.append(LivePAUpdateItemResult(tgt.uid, tgt.name, tgt.expected_old_pa, tgt.new_pa, "FAILED", "oyuncu bellekte bulunamadı veya mükerrer"))
                continue

            addr, shift = loc
            # Re-verify UID, CA, PA, and snapshot attribute block immediately before write
            uid_now = self._reader._read_u32(addr + lo.player_uid + shift)
            capa_before = self.backend.read_bytes(addr + lo.player_ca, 4)
            attrs_before = self.backend.read_bytes(addr + ATTR_BLOCK_START, ATTR_BLOCK_LEN)
            if uid_now != tgt.uid or not capa_before or not attrs_before or not self._session_valid(st):
                failed += 1
                items.append(LivePAUpdateItemResult(tgt.uid, tgt.name, tgt.expected_old_pa, tgt.new_pa, "FAILED", "yazma öncesi kimlik/bellek doğrulaması başarısız", addr))
                continue

            ca_now, pa_now = struct.unpack("<Hh", capa_before)
            if ca_now != tgt.expected_ca or pa_now != tgt.expected_old_pa:
                skipped += 1
                items.append(LivePAUpdateItemResult(
                    tgt.uid, tgt.name, tgt.expected_old_pa, tgt.new_pa, "SKIPPED",
                    f"bellek değeri değişmiş (CA={ca_now}/{tgt.expected_ca}, PA={pa_now}/{tgt.expected_old_pa})", addr
                ))
                continue
            if tgt.new_pa < ca_now:
                skipped += 1
                items.append(LivePAUpdateItemResult(tgt.uid, tgt.name, pa_now, tgt.new_pa, "SKIPPED", "yeni PA güncel CA altında", addr))
                continue

            # WRITE ONLY 2 BYTES AT `addr + player_pa` (0x266)
            ok_w = self.backend.write_bytes(addr + lo.player_pa, struct.pack("<h", tgt.new_pa))
            if not ok_w:
                ca_all_ok = attr_all_ok = False
                failed += 1
                items.append(LivePAUpdateItemResult(tgt.uid, tgt.name, pa_now, tgt.new_pa, "FAILED", "WriteProcessMemory reddedildi", addr))
                continue

            # Post-write immediate readback verification (PA == new_pa, CA unchanged, attributes unchanged)
            capa_after = self.backend.read_bytes(addr + lo.player_ca, 4)
            attrs_after = self.backend.read_bytes(addr + ATTR_BLOCK_START, ATTR_BLOCK_LEN)
            if (not capa_after or not attrs_after or not self._session_valid(st)
                    or self._reader._read_u32(addr + lo.player_uid + shift) != tgt.uid):
                ca_all_ok = attr_all_ok = False
                failed += 1
                items.append(LivePAUpdateItemResult(tgt.uid, tgt.name, pa_now, tgt.new_pa, "FAILED", "yazma sonrası geri okuma başarısız", addr))
                continue
            ca_after, pa_after = struct.unpack("<Hh", capa_after)
            if ca_after != ca_now:
                ca_all_ok = False
            if attrs_after != attrs_before:
                attr_all_ok = False
            if pa_after != tgt.new_pa or ca_after != ca_now or attrs_after != attrs_before:
                failed += 1
                items.append(LivePAUpdateItemResult(tgt.uid, tgt.name, pa_now, tgt.new_pa, "FAILED", f"doğrulama uyuşmazlığı (PA={pa_after}, CA={ca_after})", addr))
                continue

            applied += 1
            items.append(LivePAUpdateItemResult(tgt.uid, tgt.name, pa_now, tgt.new_pa, "APPLIED", "PA güncellendi ve doğrulandı", addr))

        elapsed = round(time.perf_counter() - t0, 3)
        if failed == skipped == 0 and applied > 0:
            code = "TAMAMLANDI"
            msg = f"PA güncellemesi tamamlandı: {applied} oyuncu güncellendi (CA ve özellikler %100 korundu, {elapsed}s)."
        elif applied > 0:
            code = "KISMEN_BASARISIZ"
            msg = f"PA güncellemesi kısmen başarısız oldu: {applied} başarılı, {failed} başarısız, {skipped} atlandı."
        else:
            code = "BASARISIZ"
            msg = f"PA güncellemesi uygulanamadı: {failed} başarısız, {skipped} atlandı."

        if failed:
            msg += " Son yazma doğrulanamamış olabilir. Oyunu kaydetmeden önce yedeğinizi kontrol edin."
        return LivePAWriteReport(
            status_code=code,
            message=msg,
            build_name=st.profile.name,
            session_token=st.session_token or "",
            requested_count=len(targets),
            applied_count=applied,
            skipped_count=skipped,
            failed_count=failed,
            ca_unchanged_verified=ca_all_ok,
            attributes_unchanged_verified=attr_all_ok,
            elapsed_seconds=elapsed,
            items=items,
        )

    def rollback_pa_updates(
        self,
        applied_items: list[tuple[int, str, int, int]],  # (uid, name, old_pa, applied_new_pa)
        *,
        expected_session_token: str | None = None,
        user_confirmed: bool = False,
    ) -> LivePARollbackReport:
        """Safely restore previous PA values ONLY when current live PA matches `applied_new_pa`."""
        if not user_confirmed:
            raise PermissionError("Canlı geri alma için açık kullanıcı onayı zorunludur.")

        st = self._reader.probe_status()
        if st.status_code != "HAZIR" or st.profile is None or st.pid is None:
            return LivePARollbackReport("GERI_ALMA_REDDEDILDI", st.message, len(applied_items), 0, 0, len(applied_items))
        if not st.profile.live_write_enabled:
            return LivePARollbackReport(
                "GERI_ALMA_REDDEDILDI",
                f"{st.profile.name} için canlı yazma/geri alma güvenlik nedeniyle kapalıdır (yazma izni kapalı profil).",
                len(applied_items), 0, 0, len(applied_items),
            )
        if not expected_session_token or st.session_token != expected_session_token:
            return LivePARollbackReport(
                "GERI_ALMA_REDDEDILDI",
                "Oturum veya oyun tarihi değiştiği için canlı geri alma güvenlik gereği reddedildi.",
                len(applied_items), 0, 0, len(applied_items),
            )

        self.backend.open_readwrite(st.pid)
        lo = self.layout
        addr_map = self._locate_player_addresses(st, {u for u, _, _, _ in applied_items})

        if len(addr_map) != len(applied_items) or len({x[0] for x in applied_items}) != len(applied_items):
            return LivePARollbackReport("GERI_ALMA_REDDEDILDI", "Eksik veya mükerrer oyuncu.", len(applied_items), 0, 0, len(applied_items))
        restored = skipped = failed = 0
        out_items: list[LivePAUpdateItemResult] = []
        for uid, name, old_pa, applied_new_pa in applied_items:
            if failed:
                skipped += 1
                continue
            loc = addr_map.get(uid)
            if loc is None:
                failed += 1
                out_items.append(LivePAUpdateItemResult(uid, name, applied_new_pa, old_pa, "FAILED", "oyuncu bellekte bulunamadı"))
                continue
            addr, shift = loc
            uid_now = self._reader._read_u32(addr + lo.player_uid + shift)
            capa_now = self.backend.read_bytes(addr + lo.player_ca, 4)
            attrs = self.backend.read_bytes(addr + ATTR_BLOCK_START, ATTR_BLOCK_LEN)
            if uid_now != uid or not capa_now or not attrs or not self._session_valid(st):
                failed += 1
                out_items.append(LivePAUpdateItemResult(uid, name, applied_new_pa, old_pa, "FAILED", "kimlik doğrulanamadı", addr))
                continue
            ca_now, pa_now = struct.unpack("<Hh", capa_now)
            if pa_now != applied_new_pa:
                skipped += 1
                out_items.append(LivePAUpdateItemResult(uid, name, pa_now, old_pa, "SKIPPED", f"mevcut PA ({pa_now}) beklenen ({applied_new_pa}) ile uyuşmuyor", addr))
                continue
            if not 1 <= ca_now <= old_pa <= 200 or not 1 <= applied_new_pa <= 200:
                skipped += 1
                out_items.append(LivePAUpdateItemResult(uid, name, pa_now, old_pa, "SKIPPED", "eski PA güncel CA altında kaldığı için geri alınmadı", addr))
                continue
            if not self.backend.write_bytes(addr + lo.player_pa, struct.pack("<h", old_pa)):
                failed += 1
                out_items.append(LivePAUpdateItemResult(uid, name, pa_now, old_pa, "FAILED", "yazma hatası", addr))
                continue
            pa_check = struct.unpack("<h", self.backend.read_bytes(addr + lo.player_pa, 2) or b"\x00\x00")[0]
            if (pa_check != old_pa or not self._session_valid(st)
                    or self._reader._read_u32(addr + lo.player_uid + shift) != uid
                    or self.backend.read_bytes(addr + lo.player_ca, 4) != struct.pack("<Hh", ca_now, old_pa)
                    or self.backend.read_bytes(addr + ATTR_BLOCK_START, ATTR_BLOCK_LEN) != attrs):
                failed += 1
                out_items.append(LivePAUpdateItemResult(uid, name, pa_now, old_pa, "FAILED", "geri alma doğrulaması başarısız", addr))
                continue
            restored += 1
            out_items.append(LivePAUpdateItemResult(uid, name, applied_new_pa, old_pa, "APPLIED", "eski PA geri yüklendi", addr))

        code = "GERI_ALINDI" if failed == 0 and skipped == 0 else ("KISMEN_GERI_ALINDI" if restored > 0 else "GERI_ALMA_REDDEDILDI")
        msg = f"Canlı geri alma sonucu: {restored} geri yüklendi, {skipped} atlandı, {failed} başarısız."
        return LivePARollbackReport(code, msg, len(applied_items), restored, skipped, failed, out_items)
