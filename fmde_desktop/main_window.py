"""FM Alantor Evolution (FMAE) v1.0.0 — Live-Only Bilingual PySide6 Main Window.

5 Tabs:
  1. Genel Bakış / Overview  (Brand Header, Auto Live FM27 Connection, 12 Packages, KPIs, Chart, Live PA Apply)
  2. Oyuncular / Players     (Virtualized 25-column table, filters, Player Detail breakdown, User Exclusion)
  3. Raporlar / Reports      (Mechanism & Age Group tables, PA distribution chart, CSV/JSON export)
  4. Ayarlar / Settings      (TR/EN Language, fmde_v2.0 advanced parameters, Reset to Defaults)
  5. Hakkında / About        (Alantor Shield, slogan, developer, GPLv3 & Third-Party Licenses, SI/SEGA disclaimer)
"""
from __future__ import annotations

import csv
import json
import sys
from datetime import date
from pathlib import Path

from PySide6.QtCore import QDate, QStandardPaths, Qt, QTimer
from PySide6.QtGui import QIcon, QPixmap
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDateEdit,
    QDoubleSpinBox,
    QFileDialog,
    QFormLayout,
    QFrame,
    QGridLayout,
    QGroupBox,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QMainWindow,
    QMessageBox,
    QPlainTextEdit,
    QProgressBar,
    QPushButton,
    QScrollArea,
    QSplitter,
    QStyle,
    QStyledItemDelegate,
    QTableView,
    QTableWidget,
    QTableWidgetItem,
    QTabWidget,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)

from fmde.analytics import (
    BULK_CLEAR_ALL,
    BULK_EXCLUDE_ALL_CHANGES,
    BULK_EXCLUDE_NEGATIVE,
    BULK_EXCLUDE_POSITIVE,
    BULK_REMOVE_FILTERED,
    EXCLUSION_ALL,
    BulkExclusionPreview,
    PlayerFilterCriteria,
)
from fmde.ca_config import CAConfig, CAFrequency, CAIntensity
from fmde.ca_store import (
    CAStateStore,
    CoordinatedPreviewBundle,
    build_write_targets_from_bundle,
    make_settings_fingerprint,
)
from fmde.ca_writer import CATransactionJournal
from fmde.coordinator import ExecutionMode
from fmde.live_memory import LiveSessionStatus
from fmde.v2.config import FMDEV2Config, V2_ALGORITHM_VERSION
from fmde.v2.packages import DevelopmentPackage
from fmde.v2.service import FMDEV2Service, V2PreviewBundle
from fmde_desktop import (
    APP_DEVELOPER,
    APP_NAME,
    APP_SHORT,
    APP_SLOGAN_EN,
    APP_SLOGAN_TR,
    APP_VERSION,
)
from fmde_desktop.ca_history_tab import CAHistoryTab
from fmde_desktop.charts import BarChartWidget
from fmde_desktop.config import DesktopSettings
from fmde_desktop.global_analysis_tab import GlobalAnalysisTab
from fmde_desktop.i18n import (
    detect_system_language,
    fmt_date,
    fmt_float,
    fmt_int,
    get_available_languages,
    qt_date_format,
    resolve_language_code,
    tr,
    translate_engine_error,
    translate_reason,
)
from fmde_desktop.models_qt import PlayerFilterProxyModel, PlayerTableModel
from fmde_desktop.player_discovery_tab import PlayerDiscoveryTab
from fmde_desktop.player_insights_dialog import PlayerInsightsDialog
from fmde_desktop.players_filter_panel import PlayersFilterPanel
from fmde_desktop.theme import get_stylesheet
from fmde_desktop.workers import (
    FMAECAUndoWorker,
    FMAECoordinatedAnalyzeWorker,
    FMAECoordinatedApplyWorker,
    FMAELiveAnalyzeWorker,
    FMAELiveApplyWorker,
    GlobalAnalyticsWorker,
    LiveProbeWorker,
)

CA_FREQ_ORDER = [
    CAFrequency.MONTHLY,
    CAFrequency.BIMONTHLY,
    CAFrequency.QUARTERLY,
    CAFrequency.SEMIANNUAL,
    CAFrequency.TRANSFER_WINDOWS,
    CAFrequency.MID_AND_END_SEASON,
    CAFrequency.SEASON_END,
    CAFrequency.MANUAL,
]

CA_INTENSITY_ORDER = [
    CAIntensity.LOW,
    CAIntensity.BALANCED,
    CAIntensity.HIGH,
]

UNIFIED_PERIOD_ORDER: list[str] = [
    "1m",
    "2m",
    "3m",
    "6m",
    "transfer_windows",
    "half_season",
    "full_season",
    "1y",
    "2y",
    "3y",
    "5y",
    "custom_range",
    "all_career",
]

# Maps each unified Overview period code -> (PA DevelopmentPackage, CA CAFrequency | None).
# None for CAFrequency indicates a historical multi-season / custom period supported only by Dynamic PA.
UNIFIED_PERIOD_MAP: dict[str, tuple[DevelopmentPackage, CAFrequency | None]] = {
    "1m": (DevelopmentPackage.MONTH_1, CAFrequency.MONTHLY),
    "2m": (DevelopmentPackage.MONTH_2, CAFrequency.BIMONTHLY),
    "3m": (DevelopmentPackage.MONTH_3, CAFrequency.QUARTERLY),
    "6m": (DevelopmentPackage.MONTH_6, CAFrequency.SEMIANNUAL),
    "transfer_windows": (DevelopmentPackage.HALF_SEASON, CAFrequency.TRANSFER_WINDOWS),
    "half_season": (DevelopmentPackage.HALF_SEASON, CAFrequency.MID_AND_END_SEASON),
    "full_season": (DevelopmentPackage.FULL_SEASON, CAFrequency.SEASON_END),
    "1y": (DevelopmentPackage.YEAR_1, CAFrequency.SEASON_END),
    "2y": (DevelopmentPackage.YEAR_2, None),
    "3y": (DevelopmentPackage.YEAR_3, None),
    "5y": (DevelopmentPackage.YEAR_5, None),
    "custom_range": (DevelopmentPackage.CUSTOM_RANGE, None),
    "all_career": (DevelopmentPackage.ALL_CAREER, None),
}

PACKAGE_ORDER = [
    DevelopmentPackage.MONTH_1,
    DevelopmentPackage.MONTH_2,
    DevelopmentPackage.MONTH_3,
    DevelopmentPackage.MONTH_6,
    DevelopmentPackage.HALF_SEASON,
    DevelopmentPackage.FULL_SEASON,
    DevelopmentPackage.YEAR_1,
    DevelopmentPackage.YEAR_2,
    DevelopmentPackage.YEAR_3,
    DevelopmentPackage.YEAR_5,
    DevelopmentPackage.CUSTOM_RANGE,
    DevelopmentPackage.ALL_CAREER,
]


def _asset_path(rel: str) -> Path:
    base = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent.parent))
    cand = base / rel
    if cand.exists():
        return cand
    return Path(__file__).resolve().parent.parent / rel


def _kpi_card(title: str, value: str = "-") -> tuple[QFrame, QLabel, QLabel]:
    frame = QFrame()
    frame.setObjectName("Card")
    lay = QVBoxLayout(frame)
    lay.setContentsMargins(10, 8, 10, 8)
    lbl_t = QLabel(title)
    lbl_t.setObjectName("KpiTitle")
    lbl_v = QLabel(value)
    lbl_v.setObjectName("KpiValue")
    lay.addWidget(lbl_t)
    lay.addWidget(lbl_v)
    return frame, lbl_t, lbl_v


def _age_bucket(age: int | None) -> str:
    if age is None or age < 18:
        return "<18"
    if age <= 20:
        return "18–20"
    if age <= 24:
        return "21–24"
    if age <= 30:
        return "25–30"
    if age <= 33:
        return "31–33"
    return "34+"


class _NoFocusDelegate(QStyledItemDelegate):
    """Strips OS/Qt per-cell focus rectangle so every table cell looks uniform and flat."""

    def initStyleOption(self, option, index) -> None:
        super().initStyleOption(option, index)
        option.state &= ~QStyle.State_HasFocus


class MainWindow(QMainWindow):
    def __init__(
        self,
        settings: DesktopSettings | None = None,
        *,
        auto_poll: bool = True,
        live_backend_override=None,
    ) -> None:
        super().__init__()
        self.settings = settings or DesktopSettings.load()
        self.lang = resolve_language_code(self.settings.language) or detect_system_language()
        self.service = FMDEV2Service(None)  # Strictly stateless (zero SQLite dependency!)
        self.ca_state_store = CAStateStore(self.settings.ca_state_dir())
        self.ca_journal = CATransactionJournal(self.settings.ca_journal_path())
        self._live_backend_override = live_backend_override
        self._ca_writer_adapter_override = None
        self._last_live_status: LiveSessionStatus | None = None
        self.current_bundle: V2PreviewBundle | None = None
        self.current_coord_bundle: CoordinatedPreviewBundle | None = None
        self._preview_stale: bool = False
        self._selected_detail_uid: int | None = None
        self._players_source_spec: dict | None = None

        self._probe_worker: LiveProbeWorker | None = None
        self._analyze_worker = None
        self._apply_worker = None
        self._undo_worker: FMAECAUndoWorker | None = None
        self._analytics_rows: list | None = None
        self._analysis_generation: int = 0
        self._insight_index = None
        self._insight_requested = None
        self._insight_error = False
        self._insight_dialog = None
        self._analytics_generation: int = 0
        self._analytics_is_new_analysis: bool = True
        self._analytics_worker: GlobalAnalyticsWorker | None = None
        self._analytics_stale_workers: list[GlobalAnalyticsWorker] = []
        self._analytics_debounce_timer = QTimer(self)
        self._analytics_debounce_timer.setSingleShot(True)
        self._analytics_debounce_timer.setInterval(150)
        self._analytics_debounce_timer.timeout.connect(self._dispatch_global_analytics)

        self.resize(1340, 860)
        self.setMinimumSize(1024, 680)
        self.setStyleSheet(get_stylesheet("alantor"))

        ico = _asset_path("assets/alantor_shield.ico")
        if ico.is_file():
            self.setWindowIcon(QIcon(str(ico)))

        self.tabs = QTabWidget()
        self.setCentralWidget(self.tabs)

        self._build_overview_tab()
        self._build_players_tab()
        self._build_global_analysis_tab()
        self._build_player_discovery_tab()
        self._build_reports_tab()
        self._build_ca_history_tab()
        self._build_settings_tab()
        self._build_about_tab()

        self.apply_language(self.lang)

        # Automatic non-blocking live FM27 connection polling (every 4 seconds)
        self._poll_timer = QTimer(self)
        self._poll_timer.setInterval(4000)
        self._poll_timer.timeout.connect(self.refresh_live_connection)
        if auto_poll:
            self._poll_timer.start()
            QTimer.singleShot(150, self.refresh_live_connection)

    # =========================================================================
    # TAB 1: GENEL BAKIŞ / OVERVIEW
    # =========================================================================
    def _build_overview_tab(self) -> None:
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        root = QWidget()
        lay = QVBoxLayout(root)
        lay.setSpacing(10)

        # Brand Header
        hdr = QFrame()
        hdr.setObjectName("BrandHeader")
        hl = QHBoxLayout(hdr)
        hl.setSpacing(14)
        self.lbl_hdr_logo = QLabel()
        self.lbl_hdr_logo.setStyleSheet("background: transparent;")
        png_path = _asset_path("assets/alantor_shield_512.png")
        if png_path.is_file():
            pm = QPixmap(str(png_path)).scaled(48, 48, Qt.KeepAspectRatio, Qt.SmoothTransformation)
            self.lbl_hdr_logo.setPixmap(pm)
        hl.addWidget(self.lbl_hdr_logo)

        title_col = QVBoxLayout()
        title_col.setSpacing(2)
        self.lbl_brand_title = QLabel(f"{APP_NAME} ({APP_SHORT})  v{APP_VERSION}")
        self.lbl_brand_title.setObjectName("BrandTitle")
        self.lbl_brand_slogan = QLabel()
        self.lbl_brand_slogan.setObjectName("BrandSlogan")
        title_col.addWidget(self.lbl_brand_title)
        title_col.addWidget(self.lbl_brand_slogan)
        hl.addLayout(title_col)
        hl.addStretch()

        # Top-right scalable language switcher (native language names; preserves state)
        self.cmb_quick_lang = QComboBox()
        self.cmb_quick_lang.setMinimumWidth(118)
        self.cmb_quick_lang.setCursor(Qt.PointingHandCursor)
        for loc in get_available_languages():
            self.cmb_quick_lang.addItem(loc.native_name, loc.code)
        ql_idx = self.cmb_quick_lang.findData(self.lang)
        if ql_idx >= 0:
            self.cmb_quick_lang.setCurrentIndex(ql_idx)
        self.cmb_quick_lang.currentIndexChanged.connect(self._on_quick_lang_changed)
        hl.addWidget(self.cmb_quick_lang)
        lay.addWidget(hdr)

        # 1. Live Connection Group
        self.grp_live = QGroupBox()
        gl = QGridLayout(self.grp_live)
        self.lbl_c_status = QLabel()
        self.lbl_val_status = QLabel("-")
        self.lbl_val_status.setWordWrap(True)
        self.lbl_c_ver = QLabel()
        self.lbl_val_ver = QLabel("-")
        self.lbl_c_plat = QLabel()
        self.lbl_val_plat = QLabel("-")
        self.lbl_c_date = QLabel()
        self.lbl_val_date = QLabel("-")
        self.lbl_c_pl = QLabel()
        self.lbl_val_pl = QLabel("-")
        self.btn_refresh = QPushButton()
        self.btn_refresh.setObjectName("PrimaryButton")
        self.btn_refresh.clicked.connect(self.refresh_live_connection)
        self.btn_save_diag = QPushButton()
        self.btn_save_diag.clicked.connect(lambda _checked=False: self.save_compatibility_report())

        gl.addWidget(self.lbl_c_status, 0, 0)
        gl.addWidget(self.lbl_val_status, 0, 1, 1, 5)
        gl.addWidget(self.btn_refresh, 0, 6)
        gl.addWidget(self.lbl_c_ver, 1, 0)
        gl.addWidget(self.lbl_val_ver, 1, 1)
        gl.addWidget(self.lbl_c_plat, 1, 2)
        gl.addWidget(self.lbl_val_plat, 1, 3)
        gl.addWidget(self.lbl_c_date, 1, 4)
        gl.addWidget(self.lbl_val_date, 1, 5)
        gl.addWidget(self.btn_save_diag, 1, 6)
        gl.addWidget(self.lbl_c_pl, 2, 0)
        gl.addWidget(self.lbl_val_pl, 2, 1)
        lay.addWidget(self.grp_live)

        # 2. Package & Analysis Group (Dynamic PA + Dynamic CA controls)
        self.grp_pkg = QGroupBox()
        pl = QVBoxLayout(self.grp_pkg)

        # Engine Mode & CA Controls Rows
        self.chk_enable_pa = QCheckBox()
        self.chk_enable_pa.setChecked(self.settings.enable_dynamic_pa)
        self.chk_enable_pa.toggled.connect(self._on_engine_settings_changed)
        self.chk_enable_ca = QCheckBox()
        self.chk_enable_ca.setChecked(self.settings.enable_dynamic_ca)
        self.chk_enable_ca.toggled.connect(self._on_engine_settings_changed)

        self.lbl_ca_int = QLabel()
        self.cmb_ca_intensity = QComboBox()
        for ci in CA_INTENSITY_ORDER:
            self.cmb_ca_intensity.addItem(ci.value, ci.value)
        ci_idx = self.cmb_ca_intensity.findData(self.settings.ca_intensity)
        if ci_idx >= 0:
            self.cmb_ca_intensity.setCurrentIndex(ci_idx)
        self.cmb_ca_intensity.currentIndexChanged.connect(self._on_engine_settings_changed)

        self.chk_ca_db_balance = QCheckBox()
        self.chk_ca_db_balance.setChecked(self.settings.ca_db_balance)
        self.chk_ca_db_balance.toggled.connect(self._on_engine_settings_changed)

        self.lbl_ca_freq = QLabel()
        self.cmb_ca_freq = QComboBox()
        for cf in CA_FREQ_ORDER:
            self.cmb_ca_freq.addItem(cf.value, cf.value)
        cf_idx = self.cmb_ca_freq.findData(self.settings.ca_frequency)
        if cf_idx >= 0:
            self.cmb_ca_freq.setCurrentIndex(cf_idx)
        self.cmb_ca_freq.currentIndexChanged.connect(self._on_engine_settings_changed)

        eng_row1 = QHBoxLayout()
        eng_row1.addWidget(self.chk_enable_pa)
        eng_row1.addWidget(self.chk_enable_ca)
        eng_row1.addSpacing(12)
        eng_row1.addWidget(self.chk_ca_db_balance)
        eng_row1.addStretch()
        pl.addLayout(eng_row1)

        eng_row2 = QHBoxLayout()
        eng_row2.addWidget(self.lbl_ca_int)
        eng_row2.addWidget(self.cmb_ca_intensity)
        eng_row2.addStretch()
        pl.addLayout(eng_row2)
        # Keep cmb_ca_freq hidden and auto-synced from the unified Overview period selector
        self.lbl_ca_freq.setVisible(False)
        self.cmb_ca_freq.setVisible(False)

        self.lbl_ca_manual_note = QLabel()
        self.lbl_ca_manual_note.setObjectName("MutedLabel")
        self.lbl_ca_manual_note.setWordWrap(True)
        pl.addWidget(self.lbl_ca_manual_note)

        row_p = QHBoxLayout()
        self.lbl_pkg_sel = QLabel()
        self.cmb_package = QComboBox()
        for code in UNIFIED_PERIOD_ORDER:
            self.cmb_package.addItem(code, code)
        idx = self.cmb_package.findData(self.settings.v2_package)
        if idx >= 0:
            self.cmb_package.setCurrentIndex(idx)
        self.cmb_package.currentIndexChanged.connect(self._on_package_changed)

        self.widget_custom_dates = QWidget()
        cd_lay = QHBoxLayout(self.widget_custom_dates)
        cd_lay.setContentsMargins(0, 0, 0, 0)
        self.lbl_cs = QLabel()
        self.dt_start = QDateEdit(QDate(2028, 7, 1))
        self.dt_start.setCalendarPopup(True)
        self.lbl_ce = QLabel()
        self.dt_end = QDateEdit(QDate(2029, 3, 15))
        self.dt_end.setCalendarPopup(True)
        cd_lay.addWidget(self.lbl_cs)
        cd_lay.addWidget(self.dt_start)
        cd_lay.addWidget(self.lbl_ce)
        cd_lay.addWidget(self.dt_end)
        self.widget_custom_dates.setVisible(self.settings.v2_package == "custom_range")

        self.btn_analyze = QPushButton()
        self.btn_analyze.setObjectName("PrimaryButton")
        self.btn_analyze.setEnabled(False)
        self.btn_analyze.clicked.connect(self.start_analysis)
        self.btn_cancel = QPushButton()
        self.btn_cancel.setObjectName("DangerButton")
        self.btn_cancel.setEnabled(False)
        self.btn_cancel.clicked.connect(self.cancel_analysis)

        row_p.addWidget(self.lbl_pkg_sel)
        row_p.addWidget(self.cmb_package, 2)
        row_p.addWidget(self.widget_custom_dates, 2)
        row_p.addWidget(self.btn_analyze)
        row_p.addWidget(self.btn_cancel)
        pl.addLayout(row_p)

        self.progress_bar = QProgressBar()
        self.progress_bar.setRange(0, 100)
        self.progress_bar.setValue(0)
        pl.addWidget(self.progress_bar)

        meta_row = QGridLayout()
        self.lbl_m_scope = QLabel()
        self.lbl_val_scope = QLabel("-")
        self.lbl_m_cap = QLabel()
        self.lbl_val_cap = QLabel("-")
        self.lbl_m_rel = QLabel()
        self.lbl_val_rel = QLabel("-")
        self.lbl_val_rel.setWordWrap(True)
        meta_row.addWidget(self.lbl_m_scope, 0, 0)
        meta_row.addWidget(self.lbl_val_scope, 0, 1)
        meta_row.addWidget(self.lbl_m_cap, 0, 2)
        meta_row.addWidget(self.lbl_val_cap, 0, 3)
        meta_row.addWidget(self.lbl_m_rel, 1, 0)
        meta_row.addWidget(self.lbl_val_rel, 1, 1, 1, 3)
        pl.addLayout(meta_row)

        self.lbl_progress_msg = QLabel()
        self.lbl_progress_msg.setObjectName("MutedLabel")
        pl.addWidget(self.lbl_progress_msg)
        lay.addWidget(self.grp_pkg)

        # KPI Cards (9 cards in 3x3 or 2x4+1 -> clean 3x3 grid)
        kpi_grid = QGridLayout()
        self._kpi_titles: dict[str, QLabel] = {}
        self.kpi_labels: dict[str, QLabel] = {}
        kpi_keys = [
            "kpi_total", "kpi_eval", "kpi_up",
            "kpi_down", "kpi_unch", "kpi_skip",
            "kpi_world_pa", "kpi_net", "kpi_minmax",
        ]
        for idx, k in enumerate(kpi_keys):
            card, lt, lv = _kpi_card(k)
            self._kpi_titles[k] = lt
            self.kpi_labels[k] = lv
            kpi_grid.addWidget(card, idx // 3, idx % 3)
        lay.addLayout(kpi_grid)

        # Separate Dynamic CA KPI strip (visible when CA is enabled; never mixed with PA KPIs)
        self.grp_ca_kpi = QGroupBox()
        ca_kl = QVBoxLayout(self.grp_ca_kpi)
        ca_grid = QGridLayout()
        self._ca_kpi_titles: dict[str, QLabel] = {}
        self.ca_kpi_labels: dict[str, QLabel] = {}
        for idx, k in enumerate([
            "ca_kpi_eval", "ca_kpi_up", "ca_kpi_down",
            "ca_kpi_unch", "ca_kpi_skip", "ca_kpi_world_ca",
            "ca_kpi_net", "ca_kpi_mean_mm", "ca_kpi_db_bal",
        ]):
            card, lt, lv = _kpi_card(k)
            self._ca_kpi_titles[k] = lt
            self.ca_kpi_labels[k] = lv
            ca_grid.addWidget(card, idx // 3, idx % 3)
        ca_kl.addLayout(ca_grid)
        self.lbl_ca_kpi_meta = QLabel()
        self.lbl_ca_kpi_meta.setObjectName("MutedLabel")
        self.lbl_ca_kpi_meta.setWordWrap(True)
        ca_kl.addWidget(self.lbl_ca_kpi_meta)
        self.grp_ca_kpi.setVisible(self.settings.enable_dynamic_ca)
        lay.addWidget(self.grp_ca_kpi)

        # Chart + Zero Toggle
        ch_row = QHBoxLayout()
        self.chk_show_zero = QCheckBox()
        self.chk_show_zero.setChecked(self.settings.show_zero_in_chart)
        self.chk_show_zero.toggled.connect(self._refresh_charts)
        ch_row.addWidget(self.chk_show_zero)
        ch_row.addStretch()
        lay.addLayout(ch_row)

        self.chart_overview = BarChartWidget("")
        self.chart_overview_ca = BarChartWidget("")
        charts_ov_row = QHBoxLayout()
        charts_ov_row.addWidget(self.chart_overview, 1)
        charts_ov_row.addWidget(self.chart_overview_ca, 1)
        self.chart_overview_ca.setVisible(self.settings.enable_dynamic_ca)
        lay.addLayout(charts_ov_row)

        # 3. Live Apply Group
        self.grp_apply = QGroupBox()
        al = QHBoxLayout(self.grp_apply)
        self.lbl_apply_status = QLabel()
        self.lbl_apply_status.setWordWrap(True)
        self.btn_apply = QPushButton()
        self.btn_apply.setObjectName("ApplyButton")
        self.btn_apply.setEnabled(False)
        self.btn_apply.clicked.connect(self.start_apply_live)
        al.addWidget(self.lbl_apply_status, 3)
        al.addWidget(self.btn_apply, 1)
        lay.addWidget(self.grp_apply)

        scroll.setWidget(root)
        self.tabs.addTab(scroll, "Overview")

    # =========================================================================
    # TAB 2: OYUNCULAR / PLAYERS
    # =========================================================================
    def _build_players_tab(self) -> None:
        root = QWidget()
        lay = QVBoxLayout(root)
        lay.setSpacing(6)

        self.players_filter_panel = PlayersFilterPanel(self.lang, self)
        # Backward-compatible aliases for existing tests & callers
        self.lbl_f_search = self.players_filter_panel.lbl_f_search
        self.ed_search = self.players_filter_panel.ed_search
        self.lbl_f_club = self.players_filter_panel.lbl_f_club
        self.ed_club = self.players_filter_panel.ed_club
        self.lbl_f_pos = self.players_filter_panel.lbl_f_pos
        self.cmb_pos = self.players_filter_panel.cmb_pos
        self.lbl_f_st = self.players_filter_panel.lbl_f_st
        self.cmb_st = self.players_filter_panel.cmb_st
        self.btn_clr_flt = self.players_filter_panel.btn_clr_flt

        self.players_filter_panel.criteriaChanged.connect(self._on_players_criteria_changed)
        self.players_filter_panel.filterStateChanged.connect(self._refresh_players_scope_and_bulk)
        self.players_filter_panel.bulkActionRequested.connect(self._on_bulk_exclusion_requested)
        lay.addWidget(self.players_filter_panel)

        # CA / PA Engine Change Filter & Combined Scope Strip
        ca_flt_row = QHBoxLayout()
        self.lbl_ca_flt = QLabel()
        self.cmb_ca_filter = QComboBox()
        for fk in ("all", "ca_up", "ca_down", "ca_changed", "pa_up", "pa_down", "both_changed", "any_changed"):
            self.cmb_ca_filter.addItem(fk, fk)
        self.cmb_ca_filter.currentIndexChanged.connect(self._on_ca_filter_changed)
        self.lbl_ca_pa_scope = QLabel()
        self.lbl_ca_pa_scope.setObjectName("MutedLabel")
        ca_flt_row.addWidget(self.lbl_ca_flt)
        ca_flt_row.addWidget(self.cmb_ca_filter)
        ca_flt_row.addSpacing(12)
        ca_flt_row.addWidget(self.lbl_ca_pa_scope, 1)
        lay.addLayout(ca_flt_row)

        splitter = QSplitter(Qt.Vertical)
        self.player_model = PlayerTableModel(self.lang)
        self.player_model.exclusionsChanged.connect(self._on_exclusions_changed)
        self.player_model.metadataReadyChanged.connect(self._on_player_metadata_ready_changed)
        self.player_proxy = PlayerFilterProxyModel()
        self.player_proxy.setSourceModel(self.player_model)

        self.tbl_players = QTableView()
        self.tbl_players.setModel(self.player_proxy)
        self.tbl_players.setItemDelegate(_NoFocusDelegate(self.tbl_players))
        self.tbl_players.setEditTriggers(QTableView.NoEditTriggers)
        self.tbl_players.setSortingEnabled(True)
        self.tbl_players.horizontalHeader().setSortIndicator(-1, Qt.AscendingOrder)
        self.tbl_players.setAlternatingRowColors(True)
        self.tbl_players.setShowGrid(False)
        self.tbl_players.setSelectionMode(QTableView.SingleSelection)
        self.tbl_players.setSelectionBehavior(QTableView.SelectRows)
        self.tbl_players.verticalHeader().setVisible(False)
        self.tbl_players.verticalHeader().setDefaultSectionSize(28)
        self.tbl_players.selectionModel().currentRowChanged.connect(self._on_player_selected)
        splitter.addWidget(self.tbl_players)

        self.grp_det = QGroupBox()
        dl = QVBoxLayout(self.grp_det)
        self.lbl_det_name = QLabel("-")
        self.lbl_det_name.setStyleSheet("font-weight: 700; font-size: 14px; color: #EF3340; background: transparent;")
        self.chk_exclude = QCheckBox()
        self.chk_exclude.setEnabled(False)
        self.chk_exclude.toggled.connect(self._on_detail_exclude_toggled)
        self.txt_det_info = QTextEdit()
        self.txt_det_info.setReadOnly(True)
        title = QHBoxLayout()
        title.addWidget(self.lbl_det_name, 1)
        self.btn_insights = QPushButton()
        self.btn_insights.setEnabled(False)
        self.btn_insights.clicked.connect(lambda: self._open_insights(
            self._selected_detail_uid, self.player_model.analysis_generation))
        title.addWidget(self.btn_insights)
        dl.addLayout(title)
        dl.addWidget(self.chk_exclude)
        dl.addWidget(self.txt_det_info)
        splitter.addWidget(self.grp_det)
        splitter.setSizes([540, 210])

        lay.addWidget(splitter, 1)
        self.tabs.addTab(root, "Players")

    # =========================================================================
    # TAB 3: RAPORLAR / REPORTS
    # =========================================================================
    def _build_reports_tab(self) -> None:
        root = QWidget()
        lay = QVBoxLayout(root)

        bar = QHBoxLayout()
        self.lbl_rep_title = QLabel()
        self.lbl_rep_title.setStyleSheet("font-weight: 700; font-size: 15px;")
        self.btn_exp_csv = QPushButton()
        self.btn_exp_csv.setObjectName("PrimaryButton")
        self.btn_exp_csv.setEnabled(False)
        self.btn_exp_csv.clicked.connect(self._export_csv)
        self.btn_exp_json = QPushButton()
        self.btn_exp_json.setEnabled(False)
        self.btn_exp_json.clicked.connect(self._export_json)
        bar.addWidget(self.lbl_rep_title)
        bar.addStretch()
        bar.addWidget(self.btn_exp_csv)
        bar.addWidget(self.btn_exp_json)
        lay.addLayout(bar)

        tables_row = QHBoxLayout()
        self.tbl_mech = self._make_readonly_table(["Mechanism", "Total PA"])
        self.tbl_ages = self._make_readonly_table(["Age", "Eval", "Up/Down", "Net"])
        tables_row.addWidget(self.tbl_mech, 1)
        tables_row.addWidget(self.tbl_ages, 1)
        lay.addLayout(tables_row)

        # Dedicated Dynamic CA Summary section in Reports (separate from PA tables)
        self.grp_rep_ca = QGroupBox()
        rca_lay = QVBoxLayout(self.grp_rep_ca)
        self.lbl_rep_ca_meta = QLabel()
        self.lbl_rep_ca_meta.setWordWrap(True)
        rca_lay.addWidget(self.lbl_rep_ca_meta)
        ca_tbl_row = QHBoxLayout()
        self.tbl_ca_ages = self._make_readonly_table(["Age", "Eval", "Up/Down", "Mean ΔCA"])
        self.tbl_ca_ages.setMinimumHeight(180)
        self.tbl_ca_elite = self._make_readonly_table(["Elite", "Eval", "Up/Down", "Mean ΔCA", "Min/Max"])
        self.tbl_ca_elite.setMinimumHeight(180)
        ca_tbl_row.addWidget(self.tbl_ca_ages, 1)
        ca_tbl_row.addWidget(self.tbl_ca_elite, 1)
        rca_lay.addLayout(ca_tbl_row)
        self.grp_rep_ca.setVisible(self.settings.enable_dynamic_ca)
        lay.addWidget(self.grp_rep_ca)

        self.chart_reports = BarChartWidget("")
        self.chart_reports_ca = BarChartWidget("")
        rep_ch_row = QHBoxLayout()
        rep_ch_row.addWidget(self.chart_reports, 1)
        rep_ch_row.addWidget(self.chart_reports_ca, 1)
        self.chart_reports_ca.setVisible(self.settings.enable_dynamic_ca)
        lay.addLayout(rep_ch_row)
        self.tabs.addTab(root, "Reports")

    def _build_ca_history_tab(self) -> None:
        self.ca_history_tab = CAHistoryTab(lang=self.lang, parent=self)
        self.ca_history_tab.undoRequested.connect(self._on_undo_requested)
        self.ca_history_tab.refreshRequested.connect(self._refresh_ca_history_tab)
        self.tabs.addTab(self.ca_history_tab, "History && Undo")
        self._refresh_ca_history_tab()

    # =========================================================================
    # TAB 4: AYARLAR / SETTINGS
    # =========================================================================
    def _build_settings_tab(self) -> None:
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        root = QWidget()
        lay = QVBoxLayout(root)

        self.grp_gen_set = QGroupBox()
        fg = QFormLayout(self.grp_gen_set)
        self.cmb_lang = QComboBox()
        for loc in get_available_languages():
            self.cmb_lang.addItem(loc.native_name, loc.code)
        l_idx = self.cmb_lang.findData(self.lang)
        if l_idx >= 0:
            self.cmb_lang.setCurrentIndex(l_idx)
        self.cmb_lang.currentIndexChanged.connect(self._on_lang_changed)
        self.lbl_set_lang = QLabel()
        self.lbl_set_ver_cap = QLabel()
        self.lbl_set_ver_val = QLabel()
        fg.addRow(self.lbl_set_lang, self.cmb_lang)
        fg.addRow(self.lbl_set_ver_cap, self.lbl_set_ver_val)
        lay.addWidget(self.grp_gen_set)

        # Dynamic CA Settings Overview Group (read-only summary + independent manual/auto note)
        self.grp_ca_set = QGroupBox()
        fca = QFormLayout(self.grp_ca_set)
        self.lbl_ca_set_ver_k = QLabel()
        self.lbl_ca_set_ver_v = QLabel("ca_v1.0 (Option C — Vanilla-Aware Hybrid)")
        self.lbl_ca_set_prof_k = QLabel()
        self.lbl_ca_set_prof_v = QLabel()
        self.lbl_ca_set_prof_v.setWordWrap(True)
        self.lbl_ca_set_note = QLabel()
        self.lbl_ca_set_note.setObjectName("MutedLabel")
        self.lbl_ca_set_note.setWordWrap(True)
        fca.addRow(self.lbl_ca_set_ver_k, self.lbl_ca_set_ver_v)
        fca.addRow(self.lbl_ca_set_prof_k, self.lbl_ca_set_prof_v)
        fca.addRow("", self.lbl_ca_set_note)
        lay.addWidget(self.grp_ca_set)

        v2c = FMDEV2Config.from_dict(self.settings.v2_config)
        self.grp_v2_set = QGroupBox()
        fv2 = QFormLayout(self.grp_v2_set)

        def _ds(lo: float, hi: float, step: float, dec: int, val: float) -> QDoubleSpinBox:
            sp = QDoubleSpinBox()
            sp.setRange(lo, hi)
            sp.setSingleStep(step)
            sp.setDecimals(dec)
            sp.setValue(val)
            return sp

        self.sp_ramp = _ds(0.01, 0.20, 0.01, 2, v2c.reconcile_ramp_step)
        self.sp_sub = _ds(0.0, 1.0, 0.05, 2, v2c.substitute_perf_weight)
        self.sp_bt = _ds(0.0, 0.50, 0.05, 2, v2c.breakthrough_max_bonus)
        self.sp_youth = _ds(0.05, 0.80, 0.05, 2, v2c.youth_weight_base)
        self.chk_ambig_dyn = QCheckBox()
        self.chk_ambig_dyn.setChecked(v2c.ambiguous_dynamic_weight_enabled)
        self.sp_ambig_min = _ds(0.05, 0.40, 0.05, 2, v2c.ambiguous_weight_min)
        self.sp_ambig_max = _ds(0.05, 0.50, 0.05, 2, v2c.ambiguous_weight_max)
        self.sp_ambig_step = _ds(1.0, 20.0, 1.0, 1, v2c.ambiguous_credit_step)
        self.sp_ambig_fix = _ds(0.0, 0.50, 0.05, 2, v2c.ambiguous_weight)
        self.sp_act_max = _ds(0.0, 12.0, 0.5, 1, v2c.activity_annual_max_loss)
        self.sp_inj_rel = _ds(0.0, 1.0, 0.05, 2, v2c.injury_relief_max)
        self.sp_age_18_20 = _ds(0.0, 1.5, 0.05, 2, v2c.activity_age_18_20)
        self.sp_age_21_23 = _ds(0.0, 1.5, 0.05, 2, v2c.activity_age_21_23)
        self.sp_age_24_30 = _ds(0.0, 1.5, 0.05, 2, v2c.activity_age_24_30)
        self.sp_age_31_33 = _ds(0.0, 1.5, 0.05, 2, v2c.activity_age_31_33)
        self.sp_age_34 = _ds(0.0, 1.5, 0.05, 2, v2c.activity_age_34_plus)

        self._param_labels: dict[str, QLabel] = {}
        param_rows = [
            ("p_ramp", self.sp_ramp), ("p_sub", self.sp_sub), ("p_bt", self.sp_bt),
            ("p_youth", self.sp_youth), ("p_ambig_dyn_lbl", self.chk_ambig_dyn),
            ("p_ambig_min", self.sp_ambig_min), ("p_ambig_max", self.sp_ambig_max),
            ("p_ambig_step", self.sp_ambig_step), ("p_ambig_fix", self.sp_ambig_fix),
            ("p_act_max", self.sp_act_max), ("p_inj_rel", self.sp_inj_rel),
            ("p_age_18_20", self.sp_age_18_20), ("p_age_21_23", self.sp_age_21_23),
            ("p_age_24_30", self.sp_age_24_30), ("p_age_31_33", self.sp_age_31_33),
            ("p_age_34", self.sp_age_34),
        ]
        for pk, widget in param_rows:
            if pk == "p_ambig_dyn_lbl":
                fv2.addRow("", widget)
            else:
                lbl = QLabel()
                self._param_labels[pk] = lbl
                fv2.addRow(lbl, widget)

        btn_row = QHBoxLayout()
        self.btn_save_set = QPushButton()
        self.btn_save_set.setObjectName("PrimaryButton")
        self.btn_save_set.clicked.connect(self._on_save_settings)
        self.btn_reset_set = QPushButton()
        self.btn_reset_set.clicked.connect(self._on_reset_defaults)
        btn_row.addWidget(self.btn_save_set)
        btn_row.addWidget(self.btn_reset_set)
        btn_row.addStretch()
        fv2.addRow("", btn_row)

        lay.addWidget(self.grp_v2_set)
        lay.addStretch()
        scroll.setWidget(root)
        self.tabs.addTab(scroll, "Settings")

    # =========================================================================
    # TAB 5: HAKKINDA / ABOUT
    # =========================================================================
    def _build_about_tab(self) -> None:
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        root = QWidget()
        lay = QVBoxLayout(root)
        lay.setSpacing(12)

        top_card = QFrame()
        top_card.setObjectName("BrandHeader")
        tl = QHBoxLayout(top_card)
        tl.setSpacing(18)

        lbl_big_logo = QLabel()
        lbl_big_logo.setStyleSheet("background: transparent;")
        png_path = _asset_path("assets/alantor_shield_512.png")
        if png_path.is_file():
            lbl_big_logo.setPixmap(QPixmap(str(png_path)).scaled(112, 112, Qt.KeepAspectRatio, Qt.SmoothTransformation))
        tl.addWidget(lbl_big_logo)

        info = QVBoxLayout()
        info.setSpacing(4)
        lbl_n = QLabel(f"{APP_NAME} ({APP_SHORT})")
        lbl_n.setStyleSheet("font-size: 22px; font-weight: 800; color: #F1F1F3; background: transparent;")
        lbl_sl = QLabel(f"{APP_SLOGAN_EN}  •  {APP_SLOGAN_TR}")
        lbl_sl.setStyleSheet("font-size: 13px; font-weight: 600; color: #EF3340; background: transparent;")
        self.lbl_about_ver = QLabel()
        self.lbl_about_ver.setStyleSheet("color: #F1F1F3; font-weight: 600; background: transparent;")
        self.lbl_about_dev = QLabel()
        self.lbl_about_dev.setStyleSheet("color: #94949E; background: transparent;")
        info.addWidget(lbl_n)
        info.addWidget(lbl_sl)
        info.addWidget(self.lbl_about_ver)
        info.addWidget(self.lbl_about_dev)
        tl.addLayout(info)
        tl.addStretch()
        lay.addWidget(top_card)

        self.lbl_about_desc = QLabel()
        self.lbl_about_desc.setWordWrap(True)
        lay.addWidget(self.lbl_about_desc)

        self.lbl_about_disc = QLabel()
        self.lbl_about_disc.setWordWrap(True)
        self.lbl_about_disc.setStyleSheet("color: #94949E; padding: 8px; background: #1C1C20; border: 1px solid #333338; border-radius: 6px;")
        lay.addWidget(self.lbl_about_disc)

        self.grp_lic = QGroupBox()
        ll = QVBoxLayout(self.grp_lic)
        self.lbl_about_src = QLabel()
        self.lbl_about_src.setWordWrap(True)
        self.lbl_about_src.setStyleSheet("color: #94949E; background: transparent;")
        ll.addWidget(self.lbl_about_src)

        self.txt_licenses = QTextEdit()
        self.txt_licenses.setReadOnly(True)
        self.txt_licenses.setMinimumHeight(260)
        parts: list[str] = []
        for fn in ("CREDITS.md", "THIRD_PARTY_NOTICES.md"):
            p = _asset_path(fn)
            if p.is_file():
                parts.append(p.read_text(encoding="utf-8", errors="replace"))
        self.txt_licenses.setMarkdown("\n\n---\n\n".join(parts) if parts else "GNU GPL v3.0 — See LICENSE & THIRD_PARTY_NOTICES.md.")
        ll.addWidget(self.txt_licenses)
        lay.addWidget(self.grp_lic)

        lay.addStretch()
        scroll.setWidget(root)
        self.tabs.addTab(scroll, "About")

    # =========================================================================
    # TAB 6: GLOBAL ANALİZ / GLOBAL ANALYSIS (FMAE-010.3)
    # =========================================================================
    def _build_global_analysis_tab(self) -> None:
        self.global_analysis_tab = GlobalAnalysisTab(self.lang, self)
        self.global_analysis_tab.drillDownRequested.connect(self._on_global_drill_down)
        self.tabs.addTab(self.global_analysis_tab, "Global Analysis")

    # =========================================================================
    # TAB 7: OYUNCU KEŞFİ / PLAYER DISCOVERY (FMAE-016.3)
    # =========================================================================
    def _build_player_discovery_tab(self) -> None:
        self.player_discovery_tab = PlayerDiscoveryTab(self.lang, self)
        self.player_discovery_tab.insightsRequested.connect(self._open_insights)
        self.player_discovery_tab.openInPlayersRequested.connect(self._on_discovery_open_in_players)
        self.tabs.addTab(self.player_discovery_tab, "Player Discovery")

    # =========================================================================
    # Language Application (Instant TR / EN switching without affecting algorithm)
    # =========================================================================
    def _on_lang_changed(self) -> None:
        new_lang = resolve_language_code(self.cmb_lang.currentData()) or detect_system_language()
        if new_lang == self.lang:
            return
        self.settings.language = new_lang
        try:
            self.settings.save()
        except Exception:
            pass
        self.apply_language(new_lang)

    def _on_quick_lang_changed(self) -> None:
        new_lang = resolve_language_code(self.cmb_quick_lang.currentData()) or detect_system_language()
        if new_lang == self.lang:
            return
        self.settings.language = new_lang
        try:
            self.settings.save()
        except Exception:
            pass
        self.apply_language(new_lang)

    def _sync_language_selectors(self) -> None:
        for cmb_name in ("cmb_quick_lang", "cmb_lang"):
            cmb = getattr(self, cmb_name, None)
            if cmb is None:
                continue
            cmb.blockSignals(True)
            idx = cmb.findData(self.lang)
            if idx >= 0:
                cmb.setCurrentIndex(idx)
            cmb.blockSignals(False)

    def apply_language(self, lang: str) -> None:
        self.lang = resolve_language_code(lang) or detect_system_language()
        self._sync_language_selectors()
        t = lambda k, **kw: tr(self.lang, k, **kw)

        self.setWindowTitle(t("window_title", ver=APP_VERSION))
        self.tabs.setTabText(0, t("tab_overview"))
        self.tabs.setTabText(1, t("tab_players"))
        self.tabs.setTabText(2, t("tab_global_analysis"))
        self.tabs.setTabText(3, t("tab_player_discovery"))
        self.tabs.setTabText(4, t("tab_reports"))
        self.tabs.setTabText(5, t("tab_ca_history").replace("&", "&&"))
        self.tabs.setTabText(6, t("tab_settings"))
        self.tabs.setTabText(7, t("tab_about"))
        self.global_analysis_tab.retranslate(self.lang)
        self.player_discovery_tab.retranslate(self.lang)
        self.ca_history_tab.apply_language(self.lang)

        self.lbl_brand_slogan.setText(f"{t('slogan')}  •  {t('slogan_sub')}")
        self.grp_live.setTitle(t("grp_live_conn"))
        self.lbl_c_status.setText(t("lbl_conn_status"))
        self.lbl_c_ver.setText(t("lbl_fm_ver"))
        self.lbl_c_plat.setText(t("lbl_platform"))
        self.lbl_c_date.setText(t("lbl_game_date"))
        self.lbl_c_pl.setText(t("lbl_players_live"))
        self.btn_refresh.setText(t("btn_refresh_conn"))
        self.btn_save_diag.setText(t("btn_save_diag"))

        self.grp_pkg.setTitle(t("grp_package"))
        self.chk_enable_pa.setText(t("ca_chk_enable_pa"))
        self.chk_enable_ca.setText(t("ca_chk_enable_ca"))
        self.lbl_ca_int.setText(t("ca_lbl_intensity"))
        cur_ci = self.cmb_ca_intensity.currentData() or self.settings.ca_intensity
        self.cmb_ca_intensity.blockSignals(True)
        self.cmb_ca_intensity.clear()
        for ci in CA_INTENSITY_ORDER:
            self.cmb_ca_intensity.addItem(t(f"ca_int_{ci.value}"), ci.value)
        ci_idx = self.cmb_ca_intensity.findData(cur_ci)
        if ci_idx >= 0:
            self.cmb_ca_intensity.setCurrentIndex(ci_idx)
        self.cmb_ca_intensity.blockSignals(False)

        self.chk_ca_db_balance.setText(t("ca_chk_db_balance"))
        self.lbl_ca_freq.setText(t("ca_lbl_frequency"))
        cur_cf = self.cmb_ca_freq.currentData() or self.settings.ca_frequency
        self.cmb_ca_freq.blockSignals(True)
        self.cmb_ca_freq.clear()
        for cf in CA_FREQ_ORDER:
            self.cmb_ca_freq.addItem(t(f"ca_freq_{cf.value}"), cf.value)
        cf_idx = self.cmb_ca_freq.findData(cur_cf)
        if cf_idx >= 0:
            self.cmb_ca_freq.setCurrentIndex(cf_idx)
        self.cmb_ca_freq.blockSignals(False)
        self.lbl_ca_manual_note.setText(t("ca_manual_period_note"))

        self.grp_ca_kpi.setTitle(t("ca_grp_kpi_title"))
        for k, lbl in self._ca_kpi_titles.items():
            lbl.setText(t(k))

        self.lbl_pkg_sel.setText(t("lbl_package"))
        self.lbl_cs.setText(t("lbl_custom_start"))
        self.lbl_ce.setText(t("lbl_custom_end"))
        dfmt = qt_date_format(self.lang)
        self.dt_start.setDisplayFormat(dfmt)
        self.dt_end.setDisplayFormat(dfmt)
        cur_pkg = self.cmb_package.currentData() or self.settings.v2_package
        self.cmb_package.blockSignals(True)
        self.cmb_package.clear()
        self.cmb_package.setToolTip(t("pkg_combo_tooltip"))
        tip_sfx = t("pkg_tip_suffix")
        for idx_p, code in enumerate(UNIFIED_PERIOD_ORDER):
            lbl_p = t(f"pkg_{code}")
            self.cmb_package.addItem(lbl_p, code)
            self.cmb_package.setItemData(idx_p, f"{lbl_p} — {tip_sfx}", Qt.ToolTipRole)
        idx = self.cmb_package.findData(cur_pkg)
        if idx >= 0:
            self.cmb_package.setCurrentIndex(idx)
        self.cmb_package.blockSignals(False)

        self.btn_analyze.setText(t("btn_analyze"))
        self.btn_cancel.setText(t("btn_cancel"))
        self.lbl_m_scope.setText(t("lbl_scope"))
        self.lbl_m_cap.setText(t("lbl_eff_cap"))
        self.lbl_m_rel.setText(t("lbl_reliability"))
        if self.current_bundle is None:
            self.lbl_progress_msg.setText(t("lbl_ready_hint"))
            self.lbl_apply_status.setText(t("lbl_apply_idle"))

        for k, lbl in self._kpi_titles.items():
            lbl.setText(t(k))
        self.chk_show_zero.setText(t("chk_zero_chart"))
        self.chart_overview._empty_text = t("chart_empty")
        self.chart_overview_ca._empty_text = t("chart_empty")
        self.chart_reports._empty_text = t("chart_empty")
        self.chart_reports_ca._empty_text = t("chart_empty")
        self.grp_apply.setTitle(t("grp_apply"))
        self.btn_apply.setText(t("btn_apply"))

        # Players tab CA/PA filter bar
        self.lbl_ca_flt.setText(t("ca_flt_label"))
        cur_cf_m = self.cmb_ca_filter.currentData() or "all"
        self.cmb_ca_filter.blockSignals(True)
        self.cmb_ca_filter.clear()
        for fk in ("all", "ca_up", "ca_down", "ca_changed", "pa_up", "pa_down", "both_changed", "any_changed"):
            self.cmb_ca_filter.addItem(t(f"ca_flt_{fk}"), fk)
        cfi = self.cmb_ca_filter.findData(cur_cf_m)
        if cfi >= 0:
            self.cmb_ca_filter.setCurrentIndex(cfi)
        self.cmb_ca_filter.blockSignals(False)

        # Players tab (preserves active filters, advanced drawer state, exclusions, sort, selection)
        self.players_filter_panel.retranslate(self.lang)
        if self._players_source_spec is not None:
            self.players_filter_panel.set_source_label(self._format_source_label(self._players_source_spec))
        self.grp_det.setTitle(t("det_title"))
        self._close_insights()
        self.btn_insights.setText(t("ins_title"))
        self.chk_exclude.setText(t("chk_exclude"))
        self.player_model.set_language(self.lang)
        if self._selected_detail_uid is None:
            self.txt_det_info.setPlainText(t("det_hint"))
        else:
            self._render_selected_player_detail()

        # Reports tab
        self.lbl_rep_title.setText(t("rep_title"))
        self.btn_exp_csv.setText(t("btn_export_csv"))
        self.btn_exp_json.setText(t("btn_export_json"))
        self.tbl_mech.setHorizontalHeaderLabels([t("rep_mech_hdr"), t("rep_val_hdr")])
        self.tbl_ages.setHorizontalHeaderLabels([t("rep_age_hdr"), t("rep_cnt_hdr"), t("rep_up_dn_hdr"), t("rep_net_hdr")])
        self.grp_rep_ca.setTitle(t("ca_rep_grp_title").replace("&", "&&"))
        self.tbl_ca_ages.setHorizontalHeaderLabels([t("rep_age_hdr"), t("rep_cnt_hdr"), t("rep_up_dn_hdr"), t("ca_rep_mean_hdr")])
        self.tbl_ca_elite.setHorizontalHeaderLabels([t("ca_rep_elite_hdr"), t("rep_cnt_hdr"), t("rep_up_dn_hdr"), t("ca_rep_mean_hdr"), t("ca_rep_minmax_hdr")])
        self.grp_ca_set.setTitle(t("set_grp_ca_title"))
        self.lbl_ca_set_ver_k.setText(t("set_ca_ver_lbl"))
        self.lbl_ca_set_prof_k.setText(t("set_ca_prof_lbl"))
        self.lbl_ca_set_prof_v.setText(t("set_ca_prof_val"))
        self.lbl_ca_set_note.setText(t("set_ca_indep_note"))
        self._sync_engine_controls_enabled()

        # Settings tab
        self.grp_gen_set.setTitle(t("grp_general_set"))
        self.lbl_set_lang.setText(t("lbl_language"))
        self.lbl_set_ver_cap.setText(t("lbl_version_info"))
        self.lbl_set_ver_val.setText(t("version_info_val", ver=APP_VERSION))
        self.grp_v2_set.setTitle(t("grp_v2_params"))
        self.chk_ambig_dyn.setText(t("p_ambig_dyn"))
        for pk, lbl in self._param_labels.items():
            lbl.setText(t(pk))
        self.btn_save_set.setText(t("btn_save_settings"))
        self.btn_reset_set.setText(t("btn_reset_defaults"))

        # About tab
        self.lbl_about_ver.setText(t("about_ver", ver=APP_VERSION))
        self.lbl_about_dev.setText(t("about_dev"))
        self.lbl_about_desc.setText(t("about_desc"))
        self.lbl_about_disc.setText(t("about_disclaimer"))
        self.grp_lic.setTitle(t("about_licenses_title"))
        self.lbl_about_src.setText(t("about_source_note"))

        # Refresh dynamic views if data loaded
        if self._last_live_status is not None:
            self._render_live_status(self._last_live_status)
        if self.current_bundle is not None:
            self._render_bundle(self.current_bundle)

    # =========================================================================
    # Non-Blocking Live Connection Auto-Connect / Disconnect / Reconnect
    # =========================================================================
    def refresh_live_connection(self) -> None:
        if self._probe_worker and self._probe_worker.isRunning():
            return
        if self._analyze_worker and self._analyze_worker.isRunning():
            return
        if self._apply_worker and self._apply_worker.isRunning():
            return
        self._probe_worker = LiveProbeWorker(backend=self._live_backend_override, parent=self)
        self._probe_worker.probed.connect(self._on_live_probed)
        self._probe_worker.start()

    def _on_live_probed(self, st: LiveSessionStatus) -> None:
        prev = self._last_live_status
        self._last_live_status = st
        self._render_live_status(st)
        self.ca_history_tab.set_live_status(st)

        # Invalidate stale preview if session/connection/date changed!
        if self.current_bundle is not None and self.current_bundle.live_status is not None:
            old_st = self.current_bundle.live_status
            changed = (
                st.status_code != "HAZIR"
                or st.session_token != old_st.session_token
                or st.game_date != old_st.game_date
                or st.pid != old_st.pid
            )
            if changed:
                self.current_bundle = None
                self.current_coord_bundle = None
                self._preview_stale = True
                self.btn_apply.setEnabled(False)
                self.lbl_apply_status.setText(tr(self.lang, "lbl_apply_stale"))
                self._invalidate_global_analytics(stale=True)

    def _render_live_status(self, st: LiveSessionStatus) -> None:
        t = lambda k, **kw: tr(self.lang, k, **kw)
        if st.status_code == "HAZIR" and st.profile is not None:
            if getattr(st.profile, "live_write_verified", False):
                self.lbl_val_status.setText(f"● {t('status_ready')}")
                self.lbl_val_status.setStyleSheet("color: #22C55E; font-weight: 700; background: transparent;")
            elif getattr(st.profile, "live_write_enabled", False):
                self.lbl_val_status.setText(f"● {t('status_ready_rc')}")
                self.lbl_val_status.setStyleSheet("color: #22C55E; font-weight: 700; background: transparent;")
            else:
                self.lbl_val_status.setText(f"● {t('status_ready_readonly_beta')}")
                self.lbl_val_status.setStyleSheet("color: #F59E0B; font-weight: 700; background: transparent;")
                self.btn_apply.setEnabled(False)
            self.lbl_val_ver.setText(st.profile.name)
            self.lbl_val_plat.setText(st.profile.storefront.upper())
            self.lbl_val_date.setText(fmt_date(st.game_date, self.lang))
            self.lbl_val_pl.setText(fmt_int(st.player_count, self.lang))
            if not any(w and w.isRunning() for w in (self._analyze_worker, self._apply_worker, self._undo_worker)):
                self.btn_analyze.setEnabled(self._current_execution_mode() is not None)
        else:
            code_map = {
                "OYUN_BULUNAMADI": "status_waiting",
                "AKTIF_KARIYER_YOK": "status_no_career",
                "DESTEKLENMEYEN_SURUM": "status_unsupported",
                "BAGLANTI_KESILDI": "status_disconnected",
            }
            plat_str = st.profile.storefront.upper() if st.profile else "-"
            ver_str = st.profile.name if st.profile else "-"
            if st.status_code == "DESTEKLENMEYEN_SURUM":
                # Identify real platform & FM version safely (read-only) so the message is informative
                det_plat, det_ver = self._detect_unsupported_platform_version(st)
                if det_plat and det_plat != "UNAVAILABLE":
                    plat_str = det_plat.upper()
                if det_ver and det_ver != "UNAVAILABLE":
                    ver_str = det_ver
                msg = t("status_unsupported_detail", plat=plat_str, ver=ver_str)
            else:
                msg = t(code_map.get(st.status_code, "status_waiting"))
            self.lbl_val_status.setText(f"● {msg}")
            col = "#EF3340" if st.status_code == "DESTEKLENMEYEN_SURUM" else "#F59E0B"
            self.lbl_val_status.setStyleSheet(f"color: {col}; font-weight: 700; background: transparent;")
            self.lbl_val_ver.setText(ver_str)
            self.lbl_val_plat.setText(plat_str)
            self.lbl_val_date.setText(fmt_date(st.game_date, self.lang))
            self.lbl_val_pl.setText(fmt_int(st.player_count, self.lang) if st.player_count else "-")
            self.btn_analyze.setEnabled(False)
            self.btn_apply.setEnabled(False)

    def _detect_unsupported_platform_version(self, st: LiveSessionStatus) -> tuple[str, str]:
        """Read-only platform & FM version lookup for unsupported builds (never forces memory reads)."""
        if st.profile is not None:
            return st.profile.storefront.upper(), st.profile.name
        if st.pid is None or not st.process_name:
            return "UNKNOWN", "UNAVAILABLE"
        try:
            from fmde_diagnostics.collector import Win32ReadOnlyDiagnosticInspector

            insp = Win32ReadOnlyDiagnosticInspector()
            _, plug, plat, _, ed_type, _ = insp.inspect_process_modules(st.pid, st.process_name)
            ver = plug.file_version if plug.file_version != "UNAVAILABLE" else plug.product_version
            if ed_type == "DEMO" and ver != "UNAVAILABLE":
                ver = f"{ver} (DEMO)"
            return plat.upper(), ver
        except Exception:
            return "UNKNOWN", "UNAVAILABLE"

    @staticmethod
    def _default_report_dir() -> Path:
        desk = QStandardPaths.writableLocation(QStandardPaths.DesktopLocation)
        if desk and Path(desk).is_dir():
            return Path(desk)
        fallback = Path.home() / "Desktop"
        return fallback if fallback.is_dir() else Path.cwd()

    def save_compatibility_report(self, target_dir: Path | str | None = None) -> tuple[Path, Path] | None:
        """Integrated strictly read-only compatibility diagnostics export (JSON + TXT)."""
        from PySide6.QtWidgets import QApplication
        from fmde_diagnostics.collector import run_diagnostics

        interactive = not isinstance(target_dir, (str, Path))
        t = lambda k, **kw: tr(self.lang, k, **kw)

        if interactive:
            chosen = QFileDialog.getExistingDirectory(
                self,
                t("dlg_diag_dir"),
                str(self._default_report_dir()),
            )
            if not chosen:
                return None
            out_dir = Path(chosen)
        else:
            out_dir = Path(target_dir)

        self.btn_save_diag.setEnabled(False)
        self.btn_save_diag.setText(t("btn_save_diag_busy"))
        QApplication.setOverrideCursor(Qt.WaitCursor)
        QApplication.processEvents()
        try:
            telem = self.current_bundle.telemetry if self.current_bundle is not None else None
            rep = run_diagnostics(analysis_telemetry=telem)
            json_txt = rep.to_json_str()
            plain_txt = rep.to_text_str()
            out_dir.mkdir(parents=True, exist_ok=True)
            jp = out_dir / "FMAE_Diagnostic_Report.json"
            tp = out_dir / "FMAE_Diagnostic_Report.txt"
            jp.write_text(json_txt, encoding="utf-8")
            tp.write_text(plain_txt, encoding="utf-8")
        except Exception as exc:
            QApplication.restoreOverrideCursor()
            self.btn_save_diag.setEnabled(True)
            self.btn_save_diag.setText(t("btn_save_diag"))
            if interactive:
                self._show_message_box(
                    QMessageBox.Critical,
                    t("dlg_diag_err_title"),
                    t("dlg_diag_err_body", err=f"{type(exc).__name__}: {exc}"),
                )
            else:
                raise
            return None
        finally:
            if QApplication.overrideCursor() is not None:
                QApplication.restoreOverrideCursor()
            self.btn_save_diag.setEnabled(True)
            self.btn_save_diag.setText(t("btn_save_diag"))

        if interactive:
            box = QMessageBox(self)
            box.setIcon(QMessageBox.Information)
            box.setWindowTitle(t("dlg_diag_saved_title"))
            box.setText(t("dlg_diag_saved_body", json_path=str(jp), txt_path=str(tp)))
            btn_open = box.addButton(t("btn_open_folder"), QMessageBox.ActionRole)
            btn_copy = box.addButton(t("btn_copy_report"), QMessageBox.ActionRole)
            box.addButton(t("btn_ok"), QMessageBox.AcceptRole)
            box.exec()
            clicked_btn = box.clickedButton()
            if clicked_btn == btn_open:
                import os

                try:
                    os.startfile(str(out_dir))
                except Exception:
                    pass
            elif clicked_btn == btn_copy:
                QApplication.clipboard().setText(plain_txt)
                self._show_message_box(QMessageBox.Information, t("dlg_diag_saved_title"), t("dlg_diag_copied"))
        return jp, tp

    # =========================================================================
    # Engine Mode, Dynamic CA Controls & Coordinated Preview / Apply / Undo
    # =========================================================================
    def _selected_unified_period(self) -> tuple[str, DevelopmentPackage, CAFrequency | None]:
        code = self.cmb_package.currentData() or self.settings.v2_package or "full_season"
        pa_pkg, ca_freq = UNIFIED_PERIOD_MAP.get(code, (DevelopmentPackage.FULL_SEASON, CAFrequency.SEASON_END))
        return code, pa_pkg, ca_freq

    def _current_execution_mode(self) -> ExecutionMode | None:
        _code, _pa_pkg, ca_freq = self._selected_unified_period()
        pa_on = self.chk_enable_pa.isChecked()
        ca_on = self.chk_enable_ca.isChecked() and (ca_freq is not None)
        if pa_on and ca_on:
            return ExecutionMode.CA_AND_PA
        if pa_on:
            return ExecutionMode.PA_ONLY
        if ca_on:
            return ExecutionMode.CA_ONLY
        return None

    def _current_ca_config(self) -> CAConfig:
        _code, _pa_pkg, ca_freq = self._selected_unified_period()
        eff_freq = ca_freq or CAFrequency(self.cmb_ca_freq.currentData() or "season_end")
        return CAConfig(
            intensity=CAIntensity(self.cmb_ca_intensity.currentData() or "balanced"),
            frequency=eff_freq,
            db_balance_enabled=self.chk_ca_db_balance.isChecked(),
        )

    def _current_settings_fingerprint(self) -> str:
        return make_settings_fingerprint(
            enable_pa=self.chk_enable_pa.isChecked(),
            enable_ca=self.chk_enable_ca.isChecked(),
            pa_package=self.cmb_package.currentData() or self.settings.v2_package,
            ca_intensity=self.cmb_ca_intensity.currentData() or self.settings.ca_intensity,
            ca_db_balance=self.chk_ca_db_balance.isChecked(),
            ca_frequency=self.cmb_ca_freq.currentData() or self.settings.ca_frequency,
        )

    def _sync_engine_controls_enabled(self) -> None:
        code, _pa_pkg, ca_freq = self._selected_unified_period()
        ca_supported = ca_freq is not None
        if ca_freq is not None:
            cf_i = self.cmb_ca_freq.findData(ca_freq.value)
            if cf_i >= 0 and self.cmb_ca_freq.currentIndex() != cf_i:
                self.cmb_ca_freq.blockSignals(True)
                self.cmb_ca_freq.setCurrentIndex(cf_i)
                self.cmb_ca_freq.blockSignals(False)
                self.settings.ca_frequency = ca_freq.value

        pa_on = self.chk_enable_pa.isChecked()
        ca_checked = self.chk_enable_ca.isChecked()
        ca_on = ca_checked and ca_supported
        self.cmb_package.setEnabled(pa_on or ca_checked)
        self.widget_custom_dates.setVisible(pa_on and code == "custom_range")
        self.cmb_ca_intensity.setEnabled(ca_on)
        self.chk_ca_db_balance.setEnabled(ca_on)
        self.cmb_ca_freq.setEnabled(ca_on)
        self.grp_ca_kpi.setVisible(ca_on)
        self.grp_rep_ca.setVisible(ca_on)

        if not ca_supported:
            self.lbl_ca_manual_note.setText(tr(self.lang, "ca_period_unsupported_note"))
            self.lbl_ca_manual_note.setStyleSheet("color: #F59E0B; font-size: 11px;")
        else:
            self.lbl_ca_manual_note.setText(tr(self.lang, "ca_manual_note"))
            self.lbl_ca_manual_note.setStyleSheet("")

        mode = self._current_execution_mode()
        busy = any(w and w.isRunning() for w in (self._analyze_worker, self._apply_worker, self._undo_worker))
        live_ready = bool(self._last_live_status and self._last_live_status.status_code == "HAZIR")
        if mode is None:
            self.btn_analyze.setEnabled(False)
            self.btn_apply.setEnabled(False)
            if ca_checked and not ca_supported and not pa_on:
                self.lbl_apply_status.setText(tr(self.lang, "ca_period_unsupported_note"))
            else:
                self.lbl_apply_status.setText(tr(self.lang, "ca_err_both_off"))
        else:
            if not busy:
                self.btn_analyze.setEnabled(live_ready)
            if self.current_coord_bundle is not None:
                if self._current_settings_fingerprint() != self.current_coord_bundle.settings_fingerprint:
                    self._preview_stale = True
                    self.btn_apply.setEnabled(False)
                    self.lbl_apply_status.setText(tr(self.lang, "ca_lbl_apply_stale_settings"))
                elif not self._preview_stale:
                    self._refresh_apply_controls()

    def _on_engine_settings_changed(self) -> None:
        self.settings.enable_dynamic_pa = self.chk_enable_pa.isChecked()
        self.settings.enable_dynamic_ca = self.chk_enable_ca.isChecked()
        self.settings.ca_intensity = self.cmb_ca_intensity.currentData() or "balanced"
        self.settings.ca_db_balance = self.chk_ca_db_balance.isChecked()
        self.settings.ca_frequency = self.cmb_ca_freq.currentData() or "season_end"
        self._sync_engine_controls_enabled()

    def _update_player_table_column_visibility(self, mode: ExecutionMode) -> None:
        # Columns: 7..10=PA season/apps/mins/rat, 12..16=CA prop/delta/mins/rat/status,
        # 18..20=PA prop/delta/status, 21..28=PA mechanisms
        show_ca = mode in (ExecutionMode.CA_ONLY, ExecutionMode.CA_AND_PA)
        show_pa = mode in (ExecutionMode.PA_ONLY, ExecutionMode.CA_AND_PA)
        for c in range(7, 11):
            self.tbl_players.setColumnHidden(c, not show_pa)
        for c in range(12, 17):
            self.tbl_players.setColumnHidden(c, not show_ca)
        for c in range(18, 29):
            self.tbl_players.setColumnHidden(c, not show_pa)
        # Ensure readable Name & Club column widths
        self.tbl_players.setColumnWidth(1, max(175, self.tbl_players.columnWidth(1)))
        self.tbl_players.setColumnWidth(5, max(150, self.tbl_players.columnWidth(5)))

    def _on_ca_filter_changed(self) -> None:
        m = self.cmb_ca_filter.currentData() or "all"
        self.player_proxy.set_ca_filter_mode(m)
        self._refresh_ca_pa_scope_strip()

    def _refresh_ca_pa_scope_strip(self) -> None:
        if self.current_bundle is None:
            self.lbl_ca_pa_scope.setText("")
            return
        sc = self.player_proxy.ca_pa_scope_counts()
        txt = tr(
            self.lang,
            "ca_pa_scope_fmt",
            matched=fmt_int(sc["matched"], self.lang),
            ca_chg=fmt_int(sc["ca_chg"], self.lang),
            pa_chg=fmt_int(sc["pa_chg"], self.lang),
            distinct=fmt_int(sc["distinct_chg"], self.lang),
            incl=fmt_int(sc["included_distinct"], self.lang),
            excl=fmt_int(sc["excluded"], self.lang),
        )
        self.lbl_ca_pa_scope.setText(txt)
        # Unify top scope label when CA is active so 1.146 (PA-only) vs 4.864 (CA+PA) never contradict!
        if self.current_coord_bundle is not None and self.current_coord_bundle.mode in (ExecutionMode.CA_ONLY, ExecutionMode.CA_AND_PA):
            if hasattr(self.players_filter_panel, "lbl_scope_summary"):
                self.players_filter_panel.lbl_scope_summary.setText(txt)

    def _on_package_changed(self) -> None:
        code = self.cmb_package.currentData() or "full_season"
        self.settings.v2_package = code
        self._sync_engine_controls_enabled()

    def start_analysis(self) -> None:
        if any(w and w.isRunning() for w in (self._analyze_worker, self._apply_worker, self._undo_worker)):
            return
        mode = self._current_execution_mode()
        if mode is None:
            self.lbl_apply_status.setText(tr(self.lang, "ca_err_both_off"))
            return
        # Invalidate any open/pending bulk preview from the previous analysis immediately
        self._analysis_generation += 1
        self._invalidate_insights()
        self._preview_stale = False
        self.btn_analyze.setEnabled(False)
        self.btn_apply.setEnabled(False)
        self.btn_cancel.setEnabled(True)
        self.progress_bar.setValue(10)
        self.lbl_progress_msg.setText(tr(self.lang, "prog_starting"))

        code, pa_pkg, _ca_freq = self._selected_unified_period()
        pkg_code = pa_pkg.value
        c_start = c_end = None
        if code == "custom_range":
            qs, qe = self.dt_start.date(), self.dt_end.date()
            c_start = date(qs.year(), qs.month(), qs.day())
            c_end = date(qe.year(), qe.month(), qe.day())

        from fmde.live_provider import LiveGameDataProvider

        prov = LiveGameDataProvider(backend=self._live_backend_override, verify_rtti=(self._live_backend_override is None))
        self._analyze_worker = FMAECoordinatedAnalyzeWorker(
            mode=mode,
            package_code=pkg_code,
            v2_config=FMDEV2Config.from_dict(self.settings.v2_config),
            ca_config=self._current_ca_config(),
            state_store=self.ca_state_store,
            manual_start=c_start,
            custom_end=c_end,
            service=self.service,
            provider=prov,
            parent=self,
        )
        self._analyze_worker.progress.connect(lambda p, _: self.progress_bar.setValue(p))
        self._analyze_worker.finished_ok.connect(self._on_coord_analysis_finished)
        self._analyze_worker.cancelled.connect(self._on_analysis_cancelled)
        self._analyze_worker.failed.connect(self._on_analysis_failed)
        self._analyze_worker.start()

    def _on_coord_analysis_finished(self, coord_bundle: CoordinatedPreviewBundle) -> None:
        self.current_coord_bundle = coord_bundle
        self._preview_stale = False
        self._on_analysis_finished(
            coord_bundle.v2_bundle,
            coord_bundle=coord_bundle,
        )

    def cancel_analysis(self) -> None:
        if self._analyze_worker and self._analyze_worker.isRunning():
            self._analyze_worker.request_cancel()
            self.btn_cancel.setEnabled(False)

    def _on_analysis_cancelled(self, _msg: str) -> None:
        self.btn_analyze.setEnabled(bool(self._last_live_status and self._last_live_status.status_code == "HAZIR"))
        self.btn_cancel.setEnabled(False)
        self.progress_bar.setValue(0)
        self.lbl_progress_msg.setText(tr(self.lang, "prog_cancelled"))

    def _on_analysis_failed(self, err: str) -> None:
        self.btn_analyze.setEnabled(bool(self._last_live_status and self._last_live_status.status_code == "HAZIR"))
        self.btn_cancel.setEnabled(False)
        self.progress_bar.setValue(0)
        msg = translate_engine_error(err, self.lang)
        self.lbl_progress_msg.setText(msg)
        self._show_message_box(QMessageBox.Critical, tr(self.lang, "dlg_err_title"), msg)

    def _on_analysis_finished(
        self,
        bundle: V2PreviewBundle,
        *,
        coord_bundle: CoordinatedPreviewBundle | None = None,
    ) -> None:
        self.current_bundle = bundle
        if coord_bundle is not None:
            self.current_coord_bundle = coord_bundle
        else:
            self.current_coord_bundle = None
        self._preview_stale = False
        self.btn_analyze.setEnabled(self._current_execution_mode() is not None)
        self.btn_cancel.setEnabled(False)
        self.progress_bar.setValue(100)
        self._analysis_generation += 1
        self._invalidate_insights()
        self._players_source_spec = None
        self.players_filter_panel.set_source_label("")
        self._reset_player_detail_panel()
        is_multi = len(bundle.package_result.seasons_evaluated) > 1
        self.players_filter_panel.set_package_multi_season(is_multi)
        mode = coord_bundle.mode if coord_bundle is not None else ExecutionMode.PA_ONLY
        self.player_model.set_evaluations(
            bundle.package_result.evaluations,
            generation=self._analysis_generation,
            coordinated_by_uid=coord_bundle.coordinated_by_save_uid if coord_bundle is not None else None,
            exec_mode_str=mode.value,
        )
        self._update_player_table_column_visibility(mode)
        self._render_bundle(bundle)
        self._render_ca_summary(coord_bundle)
        self._refresh_players_scope_and_bulk()
        # Trigger non-blocking Global Potential Analysis & Player Discovery build on fresh bundle
        self._analytics_debounce_timer.stop()
        self._analytics_rows = None
        self._analytics_is_new_analysis = True
        self.player_discovery_tab.set_loading()
        self._dispatch_global_analytics()

    def _invalidate_global_analytics(self, *, stale: bool = True) -> None:
        self._analysis_generation += 1
        self._invalidate_insights()
        self._analytics_generation += 1
        self._analytics_debounce_timer.stop()
        self._analytics_rows = None
        self._analytics_is_new_analysis = True
        self.global_analysis_tab.clear_analysis(stale=stale)
        self.player_discovery_tab.clear_analysis(stale=stale)

    def _close_insights(self):
        if self._insight_dialog is not None:
            self._insight_dialog.close()

    def _invalidate_insights(self):
        self._close_insights()
        self._insight_index = None
        self._insight_error = False

    def _on_insights_ready(self, generation, index):
        if (generation == self._analysis_generation == index.analysis_generation
                and self.current_bundle is not None):
            self._insight_index = index
            self._insight_error = False

    def _on_insights_failed(self, generation):
        if generation == self._analysis_generation:
            self._insight_error = True

    def _open_insights(self, uid, generation):
        if uid is None:
            return
        index = self._insight_index
        if generation != self._analysis_generation or self.current_bundle is None:
            message = "ins_unavailable"
        elif index is None:
            message = "ins_unavailable" if self._insight_error else "ins_loading"
        else:
            from fmde.analytics import build_player_evolution_insight

            insight = build_player_evolution_insight(
                uid, index=index, analysis_generation=generation,
                excluded_uids={uid} if self.player_model.is_excluded(uid) else set(),
            )
            if insight is not None:
                self._close_insights()
                cb = self.current_coord_bundle
                cr = cb.coordinated_by_save_uid.get(uid) if cb is not None else None
                dialog = PlayerInsightsDialog(
                    insight,
                    index.rows[uid],
                    self.current_bundle.package_result,
                    self.lang,
                    self,
                    coord_result=cr,
                    ca_config=cb.ca_config if cb is not None else None,
                    is_excluded=self.player_model.is_excluded(uid),
                )
                self._insight_dialog = dialog
                dialog.finished.connect(self._insights_closed)
                dialog.open()
                return
            message = "ins_unavailable"
        self._show_message_box(QMessageBox.Information, tr(self.lang, "ins_title"), tr(self.lang, message))

    def _insights_closed(self):
        dialog = self.sender()
        if dialog is self._insight_dialog:
            self._insight_dialog = None
        dialog.deleteLater()

    def _on_exclusions_changed(self) -> None:
        self._close_insights()
        # 1. Keep Player Detail checkbox in sync with table & bulk actions
        if self._selected_detail_uid is not None:
            self.chk_exclude.blockSignals(True)
            self.chk_exclude.setChecked(self.player_model.is_excluded(self._selected_detail_uid))
            self.chk_exclude.blockSignals(False)

        # 2. Re-filter proxy if active criteria depend on exclusion state or Effective PA
        crit = self.player_proxy.criteria()
        if (
            crit.exclusion_filter != EXCLUSION_ALL
            or crit.effective_pa_min is not None
            or crit.effective_pa_max is not None
        ):
            self.player_proxy.invalidateFilter()

        # 3. Refresh Players scope summary & bulk buttons + Overview apply status/button
        self._refresh_players_scope_and_bulk()
        self._refresh_apply_controls()

        # 4. Sync Discovery exclusion & Effective PA display (NEVER recomputes Discovery membership!)
        self.player_discovery_tab.update_exclusions(self.player_model.excluded_uids())

        # 5. Trigger debounced Global Analysis refresh
        if self.current_bundle is None:
            return
        self._analytics_is_new_analysis = False
        self.global_analysis_tab.set_updating(True)
        self._analytics_debounce_timer.start(150)

    def _dispatch_global_analytics(self) -> None:
        bundle = self.current_bundle
        if bundle is None:
            return
        self._analytics_generation += 1
        gen = self._analytics_generation
        compute_disc = (self._analytics_rows is None
                        and self._insight_requested != self._analysis_generation
                        and self.player_model.analysis_generation == self._analysis_generation)
        if compute_disc:
            self._insight_requested = self._analysis_generation
        self.global_analysis_tab.set_updating(True)
        if self._analytics_worker is not None and self._analytics_worker.isRunning():
            self._analytics_stale_workers.append(self._analytics_worker)
        worker = GlobalAnalyticsWorker(
            generation=gen,
            bundle=bundle if self._analytics_rows is None else None,
            prepare_insights=compute_disc,
            rows=self._analytics_rows,
            excluded_uids=self.player_model.excluded_uids(),
            analysis_generation=self._analysis_generation,
            compute_discovery=compute_disc,
            parent=self,
        )
        worker.finished_ok.connect(self._on_global_analytics_finished)
        worker.failed.connect(self._on_global_analytics_failed)
        worker.insights_ready.connect(self._on_insights_ready)
        worker.insights_failed.connect(self._on_insights_failed)
        worker.discovery_ready.connect(self._on_discovery_ready)
        worker.discovery_failed.connect(self._on_discovery_failed)
        worker.finished.connect(lambda w=worker: self._cleanup_analytics_worker(w))
        self._analytics_worker = worker
        worker.start()

    def _cleanup_analytics_worker(self, worker: GlobalAnalyticsWorker) -> None:
        if worker in self._analytics_stale_workers:
            self._analytics_stale_workers.remove(worker)

    def _on_global_analytics_finished(self, gen: int, rows: list, summary) -> None:
        if gen != self._analytics_generation or self.current_bundle is None:
            return
        self._analytics_rows = rows
        first_meta_attach = not self.player_model.metadata_ready
        if first_meta_attach:
            self.player_model.attach_analytics_rows(rows, generation=self._analysis_generation)
        res = self.current_bundle.package_result
        if res.seasons_evaluated:
            span = (
                f"{res.seasons_evaluated[0]}–{res.seasons_evaluated[-1]} ({len(res.seasons_evaluated)})"
                if len(res.seasons_evaluated) > 1
                else f"{res.seasons_evaluated[0]}/{res.seasons_evaluated[0] + 1}"
            )
        else:
            span = "-"
        is_new = self._analytics_is_new_analysis
        self._analytics_is_new_analysis = False
        if is_new or first_meta_attach:
            self.players_filter_panel.populate_metadata_options(rows, is_new_analysis=is_new)
            self._refresh_players_scope_and_bulk()
            self._refresh_apply_controls()
            if self._selected_detail_uid is not None:
                self._render_selected_player_detail()
        self.global_analysis_tab.set_summary(
            summary,
            package_code=res.plan.package.value,
            season_span=span,
            analysis_date=self.current_bundle.game_date,
            is_new_analysis=is_new,
            protective_balance=getattr(res, "protective_balance", None),
            analysis_generation=self._analysis_generation,
        )

    def _on_global_analytics_failed(self, gen: int, _err: str) -> None:
        if gen != self._analytics_generation:
            return
        self.global_analysis_tab.set_updating(False)

    def _on_discovery_ready(self, analysis_gen: int, summary) -> None:
        if analysis_gen != self._analysis_generation or self.current_bundle is None:
            return
        rows = self._analytics_rows if self._analytics_rows is not None else []
        self.player_discovery_tab.set_discovery_result(
            summary,
            rows=rows,
            excluded_uids=self.player_model.excluded_uids(),
            analysis_generation=analysis_gen,
        )

    def _on_discovery_failed(self, analysis_gen: int, err: str) -> None:
        if analysis_gen != self._analysis_generation:
            return
        self.player_discovery_tab.set_error(err)

    def _on_discovery_open_in_players(self, uid: int, analysis_gen: int) -> None:
        if analysis_gen != self._analysis_generation or self.current_bundle is None:
            return
        self.focus_player_uid(uid)

    def _render_bundle(self, bundle: V2PreviewBundle) -> None:
        t = lambda k, **kw: tr(self.lang, k, **kw)
        res = bundle.package_result
        s = res.summary
        plan = res.plan

        if res.seasons_evaluated:
            span = (
                f"{res.seasons_evaluated[0]}–{res.seasons_evaluated[-1]} ({len(res.seasons_evaluated)})"
                if len(res.seasons_evaluated) > 1
                else f"{res.seasons_evaluated[0]}/{res.seasons_evaluated[0] + 1}"
            )
        else:
            span = "-"
        self.lbl_val_scope.setText(f"{t(f'pkg_{plan.package.value}')}  |  {span}")
        self.lbl_val_cap.setText(f"±{plan.package_max_cap} PA")
        rel_lbl = t(f"rel_{plan.reliability.value}")
        self.lbl_val_rel.setText(rel_lbl)

        self.kpi_labels["kpi_total"].setText(fmt_int(s["total_players"], self.lang))
        self.kpi_labels["kpi_eval"].setText(fmt_int(s["evaluated"], self.lang))
        self.kpi_labels["kpi_up"].setText(fmt_int(s["up"], self.lang))
        self.kpi_labels["kpi_down"].setText(fmt_int(s["down"], self.lang))
        self.kpi_labels["kpi_unch"].setText(fmt_int(s["unchanged"], self.lang))
        self.kpi_labels["kpi_skip"].setText(fmt_int(s["skipped"], self.lang))
        self.kpi_labels["kpi_world_pa"].setText(
            f"{fmt_float(s['world_mean_pa_before'], 2, self.lang)} → {fmt_float(s['world_mean_pa_after'], 2, self.lang)}"
        )
        ns = "+" if s["net_pa"] > 0 else ("-" if s["net_pa"] < 0 else "")
        net_str = f"{ns}{fmt_int(abs(s['net_pa']), self.lang)}"
        self.kpi_labels["kpi_net"].setText(net_str)
        self.kpi_labels["kpi_minmax"].setText(f"+{s['max_pos']} / {s['max_neg']} (±{plan.package_max_cap})")

        chg = s["up"] + s["down"]
        self.lbl_progress_msg.setText(
            t("prog_done", gained=fmt_int(s["total_gained"], self.lang), lost=fmt_int(s["total_lost"], self.lang), net=net_str, chg=fmt_int(chg, self.lang))
        )
        self._refresh_apply_controls()
        self._refresh_charts()
        self._populate_reports(res)
        self._render_ca_summary(self.current_coord_bundle)
        self.btn_exp_csv.setEnabled(True)
        self.btn_exp_json.setEnabled(True)

    def _render_ca_summary(self, cb: CoordinatedPreviewBundle | None) -> None:
        t = lambda k, **kw: tr(self.lang, k, **kw)
        if cb is None or cb.mode == ExecutionMode.PA_ONLY or not cb.ca_summary:
            self.grp_ca_kpi.setVisible(self.chk_enable_ca.isChecked())
            self.grp_rep_ca.setVisible(self.chk_enable_ca.isChecked())
            self.chart_overview_ca.setVisible(False)
            self.chart_reports_ca.setVisible(False)
            for lbl in self.ca_kpi_labels.values():
                lbl.setText("-")
            self.lbl_ca_kpi_meta.setText("")
            self.lbl_rep_ca_meta.setText("")
            self.tbl_ca_ages.setRowCount(0)
            self.tbl_ca_elite.setRowCount(0)
            self.global_analysis_tab.set_ca_summary(None)
            self.player_discovery_tab.set_ca_overlay(None)
            self._refresh_ca_pa_scope_strip()
            return

        cs = cb.ca_summary
        self.grp_ca_kpi.setVisible(True)
        self.grp_rep_ca.setVisible(True)
        self.chart_overview_ca.setVisible(True)
        self.chart_reports_ca.setVisible(True)
        mode_lbl = t(f"ca_mode_{cb.mode.value}")
        ca_period_lbl = f"{cb.season_year}/{cb.season_year + 1} ({cb.ca_period_key})"
        self.global_analysis_tab.set_ca_summary(cs, mode_label=mode_lbl, period_label=ca_period_lbl)
        self.player_discovery_tab.set_ca_overlay(cb.coordinated_by_save_uid, period_label=ca_period_lbl)

        # Populate dedicated CA Δ distribution charts on Overview and Reports
        ca_items = []
        for k_str, cnt in (cs.get("freq") or {}).items():
            d = int(k_str)
            if (d == 0 and not self.chk_show_zero.isChecked()) or cnt == 0:
                continue
            col = "#22C55E" if d > 0 else ("#EF3340" if d < 0 else "#64646E")
            ca_items.append((f"{d:+d}" if d != 0 else "0", float(cnt), col))
        ca_ch_title = t("ga_ca_chart_title")
        self.chart_overview_ca.set_data(ca_items, ca_ch_title)
        self.chart_reports_ca.set_data(ca_items, ca_ch_title)
        self._refresh_ca_pa_scope_strip()
        self.ca_kpi_labels["ca_kpi_eval"].setText(fmt_int(cs["evaluated"], self.lang))
        self.ca_kpi_labels["ca_kpi_up"].setText(fmt_int(cs["up"], self.lang))
        self.ca_kpi_labels["ca_kpi_down"].setText(fmt_int(cs["down"], self.lang))
        self.ca_kpi_labels["ca_kpi_unch"].setText(fmt_int(cs["unchanged"], self.lang))
        self.ca_kpi_labels["ca_kpi_skip"].setText(fmt_int(cs["skipped"], self.lang))
        self.ca_kpi_labels["ca_kpi_world_ca"].setText(
            f"{fmt_float(cs.get('world_mean_ca_before', 0.0), 2, self.lang)} → {fmt_float(cs.get('world_mean_ca_after', 0.0), 2, self.lang)}"
        )
        net_ca = int(cs.get("net_ca", 0))
        self.ca_kpi_labels["ca_kpi_net"].setText(
            f"{net_ca:+d} (+{fmt_int(cs.get('total_gained', 0), self.lang)} / -{fmt_int(cs.get('total_lost', 0), self.lang)})"
        )
        mean_s = fmt_float(cs["mean_delta"], 3, self.lang)
        self.ca_kpi_labels["ca_kpi_mean_mm"].setText(f"{mean_s}  ({cs['max_gain']:+d} / {cs['max_loss']:+d})")
        db_short = (
            f"{t('lbl_on')} ({fmt_float(cs['db_balance_scale_pos'], 3, self.lang)})"
            if cs["db_balance_enabled"]
            else t("lbl_off")
        )
        self.ca_kpi_labels["ca_kpi_db_bal"].setText(db_short)

        db_txt = (
            t("ca_db_bal_on_fmt", pos=fmt_float(cs["db_balance_scale_pos"], 3, self.lang), pre=fmt_float(cs["pre_balance_mean"], 3, self.lang), post=fmt_float(cs["post_balance_mean"], 3, self.lang))
            if cs["db_balance_enabled"]
            else t("ca_db_bal_off_fmt")
        )
        meta = t(
            "ca_kpi_meta_fmt",
            mode=t(f"ca_mode_{cb.mode.value}"),
            pa_cap=fmt_int(cs["pa_ceiling_capped"], self.lang),
            coord_cap=fmt_int(cs["coord_capped"], self.lang),
            db_txt=db_txt,
        )
        self.lbl_ca_kpi_meta.setText(meta)
        self.lbl_rep_ca_meta.setText(
            f"{t('ca_kpi_eval')}: {fmt_int(cs['evaluated'], self.lang)} | "
            f"+{fmt_int(cs['up'], self.lang)} / -{fmt_int(cs['down'], self.lang)} / ={fmt_int(cs['unchanged'], self.lang)} | "
            f"{t('ca_kpi_skip')}: {fmt_int(cs['skipped'], self.lang)} | "
            f"{meta}"
        )

        age_rows = [
            [r["group"], fmt_int(r["n"], self.lang), f"{r['up']} / {r['down']}", fmt_float(r["mean"], 3, self.lang)]
            for r in cs.get("by_age", [])
        ]
        self._fill_table(self.tbl_ca_ages, age_rows)
        elite_rows = [
            [r["group"], fmt_int(r["n"], self.lang), f"{r['up']} / {r['down']}", fmt_float(r["mean"], 3, self.lang), f"{r['min']:+d} / {r['max']:+d}"]
            for r in cs.get("by_elite", [])
        ]
        self._fill_table(self.tbl_ca_elite, elite_rows)

    def _effective_apply_counts(self) -> tuple[int, int]:
        """Return `(included_eligible_count, excluded_count)` for the active bundle."""
        bundle = self.current_bundle
        if bundle is None:
            return 0, 0
        excluded = self.player_model.excluded_uids()
        included = 0
        for ev in bundle.package_result.evaluations:
            if ev.uid in excluded:
                continue
            if self.player_model.is_writer_eligible_uid(ev.uid):
                included += 1
        return included, len(excluded)

    def _refresh_apply_controls(self) -> None:
        """Sync Overview Apply status & button with real writer-eligible included targets."""
        bundle = self.current_bundle
        if bundle is None:
            return
        t = lambda k, **kw: tr(self.lang, k, **kw)
        if self._preview_stale:
            self.btn_apply.setEnabled(False)
            self.lbl_apply_status.setText(t("ca_lbl_apply_stale_settings"))
            return
        res = bundle.package_result
        plan = res.plan
        rel_lbl = t(f"rel_{plan.reliability.value}")
        included, excl_cnt = self._effective_apply_counts()

        cb = self.current_coord_bundle
        is_ca_only = cb is not None and cb.mode == ExecutionMode.CA_ONLY
        live_ok = bool(self._last_live_status and self._last_live_status.status_code == "HAZIR")
        write_enabled = bool(
            live_ok
            and self._last_live_status.profile is not None
            and getattr(self._last_live_status.profile, "live_write_enabled", False)
        )
        busy = any(w and w.isRunning() for w in (self._analyze_worker, self._apply_worker, self._undo_worker))
        can_apply = (not busy) and included > 0 and (is_ca_only or not plan.blocked_by_default) and write_enabled
        self.btn_apply.setEnabled(can_apply)

        # Dynamic Apply group title & button label based on active engines
        mode_now = self._current_execution_mode()
        if mode_now == ExecutionMode.CA_ONLY:
            self.grp_apply.setTitle(t("grp_apply_ca"))
            self.btn_apply.setText(t("btn_apply_ca"))
        elif mode_now == ExecutionMode.CA_AND_PA:
            self.grp_apply.setTitle(t("grp_apply_capa"))
            self.btn_apply.setText(t("btn_apply_capa"))
        else:
            self.grp_apply.setTitle(t("grp_apply"))
            self.btn_apply.setText(t("btn_apply"))

        if live_ok and not write_enabled and self._last_live_status.profile is not None:
            self.lbl_apply_status.setText(
                t("lbl_apply_readonly_beta", prof=self._last_live_status.profile.name, chg=fmt_int(included, self.lang))
            )
        elif included == 0 and excl_cnt > 0:
            self.lbl_apply_status.setText(
                t("lbl_apply_all_excluded", excl=fmt_int(excl_cnt, self.lang))
            )
        elif cb is not None and cb.mode in (ExecutionMode.CA_ONLY, ExecutionMode.CA_AND_PA):
            mode_lbl = t(f"ca_mode_{cb.mode.value}")
            self.lbl_apply_status.setText(
                t("ca_lbl_apply_ready", mode=mode_lbl, chg=fmt_int(included, self.lang), excl=fmt_int(excl_cnt, self.lang))
            )
        elif excl_cnt > 0:
            self.lbl_apply_status.setText(
                t(
                    "lbl_apply_ready_excl",
                    chg=fmt_int(included, self.lang),
                    excl=fmt_int(excl_cnt, self.lang),
                    cap=plan.package_max_cap,
                    rel=rel_lbl,
                )
            )
        else:
            self.lbl_apply_status.setText(
                t("lbl_apply_ready", chg=fmt_int(included, self.lang), cap=plan.package_max_cap, rel=rel_lbl)
            )

    def _refresh_charts(self) -> None:
        self.settings.show_zero_in_chart = self.chk_show_zero.isChecked()
        if self.current_bundle is None:
            self.chart_overview.set_data([], tr(self.lang, "chart_title", cap=12))
            self.chart_reports.set_data([], tr(self.lang, "chart_title", cap=12))
            return
        res = self.current_bundle.package_result
        s = res.summary
        cap = res.plan.package_max_cap
        show_zero = self.chk_show_zero.isChecked()
        items = []
        for k_str, cnt in s["freq"].items():
            d = int(k_str)
            if (d == 0 and not show_zero) or cnt == 0:
                continue
            col = "#22C55E" if d > 0 else ("#EF3340" if d < 0 else "#64646E")
            items.append((f"{d:+d}" if d != 0 else "0", float(cnt), col))
        title = tr(self.lang, "chart_title", cap=cap)
        self.chart_overview.set_data(items, title)
        self.chart_reports.set_data(items, title)

    def _populate_reports(self, res) -> None:
        m = res.summary["mechanism_totals"]
        t = lambda k: tr(self.lang, k)
        mech_rows = [
            (t("mech_pro"), f"{m['pro_net']:+d}"),
            (t("mech_bt"), f"+{m['breakthrough_total']}"),
            (t("mech_sub"), f"{m.get('sub_net', 0):+d}"),
            (t("mech_youth"), f"{m['youth_net'] + m['reserve_net'] + m['ambiguous_net']:+d}"),
            (t("mech_act"), f"{m['activity_total']:+d}"),
            (t("mech_inj_rel"), f"+{fmt_float(m.get('injury_relief_total', 0.0), 2, self.lang)}"),
            (t("mech_rs"), f"{m['roll_season_total']:+d}"),
        ]
        self._fill_table(self.tbl_mech, mech_rows)

        ev = [e for e in res.evaluations if e.status != "skipped"]
        age_rows = []
        for grp in ("<18", "18–20", "21–24", "25–30", "31–33", "34+"):
            sub = [e for e in ev if _age_bucket(e.age) == grp]
            up = sum(1 for e in sub if e.final_delta_pa > 0)
            dn = sum(1 for e in sub if e.final_delta_pa < 0)
            net = sum(e.final_delta_pa for e in sub)
            age_rows.append([grp, fmt_int(len(sub), self.lang), f"{up} / {dn}", f"{net:+d}"])
        self._fill_table(self.tbl_ages, age_rows)

    def start_apply_live(self) -> None:
        if any(w and w.isRunning() for w in (self._apply_worker, self._undo_worker, self._analyze_worker)):
            return
        bundle = self.current_bundle
        if bundle is None or self._preview_stale:
            return
        excluded = self.player_model.excluded_uids()
        cb = self.current_coord_bundle

        # Coordinated CA_ONLY or CA_AND_PA live apply via SafeLiveCAWriter
        if cb is not None and cb.mode in (ExecutionMode.CA_ONLY, ExecutionMode.CA_AND_PA):
            targets = build_write_targets_from_bundle(cb, excluded)
            if not targets:
                return
            ca_chg = sum(1 for tg in targets if tg.target_ca != tg.expected_old_ca)
            pa_chg = sum(1 for tg in targets if tg.target_pa != tg.expected_old_pa)
            body = tr(
                self.lang,
                "ca_dlg_confirm_body",
                mode=tr(self.lang, f"ca_mode_{cb.mode.value}"),
                total=fmt_int(len(targets), self.lang),
                ca_chg=fmt_int(ca_chg, self.lang),
                pa_chg=fmt_int(pa_chg, self.lang),
                excl=fmt_int(len(excluded), self.lang),
            )
            confirm = self._show_message_box(
                QMessageBox.Question,
                tr(self.lang, "dlg_confirm_title"),
                body,
                buttons=QMessageBox.Yes | QMessageBox.No,
                default_button=QMessageBox.No,
                escape_button=QMessageBox.No,
            )
            if confirm != QMessageBox.Yes or self.current_coord_bundle is not cb or self._preview_stale:
                return

            self.btn_apply.setEnabled(False)
            self.btn_analyze.setEnabled(False)
            self.ca_history_tab.set_busy(True)
            self.progress_bar.setValue(25)
            self._apply_worker = FMAECoordinatedApplyWorker(
                bundle=cb,
                excluded_uids=excluded,
                state_store=self.ca_state_store,
                journal=self.ca_journal,
                adapter=self._ca_writer_adapter_override,
                user_confirmed=True,
                parent=self,
            )
            self._apply_worker.progress.connect(lambda p, _: self.progress_bar.setValue(p))
            self._apply_worker.finished_ok.connect(self._on_ca_apply_finished)
            self._apply_worker.failed.connect(self._on_apply_failed)
            self._apply_worker.start()
            return

        # Existing PA-ONLY safe apply flow (100% preserved)
        targets = [e for e in bundle.package_result.evaluations if e.final_delta_pa != 0 and e.uid not in excluded]
        if not targets:
            return
        gained = sum(e.final_delta_pa for e in targets if e.final_delta_pa > 0)
        lost = sum(abs(e.final_delta_pa) for e in targets if e.final_delta_pa < 0)
        net = gained - lost
        ns = "+" if net > 0 else ("-" if net < 0 else "")
        body = tr(
            self.lang,
            "dlg_confirm_body",
            pkg=tr(self.lang, f"pkg_{bundle.package_result.plan.package.value}"),
            chg=fmt_int(len(targets), self.lang),
            excl=fmt_int(len(excluded), self.lang),
            gained=fmt_int(gained, self.lang),
            lost=fmt_int(lost, self.lang),
            net=f"{ns}{fmt_int(abs(net), self.lang)}",
        )
        if (
            bundle.live_status is not None
            and bundle.live_status.profile is not None
            and not getattr(bundle.live_status.profile, "live_write_verified", False)
        ):
            body += "\n\n" + tr(
                self.lang,
                "dlg_confirm_backup_warn",
                plat=bundle.live_status.profile.storefront.upper(),
            )
        confirm = self._show_message_box(
            QMessageBox.Question,
            tr(self.lang, "dlg_confirm_title"),
            body,
            buttons=QMessageBox.Yes | QMessageBox.No,
            default_button=QMessageBox.No,
            escape_button=QMessageBox.No,
        )
        if confirm != QMessageBox.Yes or self.current_bundle is not bundle:
            return

        self.btn_apply.setEnabled(False)
        self.btn_analyze.setEnabled(False)
        self.ca_history_tab.set_busy(True)
        self.progress_bar.setValue(25)
        self._apply_worker = FMAELiveApplyWorker(
            bundle=bundle,
            service=self.service,
            excluded_uids=excluded,
            user_confirmed=True,
            parent=self,
        )
        self._apply_worker.progress.connect(lambda p, _: self.progress_bar.setValue(p))
        self._apply_worker.finished_ok.connect(self._on_apply_finished)
        self._apply_worker.failed.connect(self._on_apply_failed)
        self._apply_worker.start()

    def _on_ca_apply_finished(self, report) -> None:
        self.ca_history_tab.set_busy(False)
        self._refresh_ca_history_tab()
        self.btn_analyze.setEnabled(self._current_execution_mode() is not None)
        if report.status_code == "APPLIED_VERIFIED":
            self.progress_bar.setValue(100)
            self._preview_stale = True
            self.btn_apply.setEnabled(False)
            msg = tr(
                self.lang,
                "ca_dlg_done_body",
                cnt=fmt_int(report.applied_count, self.lang),
                tx=report.tx_id,
            )
            self.lbl_apply_status.setText(msg.splitlines()[0])
            self._show_message_box(QMessageBox.Information, tr(self.lang, "dlg_done_title"), msg)
        else:
            # NEVER show rollback failure or partial failure as success!
            self.progress_bar.setValue(0)
            msg = tr(
                self.lang,
                "ca_dlg_fail_body",
                code=report.status_code,
                detail=report.message,
                rb=fmt_int(report.rolled_back_count, self.lang),
                fail=fmt_int(report.failed_count, self.lang),
            )
            self.lbl_apply_status.setText(msg.splitlines()[0])
            self._show_message_box(QMessageBox.Critical, tr(self.lang, "dlg_err_title"), msg)

    def _on_apply_finished(self, report) -> None:
        self.ca_history_tab.set_busy(False)
        self.btn_analyze.setEnabled(self._current_execution_mode() is not None)
        self.progress_bar.setValue(100)
        msg = tr(self.lang, "dlg_done_body", cnt=fmt_int(report.applied_count, self.lang))
        self.lbl_apply_status.setText(msg.splitlines()[0])
        self._show_message_box(QMessageBox.Information, tr(self.lang, "dlg_done_title"), msg)

    def _on_apply_failed(self, err: str) -> None:
        self.ca_history_tab.set_busy(False)
        self.progress_bar.setValue(0)
        ready = bool(self._last_live_status and self._last_live_status.status_code == "HAZIR")
        self.btn_analyze.setEnabled(ready and self._current_execution_mode() is not None)
        self.btn_apply.setEnabled(ready and not self._preview_stale and self.current_bundle is not None
                                  and "KISMEN_BASARISIZ" not in err and "BASARISIZ:" not in err)
        msg = translate_engine_error(err, self.lang)
        self.lbl_apply_status.setText(msg)
        self._show_message_box(QMessageBox.Critical, tr(self.lang, "dlg_err_title"), msg)

    def _refresh_ca_history_tab(self) -> None:
        self.ca_history_tab.set_records(self.ca_journal.load_all())
        self.ca_history_tab.set_live_status(self._last_live_status)

    def _on_undo_requested(self, tx_id: str, career_id: str) -> None:
        if any(w and w.isRunning() for w in (self._apply_worker, self._undo_worker, self._analyze_worker)):
            return
        confirm = self._show_message_box(
            QMessageBox.Question,
            tr(self.lang, "ca_undo_confirm_title"),
            tr(self.lang, "ca_undo_confirm_body", tx=tx_id),
            buttons=QMessageBox.Yes | QMessageBox.No,
            default_button=QMessageBox.No,
            escape_button=QMessageBox.No,
        )
        if confirm != QMessageBox.Yes:
            return
        self.ca_history_tab.set_busy(True)
        self.btn_apply.setEnabled(False)
        self.btn_analyze.setEnabled(False)
        self._undo_worker = FMAECAUndoWorker(
            tx_id=tx_id,
            career_id=career_id,
            state_store=self.ca_state_store,
            journal=self.ca_journal,
            adapter=self._ca_writer_adapter_override,
            parent=self,
        )
        self._undo_worker.finished_ok.connect(self._on_undo_finished)
        self._undo_worker.failed.connect(self._on_undo_failed)
        self._undo_worker.start()

    def _on_undo_finished(self, report) -> None:
        self.ca_history_tab.set_busy(False)
        self._refresh_ca_history_tab()
        ready = bool(self._last_live_status and self._last_live_status.status_code == "HAZIR")
        self.btn_analyze.setEnabled(ready and self._current_execution_mode() is not None)
        if report.status_code == "UNDONE":
            self._preview_stale = True
            self.btn_apply.setEnabled(False)
            self._show_message_box(
                QMessageBox.Information,
                tr(self.lang, "ca_undo_done_title"),
                tr(self.lang, "ca_undo_done_body", cnt=fmt_int(report.restored_count, self.lang), tx=report.tx_id),
            )
        else:
            self._show_message_box(
                QMessageBox.Warning,
                tr(self.lang, "ca_undo_fail_title"),
                tr(self.lang, "ca_undo_fail_body", code=report.status_code, detail=report.message),
            )

    def _on_undo_failed(self, err: str) -> None:
        self.ca_history_tab.set_busy(False)
        ready = bool(self._last_live_status and self._last_live_status.status_code == "HAZIR")
        self.btn_analyze.setEnabled(ready and self._current_execution_mode() is not None)
        self._show_message_box(QMessageBox.Critical, tr(self.lang, "dlg_err_title"), err)

    # =========================================================================
    # Players Filtering, Bulk Exclusions & Detail
    # =========================================================================
    def _apply_filters(self) -> None:
        self.players_filter_panel.flush_pending_debounce()

    def _clear_filters(self) -> None:
        self._players_source_spec = None
        self.players_filter_panel.clear_filters()

    def _format_source_label(self, spec: dict) -> str:
        t = lambda k, **kw: tr(self.lang, k, **kw)
        kind = spec.get("kind", "")
        unk = t("ga_unknown")
        if kind == "pa_cur":
            detail = t("src_ga_pa_cur", bucket=spec.get("bucket", ""))
        elif kind == "pa_eff":
            detail = t("src_ga_pa_eff", bucket=spec.get("bucket", ""))
        elif kind == "elite_cur":
            detail = t("src_ga_elite_cur", bucket=spec.get("bucket", ""))
        elif kind == "elite_eff":
            detail = t("src_ga_elite_eff", bucket=spec.get("bucket", ""))
        elif kind == "age":
            lbl = unk if spec.get("is_unknown") else str(spec.get("key", ""))
            detail = t("src_ga_age", label=lbl)
        elif kind == "pos":
            pos_k = str(spec.get("key", "Unknown"))
            pos_map = {"GK": "ga_pos_GK", "DEF": "ga_pos_DEF", "MID": "ga_pos_MID", "ATT": "ga_pos_ATT"}
            lbl = t(pos_map[pos_k]) if pos_k in pos_map else unk
            detail = t("src_ga_pos", label=lbl)
        elif kind in ("nation", "club_nation", "league", "club"):
            lbl = unk if spec.get("is_unknown") else str(spec.get("label", ""))
            detail = t(f"src_ga_{kind}", label=lbl)
        else:
            return str(spec.get("label", ""))
        return t("src_ga_prefix", detail=detail)

    def _on_global_drill_down(
        self,
        criteria: PlayerFilterCriteria,
        source_spec: dict,
        analysis_generation: int,
    ) -> None:
        """Handle Global Analysis -> Players drill-down with strict generation & async safety."""
        if analysis_generation != self._analysis_generation:
            return
        if self.current_bundle is None or self._analytics_debounce_timer.isActive():
            return
        label = self._format_source_label(source_spec)
        self.navigate_to_players(criteria, source_label=label, source_spec=source_spec)

    def navigate_to_players(
        self,
        criteria: PlayerFilterCriteria,
        source_label: str = "",
        *,
        source_spec: dict | None = None,
    ) -> None:
        """Shared navigation hook (Global Analysis, future Player Discovery & Evolution Insights).

        Preserves active analysis bundle and user exclusions; clears previous Players filters
        and applies `criteria` without re-running analysis or algorithm.
        """
        self._players_source_spec = dict(source_spec) if source_spec is not None else None
        self.players_filter_panel.apply_criteria(criteria, source_label=source_label)
        self.tabs.setCurrentIndex(1)

    def focus_player_uid(self, uid: int) -> bool:
        """Shared UID-based player focus hook for cross-tab navigation."""
        src_row = self.player_model.row_for_uid(uid)
        if src_row is None:
            return False
        src_idx = self.player_model.index(src_row, 0)
        proxy_idx = self.player_proxy.mapFromSource(src_idx)
        if not proxy_idx.isValid():
            self._clear_filters()
            proxy_idx = self.player_proxy.mapFromSource(src_idx)
            if not proxy_idx.isValid():
                return False
        self.tabs.setCurrentIndex(1)
        self.tbl_players.selectRow(proxy_idx.row())
        self.tbl_players.scrollTo(proxy_idx)
        self._selected_detail_uid = uid
        self._render_selected_player_detail()
        return True

    def _on_players_criteria_changed(self, criteria: PlayerFilterCriteria) -> None:
        self.player_proxy.set_criteria(criteria)
        self._refresh_players_scope_and_bulk()

    def _on_player_metadata_ready_changed(self, _ready: bool) -> None:
        self._refresh_players_scope_and_bulk()

    def _refresh_players_scope_and_bulk(self) -> None:
        can_eval = self.player_proxy.can_evaluate_criteria()
        blocked = self.players_filter_panel.debounce_pending or bool(self.players_filter_panel.validation_error)
        summary = None
        total_excl = len(self.player_model._excluded_uids)

        if not blocked and can_eval:
            summary = self.player_proxy.filtered_scope_summary()

        self.players_filter_panel.update_scope_and_bulk(
            summary,
            {},
            total_excluded=total_excl,
            metadata_ready=self.player_model.metadata_ready,
            can_evaluate=can_eval,
        )
        if not blocked and can_eval and self.current_coord_bundle is not None and self.current_coord_bundle.mode in (ExecutionMode.CA_ONLY, ExecutionMode.CA_AND_PA):
            self._refresh_ca_pa_scope_strip()

    def _build_bulk_confirm_text(
        self,
        preview: BulkExclusionPreview,
        criteria: PlayerFilterCriteria,
    ) -> tuple[str, str]:
        t = lambda k, **kw: tr(self.lang, k, **kw)
        act_keys = {
            BULK_EXCLUDE_ALL_CHANGES: "act_lbl_excl_all",
            BULK_EXCLUDE_NEGATIVE: "act_lbl_excl_neg",
            BULK_EXCLUDE_POSITIVE: "act_lbl_excl_pos",
            BULK_REMOVE_FILTERED: "act_lbl_remove_flt",
            BULK_CLEAR_ALL: "act_lbl_clear_all",
        }
        action_lbl = t(act_keys[preview.action])
        if preview.action == BULK_CLEAR_ALL:
            scope_lbl = t("dlg_bulk_scope_all_excl")
        elif criteria.is_empty():
            scope_lbl = t("dlg_bulk_scope_unfiltered", matched=fmt_int(preview.matched_count, self.lang))
        else:
            scope_lbl = t("dlg_bulk_scope_filtered", matched=fmt_int(preview.matched_count, self.lang))
        body = t(
            "dlg_bulk_body",
            action=action_lbl,
            scope=scope_lbl,
            affected=fmt_int(preview.newly_affected_count, self.lang),
            before=fmt_int(preview.total_excluded_before, self.lang),
            after=fmt_int(preview.total_excluded_after, self.lang),
        )
        return t("dlg_bulk_title"), body

    def _confirm_bulk_exclusion(
        self,
        preview: BulkExclusionPreview,
        criteria: PlayerFilterCriteria,
    ) -> bool:
        title, body = self._build_bulk_confirm_text(preview, criteria)
        return (
            self._show_message_box(
                QMessageBox.Question,
                title,
                body,
                buttons=QMessageBox.Yes | QMessageBox.No,
                default_button=QMessageBox.No,
                escape_button=QMessageBox.No,
            )
            == QMessageBox.Yes
        )

    def _on_bulk_exclusion_requested(self, action: str) -> bool:
        """Execute a bulk exclusion action with frozen snapshot, confirmation, and stale-state guard."""
        if self.players_filter_panel.debounce_pending or self.players_filter_panel.validation_error:
            return False
        if action != BULK_CLEAR_ALL and not self.player_proxy.can_evaluate_criteria():
            return False

        snap_gen = self._analysis_generation
        snap_criteria = self.player_proxy.criteria()
        snap_excl = frozenset(self.player_model.excluded_uids())
        preview = self.player_proxy.preview_bulk_exclusion(action)
        if preview is None or preview.newly_affected_count == 0:
            return False

        frozen_uids = preview.target_uids
        if not self._confirm_bulk_exclusion(preview, snap_criteria):
            return False

        # Re-verify snapshot after dialog closes: never apply stale preview!
        if (
            self._analysis_generation != snap_gen
            or self.player_proxy.criteria() != snap_criteria
            or frozenset(self.player_model.excluded_uids()) != snap_excl
            or self.players_filter_panel.debounce_pending
            or self.players_filter_panel.validation_error
        ):
            return False

        if action == BULK_CLEAR_ALL:
            self.player_model.clear_all_exclusions()
        elif action == BULK_REMOVE_FILTERED:
            self.player_model.set_excluded_bulk(frozen_uids, False)
        else:
            self.player_model.set_excluded_bulk(frozen_uids, True)
        return True

    def _reset_player_detail_panel(self) -> None:
        self._selected_detail_uid = None
        self.btn_insights.setEnabled(False)
        self.lbl_det_name.setText("-")
        self.txt_det_info.setPlainText(tr(self.lang, "det_hint"))
        self.chk_exclude.blockSignals(True)
        self.chk_exclude.setChecked(False)
        self.chk_exclude.setEnabled(False)
        self.chk_exclude.blockSignals(False)

    def _on_player_selected(self, current, _prev) -> None:
        if not current.isValid():
            return
        src = self.player_proxy.mapToSource(current)
        ev = self.player_model.get_evaluation(src.row())
        if ev is None:
            return
        self._selected_detail_uid = ev.uid
        self._render_selected_player_detail()

    def _render_selected_player_detail(self) -> None:
        uid = self._selected_detail_uid
        if uid is None:
            return
        r_idx = self.player_model.row_for_uid(uid)
        if r_idx is None:
            self._reset_player_detail_panel()
            return
        ev = self.player_model.get_evaluation(r_idx)
        if ev is None:
            self._reset_player_detail_panel()
            return
        ar = self.player_model.get_analytics_row(uid)

        self.btn_insights.setEnabled(True)
        self.lbl_det_name.setText(f"{ev.name} (ID: {ev.unique_id or ev.uid})")
        yr_d = ev.youth_delta + ev.reserve_delta + ev.ambiguous_delta
        t = lambda k, **kw: tr(self.lang, k, **kw)
        tot_apps = ev.total_apps if ev.total_apps > 0 else ev.league_apps
        tot_mins = ev.total_minutes if ev.total_minutes > 0 else ev.league_minutes
        rel_pct = f"{int(round(ev.playing_time_reliability * 100))}" if ev.playing_time_reliability is not None else "-"
        is_multi = bool(
            self.current_bundle is not None
            and hasattr(self.current_bundle, "package_result")
            and hasattr(self.current_bundle.package_result, "seasons_evaluated")
            and len(self.current_bundle.package_result.seasons_evaluated) > 1
        )
        sfx = "_multi" if is_multi else ""
        unk = t("ga_unknown")
        nat_s = (ar.nation_name if ar and ar.nation_name else unk) if ar is not None else "-"
        cnat_s = (ar.club_nation_name if ar and ar.club_nation_name else unk) if ar is not None else "-"
        lg_s = (ar.current_comp_name if ar and ar.current_comp_name else unk) if ar is not None else "-"
        lines = [
            t("det_identity_line", age=ev.age if ev.age is not None else "-", pos=ev.pos_group.value, club=ev.club_name or "-"),
            t("det_meta_line", nat=nat_s, club_nat=cnat_s, league=lg_s),
            t("det_capa_line", ca=ev.ca, old_pa=ev.old_pa if ev.old_pa is not None else "-", new_pa=ev.new_pa if ev.new_pa is not None else "-", delta=f"{ev.final_delta_pa:+d}"),
            *(
                [
                    t(
                        "det_bal_line",
                        orig=f"{(ev.pre_balance_delta_pa if ev.pre_balance_delta_pa is not None else ev.final_delta_pa - ev.protective_balance_delta):+d}",
                        adj=f"{ev.protective_balance_delta}",
                        final=f"{ev.final_delta_pa:+d}",
                    )
                ]
                if getattr(ev, "protective_balance_delta", 0) > 0
                else []
            ),
            t("det_mech_line", pro=f"{ev.pro_delta:+d}", sub=f"{ev.sub_delta:+d}", yr=f"{yr_d:+d}", bt=ev.breakthrough_delta),
            t(f"det_pro_impact{sfx}", raw=f"{ev.raw_pro_delta:+d}", adj=f"{ev.pro_delta:+d}"),
            t(f"det_league_stats{sfx}", apps=ev.league_apps, mins=ev.league_minutes)
            + "  |  "
            + t("det_rating_suffix", rat=fmt_float(ev.league_rating, 2, self.lang) if ev.league_rating else "-"),
            t(f"det_total_stats{sfx}", apps=tot_apps, mins=tot_mins)
            + f"  |  {t(f'det_reliability{sfx}', pct=rel_pct)}",
            t(
                "det_activity_line",
                act=fmt_float(ev.base_activity_loss, 2, self.lang),
                rel=fmt_float(ev.injury_relief_amount, 2, self.lang),
                days=ev.verified_injury_days,
                rs=f"{ev.roll_season_delta:+d}",
            ),
            t("det_reason_line", reason=translate_reason(ev.reason, self.lang)),
        ]
        # Append active Dynamic CA breakdown when CA is enabled
        cb = self.current_coord_bundle
        cr = cb.coordinated_by_save_uid.get(ev.uid) if cb is not None else None
        if cr is not None and cr.ca_eval is not None:
            ce = cr.ca_eval
            ca_r_s = fmt_float(ce.eval_rating, 2, self.lang) if ce.eval_rating is not None else "-"
            ca_e_s = fmt_float(ce.expected_rating, 2, self.lang) if ce.expected_rating is not None else "-"
            ca_codes = ", ".join(list(ce.reason_codes) + list(cr.coordination_notes)) or "-"
            lines.append(
                t(
                    "det_ca_line",
                    old_ca=ce.old_ca,
                    new_ca=cr.final_ca,
                    delta_ca=f"{cr.delta_ca:+d}",
                    period=ce.period_key,
                    mins=ce.eval_minutes if ce.eval_minutes is not None else 0,
                    rat=ca_r_s,
                    exp=ca_e_s,
                    reasons=ca_codes,
                )
            )
        self.txt_det_info.setPlainText("\n".join(lines))
        self.chk_exclude.blockSignals(True)
        self.chk_exclude.setEnabled(self.player_model.is_writer_eligible_uid(ev.uid))
        self.chk_exclude.setChecked(self.player_model.is_excluded(ev.uid))
        self.chk_exclude.blockSignals(False)

    def _on_detail_exclude_toggled(self, checked: bool) -> None:
        if self._selected_detail_uid is not None:
            self.player_model.set_excluded(self._selected_detail_uid, checked)

    # =========================================================================
    # Reports Export & Settings Save/Reset
    # =========================================================================
    def _export_csv(self) -> None:
        if self.current_bundle is None:
            return
        path, _ = QFileDialog.getSaveFileName(self, tr(self.lang, "btn_export_csv"), "FMAE_report.csv", "CSV (*.csv)")
        if not path:
            return
        cb = self.current_coord_bundle
        excl = self.player_model.excluded_uids()
        with Path(path).open("w", newline="", encoding="utf-8-sig") as f:
            w = csv.writer(f)
            w.writerow([
                "uid", "name", "age", "club", "ca", "proposed_ca", "effective_ca", "delta_ca",
                "ca_period", "ca_minutes", "ca_rating", "ca_reason",
                "old_pa", "new_pa", "effective_pa", "delta_pa",
                "pro", "sub", "youth_noncomp", "breakthrough", "activity", "injury_relief", "roll_season", "reason",
            ])
            for e in self.current_bundle.package_result.evaluations:
                cr = cb.coordinated_by_save_uid.get(e.uid) if cb is not None else None
                d_ca = cr.delta_ca if cr is not None else 0
                d_pa = (0 if (cb is not None and cb.mode == ExecutionMode.CA_ONLY) else (cr.delta_pa if cr is not None else e.final_delta_pa))
                if d_ca == 0 and d_pa == 0:
                    continue
                is_ex = e.uid in excl
                prop_ca = cr.final_ca if cr is not None else e.ca
                eff_ca = e.ca if is_ex else prop_ca
                prop_pa = e.old_pa if (cb is not None and cb.mode == ExecutionMode.CA_ONLY) else (cr.final_pa if cr is not None else e.new_pa)
                eff_pa = e.old_pa if is_ex else prop_pa
                ce = cr.ca_eval if cr is not None else None
                w.writerow([
                    e.unique_id or e.uid, e.name, e.age, e.club_name or "",
                    e.ca, prop_ca, eff_ca, d_ca,
                    ce.period_key if ce is not None else "",
                    ce.eval_minutes if (ce is not None and ce.eval_minutes is not None) else "",
                    round(ce.eval_rating, 2) if (ce is not None and ce.eval_rating is not None) else "",
                    ", ".join(list(ce.reason_codes) + list(cr.coordination_notes)) if (ce is not None and cr is not None) else "",
                    e.old_pa, prop_pa, eff_pa, d_pa,
                    e.pro_delta, e.sub_delta, e.youth_delta + e.reserve_delta + e.ambiguous_delta,
                    e.breakthrough_delta, e.activity_delta, e.injury_relief_amount, e.roll_season_delta,
                    translate_reason(e.reason, self.lang),
                ])
        self._show_message_box(QMessageBox.Information, APP_SHORT, tr(self.lang, "rep_saved", path=path))

    def _export_json(self) -> None:
        if self.current_bundle is None:
            return
        path, _ = QFileDialog.getSaveFileName(self, tr(self.lang, "btn_export_json"), "FMAE_report.json", "JSON (*.json)")
        if not path:
            return
        cb = self.current_coord_bundle
        payload = {
            "app": f"{APP_NAME} v{APP_VERSION}",
            "mode": cb.mode.value if cb is not None else "pa_only",
            "pa_algorithm": V2_ALGORITHM_VERSION,
            "game_date": self.current_bundle.game_date.isoformat(),
            "pa_package": self.current_bundle.package_result.plan.package.value,
            "pa_summary": self.current_bundle.package_result.summary,
            "ca_period": cb.ca_period_key if cb is not None else None,
            "ca_summary": cb.ca_summary if cb is not None else {},
        }
        Path(path).write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")
        self._show_message_box(QMessageBox.Information, APP_SHORT, tr(self.lang, "rep_saved", path=path))

    def _on_reset_defaults(self) -> None:
        d = FMDEV2Config()
        self.sp_ramp.setValue(d.reconcile_ramp_step)
        self.sp_sub.setValue(d.substitute_perf_weight)
        self.sp_bt.setValue(d.breakthrough_max_bonus)
        self.sp_youth.setValue(d.youth_weight_base)
        self.chk_ambig_dyn.setChecked(d.ambiguous_dynamic_weight_enabled)
        self.sp_ambig_min.setValue(d.ambiguous_weight_min)
        self.sp_ambig_max.setValue(d.ambiguous_weight_max)
        self.sp_ambig_step.setValue(d.ambiguous_credit_step)
        self.sp_ambig_fix.setValue(d.ambiguous_weight)
        self.sp_act_max.setValue(d.activity_annual_max_loss)
        self.sp_inj_rel.setValue(d.injury_relief_max)
        self.sp_age_18_20.setValue(d.activity_age_18_20)
        self.sp_age_21_23.setValue(d.activity_age_21_23)
        self.sp_age_24_30.setValue(d.activity_age_24_30)
        self.sp_age_31_33.setValue(d.activity_age_31_33)
        self.sp_age_34.setValue(d.activity_age_34_plus)

    def _on_save_settings(self) -> None:
        new_v2 = FMDEV2Config(
            reconcile_ramp_step=round(self.sp_ramp.value(), 4),
            substitute_perf_weight=round(self.sp_sub.value(), 4),
            breakthrough_max_bonus=round(self.sp_bt.value(), 4),
            youth_weight_base=round(self.sp_youth.value(), 4),
            ambiguous_dynamic_weight_enabled=self.chk_ambig_dyn.isChecked(),
            ambiguous_weight_min=round(self.sp_ambig_min.value(), 4),
            ambiguous_weight_max=round(self.sp_ambig_max.value(), 4),
            ambiguous_credit_step=round(self.sp_ambig_step.value(), 2),
            ambiguous_weight=round(self.sp_ambig_fix.value(), 4),
            activity_annual_max_loss=round(self.sp_act_max.value(), 2),
            injury_relief_max=round(self.sp_inj_rel.value(), 4),
            activity_age_18_20=round(self.sp_age_18_20.value(), 4),
            activity_age_21_23=round(self.sp_age_21_23.value(), 4),
            activity_age_24_30=round(self.sp_age_24_30.value(), 4),
            activity_age_31_33=round(self.sp_age_31_33.value(), 4),
            activity_age_34_plus=round(self.sp_age_34.value(), 4),
        )
        errs = new_v2.validate()
        if errs:
            self._show_message_box(QMessageBox.Warning, tr(self.lang, "dlg_invalid_cfg"), "\n".join(errs))
            return
        self.settings.language = self.cmb_lang.currentData() or "tr"
        self.settings.v2_config = new_v2.to_dict()
        self.settings.save()
        self._show_message_box(QMessageBox.Information, tr(self.lang, "dlg_saved_title"), tr(self.lang, "dlg_saved_body"))

    # =========================================================================
    # Helpers
    # =========================================================================
    def _build_message_box(
        self,
        icon: QMessageBox.Icon,
        title: str,
        text: str,
        *,
        buttons: QMessageBox.StandardButton = QMessageBox.Ok,
        default_button: QMessageBox.StandardButton = QMessageBox.NoButton,
        escape_button: QMessageBox.StandardButton = QMessageBox.NoButton,
    ) -> QMessageBox:
        """Build a QMessageBox with standard buttons localized from active app language."""
        box = QMessageBox(self)
        box.setIcon(icon)
        box.setWindowTitle(title)
        box.setText(text)
        box.setStandardButtons(buttons)
        if default_button != QMessageBox.NoButton:
            box.setDefaultButton(default_button)
        if escape_button != QMessageBox.NoButton:
            box.setEscapeButton(escape_button)
        for std_btn, key in (
            (QMessageBox.Yes, "btn_yes"),
            (QMessageBox.No, "btn_no"),
            (QMessageBox.Ok, "btn_ok"),
        ):
            btn = box.button(std_btn)
            if btn is not None:
                btn.setText(tr(self.lang, key))
        return box

    def _show_message_box(
        self,
        icon: QMessageBox.Icon,
        title: str,
        text: str,
        *,
        buttons: QMessageBox.StandardButton = QMessageBox.Ok,
        default_button: QMessageBox.StandardButton = QMessageBox.NoButton,
        escape_button: QMessageBox.StandardButton = QMessageBox.NoButton,
    ) -> QMessageBox.StandardButton:
        box = self._build_message_box(
            icon,
            title,
            text,
            buttons=buttons,
            default_button=default_button,
            escape_button=escape_button,
        )
        return QMessageBox.StandardButton(box.exec())
    def _make_readonly_table(self, headers: list[str]) -> QTableWidget:
        t = QTableWidget(0, len(headers))
        t.setItemDelegate(_NoFocusDelegate(t))
        t.setHorizontalHeaderLabels(headers)
        t.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
        t.setEditTriggers(QTableWidget.NoEditTriggers)
        t.setSelectionMode(QTableWidget.SingleSelection)
        t.setSelectionBehavior(QTableWidget.SelectRows)
        t.setAlternatingRowColors(True)
        t.setShowGrid(False)
        t.verticalHeader().setVisible(False)
        t.verticalHeader().setDefaultSectionSize(28)
        return t

    def _fill_table(self, tbl: QTableWidget, rows: list[list[str]]) -> None:
        tbl.setRowCount(len(rows))
        for r_i, row in enumerate(rows):
            for c_i, val in enumerate(row):
                tbl.setItem(r_i, c_i, QTableWidgetItem(str(val)))

    def closeEvent(self, event) -> None:
        self._analytics_debounce_timer.stop()
        running = [w for w in (self._analytics_worker, *self._analytics_stale_workers)
                   if w is not None and w.isRunning()]
        if running:
            # Keep processing events while a non-interruptible index build finishes.
            for worker in running:
                worker.requestInterruption()
            event.ignore()
            QTimer.singleShot(100, self.close)
            return
        super().closeEvent(event)
