"""Virtualized high-performance bilingual Qt Table & Filter models for FMAE v1.0.0."""
from __future__ import annotations

from PySide6.QtCore import QAbstractTableModel, QModelIndex, QSortFilterProxyModel, Qt, Signal
from PySide6.QtGui import QColor

from fmde_desktop.i18n import fmt_float, tr, translate_reason

COL_KEYS = [
    "col_excl",
    "col_name",
    "col_uid",
    "col_age",
    "col_pos",
    "col_club",
    "col_league",
    "col_season",
    "col_apps",
    "col_mins",
    "col_rat",
    "col_ca",
    "col_old_pa",
    "col_new_pa",
    "col_delta",
    "col_status",
    "col_pro",
    "col_sub",
    "col_yr",
    "col_bt",
    "col_act",
    "col_rel",
    "col_rs",
    "col_conf",
    "col_reason",
]


def _ev_delta(ev) -> int:
    return getattr(ev, "final_delta_pa", getattr(ev, "delta_pa", 0))


class PlayerTableModel(QAbstractTableModel):
    """Virtualized O(1)-cell-access model capable of 100k+ players with TR/EN localization."""

    exclusionsChanged = Signal()

    def __init__(self, lang: str = "tr", parent=None) -> None:
        super().__init__(parent)
        self._lang = lang
        self._rows: list = []
        self._excluded_uids: set[int] = set()

    def set_language(self, lang: str) -> None:
        if lang != self._lang:
            self._lang = lang
            self.headerDataChanged.emit(Qt.Horizontal, 0, len(COL_KEYS) - 1)
            if self._rows:
                self.dataChanged.emit(self.index(0, 0), self.index(len(self._rows) - 1, len(COL_KEYS) - 1))

    def set_evaluations(self, evals: list) -> None:
        self.beginResetModel()
        self._rows = list(evals)
        self._excluded_uids.clear()
        self.endResetModel()

    def rowCount(self, parent: QModelIndex = QModelIndex()) -> int:
        return 0 if parent.isValid() else len(self._rows)

    def columnCount(self, parent: QModelIndex = QModelIndex()) -> int:
        return 0 if parent.isValid() else len(COL_KEYS)

    def headerData(self, section: int, orientation: Qt.Orientation, role: int = Qt.DisplayRole):
        if role == Qt.DisplayRole and orientation == Qt.Horizontal:
            return tr(self._lang, COL_KEYS[section])
        return None

    def get_evaluation(self, row: int):
        if 0 <= row < len(self._rows):
            return self._rows[row]
        return None

    def is_excluded(self, uid: int) -> bool:
        return uid in self._excluded_uids

    def excluded_uids(self) -> set[int]:
        return set(self._excluded_uids)

    def set_excluded(self, uid: int, excluded: bool) -> None:
        was = uid in self._excluded_uids
        if excluded:
            self._excluded_uids.add(uid)
        else:
            self._excluded_uids.discard(uid)
        for idx, ev in enumerate(self._rows):
            if ev.uid == uid:
                self.dataChanged.emit(self.index(idx, 0), self.index(idx, len(COL_KEYS) - 1))
                break
        if (uid in self._excluded_uids) != was:
            self.exclusionsChanged.emit()

    def set_excluded_bulk(self, uids: set[int] | list[int], excluded: bool) -> None:
        """Bulk-update exclusions with a single `exclusionsChanged` notification."""
        before = len(self._excluded_uids)
        uid_set = set(uids)
        if excluded:
            self._excluded_uids.update(uid_set)
        else:
            self._excluded_uids.difference_update(uid_set)
        if self._rows:
            self.dataChanged.emit(self.index(0, 0), self.index(len(self._rows) - 1, len(COL_KEYS) - 1))
        if len(self._excluded_uids) != before or uid_set:
            self.exclusionsChanged.emit()

    def flags(self, index: QModelIndex) -> Qt.ItemFlags:
        base = super().flags(index)
        if index.isValid() and index.column() == 0:
            if _ev_delta(self._rows[index.row()]) != 0:
                return base | Qt.ItemIsUserCheckable
        return base

    def setData(self, index: QModelIndex, value, role: int = Qt.EditRole) -> bool:
        if index.isValid() and index.column() == 0 and role == Qt.CheckStateRole:
            ev = self._rows[index.row()]
            if _ev_delta(ev) != 0:
                was = ev.uid in self._excluded_uids
                if Qt.CheckState(value) == Qt.Checked:
                    self._excluded_uids.add(ev.uid)
                else:
                    self._excluded_uids.discard(ev.uid)
                self.dataChanged.emit(index, self.index(index.row(), len(COL_KEYS) - 1))
                if (ev.uid in self._excluded_uids) != was:
                    self.exclusionsChanged.emit()
                return True
        return False

    def _status_text(self, status: str) -> str:
        m = {
            "evaluated_up": "st_up",
            "evaluated_down": "st_down",
            "evaluated_unchanged": "st_unch",
            "skipped": "st_skip",
        }
        return tr(self._lang, m.get(status, status))

    def data(self, index: QModelIndex, role: int = Qt.DisplayRole):
        if not index.isValid():
            return None
        ev = self._rows[index.row()]
        col = index.column()
        d = _ev_delta(ev)

        if role == Qt.CheckStateRole and col == 0:
            if d == 0:
                return None
            return Qt.Checked if ev.uid in self._excluded_uids else Qt.Unchecked

        if role == Qt.UserRole:
            if col == 0:
                return 1 if ev.uid in self._excluded_uids else 0
            if col == 1:
                return ev.name.casefold()
            if col == 2:
                return ev.unique_id if ev.unique_id is not None else ev.uid
            if col == 3:
                return ev.age if ev.age is not None else -1
            if col == 4:
                return ev.pos_group.value
            if col == 5:
                return (ev.club_name or "").casefold()
            if col == 6:
                return ev.competition_ref if ev.competition_ref is not None else -1
            if col == 7:
                return ev.season_year if ev.season_year is not None else -1
            if col == 8:
                return ev.league_apps
            if col == 9:
                return ev.league_minutes
            if col == 10:
                return ev.league_rating if ev.league_rating is not None else -1.0
            if col == 11:
                return ev.ca
            if col == 12:
                return ev.old_pa if ev.old_pa is not None else -1
            if col == 13:
                return ev.new_pa if ev.new_pa is not None else -1
            if col == 14:
                return d
            if col == 15:
                return ev.status
            if col == 16:
                return getattr(ev, "pro_delta", d)
            if col == 17:
                return getattr(ev, "sub_delta", 0)
            if col == 18:
                return getattr(ev, "youth_delta", 0) + getattr(ev, "reserve_delta", 0) + getattr(ev, "ambiguous_delta", 0)
            if col == 19:
                return getattr(ev, "breakthrough_delta", 0)
            if col == 20:
                return -getattr(ev, "base_activity_loss", 0.0)
            if col == 21:
                return getattr(ev, "injury_relief_amount", 0.0)
            if col == 22:
                return getattr(ev, "roll_season_delta", 0)
            if col == 23:
                return getattr(ev, "data_confidence", "KESIN")
            if col == 24:
                return (ev.reason or "").casefold()

        if role == Qt.DisplayRole:
            if col == 0:
                return tr(self._lang, "col_excl") if ev.uid in self._excluded_uids else ""
            if col == 1:
                return ev.name
            if col == 2:
                return str(ev.unique_id if ev.unique_id is not None else ev.uid)
            if col == 3:
                return str(ev.age) if ev.age is not None else "-"
            if col == 4:
                return ev.pos_group.value
            if col == 5:
                return ev.club_name or "-"
            if col == 6:
                lbl = "Lig" if self._lang == "tr" else "League"
                return f"{lbl} #{ev.competition_ref}" if ev.competition_ref is not None else "-"
            if col == 7:
                return str(ev.season_year) if ev.season_year is not None else "-"
            if col == 8:
                return str(ev.league_apps)
            if col == 9:
                return str(ev.league_minutes)
            if col == 10:
                return fmt_float(ev.league_rating, 2, self._lang) if ev.league_rating is not None else "-"
            if col == 11:
                return str(ev.ca)
            if col == 12:
                return str(ev.old_pa) if ev.old_pa is not None else "-"
            if col == 13:
                return str(ev.new_pa) if ev.new_pa is not None else "-"
            if col == 14:
                return f"{d:+d}" if d != 0 else "0"
            if col == 15:
                if ev.uid in self._excluded_uids:
                    return tr(self._lang, "st_excl")
                return self._status_text(ev.status)
            if col == 16:
                v = getattr(ev, "pro_delta", d)
                return f"{v:+d}" if v != 0 else "0"
            if col == 17:
                v = getattr(ev, "sub_delta", 0)
                return f"{v:+d}" if v != 0 else "0"
            if col == 18:
                v = getattr(ev, "youth_delta", 0) + getattr(ev, "reserve_delta", 0) + getattr(ev, "ambiguous_delta", 0)
                return f"{v:+d}" if v != 0 else "0"
            if col == 19:
                v = getattr(ev, "breakthrough_delta", 0)
                return f"+{v}" if v > 0 else "0"
            if col == 20:
                v = getattr(ev, "base_activity_loss", 0.0)
                return f"-{fmt_float(v, 2, self._lang)}" if v > 0 else "0"
            if col == 21:
                v = getattr(ev, "injury_relief_amount", 0.0)
                return f"+{fmt_float(v, 2, self._lang)}" if v > 0 else "0"
            if col == 22:
                v = getattr(ev, "roll_season_delta", 0)
                return f"{v:+d}" if v != 0 else "0"
            if col == 23:
                return getattr(ev, "data_confidence", "KESIN")
            if col == 24:
                return translate_reason(ev.reason or "-", self._lang)

        if role == Qt.ForegroundRole:
            if ev.uid in self._excluded_uids:
                return QColor("#F59E0B")
            if col == 14:
                if d > 0:
                    return QColor("#22C55E")
                if d < 0:
                    return QColor("#EF3340")
            if col == 15 and ev.status == "skipped":
                return QColor("#94949E")

        if role == Qt.TextAlignmentRole and col in (2, 3, 7, 8, 9, 10, 11, 12, 13, 14, 16, 17, 18, 19, 20, 21, 22):
            return int(Qt.AlignRight | Qt.AlignVCenter)

        return None


class PlayerFilterProxyModel(QSortFilterProxyModel):
    """Fast multi-criteria filter + numeric sort proxy for PlayerTableModel."""

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.setSortRole(Qt.UserRole)
        self.search_text = ""
        self.club_text = ""
        self.pos_group = "ALL"
        self.status_filter = "ALL"

    def update_filters(
        self,
        *,
        search_text: str,
        club_text: str,
        pos_group: str,
        status_filter: str,
    ) -> None:
        self.search_text = search_text.strip().casefold()
        self.club_text = club_text.strip().casefold()
        self.pos_group = pos_group
        self.status_filter = status_filter
        self.invalidateFilter()

    def filterAcceptsRow(self, source_row: int, source_parent: QModelIndex) -> bool:
        model: PlayerTableModel = self.sourceModel()  # type: ignore[assignment]
        ev = model.get_evaluation(source_row)
        if ev is None:
            return False
        if self.search_text:
            uid_s = str(ev.unique_id if ev.unique_id is not None else ev.uid)
            if self.search_text not in ev.name.casefold() and self.search_text not in uid_s:
                return False
        if self.club_text and self.club_text not in (ev.club_name or "").casefold():
            return False
        if self.pos_group != "ALL" and ev.pos_group.value != self.pos_group:
            return False
        if self.status_filter != "ALL" and ev.status != self.status_filter:
            return False
        return True
