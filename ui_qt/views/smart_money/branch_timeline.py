"""呈現已載入分點明細中的逐日淨買賣超。"""
from __future__ import annotations

from math import ceil
from typing import Any

from PySide6.QtCore import Qt, QRectF
from PySide6.QtGui import QColor, QPainter, QPen
from PySide6.QtWidgets import QWidget

from ui_qt.theme import MIDNIGHT_ANALYST


class BranchTimeline(QWidget):
    """只畫 reader 提供的有值交易日；缺日維持缺值。"""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._points: tuple[tuple[str, int], ...] = ()
        self.setMinimumHeight(120)
        self.setMaximumHeight(150)
        self.setAccessibleName("所選分點逐日淨買賣超")
        self.clear()

    def set_branch(self, branch: Any) -> None:
        points = []
        for item in getattr(branch, "sparkline_details", ()):
            if not isinstance(item, (tuple, list)) or len(item) != 2:
                continue
            day, value = item
            if not isinstance(value, int) or isinstance(value, bool):
                continue
            points.append((str(day), value))
        self._points = tuple(points)
        quality = []
        if getattr(branch, "has_estimated_lots", False):
            quality.append("含估算張數")
        if getattr(branch, "unavailable_event_count", 0):
            quality.append("部分交易張數未知")
        quality_text = "；".join(quality) or "已提供張數"
        description = "；".join(f"{day} {value:+,} 張" for day, value in points)
        text = f"{getattr(branch, 'branch_display_name', '')}｜{quality_text}｜{description or '沒有可繪製的逐日資料'}"
        self.setAccessibleDescription(text)
        self.setToolTip(text + "。只顯示來源提供的最近五筆；缺日不視為零。")
        self.update()

    def clear(self) -> None:
        self._points = ()
        self.setAccessibleDescription("選取一個分點可查看逐日買賣超。")
        self.setToolTip("選取一個分點可查看逐日買賣超。")
        self.update()

    def paintEvent(self, _event) -> None:  # noqa: N802 - Qt 介面
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setPen(QColor(MIDNIGHT_ANALYST.text_secondary))
        if not self._points:
            painter.drawText(self.rect(), Qt.AlignmentFlag.AlignCenter, "選取分點查看逐日淨買賣超")
            return
        label_height = painter.fontMetrics().height()
        rect = QRectF(12, 12, max(1, self.width() - 24), max(1, self.height() - label_height - 20))
        baseline = rect.center().y()
        scale = max(abs(value) for _, value in self._points) or 1
        painter.setPen(QPen(QColor(MIDNIGHT_ANALYST.border), 1))
        painter.drawLine(int(rect.left()), int(baseline), int(rect.right()), int(baseline))
        step = rect.width() / len(self._points)
        bar_width = max(2.0, min(28.0, step * 0.55))
        label_width = max(painter.fontMetrics().horizontalAdvance(day[-5:]) for day, _ in self._points)
        label_stride = max(1, ceil((label_width + 6) / step))
        for index, (day, value) in enumerate(self._points):
            center = rect.left() + step * (index + 0.5)
            height = abs(value) / scale * (rect.height() / 2 - 5)
            top = baseline - height if value > 0 else baseline
            painter.fillRect(
                QRectF(center - bar_width / 2, top, bar_width, max(1.0, height)),
                QColor(MIDNIGHT_ANALYST.market_up if value > 0 else MIDNIGHT_ANALYST.market_down
                       if value < 0 else MIDNIGHT_ANALYST.market_flat),
            )
            if index % label_stride == 0:
                painter.setPen(QColor(MIDNIGHT_ANALYST.text_secondary))
                label_left = max(0.0, min(center - label_width / 2, self.width() - label_width))
                painter.drawText(QRectF(label_left, rect.bottom() + 4, label_width, label_height),
                                 int(Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignTop), day[-5:])
