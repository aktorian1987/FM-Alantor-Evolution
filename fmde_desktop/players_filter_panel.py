"""FMAE-013.3 — Compact Advanced Players Filter Panel, Active Chips & Bulk Exclusion Bar.

Strictly consumes `fmde.analytics.player_filter` (`PlayerFilterCriteria`, `FilteredScopeSummary`,
`BulkExclusionPreview`). Preserves FMAE's Alantor red-black aesthetic, keeps the advanced drawer
collapsed by default, debounces text/numeric inputs (180 ms), validates min/max ranges, and
disables bulk actions whenever debounce is pending, ranges are invalid, or metadata is not ready.
"""
from __future__ import annotations

from typing import Iterable

from PySide6.QtCore import Qt, QTimer, Signal
from PySide6.QtGui import QAction
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QCompleter,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMenu,
    QPushButton,
    QSizePolicy,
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
    EXCLUSION_EXCLUDED,
    EXCLUSION_INCLUDED,
    STATUS_ALL,
    STATUS_CHANGED,
    STATUS_DOWN,
    STATUS_SKIPPED,
    STATUS_UNCHANGED,
    STATUS_UP,
    UNKNOWN_KEY,
    AnalyticsPlayerRow,
    BulkExclusionPreview,
    FilteredScopeSummary,
    PlayerFilterCriteria,
    row_club_key,
    row_club_nation_key,
    row_league_key,
    row_nation_key,
    tr_fold,
)
from fmde_desktop.i18n import fmt_int, tr

_POS_ORDER: tuple[str, ...] = ("GK", "DEF", "MID", "ATT", "Unknown")
_POS_I18N: dict[str, str] = {
    "GK": "ga_pos_GK",
    "DEF": "ga_pos_DEF",
    "MID": "ga_pos_MID",
    "ATT": "ga_pos_ATT",
    "Unknown": "ga_unknown",
}


class SearchableKeyCombo(QComboBox):
    """Editable, searchable UID-keyed combo box supporting optional free-text fallback."""

    selectionChanged = Signal(bool)  # True if immediate (dropdown pick), False if typed text

    def __init__(self, *, allow_free_text: bool = False, lang: str = "tr", parent=None) -> None:
        super().__init__(parent)
        self._lang = lang
        self._allow_free_text = allow_free_text
        self._selected_key: str | int | None = None
        self._free_text: str = ""
        self._items_by_key: dict[str | int, str] = {}
        self._label_to_key: dict[str, str | int] = {}

        self.setEditable(True)
        self.setInsertPolicy(QComboBox.NoInsert)
        self.setMinimumWidth(145)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)

        le = self.lineEdit()
        assert le is not None
        le.setClearButtonEnabled(True)
        le.setPlaceholderText(tr(lang, "ph_select_or_search"))
        le.textEdited.connect(self._on_text_edited)
        le.textChanged.connect(self._on_text_changed_programmatic)

        comp = self.completer()
        if comp is not None:
            comp.setCompletionMode(QCompleter.PopupCompletion)
            comp.setFilterMode(Qt.MatchContains)
            comp.setCaseSensitivity(Qt.CaseInsensitive)

        self.activated.connect(self._on_activated)
        self._init_empty_items()

    def _init_empty_items(self) -> None:
        self.blockSignals(True)
        self.clear()
        self.addItem(tr(self._lang, "all_opt"), None)
        self.setCurrentIndex(0)
        if self.lineEdit() is not None:
            self.lineEdit().clear()
        self.blockSignals(False)

    def selected_key(self) -> str | int | None:
        return self._selected_key

    def free_text(self) -> str:
        return self._free_text if (self._allow_free_text and self._selected_key is None) else ""

    def display_for_chip(self) -> str:
        if self._selected_key is not None:
            if self._selected_key == UNKNOWN_KEY:
                return tr(self._lang, "ga_unknown")
            return self._items_by_key.get(self._selected_key, str(self._selected_key))
        return self._free_text

    def set_selected_key(self, key: str | int | None, *, emit: bool = False) -> None:
        self._selected_key = key
        self._free_text = ""
        self.blockSignals(True)
        le = self.lineEdit()
        if key is None:
            self.setCurrentIndex(0)
            if le is not None:
                le.blockSignals(True)
                le.clear()
                le.blockSignals(False)
        else:
            found_idx = -1
            for i in range(self.count()):
                if self.itemData(i) == key:
                    found_idx = i
                    break
            if found_idx >= 0:
                self.setCurrentIndex(found_idx)
                if le is not None:
                    le.blockSignals(True)
                    le.setText(self.itemText(found_idx))
                    le.blockSignals(False)
            else:
                self._selected_key = None
                self.setCurrentIndex(0)
                if le is not None:
                    le.blockSignals(True)
                    le.clear()
                    le.blockSignals(False)
        self.blockSignals(False)
        if emit:
            self.selectionChanged.emit(True)

    def set_free_text(self, text: str, *, emit: bool = False) -> None:
        self._selected_key = None
        self._free_text = text.strip() if self._allow_free_text else ""
        le = self.lineEdit()
        if le is not None:
            le.blockSignals(True)
            le.setText(text)
            le.blockSignals(False)
        if emit:
            self.selectionChanged.emit(False)

    def clear_selection(self, *, emit: bool = False) -> None:
        self.set_selected_key(None, emit=emit)

    def populate_options(
        self,
        key_labels: dict[str | int, str],
        *,
        is_new_analysis: bool,
    ) -> bool:
        """Populate sorted UID options; returns True if an active UID selection was reset."""
        prev_key = self._selected_key
        prev_free = self._free_text
        self._items_by_key = dict(key_labels)
        self._label_to_key = {}

        sorted_items = sorted(
            key_labels.items(),
            key=lambda kv: (kv[0] == UNKNOWN_KEY, tr_fold(kv[1])),
        )

        self.blockSignals(True)
        self.clear()
        self.addItem(tr(self._lang, "all_opt"), None)
        for k, raw_lbl in sorted_items:
            lbl = tr(self._lang, "ga_unknown") if (k == UNKNOWN_KEY or raw_lbl == "Unknown") else raw_lbl
            self.addItem(lbl, k)
            self._label_to_key[tr_fold(lbl)] = k

        le = self.lineEdit()
        was_reset = False
        if prev_key is not None:
            idx = self._find_key_index(prev_key)
            if idx >= 0:
                self.setCurrentIndex(idx)
                if le is not None:
                    le.blockSignals(True)
                    le.setText(self.itemText(idx))
                    le.blockSignals(False)
            else:
                self._selected_key = None
                self.setCurrentIndex(0)
                if le is not None:
                    le.blockSignals(True)
                    le.clear()
                    le.blockSignals(False)
                was_reset = True
        elif prev_free and self._allow_free_text:
            self.setCurrentIndex(0)
            if le is not None:
                le.blockSignals(True)
                le.setText(prev_free)
                le.blockSignals(False)
        else:
            self.setCurrentIndex(0)
            if le is not None:
                le.blockSignals(True)
                le.clear()
                le.blockSignals(False)

        self.blockSignals(False)
        return was_reset

    def _find_key_index(self, key: str | int) -> int:
        for i in range(self.count()):
            if self.itemData(i) == key:
                return i
        return -1

    def _on_activated(self, idx: int) -> None:
        key = self.itemData(idx)
        self._selected_key = key
        self._free_text = ""
        le = self.lineEdit()
        if le is not None and key is None:
            le.blockSignals(True)
            le.clear()
            le.blockSignals(False)
        self.selectionChanged.emit(True)

    def _sync_from_text(self, text: str) -> None:
        s = text.strip()
        all_lbl = tr_fold(tr(self._lang, "all_opt"))
        if not s or tr_fold(s) == all_lbl:
            self._selected_key = None
            self._free_text = ""
            return
        matched_key = self._label_to_key.get(tr_fold(s))
        if matched_key is not None:
            self._selected_key = matched_key
            self._free_text = ""
        elif self._allow_free_text:
            self._selected_key = None
            self._free_text = s
        else:
            self._selected_key = None
            self._free_text = ""

    def _on_text_edited(self, text: str) -> None:
        self._sync_from_text(text)
        self.selectionChanged.emit(False)

    def _on_text_changed_programmatic(self, text: str) -> None:
        # Handles programmatic `ed_club.setText(...)` or clear-button click
        if self.signalsBlocked():
            return
        le = self.lineEdit()
        prev_k, prev_f = self._selected_key, self._free_text
        self._sync_from_text(text)
        if self._selected_key != prev_k or self._free_text != prev_f:
            # Programmatic setText sets isModified()==False -> apply immediately; user edit debounces
            is_immediate = (le is not None and not le.isModified()) or not text.strip()
            self.selectionChanged.emit(is_immediate)

    def retranslate(self, lang: str) -> None:
        self._lang = lang
        prev_k = self._selected_key
        prev_f = self._free_text
        le = self.lineEdit()
        if le is not None:
            le.setPlaceholderText(tr(lang, "ph_select_or_search"))
        self.blockSignals(True)
        self._label_to_key = {}
        if self.count() > 0:
            self.setItemText(0, tr(lang, "all_opt"))
        for i in range(1, self.count()):
            k = self.itemData(i)
            if k == UNKNOWN_KEY:
                self.setItemText(i, tr(lang, "ga_unknown"))
            self._label_to_key[tr_fold(self.itemText(i))] = k
        if prev_k is not None:
            idx = self._find_key_index(prev_k)
            if idx >= 0:
                self.setCurrentIndex(idx)
                if le is not None:
                    le.blockSignals(True)
                    le.setText(self.itemText(idx))
                    le.blockSignals(False)
        elif prev_f and self._allow_free_text:
            if le is not None:
                le.blockSignals(True)
                le.setText(prev_f)
                le.blockSignals(False)
        else:
            if le is not None:
                le.blockSignals(True)
                le.clear()
                le.blockSignals(False)
        self.blockSignals(False)


def _make_range_edit(width: int = 56) -> QLineEdit:
    ed = QLineEdit()
    ed.setFixedWidth(width)
    ed.setAlignment(Qt.AlignCenter)
    return ed


class PlayersFilterPanel(QWidget):
    """Complete compact 15-criteria Players filter panel + active chips + bulk exclusion bar."""

    criteriaChanged = Signal(object)  # PlayerFilterCriteria
    filterStateChanged = Signal()     # Debounce / validation state changed
    bulkActionRequested = Signal(str) # BULK_* constant

    DEBOUNCE_MS = 180

    def __init__(self, lang: str = "tr", parent=None, *, show_bulk_bar: bool = True) -> None:
        super().__init__(parent)
        self._lang = lang
        self._show_bulk_bar = bool(show_bulk_bar)
        self._is_multi_season = False
        self._validation_error: str | None = None
        self._current_criteria = PlayerFilterCriteria()
        self._require_valid_capa: bool = False
        self._source_label: str = ""
        self._last_summary: FilteredScopeSummary | None = None
        self._last_previews: dict[str, BulkExclusionPreview | None] = {}
        self._last_total_excl: int = 0
        self._last_meta_ready: bool = True
        self._last_can_eval: bool = True

        self._debounce_timer = QTimer(self)
        self._debounce_timer.setSingleShot(True)
        self._debounce_timer.setInterval(self.DEBOUNCE_MS)
        self._debounce_timer.timeout.connect(self._emit_criteria_now)

        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(6)

        # ------------------------------------------------------------------
        # 1. Always-visible Quick Filter Row
        # ------------------------------------------------------------------
        quick_row = QHBoxLayout()
        quick_row.setSpacing(6)

        self.lbl_f_search = QLabel()
        self.ed_search = QLineEdit()
        self.ed_search.setClearButtonEnabled(True)
        self.ed_search.setMinimumWidth(165)
        self.ed_search.textChanged.connect(self._on_line_edit_changed)

        self.lbl_f_st = QLabel()
        self.cmb_st = QComboBox()
        self.cmb_st.setMinimumWidth(125)
        self.cmb_st.currentIndexChanged.connect(self._on_immediate_input)

        self.lbl_f_pos = QLabel()
        self.cmb_pos = QComboBox()
        self.cmb_pos.setMinimumWidth(105)
        self.cmb_pos.currentIndexChanged.connect(self._on_immediate_input)

        self.lbl_f_excl = QLabel()
        self.cmb_excl = QComboBox()
        self.cmb_excl.setMinimumWidth(115)
        self.cmb_excl.currentIndexChanged.connect(self._on_immediate_input)

        self.btn_adv_toggle = QPushButton()
        self.btn_adv_toggle.setCheckable(True)
        self.btn_adv_toggle.setChecked(False)  # Default CLOSED
        self.btn_adv_toggle.setCursor(Qt.PointingHandCursor)
        self.btn_adv_toggle.toggled.connect(self._on_adv_toggled)

        self.btn_clr_flt = QPushButton()
        self.btn_clr_flt.setCursor(Qt.PointingHandCursor)
        self.btn_clr_flt.clicked.connect(self.clear_filters)

        quick_row.addWidget(self.lbl_f_search)
        quick_row.addWidget(self.ed_search, 2)
        quick_row.addWidget(self.lbl_f_st)
        quick_row.addWidget(self.cmb_st, 1)
        quick_row.addWidget(self.lbl_f_pos)
        quick_row.addWidget(self.cmb_pos, 1)
        quick_row.addWidget(self.lbl_f_excl)
        quick_row.addWidget(self.cmb_excl, 1)
        quick_row.addWidget(self.btn_adv_toggle)
        quick_row.addWidget(self.btn_clr_flt)
        root.addLayout(quick_row)

        # ------------------------------------------------------------------
        # 2. Collapsible Advanced Filter Drawer (default hidden)
        # ------------------------------------------------------------------
        self.adv_frame = QFrame()
        self.adv_frame.setObjectName("Card")
        self.adv_frame.setVisible(False)
        adv_lay = QVBoxLayout(self.adv_frame)
        adv_lay.setContentsMargins(10, 8, 10, 8)
        adv_lay.setSpacing(6)

        # Row A: Geography & Organization (UID-based searchable combos)
        geo_grid = QGridLayout()
        geo_grid.setSpacing(6)
        self.lbl_nation = QLabel()
        self.cmb_nation = SearchableKeyCombo(allow_free_text=False, lang=lang)
        self.cmb_nation.selectionChanged.connect(self._on_combo_selection_changed)

        self.lbl_club_nation = QLabel()
        self.cmb_club_nation = SearchableKeyCombo(allow_free_text=False, lang=lang)
        self.cmb_club_nation.selectionChanged.connect(self._on_combo_selection_changed)

        self.lbl_league = QLabel()
        self.cmb_league = SearchableKeyCombo(allow_free_text=True, lang=lang)
        self.cmb_league.selectionChanged.connect(self._on_combo_selection_changed)

        self.lbl_f_club = QLabel()
        self.cmb_club = SearchableKeyCombo(allow_free_text=True, lang=lang)
        self.cmb_club.selectionChanged.connect(self._on_combo_selection_changed)
        # Direct alias for backward compatibility (`win.ed_club`)
        self.ed_club: QLineEdit = self.cmb_club.lineEdit()  # type: ignore[assignment]

        geo_grid.addWidget(self.lbl_nation, 0, 0)
        geo_grid.addWidget(self.cmb_nation, 0, 1)
        geo_grid.addWidget(self.lbl_club_nation, 0, 2)
        geo_grid.addWidget(self.cmb_club_nation, 0, 3)
        geo_grid.addWidget(self.lbl_league, 0, 4)
        geo_grid.addWidget(self.cmb_league, 0, 5)
        geo_grid.addWidget(self.lbl_f_club, 0, 6)
        geo_grid.addWidget(self.cmb_club, 0, 7)
        for col_s in (1, 3, 5, 7):
            geo_grid.setColumnStretch(col_s, 1)
        adv_lay.addLayout(geo_grid)

        # Row B: Ability & PA Ranges
        pa_row = QHBoxLayout()
        pa_row.setSpacing(6)

        self.lbl_age = QLabel()
        self.ed_age_min = _make_range_edit(52)
        self.ed_age_max = _make_range_edit(52)
        self.chk_age_unknown = QCheckBox()
        self.chk_age_unknown.toggled.connect(self._on_age_unknown_toggled)

        self.lbl_ca = QLabel()
        self.ed_ca_min = _make_range_edit(48)
        self.ed_ca_max = _make_range_edit(48)

        self.lbl_cur_pa = QLabel()
        self.ed_cur_pa_min = _make_range_edit(48)
        self.ed_cur_pa_max = _make_range_edit(48)

        self.cmb_pa_mode = QComboBox()
        self.cmb_pa_mode.setFixedWidth(112)
        self.cmb_pa_mode.currentIndexChanged.connect(self._on_immediate_input)
        self.ed_prop_pa_min = _make_range_edit(48)
        self.ed_prop_pa_max = _make_range_edit(48)

        self.lbl_delta = QLabel()
        self.ed_delta_min = _make_range_edit(52)
        self.ed_delta_max = _make_range_edit(52)

        def _add_pair(layout: QHBoxLayout, lbl: QWidget, lo: QLineEdit, hi: QLineEdit) -> None:
            layout.addWidget(lbl)
            layout.addWidget(lo)
            dash = QLabel("–")
            dash.setStyleSheet("color: #94949E; background: transparent;")
            layout.addWidget(dash)
            layout.addWidget(hi)

        _add_pair(pa_row, self.lbl_age, self.ed_age_min, self.ed_age_max)
        pa_row.addWidget(self.chk_age_unknown)
        pa_row.addSpacing(6)
        _add_pair(pa_row, self.lbl_ca, self.ed_ca_min, self.ed_ca_max)
        pa_row.addSpacing(6)
        _add_pair(pa_row, self.lbl_cur_pa, self.ed_cur_pa_min, self.ed_cur_pa_max)
        pa_row.addSpacing(6)
        _add_pair(pa_row, self.cmb_pa_mode, self.ed_prop_pa_min, self.ed_prop_pa_max)
        pa_row.addSpacing(6)
        _add_pair(pa_row, self.lbl_delta, self.ed_delta_min, self.ed_delta_max)
        pa_row.addStretch(1)
        adv_lay.addLayout(pa_row)

        # Row C: Performance Ranges (Minutes & Avg Rating) + Validation Error Banner
        perf_row = QHBoxLayout()
        perf_row.setSpacing(6)
        self.lbl_mins = QLabel()
        self.ed_mins_min = _make_range_edit(58)
        self.ed_mins_max = _make_range_edit(58)
        self.lbl_rat = QLabel()
        self.ed_rat_min = _make_range_edit(54)
        self.ed_rat_max = _make_range_edit(54)

        _add_pair(perf_row, self.lbl_mins, self.ed_mins_min, self.ed_mins_max)
        perf_row.addSpacing(12)
        _add_pair(perf_row, self.lbl_rat, self.ed_rat_min, self.ed_rat_max)
        perf_row.addSpacing(12)

        self.lbl_flt_error = QLabel()
        self.lbl_flt_error.setStyleSheet("color: #EF3340; font-weight: 600; font-size: 12px; background: transparent;")
        self.lbl_flt_error.setVisible(False)
        perf_row.addWidget(self.lbl_flt_error, 1)
        perf_row.addStretch(1)
        adv_lay.addLayout(perf_row)

        self._range_edits: tuple[QLineEdit, ...] = (
            self.ed_age_min, self.ed_age_max,
            self.ed_ca_min, self.ed_ca_max,
            self.ed_cur_pa_min, self.ed_cur_pa_max,
            self.ed_prop_pa_min, self.ed_prop_pa_max,
            self.ed_delta_min, self.ed_delta_max,
            self.ed_mins_min, self.ed_mins_max,
            self.ed_rat_min, self.ed_rat_max,
        )
        for ed in self._range_edits:
            ed.textChanged.connect(self._on_line_edit_changed)

        root.addWidget(self.adv_frame)

        # ------------------------------------------------------------------
        # 3. Active Filter Chips Row (hidden when 0 active filters)
        # ------------------------------------------------------------------
        self.chips_frame = QFrame()
        self.chips_frame.setStyleSheet("background: transparent;")
        self.chips_layout = QHBoxLayout(self.chips_frame)
        self.chips_layout.setContentsMargins(0, 0, 0, 0)
        self.chips_layout.setSpacing(6)
        self.lbl_chips_hdr = QLabel()
        self.lbl_chips_hdr.setStyleSheet("color: #94949E; font-size: 12px; font-weight: 600; background: transparent;")
        self.chips_layout.addWidget(self.lbl_chips_hdr)
        self.lbl_source_badge = QLabel()
        self.lbl_source_badge.setStyleSheet(
            "background: #2C2112; color: #F59E0B; border: 1px solid #B45309; "
            "border-radius: 10px; padding: 2px 9px; font-size: 11px; font-weight: 700;"
        )
        self.lbl_source_badge.setVisible(False)
        self.chips_layout.addWidget(self.lbl_source_badge)
        self._chip_buttons: list[QPushButton] = []
        self.chips_layout.addStretch(1)
        self.chips_frame.setVisible(False)
        root.addWidget(self.chips_frame)

        # ------------------------------------------------------------------
        # 4. Scope Summary & Bulk Exclusion Action Bar
        # ------------------------------------------------------------------
        bulk_frame = QFrame()
        bulk_frame.setStyleSheet(
            "QFrame { background: #18181C; border: 1px solid #2C2C32; border-radius: 6px; }"
        )
        bl = QHBoxLayout(bulk_frame)
        bl.setContentsMargins(10, 5, 10, 5)
        bl.setSpacing(8)

        self.lbl_scope_summary = QLabel()
        self.lbl_scope_summary.setStyleSheet("color: #D4D4DC; font-size: 12px; font-weight: 600; background: transparent;")
        self.lbl_scope_summary.setWordWrap(True)
        bl.addWidget(self.lbl_scope_summary, 1)

        self.btn_quick_excl_neg = QPushButton()
        self.btn_quick_excl_neg.setCursor(Qt.PointingHandCursor)
        self.btn_quick_excl_neg.setEnabled(False)
        self.btn_quick_excl_neg.clicked.connect(lambda _c=False: self.bulkActionRequested.emit(BULK_EXCLUDE_NEGATIVE))

        self.btn_bulk_menu = QPushButton()
        self.btn_bulk_menu.setObjectName("PrimaryButton")
        self.btn_bulk_menu.setCursor(Qt.PointingHandCursor)
        self.bulk_menu = QMenu(self.btn_bulk_menu)
        self.act_excl_all = QAction(self)
        self.act_excl_neg = QAction(self)
        self.act_excl_pos = QAction(self)
        self.act_rem_flt = QAction(self)
        self.act_clr_all = QAction(self)
        self.act_excl_all.triggered.connect(lambda _c=False: self.bulkActionRequested.emit(BULK_EXCLUDE_ALL_CHANGES))
        self.act_excl_neg.triggered.connect(lambda _c=False: self.bulkActionRequested.emit(BULK_EXCLUDE_NEGATIVE))
        self.act_excl_pos.triggered.connect(lambda _c=False: self.bulkActionRequested.emit(BULK_EXCLUDE_POSITIVE))
        self.act_rem_flt.triggered.connect(lambda _c=False: self.bulkActionRequested.emit(BULK_REMOVE_FILTERED))
        self.act_clr_all.triggered.connect(lambda _c=False: self.bulkActionRequested.emit(BULK_CLEAR_ALL))
        self.bulk_menu.addAction(self.act_excl_all)
        self.bulk_menu.addAction(self.act_excl_neg)
        self.bulk_menu.addAction(self.act_excl_pos)
        self.bulk_menu.addAction(self.act_rem_flt)
        self.bulk_menu.addSeparator()
        self.bulk_menu.addAction(self.act_clr_all)
        self.btn_bulk_menu.setMenu(self.bulk_menu)

        self.btn_quick_clear_excl = QPushButton()
        self.btn_quick_clear_excl.setCursor(Qt.PointingHandCursor)
        self.btn_quick_clear_excl.setEnabled(False)
        self.btn_quick_clear_excl.clicked.connect(lambda _c=False: self.bulkActionRequested.emit(BULK_CLEAR_ALL))

        bl.addWidget(self.btn_quick_excl_neg)
        bl.addWidget(self.btn_bulk_menu)
        bl.addWidget(self.btn_quick_clear_excl)
        self._bulk_frame = bulk_frame
        self._bulk_frame.setVisible(self._show_bulk_bar)
        root.addWidget(bulk_frame)

        self.retranslate(lang)

    # ------------------------------------------------------------------
    # Properties & State Helpers
    # ------------------------------------------------------------------
    @property
    def debounce_pending(self) -> bool:
        return self._debounce_timer.isActive()

    @property
    def validation_error(self) -> str | None:
        return self._validation_error

    @property
    def is_advanced_open(self) -> bool:
        return self.btn_adv_toggle.isChecked()

    def set_advanced_open(self, opened: bool) -> None:
        self.btn_adv_toggle.setChecked(opened)

    def flush_pending_debounce(self) -> None:
        """Immediately apply any pending debounced filter update (useful for tests or Enter)."""
        if self._debounce_timer.isActive():
            self._debounce_timer.stop()
            self._emit_criteria_now()

    def set_package_multi_season(self, is_multi: bool) -> None:
        if is_multi != self._is_multi_season:
            self._is_multi_season = is_multi
            self._update_perf_labels()

    def _on_adv_toggled(self, checked: bool) -> None:
        self.adv_frame.setVisible(checked)
        self._update_adv_toggle_text()

    def _on_age_unknown_toggled(self, checked: bool) -> None:
        self.ed_age_min.setEnabled(not checked)
        self.ed_age_max.setEnabled(not checked)
        self._on_immediate_input()

    def _on_combo_selection_changed(self, immediate: bool) -> None:
        if immediate:
            self._on_immediate_input()
        else:
            self._on_debounced_input()

    def _on_immediate_input(self, *_args) -> None:
        self._debounce_timer.stop()
        self._emit_criteria_now()

    def _on_line_edit_changed(self, text: str) -> None:
        sender = self.sender()
        if isinstance(sender, QLineEdit) and (not sender.isModified() or not text.strip()):
            self._on_immediate_input()
        else:
            self._on_debounced_input()

    def _on_debounced_input(self, *_args) -> None:
        self._debounce_timer.start()
        self.filterStateChanged.emit()

    # ------------------------------------------------------------------
    # Parsing, Validation & Criteria Construction
    # ------------------------------------------------------------------
    def _parse_int_pair(
        self,
        ed_lo: QLineEdit,
        ed_hi: QLineEdit,
        field_lbl: str,
    ) -> tuple[int | None, int | None, str | None]:
        lo_s = ed_lo.text().strip()
        hi_s = ed_hi.text().strip()
        lo_v: int | None = None
        hi_v: int | None = None
        err: str | None = None
        if lo_s:
            try:
                lo_v = int(lo_s)
            except ValueError:
                err = tr(self._lang, "flt_err_invalid_num", field=field_lbl)
        if hi_s and err is None:
            try:
                hi_v = int(hi_s)
            except ValueError:
                err = tr(self._lang, "flt_err_invalid_num", field=field_lbl)
        if err is None and lo_v is not None and hi_v is not None and lo_v > hi_v:
            err = tr(self._lang, "flt_err_invalid_range", field=field_lbl)
        bad_ss = "border: 1px solid #EF3340;" if err else ""
        ed_lo.setStyleSheet(bad_ss)
        ed_hi.setStyleSheet(bad_ss)
        return lo_v, hi_v, err

    def _parse_float_pair(
        self,
        ed_lo: QLineEdit,
        ed_hi: QLineEdit,
        field_lbl: str,
    ) -> tuple[float | None, float | None, str | None]:
        lo_s = ed_lo.text().strip().replace(",", ".")
        hi_s = ed_hi.text().strip().replace(",", ".")
        lo_v: float | None = None
        hi_v: float | None = None
        err: str | None = None
        if lo_s:
            try:
                lo_v = float(lo_s)
            except ValueError:
                err = tr(self._lang, "flt_err_invalid_num", field=field_lbl)
        if hi_s and err is None:
            try:
                hi_v = float(hi_s)
            except ValueError:
                err = tr(self._lang, "flt_err_invalid_num", field=field_lbl)
        if err is None and lo_v is not None and hi_v is not None and lo_v > hi_v:
            err = tr(self._lang, "flt_err_invalid_range", field=field_lbl)
        bad_ss = "border: 1px solid #EF3340;" if err else ""
        ed_lo.setStyleSheet(bad_ss)
        ed_hi.setStyleSheet(bad_ss)
        return lo_v, hi_v, err

    def build_criteria(self) -> tuple[PlayerFilterCriteria, str | None]:
        t = lambda k: tr(self._lang, k)
        errors: list[str] = []

        age_unk = self.chk_age_unknown.isChecked()
        if age_unk:
            age_min = age_max = None
            self.ed_age_min.setStyleSheet("")
            self.ed_age_max.setStyleSheet("")
        else:
            age_min, age_max, e = self._parse_int_pair(self.ed_age_min, self.ed_age_max, t("lbl_age_range").rstrip(":"))
            if e:
                errors.append(e)

        ca_min, ca_max, e = self._parse_int_pair(self.ed_ca_min, self.ed_ca_max, t("lbl_ca_range").rstrip(":"))
        if e:
            errors.append(e)

        cpa_min, cpa_max, e = self._parse_int_pair(self.ed_cur_pa_min, self.ed_cur_pa_max, t("lbl_cur_pa_range").rstrip(":"))
        if e:
            errors.append(e)

        pa_mode = self.cmb_pa_mode.currentData() or "proposed"
        pa_lbl = t("pa_mode_effective") if pa_mode == "effective" else t("pa_mode_proposed")
        ppa_min, ppa_max, e = self._parse_int_pair(self.ed_prop_pa_min, self.ed_prop_pa_max, pa_lbl)
        if e:
            errors.append(e)

        d_min, d_max, e = self._parse_int_pair(self.ed_delta_min, self.ed_delta_max, t("lbl_delta_range").rstrip(":"))
        if e:
            errors.append(e)

        m_min, m_max, e = self._parse_int_pair(self.ed_mins_min, self.ed_mins_max, t("lbl_mins_range").rstrip(":"))
        if e:
            errors.append(e)

        r_min, r_max, e = self._parse_float_pair(self.ed_rat_min, self.ed_rat_max, t("lbl_rat_range").rstrip(":"))
        if e:
            errors.append(e)

        err_msg = errors[0] if errors else None
        crit = PlayerFilterCriteria(
            search_text=self.ed_search.text().strip(),
            age_min=age_min,
            age_max=age_max,
            age_unknown_only=age_unk,
            pos_group=self.cmb_pos.currentData() or "ALL",
            nation_key=self.cmb_nation.selected_key(),
            club_nation_key=self.cmb_club_nation.selected_key(),
            league_key=self.cmb_league.selected_key(),
            league_text=self.cmb_league.free_text(),
            club_key=self.cmb_club.selected_key(),
            club_text=self.cmb_club.free_text(),
            ca_min=ca_min,
            ca_max=ca_max,
            current_pa_min=cpa_min,
            current_pa_max=cpa_max,
            proposed_pa_min=ppa_min if pa_mode == "proposed" else None,
            proposed_pa_max=ppa_max if pa_mode == "proposed" else None,
            effective_pa_min=ppa_min if pa_mode == "effective" else None,
            effective_pa_max=ppa_max if pa_mode == "effective" else None,
            delta_pa_min=d_min,
            delta_pa_max=d_max,
            status_filter=self.cmb_st.currentData() or STATUS_ALL,
            minutes_min=m_min,
            minutes_max=m_max,
            rating_min=r_min,
            rating_max=r_max,
            exclusion_filter=self.cmb_excl.currentData() or EXCLUSION_ALL,
            require_valid_capa=self._require_valid_capa,
        )
        return crit, err_msg

    def _emit_criteria_now(self) -> None:
        crit, err = self.build_criteria()
        self._validation_error = err
        if err:
            self.lbl_flt_error.setText(err)
            self.lbl_flt_error.setVisible(True)
            self.filterStateChanged.emit()
            return
        self.lbl_flt_error.setVisible(False)
        self._current_criteria = crit
        self._update_adv_toggle_text()
        self._rebuild_chips()
        self.criteriaChanged.emit(crit)
        self.filterStateChanged.emit()

    # ------------------------------------------------------------------
    # Programmatic Criteria Application & Clear Filters (Never Touches Exclusions!)
    # ------------------------------------------------------------------
    def set_source_label(self, label: str) -> None:
        self._source_label = label.strip()
        self.lbl_source_badge.setText(self._source_label)
        self.lbl_source_badge.setVisible(bool(self._source_label))
        self.chips_frame.setVisible(bool(self._chip_buttons) or bool(self._source_label))

    def apply_criteria(self, criteria: PlayerFilterCriteria, *, source_label: str = "") -> None:
        """Apply a `PlayerFilterCriteria` programmatically (also used by Global Analysis drill-down)."""
        self._debounce_timer.stop()
        self._require_valid_capa = bool(criteria.require_valid_capa)
        self._source_label = source_label.strip()
        self._set_widgets_from_criteria(criteria)
        self._emit_criteria_now()

    def _set_widgets_from_criteria(self, c: PlayerFilterCriteria) -> None:
        widgets = [
            self.ed_search, self.cmb_st, self.cmb_pos, self.cmb_excl,
            self.chk_age_unknown, self.cmb_pa_mode, *self._range_edits,
        ]
        for w in widgets:
            w.blockSignals(True)
        try:
            self.ed_search.setText(c.search_text)
            self._set_combo_data(self.cmb_st, c.status_filter)
            self._set_combo_data(self.cmb_pos, c.pos_group)
            self._set_combo_data(self.cmb_excl, c.exclusion_filter)

            self.cmb_nation.set_selected_key(c.nation_key, emit=False)
            self.cmb_club_nation.set_selected_key(c.club_nation_key, emit=False)
            if c.league_key is not None:
                self.cmb_league.set_selected_key(c.league_key, emit=False)
            elif c.league_text:
                self.cmb_league.set_free_text(c.league_text, emit=False)
            else:
                self.cmb_league.clear_selection(emit=False)

            if c.club_key is not None:
                self.cmb_club.set_selected_key(c.club_key, emit=False)
            elif c.club_text:
                self.cmb_club.set_free_text(c.club_text, emit=False)
            else:
                self.cmb_club.clear_selection(emit=False)

            self.chk_age_unknown.setChecked(c.age_unknown_only)
            self.ed_age_min.setEnabled(not c.age_unknown_only)
            self.ed_age_max.setEnabled(not c.age_unknown_only)
            self.ed_age_min.setText("" if c.age_min is None else str(c.age_min))
            self.ed_age_max.setText("" if c.age_max is None else str(c.age_max))
            self.ed_ca_min.setText("" if c.ca_min is None else str(c.ca_min))
            self.ed_ca_max.setText("" if c.ca_max is None else str(c.ca_max))
            self.ed_cur_pa_min.setText("" if c.current_pa_min is None else str(c.current_pa_min))
            self.ed_cur_pa_max.setText("" if c.current_pa_max is None else str(c.current_pa_max))

            if c.effective_pa_min is not None or c.effective_pa_max is not None:
                self._set_combo_data(self.cmb_pa_mode, "effective")
                self.ed_prop_pa_min.setText("" if c.effective_pa_min is None else str(c.effective_pa_min))
                self.ed_prop_pa_max.setText("" if c.effective_pa_max is None else str(c.effective_pa_max))
            else:
                self._set_combo_data(self.cmb_pa_mode, "proposed")
                self.ed_prop_pa_min.setText("" if c.proposed_pa_min is None else str(c.proposed_pa_min))
                self.ed_prop_pa_max.setText("" if c.proposed_pa_max is None else str(c.proposed_pa_max))

            self.ed_delta_min.setText("" if c.delta_pa_min is None else str(c.delta_pa_min))
            self.ed_delta_max.setText("" if c.delta_pa_max is None else str(c.delta_pa_max))
            self.ed_mins_min.setText("" if c.minutes_min is None else str(c.minutes_min))
            self.ed_mins_max.setText("" if c.minutes_max is None else str(c.minutes_max))
            self.ed_rat_min.setText("" if c.rating_min is None else f"{c.rating_min:g}")
            self.ed_rat_max.setText("" if c.rating_max is None else f"{c.rating_max:g}")
        finally:
            for w in widgets:
                w.blockSignals(False)

    @staticmethod
    def _set_combo_data(cmb: QComboBox, data) -> None:
        idx = cmb.findData(data)
        cmb.setCurrentIndex(idx if idx >= 0 else 0)

    def clear_filters(self) -> None:
        """Reset all 15 filters to defaults; NEVER modifies user exclusions."""
        self.apply_criteria(PlayerFilterCriteria())

    # ------------------------------------------------------------------
    # Metadata Option Population (UID-keyed, Safe Reset on New Analysis)
    # ------------------------------------------------------------------
    def populate_metadata_options(
        self,
        rows: Iterable[AnalyticsPlayerRow],
        *,
        is_new_analysis: bool,
    ) -> bool:
        """Populate Nation, Club Country, Current League, and Club UID selectors.

        Returns True if any previously selected UID was no longer present and had to be reset.
        """
        nations: dict[str | int, str] = {}
        club_nations: dict[str | int, str] = {}
        leagues: dict[str | int, str] = {}
        clubs: dict[str | int, str] = {}

        for r in rows:
            nk = row_nation_key(r)
            if nk not in nations:
                nations[nk] = r.nation_name or (f"Nation #{r.nation_uid}" if r.nation_uid is not None else "Unknown")

            cck = row_club_nation_key(r)
            if cck not in club_nations:
                club_nations[cck] = (
                    r.club_nation_name or (f"Nation #{r.club_nation_uid}" if r.club_nation_uid is not None else "Unknown")
                )

            lgk = row_league_key(r)
            if lgk not in leagues:
                if r.current_comp_name and r.current_comp_nation_name:
                    leagues[lgk] = f"{r.current_comp_name} ({r.current_comp_nation_name})"
                elif r.current_comp_name:
                    leagues[lgk] = r.current_comp_name
                elif r.current_comp_uid is not None:
                    leagues[lgk] = f"League #{r.current_comp_uid}"
                else:
                    leagues[lgk] = "Unknown"

            clk = row_club_key(r)
            if clk not in clubs:
                if r.club_name and r.club_nation_name:
                    clubs[clk] = f"{r.club_name} ({r.club_nation_name})"
                elif r.club_name:
                    clubs[clk] = r.club_name
                elif r.club_uid is not None:
                    clubs[clk] = f"Club #{r.club_uid}"
                else:
                    clubs[clk] = "Unknown"

        reset_any = False
        reset_any |= self.cmb_nation.populate_options(nations, is_new_analysis=is_new_analysis)
        reset_any |= self.cmb_club_nation.populate_options(club_nations, is_new_analysis=is_new_analysis)
        reset_any |= self.cmb_league.populate_options(leagues, is_new_analysis=is_new_analysis)
        reset_any |= self.cmb_club.populate_options(clubs, is_new_analysis=is_new_analysis)

        if reset_any:
            self._emit_criteria_now()
        else:
            self._rebuild_chips()
        return reset_any

    # ------------------------------------------------------------------
    # Active Filter Chips
    # ------------------------------------------------------------------
    @staticmethod
    def _fmt_range(lo, hi) -> str:
        if lo is not None and hi is not None:
            return f"{lo}–{hi}"
        if lo is not None:
            return f"≥{lo}"
        return f"≤{hi}"

    def _rebuild_chips(self) -> None:
        for btn in self._chip_buttons:
            self.chips_layout.removeWidget(btn)
            btn.deleteLater()
        self._chip_buttons.clear()

        c = self._current_criteria
        t = lambda k, **kw: tr(self._lang, k, **kw)
        specs: list[tuple[str, callable]] = []

        if c.search_text:
            specs.append((t("chip_search", val=c.search_text), lambda: self._clear_field("search")))
        if c.status_filter != STATUS_ALL:
            specs.append((t("chip_status", val=self.cmb_st.currentText()), lambda: self._clear_field("status")))
        if c.pos_group != "ALL":
            specs.append((t("chip_pos", val=self.cmb_pos.currentText()), lambda: self._clear_field("pos")))
        if c.exclusion_filter != EXCLUSION_ALL:
            specs.append((t("chip_excl", val=self.cmb_excl.currentText()), lambda: self._clear_field("excl")))
        if c.nation_key is not None:
            specs.append((t("chip_nation", val=self.cmb_nation.display_for_chip()), lambda: self._clear_field("nation")))
        if c.club_nation_key is not None:
            specs.append((t("chip_club_nation", val=self.cmb_club_nation.display_for_chip()), lambda: self._clear_field("club_nation")))
        if c.league_key is not None or c.league_text:
            specs.append((t("chip_league", val=self.cmb_league.display_for_chip()), lambda: self._clear_field("league")))
        if c.club_key is not None or c.club_text:
            specs.append((t("chip_club", val=self.cmb_club.display_for_chip()), lambda: self._clear_field("club")))
        if c.age_unknown_only:
            specs.append((t("chip_age", val=t("ga_unknown")), lambda: self._clear_field("age")))
        elif c.age_min is not None or c.age_max is not None:
            specs.append((t("chip_age", val=self._fmt_range(c.age_min, c.age_max)), lambda: self._clear_field("age")))
        if c.ca_min is not None or c.ca_max is not None:
            specs.append((t("chip_ca", val=self._fmt_range(c.ca_min, c.ca_max)), lambda: self._clear_field("ca")))
        if c.current_pa_min is not None or c.current_pa_max is not None:
            specs.append((t("chip_cur_pa", val=self._fmt_range(c.current_pa_min, c.current_pa_max)), lambda: self._clear_field("cur_pa")))
        if c.proposed_pa_min is not None or c.proposed_pa_max is not None:
            specs.append((t("chip_prop_pa", val=self._fmt_range(c.proposed_pa_min, c.proposed_pa_max)), lambda: self._clear_field("prop_pa")))
        if c.effective_pa_min is not None or c.effective_pa_max is not None:
            specs.append((t("chip_eff_pa", val=self._fmt_range(c.effective_pa_min, c.effective_pa_max)), lambda: self._clear_field("prop_pa")))
        if c.delta_pa_min is not None or c.delta_pa_max is not None:
            specs.append((t("chip_delta", val=self._fmt_range(c.delta_pa_min, c.delta_pa_max)), lambda: self._clear_field("delta")))
        if c.minutes_min is not None or c.minutes_max is not None:
            specs.append((t("chip_mins", val=self._fmt_range(c.minutes_min, c.minutes_max)), lambda: self._clear_field("mins")))
        if c.rating_min is not None or c.rating_max is not None:
            specs.append((t("chip_rat", val=self._fmt_range(c.rating_min, c.rating_max)), lambda: self._clear_field("rat")))

        insert_pos = 2  # right after lbl_chips_hdr & lbl_source_badge
        chip_ss = (
            "QPushButton { background: #2A1619; color: #F1F1F3; border: 1px solid #B91C24; "
            "border-radius: 10px; padding: 2px 9px; font-size: 11px; font-weight: 600; } "
            "QPushButton:hover { background: #B91C24; border-color: #EF3340; }"
        )
        for text, cb in specs:
            btn = QPushButton(f"{text}  ×")
            btn.setStyleSheet(chip_ss)
            btn.setCursor(Qt.PointingHandCursor)
            btn.clicked.connect(lambda _c=False, fn=cb: fn())
            self.chips_layout.insertWidget(insert_pos, btn)
            self._chip_buttons.append(btn)
            insert_pos += 1

        self.lbl_source_badge.setText(self._source_label)
        self.lbl_source_badge.setVisible(bool(self._source_label))
        self.chips_frame.setVisible(bool(self._chip_buttons) or bool(self._source_label))

    def _clear_field(self, field: str) -> None:
        if field == "search":
            self.ed_search.clear()
        elif field == "status":
            self.cmb_st.setCurrentIndex(0)
        elif field == "pos":
            self.cmb_pos.setCurrentIndex(0)
        elif field == "excl":
            self.cmb_excl.setCurrentIndex(0)
        elif field == "nation":
            self.cmb_nation.clear_selection(emit=False)
        elif field == "club_nation":
            self.cmb_club_nation.clear_selection(emit=False)
        elif field == "league":
            self.cmb_league.clear_selection(emit=False)
        elif field == "club":
            self.cmb_club.clear_selection(emit=False)
        elif field == "age":
            self.chk_age_unknown.setChecked(False)
            self.ed_age_min.clear()
            self.ed_age_max.clear()
        elif field == "ca":
            self.ed_ca_min.clear()
            self.ed_ca_max.clear()
        elif field == "cur_pa":
            self._require_valid_capa = False
            self.ed_cur_pa_min.clear()
            self.ed_cur_pa_max.clear()
        elif field == "prop_pa":
            self._require_valid_capa = False
            self.ed_prop_pa_min.clear()
            self.ed_prop_pa_max.clear()
        elif field == "delta":
            self.ed_delta_min.clear()
            self.ed_delta_max.clear()
        elif field == "mins":
            self.ed_mins_min.clear()
            self.ed_mins_max.clear()
        elif field == "rat":
            self.ed_rat_min.clear()
            self.ed_rat_max.clear()
        self._on_immediate_input()

    # ------------------------------------------------------------------
    # Scope Summary & Bulk Exclusion Controls
    # ------------------------------------------------------------------
    def update_scope_and_bulk(
        self,
        summary: FilteredScopeSummary | None,
        previews: dict[str, BulkExclusionPreview | None],
        *,
        total_excluded: int,
        metadata_ready: bool,
        can_evaluate: bool,
    ) -> None:
        self._last_summary = summary
        self._last_previews = dict(previews)
        self._last_total_excl = total_excluded
        self._last_meta_ready = metadata_ready
        self._last_can_eval = can_evaluate

        t = lambda k, **kw: tr(self._lang, k, **kw)
        blocked = self.debounce_pending or bool(self._validation_error) or not can_evaluate

        if self._validation_error:
            self.lbl_scope_summary.setText(t("flt_invalid_bulk_blocked"))
            self.lbl_scope_summary.setStyleSheet("color: #EF3340; font-size: 12px; font-weight: 600; background: transparent;")
        elif self.debounce_pending:
            self.lbl_scope_summary.setText(t("flt_pending_debounce"))
            self.lbl_scope_summary.setStyleSheet("color: #F59E0B; font-size: 12px; font-weight: 600; background: transparent;")
        elif not can_evaluate:
            self.lbl_scope_summary.setText(t("flt_pending_meta"))
            self.lbl_scope_summary.setStyleSheet("color: #F59E0B; font-size: 12px; font-weight: 600; background: transparent;")
        elif summary is not None:
            txt = t(
                "scope_summary_fmt",
                matched=fmt_int(summary.matched_count, self._lang),
                elig=fmt_int(summary.eligible_change_count, self._lang),
                pos=fmt_int(summary.eligible_positive_count, self._lang),
                neg=fmt_int(summary.eligible_negative_count, self._lang),
                excl=fmt_int(summary.already_excluded_count, self._lang),
                incl=fmt_int(summary.included_change_count, self._lang),
            )
            if self._current_criteria.is_empty():
                txt = f"{txt}  {t('scope_all_tag')}"
            self.lbl_scope_summary.setText(txt)
            self.lbl_scope_summary.setStyleSheet("color: #D4D4DC; font-size: 12px; font-weight: 600; background: transparent;")
        else:
            self.lbl_scope_summary.setText("-")

        if summary is not None and not blocked:
            c_all = summary.included_change_count
            c_neg = summary.new_exclude_negative_count
            c_pos = summary.new_exclude_positive_count
            c_rem = summary.already_excluded_count
        else:
            c_all = c_neg = c_pos = c_rem = 0
        c_clr = total_excluded

        self.act_excl_all.setText(t("act_bulk_excl_all", cnt=fmt_int(c_all, self._lang)))
        self.act_excl_neg.setText(t("act_bulk_excl_neg", cnt=fmt_int(c_neg, self._lang)))
        self.act_excl_pos.setText(t("act_bulk_excl_pos", cnt=fmt_int(c_pos, self._lang)))
        self.act_rem_flt.setText(t("act_bulk_remove_flt", cnt=fmt_int(c_rem, self._lang)))
        self.act_clr_all.setText(t("act_bulk_clear_all", cnt=fmt_int(c_clr, self._lang)))

        self.act_excl_all.setEnabled((not blocked) and c_all > 0)
        self.act_excl_neg.setEnabled((not blocked) and c_neg > 0)
        self.act_excl_pos.setEnabled((not blocked) and c_pos > 0)
        self.act_rem_flt.setEnabled((not blocked) and c_rem > 0)
        clear_ok = (not self.debounce_pending) and (not self._validation_error) and c_clr > 0
        self.act_clr_all.setEnabled(clear_ok)

        self.btn_quick_excl_neg.setText(t("btn_quick_excl_neg", cnt=fmt_int(c_neg, self._lang)))
        self.btn_quick_excl_neg.setEnabled((not blocked) and c_neg > 0)
        self.btn_quick_clear_excl.setText(t("btn_quick_clear_excl", cnt=fmt_int(c_clr, self._lang)))
        self.btn_quick_clear_excl.setEnabled(clear_ok)
        self.btn_bulk_menu.setEnabled(
            self.act_excl_all.isEnabled()
            or self.act_excl_neg.isEnabled()
            or self.act_excl_pos.isEnabled()
            or self.act_rem_flt.isEnabled()
            or self.act_clr_all.isEnabled()
        )

    # ------------------------------------------------------------------
    # TR / EN Retranslation (Preserves All Selections & Drawer State)
    # ------------------------------------------------------------------
    def _update_adv_toggle_text(self) -> None:
        cnt = self._current_criteria.active_filter_count()
        arrow = "▲" if self.btn_adv_toggle.isChecked() else "▼"
        if cnt > 0:
            self.btn_adv_toggle.setText(f"{tr(self._lang, 'btn_adv_filters_cnt', cnt=cnt)} {arrow}")
        else:
            self.btn_adv_toggle.setText(f"{tr(self._lang, 'btn_adv_filters')} {arrow}")

    def _update_perf_labels(self) -> None:
        t = lambda k: tr(self._lang, k)
        if self._is_multi_season:
            self.lbl_mins.setText(t("lbl_mins_range_multi"))
            self.lbl_mins.setToolTip(t("lbl_mins_tip_multi"))
            self.ed_mins_min.setToolTip(t("lbl_mins_tip_multi"))
            self.ed_mins_max.setToolTip(t("lbl_mins_tip_multi"))
            self.lbl_rat.setText(t("lbl_rat_range_multi"))
            self.lbl_rat.setToolTip(t("lbl_rat_tip_multi"))
            self.ed_rat_min.setToolTip(t("lbl_rat_tip_multi"))
            self.ed_rat_max.setToolTip(t("lbl_rat_tip_multi"))
        else:
            self.lbl_mins.setText(t("lbl_mins_range"))
            self.lbl_mins.setToolTip(t("lbl_mins_tip_single"))
            self.ed_mins_min.setToolTip(t("lbl_mins_tip_single"))
            self.ed_mins_max.setToolTip(t("lbl_mins_tip_single"))
            self.lbl_rat.setText(t("lbl_rat_range"))
            self.lbl_rat.setToolTip(t("lbl_rat_tip_single"))
            self.ed_rat_min.setToolTip(t("lbl_rat_tip_single"))
            self.ed_rat_max.setToolTip(t("lbl_rat_tip_single"))

    def retranslate(self, lang: str) -> None:
        self._lang = lang
        t = lambda k: tr(lang, k)

        self.lbl_f_search.setText(t("lbl_search"))
        self.ed_search.setPlaceholderText(t("ph_search_player"))
        self.lbl_f_st.setText(t("lbl_status"))
        self.lbl_f_pos.setText(t("lbl_pos"))
        self.lbl_f_excl.setText(t("lbl_excl_filter"))
        self.btn_clr_flt.setText(t("btn_clear_filters"))
        self.lbl_chips_hdr.setText(t("lbl_active_filters"))
        self.btn_bulk_menu.setText(t("btn_bulk_actions"))

        self.lbl_nation.setText(t("lbl_nation"))
        self.lbl_club_nation.setText(t("lbl_club_nation"))
        self.lbl_league.setText(t("lbl_current_league"))
        self.lbl_f_club.setText(t("lbl_club"))
        self.lbl_age.setText(t("lbl_age_range"))
        self.chk_age_unknown.setText(t("chk_age_unknown"))
        self.lbl_ca.setText(t("lbl_ca_range"))
        self.lbl_cur_pa.setText(t("lbl_cur_pa_range"))
        self.lbl_delta.setText(t("lbl_delta_range"))
        self.cmb_pa_mode.setToolTip(t("pa_mode_tip"))
        self._update_perf_labels()

        ph_min, ph_max = t("ph_min"), t("ph_max")
        for idx in range(0, len(self._range_edits), 2):
            self._range_edits[idx].setPlaceholderText(ph_min)
            self._range_edits[idx + 1].setPlaceholderText(ph_max)

        # Preserve dropdown selections across language switch
        cur_pos = self.cmb_pos.currentData() or "ALL"
        self.cmb_pos.blockSignals(True)
        self.cmb_pos.clear()
        self.cmb_pos.addItem(t("all_opt"), "ALL")
        for pg in _POS_ORDER:
            self.cmb_pos.addItem(t(_POS_I18N[pg]), pg)
        self._set_combo_data(self.cmb_pos, cur_pos)
        self.cmb_pos.blockSignals(False)

        cur_st = self.cmb_st.currentData() or STATUS_ALL
        self.cmb_st.blockSignals(True)
        self.cmb_st.clear()
        self.cmb_st.addItem(t("all_opt"), STATUS_ALL)
        self.cmb_st.addItem(t("st_changed"), STATUS_CHANGED)
        self.cmb_st.addItem(t("st_up"), STATUS_UP)
        self.cmb_st.addItem(t("st_down"), STATUS_DOWN)
        self.cmb_st.addItem(t("st_unch"), STATUS_UNCHANGED)
        self.cmb_st.addItem(t("st_skip"), STATUS_SKIPPED)
        self._set_combo_data(self.cmb_st, cur_st)
        self.cmb_st.blockSignals(False)

        cur_ex = self.cmb_excl.currentData() or EXCLUSION_ALL
        self.cmb_excl.blockSignals(True)
        self.cmb_excl.clear()
        self.cmb_excl.addItem(t("excl_all"), EXCLUSION_ALL)
        self.cmb_excl.addItem(t("excl_only"), EXCLUSION_EXCLUDED)
        self.cmb_excl.addItem(t("excl_included"), EXCLUSION_INCLUDED)
        self._set_combo_data(self.cmb_excl, cur_ex)
        self.cmb_excl.blockSignals(False)

        cur_pm = self.cmb_pa_mode.currentData() or "proposed"
        self.cmb_pa_mode.blockSignals(True)
        self.cmb_pa_mode.clear()
        self.cmb_pa_mode.addItem(t("pa_mode_proposed"), "proposed")
        self.cmb_pa_mode.addItem(t("pa_mode_effective"), "effective")
        self._set_combo_data(self.cmb_pa_mode, cur_pm)
        self.cmb_pa_mode.blockSignals(False)

        for cmb in (self.cmb_nation, self.cmb_club_nation, self.cmb_league, self.cmb_club):
            cmb.retranslate(lang)

        self._update_adv_toggle_text()
        self._rebuild_chips()
        if self._last_summary is not None or self._validation_error:
            self.update_scope_and_bulk(
                self._last_summary,
                self._last_previews,
                total_excluded=self._last_total_excl,
                metadata_ready=self._last_meta_ready,
                can_evaluate=self._last_can_eval,
            )
