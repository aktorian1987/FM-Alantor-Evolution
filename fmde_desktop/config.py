"""Lightweight local preferences for FM Alantor Evolution (FMAE).

Stateless: stores ONLY language, selected package, chart toggle, and v2.2 parameters.
Never deletes or mutates legacy FMDE user data folders.
"""
from __future__ import annotations

import json
import os
from dataclasses import asdict, dataclass, field
from pathlib import Path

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


@dataclass
class DesktopSettings:
    language: str = field(default_factory=detect_system_language)
    v2_package: str = "full_season"
    v2_config: dict = field(default_factory=lambda: FMDEV2Config().to_dict())
    show_zero_in_chart: bool = False
    config_file_override: str = ""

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
                return cls(**valid)
            except Exception:
                pass
        return cls(language=detect_system_language())

    def save(self, path: Path | None = None) -> None:
        cfg_path = path or (Path(self.config_file_override) if self.config_file_override else self.config_file())
        cfg_path.parent.mkdir(parents=True, exist_ok=True)
        cfg_path.write_text(json.dumps(asdict(self), indent=2, ensure_ascii=False), encoding="utf-8")
