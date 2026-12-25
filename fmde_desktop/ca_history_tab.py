"""FMAE-CA-03 — Transaction History & Safe Undo Tab."""
from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (
    QFrame,
    QGroupBox,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from fmde.ca_writer import CATransactionRecord
from fmde.live_memory import LiveSessionStatus
from fmde_desktop.i18n import tr


class CAHistoryTab(QWidget):
    """Displays persistent CA/PA transaction journal and provides verified same-session Undo."""

    undoRequested = Signal(str, str)  # (tx_id, career_id)
    refreshRequested = Signal()

    def __init__(self, lang: str = "tr", parent=None) -> None:
        super().__init__(parent)
        self._lang = lang
        self._records: list[CATransactionRecord] = []
        self._live_status: LiveSessionStatus | None = None
        self._busy: bool = False

        lay = QVBoxLayout(self)
        lay.setSpacing(10)

        # Backup & Recovery guidance banner
        self.banner = QFrame()
        self.banner.setObjectName("Card")
        bl = QVBoxLayout(self.banner)
        self.lbl_backup_title = QLabel()
        self.lbl_backup_title.setStyleSheet("font-weight: 700;")
        self.lbl_backup_desc = QLabel()
        self.lbl_backup_desc.setWordWrap(True)
        self.lbl_backup_desc.setObjectName("MutedLabel")
        bl.addWidget(self.lbl_backup_title)
        bl.addWidget(self.lbl_backup_desc)
        lay.addWidget(self.banner)

        # History table group
        self.grp_hist = QGroupBox()
        hl = QVBoxLayout(self.grp_hist)

        self.tbl = QTableWidget(0, 8)
        self.tbl.setSelectionBehavior(QTableWidget.SelectRows)
        self.tbl.setSelectionMode(QTableWidget.SingleSelection)
        self.tbl.setEditTriggers(QTableWidget.NoEditTriggers)
        self.tbl.verticalHeader().setVisible(False)
        self.tbl.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
        self.tbl.itemSelectionChanged.connect(self._update_undo_button_state)
        hl.addWidget(self.tbl)

        # Action bar
        act = QHBoxLayout()
        self.lbl_undo_hint = QLabel()
        self.lbl_undo_hint.setWordWrap(True)
        self.lbl_undo_hint.setObjectName("MutedLabel")
        self.btn_refresh = QPushButton()
        self.btn_refresh.clicked.connect(self.refreshRequested.emit)
        self.btn_undo = QPushButton()
        self.btn_undo.setObjectName("DangerButton")
        self.btn_undo.setEnabled(False)
        self.btn_undo.clicked.connect(self._on_undo_clicked)

        act.addWidget(self.lbl_undo_hint, 3)
        act.addWidget(self.btn_refresh)
        act.addWidget(self.btn_undo)
        hl.addLayout(act)

        lay.addWidget(self.grp_hist, 1)
        self.apply_language(lang)

    def apply_language(self, lang: str) -> None:
        self._lang = lang
        t = lambda k, **kw: tr(self._lang, k, **kw)
        self.lbl_backup_title.setText(t("ca_hist_backup_title"))
        self.lbl_backup_desc.setText(t("ca_hist_backup_desc"))
        self.grp_hist.setTitle(t("ca_hist_grp_title"))
        self.tbl.setHorizontalHeaderLabels([
            t("ca_hist_col_time"),
            t("ca_hist_col_gdate"),
            t("ca_hist_col_career"),
            t("ca_hist_col_mode"),
            t("ca_hist_col_ca_chg"),
            t("ca_hist_col_pa_chg"),
            t("ca_hist_col_status"),
            t("ca_hist_col_undo"),
        ])
        self.btn_refresh.setText(t("btn_refresh"))
        self.btn_undo.setText(t("ca_btn_undo"))
        self._render_table()
        self._update_undo_button_state()

    def set_busy(self, busy: bool) -> None:
        self._busy = busy
        self._update_undo_button_state()

    def set_live_status(self, st: LiveSessionStatus | None) -> None:
        self._live_status = st
        self._update_undo_button_state()

    def set_records(self, records: list[CATransactionRecord]) -> None:
        # Most recent first
        self._records = list(reversed(records))
        self._render_table()
        self._update_undo_button_state()

    def _mode_label(self, mode: str) -> str:
        m = {
            "ca_only": "ca_mode_ca_only",
            "pa_only": "ca_mode_pa_only",
            "ca_and_pa": "ca_mode_ca_and_pa",
        }
        return tr(self._lang, m.get(mode, mode))

    def _status_label(self, status: str) -> str:
        k = f"tx_st_{status.lower()}"
        v = tr(self._lang, k)
        return v if v != k else status

    def _render_table(self) -> None:
        self.tbl.setRowCount(len(self._records))
        for r, rec in enumerate(self._records):
            ca_chg = sum(1 for it in rec.items if int(it.get("applied_ca", 0)) != int(it.get("old_ca", 0)))
            pa_chg = sum(1 for it in rec.items if int(it.get("applied_pa", 0)) != int(it.get("old_pa", 0)))
            ts = (rec.created_at_utc or "")[:19].replace("T", " ")
            undo_txt = (
                tr(self._lang, "ca_hist_undo_done")
                if rec.status == "UNDONE"
                else (tr(self._lang, "ca_hist_undo_avail") if rec.status == "APPLIED_VERIFIED" else tr(self._lang, "ca_hist_undo_na"))
            )
            vals = [
                ts,
                rec.game_date,
                rec.career_id,
                self._mode_label(rec.mode),
                str(ca_chg),
                str(pa_chg),
                self._status_label(rec.status),
                undo_txt,
            ]
            for c, txt in enumerate(vals):
                item = QTableWidgetItem(txt)
                if c in (4, 5):
                    item.setTextAlignment(int(Qt.AlignRight | Qt.AlignVCenter))
                if c == 6:
                    if rec.status == "APPLIED_VERIFIED":
                        item.setForeground(QColor("#22C55E"))
                    elif rec.status == "UNDONE":
                        item.setForeground(QColor("#F59E0B"))
                    else:
                        item.setForeground(QColor("#EF3340"))
                self.tbl.setItem(r, c, item)

    def selected_record(self) -> CATransactionRecord | None:
        rows = self.tbl.selectionModel().selectedRows()
        if not rows:
            return None
        idx = rows[0].row()
        if 0 <= idx < len(self._records):
            return self._records[idx]
        return None

    def _update_undo_button_state(self) -> None:
        t = lambda k, **kw: tr(self._lang, k, **kw)
        rec = self.selected_record()
        if self._busy:
            self.btn_undo.setEnabled(False)
            self.lbl_undo_hint.setText(t("ca_hist_hint_busy"))
            return
        if rec is None:
            self.btn_undo.setEnabled(False)
            self.lbl_undo_hint.setText(t("ca_hist_hint_select"))
            return
        if rec.status == "UNDONE":
            self.btn_undo.setEnabled(False)
            self.lbl_undo_hint.setText(t("ca_hist_hint_already_undone"))
            return
        if rec.status != "APPLIED_VERIFIED":
            self.btn_undo.setEnabled(False)
            self.lbl_undo_hint.setText(t("ca_hist_hint_not_undoable", st=rec.status))
            return
        st = self._live_status
        if st is None or st.status_code != "HAZIR":
            self.btn_undo.setEnabled(False)
            self.lbl_undo_hint.setText(t("ca_hist_hint_no_fm"))
            return
        if st.session_token != rec.session_token:
            self.btn_undo.setEnabled(False)
            self.lbl_undo_hint.setText(t("ca_hist_hint_session_diff"))
            return
        if st.game_date is None or st.game_date.isoformat() != rec.game_date:
            self.btn_undo.setEnabled(False)
            self.lbl_undo_hint.setText(t("ca_hist_hint_date_adv", cur=str(st.game_date), orig=rec.game_date))
            return
        self.btn_undo.setEnabled(True)
        self.lbl_undo_hint.setText(t("ca_hist_hint_ready", tx=rec.tx_id))

    def _on_undo_clicked(self) -> None:
        rec = self.selected_record()
        if rec is not None:
            self.undoRequested.emit(rec.tx_id, rec.career_id)
