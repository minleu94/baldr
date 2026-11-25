"""
Terminal Delegate
純 Qt 原生繪圖實作：無 WebView, 無大量元件，極致低 CPU/RAM 佔用。
負責繪製 Row Intensity, Pill Badges, Inline Sparkline 與 Text Hierarchy。
已優化：漸層折線/面積圖、多彩語意標籤與左側精緻色彩指示條。
"""

from PySide6.QtWidgets import QStyledItemDelegate, QStyle
from PySide6.QtCore import Qt, QRect, QRectF, QPointF, QEvent
from PySide6.QtGui import QPainter, QColor, QPen, QBrush, QFont, QPainterPath, QLinearGradient
from ui_qt.theme import MIDNIGHT_ANALYST
from ui_qt.views.smart_money.detail_table_delegate import paint_net_volume
from ui_qt.views.smart_money.terminal_table_model import (
    ROLE_BADGES, ROLE_INTENSITY, ROLE_NET_VOLUME, ROLE_SPARKLINE,
)

class TerminalScannerDelegate(QStyledItemDelegate):
    def __init__(self, parent=None, *, badges_column=6, trend_column=7, net_column=2):
        super().__init__(parent)
        self.chart_type = 'bar'  # 'line', 'bar', 'area'
        self.badges_column = badges_column
        self.trend_column = trend_column
        self.net_column = net_column
        self.color_text_normal = QColor(MIDNIGHT_ANALYST.text_primary)
        self.color_sparkline_pos = QColor(MIDNIGHT_ANALYST.market_up)
        self.color_sparkline_neg = QColor(MIDNIGHT_ANALYST.market_down)
        self.color_sparkline_base = QColor(MIDNIGHT_ANALYST.text_muted)
        self.color_border_line = QColor(MIDNIGHT_ANALYST.border_subtle)
        self.row_colors = (QColor(MIDNIGHT_ANALYST.surface_1), QColor(MIDNIGHT_ANALYST.app_bg))
        self.selection_color = QColor(MIDNIGHT_ANALYST.table_selected)

    def paint(self, painter: QPainter, option, index):
        painter.save()
        painter.setRenderHint(QPainter.Antialiasing, True)
        
        rect = option.rect
        painter.setClipRect(rect)
        
        # 1. 取得自定義資料
        intensity = index.data(ROLE_INTENSITY) or 0
        col = index.column()
        selected = option.state & QStyle.StateFlag.State_Selected
        painter.fillRect(rect, self.selection_color if selected else self.row_colors[index.row() % 2])
        if col == 0 and intensity:
            bar_color = self.color_sparkline_pos if intensity > 0 else self.color_sparkline_neg
            painter.fillRect(rect.x(), rect.y() + 3, min(4, 1 + abs(intensity)), rect.height() - 6, bar_color)
        
        # 3. 分欄繪製
        if col == self.badges_column:
            # Badges Column
            badges = index.data(ROLE_BADGES)
            if badges:
                self._draw_badges(painter, rect, badges)
        elif col == self.trend_column:
            # Sparkline Column
            sparkline_data = index.data(ROLE_SPARKLINE)
            if sparkline_data:
                self._draw_sparkline(painter, rect, sparkline_data)
        else:
            text = str(index.data(Qt.DisplayRole) or "")
            color = self.color_text_normal
            volume = index.data(ROLE_NET_VOLUME) if col == self.net_column else None
            if volume is not None:
                color, rect = paint_net_volume(painter, rect, *volume)
            self._draw_text(painter, rect, text, col == 1, index.data(Qt.TextAlignmentRole), color)
            
        # 4. 繪製細微的水平格線
        painter.setPen(self.color_border_line)
        painter.drawLine(option.rect.bottomLeft(), option.rect.bottomRight())
        if option.state & QStyle.StateFlag.State_HasFocus:
            painter.setPen(QColor(MIDNIGHT_ANALYST.accent))
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawRect(option.rect.adjusted(1, 1, -1, -1))
        
        painter.restore()

    def _draw_text(self, painter: QPainter, rect: QRect, text: str, bold: bool, alignment, color: QColor):
        if not alignment:
            alignment = Qt.AlignLeft | Qt.AlignVCenter
            
        font = painter.font()
        
        font.setBold(bold)
        painter.setPen(color)
        painter.setFont(font)
        
        # 留白邊距 10px
        text_rect = rect.adjusted(10, 0, -10, 0)
        elided_text = painter.fontMetrics().elidedText(text, Qt.ElideRight, text_rect.width())
        painter.drawText(text_rect, alignment, elided_text)

    def _draw_badges(self, painter: QPainter, rect: QRect, badges: list):
        if not badges: return
        
        font = painter.font()
        font.setPointSize(max(8, font.pointSize() - 1))
        font.setBold(True)
        painter.setFont(font)
        fm = painter.fontMetrics()
        
        x_offset = rect.x() + 10
        y_center = rect.y() + rect.height() // 2
        
        for badge_text in badges:
            text_width = fm.horizontalAdvance(badge_text)
            badge_width = text_width + 14
            badge_height = fm.height() + 6
            
            badge_rect = QRect(
                x_offset,
                y_center - badge_height // 2,
                badge_width,
                badge_height
            )
            
            # 若超出範圍則截斷不畫
            if badge_rect.right() > rect.right():
                break
                
            # 依據文字內容，語意化指派顏色
            text_upper = badge_text.upper()
            if any(k in text_upper for k in ["BUY", "吸籌", "買超", "強勢"]):
                bg_color = QColor("#4c1526")
                bg_color.setAlpha(180)
                fg_color = QColor("#fda4af")
            elif any(k in text_upper for k in ["SELL", "出貨", "賣超", "弱勢"]):
                bg_color = QColor("#0e3b2c")
                bg_color.setAlpha(180)
                fg_color = QColor("#86efac")
            elif any(k in text_upper for k in ["STRONG", "強大"]):
                bg_color = QColor("#581c87") # 淡紫背景
                bg_color.setAlpha(180)
                fg_color = QColor("#c084fc") # 亮紫字體
            elif any(k in text_upper for k in ["MED", "中等"]):
                bg_color = QColor("#78350f") # 淡橘背景
                bg_color.setAlpha(180)
                fg_color = QColor("#fbbf24") # 亮橘字體
            else:
                bg_color = QColor("#1e293b") # 預設 Slate 800
                fg_color = QColor("#cbd5e1") # Slate 300
                
            # 畫背景
            painter.setPen(Qt.NoPen)
            painter.setBrush(QBrush(bg_color))
            painter.drawRoundedRect(badge_rect, 4, 4) # 精緻小圓角
            
            # 畫文字
            painter.setPen(fg_color)
            painter.drawText(badge_rect, Qt.AlignCenter, badge_text)
            
            x_offset += badge_width + 6

    def _draw_sparkline(self, painter: QPainter, rect: QRect, data: list):
        if not data:
            return
            
        # 在欄位內用固定最大繪圖寬度，避免 5 根 bar 隨欄寬被拉太開。
        draw_rect = rect.adjusted(14, 8, -10, -8)
        
        max_val = max(0, max(data))
        min_val = min(0, min(data))
        val_range = max_val - min_val or 1
        
        # 繪製基準線 (Zero line)
        y_zero = draw_rect.bottom() + (min_val / val_range) * draw_rect.height()
        if max_val > 0 and min_val < 0:
            painter.setPen(QPen(self.color_border_line, 1, Qt.DashLine))
            painter.drawLine(draw_rect.left(), int(y_zero), draw_rect.right(), int(y_zero))
        
        # 計算點位。bar chart 使用緊湊繪圖區，line/area 仍使用可用寬度。
        points = []
        chart_width = draw_rect.width()
        if self.chart_type == 'bar':
            chart_width = min(draw_rect.width(), max(84.0, (len(data) - 1) * 30.0))
        x_step = chart_width / max(1, len(data) - 1)
        for i, val in enumerate(data):
            x = draw_rect.center().x() if len(data) == 1 else draw_rect.left() + i * x_step
            normalized = (val - min_val) / val_range
            y = draw_rect.bottom() - (normalized * draw_rect.height())
            points.append((x, y, val))
            
        # 決定主線條顏色 (看最後一天的趨勢)
        pen_color = self.color_sparkline_base
        if data[-1] > 0:
            pen_color = self.color_sparkline_pos
        elif data[-1] < 0:
            pen_color = self.color_sparkline_neg
            
        if self.chart_type == 'bar' or len(points) == 1:
            # Bar Chart (Histogram)
            painter.setPen(Qt.NoPen)
            bar_width = min(14.0, max(2.0, x_step * 0.48))
            
            for x, y, val in points:
                color = self.color_sparkline_pos if val > 0 else self.color_sparkline_neg if val < 0 else self.color_sparkline_base
                painter.setBrush(QBrush(color))
                
                # 計算 bar 的矩形 (從零軸出發)
                if val >= 0:
                    bar_rect = QRectF(x - bar_width/2, y, bar_width, y_zero - y)
                else:
                    bar_rect = QRectF(x - bar_width/2, y_zero, bar_width, y - y_zero)
                
                # 若數值太小，保證至少 1px 高度
                if bar_rect.height() < 1:
                    bar_rect.setHeight(1)
                    if val >= 0:
                        bar_rect.moveTop(y_zero - 1)
                
                # 繪製帶圓角的微型直方圖
                painter.drawRoundedRect(bar_rect, 1.5, 1.5)
                
        else:
            # Line or Area Chart
            pen = QPen(pen_color, 2)
            pen.setJoinStyle(Qt.RoundJoin)
            pen.setCapStyle(Qt.RoundCap)
            painter.setPen(pen)
            painter.setBrush(Qt.NoBrush)
            
            path = QPainterPath(QPointF(points[0][0], points[0][1]))
            for p in points[1:]:
                path.lineTo(QPointF(p[0], p[1]))
                
            if self.chart_type == 'area':
                # 畫實線邊框
                painter.drawPath(path)
                
                # 建立封閉的面積路徑
                area_path = QPainterPath(path)
                area_path.lineTo(QPointF(points[-1][0], y_zero))
                area_path.lineTo(QPointF(points[0][0], y_zero))
                area_path.closeSubpath()
                
                # 建立垂直線性漸層，從主色漸變為透明
                gradient = QLinearGradient(0, draw_rect.top(), 0, draw_rect.bottom())
                color_start = QColor(pen_color)
                color_start.setAlpha(80) # 頂部不透明度 30%
                color_end = QColor(pen_color)
                color_end.setAlpha(5)   # 底部趨近透明
                
                gradient.setColorAt(0.0, color_start)
                gradient.setColorAt(1.0, color_end)
                
                painter.setPen(Qt.NoPen)
                painter.setBrush(QBrush(gradient))
                painter.drawPath(area_path)
            else:
                # 一般 Line Chart
                painter.drawPath(path)

    def helpEvent(self, event, view, option, index):
        from PySide6.QtWidgets import QToolTip
        if event and event.type() == QEvent.ToolTip:
            tooltip = index.data(Qt.ToolTipRole)
            if tooltip:
                QToolTip.showText(event.globalPos(), tooltip, view)
                return True
        return super().helpEvent(event, view, option, index)
