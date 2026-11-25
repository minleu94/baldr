"""以整數張數顯示分點買賣超與可比的零軸。"""

from PySide6.QtCore import QRect, Qt
from PySide6.QtGui import QColor, QPainter
from PySide6.QtWidgets import QStyle, QStyledItemDelegate

from ui_qt.theme import MIDNIGHT_ANALYST
from ui_qt.views.smart_money.terminal_table_model import ROLE_NET_VOLUME


def paint_net_volume(painter: QPainter, rect: QRect, amount: int, scale: int) -> tuple[QColor, QRect]:
    """繪製共用零軸，並保留數字與零軸間的垂直留白。"""

    track = rect.adjusted(8, rect.height() - 7, -8, -4)
    center = track.center().x()
    painter.fillRect(track, QColor(MIDNIGHT_ANALYST.surface_3))
    if amount and scale > 0:
        length = max(1, (track.width() // 2) * abs(amount) // scale)
        color = MIDNIGHT_ANALYST.market_up if amount > 0 else MIDNIGHT_ANALYST.market_down
        start = center if amount > 0 else center - length
        painter.fillRect(start, track.top(), length, track.height(), QColor(color))
    painter.fillRect(center, track.top() - 1, 1, track.height() + 2, QColor(MIDNIGHT_ANALYST.text_muted))
    text_rect = rect.adjusted(0, 0, 0, -12)
    if amount > 0:
        return QColor("#fda4af"), text_rect
    if amount < 0:
        return QColor("#86efac"), text_rect
    return QColor(MIDNIGHT_ANALYST.text_primary), text_rect


class DetailTableDelegate(QStyledItemDelegate):
    def paint(self, painter, option, index) -> None:
        volume = index.data(ROLE_NET_VOLUME)
        if volume is None:
            super().paint(painter, option, index)
            return

        painter.save()
        rect = option.rect
        painter.setClipRect(rect)
        if option.state & QStyle.StateFlag.State_Selected:
            painter.fillRect(rect, QColor(MIDNIGHT_ANALYST.table_selected))
        color, value_rect = paint_net_volume(painter, rect, *volume)
        painter.setFont(option.font)
        painter.setPen(color)
        text_rect = value_rect.adjusted(8, 0, -8, 0)
        text = option.fontMetrics.elidedText(
            str(index.data(Qt.DisplayRole)), Qt.TextElideMode.ElideRight, text_rect.width()
        )
        painter.drawText(text_rect, Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter, text)
        painter.restore()
