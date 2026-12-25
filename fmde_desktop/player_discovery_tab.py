"""FMAE-016.3 — Player Discovery Desktop Tab, Lightweight Model & Localization.

Strictly read-only UI consumer of `fmde.analytics.player_discovery` (`DiscoverySummary`,
`DiscoveryPlayerEntry`, `DiscoveryReason`, `DiscoveryCategory`) and `fmde.analytics.player_filter`.

Invariants:
- Zero V2 algorithm re-execution, zero live memory reads, zero PA mutations.
- Category membership and category card totals are strictly independent of user exclusions
  and active Discovery filters.
- Reuses `PlayersFilterPanel(show_bulk_bar=False)` with completely independent filter state
  from the Players tab (no bulk exclusion / apply controls in Discovery).
- Preserves selected category, filters, sort state, selected player, and analysis on
  TR / EN / zh-CN language switching.
"""
from __future__ import annotations

import math
from typing import Any, Sequence

from PySide6.QtCore import QAbstractTableModel, QModelIndex, QSortFilterProxyModel, Qt, Signal
from PySide6.QtGui import QColor, QFont
from PySide6.QtWidgets import (
    QAbstractItemView,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QPlainTextEdit,
    QPushButton,
    QSizePolicy,
    QSplitter,
    QStackedWidget,
    QStyledItemDelegate,
    QStyle,
    QTableView,
    QVBoxLayout,
    QWidget,
)

from fmde.analytics import (
    DISCOVERY_CATEGORY_ORDER,
    EXCLUSION_ALL,
    INJURY_STATUS_UNVERIFIED,
    AnalyticsPlayerRow,
    CompiledFilterCriteria,
    DiscoveryCategory,
    DiscoveryPlayerEntry,
    DiscoveryReason,
    DiscoverySummary,
    PlayerFilterCriteria,
    compile_filter_criteria,
    effective_pa,
    is_writer_eligible,
    matches_compiled_filter,
)
from fmde_desktop.i18n import fmt_float, fmt_int, tr
from fmde_desktop.players_filter_panel import PlayersFilterPanel

_COL_KEYS: tuple[str, ...] = (
    "disc_col_name",        # 0
    "disc_col_age",         # 1
    "disc_col_pos",         # 2
    "disc_col_club",        # 3
    "disc_col_ca",          # 4
    "disc_col_old_pa",      # 5
    "disc_col_gap",         # 6
    "disc_col_prop_pa",     # 7
    "disc_col_eff_pa",      # 8
    "disc_col_delta_pa",    # 9
    "disc_col_league_min",  # 10
    "disc_col_rating",      # 11
    "disc_col_expected",    # 12
    "disc_col_diff",        # 13
    "disc_col_rel",         # 14
    "disc_col_reason",      # 15
    "disc_col_excl",        # 16
    "disc_col_prop_ca",     # 17
    "disc_col_eff_ca",      # 18
    "disc_col_delta_ca",    # 19
    "disc_col_ca_min",      # 20
    "disc_col_ca_rat",      # 21
)

_COL_WIDTHS: tuple[int, ...] = (
    165,  # Name
    48,   # Age
    58,   # Pos
    150,  # Club
    48,   # CA
    74,   # Current PA
    58,   # Gap
    82,   # Proposed PA
    78,   # Effective PA
    56,   # ΔPA
    76,   # League Min
    64,   # Rating
    72,   # Expected
    64,   # Diff
    80,   # Reliability
    260,  # Discovery Reason
    84,   # Exclusion
    78,   # Proposed CA
    76,   # Effective CA
    56,   # ΔCA
    70,   # CA Min
    66,   # CA Rating
)

_NUMERIC_COLS: frozenset[int] = frozenset({1, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14, 17, 18, 19, 20, 21})
_POS_I18N: dict[str, str] = {
    "GK": "ga_pos_GK",
    "DEF": "ga_pos_DEF",
    "MID": "ga_pos_MID",
    "ATT": "ga_pos_ATT",
    "Unknown": "ga_unknown",
}


class _NoFocusDelegate(QStyledItemDelegate):
    """Strips OS/Qt per-cell focus rectangle for consistent FMAE flat table styling."""

    def initStyleOption(self, option, index) -> None:
        super().initStyleOption(option, index)
        option.state &= ~QStyle.State_HasFocus


def format_discovery_reason(reason: DiscoveryReason, lang: str) -> str:
    """Format a structured `DiscoveryReason(code, params)` using JSON i18n and locale numbers."""
    raw = reason.params
    fmt_params: dict[str, Any] = {}
    for k, v in raw.items():
        if k == "diff" and isinstance(v, (int, float)) and math.isfinite(v):
            sign = "+" if v > 0 else ("-" if v < 0 else "")
            fmt_params[k] = f"{sign}{fmt_float(abs(float(v)), 2, lang)}"
        elif k in ("rating", "expected") and isinstance(v, (int, float)) and math.isfinite(v):
            fmt_params[k] = fmt_float(float(v), 2, lang)
        elif k in ("minutes", "total_minutes", "club_reputation") and isinstance(v, (int, float)):
            fmt_params[k] = fmt_int(int(v), lang)
        else:
            fmt_params[k] = v
    return tr(lang, f"disc_reason_{reason.code}", **fmt_params)


def format_discovery_reasons_summary(
    entry: DiscoveryPlayerEntry,
    category: DiscoveryCategory,
    lang: str,
) -> str:
    """Join localized category-specific reasons cleanly for table/detail display."""
    reasons = entry.reasons_for(category)
    if not reasons:
        return "-"
    return " • ".join(format_discovery_reason(r, lang) for r in reasons)


class DiscoveryTableModel(QAbstractTableModel):
    """Lightweight Qt table model for a single selected Discovery category."""

    def __init__(self, lang: str = "tr", parent=None) -> None:
        super().__init__(parent)
        self._lang = lang
        self._category: DiscoveryCategory = DiscoveryCategory.RISING_TALENTS
        self._entries: tuple[DiscoveryPlayerEntry, ...] = ()
        self._excluded_uids: frozenset[int] = frozenset()
        self._reason_cache: list[str] = []
        self._ca_coord_by_uid: dict[int, object] = {}

    def set_ca_overlay(self, coord_by_uid: dict[int, object] | None) -> None:
        self._ca_coord_by_uid = dict(coord_by_uid) if coord_by_uid else {}
        if self._entries:
            self.dataChanged.emit(self.index(0, 17), self.index(len(self._entries) - 1, 21))

    def set_entries(
        self,
        category: DiscoveryCategory,
        entries: tuple[DiscoveryPlayerEntry, ...],
        *,
        excluded_uids: frozenset[int] | set[int] | None = None,
    ) -> None:
        self.beginResetModel()
        self._category = category
        self._entries = entries
        if excluded_uids is not None:
            self._excluded_uids = frozenset(excluded_uids)
        self._rebuild_reason_cache()
        self.endResetModel()

    def clear(self) -> None:
        self.beginResetModel()
        self._entries = ()
        self._reason_cache = []
        self.endResetModel()

    def set_language(self, lang: str) -> None:
        self._lang = lang
        self._rebuild_reason_cache()
        if self._entries:
            self.dataChanged.emit(
                self.index(0, 0),
                self.index(len(self._entries) - 1, len(_COL_KEYS) - 1),
            )
        self.headerDataChanged.emit(Qt.Horizontal, 0, len(_COL_KEYS) - 1)

    def update_exclusions(self, excluded_uids: frozenset[int] | set[int]) -> None:
        new_excl = frozenset(excluded_uids)
        if new_excl == self._excluded_uids:
            return
        self._excluded_uids = new_excl
        if self._entries:
            # Columns 8 (Effective PA) and 16 (Exclusion) reflect exclusion state
            self.dataChanged.emit(
                self.index(0, 8),
                self.index(len(self._entries) - 1, 8),
            )
            self.dataChanged.emit(
                self.index(0, 16),
                self.index(len(self._entries) - 1, 16),
            )

    def _rebuild_reason_cache(self) -> None:
        self._reason_cache = [
            format_discovery_reasons_summary(e, self._category, self._lang)
            for e in self._entries
        ]

    @property
    def excluded_uids(self) -> frozenset[int]:
        return self._excluded_uids

    @property
    def active_category(self) -> DiscoveryCategory:
        return self._category

    def entry_at(self, row: int) -> DiscoveryPlayerEntry | None:
        if 0 <= row < len(self._entries):
            return self._entries[row]
        return None

    def row_for_uid(self, uid: int) -> int | None:
        for i, e in enumerate(self._entries):
            if e.row.uid == uid:
                return i
        return None

    def rowCount(self, parent: QModelIndex = QModelIndex()) -> int:
        return 0 if parent.isValid() else len(self._entries)

    def columnCount(self, parent: QModelIndex = QModelIndex()) -> int:
        return 0 if parent.isValid() else len(_COL_KEYS)

    def headerData(self, section: int, orientation: Qt.Orientation, role: int = Qt.DisplayRole):
        if orientation == Qt.Horizontal and role == Qt.DisplayRole and 0 <= section < len(_COL_KEYS):
            return tr(self._lang, _COL_KEYS[section])
        return None

    def _exclusion_label(self, r: AnalyticsPlayerRow) -> str:
        if not is_writer_eligible(r):
            return tr(self._lang, "disc_excl_na")
        if r.uid in self._excluded_uids:
            return tr(self._lang, "disc_excl_yes")
        return tr(self._lang, "disc_excl_no")

    def data(self, index: QModelIndex, role: int = Qt.DisplayRole):
        if not index.isValid():
            return None
        row_idx = index.row()
        if not (0 <= row_idx < len(self._entries)):
            return None
        entry = self._entries[row_idx]
        r = entry.row
        col = index.column()

        if role == Qt.DisplayRole:
            if col == 0:
                return r.name
            if col == 1:
                return str(r.age) if r.age is not None else "-"
            if col == 2:
                return tr(self._lang, _POS_I18N.get(r.pos_group, "ga_unknown"))
            if col == 3:
                return r.club_name if r.club_name else "-"
            if col == 4:
                return str(r.ca)
            if col == 5:
                return str(r.old_pa) if r.old_pa is not None else "-"
            if col == 6:
                return str(entry.ca_pa_gap)
            if col == 7:
                return str(r.proposed_pa) if r.proposed_pa is not None else "-"
            if col == 8:
                epa = effective_pa(r, self._excluded_uids)
                return str(epa) if epa is not None else "-"
            if col == 9:
                return f"{r.final_delta_pa:+d}" if r.final_delta_pa != 0 else "0"
            if col == 10:
                return fmt_int(r.league_minutes, self._lang) if r.league_minutes > 0 else "-"
            if col == 11:
                return fmt_float(r.league_rating, 2, self._lang) if r.league_rating is not None else "-"
            if col == 12:
                return fmt_float(r.expected_rating, 2, self._lang) if r.expected_rating is not None else "-"
            if col == 13:
                if r.diff is None:
                    return "-"
                sign = "+" if r.diff > 0 else ("-" if r.diff < 0 else "")
                return f"{sign}{fmt_float(abs(r.diff), 2, self._lang)}"
            if col == 14:
                if r.playing_time_reliability is None:
                    return "-"
                return f"{int(round(r.playing_time_reliability * 100))}%"
            if col == 15:
                return self._reason_cache[row_idx] if row_idx < len(self._reason_cache) else "-"
            if col == 16:
                return self._exclusion_label(r)
            cr = self._ca_coord_by_uid.get(r.uid)
            if cr is None:
                if col in (17, 18, 19, 20, 21):
                    return "-"
            else:
                ce = cr.ca_eval
                if col == 17:
                    return str(cr.final_ca)
                if col == 18:
                    return str(cr.old_ca if r.uid in self._excluded_uids else cr.final_ca)
                if col == 19:
                    return f"{cr.delta_ca:+d}" if cr.delta_ca != 0 else "0"
                if col == 20:
                    return fmt_int(ce.eval_minutes, self._lang) if (ce is not None and ce.eval_minutes) else "-"
                if col == 21:
                    return fmt_float(ce.eval_rating, 2, self._lang) if (ce is not None and ce.eval_rating is not None) else "-"

        elif role == Qt.UserRole:
            # Exact numeric / canonical sort key (None for missing values -> sorted cleanly at bottom)
            if col == 0:
                return r.name.casefold()
            if col == 1:
                return r.age
            if col == 2:
                return r.pos_group
            if col == 3:
                return r.club_name.casefold() if r.club_name else None
            if col == 4:
                return r.ca
            if col == 5:
                return r.old_pa
            if col == 6:
                return entry.ca_pa_gap
            if col == 7:
                return r.proposed_pa
            if col == 8:
                return effective_pa(r, self._excluded_uids)
            if col == 9:
                return r.final_delta_pa
            if col == 10:
                return r.league_minutes if r.league_minutes > 0 else None
            if col == 11:
                return r.league_rating
            if col == 12:
                return r.expected_rating
            if col == 13:
                return r.diff
            if col == 14:
                return r.playing_time_reliability
            if col == 15:
                return self._reason_cache[row_idx].casefold() if row_idx < len(self._reason_cache) else ""
            if col == 16:
                if not is_writer_eligible(r):
                    return 0
                return 2 if r.uid in self._excluded_uids else 1
            cr = self._ca_coord_by_uid.get(r.uid)
            if cr is None and col in (17, 18, 19, 20, 21):
                return None
            if cr is not None:
                ce = cr.ca_eval
                if col == 17:
                    return cr.final_ca
                if col == 18:
                    return cr.old_ca if r.uid in self._excluded_uids else cr.final_ca
                if col == 19:
                    return cr.delta_ca
                if col == 20:
                    return ce.eval_minutes if (ce is not None and ce.eval_minutes) else None
                if col == 21:
                    return ce.eval_rating if ce is not None else None

        elif role == Qt.TextAlignmentRole:
            if col in _NUMERIC_COLS or col in (2, 16):
                return int(Qt.AlignCenter)
            return int(Qt.AlignVCenter | Qt.AlignLeft)

        elif role == Qt.ForegroundRole:
            if col == 9:
                if r.final_delta_pa > 0:
                    return QColor("#22C55E")
                if r.final_delta_pa < 0:
                    return QColor("#EF3340")
                return QColor("#94949E")
            if col == 13 and r.diff is not None:
                if r.diff > 0:
                    return QColor("#22C55E")
                if r.diff < 0:
                    return QColor("#EF3340")
            if col == 19:
                cr = self._ca_coord_by_uid.get(r.uid)
                if cr is not None:
                    if cr.delta_ca > 0:
                        return QColor("#22C55E")
                    if cr.delta_ca < 0:
                        return QColor("#EF3340")
                return QColor("#94949E")
            if col == 16:
                if is_writer_eligible(r) and r.uid in self._excluded_uids:
                    return QColor("#F59E0B")
                return QColor("#94949E")

        elif role == Qt.FontRole:
            if col in (0, 9, 13):
                f = QFont()
                f.setBold(True)
                return f

        elif role == Qt.ToolTipRole:
            if col == 15 and row_idx < len(self._reason_cache):
                return self._reason_cache[row_idx]

        return None


class DiscoveryFilterProxyModel(QSortFilterProxyModel):
    """Filter & numeric sort proxy over `DiscoveryTableModel` reusing `PlayerFilterCriteria`."""

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self._criteria = PlayerFilterCriteria()
        self._compiled: CompiledFilterCriteria = compile_filter_criteria(self._criteria)
        self.setDynamicSortFilter(False)

    def criteria(self) -> PlayerFilterCriteria:
        return self._criteria

    def set_criteria(self, criteria: PlayerFilterCriteria) -> None:
        self._criteria = criteria
        self._compiled = compile_filter_criteria(criteria)
        self.invalidateFilter()

    def filterAcceptsRow(self, source_row: int, source_parent: QModelIndex) -> bool:
        src = self.sourceModel()
        if not isinstance(src, DiscoveryTableModel):
            return True
        if self._criteria.is_empty():
            return True
        entry = src.entry_at(source_row)
        if entry is None:
            return False
        return matches_compiled_filter(entry.row, self._compiled, src.excluded_uids)

    def lessThan(self, left: QModelIndex, right: QModelIndex) -> bool:
        lv = left.data(Qt.UserRole)
        rv = right.data(Qt.UserRole)
        # Always push missing (None) values to the bottom regardless of sort order
        if lv is None and rv is None:
            return left.row() < right.row()
        if lv is None:
            return self.sortOrder() == Qt.DescendingOrder
        if rv is None:
            return self.sortOrder() == Qt.AscendingOrder
        if lv == rv:
            return left.row() < right.row()
        try:
            return lv < rv
        except TypeError:
            return str(lv) < str(rv)


class _DiscoveryCategoryCard(QFrame):
    """Clickable category card showing localized title, unfiltered total count, and description."""

    clicked = Signal(object)  # DiscoveryCategory

    def __init__(self, category: DiscoveryCategory, lang: str = "tr", parent=None) -> None:
        super().__init__(parent)
        self.category = category
        self._selected = False
        self._count = 0
        self._lang = lang

        self.setObjectName("DiscoveryCategoryCard")
        self.setCursor(Qt.PointingHandCursor)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self.setMinimumHeight(74)

        lay = QVBoxLayout(self)
        lay.setContentsMargins(10, 7, 10, 7)
        lay.setSpacing(3)

        top = QHBoxLayout()
        top.setSpacing(6)
        self.lbl_title = QLabel()
        self.lbl_title.setStyleSheet("font-size: 13px; font-weight: 700; color: #F1F1F3; background: transparent;")
        self.lbl_count = QLabel("0")
        self.lbl_count.setStyleSheet(
            "font-size: 14px; font-weight: 800; color: #EF3340; background: transparent;"
        )
        self.lbl_count.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        top.addWidget(self.lbl_title, 1)
        top.addWidget(self.lbl_count, 0)
        lay.addLayout(top)

        self.lbl_desc = QLabel()
        self.lbl_desc.setWordWrap(True)
        self.lbl_desc.setStyleSheet("font-size: 11px; color: #94949E; background: transparent;")
        lay.addWidget(self.lbl_desc)

        self._apply_style()
        self.retranslate(lang)

    def set_count(self, count: int) -> None:
        self._count = int(count)
        self.lbl_count.setText(fmt_int(self._count, self._lang))

    def set_selected(self, selected: bool) -> None:
        if self._selected == selected:
            return
        self._selected = selected
        self._apply_style()

    def _apply_style(self) -> None:
        if self._selected:
            self.setStyleSheet(
                "QFrame#DiscoveryCategoryCard { background: #261417; border: 1.5px solid #EF3340; border-radius: 7px; }"
            )
        else:
            self.setStyleSheet(
                "QFrame#DiscoveryCategoryCard { background: #1A1A1E; border: 1px solid #2E2E34; border-radius: 7px; }"
                "QFrame#DiscoveryCategoryCard:hover { border: 1px solid #52525B; background: #202026; }"
            )

    def retranslate(self, lang: str) -> None:
        self._lang = lang
        key = self.category.value
        self.lbl_title.setText(tr(lang, f"disc_cat_{key}"))
        self.lbl_desc.setText(tr(lang, f"disc_cat_{key}_desc"))
        self.lbl_count.setText(fmt_int(self._count, lang))

    def mousePressEvent(self, event) -> None:
        if event.button() == Qt.LeftButton:
            self.clicked.emit(self.category)
        super().mousePressEvent(event)


class PlayerDiscoveryTab(QWidget):
    """Main FMAE Player Discovery tab (read-only consumer of `DiscoverySummary`)."""

    insightsRequested = Signal(object, int)
    openInPlayersRequested = Signal(int, int)  # (uid, analysis_generation)

    def __init__(self, lang: str = "tr", parent=None) -> None:
        super().__init__(parent)
        self._lang = lang
        self._summary: DiscoverySummary | None = None
        self._analysis_generation: int = 0
        self._active_category: DiscoveryCategory = DiscoveryCategory.RISING_TALENTS
        self._selected_uid: int | None = None
        self._state: str = "empty"  # "empty", "stale", "loading", "error", "ready"
        self._error_text: str = ""
        self._user_sort_col: int = -1
        self._user_sort_order: Qt.SortOrder = Qt.AscendingOrder

        root = QVBoxLayout(self)
        root.setContentsMargins(10, 10, 10, 10)
        root.setSpacing(8)

        self.stack = QStackedWidget()
        root.addWidget(self.stack, 1)

        # Page 0: Empty / Stale / Loading / Error card
        state_page = QWidget()
        sp_lay = QVBoxLayout(state_page)
        sp_lay.addStretch(1)
        state_card = QFrame()
        state_card.setObjectName("DiscoveryStateCard")
        state_card.setMaximumWidth(640)
        state_card.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        state_card.setStyleSheet(
            "QFrame#DiscoveryStateCard { background: #1A1A1E; border: 1px solid #2E2E34; border-radius: 10px; padding: 18px; }"
        )
        sc_lay = QVBoxLayout(state_card)
        sc_lay.setSpacing(8)
        self.lbl_state_title = QLabel()
        self.lbl_state_title.setAlignment(Qt.AlignCenter)
        self.lbl_state_title.setStyleSheet("font-size: 16px; font-weight: 700; color: #F1F1F3; background: transparent;")
        self.lbl_state_body = QLabel()
        self.lbl_state_body.setAlignment(Qt.AlignCenter)
        self.lbl_state_body.setWordWrap(True)
        self.lbl_state_body.setStyleSheet("font-size: 13px; color: #94949E; background: transparent;")
        sc_lay.addWidget(self.lbl_state_title)
        sc_lay.addWidget(self.lbl_state_body)

        center_row = QHBoxLayout()
        center_row.addStretch(1)
        center_row.addWidget(state_card, 1)
        center_row.addStretch(1)
        sp_lay.addLayout(center_row)
        sp_lay.addStretch(1)
        self.stack.addWidget(state_page)

        # Page 1: Ready Discovery Workspace
        ready_page = QWidget()
        rp_lay = QVBoxLayout(ready_page)
        rp_lay.setContentsMargins(0, 0, 0, 0)
        rp_lay.setSpacing(8)

        # Period & multi-category transparency strip
        info_bar = QFrame()
        info_bar.setObjectName("DiscoveryInfoBar")
        info_bar.setStyleSheet(
            "QFrame#DiscoveryInfoBar { background: #18181C; border: 1px solid #2C2C32; border-radius: 6px; }"
        )
        ib_lay = QVBoxLayout(info_bar)
        ib_lay.setContentsMargins(10, 5, 10, 5)
        ib_lay.setSpacing(2)
        self.lbl_period_scope = QLabel()
        self.lbl_period_scope.setWordWrap(True)
        self.lbl_period_scope.setStyleSheet("font-size: 12px; font-weight: 600; color: #E4E4E7; background: transparent;")
        self.lbl_multi_note = QLabel()
        self.lbl_multi_note.setWordWrap(True)
        self.lbl_multi_note.setStyleSheet("font-size: 11px; color: #94949E; background: transparent;")
        ib_lay.addWidget(self.lbl_period_scope)
        ib_lay.addWidget(self.lbl_multi_note)
        rp_lay.addWidget(info_bar)

        # 6 Category Cards (3x2 grid — fits cleanly at 1024x680 and 1340x860)
        cards_grid = QGridLayout()
        cards_grid.setSpacing(6)
        self._cards: dict[DiscoveryCategory, _DiscoveryCategoryCard] = {}
        for idx, cat in enumerate(DISCOVERY_CATEGORY_ORDER):
            card = _DiscoveryCategoryCard(cat, lang=lang, parent=self)
            card.clicked.connect(self.select_category)
            self._cards[cat] = card
            cards_grid.addWidget(card, idx // 3, idx % 3)
        self._cards[self._active_category].set_selected(True)
        rp_lay.addLayout(cards_grid)

        # Independent Discovery Filter Panel (reusing PlayersFilterPanel without bulk bar)
        self.filter_panel = PlayersFilterPanel(lang=lang, parent=self, show_bulk_bar=False)
        self.filter_panel.criteriaChanged.connect(self._on_criteria_changed)
        rp_lay.addWidget(self.filter_panel)

        # Status & Action Strip (Showing X / Y | Default Sort | Open in Players)
        bar_row = QHBoxLayout()
        bar_row.setSpacing(8)
        self.lbl_showing = QLabel()
        self.lbl_showing.setStyleSheet("font-size: 12px; font-weight: 700; color: #E4E4E7;")
        self.lbl_empty_hint = QLabel()
        self.lbl_empty_hint.setStyleSheet("font-size: 12px; color: #F59E0B;")
        self.lbl_empty_hint.setVisible(False)
        self.btn_default_sort = QPushButton()
        self.btn_default_sort.setCursor(Qt.PointingHandCursor)
        self.btn_default_sort.clicked.connect(self.reset_to_default_sort)
        self.btn_open_players = QPushButton()
        self.btn_open_players.setObjectName("PrimaryButton")
        self.btn_open_players.setCursor(Qt.PointingHandCursor)
        self.btn_open_players.setEnabled(False)
        self.btn_open_players.clicked.connect(self._on_open_in_players_clicked)

        bar_row.addWidget(self.lbl_showing)
        bar_row.addWidget(self.lbl_empty_hint, 1)
        bar_row.addStretch(1)
        bar_row.addWidget(self.btn_default_sort)
        bar_row.addWidget(self.btn_open_players)
        rp_lay.addLayout(bar_row)

        # Vertical splitter: full-width horizontally scrollable table + compact detail box
        splitter = QSplitter(Qt.Vertical)
        splitter.setChildrenCollapsible(False)

        self.model = DiscoveryTableModel(lang=lang, parent=self)
        self.proxy = DiscoveryFilterProxyModel(self)
        self.proxy.setSourceModel(self.model)

        self.table = QTableView()
        self.table.setModel(self.proxy)
        self.table.setSortingEnabled(True)
        self.table.setAlternatingRowColors(True)
        self.table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SingleSelection)
        self.table.setHorizontalScrollBarPolicy(Qt.ScrollBarAsNeeded)
        self.table.setHorizontalScrollMode(QAbstractItemView.ScrollPerPixel)
        self.table.setItemDelegate(_NoFocusDelegate(self.table))
        self.table.verticalHeader().setVisible(False)
        self.table.verticalHeader().setDefaultSectionSize(26)

        hdr = self.table.horizontalHeader()
        hdr.setSectionResizeMode(QHeaderView.Interactive)
        hdr.setStretchLastSection(False)
        for col_i, w in enumerate(_COL_WIDTHS):
            self.table.setColumnWidth(col_i, w)
        hdr.sortIndicatorChanged.connect(self._on_sort_indicator_changed)

        self.table.selectionModel().currentRowChanged.connect(self._on_current_row_changed)
        self.table.doubleClicked.connect(self._on_table_double_clicked)
        splitter.addWidget(self.table)

        # Compact Player Detail Panel
        detail_frame = QFrame()
        detail_frame.setObjectName("DiscoveryDetailFrame")
        detail_frame.setStyleSheet(
            "QFrame#DiscoveryDetailFrame { background: #18181C; border: 1px solid #2C2C32; border-radius: 6px; }"
        )
        df_lay = QVBoxLayout(detail_frame)
        df_lay.setContentsMargins(10, 6, 10, 6)
        df_lay.setSpacing(4)
        self.lbl_det_title = QLabel()
        self.lbl_det_title.setStyleSheet("font-size: 13px; font-weight: 700; color: #F1F1F3; background: transparent;")
        self.txt_detail = QPlainTextEdit()
        self.txt_detail.setReadOnly(True)
        self.txt_detail.setMinimumHeight(92)
        self.txt_detail.setMaximumHeight(160)
        self.txt_detail.setStyleSheet(
            "QPlainTextEdit { background: #121215; color: #D4D4DC; border: 1px solid #2A2A30; "
            "border-radius: 4px; font-size: 12px; padding: 4px; }"
        )
        detail_title = QHBoxLayout()
        detail_title.addWidget(self.lbl_det_title, 1)
        self.btn_insights = QPushButton()
        self.btn_insights.setEnabled(False)
        self.btn_insights.clicked.connect(self._request_insights)
        detail_title.addWidget(self.btn_insights)
        df_lay.addLayout(detail_title)
        df_lay.addWidget(self.txt_detail)
        splitter.addWidget(detail_frame)

        splitter.setStretchFactor(0, 4)
        splitter.setStretchFactor(1, 1)
        rp_lay.addWidget(splitter, 1)

        self.stack.addWidget(ready_page)
        self.retranslate(lang)
        self._render_state_page()

    # =========================================================================
    # Public Lifecycle API (called by MainWindow)
    # =========================================================================
    def set_ca_overlay(self, coord_by_save_uid: dict[int, object] | None, period_label: str = "") -> None:
        self._ca_coord_by_uid = dict(coord_by_save_uid) if coord_by_save_uid else {}
        self._ca_period_label = period_label
        self.model.set_ca_overlay(self._ca_coord_by_uid)
        has_ca = bool(self._ca_coord_by_uid)
        for c in range(17, 22):
            self.table.setColumnHidden(c, not has_ca)
        if self._selected_uid is not None:
            self._render_selected_detail()

    def clear_analysis(self, *, stale: bool = False) -> None:
        self._summary = None
        self._selected_uid = None
        self._error_text = ""
        self._state = "stale" if stale else "empty"
        self.model.clear()
        for card in self._cards.values():
            card.set_count(0)
        self.btn_open_players.setEnabled(False)
        self.btn_insights.setEnabled(False)
        self._render_detail_panel()
        self._render_state_page()
        self.stack.setCurrentIndex(0)

    def set_loading(self) -> None:
        self._summary = None
        self._selected_uid = None
        self._error_text = ""
        self._state = "loading"
        self.model.clear()
        self.btn_open_players.setEnabled(False)
        self.btn_insights.setEnabled(False)
        self._render_state_page()
        self.stack.setCurrentIndex(0)

    def set_error(self, err: str) -> None:
        self._summary = None
        self._selected_uid = None
        self._error_text = err
        self._state = "error"
        self.model.clear()
        self.btn_open_players.setEnabled(False)
        self.btn_insights.setEnabled(False)
        self._render_state_page()
        self.stack.setCurrentIndex(0)

    def set_discovery_result(
        self,
        summary: DiscoverySummary,
        *,
        rows: Sequence[AnalyticsPlayerRow],
        excluded_uids: frozenset[int] | set[int],
        analysis_generation: int,
    ) -> None:
        """Bind a freshly computed `DiscoverySummary` for `analysis_generation`."""
        self._summary = summary
        self._analysis_generation = analysis_generation
        self._selected_uid = None
        self._error_text = ""
        self._state = "ready"

        for cat in DISCOVERY_CATEGORY_ORDER:
            self._cards[cat].set_count(summary.counts.get(cat, 0))

        self.filter_panel.set_package_multi_season(summary.is_multi_season)
        self.filter_panel.populate_metadata_options(rows, is_new_analysis=True)
        self._load_active_category(excluded_uids=excluded_uids, reset_sort=True)
        self._render_period_banner()
        self.stack.setCurrentIndex(1)

    def update_exclusions(self, excluded_uids: frozenset[int] | set[int]) -> None:
        """Sync exclusion column, Effective PA, and detail without recomputing Discovery."""
        self.model.update_exclusions(excluded_uids)
        if self._state != "ready":
            return
        crit = self.proxy.criteria()
        needs_refilter = (
            crit.exclusion_filter != EXCLUSION_ALL
            or crit.effective_pa_min is not None
            or crit.effective_pa_max is not None
        )
        if needs_refilter:
            self.proxy.invalidateFilter()
            self._update_showing_counter()
        if self._user_sort_col in (8, 16):
            self.proxy.sort(self._user_sort_col, self._user_sort_order)
        self._render_detail_panel()

    def active_category(self) -> DiscoveryCategory:
        return self._active_category

    def selected_uid(self) -> int | None:
        return self._selected_uid

    def select_category(self, category: DiscoveryCategory) -> None:
        """Switch active Discovery category without re-running analysis or losing filters."""
        if category not in self._cards:
            return
        self._active_category = category
        for cat, card in self._cards.items():
            card.set_selected(cat == category)
        if self._summary is not None and self._state == "ready":
            self._load_active_category(excluded_uids=None, reset_sort=True)

    def reset_to_default_sort(self) -> None:
        """Restore exact 016.2 deterministic category sort order."""
        self._user_sort_col = -1
        self._user_sort_order = Qt.AscendingOrder
        hdr = self.table.horizontalHeader()
        hdr.blockSignals(True)
        hdr.setSortIndicator(-1, Qt.AscendingOrder)
        hdr.blockSignals(False)
        self.proxy.sort(-1)

    def retranslate(self, lang: str) -> None:
        """Update all UI text in-place while preserving category, filters, sort, and selection."""
        self._lang = lang
        prev_uid = self._selected_uid

        for card in self._cards.values():
            card.retranslate(lang)

        self.filter_panel.retranslate(lang)
        self.model.set_language(lang)
        self.lbl_multi_note.setText(tr(lang, "disc_multi_note"))
        self.btn_default_sort.setText(tr(lang, "disc_btn_default_sort"))
        self.btn_insights.setText(tr(lang, "ins_title"))
        self.btn_open_players.setText(tr(lang, "disc_btn_open_players"))

        self._render_state_page()
        self._render_period_banner()
        self._update_showing_counter()

        # Restore selection and re-render detail in the new language
        if prev_uid is not None and self._state == "ready":
            self._selected_uid = prev_uid
            self._reselect_uid(prev_uid)
        self._render_detail_panel()

    # =========================================================================
    # Internal Helpers
    # =========================================================================
    def _load_active_category(
        self,
        *,
        excluded_uids: frozenset[int] | set[int] | None,
        reset_sort: bool,
    ) -> None:
        if self._summary is None:
            return
        entries = self._summary.entries_for(self._active_category)
        self.model.set_entries(self._active_category, entries, excluded_uids=excluded_uids)
        if reset_sort:
            self.reset_to_default_sort()
        self.proxy.invalidateFilter()
        self._update_showing_counter()
        if self._selected_uid is not None and not self._reselect_uid(self._selected_uid):
            self._selected_uid = None
        self._render_detail_panel()

    def _reselect_uid(self, uid: int) -> bool:
        src_row = self.model.row_for_uid(uid)
        if src_row is None:
            return False
        proxy_idx = self.proxy.mapFromSource(self.model.index(src_row, 0))
        if not proxy_idx.isValid():
            return False
        self.table.selectRow(proxy_idx.row())
        return True

    def _render_state_page(self) -> None:
        t = lambda k, **kw: tr(self._lang, k, **kw)
        if self._state == "loading":
            self.lbl_state_title.setText(t("disc_loading_title"))
            self.lbl_state_body.setText(t("disc_loading_body"))
        elif self._state == "stale":
            self.lbl_state_title.setText(t("disc_stale_title"))
            self.lbl_state_body.setText(t("disc_stale_body"))
        elif self._state == "error":
            self.lbl_state_title.setText(t("disc_error_title"))
            self.lbl_state_body.setText(t("disc_error_body", err=self._error_text))
        else:
            self.lbl_state_title.setText(t("disc_empty_title"))
            self.lbl_state_body.setText(t("disc_empty_body"))

    def _render_period_banner(self) -> None:
        if self._summary is None:
            self.lbl_period_scope.setText("")
            return
        s = self._summary
        scope_key = f"disc_period_{s.period_scope}"
        self.lbl_period_scope.setText(
            tr(
                self._lang,
                scope_key,
                rising=fmt_int(s.min_minutes_rising, self._lang),
                std=fmt_int(s.min_minutes_standard, self._lang),
            )
        )

    def _update_showing_counter(self) -> None:
        total = self.model.rowCount()
        shown = self.proxy.rowCount()
        self.lbl_showing.setText(
            tr(
                self._lang,
                "disc_showing_count",
                shown=fmt_int(shown, self._lang),
                total=fmt_int(total, self._lang),
            )
        )
        if self._state != "ready":
            self.lbl_empty_hint.setVisible(False)
            return
        if total == 0:
            self.lbl_empty_hint.setText(tr(self._lang, "disc_no_category_results"))
            self.lbl_empty_hint.setVisible(True)
        elif shown == 0:
            self.lbl_empty_hint.setText(
                tr(self._lang, "disc_no_filter_results", total=fmt_int(total, self._lang))
            )
            self.lbl_empty_hint.setVisible(True)
        else:
            self.lbl_empty_hint.setVisible(False)

    def _on_criteria_changed(self, criteria: PlayerFilterCriteria) -> None:
        self.proxy.set_criteria(criteria)
        self._update_showing_counter()
        if self._selected_uid is not None and not self._reselect_uid(self._selected_uid):
            self._selected_uid = None
            self._render_detail_panel()

    def _on_sort_indicator_changed(self, col: int, order: Qt.SortOrder) -> None:
        self._user_sort_col = col
        self._user_sort_order = order

    def _on_current_row_changed(self, current: QModelIndex, _prev: QModelIndex) -> None:
        if not current.isValid():
            self._selected_uid = None
            self._render_detail_panel()
            return
        src_idx = self.proxy.mapToSource(current)
        entry = self.model.entry_at(src_idx.row())
        self._selected_uid = entry.row.uid if entry is not None else None
        self._render_detail_panel()

    def _on_table_double_clicked(self, index: QModelIndex) -> None:
        if not index.isValid() or self._state != "ready":
            return
        src_idx = self.proxy.mapToSource(index)
        entry = self.model.entry_at(src_idx.row())
        if entry is not None:
            self.openInPlayersRequested.emit(entry.row.uid, self._analysis_generation)

    def _on_open_in_players_clicked(self) -> None:
        if self._selected_uid is not None and self._state == "ready":
            self.openInPlayersRequested.emit(self._selected_uid, self._analysis_generation)

    def _request_insights(self) -> None:
        if self._selected_uid is not None and self._state == "ready":
            self.insightsRequested.emit(self._selected_uid, self._analysis_generation)

    def _render_detail_panel(self) -> None:
        t = lambda k, **kw: tr(self._lang, k, **kw)
        if self._selected_uid is None or self._state != "ready":
            self.lbl_det_title.setText(t("disc_det_placeholder"))
            self.txt_detail.clear()
            self.btn_open_players.setEnabled(False)
            self.btn_insights.setEnabled(False)
            return

        src_row = self.model.row_for_uid(self._selected_uid)
        if src_row is None:
            self.lbl_det_title.setText(t("disc_det_placeholder"))
            self.txt_detail.clear()
            self.btn_open_players.setEnabled(False)
            self.btn_insights.setEnabled(False)
            return

        entry = self.model.entry_at(src_row)
        if entry is None:
            self.btn_open_players.setEnabled(False)
            self.btn_insights.setEnabled(False)
            return

        r = entry.row
        self.btn_open_players.setEnabled(True)
        self.btn_insights.setEnabled(True)
        self.lbl_det_title.setText(t("disc_det_title", name=r.name, uid=r.unique_id or r.uid))

        unk = t("ga_unknown")
        pos_lbl = t(_POS_I18N.get(r.pos_group, "ga_unknown"))
        rep_s = fmt_int(r.club_reputation, self._lang) if r.club_reputation is not None else unk
        epa = effective_pa(r, self.model.excluded_uids)
        delta_s = f"{r.final_delta_pa:+d}" if r.final_delta_pa != 0 else "0"

        lg_min_s = fmt_int(r.league_minutes, self._lang) if r.league_minutes > 0 else "-"
        tot_min_s = fmt_int(r.total_minutes, self._lang) if r.total_minutes > 0 else "-"
        rat_s = fmt_float(r.league_rating, 2, self._lang) if r.league_rating is not None else "-"
        exp_s = fmt_float(r.expected_rating, 2, self._lang) if r.expected_rating is not None else "-"
        if r.diff is None:
            diff_s = "-"
        else:
            sign = "+" if r.diff > 0 else ("-" if r.diff < 0 else "")
            diff_s = f"{sign}{fmt_float(abs(r.diff), 2, self._lang)}"
        rel_s = f"{int(round(r.playing_time_reliability * 100))}%" if r.playing_time_reliability is not None else "-"

        is_multi = bool(self._summary and self._summary.is_multi_season)
        perf_key = "disc_det_perf_multi" if is_multi else "disc_det_perf"

        all_cats = ", ".join(t(f"disc_cat_{c.value}") for c in entry.categories)
        cat_reasons = format_discovery_reasons_summary(entry, self._active_category, self._lang)
        excl_lbl = self.model._exclusion_label(r)

        lines = [
            t(
                "disc_det_identity",
                age=r.age if r.age is not None else "-",
                pos=pos_lbl,
                club=r.club_name or unk,
                rep=rep_s,
            ),
            t(
                "disc_det_meta",
                nat=r.nation_name or unk,
                club_nat=r.club_nation_name or unk,
                league=r.current_comp_name or unk,
            ),
            t(
                "disc_det_ability",
                ca=r.ca,
                old_pa=r.old_pa if r.old_pa is not None else "-",
                gap=entry.ca_pa_gap,
                prop_pa=r.proposed_pa if r.proposed_pa is not None else "-",
                eff_pa=epa if epa is not None else "-",
                delta=delta_s,
            ),
        ]
        cr = getattr(self, "_ca_coord_by_uid", {}).get(r.uid)
        if cr is not None:
            is_ex = r.uid in self.model.excluded_uids
            eff_ca = cr.old_ca if is_ex else cr.final_ca
            dca_s = f"{cr.delta_ca:+d}" if cr.delta_ca != 0 else "0"
            lines.append(
                t(
                    "disc_det_ca_ability",
                    cur_ca=cr.old_ca,
                    prop_ca=cr.final_ca,
                    eff_ca=eff_ca,
                    delta_ca=dca_s,
                    period=getattr(self, "_ca_period_label", "") or "-",
                )
            )
        lines.extend([
            t(
                perf_key,
                lg_min=lg_min_s,
                tot_min=tot_min_s,
                rat=rat_s,
                exp=exp_s,
                diff=diff_s,
                rel=rel_s,
                delta=delta_s,
            ),
            t("disc_det_categories", cats=all_cats),
            t("disc_det_reasons", reasons=cat_reasons),
            t("disc_det_excl", status=excl_lbl),
        ])
        if (
            entry.injury_status == INJURY_STATUS_UNVERIFIED
            and self._active_category in (DiscoveryCategory.UNDERPERFORMERS, DiscoveryCategory.UNFULFILLED_POTENTIAL)
        ):
            lines.append(t("disc_det_injury_unverified"))
        self.txt_detail.setPlainText("\n".join(lines))
