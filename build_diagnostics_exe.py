"""Build portable Windows executable `dist/FMAE_Diagnostics_v0.1.0/FMAE_Diagnostics/FMAE_Diagnostics.exe`."""
from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parent
DIST_ROOT = ROOT / "dist" / "FMAE_Diagnostics_v0.1.1"
DIST_APP = DIST_ROOT / "FMAE_Diagnostics"


def main() -> int:
    pyinstaller_exe = ROOT / ".venv" / "Scripts" / "pyinstaller.exe"
    icon_path = ROOT / "assets" / "alantor_shield.ico"

    DIST_ROOT.mkdir(parents=True, exist_ok=True)
    cmd = [
        str(pyinstaller_exe),
        "--noconfirm",
        "--clean",
        "--onedir",
        "--windowed",
        "--name", "FMAE_Diagnostics",
        "--distpath", str(DIST_ROOT),
        "--icon", str(icon_path),
        "--paths", str(ROOT),
        "--add-data", f"{ROOT / 'assets'};assets",
        "--add-data", f"{ROOT / 'fmde' / 'profiles' / 'fm27'};fmde/profiles/fm27",
        "--add-data", f"{ROOT / 'third_party' / 'FMLibreEditor' / 'profiles' / 'fm27'};third_party/FMLibreEditor/profiles/fm27",
        "--add-data", f"{ROOT / 'LICENSE'};.",
        "--add-data", f"{ROOT / 'THIRD_PARTY_NOTICES.md'};.",
        "--add-data", f"{ROOT / 'CREDITS.md'};.",
        "--exclude-module", "fmde.live_writer",
        "--exclude-module", "fmde.save_writer",
        "--exclude-module", "fmsave",
        "--exclude-module", "PySide6.QtWebEngine",
        "--exclude-module", "PySide6.QtWebEngineCore",
        "--exclude-module", "PySide6.QtWebEngineWidgets",
        "--exclude-module", "PySide6.QtPdf",
        "--exclude-module", "PySide6.QtPdfWidgets",
        "--exclude-module", "PySide6.Qt3DCore",
        "--exclude-module", "PySide6.Qt3DRender",
        "--exclude-module", "PySide6.QtQuick",
        "--exclude-module", "PySide6.QtQml",
        "--exclude-module", "PySide6.QtMultimedia",
        str(ROOT / "fmae_diagnostics_entry.py"),
    ]
    print("Running PyInstaller:", " ".join(cmd))
    subprocess.run(cmd, cwd=ROOT, check=True)

    for fn in (
        "LICENSE",
        "THIRD_PARTY_NOTICES.md",
        "CREDITS.md",
        "DIAGNOSTICS_GUIDE_EN.md",
    ):
        src = ROOT / fn
        if src.is_file():
            shutil.copy2(src, DIST_APP / fn)

    print(f"Portable diagnostics build ready at: {DIST_APP / 'FMAE_Diagnostics.exe'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
