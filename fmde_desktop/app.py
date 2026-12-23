"""Application entry point for FM Alantor Evolution (FMAE v1.0.0)."""
from __future__ import annotations

import argparse
import ctypes
import sys
from pathlib import Path

from PySide6.QtGui import QIcon
from PySide6.QtWidgets import QApplication

from fmde.v2.config import V2_ALGORITHM_VERSION
from fmde_desktop import APP_NAME, APP_SHORT, APP_VERSION
from fmde_desktop.config import DesktopSettings
from fmde_desktop.main_window import MainWindow


def resource_path(rel: str) -> Path:
    """Resolve bundled asset path cleanly both in PyInstaller `_MEIPASS` and dev repo."""
    base = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent.parent))
    cand = base / rel
    if cand.exists():
        return cand
    return Path(__file__).resolve().parent.parent / rel


def _configure_stdio_utf8() -> None:
    for stream in (sys.stdout, sys.stderr):
        if stream is not None and hasattr(stream, "reconfigure"):
            try:
                stream.reconfigure(encoding="utf-8", errors="replace")
            except Exception:
                pass


def _set_windows_app_id() -> None:
    if sys.platform == "win32":
        try:
            ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(f"Alantor.FMAE.{APP_VERSION}")
        except Exception:
            pass


def main(argv: list[str] | None = None) -> int:
    _configure_stdio_utf8()
    _set_windows_app_id()

    parser = argparse.ArgumentParser(prog=APP_SHORT, description=APP_NAME)
    parser.add_argument("--version", action="store_true", help="Print application and algorithm version")
    parser.add_argument("--smoke-test", action="store_true", help="Verify seven main tabs and exit cleanly")
    parser.add_argument("--discover-profile", type=Path, help="Save read-only compatibility evidence to a new JSON file")
    args, qt_args = parser.parse_known_args(argv)
    if args.discover_profile:
        from fmde_diagnostics.collector import run_diagnostics

        if args.discover_profile.suffix.lower() != ".json":
            return 2
        report = run_diagnostics(discover_unknown=True)
        payload = report.to_json_str()
        with args.discover_profile.open("x", encoding="utf-8") as out:
            out.write(payload)
        return 0

    if args.version:
        print(f"{APP_NAME} ({APP_SHORT}) v{APP_VERSION} (algoritma={V2_ALGORITHM_VERSION})", flush=True)
        return 0

    app = QApplication([sys.argv[0], *qt_args])
    app.setStyle("Fusion")
    app.setApplicationName(APP_NAME)
    app.setApplicationVersion(APP_VERSION)

    ico_path = resource_path("assets/alantor_shield.ico")
    if ico_path.is_file():
        app.setWindowIcon(QIcon(str(ico_path)))

    if args.smoke_test:
        import tempfile

        with tempfile.TemporaryDirectory(prefix="fmae_smoke_") as td:
            smoke_settings = DesktopSettings(
                config_file_override=str(Path(td) / "settings.json"),
            )
            win = MainWindow(smoke_settings, auto_poll=False)
            app.processEvents()
            tab_count = win.tabs.count()
            # Identify each page by its widget or a distinctive child in every locale.
            pages = (
                ("Overview", win.cmb_package),
                ("Players", win.tbl_players),
                ("Global Analysis", win.global_analysis_tab),
                ("Player Discovery", win.player_discovery_tab),
                ("Reports", win.btn_exp_csv),
                ("Settings", win.sp_ramp),
                ("About", win.lbl_about_ver),
            )
            if tab_count != len(pages):
                raise AssertionError(f"Expected {len(pages)} tabs, got {tab_count}")
            for index, (name, marker) in enumerate(pages):
                page = win.tabs.widget(index)
                if page is not marker and not page.isAncestorOf(marker):
                    raise AssertionError(f"Expected {name} at tab index {index}")
            print(f"SMOKE_TEST_OK v{APP_VERSION} algorithm={V2_ALGORITHM_VERSION} tabs={tab_count}", flush=True)
            win.close()
            app.processEvents()
            app.quit()
        return 0

    win = MainWindow()
    win.show()
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
