"""FMAE-010.3 / FMAE-010.4 — Global Potential Analysis Tab.

5 sub-sections, native QPainter charts (including horizontal 100% stacked proportion & gained/lost
comparison bars), friendly TR/EN position labels, and independent view-only filters for Geography
and Leagues & Clubs (Turkish-aware search, UID-based country selector, min-players, numeric sort).

Strictly consumes `GlobalAnalysisSummary` from `fmde.analytics` — zero duplicate analytics logic,
zero extra game-memory reads, filters never alter global totals, exclusions, or PA writer targets.
"""
from __future__ import annotations

from datetime import date

from PySide6.QtCore import QAbstractTableModel, QModelIndex, QSortFilterProxyModel, Qt, Signal
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (
    QButtonGroup,
    QComboBox,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QSpinBox,
    QSplitter,
    QStackedWidget,
    QStyle,
    QStyledItemDelegate,
    QTableView,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from fmde.analytics import (
    ELITE_THRESHOLDS,
    GlobalAnalysisSummary,
    GroupStats,
    PA_BUCKET_LABELS,
    PlayerFilterCriteria,
    UNKNOWN_KEY,
)
from fmde_desktop.charts import (
    BarChartWidget,
    GroupedBarChartWidget,
    HorizontalComparisonBarWidget,
    NetDeltaBarChartWidget,
    StackedProportionBarWidget,
)
from fmde_desktop.i18n import fmt_date, fmt_float, fmt_int, tr

GROUP_COL_KEYS: tuple[str, ...] = (
    "ga_col_group",
    "ga_col_players",
    "ga_col_mean_ca",
    "ga_col_mean_old_pa",
    "ga_col_mean_prop_pa",
    "ga_col_up",
    "ga_col_down",
    "ga_col_gained",
    "ga_col_lost",
    "ga_col_net",
    "ga_col_mean_delta",
)

ALL_COUNTRIES_TOKEN = "__ALL__"
_POS_I18N_KEYS: dict[str, str] = {
    "GK": "ga_pos_GK",
    "DEF": "ga_pos_DEF",
    "MID": "ga_pos_MID",
    "ATT": "ga_pos_ATT",
}

_PA_BUCKET_BOUNDS: tuple[tuple[int, int], ...] = (
    (1, 99),
    (100, 119),
    (120, 139),
    (140, 159),
    (160, 179),
    (180, 189),
    (190, 199),
    (200, 200),
)

_AGE_GROUP_BOUNDS: dict[str, tuple[int | None, int | None, bool]] = {
    "<=17": (0, 17, False),
    "18-20": (18, 20, False),
    "21-23": (21, 23, False),
    "24-27": (24, 27, False),
    "28-31": (28, 31, False),
    "32+": (32, None, False),
    "Unknown": (None, None, True),
}


def tr_fold(text: str) -> str:
    """Turkish-aware case-insensitive folding (`İ -> i`, `I -> ı`, etc.)."""
    return text.replace("İ", "i").replace("I", "ı").lower()


class _NoFocusDelegate(QStyledItemDelegate):
    def initStyleOption(self, option, index) -> None:
        super().initStyleOption(option, index)
        option.state &= ~QStyle.State_HasFocus


class GroupStatsTableModel(QAbstractTableModel):
    """High-performance QAbstractTableModel for `GroupStats` rows with true numeric UserRole sort keys."""

    def __init__(self, lang: str = "tr", *, localize_positions: bool = False, parent=None) -> None:
        super().__init__(parent)
        self._lang = lang
        self._localize_positions = localize_positions
        self._rows: list[GroupStats] = []

    def set_language(self, lang: str) -> None:
        if lang != self._lang:
            self._lang = lang
            self.headerDataChanged.emit(Qt.Horizontal, 0, len(GROUP_COL_KEYS) - 1)
            if self._rows:
                self.dataChanged.emit(self.index(0, 0), self.index(len(self._rows) - 1, len(GROUP_COL_KEYS) - 1))

    def set_groups(self, groups: tuple[GroupStats, ...] | list[GroupStats]) -> None:
        self.beginResetModel()
        self._rows = list(groups)
        self.endResetModel()

    def get_group(self, row: int) -> GroupStats | None:
        if 0 <= row < len(self._rows):
            return self._rows[row]
        return None

    def rowCount(self, parent: QModelIndex = QModelIndex()) -> int:
        return 0 if parent.isValid() else len(self._rows)

    def columnCount(self, parent: QModelIndex = QModelIndex()) -> int:
        return 0 if parent.isValid() else len(GROUP_COL_KEYS)

    def headerData(self, section: int, orientation: Qt.Orientation, role: int = Qt.DisplayRole):
        if role == Qt.DisplayRole and orientation == Qt.Horizontal:
            return tr(self._lang, GROUP_COL_KEYS[section])
        return None

    def display_label(self, g: GroupStats) -> str:
        if g.key == UNKNOWN_KEY or g.label == "Unknown":
            return tr(self._lang, "ga_unknown")
        if self._localize_positions and g.label in _POS_I18N_KEYS:
            return tr(self._lang, _POS_I18N_KEYS[g.label])
        return g.label

    def data(self, index: QModelIndex, role: int = Qt.DisplayRole):
        if not index.isValid():
            return None
        g = self._rows[index.row()]
        col = index.column()

        if role == Qt.UserRole:
            if col == 0:
                return tr_fold(self.display_label(g))
            if col == 1:
                return g.player_count
            if col == 2:
                return g.mean_ca if g.mean_ca is not None else -1.0
            if col == 3:
                return g.mean_old_pa if g.mean_old_pa is not None else -1.0
            if col == 4:
                return g.mean_proposed_pa if g.mean_proposed_pa is not None else -1.0
            if col == 5:
                return g.up_count
            if col == 6:
                return g.down_count
            if col == 7:
                return g.total_gained
            if col == 8:
                return g.total_lost
            if col == 9:
                return g.net_pa
            if col == 10:
                return g.mean_delta_pa
            return 0

        if role == Qt.DisplayRole:
            if col == 0:
                return self.display_label(g)
            if col == 1:
                return fmt_int(g.player_count, self._lang)
            if col == 2:
                return fmt_float(g.mean_ca, 2, self._lang) if g.mean_ca is not None else "-"
            if col == 3:
                return fmt_float(g.mean_old_pa, 2, self._lang) if g.mean_old_pa is not None else "-"
            if col == 4:
                return fmt_float(g.mean_proposed_pa, 2, self._lang) if g.mean_proposed_pa is not None else "-"
            if col == 5:
                return fmt_int(g.up_count, self._lang)
            if col == 6:
                return fmt_int(g.down_count, self._lang)
            if col == 7:
                return f"+{fmt_int(g.total_gained, self._lang)}" if g.total_gained > 0 else "0"
            if col == 8:
                return f"-{fmt_int(g.total_lost, self._lang)}" if g.total_lost > 0 else "0"
            if col == 9:
                if g.net_pa > 0:
                    return f"+{fmt_int(g.net_pa, self._lang)}"
                if g.net_pa < 0:
                    return f"-{fmt_int(-g.net_pa, self._lang)}"
                return "0"
            if col == 10:
                if g.mean_delta_pa > 0:
                    return f"+{fmt_float(g.mean_delta_pa, 3, self._lang)}"
                if g.mean_delta_pa < 0:
                    return f"-{fmt_float(-g.mean_delta_pa, 3, self._lang)}"
                return fmt_float(0.0, 3, self._lang)

        if role == Qt.ForegroundRole:
            if col == 5 and g.up_count > 0:
                return QColor("#22C55E")
            if col == 6 and g.down_count > 0:
                return QColor("#EF3340")
            if col == 7 and g.total_gained > 0:
                return QColor("#22C55E")
            if col == 8 and g.total_lost > 0:
                return QColor("#EF3340")
            if col in (9, 10):
                v = g.net_pa if col == 9 else g.mean_delta_pa
                if v > 0:
                    return QColor("#22C55E")
                if v < 0:
                    return QColor("#EF3340")
            if col == 0 and (g.key == UNKNOWN_KEY or g.label == "Unknown"):
                return QColor("#94949E")

        if role == Qt.TextAlignmentRole and col > 0:
            return int(Qt.AlignRight | Qt.AlignVCenter)

        return None


class GroupStatsFilterProxyModel(QSortFilterProxyModel):
    """View-only filter & true numeric sort proxy for `GroupStatsTableModel`."""

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.setSortRole(Qt.UserRole)
        self.search_folded: str = ""
        self.min_players: int = 0
        self.country_key: str | int = ALL_COUNTRIES_TOKEN

    def set_filter_params(
        self,
        *,
        search_text: str | None = None,
        min_players: int | None = None,
        country_key: str | int | None = None,
    ) -> None:
        if search_text is not None:
            self.search_folded = tr_fold(search_text.strip())
        if min_players is not None:
            self.min_players = max(0, int(min_players))
        if country_key is not None:
            self.country_key = country_key
        self.invalidateFilter()

    def filterAcceptsRow(self, source_row: int, source_parent: QModelIndex) -> bool:
        model: GroupStatsTableModel = self.sourceModel()  # type: ignore[assignment]
        g = model.get_group(source_row)
        if g is None:
            return False
        if g.player_count < self.min_players:
            return False
        if self.country_key != ALL_COUNTRIES_TOKEN:
            if g.country_key != self.country_key:
                return False
        if self.search_folded:
            if self.search_folded not in tr_fold(model.display_label(g)):
                return False
        return True


class FilterableGroupTablePanel(QWidget):
    """Self-contained titled panel with independent search, optional UID country filter, min-players,
    clear button, View Players drill-down action, shown/total count indicator, and sortable `QTableView`.
    """

    groupActivated = Signal(object)  # GroupStats

    def __init__(
        self,
        *,
        title_key: str,
        search_placeholder_key: str,
        with_country_filter: bool = False,
        missing_meta_key: str | None = None,
        lang: str = "tr",
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._lang = lang
        self._title_key = title_key
        self._search_ph_key = search_placeholder_key
        self._with_country_filter = with_country_filter
        self._missing_meta_key = missing_meta_key
        self._drilldown_enabled = True

        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(4)

        # Header row: title + shown/total count
        hdr_row = QHBoxLayout()
        hdr_row.setSpacing(8)
        self.lbl_title = QLabel()
        self.lbl_title.setStyleSheet("font-weight: 700; color: #EF3340; background: transparent;")
        self.lbl_count = QLabel()
        self.lbl_count.setObjectName("MutedLabel")
        self.lbl_count.setStyleSheet("font-size: 12px; background: transparent;")
        hdr_row.addWidget(self.lbl_title)
        hdr_row.addStretch(1)
        hdr_row.addWidget(self.lbl_count)
        lay.addLayout(hdr_row)

        # Missing metadata info banner (hidden unless only Unknown group exists)
        self.lbl_missing_meta = QLabel()
        self.lbl_missing_meta.setWordWrap(True)
        self.lbl_missing_meta.setStyleSheet("color: #F59E0B; font-size: 12px; background: transparent;")
        self.lbl_missing_meta.setVisible(False)
        lay.addWidget(self.lbl_missing_meta)

        # Filter toolbar
        flt_row = QHBoxLayout()
        flt_row.setSpacing(8)
        self.ed_search = QLineEdit()
        self.ed_search.setClearButtonEnabled(True)
        self.ed_search.setMinimumWidth(180)
        self.ed_search.textChanged.connect(self._on_filter_changed)
        flt_row.addWidget(self.ed_search, 2)

        self.lbl_country: QLabel | None = None
        self.cmb_country: QComboBox | None = None
        if with_country_filter:
            self.lbl_country = QLabel()
            self.lbl_country.setStyleSheet("background: transparent;")
            self.cmb_country = QComboBox()
            self.cmb_country.setMinimumWidth(160)
            self.cmb_country.currentIndexChanged.connect(self._on_filter_changed)
            flt_row.addWidget(self.lbl_country)
            flt_row.addWidget(self.cmb_country, 1)

        self.lbl_min = QLabel()
        self.lbl_min.setStyleSheet("background: transparent;")
        self.sp_min = QSpinBox()
        self.sp_min.setRange(0, 999_999)
        self.sp_min.setValue(0)
        self.sp_min.setMinimumWidth(78)
        self.sp_min.valueChanged.connect(self._on_filter_changed)
        flt_row.addWidget(self.lbl_min)
        flt_row.addWidget(self.sp_min)

        self.btn_clear = QPushButton()
        self.btn_clear.setCursor(Qt.PointingHandCursor)
        self.btn_clear.clicked.connect(self.clear_filters)
        flt_row.addWidget(self.btn_clear)

        self.btn_view_players = QPushButton()
        self.btn_view_players.setObjectName("PrimaryButton")
        self.btn_view_players.setCursor(Qt.PointingHandCursor)
        self.btn_view_players.setEnabled(False)
        self.btn_view_players.clicked.connect(self._on_view_selected_clicked)
        flt_row.addWidget(self.btn_view_players)
        lay.addLayout(flt_row)

        # Model + Proxy + TableView
        self.model = GroupStatsTableModel(lang, parent=self)
        self.proxy = GroupStatsFilterProxyModel(self)
        self.proxy.setSourceModel(self.model)

        self.table = QTableView()
        self.table.setModel(self.proxy)
        self.table.setSortingEnabled(True)
        self.table.setAlternatingRowColors(True)
        self.table.setSelectionBehavior(QTableView.SelectRows)
        self.table.setSelectionMode(QTableView.SingleSelection)
        self.table.setItemDelegate(_NoFocusDelegate(self.table))
        self.table.verticalHeader().setVisible(False)
        self.table.verticalHeader().setDefaultSectionSize(25)
        hdr = self.table.horizontalHeader()
        hdr.setSectionResizeMode(0, QHeaderView.Stretch)
        for c in range(1, len(GROUP_COL_KEYS)):
            hdr.setSectionResizeMode(c, QHeaderView.ResizeToContents)
        self.table.sortByColumn(1, Qt.DescendingOrder)
        self.table.doubleClicked.connect(self._on_table_double_clicked)
        self.table.selectionModel().selectionChanged.connect(self._sync_view_btn)
        lay.addWidget(self.table, 1)

        self.retranslate(lang)

    def selected_group(self) -> GroupStats | None:
        sel = self.table.selectionModel().selectedRows()
        if not sel:
            cur = self.table.currentIndex()
            if not cur.isValid():
                return None
            idx = cur
        else:
            idx = sel[0]
        src = self.proxy.mapToSource(idx)
        return self.model.get_group(src.row())

    def set_drilldown_enabled(self, enabled: bool) -> None:
        self._drilldown_enabled = bool(enabled)
        self._sync_view_btn()

    def _sync_view_btn(self, *_args) -> None:
        self.btn_view_players.setEnabled(self._drilldown_enabled and self.selected_group() is not None)

    def _on_view_selected_clicked(self) -> None:
        if not self._drilldown_enabled:
            return
        g = self.selected_group()
        if g is not None:
            self.groupActivated.emit(g)

    def _on_table_double_clicked(self, index: QModelIndex) -> None:
        if not self._drilldown_enabled or not index.isValid():
            return
        src = self.proxy.mapToSource(index)
        g = self.model.get_group(src.row())
        if g is not None:
            self.groupActivated.emit(g)

    def set_groups(self, groups: tuple[GroupStats, ...] | list[GroupStats], *, is_new_analysis: bool) -> None:
        # Preserve selected country UID across updates; reset safely if missing in new analysis
        prev_country = self.cmb_country.currentData() if self.cmb_country is not None else ALL_COUNTRIES_TOKEN
        self.model.set_groups(groups)

        if self.cmb_country is not None:
            self._populate_countries(groups, prev_country=prev_country, is_new_analysis=is_new_analysis)

        # Missing metadata banner: show when non-empty and every group is Unknown
        if self._missing_meta_key is not None and groups:
            all_unk = all(g.key == UNKNOWN_KEY or g.label == "Unknown" for g in groups)
            self.lbl_missing_meta.setVisible(all_unk)
        else:
            self.lbl_missing_meta.setVisible(False)

        self._apply_proxy_filters()

    def _populate_countries(
        self,
        groups: tuple[GroupStats, ...] | list[GroupStats],
        *,
        prev_country,
        is_new_analysis: bool,
    ) -> None:
        assert self.cmb_country is not None
        seen: dict[str | int, str] = {}
        for g in groups:
            ck = g.country_key if g.country_key is not None else UNKNOWN_KEY
            if ck not in seen:
                if ck == UNKNOWN_KEY or g.country_label == "Unknown" or not g.country_label:
                    seen[ck] = tr(self._lang, "ga_unknown")
                else:
                    seen[ck] = g.country_label

        sorted_items = sorted(seen.items(), key=lambda kv: (kv[0] == UNKNOWN_KEY, tr_fold(kv[1])))
        self.cmb_country.blockSignals(True)
        self.cmb_country.clear()
        self.cmb_country.addItem(tr(self._lang, "ga_flt_all_countries"), ALL_COUNTRIES_TOKEN)
        for ck, clbl in sorted_items:
            self.cmb_country.addItem(clbl, ck)

        # Restore previous UID selection if still valid; on new analysis safely reset to ALL if gone
        target_idx = 0
        if prev_country is not None and prev_country != ALL_COUNTRIES_TOKEN:
            for i in range(self.cmb_country.count()):
                if self.cmb_country.itemData(i) == prev_country:
                    target_idx = i
                    break
            else:
                target_idx = 0 if is_new_analysis else 0
        self.cmb_country.setCurrentIndex(target_idx)
        self.cmb_country.blockSignals(False)

    def _on_filter_changed(self, *_args) -> None:
        self._apply_proxy_filters()

    def _apply_proxy_filters(self) -> None:
        ck = self.cmb_country.currentData() if self.cmb_country is not None else ALL_COUNTRIES_TOKEN
        if ck is None:
            ck = ALL_COUNTRIES_TOKEN
        self.proxy.set_filter_params(
            search_text=self.ed_search.text(),
            min_players=self.sp_min.value(),
            country_key=ck,
        )
        self._refresh_count_label()

    def _refresh_count_label(self) -> None:
        shown = self.proxy.rowCount()
        total = self.model.rowCount()
        self.lbl_count.setText(
            tr(
                self._lang,
                "ga_flt_showing",
                shown=fmt_int(shown, self._lang),
                total=fmt_int(total, self._lang),
            )
        )

    def clear_filters(self) -> None:
        self.ed_search.blockSignals(True)
        self.sp_min.blockSignals(True)
        self.ed_search.clear()
        self.sp_min.setValue(0)
        self.ed_search.blockSignals(False)
        self.sp_min.blockSignals(False)
        if self.cmb_country is not None:
            self.cmb_country.blockSignals(True)
            self.cmb_country.setCurrentIndex(0)
            self.cmb_country.blockSignals(False)
        self._apply_proxy_filters()

    def retranslate(self, lang: str) -> None:
        self._lang = lang
        t = lambda k: tr(lang, k)
        self.lbl_title.setText(t(self._title_key))
        self.ed_search.setPlaceholderText(t(self._search_ph_key))
        self.lbl_min.setText(t("ga_flt_min_players"))
        self.btn_clear.setText(t("ga_flt_clear"))
        self.btn_view_players.setText(t("ga_btn_view_players"))
        self.table.setToolTip(t("ga_tbl_dblclick_tip"))
        if self._missing_meta_key is not None:
            self.lbl_missing_meta.setText(t(self._missing_meta_key))
        if self.lbl_country is not None and self.cmb_country is not None:
            self.lbl_country.setText(t("ga_flt_country"))
            prev_ck = self.cmb_country.currentData()
            self.cmb_country.blockSignals(True)
            if self.cmb_country.count() > 0:
                self.cmb_country.setItemText(0, t("ga_flt_all_countries"))
                for i in range(1, self.cmb_country.count()):
                    if self.cmb_country.itemData(i) == UNKNOWN_KEY:
                        self.cmb_country.setItemText(i, t("ga_unknown"))
            # Keep exact selected country
            if prev_ck is not None:
                for i in range(self.cmb_country.count()):
                    if self.cmb_country.itemData(i) == prev_ck:
                        self.cmb_country.setCurrentIndex(i)
                        break
            self.cmb_country.blockSignals(False)
        self.model.set_language(lang)
        self._refresh_count_label()


def _make_kpi_card() -> tuple[QFrame, QLabel, QLabel]:
    frame = QFrame()
    frame.setObjectName("Card")
    lay = QVBoxLayout(frame)
    lay.setContentsMargins(10, 8, 10, 8)
    lay.setSpacing(2)
    lbl_t = QLabel("")
    lbl_t.setObjectName("KpiTitle")
    lbl_v = QLabel("-")
    lbl_v.setObjectName("KpiValue")
    lbl_v.setStyleSheet("font-size: 17px;")
    lay.addWidget(lbl_t)
    lay.addWidget(lbl_v)
    return frame, lbl_t, lbl_v


def _make_simple_group_table_view(model: GroupStatsTableModel) -> tuple[QTableView, GroupStatsFilterProxyModel]:
    proxy = GroupStatsFilterProxyModel(model)
    proxy.setSourceModel(model)
    tv = QTableView()
    tv.setModel(proxy)
    tv.setSortingEnabled(True)
    tv.setAlternatingRowColors(True)
    tv.setSelectionBehavior(QTableView.SelectRows)
    tv.setSelectionMode(QTableView.SingleSelection)
    tv.setItemDelegate(_NoFocusDelegate(tv))
    tv.verticalHeader().setVisible(False)
    tv.verticalHeader().setDefaultSectionSize(25)
    hdr = tv.horizontalHeader()
    hdr.setSectionResizeMode(0, QHeaderView.Stretch)
    for c in range(1, len(GROUP_COL_KEYS)):
        hdr.setSectionResizeMode(c, QHeaderView.ResizeToContents)
    return tv, proxy


class GlobalAnalysisTab(QWidget):
    """Main Tab #3: Global Potential Analysis with 5 segmented sub-views & 8-group drill-down."""

    drillDownRequested = Signal(object, object, int)  # (PlayerFilterCriteria, source_spec, analysis_generation)

    SUB_KEYS: tuple[str, ...] = (
        "ga_sub_overview",
        "ga_sub_ca",
        "ga_sub_potential",
        "ga_sub_demographics",
        "ga_sub_geography",
        "ga_sub_leagues_clubs",
    )

    def __init__(self, lang: str = "tr", parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._lang = lang
        self._summary: GlobalAnalysisSummary | None = None
        self._ca_summary: dict | None = None
        self._ca_mode_label: str = ""
        self._ca_period_label: str = ""
        self._protective_balance = None
        self._pkg_key: str | None = None
        self._season_span: str = "-"
        self._analysis_date: date | None = None
        self._analysis_generation: int = 0
        self._is_stale: bool = False
        self._is_updating: bool = False

        root = QVBoxLayout(self)
        root.setContentsMargins(10, 10, 10, 10)
        root.setSpacing(8)

        # Outer stack: 0 = Empty/Stale state, 1 = Active analysis workspace
        self._outer_stack = QStackedWidget()
        root.addWidget(self._outer_stack)

        # --- Page 0: Empty / Stale State ---
        empty_page = QWidget()
        el = QVBoxLayout(empty_page)
        el.addStretch(1)
        empty_card = QFrame()
        empty_card.setObjectName("Card")
        empty_card.setMinimumWidth(460)
        empty_card.setMaximumWidth(680)
        empty_card.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Minimum)
        ecl = QVBoxLayout(empty_card)
        ecl.setContentsMargins(24, 24, 24, 24)
        ecl.setSpacing(10)
        self.lbl_empty_title = QLabel()
        self.lbl_empty_title.setAlignment(Qt.AlignCenter)
        self.lbl_empty_title.setStyleSheet("font-size: 16px; font-weight: 700; color: #EF3340; background: transparent;")
        self.lbl_empty_body = QLabel()
        self.lbl_empty_body.setAlignment(Qt.AlignCenter)
        self.lbl_empty_body.setWordWrap(True)
        self.lbl_empty_body.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Minimum)
        self.lbl_empty_body.setObjectName("MutedLabel")
        ecl.addWidget(self.lbl_empty_title)
        ecl.addWidget(self.lbl_empty_body)
        el.addWidget(empty_card, 0, Qt.AlignHCenter)
        el.addStretch(1)
        self._outer_stack.addWidget(empty_page)

        # --- Page 1: Active Global Analysis Workspace ---
        active_page = QWidget()
        al = QVBoxLayout(active_page)
        al.setContentsMargins(0, 0, 0, 0)
        al.setSpacing(8)

        # Context & Preview-only Notice Header
        ctx_banner = QFrame()
        ctx_banner.setObjectName("PreviewNoticeBanner")
        cbl = QVBoxLayout(ctx_banner)
        cbl.setContentsMargins(10, 6, 10, 6)
        cbl.setSpacing(4)

        top_ctx_row = QHBoxLayout()
        top_ctx_row.setSpacing(16)
        self.lbl_ctx_pkg = QLabel()
        self.lbl_ctx_pkg.setStyleSheet("background: transparent; font-weight: 700;")
        self.lbl_ctx_scope = QLabel()
        self.lbl_ctx_scope.setStyleSheet("background: transparent; font-weight: 600; color: #C6C6CE;")
        self.lbl_ctx_date = QLabel()
        self.lbl_ctx_date.setStyleSheet("background: transparent; font-weight: 600; color: #C6C6CE;")
        self.lbl_updating = QLabel()
        self.lbl_updating.setStyleSheet("background: transparent; font-weight: 700; color: #F59E0B;")
        self.lbl_updating.setVisible(False)
        top_ctx_row.addWidget(self.lbl_ctx_pkg)
        top_ctx_row.addWidget(self.lbl_ctx_scope)
        top_ctx_row.addWidget(self.lbl_ctx_date)
        top_ctx_row.addStretch(1)
        top_ctx_row.addWidget(self.lbl_updating)
        cbl.addLayout(top_ctx_row)

        self.lbl_preview_notice = QLabel()
        self.lbl_preview_notice.setWordWrap(True)
        self.lbl_preview_notice.setStyleSheet("background: transparent; color: #E5A0A5; font-size: 12px;")
        cbl.addWidget(self.lbl_preview_notice)
        al.addWidget(ctx_banner)

        # Segmented Sub-Navigation Bar (visually distinct from main QTabWidget)
        sub_nav_bar = QFrame()
        sub_nav_bar.setObjectName("SubNavBar")
        snl = QHBoxLayout(sub_nav_bar)
        snl.setContentsMargins(4, 2, 4, 2)
        snl.setSpacing(6)
        self._sub_btn_group = QButtonGroup(self)
        self._sub_btn_group.setExclusive(True)
        self.sub_buttons: list[QPushButton] = []
        for idx, key in enumerate(self.SUB_KEYS):
            btn = QPushButton()
            btn.setObjectName("SubNavBtn")
            btn.setCheckable(True)
            btn.setCursor(Qt.PointingHandCursor)
            self._sub_btn_group.addButton(btn, idx)
            self.sub_buttons.append(btn)
            snl.addWidget(btn)
        snl.addStretch(1)
        self.sub_buttons[0].setChecked(True)
        self._sub_btn_group.idClicked.connect(self._on_sub_section_selected)
        al.addWidget(sub_nav_bar)

        # Sub-pages Stack (5 sub-sections)
        self.sub_stack = QStackedWidget()
        al.addWidget(self.sub_stack, 1)

        self._build_sub_overview()
        self._build_sub_ca()
        self._build_sub_potential()
        self._build_sub_demographics()
        self._build_sub_geography()
        self._build_sub_leagues_clubs()

        self._outer_stack.addWidget(active_page)
        self._outer_stack.setCurrentIndex(0)

        self.retranslate(lang)

    # ------------------------------------------------------------------
    # Sub-section 1: Overview / Genel Bakış
    # ------------------------------------------------------------------
    def _build_sub_overview(self) -> None:
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.NoFrame)
        page = QWidget()
        lay = QVBoxLayout(page)
        lay.setContentsMargins(2, 4, 2, 4)
        lay.setSpacing(10)

        self._kpi_titles: dict[str, QLabel] = {}
        self._kpi_values: dict[str, QLabel] = {}
        kpi_keys = [
            "ga_kpi_readable",
            "ga_kpi_valid_capa",
            "ga_kpi_eval_skip",
            "ga_kpi_prop_chg",
            "ga_kpi_excluded",
            "ga_kpi_included",
            "ga_kpi_mean_ca",
            "ga_kpi_mean_pa_cur",
            "ga_kpi_mean_pa_prop",
            "ga_kpi_up_dn_unch",
            "ga_kpi_gained_lost",
            "ga_kpi_net_pa",
        ]
        grid = QGridLayout()
        grid.setSpacing(8)
        for i, key in enumerate(kpi_keys):
            frame, lbl_t, lbl_v = _make_kpi_card()
            self._kpi_titles[key] = lbl_t
            self._kpi_values[key] = lbl_v
            grid.addWidget(frame, i // 4, i % 4)
        lay.addLayout(grid)

        # Compact horizontal charts row
        charts_row = QHBoxLayout()
        charts_row.setSpacing(10)
        self.chart_overview_prop = StackedProportionBarWidget("")
        self.chart_overview_pa = HorizontalComparisonBarWidget("")
        charts_row.addWidget(self.chart_overview_prop, 3)
        charts_row.addWidget(self.chart_overview_pa, 2)
        lay.addLayout(charts_row)

        # Compact Protective Balance transparency card (fmde_v2.2)
        self.bal_card = QFrame()
        self.bal_card.setObjectName("Card")
        bl = QVBoxLayout(self.bal_card)
        bl.setContentsMargins(12, 8, 12, 8)
        bl.setSpacing(3)
        self.lbl_bal_title = QLabel()
        self.lbl_bal_title.setStyleSheet("font-weight: 700; color: #EF3340; font-size: 12px; background: transparent;")
        self.lbl_bal_body = QLabel()
        self.lbl_bal_body.setWordWrap(True)
        self.lbl_bal_body.setStyleSheet("color: #D0D0D8; font-size: 12px; background: transparent;")
        bl.addWidget(self.lbl_bal_title)
        bl.addWidget(self.lbl_bal_body)
        lay.addWidget(self.bal_card)
        lay.addStretch(1)

        scroll.setWidget(page)
        self.sub_stack.addWidget(scroll)

    # ------------------------------------------------------------------
    # Sub-section 2: Potential / Potansiyel
    # ------------------------------------------------------------------
    def _build_sub_ca(self) -> None:
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        page = QWidget()
        lay = QVBoxLayout(page)
        lay.setSpacing(10)

        self.lbl_ga_ca_banner = QLabel()
        self.lbl_ga_ca_banner.setObjectName("MutedLabel")
        self.lbl_ga_ca_banner.setWordWrap(True)
        lay.addWidget(self.lbl_ga_ca_banner)

        kpi_grid = QGridLayout()
        self._ga_ca_kpi_t: dict[str, QLabel] = {}
        self._ga_ca_kpi_v: dict[str, QLabel] = {}
        ca_k_keys = [
            "ga_ca_mean", "ga_ca_eval", "ga_ca_up", "ga_ca_down",
            "ga_ca_unch", "ga_ca_gained_lost", "ga_ca_net", "ga_ca_db_eff",
        ]
        for idx, k in enumerate(ca_k_keys):
            card, lt, lv = _make_kpi_card()
            self._ga_ca_kpi_t[k] = lt
            self._ga_ca_kpi_v[k] = lv
            kpi_grid.addWidget(card, idx // 4, idx % 4)
        lay.addLayout(kpi_grid)

        self.chart_ga_ca_dist = BarChartWidget("")
        self.chart_ga_ca_dist.setMinimumHeight(210)
        lay.addWidget(self.chart_ga_ca_dist)

        tbl_row = QHBoxLayout()
        self.tbl_ga_ca_age = QTableWidget(0, 4)
        self.tbl_ga_ca_age.setEditTriggers(QTableWidget.NoEditTriggers)
        self.tbl_ga_ca_age.verticalHeader().setVisible(False)
        self.tbl_ga_ca_age.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
        self.tbl_ga_ca_age.setMinimumHeight(225)

        elite_col = QVBoxLayout()
        self.tbl_ga_ca_elite = QTableWidget(0, 5)
        self.tbl_ga_ca_elite.setEditTriggers(QTableWidget.NoEditTriggers)
        self.tbl_ga_ca_elite.verticalHeader().setVisible(False)
        self.tbl_ga_ca_elite.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
        self.tbl_ga_ca_elite.setMinimumHeight(170)
        self.lbl_ga_ca_elite_note = QLabel()
        self.lbl_ga_ca_elite_note.setObjectName("MutedLabel")
        self.lbl_ga_ca_elite_note.setWordWrap(True)
        elite_col.addWidget(self.tbl_ga_ca_elite, 1)
        elite_col.addWidget(self.lbl_ga_ca_elite_note)

        tbl_row.addWidget(self.tbl_ga_ca_age, 1)
        tbl_row.addLayout(elite_col, 1)
        lay.addLayout(tbl_row)
        lay.addStretch(1)
        scroll.setWidget(page)
        self.sub_stack.addWidget(scroll)

    def set_ca_summary(self, ca_summary: dict | None, *, mode_label: str = "", period_label: str = "") -> None:
        self._ca_summary = ca_summary if ca_summary else None
        self._ca_mode_label = mode_label
        self._ca_period_label = period_label
        self._render_ga_ca()

    def _render_ga_ca(self) -> None:
        t = lambda k, **kw: tr(self._lang, k, **kw)
        for k, lbl in self._ga_ca_kpi_t.items():
            lbl.setText(t(k))
        self.tbl_ga_ca_age.setHorizontalHeaderLabels([t("rep_age_hdr"), t("rep_cnt_hdr"), t("rep_up_dn_hdr"), t("ca_rep_mean_hdr")])
        self.tbl_ga_ca_elite.setHorizontalHeaderLabels([t("ca_rep_elite_hdr"), t("rep_cnt_hdr"), t("rep_up_dn_hdr"), t("ca_rep_mean_hdr"), t("ca_rep_minmax_hdr")])
        self.lbl_ga_ca_elite_note.setText(t("ga_ca_elite_nested_note"))
        cs = self._ca_summary
        if not cs:
            self.lbl_ga_ca_banner.setText(t("ga_ca_inactive_hint"))
            for lv in self._ga_ca_kpi_v.values():
                lv.setText("-")
            self.chart_ga_ca_dist.set_data([], t("ga_ca_chart_title"))
            self.tbl_ga_ca_age.setRowCount(0)
            self.tbl_ga_ca_elite.setRowCount(0)
            return

        self.lbl_ga_ca_banner.setText(
            t("ga_ca_active_banner", mode=self._ca_mode_label or "-", period=self._ca_period_label or "-", pa_cap=fmt_int(cs.get("pa_ceiling_capped", 0), self._lang))
        )
        self._ga_ca_kpi_v["ga_ca_mean"].setText(
            f"{fmt_float(cs.get('world_mean_ca_before', 0.0), 2, self._lang)} → {fmt_float(cs.get('world_mean_ca_after', 0.0), 2, self._lang)}"
        )
        self._ga_ca_kpi_v["ga_ca_eval"].setText(fmt_int(cs.get("evaluated", 0), self._lang))
        self._ga_ca_kpi_v["ga_ca_up"].setText(fmt_int(cs.get("up", 0), self._lang))
        self._ga_ca_kpi_v["ga_ca_down"].setText(fmt_int(cs.get("down", 0), self._lang))
        self._ga_ca_kpi_v["ga_ca_unch"].setText(fmt_int(cs.get("unchanged", 0), self._lang))
        self._ga_ca_kpi_v["ga_ca_gained_lost"].setText(
            f"+{fmt_int(cs.get('total_gained', 0), self._lang)} / -{fmt_int(cs.get('total_lost', 0), self._lang)}"
        )
        net = int(cs.get("net_ca", 0))
        self._ga_ca_kpi_v["ga_ca_net"].setText(f"{net:+d}")
        db_txt = (
            f"{t('lbl_on')} ({fmt_float(cs.get('db_balance_scale_pos', 1.0), 3, self._lang)})"
            if cs.get("db_balance_enabled")
            else t("lbl_off")
        )
        self._ga_ca_kpi_v["ga_ca_db_eff"].setText(db_txt)

        items = []
        for k_str, cnt in (cs.get("freq") or {}).items():
            d = int(k_str)
            if d == 0 or cnt == 0:
                continue
            col = "#22C55E" if d > 0 else "#EF3340"
            items.append((f"{d:+d}", float(cnt), col))
        self.chart_ga_ca_dist.set_data(items, t("ga_ca_chart_title"))

        age_rows = cs.get("by_age") or []
        self.tbl_ga_ca_age.setRowCount(len(age_rows))
        for r_i, row in enumerate(age_rows):
            for c_i, val in enumerate([row["group"], fmt_int(row["n"], self._lang), f"{row['up']} / {row['down']}", fmt_float(row["mean"], 3, self._lang)]):
                self.tbl_ga_ca_age.setItem(r_i, c_i, QTableWidgetItem(val))

        el_rows = cs.get("by_elite") or []
        self.tbl_ga_ca_elite.setRowCount(len(el_rows))
        for r_i, row in enumerate(el_rows):
            for c_i, val in enumerate([row["group"], fmt_int(row["n"], self._lang), f"{row['up']} / {row['down']}", fmt_float(row["mean"], 3, self._lang), f"{row['min']:+d} / {row['max']:+d}"]):
                self.tbl_ga_ca_elite.setItem(r_i, c_i, QTableWidgetItem(val))

    def _build_sub_potential(self) -> None:
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.NoFrame)
        page = QWidget()
        lay = QVBoxLayout(page)
        lay.setContentsMargins(2, 4, 2, 4)
        lay.setSpacing(10)

        self.chart_pa_dist = GroupedBarChartWidget("")
        self.chart_pa_dist.setMinimumHeight(260)
        self.chart_pa_dist.barClicked.connect(self._on_pa_bucket_bar_clicked)
        lay.addWidget(self.chart_pa_dist)

        elite_row = QHBoxLayout()
        elite_row.setSpacing(10)
        self.chart_elite = GroupedBarChartWidget("")
        self.chart_elite.setMinimumHeight(250)
        self.chart_elite.barClicked.connect(self._on_elite_bar_clicked)
        elite_row.addWidget(self.chart_elite, 3)

        elite_right = QVBoxLayout()
        elite_right.setSpacing(6)
        self.tbl_elite = QTableWidget(5, 4)
        self.tbl_elite.setEditTriggers(QTableWidget.NoEditTriggers)
        self.tbl_elite.setAlternatingRowColors(True)
        self.tbl_elite.setSelectionMode(QTableWidget.SingleSelection)
        self.tbl_elite.setSelectionBehavior(QTableWidget.SelectRows)
        self.tbl_elite.setItemDelegate(_NoFocusDelegate(self.tbl_elite))
        self.tbl_elite.verticalHeader().setVisible(False)
        self.tbl_elite.verticalHeader().setDefaultSectionSize(32)
        eh = self.tbl_elite.horizontalHeader()
        eh.setSectionResizeMode(0, QHeaderView.Stretch)
        for c in (1, 2, 3):
            eh.setSectionResizeMode(c, QHeaderView.ResizeToContents)
        self.tbl_elite.setMinimumWidth(310)
        self.tbl_elite.setMaximumHeight(210)
        self.tbl_elite.cellDoubleClicked.connect(self._on_elite_cell_double_clicked)
        self.tbl_elite.itemSelectionChanged.connect(self._sync_elite_buttons)
        elite_right.addWidget(self.tbl_elite)

        elite_btns = QHBoxLayout()
        elite_btns.setSpacing(6)
        self.btn_elite_cur = QPushButton()
        self.btn_elite_cur.setCursor(Qt.PointingHandCursor)
        self.btn_elite_cur.setEnabled(False)
        self.btn_elite_cur.clicked.connect(lambda _c=False: self._on_elite_button_clicked(0))
        self.btn_elite_eff = QPushButton()
        self.btn_elite_eff.setObjectName("PrimaryButton")
        self.btn_elite_eff.setCursor(Qt.PointingHandCursor)
        self.btn_elite_eff.setEnabled(False)
        self.btn_elite_eff.clicked.connect(lambda _c=False: self._on_elite_button_clicked(1))
        elite_btns.addWidget(self.btn_elite_cur)
        elite_btns.addWidget(self.btn_elite_eff)
        elite_right.addLayout(elite_btns)
        elite_row.addLayout(elite_right, 2)
        lay.addLayout(elite_row)
        lay.addStretch(1)

        scroll.setWidget(page)
        self.sub_stack.addWidget(scroll)

    # ------------------------------------------------------------------
    # Sub-section 3: Demographics / Demografi
    # ------------------------------------------------------------------
    def _build_sub_demographics(self) -> None:
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.NoFrame)
        page = QWidget()
        lay = QVBoxLayout(page)
        lay.setContentsMargins(2, 4, 2, 4)
        lay.setSpacing(10)

        charts_row = QHBoxLayout()
        charts_row.setSpacing(10)
        self.chart_age_net = NetDeltaBarChartWidget("")
        self.chart_age_net.setMinimumHeight(215)
        self.chart_age_net.barClicked.connect(self._on_age_bar_clicked)
        self.chart_pos_net = NetDeltaBarChartWidget("")
        self.chart_pos_net.setMinimumHeight(215)
        self.chart_pos_net.barClicked.connect(self._on_pos_bar_clicked)
        charts_row.addWidget(self.chart_age_net, 3)
        charts_row.addWidget(self.chart_pos_net, 2)
        lay.addLayout(charts_row)

        age_hdr = QHBoxLayout()
        self.lbl_tbl_age = QLabel()
        self.lbl_tbl_age.setStyleSheet("font-weight: 700; color: #EF3340; background: transparent;")
        self.btn_age_view = QPushButton()
        self.btn_age_view.setObjectName("PrimaryButton")
        self.btn_age_view.setCursor(Qt.PointingHandCursor)
        self.btn_age_view.setEnabled(False)
        self.btn_age_view.clicked.connect(self._on_age_view_clicked)
        age_hdr.addWidget(self.lbl_tbl_age)
        age_hdr.addStretch(1)
        age_hdr.addWidget(self.btn_age_view)
        lay.addLayout(age_hdr)
        self.model_age = GroupStatsTableModel(self._lang, parent=self)
        self.tbl_age, self.proxy_age = _make_simple_group_table_view(self.model_age)
        self.tbl_age.setMinimumHeight(195)
        self.tbl_age.doubleClicked.connect(self._on_age_table_double_clicked)
        self.tbl_age.selectionModel().selectionChanged.connect(self._sync_demo_buttons)
        lay.addWidget(self.tbl_age)

        pos_hdr = QHBoxLayout()
        self.lbl_tbl_pos = QLabel()
        self.lbl_tbl_pos.setStyleSheet("font-weight: 700; color: #EF3340; background: transparent;")
        self.btn_pos_view = QPushButton()
        self.btn_pos_view.setObjectName("PrimaryButton")
        self.btn_pos_view.setCursor(Qt.PointingHandCursor)
        self.btn_pos_view.setEnabled(False)
        self.btn_pos_view.clicked.connect(self._on_pos_view_clicked)
        pos_hdr.addWidget(self.lbl_tbl_pos)
        pos_hdr.addStretch(1)
        pos_hdr.addWidget(self.btn_pos_view)
        lay.addLayout(pos_hdr)
        self.model_pos = GroupStatsTableModel(self._lang, localize_positions=True, parent=self)
        self.tbl_pos, self.proxy_pos = _make_simple_group_table_view(self.model_pos)
        self.tbl_pos.setMinimumHeight(155)
        self.tbl_pos.doubleClicked.connect(self._on_pos_table_double_clicked)
        self.tbl_pos.selectionModel().selectionChanged.connect(self._sync_demo_buttons)
        lay.addWidget(self.tbl_pos)

        scroll.setWidget(page)
        self.sub_stack.addWidget(scroll)

    # ------------------------------------------------------------------
    # Sub-section 4: Geography / Coğrafya
    # ------------------------------------------------------------------
    def _build_sub_geography(self) -> None:
        page = QWidget()
        lay = QVBoxLayout(page)
        lay.setContentsMargins(2, 4, 2, 4)
        lay.setSpacing(6)

        self.lbl_geo_note = QLabel()
        self.lbl_geo_note.setObjectName("MutedLabel")
        self.lbl_geo_note.setWordWrap(True)
        lay.addWidget(self.lbl_geo_note)

        splitter = QSplitter(Qt.Vertical)
        self.panel_nat = FilterableGroupTablePanel(
            title_key="ga_tbl_nat_title",
            search_placeholder_key="ga_flt_search_country",
            with_country_filter=False,
            missing_meta_key="ga_meta_missing_geo",
            lang=self._lang,
            parent=self,
        )
        self.panel_cc = FilterableGroupTablePanel(
            title_key="ga_tbl_cc_title",
            search_placeholder_key="ga_flt_search_country",
            with_country_filter=False,
            missing_meta_key="ga_meta_missing_geo",
            lang=self._lang,
            parent=self,
        )
        self.panel_nat.groupActivated.connect(self._on_nation_group_activated)
        self.panel_cc.groupActivated.connect(self._on_club_country_group_activated)
        # Compatibility aliases
        self.model_nat = self.panel_nat.model
        self.tbl_nat = self.panel_nat.table
        self.model_cc = self.panel_cc.model
        self.tbl_cc = self.panel_cc.table

        splitter.addWidget(self.panel_nat)
        splitter.addWidget(self.panel_cc)
        splitter.setSizes([320, 320])
        lay.addWidget(splitter, 1)

        self.sub_stack.addWidget(page)

    # ------------------------------------------------------------------
    # Sub-section 5: Leagues & Clubs / Ligler ve Kulüpler
    # ------------------------------------------------------------------
    def _build_sub_leagues_clubs(self) -> None:
        page = QWidget()
        lay = QVBoxLayout(page)
        lay.setContentsMargins(2, 4, 2, 4)
        lay.setSpacing(6)

        self.lbl_lc_note = QLabel()
        self.lbl_lc_note.setObjectName("MutedLabel")
        self.lbl_lc_note.setWordWrap(True)
        lay.addWidget(self.lbl_lc_note)

        splitter = QSplitter(Qt.Vertical)
        self.panel_league = FilterableGroupTablePanel(
            title_key="ga_tbl_league_title",
            search_placeholder_key="ga_flt_search_league",
            with_country_filter=True,
            missing_meta_key="ga_meta_missing_league",
            lang=self._lang,
            parent=self,
        )
        self.panel_club = FilterableGroupTablePanel(
            title_key="ga_tbl_club_title",
            search_placeholder_key="ga_flt_search_club",
            with_country_filter=True,
            missing_meta_key=None,
            lang=self._lang,
            parent=self,
        )
        self.panel_league.groupActivated.connect(self._on_league_group_activated)
        self.panel_club.groupActivated.connect(self._on_club_group_activated)
        # Compatibility aliases
        self.model_league = self.panel_league.model
        self.tbl_league = self.panel_league.table
        self.model_club = self.panel_club.model
        self.tbl_club = self.panel_club.table

        splitter.addWidget(self.panel_league)
        splitter.addWidget(self.panel_club)
        splitter.setSizes([320, 320])
        lay.addWidget(splitter, 1)

        self.sub_stack.addWidget(page)

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------
    def _on_sub_section_selected(self, idx: int) -> None:
        if 0 <= idx < self.sub_stack.count():
            self.sub_stack.setCurrentIndex(idx)

    def current_sub_index(self) -> int:
        return self.sub_stack.currentIndex()

    def set_sub_index(self, idx: int) -> None:
        if 0 <= idx < len(self.sub_buttons):
            self.sub_buttons[idx].setChecked(True)
            self.sub_stack.setCurrentIndex(idx)

    def set_updating(self, updating: bool) -> None:
        self._is_updating = updating
        self.lbl_updating.setVisible(updating)
        self._sync_drilldown_enabled()

    def clear_analysis(self, *, stale: bool = False) -> None:
        """Clear displayed statistics and switch to empty/stale state."""
        self._summary = None
        self._protective_balance = None
        self._pkg_key = None
        self._season_span = "-"
        self._analysis_date = None
        self._is_stale = stale
        self._is_updating = False
        self.lbl_updating.setVisible(False)
        self.model_age.set_groups([])
        self.model_pos.set_groups([])
        for panel in (self.panel_nat, self.panel_cc, self.panel_league, self.panel_club):
            panel.set_groups([], is_new_analysis=True)
        self._outer_stack.setCurrentIndex(0)
        self._refresh_empty_texts()
        self._sync_drilldown_enabled()

    def set_summary(
        self,
        summary: GlobalAnalysisSummary,
        *,
        package_code: str,
        season_span: str,
        analysis_date: date | None,
        is_new_analysis: bool = True,
        protective_balance=None,
        analysis_generation: int | None = None,
    ) -> None:
        """Update all 5 sub-sections from a fresh `GlobalAnalysisSummary`."""
        self._summary = summary
        if analysis_generation is not None:
            self._analysis_generation = int(analysis_generation)
        if protective_balance is not None or is_new_analysis:
            self._protective_balance = protective_balance
        self._pkg_key = package_code
        self._season_span = season_span
        self._analysis_date = analysis_date
        self._is_stale = False
        self._is_updating = False
        self.lbl_updating.setVisible(False)
        self._outer_stack.setCurrentIndex(1)
        self._render_summary(is_new_analysis=is_new_analysis)
        self._sync_drilldown_enabled()

    # ------------------------------------------------------------------
    # FMAE-013.4 — 8-Group Drill-Down Handlers (Async & Generation Safe)
    # ------------------------------------------------------------------
    def _can_drill_down(self) -> bool:
        return (self._summary is not None) and (not self._is_stale) and (not self._is_updating)

    def _sync_drilldown_enabled(self) -> None:
        ok = self._can_drill_down()
        hint = tr(self._lang, "ga_chart_click_hint")
        for ch in (self.chart_pa_dist, self.chart_elite, self.chart_age_net, self.chart_pos_net):
            ch.set_clickable(ok, hint=hint)
        for panel in (self.panel_nat, self.panel_cc, self.panel_league, self.panel_club):
            panel.set_drilldown_enabled(ok)
        self._sync_elite_buttons()
        self._sync_demo_buttons()

    def _sync_elite_buttons(self) -> None:
        ok = self._can_drill_down() and self.tbl_elite.currentRow() >= 0
        self.btn_elite_cur.setEnabled(ok)
        self.btn_elite_eff.setEnabled(ok)

    def _sync_demo_buttons(self, *_args) -> None:
        ok = self._can_drill_down()
        self.btn_age_view.setEnabled(ok and self.tbl_age.currentIndex().isValid())
        self.btn_pos_view.setEnabled(ok and self.tbl_pos.currentIndex().isValid())

    def _emit_drill_down(self, criteria: PlayerFilterCriteria, source_spec: dict) -> None:
        if not self._can_drill_down():
            return
        self.drillDownRequested.emit(criteria, source_spec, self._analysis_generation)

    def _on_pa_bucket_bar_clicked(self, cat_idx: int, series_idx: int) -> None:
        if not self._can_drill_down() or not (0 <= cat_idx < len(PA_BUCKET_LABELS)):
            return
        bucket = PA_BUCKET_LABELS[cat_idx]
        lo, hi = _PA_BUCKET_BOUNDS[cat_idx]
        if series_idx == 0:
            crit = PlayerFilterCriteria(current_pa_min=lo, current_pa_max=hi, require_valid_capa=True)
            spec = {"kind": "pa_cur", "bucket": bucket}
        else:
            crit = PlayerFilterCriteria(effective_pa_min=lo, effective_pa_max=hi, require_valid_capa=True)
            spec = {"kind": "pa_eff", "bucket": bucket}
        self._emit_drill_down(crit, spec)

    def _drill_elite(self, row_idx: int, series_idx: int) -> None:
        if not self._can_drill_down() or not (0 <= row_idx < len(ELITE_THRESHOLDS)):
            return
        thr = ELITE_THRESHOLDS[row_idx]
        bucket = "200" if thr == 200 else f"{thr}+"
        hi = 200 if thr == 200 else None
        if series_idx == 0:
            crit = PlayerFilterCriteria(current_pa_min=thr, current_pa_max=hi, require_valid_capa=True)
            spec = {"kind": "elite_cur", "bucket": bucket}
        else:
            crit = PlayerFilterCriteria(effective_pa_min=thr, effective_pa_max=hi, require_valid_capa=True)
            spec = {"kind": "elite_eff", "bucket": bucket}
        self._emit_drill_down(crit, spec)

    def _on_elite_bar_clicked(self, cat_idx: int, series_idx: int) -> None:
        self._drill_elite(cat_idx, series_idx)

    def _on_elite_cell_double_clicked(self, row: int, col: int) -> None:
        # Col 1 = Current PA; Col 2 (and Col 0/3 default) = Proposed / Effective PA
        self._drill_elite(row, 0 if col == 1 else 1)

    def _on_elite_button_clicked(self, series_idx: int) -> None:
        row = self.tbl_elite.currentRow()
        if row >= 0:
            self._drill_elite(row, series_idx)

    def _drill_age_group(self, g: GroupStats) -> None:
        key = str(g.key)
        lo, hi, unk = _AGE_GROUP_BOUNDS.get(key, (None, None, key == "Unknown"))
        crit = PlayerFilterCriteria(age_min=lo, age_max=hi, age_unknown_only=unk)
        self._emit_drill_down(crit, {"kind": "age", "key": key, "is_unknown": unk})

    def _on_age_bar_clicked(self, idx: int) -> None:
        if self._summary is not None and 0 <= idx < len(self._summary.by_age_group):
            self._drill_age_group(self._summary.by_age_group[idx])

    def _on_age_table_double_clicked(self, index: QModelIndex) -> None:
        if index.isValid():
            g = self.model_age.get_group(self.proxy_age.mapToSource(index).row())
            if g is not None:
                self._drill_age_group(g)

    def _on_age_view_clicked(self) -> None:
        idx = self.tbl_age.currentIndex()
        if idx.isValid():
            self._on_age_table_double_clicked(idx)

    def _drill_pos_group(self, g: GroupStats) -> None:
        key = str(g.key)
        crit = PlayerFilterCriteria(pos_group=key)
        self._emit_drill_down(crit, {"kind": "pos", "key": key, "is_unknown": key == "Unknown"})

    def _on_pos_bar_clicked(self, idx: int) -> None:
        if self._summary is not None and 0 <= idx < len(self._summary.by_position):
            self._drill_pos_group(self._summary.by_position[idx])

    def _on_pos_table_double_clicked(self, index: QModelIndex) -> None:
        if index.isValid():
            g = self.model_pos.get_group(self.proxy_pos.mapToSource(index).row())
            if g is not None:
                self._drill_pos_group(g)

    def _on_pos_view_clicked(self) -> None:
        idx = self.tbl_pos.currentIndex()
        if idx.isValid():
            self._on_pos_table_double_clicked(idx)

    def _on_nation_group_activated(self, g: GroupStats) -> None:
        crit = PlayerFilterCriteria(nation_key=g.key)
        self._emit_drill_down(crit, {"kind": "nation", "label": g.label, "is_unknown": g.key == UNKNOWN_KEY})

    def _on_club_country_group_activated(self, g: GroupStats) -> None:
        crit = PlayerFilterCriteria(club_nation_key=g.key)
        self._emit_drill_down(crit, {"kind": "club_nation", "label": g.label, "is_unknown": g.key == UNKNOWN_KEY})

    def _on_league_group_activated(self, g: GroupStats) -> None:
        crit = PlayerFilterCriteria(league_key=g.key)
        self._emit_drill_down(crit, {"kind": "league", "label": g.label, "is_unknown": g.key == UNKNOWN_KEY})

    def _on_club_group_activated(self, g: GroupStats) -> None:
        crit = PlayerFilterCriteria(club_key=g.key)
        self._emit_drill_down(crit, {"kind": "club", "label": g.label, "is_unknown": g.key == UNKNOWN_KEY})

    def retranslate(self, lang: str) -> None:
        """Update all TR/EN labels while preserving summary, filters, sort order, and active sub-section."""
        self._lang = lang
        t = lambda k: tr(lang, k)

        for idx, key in enumerate(self.SUB_KEYS):
            self.sub_buttons[idx].setText(t(key))

        self.lbl_preview_notice.setText(t("ga_banner_preview_only"))
        self.lbl_updating.setText(t("ga_updating"))
        self.lbl_bal_title.setText(t("ga_bal_title"))
        for k, lbl in self._kpi_titles.items():
            lbl.setText(t(k))

        self.tbl_elite.setHorizontalHeaderLabels([
            t("ga_elite_hdr_thr"),
            t("ga_elite_hdr_cur"),
            t("ga_elite_hdr_prop"),
            t("ga_elite_hdr_diff"),
        ])

        self.lbl_tbl_age.setText(t("ga_tbl_age_title"))
        self.lbl_tbl_pos.setText(t("ga_tbl_pos_title"))
        self.btn_elite_cur.setText(t("ga_btn_view_cur_pa"))
        self.btn_elite_eff.setText(t("ga_btn_view_eff_pa"))
        self.btn_age_view.setText(t("ga_btn_view_players"))
        self.btn_pos_view.setText(t("ga_btn_view_players"))
        self.tbl_elite.setToolTip(t("ga_tbl_dblclick_tip"))
        self.tbl_age.setToolTip(t("ga_tbl_dblclick_tip"))
        self.tbl_pos.setToolTip(t("ga_tbl_dblclick_tip"))
        self.lbl_geo_note.setText(t("ga_geo_note"))
        self.lbl_lc_note.setText(t("ga_lc_note"))
        self._sync_drilldown_enabled()

        self.model_age.set_language(lang)
        self.model_pos.set_language(lang)
        for panel in (self.panel_nat, self.panel_cc, self.panel_league, self.panel_club):
            panel.retranslate(lang)

        self._refresh_empty_texts()
        self._render_ga_ca()
        if self._summary is not None:
            self._render_summary(is_new_analysis=False)

    def _refresh_empty_texts(self) -> None:
        t = lambda k: tr(self._lang, k)
        if self._is_stale:
            self.lbl_empty_title.setText(t("ga_stale_title"))
            self.lbl_empty_body.setText(t("ga_stale_body"))
        else:
            self.lbl_empty_title.setText(t("ga_empty_title"))
            self.lbl_empty_body.setText(t("ga_empty_body"))

    def _pos_display_name(self, raw_label: str) -> str:
        if raw_label in _POS_I18N_KEYS:
            return tr(self._lang, _POS_I18N_KEYS[raw_label])
        return tr(self._lang, "ga_unknown")

    def _render_summary(self, *, is_new_analysis: bool) -> None:
        s = self._summary
        if s is None:
            return
        lang = self._lang
        t = lambda k: tr(lang, k)

        pkg_lbl = t(f"pkg_{self._pkg_key}") if self._pkg_key else "-"
        dt_lbl = fmt_date(self._analysis_date, lang) if self._analysis_date else "-"
        self.lbl_ctx_pkg.setText(f"{t('ga_ctx_pkg')} {pkg_lbl}")
        self.lbl_ctx_scope.setText(f"{t('ga_ctx_scope')} {self._season_span}")
        self.lbl_ctx_date.setText(f"{t('ga_ctx_date')} {dt_lbl}")

        # 1. Overview KPIs
        self._kpi_values["ga_kpi_readable"].setText(fmt_int(s.total_readable, lang))
        self._kpi_values["ga_kpi_valid_capa"].setText(fmt_int(s.valid_capa_count, lang))
        self._kpi_values["ga_kpi_eval_skip"].setText(
            f"{fmt_int(s.evaluated_count, lang)} / {fmt_int(s.skipped_count, lang)}"
        )
        self._kpi_values["ga_kpi_prop_chg"].setText(fmt_int(s.proposed_change_count, lang))
        self._kpi_values["ga_kpi_excluded"].setText(fmt_int(s.excluded_count, lang))
        self._kpi_values["ga_kpi_included"].setText(fmt_int(s.included_change_count, lang))
        self._kpi_values["ga_kpi_mean_ca"].setText(fmt_float(s.mean_ca, 2, lang) if s.mean_ca is not None else "-")
        self._kpi_values["ga_kpi_mean_pa_cur"].setText(
            fmt_float(s.mean_old_pa, 2, lang) if s.mean_old_pa is not None else "-"
        )
        self._kpi_values["ga_kpi_mean_pa_prop"].setText(
            fmt_float(s.mean_proposed_pa, 2, lang) if s.mean_proposed_pa is not None else "-"
        )
        self._kpi_values["ga_kpi_up_dn_unch"].setText(
            f"{fmt_int(s.up_count, lang)} / {fmt_int(s.down_count, lang)} / {fmt_int(s.unchanged_count, lang)}"
        )
        self._kpi_values["ga_kpi_gained_lost"].setText(
            f"+{fmt_int(s.total_gained, lang)} / -{fmt_int(s.total_lost, lang)}"
        )
        ns = "+" if s.net_pa > 0 else ("-" if s.net_pa < 0 else "")
        self._kpi_values["ga_kpi_net_pa"].setText(f"{ns}{fmt_int(abs(s.net_pa), lang)}")
        net_col = "#22C55E" if s.net_pa > 0 else ("#EF3340" if s.net_pa < 0 else "#F1F1F3")
        self._kpi_values["ga_kpi_net_pa"].setStyleSheet(f"font-size: 17px; color: {net_col};")

        # Overview horizontal charts
        self.chart_overview_prop.set_data(
            [
                (t("ga_lbl_up"), s.up_count, "#22C55E"),
                (t("ga_lbl_down"), s.down_count, "#EF3340"),
                (t("ga_lbl_unchanged"), s.unchanged_count, "#7A7A86"),
            ],
            total=s.valid_capa_count,
            title=t("ga_chart_overview_chg"),
            subtitle=t("ga_chart_overview_sub"),
            empty_text=t("chart_empty"),
            lang=lang,
        )
        self.chart_overview_pa.set_data(
            gained=s.total_gained,
            lost=s.total_lost,
            title=t("ga_kpi_gained_lost"),
            gained_label=t("ga_lbl_gained"),
            lost_label=t("ga_lbl_lost"),
            net_label=t("ga_kpi_net_pa"),
            empty_text=t("chart_empty"),
            lang=lang,
        )

        # Protective Balance transparency card
        bal = self._protective_balance
        if bal is not None and getattr(bal, "applied", False):
            net_s = f"+{fmt_int(s.net_pa, lang)}" if s.net_pa > 0 else (f"-{fmt_int(-s.net_pa, lang)}" if s.net_pa < 0 else "0")
            self.lbl_bal_body.setText(
                tr(
                    lang,
                    "ga_bal_metrics",
                    pre_g=fmt_int(bal.pre_gained, lang),
                    pre_l=fmt_int(bal.pre_lost, lang),
                    post_l=fmt_int(bal.post_lost, lang),
                    prev=fmt_int(bal.prevented_loss, lang),
                    scale=fmt_float(bal.scale_factor, 3, lang),
                    net=net_s,
                )
            )
        else:
            self.lbl_bal_body.setText(t("ga_bal_not_needed"))

        # 2. Potential (8 PA buckets + Cumulative Elite Thresholds)
        pa_items = [
            (b, float(s.current_pa_distribution.get(b, 0)), float(s.proposed_pa_distribution.get(b, 0)))
            for b in PA_BUCKET_LABELS
        ]
        self.chart_pa_dist.set_data(
            pa_items,
            title=t("ga_chart_pa_dist"),
            subtitle=t("ga_chart_pa_dist_sub"),
            series_a_label=t("ga_series_cur"),
            series_b_label=t("ga_series_prop"),
            empty_text=t("chart_empty"),
            lang=lang,
        )

        elite_keys = ("160+", "170+", "180+", "190+", "200")
        elite_items = [
            (k, float(s.current_elite_counts.get(k, 0)), float(s.proposed_elite_counts.get(k, 0)))
            for k in elite_keys
        ]
        self.chart_elite.set_data(
            elite_items,
            title=t("ga_chart_elite"),
            subtitle=t("ga_chart_elite_sub"),
            series_a_label=t("ga_series_cur"),
            series_b_label=t("ga_series_prop"),
            empty_text=t("chart_empty"),
            lang=lang,
        )
        for row_i, ek in enumerate(elite_keys):
            cur_v = s.current_elite_counts.get(ek, 0)
            prop_v = s.proposed_elite_counts.get(ek, 0)
            diff_v = prop_v - cur_v
            diff_s = f"+{fmt_int(diff_v, lang)}" if diff_v > 0 else (f"-{fmt_int(-diff_v, lang)}" if diff_v < 0 else "0")
            vals = (ek, fmt_int(cur_v, lang), fmt_int(prop_v, lang), diff_s)
            for col_i, txt in enumerate(vals):
                it = QTableWidgetItem(txt)
                if col_i > 0:
                    it.setTextAlignment(Qt.AlignRight | Qt.AlignVCenter)
                if col_i == 3:
                    if diff_v > 0:
                        it.setForeground(QColor("#22C55E"))
                    elif diff_v < 0:
                        it.setForeground(QColor("#EF3340"))
                self.tbl_elite.setItem(row_i, col_i, it)

        # 3. Demographics (Age & Localized Position)
        unk = t("ga_unknown")
        self.chart_age_net.set_data(
            [(unk if g.label == "Unknown" else g.label, float(g.net_pa)) for g in s.by_age_group],
            title=t("ga_chart_age_net"),
            empty_text=t("chart_empty"),
            lang=lang,
        )
        self.chart_pos_net.set_data(
            [(self._pos_display_name(g.label), float(g.net_pa)) for g in s.by_position],
            title=t("ga_chart_pos_net"),
            empty_text=t("chart_empty"),
            lang=lang,
        )
        self.model_age.set_groups(s.by_age_group)
        self.model_pos.set_groups(s.by_position)

        # 4. Geography (Player Nationality & Club Country — independent filterable panels)
        self.panel_nat.set_groups(s.by_nationality, is_new_analysis=is_new_analysis)
        self.panel_cc.set_groups(s.by_club_country, is_new_analysis=is_new_analysis)

        # 5. Leagues & Clubs (independent filterable panels with UID country selectors)
        self.panel_league.set_groups(s.by_current_league, is_new_analysis=is_new_analysis)
        self.panel_club.set_groups(s.by_club, is_new_analysis=is_new_analysis)
