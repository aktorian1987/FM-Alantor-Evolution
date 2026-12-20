"""FM Alantor Compatibility Diagnostics — Portable EN/TR Read-Only PySide6 GUI (GPL-3.0)."""
from __future__ import annotations

import argparse
import ctypes
import sys
from pathlib import Path

from PySide6.QtCore import Qt, QThread, Signal
from PySide6.QtGui import QIcon, QPixmap
from PySide6.QtWidgets import (
    QApplication,
    QComboBox,
    QFileDialog,
    QFrame,
    QGridLayout,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QMainWindow,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from fmde_desktop.theme import get_stylesheet
from fmde_diagnostics import DIAG_APP_NAME, DIAG_SHORT, DIAG_VERSION, FMAE_TARGET_VERSION
from fmde_diagnostics.collector import DiagnosticReport, run_diagnostics

UI_STRINGS: dict[str, dict[str, str]] = {
    "en": {
        "win_title": f"{DIAG_APP_NAME} — v{DIAG_VERSION}",
        "subtitle": "Read-Only FM27 Build & Platform Compatibility Inspector  •  Performance Shapes Potential",
        "lang_lbl": "Language:",
        "privacy_box": (
            "Strictly Read-Only & Offline: Does NOT write to game memory or save files, does NOT inject DLLs, "
            "does NOT copy game EXEs or create memory dumps, and sends NOTHING over the internet.\n"
            "Collected: Process status, platform (Steam/Epic/Game Pass), EXE & game_plugin.dll version, SHA-256, "
            "PE Timestamp, PE Image Size, architecture, and FMAE profile match. "
            "Never collected: File paths, usernames, PC names, IPs, Steam IDs, or personal career data."
        ),
        "card_status": "FM27 Connection Status",
        "card_platform": "Detected Platform",
        "card_version": "Detected Game Version",
        "idle_val": "Not run yet",
        "btn_run": "Run Diagnostics",
        "btn_running": "Running Diagnostics...",
        "btn_save": "Save Report (JSON + TXT)",
        "btn_copy": "Copy Report",
        "grp_results": "Diagnostic Results (Full Preview — Review Before Sharing)",
        "placeholder": (
            "Click 'Run Diagnostics' when Football Manager 27 is open (ideally with a career loaded).\n"
            "Nothing is collected until you click 'Run Diagnostics'."
        ),
        "copied_title": "Report Copied",
        "copied_body": "The plain-text diagnostic report has been copied to your clipboard.",
        "saved_title": "Reports Saved",
        "saved_body": "Saved both files successfully:\n• {json_path}\n• {txt_path}",
        "save_dir_title": "Select Folder to Save Diagnostic Reports",
        "err_title": "Diagnostics Error",
        "st_FM27_NOT_RUNNING": "FM27 Not Running",
        "st_SUPPORTED_READY": "Supported — Live Ready",
        "st_SUPPORTED_NO_CAREER": "Supported — Load a Career",
        "st_SUPPORTED_PROBE_WARNING": "Supported — Probe Warning",
        "st_UNSUPPORTED_BUILD": "Unsupported Build (Info Collected)",
    },
    "tr": {
        "win_title": f"{DIAG_APP_NAME} — v{DIAG_VERSION}",
        "subtitle": "Salt-Okunur FM27 Sürüm ve Platform Uyumluluk Teşhis Aracı  •  Performans Potansiyeli Şekillendirir",
        "lang_lbl": "Dil:",
        "privacy_box": (
            "Tamamen Salt-Okunur ve Çevrimdışı: Oyun belleğine veya kayıt dosyalarına YAZMAZ, DLL enjeksiyonu YAPMAZ, "
            "oyun EXE kopyası veya bellek dökümü OLUŞTURMAZ ve internete hiçbir veri GÖNDERMEZ.\n"
            "Toplananlar: Süreç durumu, platform (Steam/Epic/Game Pass), EXE ve game_plugin.dll sürümü, SHA-256, "
            "PE Timestamp, PE Image Size, mimari ve FMAE profil eşleşmesi. "
            "Asla toplanmayanlar: Dosya yolları, kullanıcı/bilgisayar adları, IP, Steam ID veya kişisel kariyer verisi."
        ),
        "card_status": "FM27 Bağlantı Durumu",
        "card_platform": "Tespit Edilen Platform",
        "card_version": "Tespit Edilen Oyun Sürümü",
        "idle_val": "Henüz çalıştırılmadı",
        "btn_run": "Teşhisi Başlat",
        "btn_running": "Teşhis Çalışıyor...",
        "btn_save": "Raporu Kaydet (JSON + TXT)",
        "btn_copy": "Raporu Kopyala",
        "grp_results": "Teşhis Sonuçları (Tam Önizleme — Paylaşmadan Önce İnceleyin)",
        "placeholder": (
            "Football Manager 27 açıkken (tercihen bir kariyer yüklüyken) 'Teşhisi Başlat' butonuna basın.\n"
            "Siz başlatmadan hiçbir veri toplanmaz."
        ),
        "copied_title": "Rapor Kopyalandı",
        "copied_body": "Okunabilir teşhis raporu panoya kopyalandı.",
        "saved_title": "Raporlar Kaydedildi",
        "saved_body": "İki rapor dosyası başarıyla kaydedildi:\n• {json_path}\n• {txt_path}",
        "save_dir_title": "Teşhis Raporlarının Kaydedileceği Klasörü Seçin",
        "err_title": "Teşhis Hatası",
        "st_FM27_NOT_RUNNING": "FM27 Çalışmıyor",
        "st_SUPPORTED_READY": "Desteklenen Sürüm — Hazır",
        "st_SUPPORTED_NO_CAREER": "Desteklenen Sürüm — Kariyer Yükleyin",
        "st_SUPPORTED_PROBE_WARNING": "Desteklenen Sürüm — Okuma Uyarısı",
        "st_UNSUPPORTED_BUILD": "Desteklenmeyen Sürüm (Bilgi Toplandı)",
    },
}


def _resource_path(rel: str) -> Path:
    base = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent.parent))
    cand = base / rel
    if cand.exists():
        return cand
    return Path(__file__).resolve().parent.parent / rel


class _DiagWorker(QThread):
    finished_ok = Signal(object)  # DiagnosticReport
    failed = Signal(str)

    def __init__(self, inspector=None, memory_backend=None, parent=None) -> None:
        super().__init__(parent)
        self._inspector = inspector
        self._memory_backend = memory_backend

    def run(self) -> None:
        try:
            rep = run_diagnostics(inspector=self._inspector, memory_backend=self._memory_backend)
            self.finished_ok.emit(rep)
        except Exception as exc:
            self.failed.emit(f"{type(exc).__name__}: {exc}")


class DiagnosticsWindow(QMainWindow):
    def __init__(self, *, lang: str = "en", inspector=None, memory_backend=None) -> None:
        super().__init__()
        self.lang = lang if lang in ("en", "tr") else "en"
        self._inspector = inspector
        self._memory_backend = memory_backend
        self._worker: _DiagWorker | None = None
        self.current_report: DiagnosticReport | None = None

        self.resize(980, 740)
        self.setMinimumSize(820, 620)
        self.setStyleSheet(get_stylesheet("alantor"))

        ico = _resource_path("assets/alantor_shield.ico")
        if ico.is_file():
            self.setWindowIcon(QIcon(str(ico)))

        central = QWidget()
        self.setCentralWidget(central)
        lay = QVBoxLayout(central)
        lay.setSpacing(12)
        lay.setContentsMargins(16, 14, 16, 14)

        # Brand Header + Language Switcher
        hdr = QFrame()
        hdr.setObjectName("BrandHeader")
        hl = QHBoxLayout(hdr)
        hl.setSpacing(14)

        lbl_logo = QLabel()
        lbl_logo.setStyleSheet("background: transparent;")
        png = _resource_path("assets/alantor_shield_512.png")
        if png.is_file():
            lbl_logo.setPixmap(QPixmap(str(png)).scaled(48, 48, Qt.KeepAspectRatio, Qt.SmoothTransformation))
        hl.addWidget(lbl_logo)

        title_box = QVBoxLayout()
        title_box.setSpacing(2)
        lbl_t = QLabel(f"{DIAG_APP_NAME}  v{DIAG_VERSION}")
        lbl_t.setObjectName("BrandTitle")
        self.lbl_sub = QLabel()
        self.lbl_sub.setObjectName("BrandSlogan")
        title_box.addWidget(lbl_t)
        title_box.addWidget(self.lbl_sub)
        hl.addLayout(title_box, 1)

        self.lbl_lang = QLabel()
        self.lbl_lang.setStyleSheet("background: transparent; color: #94949E; font-weight: 600;")
        self.cmb_lang = QComboBox()
        self.cmb_lang.addItem("English", "en")
        self.cmb_lang.addItem("Türkçe", "tr")
        self.cmb_lang.setCurrentIndex(0 if self.lang == "en" else 1)
        self.cmb_lang.currentIndexChanged.connect(self._on_lang_changed)
        hl.addWidget(self.lbl_lang)
        hl.addWidget(self.cmb_lang)
        lay.addWidget(hdr)

        # Read-Only & Privacy Notice
        self.lbl_privacy = QLabel()
        self.lbl_privacy.setWordWrap(True)
        self.lbl_privacy.setStyleSheet(
            "background: #1C1C20; color: #D4D4DC; border: 1px solid #333338; "
            "border-left: 3px solid #EF3340; border-radius: 6px; padding: 9px 12px; font-size: 12px;"
        )
        lay.addWidget(self.lbl_privacy)

        # 3 Summary Status Cards
        cards = QGridLayout()
        cards.setSpacing(10)
        self.lbl_c_status_t, self.lbl_c_status_v = self._make_card(cards, 0)
        self.lbl_c_plat_t, self.lbl_c_plat_v = self._make_card(cards, 1)
        self.lbl_c_ver_t, self.lbl_c_ver_v = self._make_card(cards, 2)
        lay.addLayout(cards)

        # Action Buttons Row
        btn_row = QHBoxLayout()
        btn_row.setSpacing(10)
        self.btn_run = QPushButton()
        self.btn_run.setObjectName("ApplyButton")
        self.btn_run.clicked.connect(self.start_diagnostics)
        self.btn_save = QPushButton()
        self.btn_save.setEnabled(False)
        self.btn_save.clicked.connect(self.save_reports)
        self.btn_copy = QPushButton()
        self.btn_copy.setEnabled(False)
        self.btn_copy.clicked.connect(self.copy_report)
        btn_row.addWidget(self.btn_run, 2)
        btn_row.addWidget(self.btn_save, 1)
        btn_row.addWidget(self.btn_copy, 1)
        lay.addLayout(btn_row)

        # Diagnostic Results Preview
        self.grp_res = QGroupBox()
        rl = QVBoxLayout(self.grp_res)
        self.txt_results = QPlainTextEdit()
        self.txt_results.setReadOnly(True)
        self.txt_results.setStyleSheet(
            "font-family: 'Consolas', 'Cascadia Mono', monospace; font-size: 12px; "
            "background: #141417; color: #F1F1F3; border: 1px solid #333338;"
        )
        rl.addWidget(self.txt_results)
        lay.addWidget(self.grp_res, 1)

        self.apply_language(self.lang)

    def _make_card(self, grid: QGridLayout, col: int) -> tuple[QLabel, QLabel]:
        f = QFrame()
        f.setObjectName("Card")
        fl = QVBoxLayout(f)
        fl.setContentsMargins(10, 8, 10, 8)
        lt = QLabel()
        lt.setObjectName("KpiTitle")
        lv = QLabel("-")
        lv.setStyleSheet("font-size: 15px; font-weight: 700; color: #F1F1F3; background: transparent;")
        lv.setWordWrap(True)
        fl.addWidget(lt)
        fl.addWidget(lv)
        grid.addWidget(f, 0, col)
        return lt, lv

    def _tr(self, key: str, **kw) -> str:
        s = UI_STRINGS[self.lang].get(key, key)
        return s.format(**kw) if kw else s

    def _on_lang_changed(self) -> None:
        self.apply_language(self.cmb_lang.currentData() or "en")

    def apply_language(self, lang: str) -> None:
        self.lang = lang if lang in ("en", "tr") else "en"
        self.setWindowTitle(self._tr("win_title"))
        self.lbl_sub.setText(self._tr("subtitle"))
        self.lbl_lang.setText(self._tr("lang_lbl"))
        self.lbl_privacy.setText(self._tr("privacy_box"))
        self.lbl_c_status_t.setText(self._tr("card_status"))
        self.lbl_c_plat_t.setText(self._tr("card_platform"))
        self.lbl_c_ver_t.setText(self._tr("card_version"))
        self.btn_run.setText(self._tr("btn_running") if (self._worker and self._worker.isRunning()) else self._tr("btn_run"))
        self.btn_save.setText(self._tr("btn_save"))
        self.btn_copy.setText(self._tr("btn_copy"))
        self.grp_res.setTitle(self._tr("grp_results"))
        if self.current_report is None:
            self.lbl_c_status_v.setText(self._tr("idle_val"))
            self.lbl_c_plat_v.setText("-")
            self.lbl_c_ver_v.setText("-")
            self.txt_results.setPlaceholderText(self._tr("placeholder"))
        else:
            self._render_report(self.current_report)

    def start_diagnostics(self) -> None:
        if self._worker and self._worker.isRunning():
            return
        self.btn_run.setEnabled(False)
        self.btn_run.setText(self._tr("btn_running"))
        self.btn_save.setEnabled(False)
        self.btn_copy.setEnabled(False)
        self._worker = _DiagWorker(inspector=self._inspector, memory_backend=self._memory_backend, parent=self)
        self._worker.finished_ok.connect(self._on_finished)
        self._worker.failed.connect(self._on_failed)
        self._worker.start()

    def _on_finished(self, rep: DiagnosticReport) -> None:
        self.current_report = rep
        self.btn_run.setEnabled(True)
        self.btn_run.setText(self._tr("btn_run"))
        self.btn_save.setEnabled(True)
        self.btn_copy.setEnabled(True)
        self._render_report(rep)

    def _on_failed(self, err: str) -> None:
        self.btn_run.setEnabled(True)
        self.btn_run.setText(self._tr("btn_run"))
        QMessageBox.critical(self, self._tr("err_title"), err)

    def _render_report(self, rep: DiagnosticReport) -> None:
        st_lbl = self._tr(f"st_{rep.connection_status}")
        col = "#22C55E" if rep.connection_status == "SUPPORTED_READY" else (
            "#EF3340" if rep.connection_status == "UNSUPPORTED_BUILD" else "#F59E0B"
        )
        self.lbl_c_status_v.setText(f"● {st_lbl}")
        self.lbl_c_status_v.setStyleSheet(f"font-size: 15px; font-weight: 700; color: {col}; background: transparent;")
        self.lbl_c_plat_v.setText(rep.detected_platform.upper())
        ver_disp = rep.detected_game_version
        if rep.detected_edition_type == "DEMO" and ver_disp not in ("UNAVAILABLE", "-"):
            ver_disp = f"{ver_disp} (DEMO)"
        self.lbl_c_ver_v.setText(ver_disp)
        self.txt_results.setPlainText(rep.to_text_str())

    def copy_report(self) -> None:
        if self.current_report is None:
            return
        QApplication.clipboard().setText(self.current_report.to_text_str())
        QMessageBox.information(self, self._tr("copied_title"), self._tr("copied_body"))

    def save_reports(self, target_dir: Path | None = None) -> tuple[Path, Path] | None:
        if self.current_report is None:
            return None
        if target_dir is None:
            chosen = QFileDialog.getExistingDirectory(self, self._tr("save_dir_title"), str(Path.cwd()))
            if not chosen:
                return None
            out_dir = Path(chosen)
        else:
            out_dir = Path(target_dir)
            out_dir.mkdir(parents=True, exist_ok=True)
        json_path = out_dir / "FMAE_Diagnostic_Report.json"
        txt_path = out_dir / "FMAE_Diagnostic_Report.txt"
        json_path.write_text(self.current_report.to_json_str(), encoding="utf-8")
        txt_path.write_text(self.current_report.to_text_str(), encoding="utf-8")
        if target_dir is None:
            QMessageBox.information(
                self,
                self._tr("saved_title"),
                self._tr("saved_body", json_path=str(json_path), txt_path=str(txt_path)),
            )
        return json_path, txt_path


def _configure_stdio_utf8() -> None:
    for stream in (sys.stdout, sys.stderr):
        if stream is not None and hasattr(stream, "reconfigure"):
            try:
                stream.reconfigure(encoding="utf-8", errors="replace")
            except Exception:
                pass


def main(argv: list[str] | None = None) -> int:
    _configure_stdio_utf8()
    if sys.platform == "win32":
        try:
            ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(f"Alantor.FMAE.Diagnostics.{DIAG_VERSION}")
        except Exception:
            pass

    parser = argparse.ArgumentParser(prog=DIAG_SHORT, description=DIAG_APP_NAME)
    parser.add_argument("--version", action="store_true", help="Print diagnostic tool version")
    parser.add_argument("--smoke-test", action="store_true", help="Verify GUI boot without touching FM27 and exit")
    args, qt_args = parser.parse_known_args(argv)

    if args.version:
        print(f"{DIAG_APP_NAME} ({DIAG_SHORT}) v{DIAG_VERSION} (target=FMAE v{FMAE_TARGET_VERSION})", flush=True)
        return 0

    app = QApplication([sys.argv[0], *qt_args])
    app.setStyle("Fusion")
    app.setApplicationName(DIAG_APP_NAME)
    app.setApplicationVersion(DIAG_VERSION)

    ico = _resource_path("assets/alantor_shield.ico")
    if ico.is_file():
        app.setWindowIcon(QIcon(str(ico)))

    if args.smoke_test:
        win = DiagnosticsWindow(lang="en")
        app.processEvents()
        assert win.current_report is None, "Diagnostics must not auto-run before user clicks Run Diagnostics"
        print(f"DIAG_SMOKE_TEST_OK v{DIAG_VERSION} readonly=True auto_run=False", flush=True)
        win.close()
        app.processEvents()
        app.quit()
        return 0

    win = DiagnosticsWindow(lang="en")
    win.show()
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
