"""Strictly Read-Only FM27 Compatibility Diagnostic Collector (GPL-3.0).

HARD SAFETY & PRIVACY GUARANTEES:
  1. Strictly read-only: NEVER requests write access, NEVER modifies game memory,
     NEVER modifies save files, NEVER injects DLLs, NEVER copies game executables,
     NEVER creates memory dumps, and NEVER sends data over the network.
  2. Privacy-clean: NEVER records local file paths, Windows usernames, computer names,
     IP addresses, Steam account IDs, or personal career/manager names.
  3. Safe on unknown builds: NEVER forces an unverified memory profile; fields that
     cannot be verified safely are explicitly marked "UNVERIFIED" or "UNAVAILABLE".
"""
from __future__ import annotations

import ctypes
import ctypes.wintypes as wt
import hashlib
import json
import os
import platform
import re
import socket
import struct
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Protocol

from fmde.live_memory import (
    INVALID_HANDLE_VALUE,
    TH32CS_SNAPMODULE,
    TH32CS_SNAPMODULE32,
    LiveFM27Reader,
    MemoryBackend,
    Win32ReadOnlyMemoryBackend,
    _MODULEENTRY32W,
)
from fmde.live_profiles import LiveBuildProfile, load_windows_profiles, match_build_profile
from fmde_diagnostics import DIAG_APP_NAME, DIAG_VERSION, FMAE_TARGET_VERSION

GAME_PLUGIN_MODULE = "game_plugin.dll"

PE_MACHINE_NAMES: dict[int, str] = {
    0x8664: "x64 (AMD64)",
    0x014C: "x86 (I386)",
    0xAA64: "ARM64",
}

_SENSITIVE_PATH_RE = re.compile(r"([A-Za-z]:\\Users\\|/Users/|/home/)", re.IGNORECASE)
_IPV4_RE = re.compile(r"\b(?:(?:25[0-5]|2[0-4]\d|1?\d?\d)\.){3}(?:25[0-5]|2[0-4]\d|1?\d?\d)\b")


@dataclass(frozen=True)
class BinaryPeInfo:
    """Privacy-safe technical metadata for a game binary (no full file path stored)."""

    module_name: str
    available: bool
    sha256: str = "UNAVAILABLE"
    file_version: str = "UNAVAILABLE"
    product_version: str = "UNAVAILABLE"
    pe_timestamp: int | None = None
    pe_timestamp_hex: str = "UNAVAILABLE"
    pe_timestamp_utc: str = "UNAVAILABLE"
    pe_image_size: int | None = None
    pe_image_size_hex: str = "UNAVAILABLE"
    architecture: str = "UNAVAILABLE"


@dataclass
class DiagnosticReport:
    """Complete privacy-sanitized compatibility report for FM27."""

    tool_name: str
    tool_version: str
    fmae_target_version: str
    report_schema_version: str
    generated_utc: str
    readonly_mode: bool
    network_used: bool

    # Process & Platform
    fm_process_found: bool
    connection_status: str
    error_code: str
    process_name: str
    process_architecture: str
    detected_platform: str
    platform_detection_method: str
    detected_game_version: str
    detected_unity_version: str
    detected_edition_type: str  # "FULL", "DEMO", "UNVERIFIED", "UNAVAILABLE"
    edition_detection_method: str

    # Binary PE metadata (main EXE + game_plugin.dll used by FMAE profiles)
    game_exe: BinaryPeInfo
    game_plugin: BinaryPeInfo

    # Profile matching & safe read-only probe results
    profile_match_status: str  # "MATCHED", "UNMATCHED", "UNAVAILABLE"
    matched_profile_name: str
    matched_profile_file: str
    matched_profile_storefront: str
    unsupported_reason: str
    readonly_probe_status_code: str
    career_loaded: str  # "YES", "NO", "UNVERIFIED", "UNAVAILABLE"
    game_date_readable: str  # "YES", "NO", "UNVERIFIED", "UNAVAILABLE"
    player_count_readable: str  # integer as string, "UNVERIFIED", or "UNAVAILABLE"

    # Summary of bundled profiles (for quick comparison)
    loaded_profile_count: int
    known_profiles_for_platform: list[dict[str, Any]] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)
    # Aggregate privacy-safe multi-platform data & analysis telemetry (NO individual player records)
    analysis_telemetry: dict[str, Any] = field(default_factory=dict)

    candidate: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    def to_json_str(self) -> str:
        raw = json.dumps(self.to_dict(), indent=2, ensure_ascii=False)
        assert_sanitized_text(raw)
        return raw

    def to_text_str(self) -> str:
        lines = [
            "======================================================================",
            f"  {self.tool_name} v{self.tool_version}",
            f"  Target FMAE Version: v{self.fmae_target_version}  |  Read-Only: YES  |  Network: NO",
            f"  Generated (UTC): {self.generated_utc}",
            "======================================================================",
            "",
            "[1] FM27 PROCESS & PLATFORM",
            f"  FM27 Process Found      : {'YES' if self.fm_process_found else 'NO'}",
            f"  Connection Status       : {self.connection_status}",
            f"  Error Code              : {self.error_code}",
            f"  Process Name            : {self.process_name}",
            f"  Process Architecture    : {self.process_architecture}",
            f"  Detected Platform       : {self.detected_platform} ({self.platform_detection_method})",
            f"  Detected FM Version     : {self.detected_game_version}",
            f"  Detected Unity Version  : {self.detected_unity_version}",
            f"  Detected Edition Type   : {self.detected_edition_type} ({self.edition_detection_method})",
            "",
            "[2] MAIN EXECUTABLE (PE METADATA — NO FILE PATH COLLECTED)",
            f"  Module Name             : {self.game_exe.module_name}",
            f"  File Version            : {self.game_exe.file_version}",
            f"  Product Version         : {self.game_exe.product_version}",
            f"  EXE SHA-256             : {self.game_exe.sha256}",
            f"  PE Timestamp            : {self.game_exe.pe_timestamp_hex} ({self.game_exe.pe_timestamp_utc})",
            f"  PE Image Size           : {self.game_exe.pe_image_size_hex} ({self.game_exe.pe_image_size if self.game_exe.pe_image_size is not None else 'UNAVAILABLE'})",
            f"  Architecture            : {self.game_exe.architecture}",
            "",
            "[3] GAME ENGINE MODULE (game_plugin.dll — USED FOR FMAE PROFILE MATCHING)",
            f"  Module Loaded           : {'YES' if self.game_plugin.available else 'NO'}",
            f"  File Version            : {self.game_plugin.file_version}",
            f"  Module SHA-256          : {self.game_plugin.sha256}",
            f"  PE Timestamp            : {self.game_plugin.pe_timestamp_hex} ({self.game_plugin.pe_timestamp_utc})",
            f"  PE Image Size           : {self.game_plugin.pe_image_size_hex} ({self.game_plugin.pe_image_size if self.game_plugin.pe_image_size is not None else 'UNAVAILABLE'})",
            f"  Architecture            : {self.game_plugin.architecture}",
            "",
            "[4] FMAE PROFILE MATCHING & SAFE READ-ONLY CHECKS",
            f"  Loaded FMAE Profiles    : {self.loaded_profile_count}",
            f"  Profile Match Status    : {self.profile_match_status}",
            f"  Matched Profile         : {self.matched_profile_name} ({self.matched_profile_file})",
            f"  Matched Storefront      : {self.matched_profile_storefront}",
            f"  Unsupported Reason      : {self.unsupported_reason}",
            f"  Read-Only Probe Code    : {self.readonly_probe_status_code}",
            f"  Active Career Loaded    : {self.career_loaded}",
            f"  Game Date Readable      : {self.game_date_readable}",
            f"  Player Count Readable   : {self.player_count_readable}",
        ]
        if self.known_profiles_for_platform:
            lines.append("")
            lines.append("[5] KNOWN FMAE PROFILES FOR DETECTED PLATFORM")
            for kp in self.known_profiles_for_platform:
                lines.append(
                    f"  - {kp['name']} ({kp['profile_file']}): "
                    f"ts={kp['link_timestamp_hex']}, size={kp['size_of_image_hex']}"
                )
        if self.analysis_telemetry:
            lines.append("")
            lines.append("[6] MULTI-PLATFORM DATA SOURCES & AGGREGATE ANALYSIS SUMMARY")
            ds = self.analysis_telemetry.get("data_sources") or {}
            if ds:
                lines.append(
                    "  Data Sources            : "
                    + ", ".join(f"{k}={v}" for k, v in ds.items())
                )
            prs = self.analysis_telemetry.get("player_read_summary") or {}
            if prs:
                lines.append(
                    f"  Player Read Summary     : scanned={prs.get('scanned', 0)}, valid={prs.get('valid', 0)}, "
                    f"skipped_rtti={prs.get('skipped_rtti', 0)}, skipped_invalid={prs.get('skipped_invalid', 0)}, "
                    f"duplicate_uid={prs.get('duplicate_uid', 0)}"
                )
            sc = self.analysis_telemetry.get("stats_coverage") or {}
            if sc:
                lines.append(
                    f"  Stats Coverage          : league={sc.get('current_season_league', 0)}, "
                    f"cup={sc.get('current_season_cup', 0)}, cont={sc.get('current_season_continental', 0)}, "
                    f"overall={sc.get('current_season_overall', 0)}, "
                    f"history_players={sc.get('history_players', 0)}, history_rows={sc.get('history_rows', 0)}"
                )
            ic = self.analysis_telemetry.get("injury_coverage") or {}
            if ic:
                lines.append(
                    f"  Injury Coverage         : active_players={ic.get('active_injury_players', 0)}, "
                    f"past_players={ic.get('past_injury_players', 0)}, "
                    f"unverified_players={ic.get('unverified_injury_players', 0)}, "
                    f"verified={ic.get('injury_data_verified', False)}"
                )
            tm = self.analysis_telemetry.get("timing") or {}
            if tm:
                lines.append(
                    f"  Timing (seconds)        : data_collection={tm.get('data_collection_seconds', 0.0)}s, "
                    f"analysis={tm.get('analysis_seconds', 0.0)}s"
                )
            es = self.analysis_telemetry.get("evaluation_scope") or {}
            if es:
                lines.append(
                    f"  Evaluation Scope        : package={es.get('selected_package', '-')}, "
                    f"cap=+-{es.get('effective_cap', '-')}, reliability={es.get('reliability', '-')}, "
                    f"seasons={es.get('seasons_evaluated', [])}"
                )
            pa = self.analysis_telemetry.get("aggregate_pa_summary") or {}
            if pa:
                lines.append(
                    f"  Aggregate PA Results    : evaluated={pa.get('evaluated', 0)}, up={pa.get('up', 0)}, "
                    f"down={pa.get('down', 0)}, unchanged={pa.get('unchanged', 0)}, skipped={pa.get('skipped', 0)}, "
                    f"gained=+{pa.get('total_gained', 0)}, lost=-{pa.get('total_lost', 0)}, net={pa.get('net_pa', 0)}"
                )
            wl = self.analysis_telemetry.get("live_write_lock") or {}
            if wl:
                lines.append(
                    f"  Live Write Lock         : live_write_verified={wl.get('live_write_verified', False)}, "
                    f"live_write_enabled={wl.get('live_write_enabled', wl.get('live_write_verified', False))}, "
                    f"apply_locked={wl.get('apply_locked', True)}, rollback_locked={wl.get('rollback_locked', True)}"
                )
        if self.notes:
            lines.append("")
            lines.append("[NOTES]")
            for n in self.notes:
                lines.append(f"  * {n}")
        lines.append("")
        lines.append("Privacy Check: No file paths, usernames, PC names, IPs, Steam IDs, or memory dumps included.")
        txt = "\n".join(lines) + "\n"
        assert_sanitized_text(txt)
        return txt


def assert_sanitized_text(text: str) -> None:
    """Fail-closed privacy guard ensuring no personal paths, usernames, hostnames, or IPs leak."""
    if _SENSITIVE_PATH_RE.search(text):
        raise ValueError("Privacy guard triggered: local user path detected in diagnostic report.")
    if _IPV4_RE.search(text):
        raise ValueError("Privacy guard triggered: IPv4 address detected in diagnostic report.")
    user = os.environ.get("USERNAME") or os.environ.get("USER") or ""
    if len(user) >= 4 and re.search(rf"\b{re.escape(user)}\b", text, re.IGNORECASE):
        # Allow developer's own public brand name "Cem Alantor" ONLY when paired with "Alantor"
        cleaned = re.sub(r"Cem\s+Alantor", "", text, flags=re.IGNORECASE)
        if re.search(rf"\b{re.escape(user)}\b", cleaned, re.IGNORECASE):
            raise ValueError("Privacy guard triggered: local OS username detected in diagnostic report.")
    host = socket.gethostname() or ""
    if len(host) >= 5 and re.search(rf"\b{re.escape(host)}\b", text, re.IGNORECASE):
        raise ValueError("Privacy guard triggered: local computer hostname detected in diagnostic report.")


def parse_pe_file_readonly(path: Path) -> tuple[int | None, int | None, str]:
    """Read PE link_timestamp, size_of_image, and architecture strictly read-only."""
    try:
        with path.open("rb") as f:
            hdr = f.read(0x2000)
        if len(hdr) < 0x100 or hdr[:2] != b"MZ":
            return None, None, "UNAVAILABLE"
        pe = struct.unpack_from("<i", hdr, 0x3C)[0]
        if pe < 64 or pe + 0x58 > len(hdr):
            return None, None, "UNAVAILABLE"
        if struct.unpack_from("<I", hdr, pe)[0] != 0x00004550:
            return None, None, "UNAVAILABLE"
        machine = struct.unpack_from("<H", hdr, pe + 4)[0]
        ts = struct.unpack_from("<I", hdr, pe + 8)[0]
        magic = struct.unpack_from("<H", hdr, pe + 24)[0]
        img_size = struct.unpack_from("<I", hdr, pe + 0x50)[0] if magic in (0x010B, 0x020B) else None
        arch = PE_MACHINE_NAMES.get(machine, f"0x{machine:04X}")
        return int(ts), (int(img_size) if img_size is not None else None), arch
    except Exception:
        return None, None, "UNAVAILABLE"


def sha256_file_readonly(path: Path) -> str:
    """Compute SHA-256 of a local file strictly read-only without copying it."""
    try:
        h = hashlib.sha256()
        with path.open("rb") as f:
            for chunk in iter(lambda: f.read(1 << 20), b""):
                h.update(chunk)
        return h.hexdigest()
    except Exception:
        return "UNAVAILABLE"


def read_win_file_versions_readonly(path: Path) -> tuple[str, str]:
    """Read FileVersion and ProductVersion via Windows version.dll (strictly read-only)."""
    if os.name != "nt":
        return "UNAVAILABLE", "UNAVAILABLE"
    try:
        ver = ctypes.WinDLL("version", use_last_error=True)
        ver.GetFileVersionInfoSizeW.argtypes = [wt.LPCWSTR, ctypes.POINTER(wt.DWORD)]
        ver.GetFileVersionInfoSizeW.restype = wt.DWORD
        ver.GetFileVersionInfoW.argtypes = [wt.LPCWSTR, wt.DWORD, wt.DWORD, ctypes.c_void_p]
        ver.GetFileVersionInfoW.restype = wt.BOOL
        ver.VerQueryValueW.argtypes = [ctypes.c_void_p, wt.LPCWSTR, ctypes.POINTER(ctypes.c_void_p), ctypes.POINTER(wt.UINT)]
        ver.VerQueryValueW.restype = wt.BOOL

        pstr = str(path)
        dummy = wt.DWORD(0)
        size = ver.GetFileVersionInfoSizeW(pstr, ctypes.byref(dummy))
        if not size:
            return "UNAVAILABLE", "UNAVAILABLE"
        buf = ctypes.create_string_buffer(size)
        if not ver.GetFileVersionInfoW(pstr, 0, size, buf):
            return "UNAVAILABLE", "UNAVAILABLE"

        # Fixed VS_FIXEDFILEINFO block
        lp = ctypes.c_void_p()
        ul = wt.UINT(0)
        file_ver = "UNAVAILABLE"
        prod_ver = "UNAVAILABLE"
        if ver.VerQueryValueW(buf, "\\", ctypes.byref(lp), ctypes.byref(ul)) and ul.value >= 52:
            raw = ctypes.string_at(lp.value, 52)
            sig, _, f_ms, f_ls, p_ms, p_ls = struct.unpack_from("<6I", raw, 0)
            if sig == 0xFEEF04BD:
                file_ver = f"{f_ms >> 16}.{f_ms & 0xFFFF}.{f_ls >> 16}.{f_ls & 0xFFFF}"
                prod_ver = f"{p_ms >> 16}.{p_ms & 0xFFFF}.{p_ls >> 16}.{p_ls & 0xFFFF}"

        # Try StringFileInfo for human-readable ProductVersion if available
        lp_tr = ctypes.c_void_p()
        ul_tr = wt.UINT(0)
        if ver.VerQueryValueW(buf, "\\VarFileInfo\\Translation", ctypes.byref(lp_tr), ctypes.byref(ul_tr)) and ul_tr.value >= 4:
            lang, cp = struct.unpack("<HH", ctypes.string_at(lp_tr.value, 4))
            for key, is_prod in (("FileVersion", False), ("ProductVersion", True)):
                lp_s = ctypes.c_void_p()
                ul_s = wt.UINT(0)
                sub = f"\\StringFileInfo\\{lang:04x}{cp:04x}\\{key}"
                if ver.VerQueryValueW(buf, sub, ctypes.byref(lp_s), ctypes.byref(ul_s)) and ul_s.value > 1:
                    sval = ctypes.wstring_at(lp_s.value).strip()
                    if sval:
                        if is_prod:
                            prod_ver = sval
                        else:
                            file_ver = sval
        return file_ver, prod_ver
    except Exception:
        return "UNAVAILABLE", "UNAVAILABLE"


def _fmt_ts_utc(ts: int | None) -> str:
    if ts is None or ts <= 0:
        return "UNAVAILABLE"
    try:
        return datetime.fromtimestamp(ts, tz=timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC")
    except Exception:
        return "UNAVAILABLE"


def build_binary_pe_info(module_name: str, file_path: Path | None) -> BinaryPeInfo:
    try:
        if file_path is None or not file_path.is_file():
            return BinaryPeInfo(module_name=module_name, available=False)
    except OSError:
        return BinaryPeInfo(module_name=module_name, available=False)
    ts, img_sz, arch = parse_pe_file_readonly(file_path)
    fver, pver = read_win_file_versions_readonly(file_path)
    digest = sha256_file_readonly(file_path)
    return BinaryPeInfo(
        module_name=module_name,
        available=True,
        sha256=digest,
        file_version=fver,
        product_version=pver,
        pe_timestamp=ts,
        pe_timestamp_hex=f"0x{ts:08X}" if ts is not None else "UNAVAILABLE",
        pe_timestamp_utc=_fmt_ts_utc(ts),
        pe_image_size=img_sz,
        pe_image_size_hex=f"0x{img_sz:08X}" if img_sz is not None else "UNAVAILABLE",
        architecture=arch,
    )


class DiagnosticInspector(Protocol):
    """Abstract read-only OS inspector for live testing and deterministic unit tests."""

    def find_fm_process(self) -> tuple[int, str] | None: ...
    def inspect_process_modules(
        self, pid: int, process_name: str
    ) -> tuple[BinaryPeInfo, BinaryPeInfo, str, str, str, str]: ...


class Win32ReadOnlyDiagnosticInspector:
    """Strictly read-only Win32 process & module inspector (no write permissions ever requested)."""

    def __init__(self) -> None:
        self._mem = Win32ReadOnlyMemoryBackend()
        self._kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)

    def find_fm_process(self) -> tuple[int, str] | None:
        return self._mem.find_fm_process()

    def inspect_process_modules(
        self, pid: int, process_name: str
    ) -> tuple[BinaryPeInfo, BinaryPeInfo, str, str, str, str]:
        """Inspect loaded modules via Toolhelp32Snapshot (read-only) without storing any file paths."""
        snap = self._kernel32.CreateToolhelp32Snapshot(TH32CS_SNAPMODULE | TH32CS_SNAPMODULE32, pid)
        if snap == INVALID_HANDLE_VALUE:
            return (
                BinaryPeInfo(module_name=process_name, available=False),
                BinaryPeInfo(module_name=GAME_PLUGIN_MODULE, available=False),
                "UNKNOWN",
                "module_snapshot_unavailable",
                "UNVERIFIED",
                "unverified",
            )
        exe_path: Path | None = None
        plugin_path: Path | None = None
        loaded_names: set[str] = set()
        try:
            me = _MODULEENTRY32W()
            me.dwSize = ctypes.sizeof(_MODULEENTRY32W)
            ok = self._kernel32.Module32FirstW(snap, ctypes.byref(me))
            proc_low = process_name.lower()
            plug_low = GAME_PLUGIN_MODULE.lower()
            while ok:
                mname = me.szModule.lower()
                loaded_names.add(mname)
                if mname == proc_low and exe_path is None:
                    exe_path = Path(me.szExePath)
                elif mname == plug_low and plugin_path is None:
                    plugin_path = Path(me.szExePath)
                ok = self._kernel32.Module32NextW(snap, ctypes.byref(me))
        finally:
            self._kernel32.CloseHandle(snap)

        plat, plat_method = _detect_platform_safe(loaded_names, exe_path)
        ed_type, ed_method = _detect_edition_safe(process_name, exe_path)
        exe_info = build_binary_pe_info(process_name, exe_path)
        plugin_info = build_binary_pe_info(GAME_PLUGIN_MODULE, plugin_path)
        return exe_info, plugin_info, plat, plat_method, ed_type, ed_method


def _detect_platform_safe(loaded_module_names: set[str], exe_path: Path | None) -> tuple[str, str]:
    """Detect storefront conservatively without trusting standalone Steam DLLs.

    FM27 Unity builds on Epic Games can load `steam_api64.dll` / Steam overlay DLLs,
    so standalone Steam DLL presence is NEVER treated as definitive proof of Steam.
    File paths are inspected in memory only and are NEVER stored or returned.
    """
    if exe_path is not None:
        low = str(exe_path).lower()
        parent = exe_path.parent
        if "epic games" in low or "epicgames" in low or (parent / ".egstore").is_dir():
            return "epic", "install_metadata"
        if "steamapps" in low or (parent / "steam_appid.txt").is_file():
            return "steam", "install_metadata"
        if "windowsapps" in low or "xboxgames" in low or (parent / "MicrosoftGame.config").is_file():
            return "gamepass", "install_metadata"

    # Secondary check: only unambiguous storefront runtimes (never standalone Steam DLL)
    has_eos = any(m.startswith("eossdk") for m in loaded_module_names)
    has_gp = any(m in loaded_module_names for m in ("xgameruntime.dll", "gamingservices.dll"))
    if has_eos and not has_gp:
        return "epic", "eos_sdk_dll"
    if has_gp and not has_eos:
        return "gamepass", "xbox_runtime_dll"
    return "UNKNOWN", "unverified"


def _detect_edition_safe(process_name: str, exe_path: Path | None) -> tuple[str, str]:
    """Detect Demo vs Full edition conservatively (no file paths stored)."""
    if "demo" in process_name.lower():
        return "DEMO", "process_name"
    if exe_path is not None:
        # Check only immediate game folder name (e.g. "Football Manager 27 Demo")
        folder_low = exe_path.parent.name.lower()
        if "demo" in folder_low:
            return "DEMO", "install_folder_name"
    return "UNVERIFIED", "unverified"


def _aggregate_only(raw: dict) -> dict:
    """Discard free text and unknown fields before either report is serialized."""
    allowed = {
        "player_read_summary": "scanned valid skipped_rtti skipped_invalid duplicate_uid",
        "stats_coverage": "current_season_league current_season_cup current_season_continental current_season_overall history_players history_rows",
        "injury_coverage": "active_injury_players past_injury_players unverified_injury_players injury_data_verified",
        "timing": "data_collection_seconds analysis_seconds",
        "evaluation_scope": "effective_cap uses_ongoing_season",
        "aggregate_pa_summary": "total_players evaluated up down unchanged skipped total_gained total_lost net_pa",
        "live_write_lock": "live_write_verified live_write_enabled apply_locked rollback_locked",
    }
    out = {}
    for group, keys in allowed.items():
        values = raw.get(group)
        if isinstance(values, dict):
            out[group] = {k: values[k] for k in keys.split() if type(values.get(k)) in (int, float, bool)}
    for group in ("evaluation_scope", "stats_coverage"):
        if group in out:
            years = raw[group].get("seasons_evaluated")
            if isinstance(years, list):
                out[group]["seasons_evaluated"] = [y for y in years if type(y) is int and 1900 <= y <= 2300]
    if "evaluation_scope" in out:
        scope = raw["evaluation_scope"]
        for key, choices in (("selected_package", "1m 2m 3m 6m half_season full_season 1y 2y 3y 5y custom_range all_career"),
                             ("reliability", "KESIN_DEGERLENDIRME YAKLASIK_DEGERLENDIRME YETERSIZ_VERI ORTA")):
            if scope.get(key) in choices.split():
                out["evaluation_scope"][key] = scope[key]
    sources = raw.get("data_sources")
    if isinstance(sources, dict):
        out["data_sources"] = {k: sources[k] for k in ("players_and_stats", "playing_history", "active_injuries", "past_injuries")
                               if sources.get(k) in ("VERIFIED", "UNVERIFIED", "VERIFIED_PLAYER_OBJ", "VERIFIED_PROFILE",
                                                     "VERIFIED_PROFILE_EMPTY", "VERIFIED_RTTI", "VERIFIED_RTTI_EMPTY", "VERIFIED_COMPANION_SAVE")}
    return out


def run_diagnostics(
    *,
    discover_unknown: bool = False,
    inspector: DiagnosticInspector | None = None,
    memory_backend: MemoryBackend | None = None,
    profiles: list[LiveBuildProfile] | None = None,
    analysis_telemetry: dict[str, Any] | None = None,
) -> DiagnosticReport:
    """Execute full strictly read-only FM27 compatibility diagnostics."""
    now_utc = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC")
    analysis_telemetry = _aggregate_only(analysis_telemetry or {})
    insp = inspector or Win32ReadOnlyDiagnosticInspector()
    all_profiles = profiles if profiles is not None else load_windows_profiles()

    found = insp.find_fm_process()
    if not found:
        return DiagnosticReport(
            tool_name=DIAG_APP_NAME,
            tool_version=DIAG_VERSION,
            fmae_target_version=FMAE_TARGET_VERSION,
            report_schema_version="1.0",
            generated_utc=now_utc,
            readonly_mode=True,
            network_used=False,
            fm_process_found=False,
            connection_status="FM27_NOT_RUNNING",
            error_code="OYUN_BULUNAMADI",
            process_name="UNAVAILABLE",
            process_architecture="UNAVAILABLE",
            detected_platform="UNAVAILABLE",
            platform_detection_method="UNAVAILABLE",
            detected_game_version="UNAVAILABLE",
            detected_unity_version="UNAVAILABLE",
            detected_edition_type="UNAVAILABLE",
            edition_detection_method="UNAVAILABLE",
            game_exe=BinaryPeInfo(module_name="fm.exe", available=False),
            game_plugin=BinaryPeInfo(module_name=GAME_PLUGIN_MODULE, available=False),
            profile_match_status="UNAVAILABLE",
            matched_profile_name="UNAVAILABLE",
            matched_profile_file="UNAVAILABLE",
            matched_profile_storefront="UNAVAILABLE",
            unsupported_reason="FM27 process is not running. Launch FM27 and re-run diagnostics.",
            readonly_probe_status_code="OYUN_BULUNAMADI",
            career_loaded="UNAVAILABLE",
            game_date_readable="UNAVAILABLE",
            player_count_readable="UNAVAILABLE",
            loaded_profile_count=len(all_profiles),
            notes=["Start Football Manager 27 (and optionally load a career) before running diagnostics."],
            analysis_telemetry=dict(analysis_telemetry or {}),
        )

    pid, proc_name = found
    exe_info, plugin_info, detected_plat, plat_method, ed_type, ed_method = insp.inspect_process_modules(pid, proc_name)
    proc_arch = exe_info.architecture if exe_info.architecture != "UNAVAILABLE" else platform.machine()

    # Real FM27 version comes from game_plugin.dll; Unity engine version comes from fm.exe
    fm_ver_from_plugin = (
        plugin_info.file_version
        if plugin_info.file_version != "UNAVAILABLE"
        else plugin_info.product_version
    )
    unity_ver_from_exe = (
        exe_info.file_version
        if exe_info.file_version != "UNAVAILABLE"
        else exe_info.product_version
    )

    # Match game_plugin.dll PE signature against verified FMAE build profiles
    matched: LiveBuildProfile | None = None
    if plugin_info.pe_timestamp is not None and plugin_info.pe_image_size is not None:
        matched = match_build_profile(plugin_info.pe_timestamp, plugin_info.pe_image_size, all_profiles)

    # If a verified profile matched, its storefront is authoritative; otherwise keep verified platform or UNKNOWN
    final_plat = matched.storefront if matched is not None else detected_plat
    final_plat_method = (
        "matched_profile"
        if matched is not None and detected_plat.lower() != matched.storefront.lower()
        else plat_method
    )
    if not final_plat or final_plat.lower() == "unknown":
        final_plat = "UNKNOWN"

    # Edition type: explicit DEMO stays DEMO; matched full profile -> FULL; else UNVERIFIED
    if ed_type == "UNVERIFIED" and matched is not None:
        ed_type = "FULL"
        ed_method = "matched_profile"

    known_for_plat = [
        {
            "name": p.name,
            "profile_file": p.profile_file,
            "storefront": p.storefront,
            "link_timestamp": p.link_timestamp,
            "link_timestamp_hex": f"0x{p.link_timestamp:08X}",
            "size_of_image": p.size_of_image,
            "size_of_image_hex": f"0x{p.size_of_image:08X}",
        }
        for p in all_profiles
        if final_plat == "UNKNOWN" or p.storefront.lower() == final_plat.lower()
    ][:12]

    notes: list[str] = []
    if matched is not None:
        # Run existing verified read-only probe ONLY when exact PE profile matched
        reader = LiveFM27Reader(backend=memory_backend, profiles=all_profiles)
        try:
            st = reader.probe_status()
            if st.status_code == "HAZIR" and st.module_base and st.size_of_image:
                if not matched.live_write_enabled:
                    notes.append("Read-only profile matched (live PA writing is safely disabled).")
                elif not matched.live_write_verified:
                    notes.append("RC profile matched: live PA writing is enabled with full safety checks (live write not yet verified in real environment).")
                if st.profile != matched or st.pid != pid:
                    raise RuntimeError("FM session changed during inspection")
        finally:
            reader.close()

        probe_code = st.status_code
        if probe_code == "HAZIR":
            conn_status = "SUPPORTED_READY"
            err_code = "NONE"
            career_loaded = "YES"
            date_ok = "YES" if st.game_date is not None else "NO"
            pl_cnt = str(st.player_count)
        elif probe_code == "AKTIF_KARIYER_YOK":
            conn_status = "SUPPORTED_NO_CAREER"
            err_code = "AKTIF_KARIYER_YOK"
            career_loaded = "NO"
            date_ok = "UNAVAILABLE"
            pl_cnt = "UNAVAILABLE"
            notes.append("Build profile matched! Load a career in FM27 to verify live date & player count readability.")
        else:
            conn_status = "SUPPORTED_PROBE_WARNING"
            err_code = probe_code
            career_loaded = "UNVERIFIED"
            date_ok = "UNVERIFIED"
            pl_cnt = "UNVERIFIED"

        detected_ver = fm_ver_from_plugin if fm_ver_from_plugin != "UNAVAILABLE" else matched.name

        telem = dict(analysis_telemetry or {})
        telem.setdefault(
            "live_write_lock",
            {
                "live_write_verified": bool(matched.live_write_verified),
                "live_write_enabled": bool(matched.live_write_enabled),
                "apply_locked": not bool(matched.live_write_enabled),
                "rollback_locked": not bool(matched.live_write_enabled),
            },
        )
        telem.setdefault(
            "data_sources",
            {
                "players_and_stats": "UNVERIFIED",
                "playing_history": "VERIFIED_PROFILE" if matched.player_stats_mgr_rva is not None else "UNVERIFIED",
                "active_injuries": "VERIFIED_PROFILE" if matched.injury_mgr_rva is not None else "UNVERIFIED",
                "past_injuries": "VERIFIED_PROFILE" if matched.injury_mgr_rva is not None else "UNVERIFIED",
            },
        )

        return DiagnosticReport(
            tool_name=DIAG_APP_NAME,
            tool_version=DIAG_VERSION,
            fmae_target_version=FMAE_TARGET_VERSION,
            report_schema_version="1.2",
            generated_utc=now_utc,
            readonly_mode=True,
            network_used=False,
            fm_process_found=True,
            connection_status=conn_status,
            error_code=err_code,
            process_name=proc_name,
            process_architecture=proc_arch,
            detected_platform=final_plat,
            platform_detection_method=final_plat_method,
            detected_game_version=detected_ver,
            detected_unity_version=unity_ver_from_exe,
            detected_edition_type=ed_type,
            edition_detection_method=ed_method,
            game_exe=exe_info,
            game_plugin=plugin_info,
            profile_match_status="MATCHED",
            matched_profile_name=matched.name,
            matched_profile_file=matched.profile_file,
            matched_profile_storefront=matched.storefront,
            unsupported_reason="NONE",
            readonly_probe_status_code=probe_code,
            career_loaded=career_loaded,
            game_date_readable=date_ok,
            player_count_readable=pl_cnt,
            loaded_profile_count=len(all_profiles),
            known_profiles_for_platform=known_for_plat,
            notes=notes,
            analysis_telemetry=telem,
        )

    candidate = {}
    if discover_unknown and plugin_info.available:
        from fmde.discovery import survey

        reader = LiveFM27Reader(backend=memory_backend, profiles=all_profiles)
        try:
            status = reader.probe_status()
            if (status.pid, status.link_timestamp, status.size_of_image) == (
                    pid, plugin_info.pe_timestamp, plugin_info.pe_image_size):
                candidate = survey(reader, status)
                notes.append("Discovery evidence only. Data decoding and writing remain disabled.")
        finally:
            reader.close()

    # Unmatched build: NEVER force an unverified memory profile!
    if not plugin_info.available:
        unsup_reason = "GAME_PLUGIN_DLL_NOT_LOADED_OR_INACCESSIBLE"
        err_code = "GAME_PLUGIN_BULUNAMADI"
        notes.append("game_plugin.dll was not visible in the process module list (game may still be starting).")
    else:
        unsup_reason = (
            f"NO_MATCHING_PROFILE_FOR_GAME_PLUGIN_SIGNATURE "
            f"(ts={plugin_info.pe_timestamp_hex}, size={plugin_info.pe_image_size_hex})"
        )
        err_code = "DESTEKLENMEYEN_SURUM"
        notes.append(
            "No existing FMAE profile matches this game_plugin.dll PE Timestamp + Image Size. "
            "Memory offsets were NOT guessed or forced."
        )

    return DiagnosticReport(
        tool_name=DIAG_APP_NAME,
        tool_version=DIAG_VERSION,
        fmae_target_version=FMAE_TARGET_VERSION,
        report_schema_version="1.1",
        generated_utc=now_utc,
        readonly_mode=True,
        network_used=False,
        fm_process_found=True,
        connection_status="UNSUPPORTED_BUILD",
        candidate=candidate,
        error_code=err_code,
        process_name=proc_name,
        process_architecture=proc_arch,
        detected_platform=final_plat,
        platform_detection_method=final_plat_method,
        detected_game_version=fm_ver_from_plugin,
        detected_unity_version=unity_ver_from_exe,
        detected_edition_type=ed_type,
        edition_detection_method=ed_method,
        game_exe=exe_info,
        game_plugin=plugin_info,
        profile_match_status="UNMATCHED",
        matched_profile_name="UNAVAILABLE",
        matched_profile_file="UNAVAILABLE",
        matched_profile_storefront="UNAVAILABLE",
        unsupported_reason=unsup_reason,
        readonly_probe_status_code="DESTEKLENMEYEN_SURUM",
        career_loaded="UNVERIFIED",
        game_date_readable="UNVERIFIED",
        player_count_readable="UNVERIFIED",
        loaded_profile_count=len(all_profiles),
        known_profiles_for_platform=known_for_plat,
        notes=notes,
    )
