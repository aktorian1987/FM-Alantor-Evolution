"""Data-driven, extensible localization core for FM Alantor Evolution (FMAE).

Built-in locales live in `fmde_desktop/locales/*.json` (bundled into PyInstaller `_MEIPASS`).
External community locales can be dropped as pure UTF-8 JSON files into the user `locales/`
folder next to `FMAE.exe` (or `<repo_root>/locales/` in source runs) and are detected on restart.

Security & resilience invariants:
  - External locales are strictly validated JSON data only (never Python/scripts/executables).
  - External files can NEVER overwrite built-in languages (`tr`, `en`, ...).
  - Fallback order: target language -> `en` -> `tr` -> key.
  - Broken files, duplicate codes, invalid types, or mismatched placeholders are isolated with
    clear diagnostics and never crash the application.
"""
from __future__ import annotations

import ctypes
import json
import locale
import os
import re
import sys
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from typing import Any

_PLACEHOLDER_RE = re.compile(r"\{([a-zA-Z0-9_]+)(?:[!:][^}]*)?\}")
_BCP47_VALID_RE = re.compile(r"^[a-z]{2,3}(?:-[A-Z][a-z]{3})?(?:-(?:[A-Z]{2}|\d{3}))?$")
_TRADITIONAL_ZH_PREFIXES = ("zh-tw", "zh-hk", "zh-mo", "zh-hant")
_BUILTIN_ORDER = ("tr", "en")

_ENGINE_ERROR_KEYS: tuple[tuple[str, str], ...] = (
    ("OTURUM_DEGISTI", "err_session_changed"),
    ("IPTAL_EDILDI", "err_cancelled"),
    ("ERISIM_REDDEDILDI", "err_access_denied"),
    ("GECERSIZ_PROFIL", "err_invalid_profile"),
    ("BAGLANTI_KESILDI", "err_disconnected"),
)


@dataclass(frozen=True, slots=True)
class LocaleInfo:
    """Metadata descriptor for one registered UI language."""

    code: str
    native_name: str
    english_name: str
    short_label: str
    locale_tags: tuple[str, ...]
    decimal_sep: str
    thousands_sep: str
    date_format: str
    qt_date_format: str
    contributors: tuple[str, ...]
    is_builtin: bool
    source_path: Path | None = None


def builtin_locales_dir() -> Path:
    """Return built-in locales directory (supports both source checkout and PyInstaller `_MEIPASS`)."""
    meipass = getattr(sys, "_MEIPASS", None)
    if meipass:
        cand = Path(meipass) / "fmde_desktop" / "locales"
        if cand.is_dir():
            return cand
    return Path(__file__).resolve().parent / "locales"


def external_locales_dir() -> Path:
    """Return external user locales directory (`locales/` next to `FMAE.exe` or repo root)."""
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent / "locales"
    return Path(__file__).resolve().parent.parent / "locales"


def normalize_language_code(code: str | None) -> str:
    """Normalize a language tag to canonical BCP 47 casing (e.g. `zh_cn` -> `zh-CN`, `TR` -> `tr`)."""
    if not code or not isinstance(code, str):
        return ""
    raw = code.strip().replace("_", "-")
    if not raw:
        return ""
    parts = [p for p in raw.split("-") if p]
    if not parts:
        return ""
    norm: list[str] = [parts[0].lower()]
    for sub in parts[1:]:
        if len(sub) == 4 and sub.isalpha():
            norm.append(sub.capitalize())
        elif (len(sub) == 2 and sub.isalpha()) or (len(sub) == 3 and sub.isdigit()):
            norm.append(sub.upper())
        else:
            norm.append(sub.lower())
    return "-".join(norm)


def _extract_placeholders(text: str) -> tuple[str, ...]:
    return tuple(sorted(_PLACEHOLDER_RE.findall(text)))


# ---------------------------------------------------------------------------
# Module-level Registry State (populated on import & refreshable for tests)
# ---------------------------------------------------------------------------

_LOCALES: dict[str, LocaleInfo] = {}
STRINGS: dict[str, dict[str, str]] = {}
_REASON_PHRASES: dict[str, tuple[tuple[str, str], ...]] = {}
_DIAGNOSTICS: list[str] = []
SUPPORTED_LANGUAGES: tuple[str, ...] = ("tr", "en")


def _load_locale_file(
    path: Path,
    *,
    is_builtin: bool,
    reference_strings: dict[str, str] | None,
) -> tuple[LocaleInfo, dict[str, str], tuple[tuple[str, str], ...]] | None:
    if path.is_symlink() or not path.is_file() or path.suffix.lower() != ".json":
        return None
    try:
        raw_text = path.read_text(encoding="utf-8")
    except Exception as exc:
        _DIAGNOSTICS.append(f"[{path.name}] UTF-8 read failed: {exc}")
        return None

    try:
        doc = json.loads(raw_text)
    except Exception as exc:
        _DIAGNOSTICS.append(f"[{path.name}] Invalid JSON: {exc}")
        return None

    if not isinstance(doc, dict):
        _DIAGNOSTICS.append(f"[{path.name}] Root JSON value must be an object.")
        return None

    meta = doc.get("meta")
    strings_raw = doc.get("strings")
    if not isinstance(meta, dict) or not isinstance(strings_raw, dict):
        _DIAGNOSTICS.append(f"[{path.name}] Missing or invalid 'meta' / 'strings' objects.")
        return None

    code = normalize_language_code(meta.get("code"))
    if not code or not _BCP47_VALID_RE.match(code):
        _DIAGNOSTICS.append(f"[{path.name}] Invalid BCP 47 language code: {meta.get('code')!r}")
        return None

    native_name = meta.get("native_name")
    if not isinstance(native_name, str) or not native_name.strip():
        _DIAGNOSTICS.append(f"[{path.name}] Missing or invalid 'meta.native_name'.")
        return None

    if code in _LOCALES:
        existing = _LOCALES[code]
        if existing.is_builtin and not is_builtin:
            _DIAGNOSTICS.append(f"[{path.name}] External locale cannot override built-in language '{code}'.")
        else:
            _DIAGNOSTICS.append(f"[{path.name}] Duplicate language code '{code}' ignored.")
        return None

    clean_strings: dict[str, str] = {}
    for k, v in strings_raw.items():
        if not isinstance(k, str) or not isinstance(v, str):
            _DIAGNOSTICS.append(f"[{path.name}] Key {k!r} skipped: keys and values must be strings.")
            continue
        if reference_strings is not None and k in reference_strings:
            ref_ph = _extract_placeholders(reference_strings[k])
            cur_ph = _extract_placeholders(v)
            if cur_ph != ref_ph:
                _DIAGNOSTICS.append(
                    f"[{path.name}] Key '{k}' placeholder mismatch (expected {list(ref_ph)}, got {list(cur_ph)}); falling back to English."
                )
                continue
        clean_strings[k] = v

    if not clean_strings:
        _DIAGNOSTICS.append(f"[{path.name}] No valid translation entries found.")
        return None

    phrases_raw = doc.get("reason_phrases", [])
    clean_phrases: list[tuple[str, str]] = []
    if isinstance(phrases_raw, list):
        for item in phrases_raw:
            if (
                isinstance(item, (list, tuple))
                and len(item) == 2
                and isinstance(item[0], str)
                and isinstance(item[1], str)
                and item[0]
            ):
                clean_phrases.append((item[0], item[1]))
    elif phrases_raw is not None:
        _DIAGNOSTICS.append(f"[{path.name}] 'reason_phrases' must be a list of [src, dst] pairs.")

    tags_raw = meta.get("locale_tags", [code])
    tags: list[str] = []
    if isinstance(tags_raw, list):
        for tg in tags_raw:
            nt = normalize_language_code(tg)
            if nt and nt not in tags:
                tags.append(nt)
    if code not in tags:
        tags.insert(0, code)

    contribs_raw = meta.get("contributors", [])
    contribs = tuple(c.strip() for c in contribs_raw if isinstance(c, str) and c.strip()) if isinstance(contribs_raw, list) else ()

    english_name = meta.get("english_name") if isinstance(meta.get("english_name"), str) and meta.get("english_name").strip() else native_name.strip()
    short_label = meta.get("short_label") if isinstance(meta.get("short_label"), str) and meta.get("short_label").strip() else code.upper()
    dec_sep = meta.get("decimal_sep") if isinstance(meta.get("decimal_sep"), str) and len(meta.get("decimal_sep")) == 1 else "."
    th_sep = meta.get("thousands_sep") if isinstance(meta.get("thousands_sep"), str) and len(meta.get("thousands_sep")) <= 1 else ","
    dt_fmt = meta.get("date_format") if isinstance(meta.get("date_format"), str) and meta.get("date_format").strip() else "%Y-%m-%d"
    qt_dt_fmt = meta.get("qt_date_format") if isinstance(meta.get("qt_date_format"), str) and meta.get("qt_date_format").strip() else "yyyy-MM-dd"

    info = LocaleInfo(
        code=code,
        native_name=native_name.strip(),
        english_name=english_name.strip(),
        short_label=short_label.strip(),
        locale_tags=tuple(tags),
        decimal_sep=dec_sep,
        thousands_sep=th_sep,
        date_format=dt_fmt,
        qt_date_format=qt_dt_fmt,
        contributors=contribs,
        is_builtin=is_builtin,
        source_path=path,
    )
    return info, clean_strings, tuple(clean_phrases)


def reload_locales(
    *,
    builtin_dir: Path | None = None,
    external_dir: Path | None = None,
) -> tuple[LocaleInfo, ...]:
    """Load built-in JSON locales first, then validated external community JSON locales."""
    global SUPPORTED_LANGUAGES
    _LOCALES.clear()
    STRINGS.clear()
    _REASON_PHRASES.clear()
    _DIAGNOSTICS.clear()

    b_dir = builtin_dir if builtin_dir is not None else builtin_locales_dir()
    e_dir = external_dir if external_dir is not None else external_locales_dir()

    # 1. Load built-in locales (load `en.json` and `tr.json` first so `en` serves as placeholder reference)
    if b_dir.is_dir():
        b_files = sorted(b_dir.glob("*.json"), key=lambda p: (0 if p.stem == "en" else (1 if p.stem == "tr" else 2), p.name.lower()))
        for fp in b_files:
            ref = STRINGS.get("en")
            loaded = _load_locale_file(fp, is_builtin=True, reference_strings=ref if fp.stem != "en" else None)
            if loaded is not None:
                info, strs, phrases = loaded
                _LOCALES[info.code] = info
                STRINGS[info.code] = strs
                _REASON_PHRASES[info.code] = phrases

    # 2. Load external user JSON locales (strictly separate from built-ins)
    if e_dir.is_dir():
        try:
            same_dir = e_dir.resolve() == b_dir.resolve()
        except OSError:
            same_dir = False
        if not same_dir:
            ref = STRINGS.get("en")
            for fp in sorted(e_dir.glob("*.json"), key=lambda p: p.name.lower()):
                loaded = _load_locale_file(fp, is_builtin=False, reference_strings=ref)
                if loaded is not None:
                    info, strs, phrases = loaded
                    _LOCALES[info.code] = info
                    STRINGS[info.code] = strs
                    _REASON_PHRASES[info.code] = phrases

    ordered = get_available_languages()
    SUPPORTED_LANGUAGES = tuple(info.code for info in ordered)
    return ordered


def get_available_languages() -> tuple[LocaleInfo, ...]:
    """Return all registered languages: built-ins in canonical order, then external sorted by code."""
    builtins: list[LocaleInfo] = []
    for c in _BUILTIN_ORDER:
        if c in _LOCALES and _LOCALES[c].is_builtin:
            builtins.append(_LOCALES[c])
    other_builtins = sorted(
        (info for c, info in _LOCALES.items() if info.is_builtin and c not in _BUILTIN_ORDER),
        key=lambda i: i.code.lower(),
    )
    externals = sorted(
        (info for info in _LOCALES.values() if not info.is_builtin),
        key=lambda i: i.code.lower(),
    )
    return tuple(builtins + other_builtins + externals)


def get_locale_diagnostics() -> tuple[str, ...]:
    """Return non-fatal validation warnings captured while loading locale JSON files."""
    return tuple(_DIAGNOSTICS)


def resolve_language_code(code: str | None) -> str | None:
    """Resolve a raw or legacy language code to a registered BCP 47 code (or `None`).

    Respects Traditional vs Simplified Chinese boundaries: `zh-TW`/`zh-HK`/`zh-MO`/`zh-Hant`
    will NEVER automatically map to `zh-CN`.
    """
    norm = normalize_language_code(code)
    if not norm:
        return None
    if norm in _LOCALES:
        return norm

    low = norm.lower()
    # Exact match against any locale's declared locale_tags
    for info in _LOCALES.values():
        if any(tg.lower() == low for tg in info.locale_tags):
            return info.code

    # Never map Traditional Chinese tags to Simplified Chinese
    if low.startswith(_TRADITIONAL_ZH_PREFIXES):
        return None

    # Primary-subtag fallback (e.g. `tr-TR` -> `tr`, `en-GB` -> `en`, `de-AT` -> `de`)
    primary = low.split("-")[0]
    if primary in _LOCALES:
        return primary
    # Legacy bare `zh` or `zh-Hans*` maps to `zh-CN` ONLY if `zh-CN` is registered
    if (low == "zh" or low.startswith("zh-hans")) and "zh-CN" in _LOCALES:
        return "zh-CN"
    return None


def get_locale_info(lang: str | None) -> LocaleInfo:
    code = resolve_language_code(lang) or ("en" if "en" in _LOCALES else next(iter(_LOCALES)))
    return _LOCALES[code]


def _get_windows_ui_locale_name() -> str:
    if os.name != "nt":
        return ""
    try:
        buf = ctypes.create_unicode_buffer(85)
        n = ctypes.windll.kernel32.GetUserDefaultLocaleName(buf, len(buf))
        if n > 0 and buf.value:
            return buf.value
    except Exception:
        pass
    try:
        lang_id = ctypes.windll.kernel32.GetUserDefaultUILanguage()
        primary = lang_id & 0x3FF
        sub = (lang_id >> 10) & 0x3F
        if primary == 0x1F:
            return "tr-TR"
        if primary == 0x04:
            # SUBLANG_CHINESE_SIMPLIFIED = 0x02, SUBLANG_CHINESE_SINGAPORE = 0x04
            if sub in (0x02, 0x04):
                return "zh-CN"
            return "zh-TW"
    except Exception:
        pass
    return ""


def detect_system_language() -> str:
    """Detect best matching registered language from OS locale (exact match first; fallback `en`)."""
    candidates: list[str] = []
    win_loc = _get_windows_ui_locale_name()
    if win_loc:
        candidates.append(win_loc)
    try:
        py_loc = locale.getlocale()[0] or ""
        if py_loc:
            candidates.append(py_loc)
    except Exception:
        pass

    for raw in candidates:
        resolved = resolve_language_code(raw)
        if resolved is not None:
            return resolved
        low = raw.lower()
        if "turkish" in low and "tr" in _LOCALES:
            return "tr"
    return "en" if "en" in _LOCALES else ("tr" if "tr" in _LOCALES else next(iter(_LOCALES), "en"))


def _safe_format(template: str, kwargs: dict[str, Any]) -> str | None:
    try:
        return template.format(**kwargs)
    except (KeyError, ValueError, IndexError):
        return None


def tr(lang: str, key: str, **kwargs) -> str:
    """Translate `key` with fallback order: target language -> `en` -> `tr` -> `key`."""
    resolved = resolve_language_code(lang)
    chain: list[str] = []
    for c in (resolved, "en", "tr"):
        if c and c in STRINGS and c not in chain:
            chain.append(c)

    if not kwargs:
        for c in chain:
            val = STRINGS[c].get(key)
            if val is not None:
                return val
        return key

    for c in chain:
        val = STRINGS[c].get(key)
        if val is not None:
            formatted = _safe_format(val, kwargs)
            if formatted is not None:
                return formatted
    return key


def fmt_int(val: int, lang: str = "tr") -> str:
    info = get_locale_info(lang)
    s = f"{val:,}"
    return s.replace(",", info.thousands_sep) if info.thousands_sep != "," else s


def fmt_float(val: float, decimals: int = 2, lang: str = "tr") -> str:
    info = get_locale_info(lang)
    s = f"{val:.{decimals}f}"
    return s.replace(".", info.decimal_sep) if info.decimal_sep != "." else s


def fmt_date(d: date | str | None, lang: str = "tr") -> str:
    if d is None:
        return "-"
    if isinstance(d, str):
        try:
            d = date.fromisoformat(d[:10])
        except ValueError:
            return d
    return d.strftime(get_locale_info(lang).date_format)


def qt_date_format(lang: str = "tr") -> str:
    return get_locale_info(lang).qt_date_format


def translate_reason(reason: str, lang: str) -> str:
    """Translate core Turkish engine reason strings using the active locale's `reason_phrases`."""
    if not reason:
        return reason
    resolved = resolve_language_code(lang) or "en"
    if resolved == "tr":
        return reason
    phrases = _REASON_PHRASES.get(resolved) or _REASON_PHRASES.get("en", ())
    out = reason
    for src, dst in phrases:
        out = out.replace(src, dst)
    return out


def translate_engine_error(message: str, lang: str) -> str:
    """Safely localize known engine error codes at UI layer while preserving original diagnostics."""
    if not message:
        return message
    resolved = resolve_language_code(lang) or "en"
    if resolved == "tr":
        return message
    for code, i18n_key in _ENGINE_ERROR_KEYS:
        if code in message:
            localized = tr(resolved, i18n_key)
            return f"{localized} ({message})"
    return message


def validate_locale_coverage(code: str, reference_code: str = "en") -> dict[str, Any]:
    """Validate translation coverage and placeholder parity of `code` against `reference_code`."""
    ref = STRINGS.get(reference_code, {})
    target = STRINGS.get(code, {})
    ref_keys = set(ref)
    tgt_keys = set(target)
    missing = sorted(ref_keys - tgt_keys)
    extra = sorted(tgt_keys - ref_keys)
    ph_mismatches: list[tuple[str, tuple[str, ...], tuple[str, ...]]] = []
    for k in sorted(ref_keys & tgt_keys):
        rph = _extract_placeholders(ref[k])
        tph = _extract_placeholders(target[k])
        if rph != tph:
            ph_mismatches.append((k, rph, tph))
    total = len(ref_keys)
    translated = len(ref_keys & tgt_keys)
    pct = round((translated / total) * 100.0, 2) if total > 0 else 100.0
    return {
        "code": code,
        "reference": reference_code,
        "total_reference": total,
        "translated": translated,
        "missing_keys": missing,
        "extra_keys": extra,
        "placeholder_mismatches": ph_mismatches,
        "coverage_pct": pct,
    }


# Initialize registry immediately on module import
reload_locales()
