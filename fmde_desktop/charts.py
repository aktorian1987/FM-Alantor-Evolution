"""Lightweight native QPainter bar chart widget for real FMDE analysis data."""
from __future__ import annotations

from PySide6.QtCore import QRectF, Qt, Signal
from PySide6.QtGui import QColor, QFont, QPainter, QPen
from PySide6.QtWidgets import QToolTip, QWidget

from fmde_desktop.i18n import fmt_float, fmt_int

_CHART_FONT_FAMILIES = ["Segoe UI", "Inter", "Microsoft YaHei UI", "Microsoft YaHei", "PingFang SC"]


def _ui_font(point_size: int, weight: int = QFont.Normal) -> QFont:
    f = QFont()
    f.setFamilies(_CHART_FONT_FAMILIES)
    f.setPointSize(point_size)
    f.setWeight(weight)
    return f


class BarChartWidget(QWidget):
    """Displays labeled vertical bars with optional per-bar colors."""

    def __init__(self, title: str = "", parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._title = title
        self._items: list[tuple[str, float, str]] = []  # (label, value, hex_color)
        self.setMinimumHeight(190)

    def set_data(self, items: list[tuple[str, float, str]], title: str | None = None) -> None:
        if title is not None:
            self._title = title
        self._items = list(items)
        self.update()

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        rect = self.rect()

        # Title
        title_font = _ui_font(10, QFont.Bold)
        painter.setFont(title_font)
        painter.setPen(QColor("#EF3340"))
        painter.drawText(rect.adjusted(10, 6, -10, 0), Qt.AlignLeft | Qt.AlignTop, self._title)

        if not self._items:
            painter.setPen(QColor("#94949E"))
            painter.setFont(_ui_font(9))
            painter.drawText(rect, Qt.AlignCenter, getattr(self, "_empty_text", "Henüz analiz verisi yok"))
            return

        left, top, right, bottom = 14, 34, 14, 38
        plot_w = max(10, rect.width() - left - right)
        plot_h = max(10, rect.height() - top - bottom)
        max_val = max((abs(v) for _, v, _ in self._items), default=1.0) or 1.0

        n = len(self._items)
        slot_w = plot_w / max(1, n)
        bar_w = max(8.0, min(42.0, slot_w * 0.68))

        # Baseline
        base_y = top + plot_h
        painter.setPen(QPen(QColor("#333338"), 1))
        painter.drawLine(left, int(base_y), left + plot_w, int(base_y))

        val_font = _ui_font(8, QFont.Bold)
        lbl_font = _ui_font(8)

        for idx, (label, val, color_hex) in enumerate(self._items):
            cx = left + slot_w * (idx + 0.5)
            h = (abs(val) / max_val) * (plot_h - 18)
            x = cx - bar_w / 2.0
            y = base_y - h

            painter.fillRect(int(x), int(y), int(bar_w), max(2, int(h)), QColor(color_hex))

            painter.setFont(val_font)
            painter.setPen(QColor("#F1F1F3"))
            val_txt = f"{int(val)}" if float(val).is_integer() else f"{val:.2f}"
            painter.drawText(
                int(cx - slot_w / 2),
                int(y - 16),
                int(slot_w),
                15,
                Qt.AlignCenter,
                val_txt,
            )

            painter.setFont(lbl_font)
            painter.setPen(QColor("#94949E"))
            painter.drawText(
                int(cx - slot_w / 2),
                int(base_y + 4),
                int(slot_w),
                28,
                Qt.AlignCenter | Qt.TextWordWrap,
                label,
            )


def _fmt_chart_num(val: float, lang: str = "tr") -> str:
    iv = int(round(val))
    if abs(val - iv) < 1e-6:
        return fmt_int(iv, lang)
    return fmt_float(val, 2, lang)


class GroupedBarChartWidget(QWidget):
    """Side-by-side 2-series vertical bar chart (e.g. Current PA vs Proposed PA).

    Colors follow FMAE visual standard:
      - Series A (Current PA): neutral gray (#7A7A86)
      - Series B (Proposed PA): FMAE red (#EF3340)
    """

    barClicked = Signal(int, int)  # (category_index, series_index: 0=A, 1=B)

    def __init__(
        self,
        title: str = "",
        series_a_label: str = "Current PA",
        series_b_label: str = "Proposed PA",
        color_a: str = "#7A7A86",
        color_b: str = "#EF3340",
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._title = title
        self._subtitle = ""
        self._series_a_label = series_a_label
        self._series_b_label = series_b_label
        self._color_a = color_a
        self._color_b = color_b
        self._lang = "tr"
        self._empty_text = "Henüz analiz verisi yok"
        self._items: list[tuple[str, float, float]] = []  # (category, val_a, val_b)
        self._click_enabled = False
        self._click_hint = ""
        self._bar_rects: list[tuple[QRectF, int, int, str, str, float]] = []
        self.setMinimumHeight(230)

    def set_clickable(self, enabled: bool, *, hint: str = "") -> None:
        self._click_enabled = bool(enabled)
        if hint:
            self._click_hint = hint
        self.setMouseTracking(self._click_enabled)
        if not self._click_enabled:
            self.unsetCursor()

    def _hit_test(self, pos) -> tuple[int, int, str, str, float] | None:
        if not self._click_enabled:
            return None
        for r, ci, si, cat, slbl, val in self._bar_rects:
            if r.contains(pos):
                return ci, si, cat, slbl, val
        return None

    def mouseMoveEvent(self, event) -> None:
        hit = self._hit_test(event.position())
        if hit is not None:
            _ci, _si, cat, slbl, val = hit
            self.setCursor(Qt.PointingHandCursor)
            tip = f"{cat} — {slbl}: {_fmt_chart_num(val, self._lang)}"
            if self._click_hint:
                tip = f"{tip}\n{self._click_hint}"
            QToolTip.showText(event.globalPosition().toPoint(), tip, self)
        else:
            self.unsetCursor()
            QToolTip.hideText()
        super().mouseMoveEvent(event)

    def mousePressEvent(self, event) -> None:
        if event.button() == Qt.LeftButton:
            hit = self._hit_test(event.position())
            if hit is not None:
                self.barClicked.emit(hit[0], hit[1])
                event.accept()
                return
        super().mousePressEvent(event)

    def set_data(
        self,
        items: list[tuple[str, float, float]],
        *,
        title: str | None = None,
        subtitle: str | None = None,
        series_a_label: str | None = None,
        series_b_label: str | None = None,
        empty_text: str | None = None,
        lang: str | None = None,
    ) -> None:
        if title is not None:
            self._title = title
        if subtitle is not None:
            self._subtitle = subtitle
        if series_a_label is not None:
            self._series_a_label = series_a_label
        if series_b_label is not None:
            self._series_b_label = series_b_label
        if empty_text is not None:
            self._empty_text = empty_text
        if lang is not None:
            self._lang = lang
        self._items = list(items)
        self.update()

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        rect = self.rect()

        # Background card fill
        painter.fillRect(rect, QColor("#1C1C20"))
        painter.setPen(QPen(QColor("#333338"), 1))
        painter.drawRoundedRect(rect.adjusted(0, 0, -1, -1), 6, 6)

        # Title
        painter.setFont(_ui_font(10, QFont.Bold))
        painter.setPen(QColor("#EF3340"))
        painter.drawText(rect.adjusted(12, 8, -12, 0), Qt.AlignLeft | Qt.AlignTop, self._title)

        # Legend (top-right)
        leg_font = _ui_font(8, QFont.Bold)
        painter.setFont(leg_font)
        fm = painter.fontMetrics()
        w_b = fm.horizontalAdvance(self._series_b_label)
        w_a = fm.horizontalAdvance(self._series_a_label)
        rx = rect.right() - 14
        ly = 11
        painter.setPen(QColor("#F1F1F3"))
        painter.drawText(rx - w_b, ly + 9, self._series_b_label)
        painter.fillRect(rx - w_b - 14, ly + 1, 10, 10, QColor(self._color_b))
        rx_a = rx - w_b - 28
        painter.drawText(rx_a - w_a, ly + 9, self._series_a_label)
        painter.fillRect(rx_a - w_a - 14, ly + 1, 10, 10, QColor(self._color_a))

        if self._subtitle:
            painter.setFont(_ui_font(8))
            painter.setPen(QColor("#94949E"))
            painter.drawText(rect.adjusted(12, 26, -12, 0), Qt.AlignLeft | Qt.AlignTop, self._subtitle)

        if not self._items:
            painter.setPen(QColor("#94949E"))
            painter.setFont(_ui_font(9))
            painter.drawText(rect, Qt.AlignCenter, self._empty_text)
            return

        left = 16
        top = 48 if self._subtitle else 36
        right = 16
        bottom = 36
        plot_w = max(20, rect.width() - left - right)
        plot_h = max(20, rect.height() - top - bottom)
        max_val = max((max(abs(a), abs(b)) for _, a, b in self._items), default=1.0) or 1.0

        base_y = top + plot_h
        # Subtle horizontal grid lines (25%, 50%, 75%, 100%)
        grid_pen = QPen(QColor("#28282F"), 1, Qt.DotLine)
        painter.setPen(grid_pen)
        usable_h = max(10.0, plot_h - 18.0)
        for frac in (0.25, 0.5, 0.75, 1.0):
            gy = int(base_y - usable_h * frac)
            painter.drawLine(left, gy, left + plot_w, gy)

        painter.setPen(QPen(QColor("#3E3E46"), 1))
        painter.drawLine(left, int(base_y), left + plot_w, int(base_y))

        n = len(self._items)
        slot_w = plot_w / max(1, n)
        pair_gap = max(4.0, min(10.0, slot_w * 0.08))
        bar_w = max(8.0, min(32.0, (slot_w * 0.72 - pair_gap) / 2.0))

        val_font = _ui_font(7 if slot_w < 70 else 8, QFont.Bold)
        lbl_font = _ui_font(8)
        self._bar_rects = []

        for idx, (label, va, vb) in enumerate(self._items):
            cx = left + slot_w * (idx + 0.5)
            xa = cx - pair_gap / 2.0 - bar_w
            xb = cx + pair_gap / 2.0

            ha = (abs(va) / max_val) * usable_h
            hb = (abs(vb) / max_val) * usable_h
            ya = base_y - ha
            yb = base_y - hb

            if va > 0:
                painter.fillRect(int(xa), int(ya), int(bar_w), max(2, int(ha)), QColor(self._color_a))
            if vb > 0:
                painter.fillRect(int(xb), int(yb), int(bar_w), max(2, int(hb)), QColor(self._color_b))

            # Record generous clickable hit rects (covers bar + value label down to baseline)
            self._bar_rects.append((
                QRectF(xa - 2, min(ya - 16, base_y - 24), bar_w + 4, max(24.0, base_y - (ya - 16))),
                idx, 0, label, self._series_a_label, va,
            ))
            self._bar_rects.append((
                QRectF(xb - 2, min(yb - 16, base_y - 24), bar_w + 4, max(24.0, base_y - (yb - 16))),
                idx, 1, label, self._series_b_label, vb,
            ))

            # Value labels above each bar
            painter.setFont(val_font)
            tw = max(int(bar_w + 18), int(slot_w * 0.48))
            painter.setPen(QColor("#C6C6CE"))
            painter.drawText(int(xa + bar_w / 2 - tw / 2), int(ya - 14), tw, 13, Qt.AlignCenter, _fmt_chart_num(va, self._lang))
            painter.setPen(QColor("#F1F1F3"))
            painter.drawText(int(xb + bar_w / 2 - tw / 2), int(yb - 14), tw, 13, Qt.AlignCenter, _fmt_chart_num(vb, self._lang))

            # Category label
            painter.setFont(lbl_font)
            painter.setPen(QColor("#B4B4BE"))
            painter.drawText(
                int(cx - slot_w / 2),
                int(base_y + 5),
                int(slot_w),
                26,
                Qt.AlignCenter | Qt.TextWordWrap,
                label,
            )


class NetDeltaBarChartWidget(QWidget):
    """Bidirectional zero-baseline bar chart for positive (green) & negative (red) net PA changes."""

    barClicked = Signal(int)  # category_index

    def __init__(self, title: str = "", parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._title = title
        self._lang = "tr"
        self._empty_text = "Henüz analiz verisi yok"
        self._items: list[tuple[str, float]] = []  # (label, signed_value)
        self._click_enabled = False
        self._click_hint = ""
        self._slot_rects: list[tuple[QRectF, int, str, float]] = []
        self.setMinimumHeight(210)

    def set_clickable(self, enabled: bool, *, hint: str = "") -> None:
        self._click_enabled = bool(enabled)
        if hint:
            self._click_hint = hint
        self.setMouseTracking(self._click_enabled)
        if not self._click_enabled:
            self.unsetCursor()

    def _hit_test(self, pos) -> tuple[int, str, float] | None:
        if not self._click_enabled:
            return None
        for r, ci, lbl, val in self._slot_rects:
            if r.contains(pos):
                return ci, lbl, val
        return None

    def mouseMoveEvent(self, event) -> None:
        hit = self._hit_test(event.position())
        if hit is not None:
            _ci, lbl, val = hit
            self.setCursor(Qt.PointingHandCursor)
            sign = "+" if val > 0 else ("-" if val < 0 else "")
            tip = f"{lbl}: {sign}{_fmt_chart_num(abs(val), self._lang)} Net PA"
            if self._click_hint:
                tip = f"{tip}\n{self._click_hint}"
            QToolTip.showText(event.globalPosition().toPoint(), tip, self)
        else:
            self.unsetCursor()
            QToolTip.hideText()
        super().mouseMoveEvent(event)

    def mousePressEvent(self, event) -> None:
        if event.button() == Qt.LeftButton:
            hit = self._hit_test(event.position())
            if hit is not None:
                self.barClicked.emit(hit[0])
                event.accept()
                return
        super().mousePressEvent(event)

    def set_data(
        self,
        items: list[tuple[str, float]],
        *,
        title: str | None = None,
        empty_text: str | None = None,
        lang: str | None = None,
    ) -> None:
        if title is not None:
            self._title = title
        if empty_text is not None:
            self._empty_text = empty_text
        if lang is not None:
            self._lang = lang
        self._items = list(items)
        self.update()

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        rect = self.rect()

        painter.fillRect(rect, QColor("#1C1C20"))
        painter.setPen(QPen(QColor("#333338"), 1))
        painter.drawRoundedRect(rect.adjusted(0, 0, -1, -1), 6, 6)

        painter.setFont(_ui_font(10, QFont.Bold))
        painter.setPen(QColor("#EF3340"))
        painter.drawText(rect.adjusted(12, 8, -12, 0), Qt.AlignLeft | Qt.AlignTop, self._title)

        if not self._items:
            painter.setPen(QColor("#94949E"))
            painter.setFont(_ui_font(9))
            painter.drawText(rect, Qt.AlignCenter, self._empty_text)
            return

        left, top, right, bottom = 16, 36, 16, 34
        plot_w = max(20, rect.width() - left - right)
        plot_h = max(20, rect.height() - top - bottom)

        max_pos = max((v for _, v in self._items if v > 0), default=0.0)
        max_neg = max((-v for _, v in self._items if v < 0), default=0.0)
        max_abs = max(max_pos, max_neg, 1.0)

        # Position zero baseline proportionally (clamped so labels always fit)
        if max_pos > 0 and max_neg > 0:
            pos_ratio = max(0.28, min(0.72, max_pos / (max_pos + max_neg)))
        elif max_pos > 0:
            pos_ratio = 0.84
        elif max_neg > 0:
            pos_ratio = 0.16
        else:
            pos_ratio = 0.50

        zero_y = top + plot_h * pos_ratio
        avail_up = max(12.0, zero_y - top - 16.0)
        avail_dn = max(12.0, (top + plot_h) - zero_y - 16.0)
        scale_up = avail_up / max_pos if max_pos > 0 else 0.0
        scale_dn = avail_dn / max_neg if max_neg > 0 else 0.0
        # Use a single uniform symmetric scale so +100 and -100 have identical visual height!
        if max_pos > 0 and max_neg > 0:
            scale = min(scale_up, scale_dn)
        elif max_pos > 0:
            scale = scale_up
        elif max_neg > 0:
            scale = scale_dn
        else:
            scale = 0.0

        painter.setPen(QPen(QColor("#4A4A54"), 1))
        painter.drawLine(left, int(zero_y), left + plot_w, int(zero_y))

        n = len(self._items)
        slot_w = plot_w / max(1, n)
        bar_w = max(10.0, min(42.0, slot_w * 0.56))
        val_font = _ui_font(8, QFont.Bold)
        lbl_font = _ui_font(8)
        self._slot_rects = []

        for idx, (label, val) in enumerate(self._items):
            cx = left + slot_w * (idx + 0.5)
            x = cx - bar_w / 2.0
            h = abs(val) * scale
            self._slot_rects.append((QRectF(cx - slot_w / 2.0, top, slot_w, plot_h + 24), idx, label, val))

            if val > 0:
                y = zero_y - h
                painter.fillRect(int(x), int(y), int(bar_w), max(2, int(h)), QColor("#22C55E"))
                painter.setFont(val_font)
                painter.setPen(QColor("#22C55E"))
                painter.drawText(int(cx - slot_w / 2), int(y - 15), int(slot_w), 14, Qt.AlignCenter, f"+{_fmt_chart_num(val, self._lang)}")
            elif val < 0:
                y = zero_y
                painter.fillRect(int(x), int(y), int(bar_w), max(2, int(h)), QColor("#EF3340"))
                painter.setFont(val_font)
                painter.setPen(QColor("#EF3340"))
                painter.drawText(int(cx - slot_w / 2), int(y + h + 2), int(slot_w), 14, Qt.AlignCenter, f"-{_fmt_chart_num(-val, self._lang)}")
            else:
                painter.fillRect(int(x), int(zero_y - 1), int(bar_w), 2, QColor("#64646E"))
                painter.setFont(val_font)
                painter.setPen(QColor("#94949E"))
                painter.drawText(int(cx - slot_w / 2), int(zero_y - 15), int(slot_w), 14, Qt.AlignCenter, "0")

            painter.setFont(lbl_font)
            painter.setPen(QColor("#B4B4BE"))
            painter.drawText(
                int(cx - slot_w / 2),
                int(top + plot_h + 4),
                int(slot_w),
                24,
                Qt.AlignCenter | Qt.TextWordWrap,
                label,
            )


class StackedProportionBarWidget(QWidget):
    """Compact horizontal 100% stacked proportion bar (Up / Down / Unchanged) with exact counts & percentages.

    Uses true proportional widths (zero distortion) and safely handles 0-player totals.
    """

    def __init__(self, title: str = "", parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._title = title
        self._subtitle = ""
        self._lang = "tr"
        self._empty_text = "Henüz analiz verisi yok"
        self._total = 0
        self._segments: list[tuple[str, int, str]] = []  # (label, count, color_hex)
        self.setMinimumHeight(132)
        self.setMaximumHeight(165)

    def set_data(
        self,
        segments: list[tuple[str, int, str]],
        total: int,
        *,
        title: str | None = None,
        subtitle: str | None = None,
        empty_text: str | None = None,
        lang: str | None = None,
    ) -> None:
        if title is not None:
            self._title = title
        if subtitle is not None:
            self._subtitle = subtitle
        if empty_text is not None:
            self._empty_text = empty_text
        if lang is not None:
            self._lang = lang
        self._segments = list(segments)
        self._total = max(0, int(total))
        self.update()

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        rect = self.rect()

        painter.fillRect(rect, QColor("#1C1C20"))
        painter.setPen(QPen(QColor("#333338"), 1))
        painter.drawRoundedRect(rect.adjusted(0, 0, -1, -1), 6, 6)

        painter.setFont(_ui_font(10, QFont.Bold))
        painter.setPen(QColor("#EF3340"))
        painter.drawText(rect.adjusted(14, 10, -14, 0), Qt.AlignLeft | Qt.AlignTop, self._title)

        if self._subtitle:
            painter.setFont(_ui_font(8))
            painter.setPen(QColor("#94949E"))
            painter.drawText(rect.adjusted(14, 29, -14, 0), Qt.AlignLeft | Qt.AlignTop, self._subtitle)

        if not self._segments or self._total <= 0:
            painter.setPen(QColor("#94949E"))
            painter.setFont(_ui_font(9))
            painter.drawText(rect.adjusted(14, 44, -14, -10), Qt.AlignCenter, self._empty_text)
            return

        left, right = 14, 14
        bar_x = left
        bar_y = 50 if self._subtitle else 38
        bar_w = max(20, rect.width() - left - right)
        bar_h = 26

        # Track background
        painter.fillRect(bar_x, bar_y, bar_w, bar_h, QColor("#141417"))

        # Exact proportional segments (cumulative pixel edges eliminate rounding drift)
        cum = 0
        for _lbl, cnt, col_hex in self._segments:
            if cnt <= 0:
                continue
            x0 = bar_x + int(round((cum / self._total) * bar_w))
            cum += cnt
            x1 = bar_x + int(round((cum / self._total) * bar_w))
            seg_w = max(1, x1 - x0)
            painter.fillRect(x0, bar_y, seg_w, bar_h, QColor(col_hex))

        painter.setPen(QPen(QColor("#3E3E46"), 1))
        painter.drawRect(bar_x, bar_y, bar_w, bar_h)

        # Legend row with exact counts and percentages
        leg_y = bar_y + bar_h + 14
        n = len(self._segments)
        col_w = bar_w / max(1, n)
        lbl_font = _ui_font(9, QFont.Bold)
        sub_font = _ui_font(8)
        for idx, (lbl, cnt, col_hex) in enumerate(self._segments):
            sx = int(bar_x + idx * col_w)
            pct = (cnt / self._total) * 100.0 if self._total > 0 else 0.0
            painter.fillRect(sx, leg_y + 2, 10, 10, QColor(col_hex))
            painter.setFont(lbl_font)
            painter.setPen(QColor("#F1F1F3"))
            painter.drawText(sx + 16, leg_y - 2, int(col_w - 20), 16, Qt.AlignLeft | Qt.AlignVCenter, lbl)
            painter.setFont(sub_font)
            painter.setPen(QColor("#B4B4BE"))
            val_txt = f"{fmt_int(cnt, self._lang)}  ({fmt_float(pct, 1, self._lang)}%)"
            painter.drawText(sx + 16, leg_y + 15, int(col_w - 20), 16, Qt.AlignLeft | Qt.AlignVCenter, val_txt)


class HorizontalComparisonBarWidget(QWidget):
    """Compact horizontal same-scale bar chart for Total PA Gained vs Lost with explicit Net PA badge."""

    def __init__(self, title: str = "", parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._title = title
        self._lang = "tr"
        self._empty_text = "Henüz analiz verisi yok"
        self._gained_label = "Gained"
        self._lost_label = "Lost"
        self._net_label = "Net PA"
        self._gained = 0
        self._lost = 0
        self.setMinimumHeight(132)
        self.setMaximumHeight(165)

    def set_data(
        self,
        *,
        gained: int,
        lost: int,
        title: str | None = None,
        gained_label: str | None = None,
        lost_label: str | None = None,
        net_label: str | None = None,
        empty_text: str | None = None,
        lang: str | None = None,
    ) -> None:
        if title is not None:
            self._title = title
        if gained_label is not None:
            self._gained_label = gained_label
        if lost_label is not None:
            self._lost_label = lost_label
        if net_label is not None:
            self._net_label = net_label
        if empty_text is not None:
            self._empty_text = empty_text
        if lang is not None:
            self._lang = lang
        self._gained = max(0, int(gained))
        self._lost = max(0, int(lost))
        self.update()

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        rect = self.rect()

        painter.fillRect(rect, QColor("#1C1C20"))
        painter.setPen(QPen(QColor("#333338"), 1))
        painter.drawRoundedRect(rect.adjusted(0, 0, -1, -1), 6, 6)

        painter.setFont(_ui_font(10, QFont.Bold))
        painter.setPen(QColor("#EF3340"))
        painter.drawText(rect.adjusted(14, 10, -14, 0), Qt.AlignLeft | Qt.AlignTop, self._title)

        net = self._gained - self._lost
        net_sign = "+" if net > 0 else ("-" if net < 0 else "")
        net_txt = f"{self._net_label}: {net_sign}{fmt_int(abs(net), self._lang)}"
        net_col = "#22C55E" if net > 0 else ("#EF3340" if net < 0 else "#F1F1F3")
        painter.setFont(_ui_font(9, QFont.Bold))
        painter.setPen(QColor(net_col))
        painter.drawText(rect.adjusted(14, 10, -14, 0), Qt.AlignRight | Qt.AlignTop, net_txt)

        max_v = max(self._gained, self._lost)
        rows = [
            (self._gained_label, self._gained, f"+{fmt_int(self._gained, self._lang)}" if self._gained > 0 else "0", "#22C55E"),
            (self._lost_label, self._lost, f"-{fmt_int(self._lost, self._lang)}" if self._lost > 0 else "0", "#EF3340"),
        ]

        left = 14
        right = 14
        lbl_w = 110
        val_w = 80
        bar_x = left + lbl_w
        bar_max_w = max(20, rect.width() - left - right - lbl_w - val_w - 8)
        row_y = 46
        bar_h = 22

        lbl_font = _ui_font(9, QFont.Bold)
        val_font = _ui_font(9, QFont.Bold)

        for lbl, val, val_str, col_hex in rows:
            painter.setFont(lbl_font)
            painter.setPen(QColor("#D0D0D8"))
            painter.drawText(left, row_y, lbl_w - 6, bar_h, Qt.AlignLeft | Qt.AlignVCenter, lbl)

            painter.fillRect(bar_x, row_y + 2, bar_max_w, bar_h - 4, QColor("#141417"))
            if max_v > 0 and val > 0:
                w = max(2, int(round((val / max_v) * bar_max_w)))
                painter.fillRect(bar_x, row_y + 2, w, bar_h - 4, QColor(col_hex))
            painter.setPen(QPen(QColor("#333338"), 1))
            painter.drawRect(bar_x, row_y + 2, bar_max_w, bar_h - 4)

            painter.setFont(val_font)
            painter.setPen(QColor(col_hex if val > 0 else "#94949E"))
            painter.drawText(bar_x + bar_max_w + 8, row_y, val_w, bar_h, Qt.AlignRight | Qt.AlignVCenter, val_str)
            row_y += 34
