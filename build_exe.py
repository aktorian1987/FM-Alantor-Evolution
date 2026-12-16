"""Build portable Windows executable `dist/FMAE_v1.0.0/FMAE/FMAE.exe` via PyInstaller."""
from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parent
DIST_ROOT = ROOT / "dist" / "FMAE_v1.1.0-beta.3"
DIST_FMAE = DIST_ROOT / "FMAE"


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
        "--name", "FMAE",
        "--distpath", str(DIST_ROOT),
        "--icon", str(icon_path),
        "--paths", str(ROOT),
        "--paths", str(ROOT / "third_party" / "fmsave" / "src"),
        "--collect-submodules", "fmsave",
        "--collect-submodules", "backports.zstd",
        "--add-data", f"{ROOT / 'assets'};assets",
        "--add-data", f"{ROOT / 'fmde' / 'profiles' / 'fm27'};fmde/profiles/fm27",
        "--add-data", f"{ROOT / 'third_party' / 'FMLibreEditor' / 'profiles' / 'fm27'};third_party/FMLibreEditor/profiles/fm27",
        "--add-data", f"{ROOT / 'LICENSE'};.",
        "--add-data", f"{ROOT / 'THIRD_PARTY_NOTICES.md'};.",
        "--add-data", f"{ROOT / 'CREDITS.md'};.",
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
        str(ROOT / "fmde_desktop_entry.py"),
    ]
    print("Running PyInstaller:", " ".join(cmd))
    subprocess.run(cmd, cwd=ROOT, check=True)

    # Copy user docs & legal notices alongside FMAE.exe
    for fn in (
        "LICENSE",
        "THIRD_PARTY_NOTICES.md",
        "CREDITS.md",
        "README.md",
        "USER_GUIDE_TR.md",
        "USER_GUIDE_EN.md",
        "CHANGELOG.md",
    ):
        src = ROOT / fn
        if src.is_file():
            shutil.copy2(src, DIST_FMAE / fn)

    print(f"Portable build ready at: {DIST_FMAE / 'FMAE.exe'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
