"""Alantor Red-Black Theme for FM Alantor Evolution (FMAE).

Palette:
  - Main background:   #101012
  - Panel background:  #1C1C20
  - Primary red:       #B91C24
  - Accent red:        #EF3340
  - Primary text:      #F1F1F3
  - Secondary text:    #94949E
  - Panel borders:     #333338
"""
from __future__ import annotations

ALANTOR_QSS = """
QMainWindow, QWidget {
    background-color: #101012;
    color: #F1F1F3;
    font-family: "Segoe UI", "Inter", "Microsoft YaHei UI", "Microsoft YaHei", "PingFang SC", sans-serif;
    font-size: 13px;
}
QTabWidget::pane {
    border: 1px solid #333338;
    background: #101012;
    border-radius: 6px;
}
QTabBar::tab {
    background: #1C1C20;
    color: #94949E;
    padding: 9px 18px;
    margin-right: 4px;
    border-top-left-radius: 6px;
    border-top-right-radius: 6px;
    border: 1px solid #333338;
    border-bottom: none;
    font-weight: 600;
}
QTabBar::tab:selected {
    background: #B91C24;
    color: #F1F1F3;
    border-color: #EF3340;
}
QTabBar::tab:hover:!selected {
    background: #26262C;
    color: #F1F1F3;
}
QGroupBox {
    background: #1C1C20;
    border: 1px solid #333338;
    border-radius: 8px;
    margin-top: 14px;
    padding: 12px;
    font-weight: 700;
    color: #F1F1F3;
}
QGroupBox::title {
    subcontrol-origin: margin;
    left: 12px;
    padding: 0 6px;
    color: #EF3340;
}
QFrame#Card {
    background: #1C1C20;
    border: 1px solid #333338;
    border-radius: 8px;
    padding: 10px;
}
QFrame#BrandHeader {
    background: #1C1C20;
    border: 1px solid #333338;
    border-left: 4px solid #B91C24;
    border-radius: 8px;
    padding: 10px 14px;
}
QLabel#BrandTitle {
    color: #F1F1F3;
    font-size: 18px;
    font-weight: 800;
    background: transparent;
}
QLabel#BrandSlogan {
    color: #EF3340;
    font-size: 12px;
    font-weight: 600;
    background: transparent;
}
QLabel#KpiTitle {
    color: #94949E;
    font-size: 11px;
    font-weight: 600;
    background: transparent;
}
QLabel#KpiValue {
    color: #F1F1F3;
    font-size: 20px;
    font-weight: 800;
    background: transparent;
}
QLabel#MutedLabel {
    color: #94949E;
    background: transparent;
}
QPushButton {
    background: #24242A;
    color: #F1F1F3;
    border: 1px solid #333338;
    border-radius: 6px;
    padding: 7px 14px;
    font-weight: 600;
    outline: none;
}
QPushButton:hover {
    background: #2E2E36;
    border-color: #EF3340;
}
QPushButton:pressed {
    background: #18181C;
    border-color: #B91C24;
}
QPushButton:focus {
    outline: none;
    border-color: #EF3340;
}
QPushButton:disabled {
    background: #161619;
    color: #55555E;
    border-color: #25252A;
}
QPushButton#PrimaryButton {
    background: #B91C24;
    color: #F1F1F3;
    border: 1px solid #EF3340;
}
QPushButton#PrimaryButton:hover {
    background: #D9232E;
    border-color: #FF4D58;
}
QPushButton#PrimaryButton:pressed {
    background: #8F151B;
    border-color: #B91C24;
}
QPushButton#PrimaryButton:disabled {
    background: #3A1A1D;
    color: #7D5A5D;
    border-color: #4A2226;
}
QPushButton#ApplyButton {
    background: #B91C24;
    color: #F1F1F3;
    border: 1px solid #EF3340;
    border-radius: 6px;
    padding: 9px 18px;
    font-weight: 700;
    font-size: 13px;
}
QPushButton#ApplyButton:hover {
    background: #EF3340;
    border-color: #FF5964;
}
QPushButton#ApplyButton:pressed {
    background: #8F151B;
    border-color: #B91C24;
}
QPushButton#ApplyButton:disabled {
    background: #2C1719;
    color: #7A565A;
    border-color: #422024;
}
QPushButton#DangerButton {
    background: #4A1418;
    color: #F1F1F3;
    border: 1px solid #8F151B;
}
QPushButton#DangerButton:hover {
    background: #7F1D1D;
    border-color: #EF3340;
}
QPushButton#DangerButton:pressed {
    background: #3A1013;
}
QPushButton#DangerButton:disabled {
    background: #221618;
    color: #6B4D50;
    border-color: #321E20;
}
QLineEdit, QComboBox, QSpinBox, QDoubleSpinBox, QDateEdit, QTextEdit, QPlainTextEdit {
    background: #141417;
    color: #F1F1F3;
    border: 1px solid #333338;
    border-radius: 5px;
    padding: 5px 8px;
    selection-background-color: #B91C24;
    selection-color: #F1F1F3;
}
QLineEdit:hover, QComboBox:hover, QSpinBox:hover, QDoubleSpinBox:hover, QDateEdit:hover {
    border-color: #5A3034;
}
QLineEdit:focus, QComboBox:focus, QSpinBox:focus, QDoubleSpinBox:focus, QDateEdit:focus, QTextEdit:focus, QPlainTextEdit:focus {
    border-color: #EF3340;
    outline: none;
}
QComboBox::drop-down {
    border: none;
    width: 22px;
}
QComboBox QAbstractItemView {
    background: #1C1C20;
    color: #F1F1F3;
    selection-background-color: #B91C24;
    selection-color: #F1F1F3;
    border: 1px solid #333338;
    outline: 0;
}
QCheckBox {
    color: #F1F1F3;
    spacing: 8px;
    background: transparent;
    outline: none;
}
QCheckBox::indicator {
    width: 16px;
    height: 16px;
    border-radius: 3px;
    border: 1px solid #4A4A52;
    background: #141417;
}
QCheckBox::indicator:hover {
    border-color: #EF3340;
}
QCheckBox::indicator:checked {
    background: #B91C24;
    border-color: #EF3340;
}
QCheckBox::indicator:disabled {
    background: #18181C;
    border-color: #2A2A30;
}
QTableView, QTableWidget {
    background-color: #141417;
    alternate-background-color: #19191E;
    color: #F1F1F3;
    gridline-color: #25252B;
    border: 1px solid #333338;
    selection-background-color: #6B141A;
    selection-color: #F1F1F3;
    outline: 0;
}
QTableView::item, QTableWidget::item {
    border: none;
    padding: 4px 8px;
}
QTableView::item:hover, QTableWidget::item:hover {
    background-color: #2A1619;
    color: #F1F1F3;
}
QTableView::item:selected, QTableWidget::item:selected {
    background-color: #6B141A;
    color: #F1F1F3;
    border-top: 1px solid #EF3340;
    border-bottom: 1px solid #EF3340;
}
QTableView::item:selected:!active, QTableWidget::item:selected:!active {
    background-color: #4D1217;
    color: #F1F1F3;
    border-top: 1px solid #B91C24;
    border-bottom: 1px solid #B91C24;
}
QTableView::item:focus, QTableWidget::item:focus {
    outline: none;
}
QTableView::indicator, QTableWidget::indicator {
    width: 15px;
    height: 15px;
    border-radius: 3px;
    border: 1px solid #4A4A52;
    background: #141417;
}
QTableView::indicator:hover, QTableWidget::indicator:hover {
    border-color: #EF3340;
}
QTableView::indicator:checked, QTableWidget::indicator:checked {
    background: #B91C24;
    border-color: #EF3340;
}
QTableCornerButton::section {
    background: #1C1C20;
    border: 1px solid #333338;
}
QHeaderView::section {
    background: #1C1C20;
    color: #F1F1F3;
    padding: 6px 8px;
    border: 1px solid #333338;
    font-weight: 700;
}
QHeaderView::section:hover {
    background: #26262C;
    color: #F1F1F3;
}
QProgressBar {
    border: 1px solid #333338;
    border-radius: 6px;
    text-align: center;
    background: #141417;
    color: #F1F1F3;
    font-weight: 700;
}
QProgressBar::chunk {
    background: #B91C24;
    border-radius: 5px;
}
QCalendarWidget QAbstractItemView {
    background: #141417;
    color: #F1F1F3;
    selection-background-color: #B91C24;
    selection-color: #F1F1F3;
}
QScrollBar:vertical {
    background: #101012;
    width: 10px;
    border: none;
}
QScrollBar::handle:vertical {
    background: #333338;
    border-radius: 5px;
    min-height: 24px;
}
QScrollBar::handle:vertical:hover {
    background: #B91C24;
}
QScrollBar:horizontal {
    background: #101012;
    height: 10px;
    border: none;
}
QScrollBar::handle:horizontal {
    background: #333338;
    border-radius: 5px;
    min-width: 24px;
}
QScrollBar::handle:horizontal:hover {
    background: #B91C24;
}
QScrollBar::add-line, QScrollBar::sub-line {
    width: 0px;
    height: 0px;
}
QToolTip {
    background: #1C1C20;
    color: #F1F1F3;
    border: 1px solid #EF3340;
    padding: 4px 8px;
    border-radius: 4px;
}
QMessageBox {
    background: #1C1C20;
    color: #F1F1F3;
}
QSplitter::handle {
    background: #333338;
}
QFrame#SubNavBar {
    background: #16161A;
    border: 1px solid #2A2A32;
    border-radius: 8px;
    padding: 4px;
}
QPushButton#SubNavBtn {
    background: transparent;
    color: #A0A0AC;
    border: 1px solid transparent;
    border-radius: 6px;
    padding: 6px 14px;
    font-weight: 600;
    font-size: 12px;
}
QPushButton#SubNavBtn:hover:!checked {
    background: #23232A;
    color: #F1F1F3;
}
QPushButton#SubNavBtn:checked {
    background: #2A1619;
    color: #F1F1F3;
    border: 1px solid #EF3340;
}
QFrame#PreviewNoticeBanner {
    background: #1D1718;
    border: 1px solid #5A2227;
    border-left: 3px solid #EF3340;
    border-radius: 6px;
    padding: 6px 10px;
}
"""


def get_stylesheet(theme: str = "alantor") -> str:
    import sys
    from pathlib import Path

    base = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent.parent))
    chk = base / "assets" / "checkmark.svg"
    if not chk.is_file():
        chk = Path(__file__).resolve().parent.parent / "assets" / "checkmark.svg"
    chk_url = chk.as_posix() if chk.is_file() else ""
    extra = (
        f'\nQCheckBox::indicator:checked, QCheckBox::indicator:checked:disabled, '
        f'QTableView::indicator:checked, QTableWidget::indicator:checked {{ image: url("{chk_url}"); }}\n'
        if chk_url
        else ""
    )
    return ALANTOR_QSS + extra
