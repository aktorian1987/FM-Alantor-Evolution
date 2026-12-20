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
from fmde_desktop.charts import BarChartWidget
from fmde_desktop.config import DesktopSettings
from fmde_desktop.global_analysis_tab import GlobalAnalysisTab
from fmde_desktop.i18n import fmt_date, fmt_float, fmt_int, tr, translate_reason
from fmde_desktop.models_qt import PlayerFilterProxyModel, PlayerTableModel
from fmde_desktop.theme import get_stylesheet
from fmde_desktop.workers import (
    FMAELiveAnalyzeWorker,
    FMAELiveApplyWorker,
    GlobalAnalyticsWorker,
    LiveProbeWorker,
)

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
        self.lang = self.settings.language if self.settings.language in ("tr", "en") else "tr"
        self.service = FMDEV2Service(None)  # Strictly stateless (zero SQLite dependency!)
        self._live_backend_override = live_backend_override
        self._last_live_status: LiveSessionStatus | None = None
        self.current_bundle: V2PreviewBundle | None = None
        self._selected_detail_uid: int | None = None

        self._probe_worker: LiveProbeWorker | None = None
        self._analyze_worker: FMAELiveAnalyzeWorker | None = None
        self._apply_worker: FMAELiveApplyWorker | None = None
        self._analytics_rows: list | None = None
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
        self._build_reports_tab()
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

        # Top-right quick TR / EN language switcher (preserves red-black theme & analysis state)
        lang_box = QHBoxLayout()
        lang_box.setSpacing(4)
        self.btn_lang_tr = QPushButton("TR")
        self.btn_lang_tr.setFixedSize(42, 30)
        self.btn_lang_tr.setCursor(Qt.PointingHandCursor)
        self.btn_lang_tr.clicked.connect(lambda _c=False: self._on_quick_lang_clicked("tr"))
        self.btn_lang_en = QPushButton("EN")
        self.btn_lang_en.setFixedSize(42, 30)
        self.btn_lang_en.setCursor(Qt.PointingHandCursor)
        self.btn_lang_en.clicked.connect(lambda _c=False: self._on_quick_lang_clicked("en"))
        lang_box.addWidget(self.btn_lang_tr)
        lang_box.addWidget(self.btn_lang_en)
        hl.addLayout(lang_box)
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

        # 2. Package & Analysis Group
        self.grp_pkg = QGroupBox()
        pl = QVBoxLayout(self.grp_pkg)
        row_p = QHBoxLayout()
        self.lbl_pkg_sel = QLabel()
        self.cmb_package = QComboBox()
        for pkg in PACKAGE_ORDER:
            self.cmb_package.addItem(pkg.value, pkg.value)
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

        # Chart + Zero Toggle
        ch_row = QHBoxLayout()
        self.chk_show_zero = QCheckBox()
        self.chk_show_zero.setChecked(self.settings.show_zero_in_chart)
        self.chk_show_zero.toggled.connect(self._refresh_charts)
        ch_row.addWidget(self.chk_show_zero)
        ch_row.addStretch()
        lay.addLayout(ch_row)

        self.chart_overview = BarChartWidget("")
        lay.addWidget(self.chart_overview)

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

        flt = QHBoxLayout()
        self.lbl_f_search = QLabel()
        self.ed_search = QLineEdit()
        self.ed_search.textChanged.connect(self._apply_filters)
        self.lbl_f_club = QLabel()
        self.ed_club = QLineEdit()
        self.ed_club.textChanged.connect(self._apply_filters)
        self.lbl_f_pos = QLabel()
        self.cmb_pos = QComboBox()
        self.cmb_pos.currentIndexChanged.connect(self._apply_filters)
        self.lbl_f_st = QLabel()
        self.cmb_st = QComboBox()
        self.cmb_st.currentIndexChanged.connect(self._apply_filters)
        self.btn_clr_flt = QPushButton()
        self.btn_clr_flt.clicked.connect(self._clear_filters)

        for w in (self.lbl_f_search, self.ed_search, self.lbl_f_club, self.ed_club,
                  self.lbl_f_pos, self.cmb_pos, self.lbl_f_st, self.cmb_st, self.btn_clr_flt):
            flt.addWidget(w)
        lay.addLayout(flt)

        splitter = QSplitter(Qt.Vertical)
        self.player_model = PlayerTableModel(self.lang)
        self.player_model.exclusionsChanged.connect(self._on_exclusions_changed)
        self.player_proxy = PlayerFilterProxyModel()
        self.player_proxy.setSourceModel(self.player_model)

        self.tbl_players = QTableView()
        self.tbl_players.setModel(self.player_proxy)
        self.tbl_players.setItemDelegate(_NoFocusDelegate(self.tbl_players))
        self.tbl_players.setEditTriggers(QTableView.NoEditTriggers)
        self.tbl_players.setSortingEnabled(True)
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
        dl.addWidget(self.lbl_det_name)
        dl.addWidget(self.chk_exclude)
        dl.addWidget(self.txt_det_info)
        splitter.addWidget(self.grp_det)
        splitter.setSizes([540, 220])

        lay.addWidget(splitter)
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

        self.chart_reports = BarChartWidget("")
        lay.addWidget(self.chart_reports)
        self.tabs.addTab(root, "Reports")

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
        self.cmb_lang.addItem("Türkçe", "tr")
        self.cmb_lang.addItem("English", "en")
        self.cmb_lang.setCurrentIndex(1 if self.lang == "en" else 0)
        self.cmb_lang.currentIndexChanged.connect(self._on_lang_changed)
        self.lbl_set_lang = QLabel()
        self.lbl_set_ver_cap = QLabel()
        self.lbl_set_ver_val = QLabel()
        fg.addRow(self.lbl_set_lang, self.cmb_lang)
        fg.addRow(self.lbl_set_ver_cap, self.lbl_set_ver_val)
        lay.addWidget(self.grp_gen_set)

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

        self.txt_licenses = QPlainTextEdit()
        self.txt_licenses.setReadOnly(True)
        self.txt_licenses.setMinimumHeight(260)
        parts: list[str] = []
        for fn in ("CREDITS.md", "THIRD_PARTY_NOTICES.md"):
            p = _asset_path(fn)
            if p.is_file():
                parts.append(p.read_text(encoding="utf-8", errors="replace"))
        self.txt_licenses.setPlainText("\n\n" + ("=" * 60 + "\n\n").join(parts) if parts else "GNU GPL v3.0 — See LICENSE & THIRD_PARTY_NOTICES.md.")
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
        self.tabs.addTab(self.global_analysis_tab, "Global Analysis")

    # =========================================================================
    # Language Application (Instant TR / EN switching without affecting algorithm)
    # =========================================================================
    def _on_lang_changed(self) -> None:
        new_lang = self.cmb_lang.currentData() or "tr"
        self.settings.language = new_lang
        self.settings.save()
        self.apply_language(new_lang)

    def _update_quick_lang_buttons(self) -> None:
        active_ss = (
            "QPushButton { background: #EF3340; color: #FFFFFF; border: 1px solid #EF3340; "
            "border-radius: 5px; font-weight: 700; padding: 0px; }"
        )
        idle_ss = (
            "QPushButton { background: #1A1A1E; color: #A1A1AA; border: 1px solid #32323A; "
            "border-radius: 5px; font-weight: 600; padding: 0px; } "
            "QPushButton:hover { border-color: #EF3340; color: #FFFFFF; }"
        )
        if hasattr(self, "btn_lang_tr") and hasattr(self, "btn_lang_en"):
            self.btn_lang_tr.setStyleSheet(active_ss if self.lang == "tr" else idle_ss)
            self.btn_lang_en.setStyleSheet(active_ss if self.lang == "en" else idle_ss)

    def _on_quick_lang_clicked(self, lang: str) -> None:
        if lang not in ("tr", "en") or lang == self.lang:
            return
        self.settings.language = lang
        try:
            self.settings.save()
        except Exception:
            pass
        if hasattr(self, "cmb_lang"):
            self.cmb_lang.blockSignals(True)
            idx = self.cmb_lang.findData(lang)
            if idx >= 0:
                self.cmb_lang.setCurrentIndex(idx)
            self.cmb_lang.blockSignals(False)
        self.apply_language(lang)

    def apply_language(self, lang: str) -> None:
        self.lang = lang
        self._update_quick_lang_buttons()
        t = lambda k, **kw: tr(lang, k, **kw)

        self.setWindowTitle(t("window_title", ver=APP_VERSION))
        self.tabs.setTabText(0, t("tab_overview"))
        self.tabs.setTabText(1, t("tab_players"))
        self.tabs.setTabText(2, t("tab_global_analysis"))
        self.tabs.setTabText(3, t("tab_reports"))
        self.tabs.setTabText(4, t("tab_settings"))
        self.tabs.setTabText(5, t("tab_about"))
        self.global_analysis_tab.retranslate(lang)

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
        self.lbl_pkg_sel.setText(t("lbl_package"))
        self.lbl_cs.setText(t("lbl_custom_start"))
        self.lbl_ce.setText(t("lbl_custom_end"))
        dfmt = "dd.MM.yyyy" if lang == "tr" else "yyyy-MM-dd"
        self.dt_start.setDisplayFormat(dfmt)
        self.dt_end.setDisplayFormat(dfmt)
        cur_pkg = self.cmb_package.currentData() or self.settings.v2_package
        self.cmb_package.blockSignals(True)
        self.cmb_package.clear()
        self.cmb_package.setToolTip(t("pkg_combo_tooltip"))
        tip_sfx = t("pkg_tip_suffix")
        for idx_p, pkg in enumerate(PACKAGE_ORDER):
            lbl_p = t(f"pkg_{pkg.value}")
            self.cmb_package.addItem(lbl_p, pkg.value)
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
        self.chart_reports._empty_text = t("chart_empty")
        self.grp_apply.setTitle(t("grp_apply"))
        self.btn_apply.setText(t("btn_apply"))

        # Players tab
        self.lbl_f_search.setText(t("lbl_search"))
        self.lbl_f_club.setText(t("lbl_club"))
        self.lbl_f_pos.setText(t("lbl_pos"))
        self.lbl_f_st.setText(t("lbl_status"))
        self.btn_clr_flt.setText(t("btn_clear_filters"))
        self.grp_det.setTitle(t("det_title"))
        self.chk_exclude.setText(t("chk_exclude"))
        if self._selected_detail_uid is None:
            self.txt_det_info.setPlainText(t("det_hint"))

        cur_pos = self.cmb_pos.currentData() or "ALL"
        self.cmb_pos.blockSignals(True)
        self.cmb_pos.clear()
        self.cmb_pos.addItem(t("all_opt"), "ALL")
        for pg in ("GK", "DEF", "MID", "ATT"):
            self.cmb_pos.addItem(pg, pg)
        i_p = self.cmb_pos.findData(cur_pos)
        if i_p >= 0:
            self.cmb_pos.setCurrentIndex(i_p)
        self.cmb_pos.blockSignals(False)

        cur_st = self.cmb_st.currentData() or "ALL"
        self.cmb_st.blockSignals(True)
        self.cmb_st.clear()
        self.cmb_st.addItem(t("all_opt"), "ALL")
        self.cmb_st.addItem(t("st_up"), "evaluated_up")
        self.cmb_st.addItem(t("st_down"), "evaluated_down")
        self.cmb_st.addItem(t("st_unch"), "evaluated_unchanged")
        self.cmb_st.addItem(t("st_skip"), "skipped")
        i_s = self.cmb_st.findData(cur_st)
        if i_s >= 0:
            self.cmb_st.setCurrentIndex(i_s)
        self.cmb_st.blockSignals(False)
        self.player_model.set_language(lang)

        # Reports tab
        self.lbl_rep_title.setText(t("rep_title"))
        self.btn_exp_csv.setText(t("btn_export_csv"))
        self.btn_exp_json.setText(t("btn_export_json"))
        self.tbl_mech.setHorizontalHeaderLabels([t("rep_mech_hdr"), t("rep_val_hdr")])
        self.tbl_ages.setHorizontalHeaderLabels([t("rep_age_hdr"), t("rep_cnt_hdr"), t("rep_up_dn_hdr"), t("rep_net_hdr")])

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
            enabled = self.btn_apply.isEnabled()
            self._render_bundle(self.current_bundle)
            if not enabled:
                self.btn_apply.setEnabled(False)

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
            if not any(w and w.isRunning() for w in (self._analyze_worker, self._apply_worker)):
                self.btn_analyze.setEnabled(True)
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
                QMessageBox.critical(
                    self,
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
                QMessageBox.information(self, t("dlg_diag_saved_title"), t("dlg_diag_copied"))
        return jp, tp

    # =========================================================================
    # Analysis & Live PA-Only Application
    # =========================================================================
    def _on_package_changed(self) -> None:
        code = self.cmb_package.currentData() or "full_season"
        self.settings.v2_package = code
        self.widget_custom_dates.setVisible(code == "custom_range")

    def start_analysis(self) -> None:
        if self._analyze_worker and self._analyze_worker.isRunning():
            return
        self.btn_analyze.setEnabled(False)
        self.btn_apply.setEnabled(False)
        self.btn_cancel.setEnabled(True)
        self.progress_bar.setValue(10)
        self.lbl_progress_msg.setText(tr(self.lang, "prog_starting"))

        pkg_code = self.cmb_package.currentData() or "full_season"
        c_start = c_end = None
        if pkg_code == "custom_range":
            qs, qe = self.dt_start.date(), self.dt_end.date()
            c_start = date(qs.year(), qs.month(), qs.day())
            c_end = date(qe.year(), qe.month(), qe.day())

        from fmde.live_provider import LiveGameDataProvider

        prov = LiveGameDataProvider(backend=self._live_backend_override, verify_rtti=(self._live_backend_override is None))
        self._analyze_worker = FMAELiveAnalyzeWorker(
            package_code=pkg_code,
            v2_config=FMDEV2Config.from_dict(self.settings.v2_config),
            manual_start=c_start,
            custom_end=c_end,
            service=self.service,
            provider=prov,
            parent=self,
        )
        self._analyze_worker.progress.connect(lambda p, _: self.progress_bar.setValue(p))
        self._analyze_worker.finished_ok.connect(self._on_analysis_finished)
        self._analyze_worker.cancelled.connect(self._on_analysis_cancelled)
        self._analyze_worker.failed.connect(self._on_analysis_failed)
        self._analyze_worker.start()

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
        self.lbl_progress_msg.setText(err)
        QMessageBox.critical(self, tr(self.lang, "dlg_err_title"), err)

    def _on_analysis_finished(self, bundle: V2PreviewBundle) -> None:
        self.current_bundle = bundle
        self.btn_analyze.setEnabled(True)
        self.btn_cancel.setEnabled(False)
        self.progress_bar.setValue(100)
        self.player_model.set_evaluations(bundle.package_result.evaluations)
        self._render_bundle(bundle)
        # Trigger non-blocking Global Potential Analysis build immediately on fresh bundle
        self._analytics_debounce_timer.stop()
        self._analytics_rows = None
        self._analytics_is_new_analysis = True
        self._dispatch_global_analytics()

    def _invalidate_global_analytics(self, *, stale: bool = True) -> None:
        self._analytics_generation += 1
        self._analytics_debounce_timer.stop()
        self._analytics_rows = None
        self._analytics_is_new_analysis = True
        self.global_analysis_tab.clear_analysis(stale=stale)

    def _on_exclusions_changed(self) -> None:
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
        self.global_analysis_tab.set_updating(True)
        if self._analytics_worker is not None and self._analytics_worker.isRunning():
            self._analytics_stale_workers.append(self._analytics_worker)
        worker = GlobalAnalyticsWorker(
            generation=gen,
            bundle=bundle if self._analytics_rows is None else None,
            rows=self._analytics_rows,
            excluded_uids=self.player_model.excluded_uids(),
            parent=self,
        )
        worker.finished_ok.connect(self._on_global_analytics_finished)
        worker.failed.connect(self._on_global_analytics_failed)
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
        self.global_analysis_tab.set_summary(
            summary,
            package_code=res.plan.package.value,
            season_span=span,
            analysis_date=self.current_bundle.game_date,
            is_new_analysis=is_new,
            protective_balance=getattr(res, "protective_balance", None),
        )

    def _on_global_analytics_failed(self, gen: int, _err: str) -> None:
        if gen != self._analytics_generation:
            return
        self.global_analysis_tab.set_updating(False)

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
        live_ok = bool(self._last_live_status and self._last_live_status.status_code == "HAZIR")
        write_enabled = bool(
            live_ok
            and self._last_live_status.profile is not None
            and getattr(self._last_live_status.profile, "live_write_enabled", False)
        )
        can_apply = chg > 0 and not plan.blocked_by_default and write_enabled
        self.btn_apply.setEnabled(can_apply)
        if live_ok and not write_enabled and self._last_live_status.profile is not None:
            self.lbl_apply_status.setText(
                t("lbl_apply_readonly_beta", prof=self._last_live_status.profile.name, chg=fmt_int(chg, self.lang))
            )
        else:
            self.lbl_apply_status.setText(
                t("lbl_apply_ready", chg=fmt_int(chg, self.lang), cap=plan.package_max_cap, rel=rel_lbl)
            )

        self._refresh_charts()
        self._populate_reports(res)
        self.btn_exp_csv.setEnabled(True)
        self.btn_exp_json.setEnabled(True)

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
        mech_rows = [
            ("Profesyonel Performans" if self.lang == "tr" else "Professional Performance", f"{m['pro_net']:+d}"),
            ("Potansiyel Kırılımı" if self.lang == "tr" else "Potential Breakthrough", f"+{m['breakthrough_total']}"),
            ("Yedek Oyuncu Performansı" if self.lang == "tr" else "Substitute Performance", f"{m.get('sub_net', 0):+d}"),
            ("Altyapı / Hazırlık" if self.lang == "tr" else "Youth / Non-Competitive", f"{m['youth_net'] + m['reserve_net'] + m['ambiguous_net']:+d}"),
            ("Aktiflik Kaybı" if self.lang == "tr" else "Activity Decay", f"{m['activity_total']:+d}"),
            ("Sakatlık Hafifletmesi" if self.lang == "tr" else "Injury Relief", f"+{fmt_float(m.get('injury_relief_total', 0.0), 2, self.lang)}"),
            ("RollSeason", f"{m['roll_season_total']:+d}"),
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
        bundle = self.current_bundle
        if bundle is None:
            return
        excluded = self.player_model.excluded_uids()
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
        confirm = QMessageBox.question(self, tr(self.lang, "dlg_confirm_title"), body)
        if confirm != QMessageBox.Yes or self.current_bundle is not bundle:
            return

        self.btn_apply.setEnabled(False)
        self.btn_analyze.setEnabled(False)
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

    def _on_apply_finished(self, report) -> None:
        self.btn_analyze.setEnabled(True)
        self.progress_bar.setValue(100)
        msg = tr(self.lang, "dlg_done_body", cnt=fmt_int(report.applied_count, self.lang))
        self.lbl_apply_status.setText(msg.splitlines()[0])
        QMessageBox.information(self, tr(self.lang, "dlg_done_title"), msg)

    def _on_apply_failed(self, err: str) -> None:
        self.progress_bar.setValue(0)
        ready = bool(self._last_live_status and self._last_live_status.status_code == "HAZIR")
        self.btn_analyze.setEnabled(ready)
        self.btn_apply.setEnabled(ready and self.current_bundle is not None
                                  and "KISMEN_BASARISIZ" not in err and "BASARISIZ:" not in err)
        self.lbl_apply_status.setText(err)
        QMessageBox.critical(self, tr(self.lang, "dlg_err_title"), err)

    # =========================================================================
    # Players Filtering & Detail
    # =========================================================================
    def _apply_filters(self) -> None:
        self.player_proxy.update_filters(
            search_text=self.ed_search.text(),
            club_text=self.ed_club.text(),
            pos_group=self.cmb_pos.currentData() or "ALL",
            status_filter=self.cmb_st.currentData() or "ALL",
        )

    def _clear_filters(self) -> None:
        self.ed_search.clear()
        self.ed_club.clear()
        self.cmb_pos.setCurrentIndex(0)
        self.cmb_st.setCurrentIndex(0)

    def _on_player_selected(self, current, _prev) -> None:
        if not current.isValid():
            return
        src = self.player_proxy.mapToSource(current)
        ev = self.player_model.get_evaluation(src.row())
        if ev is None:
            return
        self._selected_detail_uid = ev.uid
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
        lines = [
            f"Age/Yaş: {ev.age or '-'}  |  Pos: {ev.pos_group.value}  |  Club: {ev.club_name or '-'}",
            f"CA: {ev.ca}  |  PA: {ev.old_pa} → {ev.new_pa}  (Net ΔPA: {ev.final_delta_pa:+d})",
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
            f"Pro: {ev.pro_delta:+d}  |  Sub: {ev.sub_delta:+d}  |  Youth/NonComp: {yr_d:+d}  |  Breakthrough: +{ev.breakthrough_delta}",
            t(f"det_pro_impact{sfx}", raw=f"{ev.raw_pro_delta:+d}", adj=f"{ev.pro_delta:+d}"),
            t(f"det_league_stats{sfx}", apps=ev.league_apps, mins=ev.league_minutes)
            + f"  |  Rating: {fmt_float(ev.league_rating, 2, self.lang) if ev.league_rating else '-'}",
            t(f"det_total_stats{sfx}", apps=tot_apps, mins=tot_mins)
            + f"  |  {t(f'det_reliability{sfx}', pct=rel_pct)}",
            f"Activity: -{fmt_float(ev.base_activity_loss, 2, self.lang)}  |  Injury Relief: +{fmt_float(ev.injury_relief_amount, 2, self.lang)} ({ev.verified_injury_days}d)  |  RollSeason: {ev.roll_season_delta:+d}",
            f"Reason: {translate_reason(ev.reason, self.lang)}",
        ]
        self.txt_det_info.setPlainText("\n".join(lines))
        self.chk_exclude.blockSignals(True)
        self.chk_exclude.setEnabled(ev.final_delta_pa != 0)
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
        with Path(path).open("w", newline="", encoding="utf-8-sig") as f:
            w = csv.writer(f)
            w.writerow(["uid", "name", "age", "club", "ca", "old_pa", "new_pa", "delta_pa", "pro", "sub", "youth_noncomp", "breakthrough", "activity", "injury_relief", "roll_season", "reason"])
            for e in self.current_bundle.package_result.evaluations:
                if e.final_delta_pa != 0:
                    w.writerow([
                        e.uid, e.name, e.age, e.club_name or "", e.ca, e.old_pa, e.new_pa, e.final_delta_pa,
                        e.pro_delta, e.sub_delta, e.youth_delta + e.reserve_delta + e.ambiguous_delta,
                        e.breakthrough_delta, e.activity_delta, e.injury_relief_amount, e.roll_season_delta,
                        translate_reason(e.reason, self.lang),
                    ])
        QMessageBox.information(self, APP_SHORT, tr(self.lang, "rep_saved", path=path))

    def _export_json(self) -> None:
        if self.current_bundle is None:
            return
        path, _ = QFileDialog.getSaveFileName(self, tr(self.lang, "btn_export_json"), "FMAE_report.json", "JSON (*.json)")
        if not path:
            return
        payload = {
            "app": f"{APP_NAME} v{APP_VERSION}",
            "algorithm": V2_ALGORITHM_VERSION,
            "game_date": self.current_bundle.game_date.isoformat(),
            "package": self.current_bundle.package_result.plan.package.value,
            "summary": self.current_bundle.package_result.summary,
        }
        Path(path).write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")
        QMessageBox.information(self, APP_SHORT, tr(self.lang, "rep_saved", path=path))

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
            QMessageBox.warning(self, tr(self.lang, "dlg_invalid_cfg"), "\n".join(errs))
            return
        self.settings.language = self.cmb_lang.currentData() or "tr"
        self.settings.v2_config = new_v2.to_dict()
        self.settings.save()
        QMessageBox.information(self, tr(self.lang, "dlg_saved_title"), tr(self.lang, "dlg_saved_body"))

    # =========================================================================
    # Helpers
    # =========================================================================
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
        for w in [self._analytics_worker, *self._analytics_stale_workers]:
            if w is not None and w.isRunning():
                w.wait(2000)
        super().closeEvent(event)
