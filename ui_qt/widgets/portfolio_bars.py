"""配置和持倉圖條共用繪圖口徑，來源數值由各頁投影提供。"""

from collections.abc import Sequence
from decimal import Decimal

from PySide6.QtCore import QLineF, QModelIndex, QRectF, Qt
from PySide6.QtGui import QBrush, QColor, QPainter
from PySide6.QtWidgets import (
    QApplication, QFrame, QGridLayout, QHBoxLayout, QLabel, QSizePolicy, QStyle, QStyledItemDelegate,
    QStyleOptionViewItem, QVBoxLayout, QWidget,
)

from ui_qt.theme import MIDNIGHT_ANALYST


class HoldingPnlDelegate(QStyledItemDelegate):
    """金額右對齊，左側以等距零軸畫目前可比的毛損益。"""

    def __init__(self, parent: QWidget) -> None:
        super().__init__(parent)
        self._values: tuple[Decimal | None, ...] = ()
        self._scale = Decimal(0)

    def set_values(self, values: Sequence[Decimal | None]) -> None:
        self._values = tuple(values)
        self._scale = max((abs(value) for value in values if value is not None), default=Decimal(0))

    def paint(self, painter: QPainter, option: QStyleOptionViewItem, index: QModelIndex) -> None:
        row = index.row()
        value = self._values[row] if 0 <= row < len(self._values) else None
        cell = QStyleOptionViewItem(option)
        self.initStyleOption(cell, index)
        label = cell.text if value is not None else "未知"
        cell.text = ""
        style = cell.widget.style() if cell.widget is not None else QApplication.style()
        style.drawControl(QStyle.ControlElement.CE_ItemViewItem, cell, painter, cell.widget)
        text_space = option.fontMetrics.horizontalAdvance("-999,999,999.99") + 16
        rect = QRectF(option.rect).adjusted(5, 0, -min(text_space, option.rect.width() * 0.63), 0)
        painter.save()
        painter.setClipRect(option.rect)
        if value is not None and rect.width() >= 25:
            center = rect.center()
            painter.setPen(QColor(MIDNIGHT_ANALYST.border))
            painter.drawLine(QLineF(rect.left(), center.y(), rect.right(), center.y()))
            if value and self._scale:
                length = float(abs(value) / self._scale) * rect.width() / 2
                color = MIDNIGHT_ANALYST.market_up if value > 0 else MIDNIGHT_ANALYST.market_down
                start = center.x() if value > 0 else center.x() - length
                painter.fillRect(QRectF(start, center.y() - 3, length, 6), QColor(color))
            painter.setPen(QColor(MIDNIGHT_ANALYST.text_muted))
            painter.drawLine(QLineF(center.x(), center.y() - 5, center.x(), center.y() + 5))
        color = cell.palette.text().color()
        foreground = index.data(Qt.ItemDataRole.ForegroundRole)
        if value is None:
            color = QColor(MIDNIGHT_ANALYST.text_muted)
        elif isinstance(foreground, QBrush):
            color = foreground.color()
        painter.setFont(cell.font)
        painter.setPen(color)
        left = rect.right() + 7 if rect.width() >= 25 else option.rect.left() + 4
        text_rect = QRectF(option.rect)
        text_rect.setLeft(left)
        text_rect.setRight(text_rect.right() - 8)
        label = option.fontMetrics.elidedText(label, Qt.ElideRight, max(0, int(text_rect.width())))
        painter.drawText(text_rect, Qt.AlignRight | Qt.AlignVCenter, label)
        painter.restore()


class _WeightTrack(QWidget):
    def __init__(self, actual: int | None, reference: int | None, parent: QWidget) -> None:
        super().__init__(parent)
        self._actual = actual
        self._reference = reference
        self.setMinimumHeight(16)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)

    def paintEvent(self, event) -> None:  # noqa: N802 - Qt 覆寫
        painter = QPainter(self)
        width = max(1, self.width() - 2)
        mid = self.height() / 2
        painter.fillRect(QRectF(1, mid - 4, width, 8), QColor(MIDNIGHT_ANALYST.surface_3))
        if self._actual is not None:
            length = width * self._actual / 10000
            painter.fillRect(QRectF(1, mid - 3, length, 6), QColor(MIDNIGHT_ANALYST.accent))
        if self._reference is not None:
            left = width * self._reference / 10000
            painter.fillRect(QRectF(left, mid - 7, 2, 14), QColor(MIDNIGHT_ANALYST.warning))
        painter.end()


def _display_bp(value: int | None) -> str:
    if value is None:
        return "未知"
    return f"{Decimal(value) / 100:.2f}%"


class PortfolioWeightChart(QFrame):
    """用同一條 0–100% 軸對照既有權重。文字保留真零與未知。"""

    def __init__(self, title: str, legend: str, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setFrameShape(QFrame.Shape.StyledPanel)
        self.setMinimumWidth(0)
        self.setAccessibleName(title)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(10, 8, 10, 8)
        title_label = QLabel(title)
        font = title_label.font()
        font.setBold(True)
        title_label.setFont(font)
        layout.addWidget(title_label)
        self._base_legend = legend
        self.legend_label = QLabel(legend + "｜共用刻度 0–100%")
        self.legend_label.setWordWrap(True)
        layout.addWidget(self.legend_label)
        self.status_label = QLabel()
        self.status_label.setWordWrap(True)
        layout.addWidget(self.status_label)
        self._rows = QGridLayout()
        self._rows.setColumnStretch(1, 1)
        layout.addLayout(self._rows)
        self.weight_axis = QWidget(self)
        self.weight_axis.setAccessibleName("權重刻度 0%、50%、100%")
        self.weight_axis.setStyleSheet(
            f"color: {MIDNIGHT_ANALYST.text_muted}; font-size: 10px; font-family: {MIDNIGHT_ANALYST.mono_family};"
        )
        axis_layout = QHBoxLayout(self.weight_axis)
        axis_layout.setContentsMargins(1, 0, 1, 0)
        axis_layout.setSpacing(0)
        for text, alignment in (
            ("0%", Qt.AlignLeft), ("50%", Qt.AlignHCenter), ("100%", Qt.AlignRight),
        ):
            label = QLabel(text, self.weight_axis)
            label.setAlignment(alignment)
            axis_layout.addWidget(label, 1)
        self._rows.addWidget(self.weight_axis, 0, 1)
        self.weight_axis.hide()
        self.insight_label = QLabel()
        self.insight_label.setObjectName("portfolioWeightInsight")
        self.insight_label.setWordWrap(True)
        self.insight_label.setStyleSheet(
            f"background: rgba(79, 183, 229, 0.10); color: {MIDNIGHT_ANALYST.text_primary}; "
            f"border-left: 3px solid {MIDNIGHT_ANALYST.accent}; border-radius: 3px; "
            f"padding: 5px 8px; font-size: 11px;"
        )
        self.insight_label.hide()
        layout.addWidget(self.insight_label)
        layout.addStretch()

    def set_rows(
        self,
        rows: Sequence[tuple[str, int | None, int | None]],
        *,
        empty: str = "尚無可繪製的權重。",
        limit: int = 6,
    ) -> None:
        while self._rows.count() > 1:
            item = self._rows.takeAt(self._rows.count() - 1)
            widget = item.widget() if item is not None else None
            if widget is not None:
                widget.hide()
                widget.deleteLater()

        self.status_label.setText(
            empty if not rows else (f"顯示 {limit}／{len(rows)} 列。完整資料在下方表格。" if len(rows) > limit else "")
        )
        self.status_label.setVisible(bool(self.status_label.text()))
        self.weight_axis.setVisible(bool(rows))
        has_reference = any(
            reference is not None and 0 <= reference <= 10000
            for _, _, reference in rows[:limit]
        )
        self.legend_label.setText(
            f"{self._base_legend}｜共用刻度 0–100%"
            if not rows or has_reference
            else "橫條為實際權重｜共用刻度 0–100%（無參考目標）"
        )
        best_gap: tuple[int, str, int] | None = None
        comparable = 0
        for row, (name, actual, reference) in enumerate(rows[:limit], start=1):
            actual = actual if actual is not None and 0 <= actual <= 10000 else None
            reference = reference if reference is not None and 0 <= reference <= 10000 else None
            self._rows.addWidget(QLabel(name), row, 0)
            self._rows.addWidget(_WeightTrack(actual, reference, self), row, 1)
            delta = ""
            if actual is not None and reference is not None:
                diff = actual - reference
                comparable += 1
                if best_gap is None or abs(diff) > best_gap[0]:
                    best_gap = (abs(diff), name, diff)
                delta = f"（{Decimal(diff) / 100:+.2f} 個百分點）"
            values = QLabel(f"{_display_bp(actual)} ／ {_display_bp(reference)}{delta}")
            values.setWordWrap(True)
            self._rows.addWidget(values, row, 2)
        if best_gap is not None and comparable > 0:
            abs_diff, gap_name, signed_diff = best_gap
            if abs_diff == 0:
                self.insight_label.setText(f"可比較的 {comparable} 檔均與參考目標一致。")
            else:
                direction = "高於" if signed_diff > 0 else "低於"
                self.insight_label.setText(
                    f"可比較的 {comparable} 檔中，{gap_name} {direction}參考目標 "
                    f"{Decimal(abs_diff) / 100:.2f} 個百分點，差距最大。"
                )
            self.insight_label.show()
        else:
            self.insight_label.hide()
