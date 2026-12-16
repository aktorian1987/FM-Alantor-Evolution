"""Lightweight native QPainter bar chart widget for real FMDE analysis data."""
from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QFont, QPainter, QPen
from PySide6.QtWidgets import QWidget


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
        title_font = QFont("Segoe UI", 10, QFont.Bold)
        painter.setFont(title_font)
        painter.setPen(QColor("#EF3340"))
        painter.drawText(rect.adjusted(10, 6, -10, 0), Qt.AlignLeft | Qt.AlignTop, self._title)

        if not self._items:
            painter.setPen(QColor("#94949E"))
            painter.setFont(QFont("Segoe UI", 9))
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

        val_font = QFont("Segoe UI", 8, QFont.Bold)
        lbl_font = QFont("Segoe UI", 8)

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
