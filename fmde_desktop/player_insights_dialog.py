"""Read-only view of one generation-bound player insight."""
from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QPainter
from PySide6.QtWidgets import (
    QAbstractItemView, QDialog, QFrame, QGridLayout, QHBoxLayout, QLabel,
    QPushButton, QScrollArea, QTabWidget, QTableWidget, QTableWidgetItem,
    QVBoxLayout, QWidget,
)

from fmde.analytics import PlayerEvolutionInsight
from .i18n import fmt_float, fmt_int, tr

WHITE = "#F1F1F3"
MUTED = "#B8B8C2"
ACCENT = "#FF6570"
AMBER = "#EEC178"
GREEN = "#69D8AC"
DASH = "—"


def label(text, color=WHITE, size=13, bold=False):
    widget = QLabel()
    widget.setTextFormat(Qt.PlainText)
    widget.setText(text)
    widget.setWordWrap(True)
    widget.setStyleSheet(f"background: transparent; color: {color}; font-size: {size}px;"
                         f"font-weight: {700 if bold else 400};")
    return widget


def card(layout, title=None, color=WHITE):
    frame = QFrame()
    frame.setStyleSheet("QFrame#InsightCard {background:#1C1C20; border:1px solid #333338;"
                        "border-radius:7px;}")
    frame.setObjectName("InsightCard")
    body = QVBoxLayout(frame)
    body.setContentsMargins(14, 10, 14, 10)
    body.setSpacing(6)
    if title:
        body.addWidget(label(title, color, 14, True))
    layout.addWidget(frame)
    return body


class AbilityScale(QWidget):
    """Two current values on the same fixed 0–200 axis, without extrapolation."""
    def __init__(self, ca, pa):
        super().__init__()
        self.values = ca, pa
        self.setFixedHeight(10)

    def paintEvent(self, event):
        with QPainter(self) as painter:
            for y, value, color in zip((0, 6), self.values, (WHITE, ACCENT)):
                painter.fillRect(0, y, self.width(), 4, QColor("#3D3D44"))
                painter.fillRect(0, y, round(self.width() * value / 200), 4, QColor(color))


class HistoryCell(QTableWidgetItem):
    def __lt__(self, other):
        a, b = self.data(Qt.UserRole), other.data(Qt.UserRole)
        return (a is None, a) < (b is None, b)


class PlayerInsightsDialog(QDialog):
    def __init__(
        self,
        insight: PlayerEvolutionInsight,
        row,
        result,
        lang,
        parent=None,
        *,
        coord_result=None,
        ca_config=None,
        is_excluded: bool = False,
    ):
        super().__init__(parent)
        self.x = insight
        self.lang = lang
        self.coord_result = coord_result
        self.ca_config = ca_config
        self.is_excluded = is_excluded
        self.setWindowTitle(self.t("title"))
        self.setMinimumSize(700, 480)
        self.resize(980, 650)
        self.setSizeGripEnabled(True)
        root = QVBoxLayout(self)
        root.setContentsMargins(16, 12, 16, 10)
        unknown = tr(lang, "ga_unknown")
        root.addWidget(label(insight.name or unknown, WHITE, 20, True))
        pos = tr(lang, "ga_pos_" + row.pos_group) if row.pos_group in ("GK", "DEF", "MID", "ATT") else unknown
        root.addWidget(label(self.t(
            "identity", uid=str(insight.uid), age=self.num(insight.age) if insight.age is not None else unknown,
            position=pos, club=insight.club_name or unknown, league=row.current_comp_name or unknown,
            nation=row.nation_name or unknown), MUTED))
        plan = result.plan
        years = result.seasons_evaluated
        span = "–".join(map(str, (years[0], years[-1]) if len(years) > 1 else years)) or unknown
        scope = "ongoing" if plan.uses_ongoing_season else "short" if insight.period_fraction < 1 else "completed"
        pa_hdr_txt = f"PA: {tr(lang, 'pkg_' + plan.package.value)}  ·  {span}  ·  {self.t(scope)}"
        if coord_result is not None and coord_result.ca_eval is not None:
            ca_hdr_txt = f"CA: {self._friendly_period(coord_result.ca_eval.period_key)}"
            root.addWidget(label(f"{pa_hdr_txt}    |    {ca_hdr_txt}", AMBER))
        else:
            root.addWidget(label(pa_hdr_txt, AMBER))
        self.tabs = QTabWidget()
        root.addWidget(self.tabs, 1)
        self.overview(self.page("overview"))
        self.ca_analysis(self.page("ca_tab"))
        self.mechanisms(self.page("pa_tab"))
        self.history()
        close = QPushButton(self.t("close"))
        close.clicked.connect(self.accept)
        root.addWidget(close, 0, Qt.AlignRight)

    def t(self, key, **params):
        return tr(self.lang, "ins_" + key, **params)

    def num(self, value, signed=False):
        if value is None:
            return DASH
        formatted = (fmt_int(value, self.lang) if isinstance(value, int)
                     else fmt_float(value, 2, self.lang))
        return ("+" if signed and value > 0 else "") + formatted

    def percent(self, value):
        if value is None:
            return DASH
        number = self.num(value * 100.0)
        return "%" + number if self.lang == "tr" else number + "%"

    def page(self, key):
        area = QScrollArea()
        area.setWidgetResizable(True)
        area.setFrameShape(QFrame.NoFrame)
        body = QWidget()
        layout = QVBoxLayout(body)
        layout.setAlignment(Qt.AlignTop)
        layout.setSpacing(8)
        area.setWidget(body)
        self.tabs.addTab(area, self.t(key))
        return layout

    def reason(self, reason):
        if "delta" in reason.params:
            return self.t(reason.code) + "  " + self.num(reason.params["delta"], True)
        values = {}
        for key, value in reason.params.items():
            if key == "value":
                values[key] = self.percent(value)
            else:
                values[key] = self.num(value, key in ("before", "after", "raw", "applied"))
        return self.t(reason.code, **values)

    def metrics(self, layout, entries, columns):
        grid = QGridLayout()
        grid.setVerticalSpacing(5)
        for i, (key, value) in enumerate(entries):
            row, col = divmod(i, columns)
            title = tr(self.lang, key) if key.startswith("disc_") else self.t(key)
            grid.addWidget(label(title, MUTED, 12), 2 * row, col)
            color = GREEN if value.startswith("+") else ACCENT if value.startswith("-") else WHITE
            grid.addWidget(label(value, color, 16, True), 2 * row + 1, col)
            grid.setColumnStretch(col, 1)
        layout.addLayout(grid)

    def overview(self, page):
        x, p = self.x, self.x.latest
        cr = self.coord_result
        prop_ca = cr.final_ca if cr is not None else x.ca
        eff_ca = x.ca if self.is_excluded else prop_ca
        d_ca = (prop_ca - x.ca) if cr is not None else 0
        eff_d_ca = 0 if self.is_excluded else d_ca

        summary = card(page)
        self.metrics(summary, [
            ("disc_col_ca", self.num(x.ca)),
            ("ca_prop", self.num(prop_ca)),
            ("ca_eff", self.num(eff_ca)),
            ("ca_delta", self.num(d_ca, True)),
            ("disc_col_old_pa", self.num(x.current_pa)),
            ("disc_col_prop_pa", self.num(x.proposed_pa)),
            ("disc_col_eff_pa", self.num(x.effective_pa)),
            ("gap", self.num(x.ca_pa_gap)),
        ], 4)
        if x.current_pa is not None and 0 < x.ca <= x.current_pa <= 200:
            summary.addWidget(AbilityScale(x.ca, x.current_pa))
        if cr is not None and (d_ca != 0 or eff_d_ca != 0):
            summary.addWidget(label(
                f"CA: {self.num(x.ca)} → {self.num(prop_ca)} ({self.num(d_ca, True)})  ·  "
                f"{self.t('effective')}: {self.num(eff_ca)} ({self.num(eff_d_ca, True)})",
                GREEN if d_ca > 0 else ACCENT if d_ca < 0 else WHITE, 13, True,
            ))
        delta = x.proposed_delta
        heading = "skipped" if x.status == "skipped" else (
            "increased" if delta and delta > 0 else "decreased" if delta else "unchanged")
        title = self.t(heading)
        if x.is_multi_season and x.mechanisms:
            title += "  ·  " + self.t("cumulative")
        why = card(page, title, ACCENT)
        why.addWidget(label("     ·     ".join((
            self.t("proposed") + "  " + self.num(delta, True),
            self.t("effective") + "  " + self.num(x.effective_delta, True))), WHITE, 14, True))
        reasons = []
        for reason in x.primary_reasons:
            if reason.code in ("user_excluded", "writer_ineligible"):
                why.addWidget(label(self.reason(reason), AMBER))
            elif reason.code != "skipped":
                reasons.append(self.reason(reason))
        if reasons:
            why.addWidget(label("   ·   ".join(reasons)))
        perf = card(page, self.t("latest" if x.is_multi_season else "performance"))
        self.metrics(perf, [
            ("disc_col_rating", self.num(p.rating)), ("disc_col_expected", self.num(p.expected_rating)),
            ("disc_col_diff", self.num(p.diff, True)), ("disc_col_rel", self.percent(p.playing_time_reliability)),
            ("league_apps", self.num(p.league_apps)), ("disc_col_league_min", self.num(p.league_minutes)),
            ("apps", self.num(p.total_apps)), ("minutes", self.num(p.total_minutes))], 4)
        context = card(page, self.t("context"), MUTED)
        cats = x.discovery_categories
        membership = self.t("pending") if cats is None else (
            "  ·  ".join(tr(self.lang, "disc_cat_" + cat.value) for cat in cats) or self.t("no_categories"))
        context.addWidget(label(self.t("categories") + "   " + membership))
        for reason in x.context:
            context.addWidget(label(self.reason(reason), MUTED))
        self.warnings(page)

    def _friendly_period(self, pkey: str | None) -> str:
        if not pkey:
            return DASH
        parts = pkey.split(":", 1)
        if len(parts) == 2 and parts[0].isdigit():
            yr = int(parts[0])
            code = parts[1]
            freq_key = f"ca_freq_{code}"
            lbl = tr(self.lang, freq_key)
            if lbl == freq_key:
                lbl = code
            return f"{yr}/{yr + 1} — {lbl}"
        return pkey

    def _friendly_ca_reason(self, code: str) -> str:
        k = f"ca_rc_{code}"
        v = tr(self.lang, k)
        return v if v != k else code

    def ca_analysis(self, page):
        cr = self.coord_result
        ce = cr.ca_eval if cr is not None else None
        if ce is None:
            box = card(page, self.t("ca_tab"), MUTED)
            box.addWidget(label(self.t("ca_not_active"), MUTED))
            return

        eff_ca = ce.old_ca if self.is_excluded else cr.final_ca
        eff_delta = 0 if self.is_excluded else cr.delta_ca

        head = card(page, self.t("ca_summary_title"), ACCENT)
        self.metrics(head, [
            ("disc_col_ca", self.num(ce.old_ca)),
            ("ca_prop", self.num(cr.final_ca)),
            ("ca_eff", self.num(eff_ca)),
            ("ca_delta", self.num(cr.delta_ca, True)),
            ("ca_eff_delta", self.num(eff_delta, True)),
            ("ca_period", self._friendly_period(ce.period_key)),
        ], 3)

        perf = card(page, self.t("ca_perf_title"))
        self.metrics(perf, [
            ("ca_eval_mins", self.num(ce.eval_minutes)),
            ("ca_eval_rat", self.num(ce.eval_rating)),
            ("disc_col_expected", self.num(ce.expected_rating)),
            ("disc_col_diff", self.num(ce.diff, True)),
            ("disc_col_rel", self.percent(ce.reliability)),
            ("ca_age_w", self.num(ce.age_weight)),
            ("ca_env_m", self.num(ce.env_mult)),
            ("ca_inj_rel", self.num(ce.injury_relief)),
        ], 4)

        mech = card(page, self.t("ca_mech_title"), MUTED)
        obs_v = self.num(ce.vanilla_dca_observed, True) if ce.vanilla_dca_observed is not None else self.t("ca_obs_none")
        int_txt = (
            f"{tr(self.lang, 'ca_int_' + self.ca_config.intensity.value)}  ·  "
            f"{tr(self.lang, 'ca_freq_' + self.ca_config.frequency.value)}"
            if self.ca_config is not None
            else DASH
        )
        post_bal = round(ce.raw_period_delta * ce.db_balance_scale, 2)
        self.metrics(mech, [
            ("ca_raw_delta", self.num(ce.raw_period_delta, True)),
            ("ca_db_scale", self.num(ce.db_balance_scale)),
            ("ca_post_bal", self.num(post_bal, True)),
            ("ca_obs_vanilla", obs_v),
            ("ca_obs_damp", self.num(ce.observer_dampener)),
            ("ca_pos_budget", f"{ce.pos_budget_used_before} → {ce.pos_budget_used_after}"),
            ("ca_neg_budget", f"{ce.neg_budget_used_before} → {ce.neg_budget_used_after}"),
        ], 4)
        mech.addWidget(label(f"{self.t('ca_int_freq')}:  {int_txt}   ·   {self.t('ca_budget_preview_note')}", MUTED))

        notes = [self._friendly_ca_reason(c) for c in (list(ce.reason_codes) + list(cr.coordination_notes))]
        if notes:
            mech.addWidget(label(f"{self.t('ca_reasons')}:  " + "  ·  ".join(notes), AMBER))

    def warnings(self, page):
        if self.x.warnings:
            box = card(page, self.t("warnings"), AMBER)
            for reason in self.x.warnings:
                box.addWidget(label(self.reason(reason), AMBER))

    def mechanisms(self, page):
        x = self.x
        if x.mechanisms:
            parts = card(page, self.t("cumulative" if x.is_multi_season else "contributions"))
            self.metrics(parts, [(p.code, self.num(p.delta, True)) for p in x.mechanisms], 3)
        result = card(page, self.t("balance"), ACCENT)
        self.metrics(result, [
            ("before", self.num(x.pre_balance_delta, True)),
            ("adjustment", self.num(x.protective_balance_delta, True)),
            ("proposed", self.num(x.proposed_delta, True)),
            ("effective", self.num(x.effective_delta, True))], 4)
        for reason in x.primary_reasons:
            if reason.code in ("protective_balance", "user_excluded", "writer_ineligible", "skipped"):
                result.addWidget(label(self.reason(reason), AMBER))
        audit = card(page, self.t("audit"), MUTED)
        self.metrics(audit, [
            ("raw_total", self.num(x.raw_total_delta)), ("cap", "±" + self.num(x.package_max_cap)),
            ("unused", self.num(x.unapplied_due_to_caps)), ("raw_pro", self.num(x.raw_pro_delta)),
            ("raw_bonus", self.num(x.breakthrough_raw)), ("unused_bonus", self.num(x.breakthrough_unapplied)),
            ("base_loss", self.num(x.base_activity_loss)), ("relief", self.num(x.injury_relief_amount)),
        ], 3)
        if not x.is_multi_season:
            audit.addWidget(label(self.t("period_fraction", value=self.percent(x.period_fraction)), MUTED))
        self.warnings(page)

    def history(self):
        rows = self.x.season_history
        if not rows:
            empty = label(self.t("empty"), MUTED)
            empty.setAlignment(Qt.AlignCenter)
            self.tabs.addTab(empty, self.t("history"))
            return
        table = self.history_table = QTableWidget(len(rows), 8)
        table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        table.setSelectionBehavior(QAbstractItemView.SelectRows)
        table.verticalHeader().hide()
        table.setHorizontalHeaderLabels([
            self.t("season"), tr(self.lang, "disc_col_club"), self.t("competition"),
            self.t("apps"), self.t("starts"), self.t("subs"), self.t("minutes"), self.t("average")])
        for i, row in enumerate(rows):
            for j, value in enumerate((row.season_year, row.club_name, row.competition_ref,
                                       row.appearances, row.starts, row.subs, row.minutes, row.average_rating)):
                # Season years and reference IDs are identifiers, not grouped counts.
                text = (str(value) if value is not None and value != "" else DASH) if j < 3 else self.num(value)
                cell = HistoryCell(text)
                cell.setData(Qt.UserRole, value)
                if j != 1:
                    cell.setTextAlignment(Qt.AlignRight | Qt.AlignVCenter)
                table.setItem(i, j, cell)
        table.horizontalHeader().setSortIndicator(0, Qt.DescendingOrder)
        table.setSortingEnabled(True)
        table.resizeColumnsToContents()
        table.horizontalHeader().setStretchLastSection(True)
        self.tabs.addTab(table, self.t("history"))
