"""Build portable Windows executable `FMAE.exe` via PyInstaller."""
from __future__ import annotations

import shutil
import subprocess
import sys
from importlib.metadata import distribution
from fmde_desktop import APP_VERSION
from pathlib import Path

ROOT = Path(__file__).resolve().parent
DIST_ROOT = ROOT / "dist" / f"FMAE_v{APP_VERSION}"
DIST_FMAE = DIST_ROOT / "FMAE"


def copy_runtime_notices() -> None:
    target = DIST_FMAE / "third_party" / "runtime_notices"
    shutil.copytree(ROOT / "third_party" / "runtime_notices", target)
    shutil.copy2(Path(sys.base_prefix) / "LICENSE.txt", target / "Python-LICENSE.txt")
    for package, filenames in (
        ("backports.zstd", ("LICENSE.txt", "LICENSE_zstd.txt")),
        ("PyInstaller", ("COPYING.txt",)),
    ):
        dist = distribution(package)
        for filename in filenames:
            source, = (f for f in dist.files or () if f.name == filename and "licenses" in f.parts)
            shutil.copy2(source.locate(), target / f"{package}-{filename}")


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
        StringStruct('FileDescription','FM Alantor Evolution - Evolution & Discovery'),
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
        "--add-data", f"{ROOT / 'fmde_desktop' / 'locales'};fmde_desktop/locales",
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

    # Qt's widget hooks also collect optional plug-ins and their private dependencies.
    # Keep this desktop distribution limited to the audited Qt modules.
    qt = DIST_FMAE / "_internal" / "PySide6"
    for rel in (
        "plugins/imageformats/qpdf.dll", "Qt6Pdf.dll",
        "plugins/platforminputcontexts/qtvirtualkeyboardplugin.dll", "Qt6VirtualKeyboard.dll",
        "Qt6Quick.dll", "Qt6Qml.dll", "Qt6QmlMeta.dll", "Qt6QmlModels.dll",
        "Qt6QmlWorkerScript.dll", "opengl32sw.dll",
    ):
        (qt / rel).unlink(missing_ok=True)
    copy_runtime_notices()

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

    for rel in ("fmsave/LICENSE", "FMLibreEditor/LICENSE", "FMDY/LICENSE-GPL-3.0.txt", "FM_EDITOR/LICENSE"):
        target = DIST_FMAE / "third_party" / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(ROOT / "third_party" / rel, target)
    for rel in (
        "docs/screenshots/fmae_overview.png", "docs/screenshots/fmae_players.png",
        "docs/screenshots/fmae_reports.png", "assets/fmae_banner.png", "assets/alantor_shield.svg",
        "docs/TRANSLATION_GUIDE.md", "docs/EVOLUTION_COMPATIBILITY_RESEARCH.md",
        "docs/ALGORITHM_FREEZE_v2_2.md", f"docs/RELEASE_NOTES_v{APP_VERSION}.md",
    ):
        target = DIST_FMAE / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(ROOT / rel, target)
    print(f"Portable build ready at: {DIST_FMAE / 'FMAE.exe'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
