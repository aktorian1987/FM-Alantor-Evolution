"""Build portable Windows executable `FMAE.exe` via PyInstaller."""
from __future__ import annotations

import shutil
import subprocess
import sys
from fmde_desktop import APP_VERSION
from pathlib import Path

ROOT = Path(__file__).resolve().parent
DIST_ROOT = ROOT / "dist" / f"FMAE_v{APP_VERSION}"
DIST_FMAE = DIST_ROOT / "FMAE"


def main() -> int:
    if DIST_FMAE.exists():
        raise FileExistsError(f"Use a clean staging directory: {DIST_FMAE}")
    version = ROOT / "build" / "version.txt"
    version.parent.mkdir(exist_ok=True)
    numbers = tuple(map(int, APP_VERSION.split("-")[0].split("."))) + (0,)
    version.write_text(f"""VSVersionInfo(
      ffi=FixedFileInfo(filevers={numbers}, prodvers={numbers}, mask=0x3f,
                        flags={2 if "-" in APP_VERSION else 0}, OS=0x40004, fileType=1, subtype=0, date=(0,0)),
      kids=[StringFileInfo([StringTable('040904B0', [
        StringStruct('ProductName','FM Alantor Evolution'),
        StringStruct('FileVersion','{APP_VERSION}'),
        StringStruct('ProductVersion','{APP_VERSION}'),
        StringStruct('OriginalFilename','FMAE.exe')])]),
        VarFileInfo([VarStruct('Translation',[1033,1200])])])""", encoding="utf-8")
    icon_path = ROOT / "assets" / "alantor_shield.ico"

    DIST_ROOT.mkdir(parents=True, exist_ok=True)
    cmd = [
        sys.executable, "-m", "PyInstaller",
        "--version-file", str(version),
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

    for rel in ("fmsave/LICENSE", "FMLibreEditor/LICENSE", "FMDY/LICENSE-GPL-3.0.txt"):
        target = DIST_FMAE / "third_party" / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(ROOT / "third_party" / rel, target)
    shutil.copytree(ROOT / "docs" / "screenshots", DIST_FMAE / "docs" / "screenshots")
    print(f"Portable build ready at: {DIST_FMAE / 'FMAE.exe'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
