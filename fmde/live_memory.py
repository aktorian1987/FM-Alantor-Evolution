"""Strictly Read-Only Windows Live Memory Reader for Football Manager 2027 (FMD-007).

SAFETY INVARIANTS (FMD-007):
  - Opens the FM27 process ONLY with `PROCESS_VM_READ | PROCESS_QUERY_INFORMATION`.
  - NEVER requests `PROCESS_VM_WRITE` or `PROCESS_VM_OPERATION`.
  - NEVER calls `WriteProcessMemory`.
  - NEVER terminates, suspends, or injects into FM27.
  - Refuses to read entity structures on unrecognized `game_plugin.dll` builds.
"""
from __future__ import annotations

import ctypes
import ctypes.wintypes as wt
import struct
from dataclasses import dataclass, field
from datetime import date, timedelta
from pathlib import Path
from typing import Callable, Protocol

from fmde.live_profiles import (
    LiveBuildProfile,
    LiveObjectLayout,
    load_object_layout,
    load_windows_profiles,
    match_build_profile,
)
from fmde.models import PlayerRecord, PosGroup

# Windows API constants (STRICTLY READ-ONLY)
PROCESS_VM_READ = 0x0010
PROCESS_QUERY_INFORMATION = 0x0400
TH32CS_SNAPPROCESS = 0x00000002
TH32CS_SNAPMODULE = 0x00000008
TH32CS_SNAPMODULE32 = 0x00000010
INVALID_HANDLE_VALUE = ctypes.c_void_p(-1).value

FM_PROCESS_NAMES = ("fm.exe", "fm27.exe", "football manager 27.exe")
POSITION_CODES = ("GK", "SW", "DL", "DC", "DR", "DM", "ML", "MC", "MR", "AML", "AMC", "AMR", "ST", "WBL", "WBR")
PLAYER_RTTI_CLASS = ".?AVACTUAL_PLAYER@db@@"
DUAL_PLAYER_RTTI_CLASS = ".?AVACTUAL_PLAYER_AND_NON_PLAYER@db@@"
GAME_UI_RTTI_CLASS = ".?AVGAME_UI@game_plugin@@"


@dataclass(frozen=True, slots=True)
class LiveSeasonStatRow:
    """Normalized live current-season stat row compatible with `fmsave` season_stats_rows."""

    player_uid: int
    kind: str  # "league", "cup", "continental", "international", "overall", "non_competitive"
    starts: int
    substitute_appearances: int
    minutes: int
    rated_appearances: int
    average_rating: float | None
    goals: int
    assists: int
    competition_reference: int | None = None
    club_uid: int | None = None
    club_name: str | None = None


class LiveConnectionError(RuntimeError):
    """Structured Turkish error with status code for live connection failures."""

    def __init__(self, status_code: str, message: str) -> None:
        super().__init__(message)
        self.status_code = status_code
        self.message = message


@dataclass(frozen=True, slots=True)
class LiveSessionStatus:
    """Snapshot of live FM27 process, version, and active career status."""

    status_code: str  # "HAZIR", "OYUN_BULUNAMADI", "AKTIF_KARIYER_YOK", "DESTEKLENMEYEN_SURUM", "BAGLANTI_KESILDI"
    message: str
    pid: int | None = None
    process_name: str | None = None
    module_base: int | None = None
    link_timestamp: int | None = None
    size_of_image: int | None = None
    profile: LiveBuildProfile | None = None
    game_ui_loads: int | None = None
    game_date: date | None = None
    player_count: int = 0
    session_token: str | None = None
    player_bounds: tuple[int, int] | None = None


class MemoryBackend(Protocol):
    """Abstract read-only process memory backend (real Win32 or synthetic test double)."""

    def find_fm_process(self) -> tuple[int, str] | None: ...
    def open_readonly(self, pid: int) -> None: ...
    def close(self) -> None: ...
    def find_module(self, pid: int, module_name: str) -> tuple[int, int] | None: ...
    def read_bytes(self, address: int, size: int) -> bytes | None: ...


class _PROCESSENTRY32W(ctypes.Structure):
    _fields_ = [
        ("dwSize", wt.DWORD),
        ("cntUsage", wt.DWORD),
        ("th32ProcessID", wt.DWORD),
        ("th32DefaultHeapID", ctypes.POINTER(ctypes.c_ulong)),
        ("th32ModuleID", wt.DWORD),
        ("cntThreads", wt.DWORD),
        ("th32ParentProcessID", wt.DWORD),
        ("pcPriClassBase", wt.LONG),
        ("dwFlags", wt.DWORD),
        ("szExeFile", wt.WCHAR * 260),
    ]


class _MODULEENTRY32W(ctypes.Structure):
    _fields_ = [
        ("dwSize", wt.DWORD),
        ("th32ModuleID", wt.DWORD),
        ("th32ProcessID", wt.DWORD),
        ("GlblcntUsage", wt.DWORD),
        ("ProccntUsage", wt.DWORD),
        ("modBaseAddr", ctypes.POINTER(ctypes.c_byte)),
        ("modBaseSize", wt.DWORD),
        ("hModule", wt.HMODULE),
        ("szModule", wt.WCHAR * 256),
        ("szExePath", wt.WCHAR * 260),
    ]


class Win32ReadOnlyMemoryBackend:
    """Real Windows `ReadProcessMemory` backend (strictly read-only)."""

    def __init__(self) -> None:
        self._kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        self._kernel32.CreateToolhelp32Snapshot.restype = wt.HANDLE
        self._kernel32.OpenProcess.argtypes = [wt.DWORD, wt.BOOL, wt.DWORD]
        self._kernel32.OpenProcess.restype = wt.HANDLE
        self._kernel32.ReadProcessMemory.argtypes = [
            wt.HANDLE, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_size_t, ctypes.POINTER(ctypes.c_size_t),
        ]
        self._kernel32.ReadProcessMemory.restype = wt.BOOL
        self._kernel32.CloseHandle.argtypes = [wt.HANDLE]
        self._kernel32.CloseHandle.restype = wt.BOOL
        self._handle: int | None = None

    def find_fm_process(self) -> tuple[int, str] | None:
        snap = self._kernel32.CreateToolhelp32Snapshot(TH32CS_SNAPPROCESS, 0)
        if snap == INVALID_HANDLE_VALUE:
            return None
        try:
            entry = _PROCESSENTRY32W()
            entry.dwSize = ctypes.sizeof(_PROCESSENTRY32W)
            ok = self._kernel32.Process32FirstW(snap, ctypes.byref(entry))
            while ok:
                exe = entry.szExeFile.lower()
                if exe in FM_PROCESS_NAMES:
                    return int(entry.th32ProcessID), entry.szExeFile
                ok = self._kernel32.Process32NextW(snap, ctypes.byref(entry))
        finally:
            self._kernel32.CloseHandle(snap)
        return None

    def open_readonly(self, pid: int) -> None:
        self.close()
        handle = self._kernel32.OpenProcess(PROCESS_VM_READ | PROCESS_QUERY_INFORMATION, False, pid)
        if not handle:
            err = ctypes.get_last_error()
            raise LiveConnectionError(
                "ERISIM_REDDEDILDI",
                f"FM27 sürecine (PID {pid}) salt-okunur erişim sağlanamadı (Win32 hata kodu: {err}).",
            )
        self._handle = int(handle)

    def close(self) -> None:
        if self._handle:
            self._kernel32.CloseHandle(self._handle)
            self._handle = None

    def find_module(self, pid: int, module_name: str) -> tuple[int, int] | None:
        snap = self._kernel32.CreateToolhelp32Snapshot(TH32CS_SNAPMODULE | TH32CS_SNAPMODULE32, pid)
        if snap == INVALID_HANDLE_VALUE:
            return None
        try:
            me = _MODULEENTRY32W()
            me.dwSize = ctypes.sizeof(_MODULEENTRY32W)
            ok = self._kernel32.Module32FirstW(snap, ctypes.byref(me))
            target = module_name.lower()
            while ok:
                if me.szModule.lower() == target:
                    base = ctypes.cast(me.modBaseAddr, ctypes.c_void_p).value or 0
                    return int(base), int(me.modBaseSize)
                ok = self._kernel32.Module32NextW(snap, ctypes.byref(me))
        finally:
            self._kernel32.CloseHandle(snap)
        return None

    def read_bytes(self, address: int, size: int) -> bytes | None:
        if not self._handle or address < 0x10000 or address >= 0x0000800000000000 or size <= 0 or size > 32_000_000:
            return None
        buf = (ctypes.c_ubyte * size)()
        copied = ctypes.c_size_t(0)
        ok = self._kernel32.ReadProcessMemory(
            self._handle, ctypes.c_void_p(address), buf, size, ctypes.byref(copied)
        )
        if not ok or copied.value != size:
            return None
        return bytes(buf)


def decode_fm_date(raw4: bytes) -> date | None:
    """Decode FM27 packed date: u16 day_of_year (low 9 bits, 1-based) + u16 year."""
    if len(raw4) < 4:
        return None
    doy_raw, year = struct.unpack("<HH", raw4[:4])
    doy = doy_raw & 0x1FF
    if year < 1901 or year > 2300 or doy < 1 or doy > 366:
        return None
    try:
        decoded = date(year, 1, 1) + timedelta(days=doy - 1)
        return decoded if decoded.year == year else None
    except ValueError:
        return None


def _pos_group_from_ratings(ratings: bytes) -> tuple[tuple[str, ...], PosGroup]:
    if len(ratings) < 15:
        return (), PosGroup.UNKNOWN
    best = max(ratings[:15])
    if best <= 0:
        return (), PosGroup.UNKNOWN
    # Match fmsave's exact natural_positions rule: rating == 20 first, else == best
    threshold = 20 if best >= 20 else best
    naturals = tuple(POSITION_CODES[i] for i in range(15) if ratings[i] >= threshold)
    primary = naturals[0] if naturals else POSITION_CODES[ratings[:15].index(best)]
    if primary == "GK":
        grp = PosGroup.GK
    elif primary.startswith(("D", "WB", "SW")):
        grp = PosGroup.DEF
    elif primary.startswith(("ST", "F")):
        grp = PosGroup.ATT
    elif primary.startswith(("DM", "M", "AM")):
        grp = PosGroup.MID
    else:
        grp = PosGroup.UNKNOWN
    return naturals, grp


class LiveFM27Reader:
    """Strictly read-only FM27 live memory reader using verified build profiles."""

    def __init__(
        self,
        backend: MemoryBackend | None = None,
        profiles: list[LiveBuildProfile] | None = None,
        layout: LiveObjectLayout | None = None,
    ) -> None:
        self.backend = backend or Win32ReadOnlyMemoryBackend()
        self.profiles = profiles if profiles is not None else load_windows_profiles()
        self.layout = layout or load_object_layout()
        self._rtti_cache: dict[int, str | None] = {}
        self._name_cache: dict[int, str | None] = {}
        self._nation_cache: dict[int, tuple[int | None, str | None]] = {}
        self._comp_cache: dict[int, tuple[int | None, str | None, int | None, str | None]] = {}
        self._cache_session_key: tuple | None = None
        self._discovered_rvas: dict[str, int | None] = {}

    def invalidate_session_caches(self) -> None:
        """Clear all session-scoped RTTI, name, metadata, and dynamic manager discovery caches."""
        self._rtti_cache.clear()
        self._name_cache.clear()
        self._nation_cache.clear()
        self._comp_cache.clear()
        self._discovered_rvas.clear()
        self._cache_session_key = None

    def _ensure_session_caches(self, status: LiveSessionStatus) -> None:
        key = (status.pid, status.module_base, status.link_timestamp, status.size_of_image, status.session_token)
        if self._cache_session_key != key:
            self.invalidate_session_caches()
            self._cache_session_key = key

    def close(self) -> None:
        self.invalidate_session_caches()
        self.backend.close()

    def _read_u32(self, addr: int) -> int | None:
        b = self.backend.read_bytes(addr, 4)
        return struct.unpack("<I", b)[0] if b else None

    def _read_u64(self, addr: int) -> int | None:
        b = self.backend.read_bytes(addr, 8)
        return struct.unpack("<Q", b)[0] if b else None

    def _read_pe_signature(self, module_base: int) -> tuple[int, int] | None:
        hdr = self.backend.read_bytes(module_base, 0x1000)
        if not hdr or len(hdr) < 0x100:
            return None
        pe = struct.unpack_from("<i", hdr, 0x3C)[0]
        if pe < 64 or pe > len(hdr) - 0x58:
            return None
        if struct.unpack_from("<I", hdr, pe)[0] != 0x00004550:  # "PE\0\0"
            return None
        if struct.unpack_from("<H", hdr, pe + 24)[0] != 0x020B:  # PE32+ (x64)
            return None
        ts = struct.unpack_from("<I", hdr, pe + 8)[0]
        sz = struct.unpack_from("<I", hdr, pe + 0x50)[0]
        return ts, sz

    def _read_rtti(self, obj_addr: int, module_base: int, image_size: int) -> str | None:
        vt = self._read_u64(obj_addr)
        if vt is None or not (module_base <= vt < module_base + image_size):
            return None
        if vt in self._rtti_cache:
            return self._rtti_cache[vt]
        loc = self._read_u64(vt - 8)
        if loc is None or not (module_base <= loc < module_base + image_size):
            self._rtti_cache[vt] = None
            return None
        data = self.backend.read_bytes(loc, 24)
        if not data:
            return None
        sig, _, _, type_desc_rva, _, self_rva = struct.unpack("<6I", data)
        if sig != 1 or self_rva != (loc - module_base):
            self._rtti_cache[vt] = None
            return None
        if type_desc_rva + 112 > image_size:
            return None
        name_addr = module_base + type_desc_rva + 16
        raw = self.backend.read_bytes(name_addr, 96)
        if not raw:
            return None
        nul = raw.find(b"\x00")
        cls = raw[:nul].decode("ascii", errors="ignore") if nul > 0 else None
        self._rtti_cache[vt] = cls
        return cls

    def _read_fm_string(self, ptr_addr: int) -> str | None:
        str_ptr = self._read_u64(ptr_addr)
        if not str_ptr or str_ptr < 0x10000:
            return None
        # FM27 length-prefixed UTF-8 string: read 4-byte length first, then exact payload
        len_raw = self.backend.read_bytes(str_ptr, 4)
        if not len_raw or len(len_raw) < 4:
            return None
        length = struct.unpack("<I", len_raw)[0]
        if 1 <= length <= 256:
            payload = self.backend.read_bytes(str_ptr + 4, length)
            if payload:
                text = payload.split(b"\x00", 1)[0].decode("utf-8", errors="ignore").strip()
                if text:
                    return text
        return None

    def _read_name_entry(self, entry_ptr_addr: int) -> str | None:
        entry_ptr = self._read_u64(entry_ptr_addr)
        if not entry_ptr or entry_ptr < 0x10000:
            return None
        if entry_ptr in self._name_cache:
            return self._name_cache[entry_ptr]
        val = self._read_fm_string(entry_ptr)
        self._name_cache[entry_ptr] = val
        return val

    def _read_nation_info(self, nation_ptr: int, lo: LiveObjectLayout) -> tuple[int | None, str | None]:
        """Cached fail-safe reader for `db::NATION` (uid + name, FMLibreEditor layout.toml)."""
        if not nation_ptr or nation_ptr < 0x10000:
            return None, None
        cached = self._nation_cache.get(nation_ptr)
        if cached is not None:
            return cached
        try:
            uid_raw = self._read_u32(nation_ptr + lo.nation_uid)
            uid = uid_raw if (uid_raw is not None and 0 < uid_raw < 0x7FFFFFFF) else None
            name = self._read_fm_string(nation_ptr + lo.nation_name)
            res = (uid, name)
        except Exception:
            res = (None, None)
        self._nation_cache[nation_ptr] = res
        return res

    def _read_comp_info(self, comp_ptr: int, lo: LiveObjectLayout) -> tuple[int | None, str | None, int | None, str | None]:
        """Cached fail-safe reader for `db::COMP` (uid, name, nation_uid, nation_name, FMLibreEditor layout.toml)."""
        if not comp_ptr or comp_ptr < 0x10000:
            return None, None, None, None
        cached = self._comp_cache.get(comp_ptr)
        if cached is not None:
            return cached
        try:
            uid_raw = self._read_u32(comp_ptr + lo.competition_uid)
            uid = uid_raw if (uid_raw is not None and 0 < uid_raw < 0x7FFFFFFF) else None
            name = self._read_fm_string(comp_ptr + lo.competition_name) or self._read_fm_string(comp_ptr + lo.competition_short_name)
            nat_ptr = self._read_u64(comp_ptr + lo.competition_nation)
            nat_uid, nat_name = self._read_nation_info(nat_ptr, lo) if nat_ptr else (None, None)
            res = (uid, name, nat_uid, nat_name)
        except Exception:
            res = (None, None, None, None)
        self._comp_cache[comp_ptr] = res
        return res

    def _read_player_name_from_block(self, blk: bytes, lo: LiveObjectLayout, person_shift: int = 0) -> str | None:
        """Read player name using pointers already present in the single-pass object block."""
        for off in (
            lo.player_common_name + person_shift,
            lo.player_first_name + person_shift,
            lo.player_last_name + person_shift,
        ):
            if off + 8 > len(blk):
                return None
        common_ptr = struct.unpack_from("<Q", blk, lo.player_common_name + person_shift)[0]
        if common_ptr >= 0x10000:
            if common_ptr not in self._name_cache:
                self._name_cache[common_ptr] = self._read_fm_string(common_ptr)
            common = self._name_cache[common_ptr]
            if common:
                return common
        first_ptr = struct.unpack_from("<Q", blk, lo.player_first_name + person_shift)[0]
        last_ptr = struct.unpack_from("<Q", blk, lo.player_last_name + person_shift)[0]
        first = None
        last = None
        if first_ptr >= 0x10000:
            if first_ptr not in self._name_cache:
                self._name_cache[first_ptr] = self._read_fm_string(first_ptr)
            first = self._name_cache[first_ptr]
        if last_ptr >= 0x10000:
            if last_ptr not in self._name_cache:
                self._name_cache[last_ptr] = self._read_fm_string(last_ptr)
            last = self._name_cache[last_ptr]
        if first and last:
            return f"{first} {last}"
        full_off = lo.player_full_name + person_shift
        if full_off + 8 <= len(blk):
            full_ptr = struct.unpack_from("<Q", blk, full_off)[0]
            if full_ptr >= 0x10000:
                if full_ptr not in self._name_cache:
                    self._name_cache[full_ptr] = self._read_fm_string(full_ptr)
                full = self._name_cache[full_ptr]
                if full:
                    return full
        return first or last

    def _read_injury_vector(
        self,
        vec_addr: int,
        game_date: date | None,
        lo: LiveObjectLayout,
        *,
        max_entries: int = 128,
    ) -> tuple[list[tuple[date, date]], bool]:
        """Read a `(begin, end)` vector of injury entry pointers with strict date & duration bounds.

        Returns `(intervals, readable_ok)` so callers distinguish verified empty (`begin == end`)
        from unreadable/corrupt memory (`readable_ok == False`).
        """
        pair = self.backend.read_bytes(vec_addr, 16)
        if not pair or len(pair) < 16:
            return [], False
        vb, ve = struct.unpack("<QQ", pair)
        if vb == 0 and ve == 0:
            return [], True
        if vb == ve and vb >= 0x10000:
            return [], True
        if not vb or ve < vb or ((ve - vb) & 7) != 0:
            return [], False
        cnt = (ve - vb) // 8
        if cnt <= 0 or cnt > max_entries:
            return [], False
        raw_ptrs = self.backend.read_bytes(vb, cnt * 8)
        if not raw_ptrs or len(raw_ptrs) < cnt * 8:
            return [], False
        out: list[tuple[date, date]] = []
        for idx in range(cnt):
            ep = struct.unpack_from("<Q", raw_ptrs, idx * 8)[0]
            if not ep or ep < 0x10000:
                continue
            rec = self.backend.read_bytes(ep, max(lo.injury_entry_shortest + 2, 0x30))
            if not rec or len(rec) < lo.injury_entry_shortest + 2:
                continue
            started = decode_fm_date(rec[lo.injury_entry_started : lo.injury_entry_started + 4])
            if started is None:
                continue
            if game_date is not None and started > game_date:
                continue  # NEVER include future/unstarted injuries
            longest = struct.unpack_from("<H", rec, lo.injury_entry_longest)[0]
            shortest = struct.unpack_from("<H", rec, lo.injury_entry_shortest)[0]
            days = longest if longest > 0 else shortest
            if days <= 0 or days > 730:
                continue
            end_dt = started + timedelta(days=days)
            if end_dt >= started:
                out.append((started, end_dt))
        return out, True

    def _read_player_injuries_from_object(
        self,
        inj_holder_ptr: int,
        game_date: date | None,
        lo: LiveObjectLayout,
    ) -> tuple[list[tuple[date, date]], list[tuple[date, date]], bool]:
        """Platform-independent per-player active injury reader (FMLibreEditor layout.toml, GPL-3.0).

        Reads ONLY the verified active injuries vector (`holder + 0x00`).
        NOTE (FMAE-005.4 live audit): On FM27 27.2.1, `injury_holder` pool slots are 0x68 bytes
        apart (6,848/6,849 adjacent), so `holder + 0x68` belongs to the next player's holder and
        MUST NOT be read as past injuries. Past injuries remain UNVERIFIED from the player object.
        """
        if inj_holder_ptr == 0:
            return [], [], True
        if inj_holder_ptr < 0x10000:
            return [], [], False
        active, ok = self._read_injury_vector(inj_holder_ptr + lo.injury_holder_active, game_date, lo, max_entries=32)
        return active, [], ok

    def _read_pe_data_sections(self, module_base: int, image_size: int) -> list[tuple[int, int]]:
        """Return `(rva, size)` of readable writable data sections in `game_plugin.dll`."""
        hdr = self.backend.read_bytes(module_base, 0x1000)
        if not hdr or len(hdr) < 0x100:
            return []
        pe = struct.unpack_from("<i", hdr, 0x3C)[0]
        if pe < 64 or pe + 24 > len(hdr) or struct.unpack_from("<I", hdr, pe)[0] != 0x00004550:
            return []
        num_sec = struct.unpack_from("<H", hdr, pe + 6)[0]
        opt_size = struct.unpack_from("<H", hdr, pe + 20)[0]
        sec_off = pe + 24 + opt_size
        out: list[tuple[int, int]] = []
        if not 1 <= num_sec <= 64 or sec_off + num_sec * 40 > len(hdr):
            return []
        for i in range(num_sec):
            off = sec_off + i * 40
            if off + 40 > len(hdr):
                break
            vsize, vrva, _rsize, _rptr = struct.unpack_from("<4I", hdr, off + 8)
            chars = struct.unpack_from("<I", hdr, off + 36)[0]
            # Readable (0x40000000) + Writable (0x80000000), non-executable
            if (chars & 0xC0000000) == 0xC0000000 and (chars & 0x20000000) == 0:
                if not vrva or vrva + vsize > image_size or vsize > 64_000_000:
                    return []
                sz = vsize
                if vrva > 0 and 0 < sz <= 64_000_000:
                    out.append((vrva, sz))
        return out

    def _validate_player_stats_manager_ptr(self, ptr: int) -> bool:
        """Structural verification for `PLAYER_STATS_MANAGER`: valid `.cmt` header + non-empty list vector."""
        if not ptr or ptr < 0x10000:
            return False
        p20 = self._read_u64(ptr + 0x20)
        if not p20 or p20 < 0x10000:
            return False
        p00 = self._read_u64(p20)
        if not p00 or p00 < 0x10000:
            return False
        path_obj = self._read_u64(p00 + 0x00)
        temp_dir = self._read_fm_string(path_obj + 0x10) if (path_obj and path_obj > 0x10000) else None
        if not temp_dir:
            return False
        cmt_path = Path(temp_dir) / "player_stats_hist_dt.cmt"
        if not cmt_path.is_file():
            return False
        try:
            import fmde.save_reader  # noqa: F401
            from fmsave.readers.season_history import find_history_layout

            hist_layout = find_history_layout("27.2.0")
            with cmt_path.open("rb") as f:
                hdr = f.read(len(hist_layout.archive_header))
            if hdr != hist_layout.archive_header:
                return False
        except Exception:
            return False
        list_pair = self.backend.read_bytes(p00 + 0x78, 16)
        if not list_pair or len(list_pair) < 16:
            return False
        vb, ve = struct.unpack("<QQ", list_pair)
        return bool(vb and ve > vb and (ve - vb) % 24 == 0 and (ve - vb) // 24 > 0)

    def _validate_injury_manager_ptr(self, ptr: int) -> bool:
        """Structural verification for `INJURY_MANAGER`: valid active (+0x70) and history (+0xD0) vector bounds."""
        if not ptr or ptr < 0x10000:
            return False
        vpair = self.backend.read_bytes(ptr + 0x70, 16)
        hpair = self.backend.read_bytes(ptr + 0xD0, 16)
        if not vpair or not hpair or len(vpair) < 16 or len(hpair) < 16:
            return False
        vb, ve = struct.unpack("<QQ", vpair)
        hb, he = struct.unpack("<QQ", hpair)
        v_ok = (vb == 0 and ve == 0) or (vb >= 0x10000 and ve >= vb and ((ve - vb) & 7) == 0 and (ve - vb) <= 4_000_000)
        h_ok = (hb == 0 and he == 0) or (hb >= 0x10000 and he >= hb and ((he - hb) & 7) == 0 and (he - hb) <= 16_000_000)
        return v_ok and h_ok and (ve > vb or he > hb)

    def discover_manager_singleton_rva(
        self,
        status: LiveSessionStatus,
        *,
        cache_key: str,
        rtti_token: str,
        structural_validator: Callable[[int], bool],
    ) -> int | None:
        """Fail-closed RTTI + structural discovery of a unique singleton RVA on a matched known profile.

        Returns the RVA ONLY if exactly ONE unique validated object is found.
        Ambiguous (>1) or unverified (0) results return None (`UNVERIFIED`).
        """
        if status.status_code != "HAZIR" or status.profile is None or not status.module_base or not status.size_of_image:
            return None
        self._ensure_session_caches(status)
        if cache_key in self._discovered_rvas:
            return self._discovered_rvas[cache_key]

        mod = status.module_base
        img = status.size_of_image
        # Scan every writable section. A nearby match cannot establish uniqueness.
        ranges = self._read_pe_data_sections(mod, img)
        if not ranges or sum(n for _, n in ranges) > 64_000_000:
            return None

        unique_objs: dict[int, int] = {}  # heap_ptr -> first_rva
        chunk_sz = 0x100000  # 1 MiB read-only chunks
        token_upper = rtti_token.upper()
        for r_start, r_len in ranges:
            off = 0
            while off < r_len:
                take = min(chunk_sz, r_len - off)
                buf = self.backend.read_bytes(mod + r_start + off, take)
                if not buf or len(buf) != take:
                    self._discovered_rvas[cache_key] = None
                    return None
                if len(buf) >= 8:
                    n_q = len(buf) // 8
                    for i in range(n_q):
                        ptr = struct.unpack_from("<Q", buf, i * 8)[0]
                        if ptr < 0x10000 or ptr >= 0x0000800000000000 or (ptr & 7) != 0:
                            continue
                        if mod <= ptr < mod + img:
                            continue
                        if ptr in unique_objs:
                            continue
                        cls = self._read_rtti(ptr, mod, img)
                        if cls in (f".?AV{token_upper}@@", f".?AV{token_upper}@db@@"):
                            if structural_validator(ptr):
                                unique_objs[ptr] = r_start + off + i * 8
                                if len(unique_objs) > 1:
                                    # Ambiguous: multiple distinct validated singletons -> fail closed!
                                    self._discovered_rvas[cache_key] = None
                                    return None
                off += take

        found_rva = next(iter(unique_objs.values())) if len(unique_objs) == 1 else None
        self._discovered_rvas[cache_key] = found_rva
        return found_rva

    def resolve_player_stats_manager_rva(self, status: LiveSessionStatus) -> tuple[int | None, str]:
        """Resolve `PLAYER_STATS_MANAGER` RVA from verified profile or fail-closed RTTI discovery."""
        if status.status_code != "HAZIR" or status.profile is None:
            return None, "UNVERIFIED"
        self._ensure_session_caches(status)
        if status.profile.player_stats_mgr_rva is not None:
            return status.profile.player_stats_mgr_rva, "VERIFIED_PROFILE"
        rva = self.discover_manager_singleton_rva(
            status,
            cache_key="player_stats_manager",
            rtti_token="PLAYER_STATS_MANAGER",
            structural_validator=self._validate_player_stats_manager_ptr,
        )
        if rva is not None:
            return rva, "VERIFIED_RTTI"
        return None, "UNVERIFIED"

    def resolve_injury_manager_rva(self, status: LiveSessionStatus) -> tuple[int | None, str]:
        """Resolve `INJURY_MANAGER` RVA from verified profile or fail-closed RTTI discovery."""
        if status.status_code != "HAZIR" or status.profile is None:
            return None, "UNVERIFIED"
        self._ensure_session_caches(status)
        if status.profile.injury_mgr_rva is not None:
            return status.profile.injury_mgr_rva, "VERIFIED_PROFILE"
        rva = self.discover_manager_singleton_rva(
            status,
            cache_key="injury_manager",
            rtti_token="INJURY_MANAGER",
            structural_validator=self._validate_injury_manager_ptr,
        )
        if rva is not None:
            return rva, "VERIFIED_RTTI"
        return None, "UNVERIFIED"

    def _read_player_name(self, addr: int, lo: LiveObjectLayout, person_shift: int = 0) -> str | None:
        common = self._read_name_entry(addr + lo.player_common_name + person_shift)
        if common:
            return common
        first = self._read_name_entry(addr + lo.player_first_name + person_shift)
        last = self._read_name_entry(addr + lo.player_last_name + person_shift)
        if first and last:
            return f"{first} {last}"
        full = self._read_fm_string(addr + lo.player_full_name + person_shift)
        if full:
            return full
        return first or last

    def _read_stat_slot(
        self,
        stat_ptr: int,
        player_uid: int,
        kind: str,
        comp_uid: int | None,
        club_uid: int | None,
        club_name: str | None,
    ) -> LiveSeasonStatRow | None:
        if not stat_ptr or stat_ptr < 0x10000:
            return None
        rec = self.backend.read_bytes(stat_ptr, 0x14)
        if not rec or len(rec) < 0x14:
            return None
        rsum, mins = struct.unpack_from("<HH", rec, 8)
        starts, subs, rated, goals, assists = rec[12], rec[13], rec[14], rec[15], rec[16]
        if starts == 0 and subs == 0 and mins == 0:
            return None
        avg = (rsum / (rated * 10.0)) if rated > 0 else None
        if avg is not None and not (1.0 <= avg <= 10.0):
            avg = None
        return LiveSeasonStatRow(
            player_uid=player_uid,
            kind=kind,
            starts=starts,
            substitute_appearances=subs,
            minutes=mins,
            rated_appearances=rated,
            average_rating=avg,
            goals=goals,
            assists=assists,
            competition_reference=comp_uid if kind == "league" else None,
            club_uid=club_uid,
            club_name=club_name,
        )

    def probe_status(self) -> LiveSessionStatus:
        """Detect FM27 process, verify `game_plugin.dll` build signature, and check active career."""
        proc = self.backend.find_fm_process()
        if proc is None:
            return LiveSessionStatus(
                status_code="OYUN_BULUNAMADI",
                message="Çalışan Football Manager 2027 (fm.exe) süreci bulunamadı.",
            )
        pid, pname = proc
        try:
            self.backend.open_readonly(pid)
        except LiveConnectionError as exc:
            return LiveSessionStatus(status_code=exc.status_code, message=exc.message, pid=pid, process_name=pname)

        mod = self.backend.find_module(pid, "game_plugin.dll")
        if mod is None:
            return LiveSessionStatus(
                status_code="OYUN_BULUNAMADI",
                message=f"FM süreci bulundu (PID {pid}) ancak oyun motoru (game_plugin.dll) henüz yüklenmemiş.",
                pid=pid,
                process_name=pname,
            )
        mod_base, _mod_size = mod
        pe_sig = self._read_pe_signature(mod_base)
        if pe_sig is None:
            return LiveSessionStatus(
                status_code="BAGLANTI_KESILDI",
                message="game_plugin.dll PE başlığı okunamadı; oyun kapanmış veya erişim kesilmiş olabilir.",
                pid=pid,
                process_name=pname,
                module_base=mod_base,
            )
        ts, img_size = pe_sig
        if isinstance(self.backend, Win32ReadOnlyMemoryBackend) and img_size != _mod_size:
            return LiveSessionStatus("BAGLANTI_KESILDI", "PE boyutu uyuşmuyor.")
        profile = match_build_profile(ts, img_size, self.profiles)
        if profile is None:
            return LiveSessionStatus(
                status_code="DESTEKLENMEYEN_SURUM",
                message=(
                    f"Tanınmayan FM27 sürümü (game_plugin.dll imzası: 0x{ts:08X} / 0x{img_size:08X}). "
                    "Güvenlik gereği canlı okuma ve yazma kapalıdır."
                ),
                pid=pid,
                process_name=pname,
                module_base=mod_base,
                link_timestamp=ts,
                size_of_image=img_size,
            )

        # Verify GAME_UI and player array bounds to distinguish main menu vs loaded career
        loads: int | None = None
        if profile.game_ui_rva is not None:
            gui_ptr = self._read_u64(mod_base + profile.game_ui_rva)
            if gui_ptr:
                loads = self._read_u64(gui_ptr + self.layout.game_ui_loads)

        pair = self.backend.read_bytes(mod_base + profile.players_rva, 16)
        if not pair:
            return LiveSessionStatus(
                status_code="BAGLANTI_KESILDI",
                message="Oyuncu dizisi işaretçisi okunamadı; bağlantı kesildi.",
                pid=pid, process_name=pname, module_base=mod_base,
                link_timestamp=ts, size_of_image=img_size, profile=profile,
            )
        begin, end = struct.unpack("<QQ", pair)
        count = (end - begin) // 8 if (0x10000 <= begin < end < 2**47 and begin % 8 == 0 and ((end - begin) & 7) == 0 and (end - begin) <= 16_000_000) else 0
        if count < 1000:
            return LiveSessionStatus(
                status_code="AKTIF_KARIYER_YOK",
                message=(
                    f"FM27 ({profile.name}) açık ancak aktif bir kariyer yüklenmemiş "
                    f"(ana menüde, bellekte {count} oyuncu)."
                ),
                pid=pid, process_name=pname, module_base=mod_base,
                link_timestamp=ts, size_of_image=img_size, profile=profile,
                game_ui_loads=loads, player_count=count,
            )

        date_rva = profile.current_date_rva or (profile.players_rva + self.layout.cluster_current_date_rel)
        raw_date = self.backend.read_bytes(mod_base + date_rva, 4)
        gdate = decode_fm_date(raw_date) if raw_date else None
        if not gdate or (profile.live_write_enabled and loads is None):
            return LiveSessionStatus("BAGLANTI_KESILDI", "Oyun tarihi veya kariyer doğrulanamadı.", pid=pid, profile=profile)
        token = f"base={mod_base}|vector={begin}-{end}|pid={pid}|build=0x{ts:08X}|loads={loads}|date={gdate}|n={count}"
        return LiveSessionStatus(
            status_code="HAZIR",
            message=f"Canlı FM27 oturumu doğrulandı ({profile.name}, {count:,} oyuncu, tarih: {gdate}).",
            pid=pid, process_name=pname, module_base=mod_base,
            link_timestamp=ts, size_of_image=img_size, profile=profile,
            game_ui_loads=loads, game_date=gdate, player_count=count,
            session_token=token, player_bounds=(begin, end),
        )

    def read_players_readonly(
        self,
        status: LiveSessionStatus,
        *,
        limit: int | None = None,
        verify_rtti: bool = True,
        include_dual_players: bool = True,
        read_season_stats: bool = True,
    ) -> tuple[list[PlayerRecord], dict[str, int]]:
        """Read all live `ACTUAL_PLAYER` (+ optional `ACTUAL_PLAYER_AND_NON_PLAYER`) records read-only."""
        players, _stats_rows, _comp_by_uid, stats = self.read_players_and_stats_readonly(
            status,
            limit=limit,
            verify_rtti=verify_rtti,
            include_dual_players=include_dual_players,
            read_season_stats=read_season_stats,
        )
        return players, stats

    def read_players_and_stats_readonly(
        self,
        status: LiveSessionStatus,
        *,
        limit: int | None = None,
        verify_rtti: bool = True,
        include_dual_players: bool = True,
        read_season_stats: bool = True,
    ) -> tuple[list[PlayerRecord], list[LiveSeasonStatRow], dict[int, int], dict[str, int]]:
        """Read all live players AND current-season performance stats (`+0x108`) strictly read-only."""
        if status.status_code != "HAZIR" or status.profile is None or status.module_base is None:
            raise LiveConnectionError(status.status_code, status.message)

        pair = self.backend.read_bytes(status.module_base + status.profile.players_rva, 16)
        if not pair:
            raise LiveConnectionError("BAGLANTI_KESILDI", "Oyuncu listesi okunurken bağlantı kesildi.")
        begin, end = struct.unpack("<QQ", pair)
        if end <= begin or (end - begin) > 16_000_000:
            raise LiveConnectionError("BAGLANTI_KESILDI", "Oyuncu listesi sınırları geçersiz.")

        ptr_bytes = self.backend.read_bytes(begin, end - begin)
        if not ptr_bytes:
            raise LiveConnectionError("BAGLANTI_KESILDI", "Oyuncu işaretçi dizisi okunamadı.")

        total_ptrs = len(ptr_bytes) // 8
        lo = self.layout
        gdate = status.game_date
        players: list[PlayerRecord] = []
        stat_rows: list[LiveSeasonStatRow] = []
        comp_by_uid: dict[int, int] = {}
        seen_uids: set[int] = set()
        stats = {
            "scanned": 0,
            "valid": 0,
            "valid_plain": 0,
            "valid_dual": 0,
            "with_non_competitive_stats": 0,
            "with_league_stats": 0,
            "with_cup_stats": 0,
            "with_cont_stats": 0,
            "with_intl_stats": 0,
            "with_overall_stats": 0,
            "with_competition": 0,
            "skipped_rtti": 0,
            "skipped_invalid": 0,
            "duplicate_uid": 0,
        }
        # Cache team_ptr -> (club_uid, club_name, club_rep, comp_uid)
        team_cache: dict[int, tuple[int | None, str | None, int | None, int | None, int | None, str | None, str | None, int | None, str | None]] = {}

        slot_specs = (
            ("non_competitive", lo.stats_slot_non_comp, "with_non_competitive_stats"),
            ("league", lo.stats_slot_league, "with_league_stats"),
            ("cup", lo.stats_slot_cup, "with_cup_stats"),
            ("continental", lo.stats_slot_continental, "with_cont_stats"),
            ("international", lo.stats_slot_international, "with_intl_stats"),
            ("overall", lo.stats_slot_overall, "with_overall_stats"),
        )

        for idx in range(total_ptrs):
            if limit is not None and len(players) >= limit:
                break
            addr = struct.unpack_from("<Q", ptr_bytes, idx * 8)[0]
            if addr < 0x10000:
                continue
            stats["scanned"] += 1

            person_shift = 0
            if verify_rtti and status.size_of_image:
                cls = self._read_rtti(addr, status.module_base, status.size_of_image)
                if cls == PLAYER_RTTI_CLASS:
                    person_shift = 0
                elif include_dual_players and cls == DUAL_PLAYER_RTTI_CLASS:
                    person_shift = lo.player_person_shift_dual
                else:
                    stats["skipped_rtti"] += 1
                    continue

            block_size = 0x330 + person_shift
            blk = self.backend.read_bytes(addr, block_size)
            if not blk or len(blk) < block_size:
                stats["skipped_invalid"] += 1
                continue

            uid = struct.unpack_from("<I", blk, lo.player_uid + person_shift)[0]
            ca = struct.unpack_from("<H", blk, lo.player_ca)[0]
            pa_raw = struct.unpack_from("<h", blk, lo.player_pa)[0]
            if uid == 0 or ca > 200:
                stats["skipped_invalid"] += 1
                continue
            if uid in seen_uids:
                stats["duplicate_uid"] += 1
                continue
            seen_uids.add(uid)

            pa = pa_raw if 1 <= pa_raw <= 200 else None
            pa_range = pa_raw if pa_raw < 0 else None
            dob = decode_fm_date(blk[lo.player_dob + person_shift : lo.player_dob + person_shift + 4])
            age = None
            if dob and gdate:
                age = gdate.year - dob.year - ((gdate.month, gdate.day) < (dob.month, dob.day))
            is_newgen = bool(blk[lo.player_made_by_game + person_shift] & 0x08)
            naturals, pos_grp = _pos_group_from_ratings(blk[lo.player_positions : lo.player_positions + 15])

            # Resolve team -> club + reputation + competition (cached by team pointer)
            team_ptr = struct.unpack_from("<Q", blk, lo.player_team)[0]
            club_uid: int | None = None
            club_name: str | None = None
            club_rep: int | None = None
            comp_uid: int | None = None
            club_nat_uid: int | None = None
            club_nat_name: str | None = None
            comp_name: str | None = None
            comp_nat_uid: int | None = None
            comp_nat_name: str | None = None
            if team_ptr >= 0x10000:
                if team_ptr in team_cache:
                    club_uid, club_name, club_rep, comp_uid, club_nat_uid, club_nat_name, comp_name, comp_nat_uid, comp_nat_name = team_cache[team_ptr]
                else:
                    t_blk = self.backend.read_bytes(team_ptr, 0xB0)
                    if t_blk and len(t_blk) >= 0xB0:
                        cptr = struct.unpack_from("<Q", t_blk, lo.team_club)[0]
                        if cptr >= 0x10000:
                            club_uid = self._read_u32(cptr + lo.club_uid)
                            club_name = self._read_fm_string(cptr + lo.club_name) or self._read_fm_string(cptr + lo.club_short_name)
                            cn_ptr = self._read_u64(cptr + lo.club_nation)
                            if cn_ptr:
                                club_nat_uid, club_nat_name = self._read_nation_info(cn_ptr, lo)
                        rep_raw = struct.unpack_from("<H", t_blk, lo.team_reputation)[0]
                        club_rep = rep_raw if 0 < rep_raw <= 10000 else None
                        comp_ptr = struct.unpack_from("<Q", t_blk, lo.team_competition)[0]
                        if comp_ptr >= 0x10000:
                            comp_uid, comp_name, comp_nat_uid, comp_nat_name = self._read_comp_info(comp_ptr, lo)
                    team_cache[team_ptr] = (
                        club_uid, club_name, club_rep, comp_uid,
                        club_nat_uid, club_nat_name, comp_name, comp_nat_uid, comp_nat_name,
                    )

            nat_uid: int | None = None
            nat_name: str | None = None
            nat_off = lo.player_nation + person_shift
            if nat_off + 8 <= len(blk):
                n_ptr = struct.unpack_from("<Q", blk, nat_off)[0]
                if n_ptr >= 0x10000:
                    nat_uid, nat_name = self._read_nation_info(n_ptr, lo)

            if comp_uid:
                comp_by_uid[uid] = comp_uid
                stats["with_competition"] += 1

            # Read live current-season stats (`*(ACTUAL_PLAYER + 0x108)`)
            if read_season_stats:
                p_stats = struct.unpack_from("<Q", blk, lo.player_stats)[0]
                if p_stats >= 0x10000:
                    s_hdr = self.backend.read_bytes(p_stats, 0x58)
                    if s_hdr and len(s_hdr) >= 0x58:
                        for kind, slot_off, stat_key in slot_specs:
                            sp = struct.unpack_from("<Q", s_hdr, slot_off)[0]
                            row = self._read_stat_slot(sp, uid, kind, comp_uid, club_uid, club_name)
                            if row is not None:
                                stat_rows.append(row)
                                stats[stat_key] += 1

            name = self._read_player_name(addr, lo, person_shift) or f"Player_{uid}"
            players.append(
                PlayerRecord(
                    uid=uid,
                    unique_id=uid,
                    name=name,
                    age=age,
                    birth_date=dob,
                    club_uid=club_uid,
                    club_name=club_name,
                    club_reputation=club_rep,
                    natural_positions=naturals,
                    pos_group=pos_grp,
                    ca=ca,
                    pa=pa,
                    pa_range_code=pa_range,
                    on_loan=False,
                    loan_parent_club_uid=None,
                    is_newgen=is_newgen,
                    newgen_status="NEWGEN" if is_newgen else "REAL",
                    is_retired=False,
                    nation_uid=nat_uid,
                    nation_name=nat_name,
                    club_nation_uid=club_nat_uid,
                    club_nation_name=club_nat_name,
                    current_comp_uid=comp_uid,
                    current_comp_name=comp_name,
                    current_comp_nation_uid=comp_nat_uid,
                    current_comp_nation_name=comp_nat_name,
                )
            )
            stats["valid"] += 1
            if person_shift == 0:
                stats["valid_plain"] += 1
            else:
                stats["valid_dual"] += 1

        return players, stat_rows, comp_by_uid, stats

    def read_full_snapshot_single_pass(
        self,
        status: LiveSessionStatus,
        *,
        limit: int | None = None,
        verify_rtti: bool = True,
        include_dual_players: bool = True,
        read_season_stats: bool = True,
        read_per_player_injuries: bool = True,
        cancel_cb: Callable[[], bool] | None = None,
        progress_cb: Callable[[int, str], None] | None = None,
    ) -> "LiveFullSnapshot":
        """Single-pass strictly read-only collector for players, current stats, history selectors,
        person_index map, and platform-independent per-player active/past injuries (`+0xF8`).

        Eliminates 3 redundant full-database player loops on large (~100,000 player) careers.
        """
        if status.status_code != "HAZIR" or status.profile is None or status.module_base is None:
            raise LiveConnectionError(status.status_code, status.message)
        self._ensure_session_caches(status)

        pair = self.backend.read_bytes(status.module_base + status.profile.players_rva, 16)
        if not pair:
            raise LiveConnectionError("BAGLANTI_KESILDI", "Oyuncu listesi okunurken bağlantı kesildi.")
        begin, end = struct.unpack("<QQ", pair)
        if end <= begin or (end - begin) > 16_000_000:
            raise LiveConnectionError("BAGLANTI_KESILDI", "Oyuncu listesi sınırları geçersiz.")

        ptr_bytes = self.backend.read_bytes(begin, end - begin)
        if not ptr_bytes:
            raise LiveConnectionError("BAGLANTI_KESILDI", "Oyuncu işaretçi dizisi okunamadı.")

        total_ptrs = len(ptr_bytes) // 8
        lo = self.layout
        gdate = status.game_date
        players: list[PlayerRecord] = []
        stat_rows: list[LiveSeasonStatRow] = []
        comp_by_uid: dict[int, int] = {}
        pidx_to_uid: dict[int, int] = {}
        history_selectors: list[tuple[int, int]] = []
        unreadable_injury_uids: set[int] = set()
        per_player_active_inj: dict[int, list[tuple[date, date]]] = {}
        per_player_past_inj: dict[int, list[tuple[date, date]]] = {}
        seen_uids: set[int] = set()
        stats = {
            "scanned": 0,
            "valid": 0,
            "valid_plain": 0,
            "valid_dual": 0,
            "with_non_competitive_stats": 0,
            "with_league_stats": 0,
            "with_cup_stats": 0,
            "with_cont_stats": 0,
            "with_intl_stats": 0,
            "with_overall_stats": 0,
            "with_competition": 0,
            "with_active_injuries_obj": 0,
            "with_past_injuries_obj": 0,
            "injury_holders_null": 0,
            "injury_holders_empty": 0,
            "injury_holders_unreadable": 0,
            "skipped_rtti": 0,
            "skipped_invalid": 0,
            "duplicate_uid": 0,
        }
        team_cache: dict[int, tuple[int | None, str | None, int | None, int | None, int | None, str | None, str | None, int | None, str | None]] = {}
        slot_specs = (
            ("non_competitive", lo.stats_slot_non_comp, "with_non_competitive_stats"),
            ("league", lo.stats_slot_league, "with_league_stats"),
            ("cup", lo.stats_slot_cup, "with_cup_stats"),
            ("continental", lo.stats_slot_continental, "with_cont_stats"),
            ("international", lo.stats_slot_international, "with_intl_stats"),
            ("overall", lo.stats_slot_overall, "with_overall_stats"),
        )
        base_block_len = max(0x330, lo.player_history_selector + 4)
        prog_step = max(1024, total_ptrs // 20) if total_ptrs > 0 else 1024

        for idx in range(total_ptrs):
            if (idx & 511) == 0:
                if cancel_cb and cancel_cb():
                    raise LiveConnectionError("IPTAL_EDILDI", "Canlı okuma kullanıcı tarafından iptal edildi.")
            if progress_cb and idx > 0 and (idx % prog_step) == 0:
                pct = 10 + int(60 * (idx / total_ptrs))
                progress_cb(min(70, pct), "live_read")
            if limit is not None and len(players) >= limit:
                break

            addr = struct.unpack_from("<Q", ptr_bytes, idx * 8)[0]
            if addr < 0x10000:
                continue
            stats["scanned"] += 1

            person_shift = 0
            if verify_rtti and status.size_of_image:
                cls = self._read_rtti(addr, status.module_base, status.size_of_image)
                if cls == PLAYER_RTTI_CLASS:
                    person_shift = 0
                elif include_dual_players and cls == DUAL_PLAYER_RTTI_CLASS:
                    person_shift = lo.player_person_shift_dual
                else:
                    stats["skipped_rtti"] += 1
                    continue

            block_size = base_block_len + person_shift
            blk = self.backend.read_bytes(addr, block_size)
            if not blk or len(blk) < block_size:
                stats["skipped_invalid"] += 1
                continue

            uid = struct.unpack_from("<I", blk, lo.player_uid + person_shift)[0]
            ca = struct.unpack_from("<H", blk, lo.player_ca)[0]
            pa_raw = struct.unpack_from("<h", blk, lo.player_pa)[0]
            if uid == 0 or ca > 200:
                stats["skipped_invalid"] += 1
                continue
            if uid in seen_uids:
                stats["duplicate_uid"] += 1
                continue
            seen_uids.add(uid)

            sel = struct.unpack_from("<I", blk, lo.player_history_selector + person_shift)[0]
            if sel != 0xFFFFFFFF:
                history_selectors.append((uid, sel))

            pa = pa_raw if 1 <= pa_raw <= 200 else None
            pa_range = pa_raw if pa_raw < 0 else None
            dob = decode_fm_date(blk[lo.player_dob + person_shift : lo.player_dob + person_shift + 4])
            age = None
            if dob and gdate:
                age = gdate.year - dob.year - ((gdate.month, gdate.day) < (dob.month, dob.day))
            is_newgen = bool(blk[lo.player_made_by_game + person_shift] & 0x08)
            naturals, pos_grp = _pos_group_from_ratings(blk[lo.player_positions : lo.player_positions + 15])

            team_ptr = struct.unpack_from("<Q", blk, lo.player_team)[0]
            club_uid: int | None = None
            club_name: str | None = None
            club_rep: int | None = None
            comp_uid: int | None = None
            club_nat_uid: int | None = None
            club_nat_name: str | None = None
            comp_name: str | None = None
            comp_nat_uid: int | None = None
            comp_nat_name: str | None = None
            if team_ptr >= 0x10000:
                if team_ptr in team_cache:
                    club_uid, club_name, club_rep, comp_uid, club_nat_uid, club_nat_name, comp_name, comp_nat_uid, comp_nat_name = team_cache[team_ptr]
                else:
                    t_blk = self.backend.read_bytes(team_ptr, 0xB0)
                    if t_blk and len(t_blk) >= 0xB0:
                        cptr = struct.unpack_from("<Q", t_blk, lo.team_club)[0]
                        if cptr >= 0x10000:
                            club_uid = self._read_u32(cptr + lo.club_uid)
                            club_name = self._read_fm_string(cptr + lo.club_name) or self._read_fm_string(cptr + lo.club_short_name)
                            cn_ptr = self._read_u64(cptr + lo.club_nation)
                            if cn_ptr:
                                club_nat_uid, club_nat_name = self._read_nation_info(cn_ptr, lo)
                        rep_raw = struct.unpack_from("<H", t_blk, lo.team_reputation)[0]
                        club_rep = rep_raw if 0 < rep_raw <= 10000 else None
                        comp_ptr = struct.unpack_from("<Q", t_blk, lo.team_competition)[0]
                        if comp_ptr >= 0x10000:
                            comp_uid, comp_name, comp_nat_uid, comp_nat_name = self._read_comp_info(comp_ptr, lo)
                    team_cache[team_ptr] = (
                        club_uid, club_name, club_rep, comp_uid,
                        club_nat_uid, club_nat_name, comp_name, comp_nat_uid, comp_nat_name,
                    )

            nat_uid: int | None = None
            nat_name: str | None = None
            nat_off = lo.player_nation + person_shift
            if nat_off + 8 <= len(blk):
                n_ptr = struct.unpack_from("<Q", blk, nat_off)[0]
                if n_ptr >= 0x10000:
                    nat_uid, nat_name = self._read_nation_info(n_ptr, lo)

            if comp_uid:
                comp_by_uid[uid] = comp_uid
                stats["with_competition"] += 1

            # Single read of `*(ACTUAL_PLAYER + 0x108)` (0x68 bytes) gives BOTH stats AND person_index (+0x60)
            p_stats = struct.unpack_from("<Q", blk, lo.player_stats)[0]
            if p_stats >= 0x10000:
                s_hdr = self.backend.read_bytes(p_stats, 0x68)
                if s_hdr and len(s_hdr) >= 0x58:
                    if read_season_stats:
                        for kind, slot_off, stat_key in slot_specs:
                            sp = struct.unpack_from("<Q", s_hdr, slot_off)[0]
                            row = self._read_stat_slot(sp, uid, kind, comp_uid, club_uid, club_name)
                            if row is not None:
                                stat_rows.append(row)
                                stats[stat_key] += 1
                    if len(s_hdr) >= 0x64:
                        pidx = struct.unpack_from("<I", s_hdr, 0x60)[0]
                        if pidx < 500_000:
                            pidx_to_uid[pidx] = uid

            # Platform-independent per-player active injury holder (`ACTUAL_PLAYER + 0xF8`)
            if read_per_player_injuries and lo.player_injuries + 8 <= len(blk):
                inj_ptr = struct.unpack_from("<Q", blk, lo.player_injuries)[0]
                if inj_ptr == 0:
                    stats["injury_holders_null"] += 1
                else:
                    act_ivs, _past_ivs, inj_ok = self._read_player_injuries_from_object(inj_ptr, gdate, lo)
                    if not inj_ok:
                        stats["injury_holders_unreadable"] += 1
                        unreadable_injury_uids.add(uid)
                    elif act_ivs:
                        per_player_active_inj[uid] = act_ivs
                        stats["with_active_injuries_obj"] += 1
                    else:
                        stats["injury_holders_empty"] += 1

            name = self._read_player_name_from_block(blk, lo, person_shift) or f"Player_{uid}"
            players.append(
                PlayerRecord(
                    uid=uid,
                    unique_id=uid,
                    name=name,
                    age=age,
                    birth_date=dob,
                    club_uid=club_uid,
                    club_name=club_name,
                    club_reputation=club_rep,
                    natural_positions=naturals,
                    pos_group=pos_grp,
                    ca=ca,
                    pa=pa,
                    pa_range_code=pa_range,
                    on_loan=False,
                    loan_parent_club_uid=None,
                    is_newgen=is_newgen,
                    newgen_status="NEWGEN" if is_newgen else "REAL",
                    is_retired=False,
                    nation_uid=nat_uid,
                    nation_name=nat_name,
                    club_nation_uid=club_nat_uid,
                    club_nation_name=club_nat_name,
                    current_comp_uid=comp_uid,
                    current_comp_name=comp_name,
                    current_comp_nation_uid=comp_nat_uid,
                    current_comp_nation_name=comp_nat_name,
                )
            )
            stats["valid"] += 1
            if person_shift == 0:
                stats["valid_plain"] += 1
            else:
                stats["valid_dual"] += 1

        return LiveFullSnapshot(
            players=players,
            stat_rows=stat_rows,
            comp_by_uid=comp_by_uid,
            pidx_to_uid=pidx_to_uid,
            history_selectors=history_selectors,
            unreadable_injury_uids=unreadable_injury_uids,
            per_player_active_injuries=per_player_active_inj,
            per_player_past_injuries=per_player_past_inj,
            stats=stats,
        )

    def read_playing_history_readonly(
        self,
        status: LiveSessionStatus,
        *,
        verify_rtti: bool = True,
        precomputed_selectors: list[tuple[int, int]] | None = None,
        resolved_psm_rva: int | None = None,
    ) -> tuple[list["LiveSeasonHistoryRow"], dict[str, int]]:
        """Read completed-season playing history directly from live FM27 memory + `player_stats_hist_dt.cmt`.

        Strictly read-only. Verified 100.00% (10,524/10,524 players, 48,456/48,456 rows)
        against same-date 2029-01-13 `.fm` save on Epic Games FM27 27.2.0 (FMD-010.7).
        """
        stats: dict[str, int] = {
            "players_with_history": 0,
            "total_rows": 0,
            "lists_total": 0,
        }
        if status.status_code != "HAZIR" or not status.module_base or not status.profile:
            return [], stats
        psm_rva = resolved_psm_rva if resolved_psm_rva is not None else status.profile.player_stats_mgr_rva
        if psm_rva is None:
            return [], stats

        mod = status.module_base
        img = status.size_of_image or 0
        lo = self.layout

        psm = self._read_u64(mod + psm_rva)
        if not psm or psm < 0x10000:
            return [], stats
        p20 = self._read_u64(psm + 0x20)
        if not p20 or p20 < 0x10000:
            return [], stats
        p00 = self._read_u64(p20)
        if not p00 or p00 < 0x10000:
            return [], stats

        path_obj = self._read_u64(p00 + 0x00)
        temp_dir = self._read_fm_string(path_obj + 0x10) if (path_obj and path_obj > 0x10000) else None
        if not temp_dir:
            return [], stats
        cmt_path = Path(temp_dir) / "player_stats_hist_dt.cmt"
        if not cmt_path.is_file():
            return [], stats

        # Import vendored fmsave archive line decoder (MIT License)
        import fmde.save_reader  # noqa: F401  # ensures third_party/fmsave/src is on sys.path
        from fmsave.readers.season_history import find_history_layout
        from fmsave.readers.season_stats import decode_season_line, find_season_stats_layout

        archive = cmt_path.read_bytes()
        hist_layout = find_history_layout("27.2.0")
        stat_layout = find_season_stats_layout("27.2.0")
        hdr_bytes = len(hist_layout.archive_header)
        if not archive.startswith(hist_layout.archive_header):
            return [], stats

        list_pair = self.backend.read_bytes(p00 + 0x78, 16)
        if not list_pair or len(list_pair) < 16:
            return [], stats
        vb, ve = struct.unpack("<QQ", list_pair)
        if not vb or ve <= vb or (ve - vb) % 24 != 0:
            return [], stats
        n_lists = (ve - vb) // 24
        stats["lists_total"] = n_lists
        raw_lists = self.backend.read_bytes(vb, n_lists * 24)
        if not raw_lists:
            return [], stats

        meta_struct = struct.Struct("<IHIH")
        rows: list[LiveSeasonHistoryRow] = []

        if precomputed_selectors is not None:
            uid_sel_pairs = precomputed_selectors
        else:
            pair = self.backend.read_bytes(mod + status.profile.players_rva, 16)
            if not pair or len(pair) < 16:
                return [], stats
            pb, pe = struct.unpack("<QQ", pair)
            if pe <= pb or ((pe - pb) & 7) != 0:
                return [], stats
            pl_cnt = (pe - pb) // 8
            raw_ptrs = self.backend.read_bytes(pb, pl_cnt * 8)
            if not raw_ptrs:
                return [], stats
            pl_ptrs = struct.unpack(f"<{pl_cnt}Q", raw_ptrs)
            uid_sel_pairs = []
            seen_uids: set[int] = set()
            for addr in pl_ptrs:
                if not addr or addr < 0x10000:
                    continue
                person_shift = 0
                if verify_rtti:
                    rtti = self._read_rtti(addr, mod, img)
                    if rtti and "ACTUAL_PLAYER_AND_NON_PLAYER" in rtti:
                        person_shift = lo.player_person_shift_dual
                    elif rtti and "ACTUAL_PLAYER" not in rtti:
                        continue
                uid_raw = self.backend.read_bytes(addr + lo.player_uid + person_shift, 4)
                sel_raw = self.backend.read_bytes(addr + lo.player_history_selector + person_shift, 4)
                if not uid_raw or not sel_raw:
                    continue
                uid = struct.unpack("<I", uid_raw)[0]
                if uid in seen_uids:
                    continue
                seen_uids.add(uid)
                sel = struct.unpack("<I", sel_raw)[0]
                if sel != 0xFFFFFFFF:
                    uid_sel_pairs.append((uid, sel))

        for uid, sel in uid_sel_pairs:
            if sel == 0xFFFFFFFF or sel >= n_lists:
                continue
            lb, le, _ = struct.unpack_from("<QQQ", raw_lists, sel * 24)
            if not lb or le <= lb or (le - lb) % 4 != 0:
                continue
            cnt = (le - lb) // 4
            offs_raw = self.backend.read_bytes(lb, cnt * 4)
            if not offs_raw:
                continue
            offs = struct.unpack(f"<{cnt}I", offs_raw)
            stats["players_with_history"] += 1
            for off in offs:
                at = hdr_bytes + off
                if at + hist_layout.unit_bytes > len(archive):
                    continue
                team_id, comp_ref, _unk, year = meta_struct.unpack_from(archive, at + 1)
                kind_idx = archive[at + 31]
                if kind_idx >= len(hist_layout.kind_names):
                    continue
                kind = hist_layout.kind_names[kind_idx]
                line = bytearray(stat_layout.line_bytes)
                line[:2] = stat_layout.line_marker
                line[2:6] = archive[at + 13 : at + 17]
                line[6:11] = archive[at + 24 : at + 29]
                line[11:14] = archive[at + 17 : at + 20]
                line[14] = archive[at + 29]
                line[15:19] = archive[at + 20 : at + 24]
                line[19:139] = archive[at + 32 : at + 152]
                dec = decode_season_line(bytes(line), 0, False, stat_layout)
                starts, subs, mins, rated, avg = dec[0], dec[1], dec[2], dec[3], dec[4]
                goals = dec[5] if len(dec) > 5 else 0
                assists = dec[6] if len(dec) > 6 else 0
                rows.append(
                    LiveSeasonHistoryRow(
                        player_uid=uid,
                        season_year=int(year),
                        kind=kind,
                        competition_reference=int(comp_ref),
                        team_id=None if team_id == 0xFFFFFFFF else int(team_id),
                        starts=int(starts or 0),
                        substitute_appearances=int(subs or 0),
                        minutes=int(mins or 0),
                        rated_appearances=int(rated or 0),
                        average_rating=float(avg) if avg is not None else None,
                        goals=int(goals or 0),
                        assists=int(assists or 0),
                        club_uid=None if team_id == 0xFFFFFFFF else int(team_id),
                        club_name=None,
                    )
                )
        stats["total_rows"] = len(rows)
        return rows, stats

    def read_injury_history_readonly(
        self,
        status: LiveSessionStatus,
        *,
        resolved_im_rva: int | None = None,
    ) -> tuple[list["LiveInjuryRecord"], dict[str, int]]:
        """Read live injury history from `INJURY_MANAGER` (strictly read-only, FMD-010.9)."""
        stats: dict[str, int] = {"history_count": 0, "typed_count": 0, "active_window_count": 0}
        if status.status_code != "HAZIR" or not status.module_base or not status.profile:
            return [], stats
        im_rva = resolved_im_rva if resolved_im_rva is not None else status.profile.injury_mgr_rva
        if im_rva is None:
            return [], stats
        im = self._read_u64(status.module_base + im_rva)
        if not im or im < 0x10000:
            return [], stats
        pair = self.backend.read_bytes(im + 0xD0, 16)
        if not pair or len(pair) < 16:
            return [], stats
        hb, he = struct.unpack("<QQ", pair)
        if not hb or he <= hb or ((he - hb) & 7) != 0:
            return [], stats
        cnt = (he - hb) // 8
        raw_ptrs = self.backend.read_bytes(hb, cnt * 8)
        if not raw_ptrs:
            return [], stats
        ptrs = struct.unpack(f"<{cnt}Q", raw_ptrs)
        out: list[LiveInjuryRecord] = []
        for ep in ptrs:
            if not ep or ep < 0x10000:
                continue
            rec = self.backend.read_bytes(ep, 0x10)
            if not rec or len(rec) < 0x10:
                continue
            dt = decode_fm_date(rec[0:4])
            p_rid = struct.unpack_from("<I", rec, 4)[0]
            team_id = struct.unpack_from("<I", rec, 8)[0]
            out.append(
                LiveInjuryRecord(
                    injury_date=dt,
                    player_row_id=p_rid,
                    team_id=team_id,
                    cause_code=rec[12],
                    severity_code=rec[13],
                )
            )
        stats["history_count"] = len(out)
        return out, stats

    def read_injury_intervals_readonly(
        self,
        status: LiveSessionStatus,
        *,
        verify_rtti: bool = True,
        precomputed_pidx_to_uid: dict[int, int] | None = None,
        resolved_im_rva: int | None = None,
    ) -> tuple[dict[int, list[tuple[date, date]]], dict[str, int]]:
        """Read verified active/started injury `(start_date, end_date)` intervals from `INJURY_MANAGER + 0x70`.

        Maps each injury record's `person_index` via `*(ACTUAL_PLAYER + 0x108) + 0x60` -> `player_uid`.
        Strictly filters `start_date <= game_date` (NEVER reads future/pre-scheduled queue `+0x58`).
        Verified 98.03% (448/457) player match on Epic Games FM27 27.2.1 (FMD-011.11).
        """
        stats: dict[str, int] = {"total_records": 0, "matched_players": 0, "unmatched": 0, "future_filtered": 0}
        if status.status_code != "HAZIR" or not status.module_base or not status.profile or not status.game_date:
            return {}, stats
        im_rva = resolved_im_rva if resolved_im_rva is not None else status.profile.injury_mgr_rva
        if im_rva is None:
            return {}, stats

        mod = status.module_base
        img = status.size_of_image or 0
        lo = self.layout
        gdate = status.game_date

        if precomputed_pidx_to_uid is not None:
            pidx_to_uid = precomputed_pidx_to_uid
        else:
            # Build `person_index (p108+0x60) -> unique_id` map
            pair = self.backend.read_bytes(mod + status.profile.players_rva, 16)
            if not pair or len(pair) < 16:
                return {}, stats
            pb, pe = struct.unpack("<QQ", pair)
            if pe <= pb or ((pe - pb) & 7) != 0:
                return {}, stats
            pl_ptrs = struct.unpack(f"<{(pe - pb)//8}Q", self.backend.read_bytes(pb, pe - pb))
            pidx_to_uid = {}
            for addr in pl_ptrs:
                if not addr or addr < 0x10000:
                    continue
                shift = 0
                if verify_rtti:
                    rtti = self._read_rtti(addr, mod, img)
                    if rtti and "ACTUAL_PLAYER_AND_NON_PLAYER" in rtti:
                        shift = lo.player_person_shift_dual
                    elif rtti and "ACTUAL_PLAYER" not in rtti:
                        continue
                uid_b = self.backend.read_bytes(addr + lo.player_uid + shift, 4)
                p108_b = self.backend.read_bytes(addr + lo.player_stats, 8)
                if not uid_b or not p108_b:
                    continue
                p108 = struct.unpack("<Q", p108_b)[0]
                if p108 and p108 > 0x10000:
                    idx_b = self.backend.read_bytes(p108 + 0x60, 4)
                    if idx_b and len(idx_b) == 4:
                        pidx = struct.unpack("<I", idx_b)[0]
                        if pidx < 500_000:
                            pidx_to_uid[pidx] = struct.unpack("<I", uid_b)[0]

        im = self._read_u64(mod + im_rva)
        if not im or im < 0x10000:
            return {}, stats
        vpair = self.backend.read_bytes(im + 0x70, 16)
        if not vpair or len(vpair) < 16:
            return {}, stats
        vb, ve = struct.unpack("<QQ", vpair)
        if not vb or ve <= vb or ((ve - vb) & 7) != 0:
            return {}, stats
        cnt = (ve - vb) // 8
        stats["total_records"] = cnt
        ptrs = struct.unpack(f"<{cnt}Q", self.backend.read_bytes(vb, cnt * 8))

        intervals_by_uid: dict[int, list[tuple[date, date]]] = {}
        for ep in ptrs:
            if not ep or ep < 0x10000:
                continue
            rec = self.backend.read_bytes(ep, 0x10)
            if not rec or len(rec) < 0x10:
                continue
            d1 = decode_fm_date(rec[0:4])
            d2 = decode_fm_date(rec[4:8])
            pidx = struct.unpack_from("<I", rec, 8)[0]
            if not d1 or not d2 or d1 > d2:
                stats["unmatched"] += 1
                continue
            if d1 > gdate:
                stats["future_filtered"] += 1
                continue
            uid = pidx_to_uid.get(pidx)
            if uid is None:
                stats["unmatched"] += 1
                continue
            intervals_by_uid.setdefault(uid, []).append((d1, d2))

        stats["matched_players"] = len(intervals_by_uid)
        return intervals_by_uid, stats


@dataclass(frozen=True, slots=True)
class LiveSeasonHistoryRow:
    """Historical completed-season stat row decoded directly from live FM27 memory + `.cmt`."""

    player_uid: int
    season_year: int
    kind: str
    competition_reference: int
    team_id: int | None
    starts: int
    substitute_appearances: int
    minutes: int
    rated_appearances: int
    average_rating: float | None
    goals: int = 0
    assists: int = 0
    club_uid: int | None = None
    club_name: str | None = None


@dataclass(frozen=True, slots=True)
class LiveFullSnapshot:
    """Single-pass live FM27 memory snapshot (eliminates redundant full-database loops)."""

    players: list[PlayerRecord]
    stat_rows: list[LiveSeasonStatRow]
    comp_by_uid: dict[int, int]
    pidx_to_uid: dict[int, int]
    history_selectors: list[tuple[int, int]]
    per_player_active_injuries: dict[int, list[tuple[date, date]]]
    per_player_past_injuries: dict[int, list[tuple[date, date]]]
    stats: dict[str, int] = field(default_factory=dict)
    unreadable_injury_uids: set[int] = field(default_factory=set)


@dataclass(frozen=True, slots=True)
class LiveInjuryRecord:
    """Historical injury record decoded directly from live `INJURY_MANAGER` (+0x0D0)."""

    injury_date: date | None
    player_row_id: int
    team_id: int
    cause_code: int
    severity_code: int
