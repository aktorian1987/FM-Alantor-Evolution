"""PyInstaller standalone executable entry point for FMDE.exe."""
from __future__ import annotations

import sys
from pathlib import Path

# Support both PyInstaller frozen bundle and direct source execution
_BASE = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent))
if str(_BASE) not in sys.path:
    sys.path.insert(0, str(_BASE))
_VENDORED_FMSAVE = _BASE / "third_party" / "fmsave" / "src"
if _VENDORED_FMSAVE.is_dir() and str(_VENDORED_FMSAVE) not in sys.path:
    sys.path.insert(0, str(_VENDORED_FMSAVE))

from fmde_desktop.app import main

if __name__ == "__main__":
    raise SystemExit(main())
