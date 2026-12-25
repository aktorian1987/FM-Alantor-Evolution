"""Permanent FMAE Release Packaging, Security Audit & Smoke-Test Script.

Assembles the flat standalone Windows x64 portable package (`FMAE_v<ver>/FMAE.exe` + `_internal/`),
clean GPL-3.0 Source Code archive (`FMAE_v<ver>_Source.zip`), SHA-256 manifests (`SHA256SUMS.txt`
and `SHA256SUMS_v<ver>.txt`), audits both binary and source archives for zero forbidden/personal/
automation files, and runs both standard and Turkish-character+spaces moved-folder smoke tests.
"""
from __future__ import annotations

import argparse
import hashlib
import shutil
import subprocess
import sys
import tempfile
import time
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from fmde_desktop import APP_VERSION  # noqa: E402

DOCS_TO_INCLUDE = (
    "README.md",
    "USER_GUIDE.md",
    "CHANGELOG.md",
    "RELEASE_NOTES.md",
    "LICENSE",
    "THIRD_PARTY_NOTICES.md",
    "CREDITS.md",
)

FORBIDDEN_EXTS = {".fm", ".log", ".sqlite", ".db", ".jsonl", ".ps1"}
FORBIDDEN_NAMES = {"fmae_worker.exe", "alantorevolutionbridge.dll", "settings.json"}
FORBIDDEN_SUBSTRINGS = ("fmae_worker", "alantorevolutionbridge")


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest().lower()


def flatten_inner_fmae_dir(pkg_root: Path) -> None:
    """Move PyInstaller's nested `FMAE/FMAE.exe` + `FMAE/_internal/` directly into `pkg_root/`."""
    nested = pkg_root / "FMAE"
    if not nested.is_dir():
        return
    for item in list(nested.iterdir()):
        dst = pkg_root / item.name
        if dst.exists():
            if dst.is_dir():
                shutil.rmtree(dst)
            else:
                dst.unlink()
        shutil.move(str(item), str(dst))
    nested.rmdir()


def audit_directory(pkg_root: Path) -> list[Path]:
    files = sorted(p for p in pkg_root.rglob("*") if p.is_file() and p.name != "SHA256SUMS.txt")
    for p in files:
        rel_low = p.relative_to(pkg_root).as_posix().lower()
        assert p.suffix.lower() not in FORBIDDEN_EXTS, f"Forbidden extension in portable bundle: {rel_low}"
        assert p.name.lower() not in FORBIDDEN_NAMES, f"Forbidden filename in portable bundle: {rel_low}"
        for bad in FORBIDDEN_SUBSTRINGS:
            assert bad not in rel_low, f"Legacy automation artifact in portable bundle: {rel_low}"
        if p.suffix.lower() in {".md", ".txt", ".json"}:
            txt = p.read_text(encoding="utf-8", errors="ignore")
            assert "C:\\Users\\Cem" not in txt and "C:/Users/Cem" not in txt, f"Personal path in {rel_low}"
    return files


def audit_source_zip(zip_src: Path) -> int:
    with zipfile.ZipFile(zip_src, "r") as zf:
        names = [n for n in zf.namelist() if not n.endswith("/")]
        for name in names:
            low = name.lower()
            assert not low.endswith(".fm"), f"Save file leaked into source archive: {name}"
            assert not low.endswith(".sqlite") and not low.endswith(".db"), f"DB file in source archive: {name}"
            assert "fmde/automation/" not in low and "bridge/alantorevolutionbridge/" not in low, f"Legacy automation in source archive: {name}"
            assert "fmae_worker" not in low, f"Worker artifact in source archive: {name}"
    return len(names)


def verify_manifest(manifest_path: Path, base_dir: Path) -> int:
    checked = 0
    for line in manifest_path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line:
            continue
        expected, rel = line.split("  ", 1)
        actual = sha256_file(base_dir / rel)
        assert actual == expected, f"SHA-256 mismatch for {rel}: {actual} != {expected}"
        checked += 1
    return checked


def smoke_test_extracted(zip_path: Path, target_dir: Path, folder_name: str) -> bool:
    target_dir.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(zip_path, "r") as zf:
        zf.extractall(target_dir)
    gui_exe = target_dir / folder_name / "FMAE.exe"
    assert gui_exe.is_file(), f"Flat FMAE.exe missing at {gui_exe}"
    assert not (target_dir / folder_name / "FMAE").exists(), "Nested FMAE/ directory still exists!"
    pg = subprocess.Popen([str(gui_exe)], cwd=str(gui_exe.parent))
    time.sleep(4.0)
    alive = pg.poll() is None
    if alive:
        pg.terminate()
        try:
            pg.wait(timeout=3)
        except subprocess.TimeoutExpired:
            pg.kill()
    return alive


def main() -> None:
    parser = argparse.ArgumentParser(description="Package standalone FMAE Windows x64 release.")
    parser.add_argument("--version", default=APP_VERSION, help="Release version string (default: APP_VERSION)")
    parser.add_argument("--skip-smoke", action="store_true", help="Skip moved-folder GUI smoke tests")
    args = parser.parse_args()

    ver = args.version.lstrip("v")
    folder_name = f"FMAE_v{ver}"
    pkg = ROOT / "dist" / folder_name
    zip_bin = ROOT / "dist" / f"{folder_name}_Windows_x64.zip"
    zip_src = ROOT / "dist" / f"{folder_name}_Source.zip"
    top_sums = ROOT / "dist" / f"SHA256SUMS_v{ver}.txt"

    # 1. Flatten PyInstaller nested FMAE/ -> flat FMAE_v<ver>/FMAE.exe + _internal/
    flatten_inner_fmae_dir(pkg)
    exe_path = pkg / "FMAE.exe"
    assert exe_path.is_file(), f"Missing {exe_path} — run PyInstaller FMAE.spec into dist/{folder_name} first."
    assert (pkg / "_internal").is_dir(), f"Missing {pkg / '_internal'}"
    assert not (pkg / "FMAE").exists(), "Nested FMAE/ directory must not exist."

    # 2. Copy docs & legal notices
    for doc in DOCS_TO_INCLUDE:
        src = ROOT / doc
        if src.is_file():
            shutil.copy2(src, pkg / doc)

    # 3. Audit portable directory
    all_files = audit_directory(pkg)

    # 4. Generate & verify inner SHA256SUMS.txt
    lines = []
    unzip_bytes = 0
    for p in all_files:
        rel = p.relative_to(pkg).as_posix()
        lines.append(f"{sha256_file(p)}  {rel}")
        unzip_bytes += p.stat().st_size
    inner_manifest = pkg / "SHA256SUMS.txt"
    inner_manifest.write_text("\n".join(lines) + "\n", encoding="utf-8")
    unzip_bytes += inner_manifest.stat().st_size
    verified_inner = verify_manifest(inner_manifest, pkg)

    # 5. Build portable Windows x64 ZIP
    if zip_bin.exists():
        zip_bin.unlink()
    with zipfile.ZipFile(zip_bin, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6) as zf:
        for p in sorted(pkg.rglob("*")):
            if p.is_file():
                zf.write(p, arcname=f"{folder_name}/{p.relative_to(pkg).as_posix()}")

    # 6. Build & audit clean GPL-3.0 Source Code ZIP from committed HEAD
    if zip_src.exists():
        zip_src.unlink()
    subprocess.run(
        ["git", "archive", "--format=zip", f"--prefix={folder_name}_Source/", "-o", str(zip_src), "HEAD"],
        cwd=str(ROOT),
        check=True,
    )
    src_count = audit_source_zip(zip_src)

    # 7. Write & verify top-level SHA256SUMS_v<ver>.txt
    top_sums.write_text(
        f"{sha256_file(zip_bin)}  {zip_bin.name}\n"
        f"{sha256_file(zip_src)}  {zip_src.name}\n"
        f"{sha256_file(exe_path)}  {folder_name}/FMAE.exe\n",
        encoding="utf-8",
    )
    verified_top = verify_manifest(top_sums, ROOT / "dist")

    # 8. Smoke tests (standard moved folder + Turkish characters & spaces path)
    smoke_str = "SKIPPED"
    if not args.skip_smoke:
        with tempfile.TemporaryDirectory(prefix=f"FMAE_v{ver}_Smoke_") as td:
            assert smoke_test_extracted(zip_bin, Path(td) / "clean_extract", folder_name), "Standard smoke test failed!"
            tr_dir = Path(td) / "Türkçe Klasör Testi — ğüşıöç İŞÇÖÜ"
            assert smoke_test_extracted(zip_bin, tr_dir, folder_name), "Turkish/spaces smoke test failed!"
        smoke_str = "STD_MOVED_FOLDER=PASS | TURKISH_SPACES_PATH=PASS"

    top_entries = sorted(p.name + ("/" if p.is_dir() else "") for p in pkg.iterdir())
    print(f"[LAYOUT]   {top_entries}")
    print(f"[AUDIT]    PASS — bin={len(all_files)} files (verified={verified_inner}), src={src_count} files, top_sums={verified_top}")
    print(f"[UNZIP]    {unzip_bytes:,} bytes ({unzip_bytes / (1024 * 1024):.2f} MB)")
    print(f"[BIN]      {zip_bin} | {zip_bin.stat().st_size:,} bytes ({zip_bin.stat().st_size / (1024 * 1024):.2f} MB) | SHA256={sha256_file(zip_bin)}")
    print(f"[SRC]      {zip_src} | {zip_src.stat().st_size:,} bytes ({zip_src.stat().st_size / (1024 * 1024):.2f} MB) | SHA256={sha256_file(zip_src)}")
    print(f"[EXE]      FMAE.exe={sha256_file(exe_path)}")
    print(f"[MANIFEST] {top_sums}")
    print(f"[SMOKE]    {smoke_str}")


if __name__ == "__main__":
    main()
