"""Virtualized high-performance bilingual Qt Table & Filter models for FMAE."""
from __future__ import annotations

from dataclasses import replace
from typing import Iterable

from PySide6.QtCore import QAbstractTableModel, QModelIndex, QSortFilterProxyModel, Qt, Signal
from PySide6.QtGui import QColor

from fmde.analytics.global_analysis import AnalyticsPlayerRow, is_writer_eligible
from fmde.analytics.player_filter import (
    BULK_CLEAR_ALL,
    BULK_REMOVE_FILTERED,
    EXCLUSION_ALL,
    EXCLUSION_EXCLUDED,
    EXCLUSION_INCLUDED,
    STATUS_ALL,
    STATUS_CHANGED,
    VALID_BULK_ACTIONS,
    BulkExclusionPreview,
    CompiledFilterCriteria,
    FilteredScopeSummary,
    PlayerFilterCriteria,
    compile_filter_criteria,
    matches_compiled_filter,
    preview_bulk_exclusion as _preview_bulk_exclusion,
    summarize_filtered_scope as _summarize_filtered_scope,
    tr_fold,
)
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
    "col_new_ca",
    "col_delta_ca",
    "col_ca_mins",
    "col_ca_rat",
    "col_ca_status",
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


def _is_eval_writer_eligible(ev) -> bool:
    """Fallback writer-eligibility check when `AnalyticsPlayerRow` is not yet attached."""
    if getattr(ev, "is_retired", False) or ev.ca <= 0:
        return False
    old_pa = ev.old_pa
    new_pa = ev.new_pa
    if old_pa is None or new_pa is None:
        return False
    if not (1 <= old_pa <= 200 and 1 <= new_pa <= 200):
        return False
    if new_pa < ev.ca:
        return False
    return (new_pa - old_pa) != 0 and _ev_delta(ev) != 0


def _eval_effective_pa(ev, excluded_uids: set[int] | frozenset[int]) -> int | None:
    if ev.old_pa is None:
        return None
    if _is_eval_writer_eligible(ev) and ev.uid not in excluded_uids:
        return ev.new_pa
    return ev.old_pa


def _matches_eval_non_metadata(
    ev,
    compiled: CompiledFilterCriteria,
    excluded_uids: set[int] | frozenset[int],
    *,
    name_folded: str,
    uid_str: str,
    club_folded: str,
) -> bool:
    """Fallback matcher for non-metadata criteria before `AnalyticsPlayerRow` arrives."""
    c = compiled.raw

    if c.require_valid_capa:
        if ev.ca <= 0 or ev.old_pa is None or not (1 <= ev.old_pa <= 200):
            return False

    d = _ev_delta(ev)
    st_f = c.status_filter
    if st_f != STATUS_ALL:
        if st_f == STATUS_CHANGED:
            if d == 0:
                return False
        elif ev.status != st_f:
            return False

    if c.pos_group != "ALL" and ev.pos_group.value != c.pos_group:
        return False

    ex_f = c.exclusion_filter
    if ex_f != EXCLUSION_ALL:
        is_ex = ev.uid in excluded_uids
        if ex_f == EXCLUSION_EXCLUDED and not is_ex:
            return False
        if ex_f == EXCLUSION_INCLUDED and is_ex:
            return False

    if c.age_unknown_only:
        if ev.age is not None and ev.age >= 0:
            return False
    elif compiled.has_age_range:
        age = ev.age
        if age is None or age < 0:
            return False
        if c.age_min is not None and age < c.age_min:
            return False
        if c.age_max is not None and age > c.age_max:
            return False

    if compiled.has_ca_range:
        if c.ca_min is not None and ev.ca < c.ca_min:
            return False
        if c.ca_max is not None and ev.ca > c.ca_max:
            return False

    if compiled.has_current_pa_range:
        if ev.old_pa is None:
            return False
        if c.current_pa_min is not None and ev.old_pa < c.current_pa_min:
            return False
        if c.current_pa_max is not None and ev.old_pa > c.current_pa_max:
            return False

    if compiled.has_proposed_pa_range:
        if ev.new_pa is None:
            return False
        if c.proposed_pa_min is not None and ev.new_pa < c.proposed_pa_min:
            return False
        if c.proposed_pa_max is not None and ev.new_pa > c.proposed_pa_max:
            return False

    if compiled.has_effective_pa_range:
        epa = _eval_effective_pa(ev, excluded_uids)
        if epa is None:
            return False
        if c.effective_pa_min is not None and epa < c.effective_pa_min:
            return False
        if c.effective_pa_max is not None and epa > c.effective_pa_max:
            return False

    if compiled.has_delta_range:
        if c.delta_pa_min is not None and d < c.delta_pa_min:
            return False
        if c.delta_pa_max is not None and d > c.delta_pa_max:
            return False

    if compiled.has_minutes_range:
        tot_m = getattr(ev, "total_minutes", 0)
        mins = tot_m if tot_m > 0 else ev.league_minutes
        if c.minutes_min is not None and mins < c.minutes_min:
            return False
        if c.minutes_max is not None and mins > c.minutes_max:
            return False

    if compiled.has_rating_range:
        rat = ev.league_rating
        if rat is None:
            return False
        if c.rating_min is not None and rat < c.rating_min:
            return False
        if c.rating_max is not None and rat > c.rating_max:
            return False

    if compiled.search_folded:
        if (
            compiled.search_folded not in name_folded
            and compiled.search_folded not in uid_str
            and compiled.search_folded not in str(ev.uid)
        ):
            return False

    if compiled.club_folded and compiled.club_folded not in club_folded:
        return False

    return True


class PlayerTableModel(QAbstractTableModel):
    """Virtualized O(1)-cell-access model capable of 150k+ players with TR/EN localization."""

    exclusionsChanged = Signal()
    metadataReadyChanged = Signal(bool)

    def __init__(self, lang: str = "tr", parent=None) -> None:
        super().__init__(parent)
        self._lang = lang
        self._rows: list = []
        self._uid_to_row: dict[int, int] = {}
        self._excluded_uids: set[int] = set()
        self._analysis_generation: int = 0
        self._metadata_ready: bool = True
        self._analytics_by_uid: dict[int, AnalyticsPlayerRow] = {}
        self._analytics_per_row: list[AnalyticsPlayerRow | None] = []
        self._all_rows_have_analytics: bool = False
        # Pre-folded normalized search caches (rebuilt once per analysis / metadata attach)
        self._name_folded: list[str] = []
        self._uid_strs: list[str] = []
        self._club_folded: list[str] = []
        self._league_folded: list[str] = []
        # FMAE-CA-03: Coordinated CA/PA overlay keyed by save uid
        self._coord_by_uid: dict[int, object] = {}
        self._exec_mode_str: str = "pa_only"

    @property
    def analysis_generation(self) -> int:
        return self._analysis_generation

    @property
    def metadata_ready(self) -> bool:
        return self._metadata_ready

    def set_language(self, lang: str) -> None:
        if lang != self._lang:
            self._lang = lang
            self.headerDataChanged.emit(Qt.Horizontal, 0, len(COL_KEYS) - 1)
            if self._rows:
                self.dataChanged.emit(self.index(0, 0), self.index(len(self._rows) - 1, len(COL_KEYS) - 1))

    def set_evaluations(
        self,
        evals: list,
        *,
        analytics_rows: Iterable[AnalyticsPlayerRow] | None = None,
        generation: int | None = None,
        coordinated_by_uid: dict[int, object] | None = None,
        exec_mode_str: str = "pa_only",
    ) -> None:
        self.beginResetModel()
        self._coord_by_uid = dict(coordinated_by_uid) if coordinated_by_uid else {}
        self._exec_mode_str = exec_mode_str
        self._analysis_generation = (
            int(generation) if generation is not None else (self._analysis_generation + 1)
        )
        self._rows = list(evals)
        n = len(self._rows)
        self._uid_to_row = {ev.uid: idx for idx, ev in enumerate(self._rows)}
        self._excluded_uids.clear()
        self._name_folded = [tr_fold(ev.name) for ev in self._rows]
        self._uid_strs = [str(ev.unique_id if ev.unique_id is not None else ev.uid) for ev in self._rows]
        self._club_folded = [tr_fold(ev.club_name or "") for ev in self._rows]
        self._league_folded = [""] * n
        self._analytics_by_uid = {}
        self._analytics_per_row = [None] * n
        self._all_rows_have_analytics = False
        self._metadata_ready = n == 0

        if analytics_rows is not None and n > 0:
            self._bind_analytics_rows_internal(analytics_rows)

        self.endResetModel()
        self.metadataReadyChanged.emit(self._metadata_ready)

    def _bind_analytics_rows_internal(self, rows: Iterable[AnalyticsPlayerRow]) -> None:
        by_uid = {r.uid: r for r in rows}
        self._analytics_by_uid = by_uid
        per_row: list[AnalyticsPlayerRow | None] = [None] * len(self._rows)
        lg_folded: list[str] = [""] * len(self._rows)
        all_present = True
        for idx, ev in enumerate(self._rows):
            ar = by_uid.get(ev.uid)
            if ar is not None:
                per_row[idx] = ar
                if ar.current_comp_name:
                    lg_folded[idx] = tr_fold(ar.current_comp_name)
            else:
                all_present = False
        self._analytics_per_row = per_row
        self._league_folded = lg_folded
        self._all_rows_have_analytics = all_present and len(self._rows) > 0
        self._metadata_ready = True

    def attach_analytics_rows(
        self,
        rows: Iterable[AnalyticsPlayerRow],
        *,
        generation: int,
    ) -> bool:
        """Attach `AnalyticsPlayerRow` metadata by UID if `generation` matches the active analysis.

        Rejects stale worker completions from earlier analyses (returns `False`).
        """
        if generation != self._analysis_generation:
            return False
        if not self._rows:
            self._metadata_ready = True
            self.metadataReadyChanged.emit(True)
            return True

        self._bind_analytics_rows_internal(rows)

        # Re-validate any pre-existing exclusions against full writer eligibility (e.g. is_retired)
        pruned_rows: list[int] = []
        for uid in list(self._excluded_uids):
            r_idx = self._uid_to_row.get(uid)
            if r_idx is None or not self._is_row_eligible(r_idx):
                self._excluded_uids.discard(uid)
                if r_idx is not None:
                    pruned_rows.append(r_idx)

        if pruned_rows:
            self.dataChanged.emit(
                self.index(min(pruned_rows), 0),
                self.index(max(pruned_rows), len(COL_KEYS) - 1),
            )
            self.exclusionsChanged.emit()

        self.metadataReadyChanged.emit(True)
        return True

    def row_for_uid(self, uid: int) -> int | None:
        return self._uid_to_row.get(uid)

    def get_analytics_row(self, uid: int) -> AnalyticsPlayerRow | None:
        return self._analytics_by_uid.get(uid)

    def get_analytics_row_at(self, row: int) -> AnalyticsPlayerRow | None:
        if 0 <= row < len(self._analytics_per_row):
            return self._analytics_per_row[row]
        return None

    def get_current_league_name(self, uid: int) -> str | None:
        """Current club league name from `AnalyticsPlayerRow` (kept separate from `competition_ref`)."""
        ar = self._analytics_by_uid.get(uid)
        return ar.current_comp_name if ar is not None else None

    def get_current_league_uid(self, uid: int) -> int | None:
        """Current club league UID from `AnalyticsPlayerRow` (kept separate from `competition_ref`)."""
        ar = self._analytics_by_uid.get(uid)
        return ar.current_comp_uid if ar is not None else None

    def _is_row_eligible(self, row_idx: int) -> bool:
        ev = self._rows[row_idx]
        if self._exec_mode_str in ("ca_only", "ca_and_pa"):
            cr = self._coord_by_uid.get(ev.uid)
            if cr is not None:
                return (cr.final_ca != cr.old_ca) or (cr.final_pa != cr.old_pa)
        ar = self._analytics_per_row[row_idx]
        if ar is not None:
            return is_writer_eligible(ar)
        return _is_eval_writer_eligible(ev)

    def is_writer_eligible_uid(self, uid: int) -> bool:
        r_idx = self._uid_to_row.get(uid)
        if r_idx is None:
            return False
        return self._is_row_eligible(r_idx)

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

    def set_excluded(self, uid: int, excluded: bool) -> bool:
        """O(1) single-player exclusion update guarded by writer eligibility."""
        r_idx = self._uid_to_row.get(uid)
        if r_idx is None:
            return False
        if excluded:
            if uid in self._excluded_uids or not self._is_row_eligible(r_idx):
                return False
            self._excluded_uids.add(uid)
        else:
            if uid not in self._excluded_uids:
                return False
            self._excluded_uids.discard(uid)
        self.dataChanged.emit(self.index(r_idx, 0), self.index(r_idx, len(COL_KEYS) - 1))
        self.exclusionsChanged.emit()
        return True

    def set_excluded_bulk(self, uids: set[int] | list[int] | frozenset[int], excluded: bool) -> int:
        """Bulk-update exclusions with writer-eligibility enforcement and minimal signals.

        Returns the number of UIDs whose exclusion state actually changed.
        Emits ZERO signals when nothing changed.
        """
        uid_set = set(uids)
        if not uid_set:
            return 0

        changed_rows: list[int] = []
        changed_count = 0

        if excluded:
            for uid in uid_set:
                if uid in self._excluded_uids:
                    continue
                r_idx = self._uid_to_row.get(uid)
                if r_idx is None or not self._is_row_eligible(r_idx):
                    continue
                self._excluded_uids.add(uid)
                changed_rows.append(r_idx)
                changed_count += 1
        else:
            for uid in uid_set:
                if uid not in self._excluded_uids:
                    continue
                self._excluded_uids.discard(uid)
                changed_count += 1
                r_idx = self._uid_to_row.get(uid)
                if r_idx is not None:
                    changed_rows.append(r_idx)

        if changed_count == 0:
            return 0

        if changed_rows:
            self.dataChanged.emit(
                self.index(min(changed_rows), 0),
                self.index(max(changed_rows), len(COL_KEYS) - 1),
            )
        self.exclusionsChanged.emit()
        return changed_count

    def clear_all_exclusions(self) -> int:
        """Clear all active exclusions; emits signals only if at least one existed."""
        if not self._excluded_uids:
            return 0
        return self.set_excluded_bulk(list(self._excluded_uids), False)

    def flags(self, index: QModelIndex) -> Qt.ItemFlags:
        base = super().flags(index)
        if index.isValid() and index.column() == 0:
            if self._is_row_eligible(index.row()):
                return base | Qt.ItemIsUserCheckable
        return base

    def setData(self, index: QModelIndex, value, role: int = Qt.EditRole) -> bool:
        if index.isValid() and index.column() == 0 and role == Qt.CheckStateRole:
            row_idx = index.row()
            if self._is_row_eligible(row_idx):
                ev = self._rows[row_idx]
                want_excl = Qt.CheckState(value) == Qt.Checked
                self.set_excluded(ev.uid, want_excl)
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
        row_idx = index.row()
        ev = self._rows[row_idx]
        col = index.column()
        cr = self._coord_by_uid.get(ev.uid)
        if self._exec_mode_str == "ca_only":
            d = 0
            eff_new_pa = ev.old_pa
        elif self._exec_mode_str == "ca_and_pa" and cr is not None:
            d = cr.delta_pa
            eff_new_pa = cr.final_pa
        else:
            d = _ev_delta(ev)
            eff_new_pa = ev.new_pa

        new_ca = cr.final_ca if cr is not None else ev.ca
        d_ca = cr.delta_ca if cr is not None else 0
        ca_ev = cr.ca_eval if cr is not None else None
        ca_mins = ca_ev.eval_minutes if (ca_ev is not None and ca_ev.eval_minutes is not None) else 0
        ca_rat = ca_ev.eval_rating if ca_ev is not None else None
        ca_st = ca_ev.status if ca_ev is not None else "skipped"

        if role == Qt.CheckStateRole and col == 0:
            if not self._is_row_eligible(row_idx):
                return None
            return Qt.Checked if ev.uid in self._excluded_uids else Qt.Unchecked

        if role == Qt.UserRole:
            if col == 0:
                return 1 if ev.uid in self._excluded_uids else 0
            if col == 1:
                return self._name_folded[row_idx]
            if col == 2:
                return ev.unique_id if ev.unique_id is not None else ev.uid
            if col == 3:
                return ev.age if ev.age is not None else -1
            if col == 4:
                return ev.pos_group.value
            if col == 5:
                return self._club_folded[row_idx]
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
                return new_ca
            if col == 13:
                return d_ca
            if col == 14:
                return ca_mins
            if col == 15:
                return ca_rat if ca_rat is not None else -1.0
            if col == 16:
                return ca_st
            if col == 17:
                return ev.old_pa if ev.old_pa is not None else -1
            if col == 18:
                return eff_new_pa if eff_new_pa is not None else -1
            if col == 19:
                return d
            if col == 20:
                return ev.status
            if col == 21:
                return getattr(ev, "pro_delta", d)
            if col == 22:
                return getattr(ev, "sub_delta", 0)
            if col == 23:
                return getattr(ev, "youth_delta", 0) + getattr(ev, "reserve_delta", 0) + getattr(ev, "ambiguous_delta", 0)
            if col == 24:
                return getattr(ev, "breakthrough_delta", 0)
            if col == 25:
                return -getattr(ev, "base_activity_loss", 0.0)
            if col == 26:
                return getattr(ev, "injury_relief_amount", 0.0)
            if col == 27:
                return getattr(ev, "roll_season_delta", 0)
            if col == 28:
                return getattr(ev, "data_confidence", "KESIN")
            if col == 29:
                return (ev.reason or "").casefold()

        if role == Qt.DisplayRole:
            if col == 0:
                return tr(self._lang, "col_excl") if ev.uid in self._excluded_uids else ""
            if col == 1:
                return ev.name
            if col == 2:
                return self._uid_strs[row_idx]
            if col == 3:
                return str(ev.age) if ev.age is not None else "-"
            if col == 4:
                return ev.pos_group.value
            if col == 5:
                return ev.club_name or "-"
            if col == 6:
                lbl = tr(self._lang, "col_league_prefix")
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
                return str(new_ca)
            if col == 13:
                return f"{d_ca:+d}" if d_ca != 0 else "0"
            if col == 14:
                return str(ca_mins) if ca_mins > 0 else "-"
            if col == 15:
                return fmt_float(ca_rat, 2, self._lang) if ca_rat is not None else "-"
            if col == 16:
                if ev.uid in self._excluded_uids:
                    return tr(self._lang, "st_excl")
                return self._status_text(ca_st)
            if col == 17:
                return str(ev.old_pa) if ev.old_pa is not None else "-"
            if col == 18:
                return str(eff_new_pa) if eff_new_pa is not None else "-"
            if col == 19:
                return f"{d:+d}" if d != 0 else "0"
            if col == 20:
                if ev.uid in self._excluded_uids:
                    return tr(self._lang, "st_excl")
                return self._status_text(ev.status)
            if col == 21:
                v = getattr(ev, "pro_delta", d)
                return f"{v:+d}" if v != 0 else "0"
            if col == 22:
                v = getattr(ev, "sub_delta", 0)
                return f"{v:+d}" if v != 0 else "0"
            if col == 23:
                v = getattr(ev, "youth_delta", 0) + getattr(ev, "reserve_delta", 0) + getattr(ev, "ambiguous_delta", 0)
                return f"{v:+d}" if v != 0 else "0"
            if col == 24:
                v = getattr(ev, "breakthrough_delta", 0)
                return f"+{v}" if v > 0 else "0"
            if col == 25:
                v = getattr(ev, "base_activity_loss", 0.0)
                return f"-{fmt_float(v, 2, self._lang)}" if v > 0 else "0"
            if col == 26:
                v = getattr(ev, "injury_relief_amount", 0.0)
                return f"+{fmt_float(v, 2, self._lang)}" if v > 0 else "0"
            if col == 27:
                v = getattr(ev, "roll_season_delta", 0)
                return f"{v:+d}" if v != 0 else "0"
            if col == 28:
                return getattr(ev, "data_confidence", "KESIN")
            if col == 29:
                if self._exec_mode_str == "ca_only" and ca_ev is not None:
                    codes = list(ca_ev.reason_codes) + list(cr.coordination_notes)
                    return ", ".join(codes) if codes else "-"
                base_r = translate_reason(ev.reason or "-", self._lang)
                if self._exec_mode_str == "ca_and_pa" and cr is not None and (d_ca != 0 or cr.coordination_notes):
                    ca_part = f"CA {d_ca:+d}" if d_ca != 0 else ""
                    cn = ", ".join(cr.coordination_notes)
                    extra = " ".join(x for x in (ca_part, f"[{cn}]" if cn else "") if x)
                    return f"{extra} | {base_r}" if extra else base_r
                return base_r

        if role == Qt.ForegroundRole:
            if ev.uid in self._excluded_uids:
                return QColor("#F59E0B")
            if col in (12, 13):
                if d_ca > 0:
                    return QColor("#22C55E")
                if d_ca < 0:
                    return QColor("#EF3340")
                if col == 13:
                    return QColor("#94949E")
            if col == 16 and ca_st == "skipped":
                return QColor("#94949E")
            if col in (18, 19):
                if d > 0:
                    return QColor("#22C55E")
                if d < 0:
                    return QColor("#EF3340")
                if col == 19:
                    return QColor("#94949E")
            if col == 20 and ev.status == "skipped":
                return QColor("#94949E")

        if role == Qt.TextAlignmentRole and col in (2, 3, 7, 8, 9, 10, 11, 12, 13, 14, 15, 17, 18, 19, 21, 22, 23, 24, 25, 26, 27):
            return int(Qt.AlignRight | Qt.AlignVCenter)

        return None


class PlayerFilterProxyModel(QSortFilterProxyModel):
    """Fast 15-criteria filter + numeric sort proxy powered by `fmde.analytics.player_filter`."""

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.setSortRole(Qt.UserRole)
        self._criteria = PlayerFilterCriteria()
        self._compiled = compile_filter_criteria(self._criteria)
        self._connected_source: PlayerTableModel | None = None
        # Backward-compatible attributes
        self.search_text = ""
        self.club_text = ""
        self.pos_group = "ALL"
        self.status_filter = "ALL"

    def setSourceModel(self, sourceModel) -> None:  # noqa: N802
        if self._connected_source is not None:
            try:
                self._connected_source.metadataReadyChanged.disconnect(self._on_metadata_ready_changed)
            except (RuntimeError, TypeError):
                pass
            self._connected_source = None
        super().setSourceModel(sourceModel)
        if isinstance(sourceModel, PlayerTableModel):
            self._connected_source = sourceModel
            sourceModel.metadataReadyChanged.connect(self._on_metadata_ready_changed)

    def _on_metadata_ready_changed(self, ready: bool) -> None:
        if ready and self._criteria.requires_metadata():
            self.invalidateFilter()

    def criteria(self) -> PlayerFilterCriteria:
        return self._criteria

    def set_criteria(self, criteria: PlayerFilterCriteria) -> None:
        self._criteria = criteria
        self._compiled = compile_filter_criteria(criteria)
        self.search_text = self._compiled.search_folded
        self.club_text = self._compiled.club_folded
        self.pos_group = criteria.pos_group
        self.status_filter = criteria.status_filter
        self.invalidateFilter()

    def set_ca_filter_mode(self, mode: str) -> None:
        """Additional CA/PA filter: all | ca_up | ca_down | ca_changed | pa_up | pa_down | both_changed | any_changed."""
        m = mode or "all"
        if getattr(self, "_ca_filter_mode", "all") != m:
            self._ca_filter_mode = m
            self.invalidateFilter()

    def ca_filter_mode(self) -> str:
        return getattr(self, "_ca_filter_mode", "all")

    def _matches_ca_filter(self, model: PlayerTableModel, source_row: int) -> bool:
        m = getattr(self, "_ca_filter_mode", "all")
        if m == "all":
            return True
        ev = model.get_evaluation(source_row)
        if ev is None:
            return False
        cr = model._coord_by_uid.get(ev.uid)
        d_ca = cr.delta_ca if cr is not None else 0
        if model._exec_mode_str == "ca_only":
            d_pa = 0
        elif model._exec_mode_str == "ca_and_pa" and cr is not None:
            d_pa = cr.delta_pa
        else:
            d_pa = _ev_delta(ev)

        if m == "ca_up":
            return d_ca > 0
        if m == "ca_down":
            return d_ca < 0
        if m == "ca_changed":
            return d_ca != 0
        if m == "pa_up":
            return d_pa > 0
        if m == "pa_down":
            return d_pa < 0
        if m == "both_changed":
            return d_ca != 0 and d_pa != 0
        if m == "any_changed":
            return d_ca != 0 or d_pa != 0
        return True

    def ca_pa_scope_counts(self) -> dict[str, int]:
        """Return exact CA changed, PA changed, and distinct changed player counts in current filtered view."""
        model = self.sourceModel()
        if not isinstance(model, PlayerTableModel):
            return {"matched": 0, "ca_chg": 0, "pa_chg": 0, "distinct_chg": 0, "excluded": 0, "included_distinct": 0}
        excl = model._excluded_uids
        matched = ca_chg = pa_chg = distinct_chg = excl_in_scope = 0
        for row_idx in range(len(model._rows)):
            if not self.filterAcceptsRow(row_idx, QModelIndex()):
                continue
            matched += 1
            ev = model._rows[row_idx]
            cr = model._coord_by_uid.get(ev.uid)
            d_ca = cr.delta_ca if cr is not None else 0
            if model._exec_mode_str == "ca_only":
                d_pa = 0
            elif model._exec_mode_str == "ca_and_pa" and cr is not None:
                d_pa = cr.delta_pa
            else:
                d_pa = _ev_delta(ev)
            if d_ca != 0:
                ca_chg += 1
            if d_pa != 0:
                pa_chg += 1
            if d_ca != 0 or d_pa != 0:
                distinct_chg += 1
                if ev.uid in excl:
                    excl_in_scope += 1
        return {
            "matched": matched,
            "ca_chg": ca_chg,
            "pa_chg": pa_chg,
            "distinct_chg": distinct_chg,
            "excluded": excl_in_scope,
            "included_distinct": distinct_chg - excl_in_scope,
        }

    def update_filters(
        self,
        *,
        search_text: str,
        club_text: str,
        pos_group: str,
        status_filter: str,
    ) -> None:
        """Backward-compatible basic filter updater preserving any other active criteria."""
        self.set_criteria(
            replace(
                self._criteria,
                search_text=search_text,
                club_text=club_text,
                pos_group=pos_group,
                status_filter=status_filter,
            )
        )

    def can_evaluate_criteria(self) -> bool:
        """False when active criteria need `AnalyticsPlayerRow` metadata that has not arrived yet."""
        model = self.sourceModel()
        if not isinstance(model, PlayerTableModel):
            return False
        return (not self._criteria.requires_metadata()) or model.metadata_ready

    def filterAcceptsRow(self, source_row: int, source_parent: QModelIndex) -> bool:
        model: PlayerTableModel = self.sourceModel()  # type: ignore[assignment]
        if model is None:
            return False
        if not self._matches_ca_filter(model, source_row):
            return False
        if self._criteria.is_empty():
            return True
        if self._criteria.requires_metadata() and not model.metadata_ready:
            return False

        ar = model._analytics_per_row[source_row]
        if ar is not None:
            return matches_compiled_filter(
                ar,
                self._compiled,
                model._excluded_uids,
                name_folded=model._name_folded[source_row],
                uid_str=model._uid_strs[source_row],
                club_folded=model._club_folded[source_row],
                league_folded=model._league_folded[source_row],
            )

        if self._criteria.requires_metadata():
            return False

        ev = model.get_evaluation(source_row)
        if ev is None:
            return False
        return _matches_eval_non_metadata(
            ev,
            self._compiled,
            model._excluded_uids,
            name_folded=model._name_folded[source_row],
            uid_str=model._uid_strs[source_row],
            club_folded=model._club_folded[source_row],
        )

    def filtered_scope_summary(self) -> FilteredScopeSummary | None:
        """Single-pass scope summary using the exact same criteria as the proxy."""
        model = self.sourceModel()
        if not isinstance(model, PlayerTableModel) or not self.can_evaluate_criteria():
            return None
        if model._all_rows_have_analytics:
            return _summarize_filtered_scope(
                model._analytics_per_row,  # type: ignore[arg-type]
                self._criteria,
                model._excluded_uids,
                name_folded=model._name_folded,
                uid_strs=model._uid_strs,
                club_folded=model._club_folded,
                league_folded=model._league_folded,
            )

        excl = model._excluded_uids
        is_empty = self._criteria.is_empty()
        matched = elig_chg = elig_pos = elig_neg = already_excl = new_excl_pos = new_excl_neg = 0
        for idx, ev in enumerate(model._rows):
            if not is_empty and not self.filterAcceptsRow(idx, QModelIndex()):
                continue
            matched += 1
            if model._is_row_eligible(idx):
                elig_chg += 1
                is_ex = ev.uid in excl
                if is_ex:
                    already_excl += 1
                d = _ev_delta(ev)
                if d > 0:
                    elig_pos += 1
                    if not is_ex:
                        new_excl_pos += 1
                elif d < 0:
                    elig_neg += 1
                    if not is_ex:
                        new_excl_neg += 1
        return FilteredScopeSummary(
            matched_count=matched,
            eligible_change_count=elig_chg,
            eligible_positive_count=elig_pos,
            eligible_negative_count=elig_neg,
            already_excluded_count=already_excl,
            included_change_count=elig_chg - already_excl,
            new_exclude_positive_count=new_excl_pos,
            new_exclude_negative_count=new_excl_neg,
        )

    def preview_bulk_exclusion(self, action: str) -> BulkExclusionPreview | None:
        """Exact pre-execution impact preview for one bulk exclusion action."""
        if action not in VALID_BULK_ACTIONS:
            raise ValueError(f"Unsupported bulk exclusion action: {action!r}")
        model = self.sourceModel()
        if not isinstance(model, PlayerTableModel):
            return None
        if action != BULK_CLEAR_ALL and not self.can_evaluate_criteria():
            return None

        if model._all_rows_have_analytics:
            return _preview_bulk_exclusion(
                model._analytics_per_row,  # type: ignore[arg-type]
                self._criteria,
                action,
                model._excluded_uids,
                name_folded=model._name_folded,
                uid_strs=model._uid_strs,
                club_folded=model._club_folded,
                league_folded=model._league_folded,
            )

        excl = frozenset(model._excluded_uids)
        before_cnt = len(excl)
        if action == BULK_CLEAR_ALL:
            return BulkExclusionPreview(
                action=action,
                matched_count=len(model._rows),
                target_uids=excl,
                newly_affected_count=before_cnt,
                total_excluded_before=before_cnt,
                total_excluded_after=0,
            )

        is_empty = self._criteria.is_empty()
        matched = 0
        targets: set[int] = set()
        for idx, ev in enumerate(model._rows):
            if not is_empty and not self.filterAcceptsRow(idx, QModelIndex()):
                continue
            matched += 1
            if action == BULK_REMOVE_FILTERED:
                if ev.uid in excl:
                    targets.add(ev.uid)
            else:
                if not model._is_row_eligible(idx):
                    continue
                d = _ev_delta(ev)
                if action == "exclude_all_changes":
                    targets.add(ev.uid)
                elif action == "exclude_negative" and d < 0:
                    targets.add(ev.uid)
                elif action == "exclude_positive" and d > 0:
                    targets.add(ev.uid)

        frozen_targets = frozenset(targets)
        if action == BULK_REMOVE_FILTERED:
            newly_affected = len(frozen_targets)
            after_cnt = before_cnt - newly_affected
        else:
            newly_affected = len(frozen_targets - excl)
            after_cnt = before_cnt + newly_affected

        return BulkExclusionPreview(
            action=action,
            matched_count=matched,
            target_uids=frozen_targets,
            newly_affected_count=newly_affected,
            total_excluded_before=before_cnt,
            total_excluded_after=after_cnt,
        )

    def apply_bulk_exclusion(self, action: str) -> BulkExclusionPreview | None:
        """Apply a bulk exclusion action strictly to the active filter scope."""
        preview = self.preview_bulk_exclusion(action)
        if preview is None:
            return None
        if preview.newly_affected_count == 0:
            return preview
        model: PlayerTableModel = self.sourceModel()  # type: ignore[assignment]
        if action == BULK_CLEAR_ALL:
            model.clear_all_exclusions()
        elif action == BULK_REMOVE_FILTERED:
            model.set_excluded_bulk(preview.target_uids, False)
        else:
            model.set_excluded_bulk(preview.target_uids, True)
        return preview
