"""Lightweight local preferences for FM Alantor Evolution (FMAE).

Stores language, engine toggles (Dynamic PA / Dynamic CA), CA intensity/frequency/DB balancing,
selected PA package, chart toggle, and v2.2 parameters.
Backward-compatible with v1.2.0 settings.json: migrating old settings keeps Dynamic PA enabled
and Dynamic CA disabled by default so existing PA-only workflows are preserved.
"""
from __future__ import annotations

import json
import os
from dataclasses import asdict, dataclass, field
from pathlib import Path

from fmde.ca_config import CAFrequency, CAIntensity
from fmde.v2.config import FMDEV2Config
from fmde_desktop.i18n import detect_system_language, resolve_language_code


def default_app_data_dir() -> Path:
    base = Path(os.environ.get("LOCALAPPDATA", str(Path.home()))) / "FMAE"
    try:
        base.mkdir(parents=True, exist_ok=True)
        return base
    except OSError:
        fallback = Path.cwd() / "fmae_user_data"
        fallback.mkdir(parents=True, exist_ok=True)
        return fallback


_VALID_INTENSITIES = {i.value for i in CAIntensity}
_VALID_FREQUENCIES = {f.value for f in CAFrequency}


@dataclass
class DesktopSettings:
    language: str = field(default_factory=detect_system_language)
    v2_package: str = "full_season"
    v2_config: dict = field(default_factory=lambda: FMDEV2Config().to_dict())
    show_zero_in_chart: bool = False
    config_file_override: str = ""
    # FMAE-CA-03: Dynamic CA & Execution Mode settings (safe defaults for v1.2.0 migration)
    enable_dynamic_pa: bool = True
    enable_dynamic_ca: bool = False
    ca_intensity: str = CAIntensity.BALANCED.value
    ca_db_balance: bool = True
    ca_frequency: str = CAFrequency.SEASON_END.value
    ca_data_dir_override: str = ""

    def ca_data_dir(self) -> Path:
        if self.ca_data_dir_override:
            p = Path(self.ca_data_dir_override)
            p.mkdir(parents=True, exist_ok=True)
            return p
        return default_app_data_dir()

    def ca_state_dir(self) -> Path:
        p = self.ca_data_dir() / "ca_state"
        p.mkdir(parents=True, exist_ok=True)
        return p

    def ca_journal_path(self) -> Path:
        return self.ca_data_dir() / "ca_journal.jsonl"

    @classmethod
    def config_file(cls) -> Path:
        return default_app_data_dir() / "settings.json"

    @classmethod
    def load(cls, path: Path | None = None) -> "DesktopSettings":
        cfg_path = path or cls.config_file()
        if cfg_path.is_file():
            try:
                data = json.loads(cfg_path.read_text(encoding="utf-8"))
                valid = {k: v for k, v in data.items() if k in cls.__dataclass_fields__}
                resolved = resolve_language_code(valid.get("language"))
                valid["language"] = resolved if resolved is not None else detect_system_language()
                # Sanitize CA fields if corrupt/unknown
                if valid.get("ca_intensity") not in _VALID_INTENSITIES:
                    valid["ca_intensity"] = CAIntensity.BALANCED.value
                if valid.get("ca_frequency") not in _VALID_FREQUENCIES:
                    valid["ca_frequency"] = CAFrequency.SEASON_END.value
                # Legacy v1.2.0 migration: if enable_dynamic_ca not present, ensure False
                if "enable_dynamic_ca" not in data:
                    valid["enable_dynamic_ca"] = False
                if "enable_dynamic_pa" not in data:
                    valid["enable_dynamic_pa"] = True
                return cls(**valid)
            except Exception:
                pass
        return cls(language=detect_system_language())

    def save(self, path: Path | None = None) -> None:
        cfg_path = path or (Path(self.config_file_override) if self.config_file_override else self.config_file())
        cfg_path.parent.mkdir(parents=True, exist_ok=True)
        cfg_path.write_text(json.dumps(asdict(self), indent=2, ensure_ascii=False), encoding="utf-8")
