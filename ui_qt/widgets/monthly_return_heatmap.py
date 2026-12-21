"""12 回測分析：執行直出權益／回撤預覽圖 ＋ 年度×月份報酬熱力圖。"""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal
from typing import Any

from PySide6.QtCore import QPointF, QRectF, Qt, Signal
from PySide6.QtGui import QColor, QFont, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import (
    QAbstractItemView,
    QFrame,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QPushButton,
    QStyledItemDelegate,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from ui_qt.theme import MIDNIGHT_ANALYST


@dataclass(frozen=True)
class EquityDrawdownSeries:
    dates: tuple[str, ...]
    equities: tuple[float, ...]
    drawdowns_pct: tuple[float, ...]


def extract_equity_drawdown_series(equity_series: Any) -> EquityDrawdownSeries:
    """從 pandas Series（DatetimeIndex）萃取權益與水下回撤百分比。"""
    if equity_series is None:
        return EquityDrawdownSeries((), (), ())
    try:
        items = list(equity_series.dropna().items())
    except Exception:
        return EquityDrawdownSeries((), (), ())
    if len(items) < 2:
        return EquityDrawdownSeries((), (), ())

    dates: list[str] = []
    equities: list[float] = []
    drawdowns: list[float] = []
    peak = -1e18
    for idx, val in items:
        eq = float(val)
        if eq <= 0:
            continue
        peak = max(peak, eq)
        dd = ((eq / peak) - 1.0) * 100.0 if peak > 0 else 0.0
        d_str = idx.strftime("%Y-%m-%d") if hasattr(idx, "strftime") else str(idx)[:10]
        dates.append(d_str)
        equities.append(eq)
        drawdowns.append(dd)
    return EquityDrawdownSeries(tuple(dates), tuple(equities), tuple(drawdowns))


class _EquityDrawdownCanvas(QWidget):
    """精簡版雙層圖：上層權益曲線、下層水下回撤面積。"""

    clicked = Signal()

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._series = EquityDrawdownSeries((), (), ())
        self.setMinimumHeight(140)
        self.setMaximumHeight(156)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setAccessibleName("權益曲線與水下回撤預覽圖")
        self.setAccessibleDescription("按 Enter 或空白鍵展開完整圖表")
        self.setToolTip("點擊或按 Enter 查看完整權益曲線與回撤圖")

    def set_series(self, series: EquityDrawdownSeries) -> None:
        self._series = series
        self.update()

    def mousePressEvent(self, event) -> None:  # noqa: N802 - Qt override
        super().mousePressEvent(event)
        self.setFocus(Qt.FocusReason.MouseFocusReason)
        self.clicked.emit()

    def keyPressEvent(self, event) -> None:  # noqa: N802 - Qt override
        if event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter, Qt.Key.Key_Space):
            self.clicked.emit()
            event.accept()
            return
        super().keyPressEvent(event)

    def paintEvent(self, event) -> None:  # noqa: N802 - Qt override
        super().paintEvent(event)
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        n = len(self._series.equities)
        if n < 2:
            painter.setPen(QColor(MIDNIGHT_ANALYST.text_muted))
            painter.drawText(self.rect(), Qt.AlignmentFlag.AlignCenter, "執行回測後即顯示權益曲線與水下回撤預覽")
            return

        w = float(self.width())
        h = float(self.height())
        left_pad = 54.0
        right_pad = 16.0
        plot_w = max(80.0, w - left_pad - right_pad)

        # 上半：權益曲線 (y=8..h*0.62)
        eq_top = 8.0
        eq_bot = h * 0.60
        eq_h = max(30.0, eq_bot - eq_top)
        eqs = self._series.equities
        eq_min = min(eqs)
        eq_max = max(eqs)
        eq_span = max(1e-6, eq_max - eq_min)

        painter.setPen(QPen(QColor(MIDNIGHT_ANALYST.border_subtle), 1, Qt.PenStyle.DashLine))
        painter.drawLine(QPointF(left_pad, eq_bot), QPointF(left_pad + plot_w, eq_bot))

        eq_path = QPainterPath()
        for i, eq in enumerate(eqs):
            x = left_pad + (float(i) / float(n - 1)) * plot_w
            y = eq_bot - ((eq - eq_min) / eq_span) * eq_h
            if i == 0:
                eq_path.moveTo(QPointF(x, y))
            else:
                eq_path.lineTo(QPointF(x, y))
        is_gain = eqs[-1] >= eqs[0]
        eq_col = QColor(MIDNIGHT_ANALYST.market_up if is_gain else MIDNIGHT_ANALYST.market_down)
        painter.setPen(QPen(eq_col, 2.0))
        painter.drawPath(eq_path)

        painter.setFont(QFont("", 8))
        painter.setPen(QColor(MIDNIGHT_ANALYST.text_secondary))
        painter.drawText(QRectF(2.0, eq_top - 2.0, left_pad - 6.0, 14.0), Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter, f"{eq_max:,.0f}")
        painter.drawText(QRectF(2.0, eq_bot - 12.0, left_pad - 6.0, 14.0), Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter, f"{eq_min:,.0f}")

        # 下半：水下回撤 (y=h*0.66..h-16)
        dd_top = h * 0.66
        dd_bot = max(dd_top + 20.0, h - 16.0)
        dd_h = dd_bot - dd_top
        dds = self._series.drawdowns_pct
        min_dd = min(0.0, min(dds))
        dd_span = max(1.0, abs(min_dd))

        dd_path = QPainterPath()
        dd_path.moveTo(QPointF(left_pad, dd_top))
        for i, dd in enumerate(dds):
            x = left_pad + (float(i) / float(n - 1)) * plot_w
            y = dd_top + (abs(dd) / dd_span) * dd_h
            dd_path.lineTo(QPointF(x, y))
        dd_path.lineTo(QPointF(left_pad + plot_w, dd_top))
        dd_path.closeSubpath()

        dd_fill = QColor(MIDNIGHT_ANALYST.market_down)
        dd_fill.setAlpha(75)
        painter.fillPath(dd_path, dd_fill)
        painter.setPen(QPen(QColor(MIDNIGHT_ANALYST.market_down), 1.2))
        painter.drawPath(dd_path)

        painter.setPen(QColor(MIDNIGHT_ANALYST.text_muted))
        painter.drawText(QRectF(2.0, dd_bot - 12.0, left_pad - 6.0, 14.0), Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter, f"{min_dd:.1f}%")
        first_day, last_day = self._series.dates[0], self._series.dates[-1]
        metrics = painter.fontMetrics()
        first_width = metrics.horizontalAdvance(first_day)
        last_width = metrics.horizontalAdvance(last_day)
        date_band = QRectF(left_pad, dd_bot + 1.0, max(0.0, w - left_pad - right_pad), metrics.height())
        if date_band.width() >= last_width:
            painter.drawText(date_band, Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter, last_day)
        if date_band.width() >= first_width + last_width + 8:
            painter.drawText(date_band, Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter, first_day)


class EquityDrawdownPreviewWidget(QFrame):
    """實驗摘要頁內嵌之權益曲線＋水下回撤預覽卡。"""

    expandRequested = Signal()

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("backtestSummaryEquityPreview")
        self._series = EquityDrawdownSeries((), (), ())
        self._last_fingerprint: tuple[Any, ...] | None = None
        self.setStyleSheet(
            f"QFrame#backtestSummaryEquityPreview {{ background: {MIDNIGHT_ANALYST.surface_2}; "
            f"border: 1px solid {MIDNIGHT_ANALYST.border}; border-radius: 6px; }}"
        )
        root = QVBoxLayout(self)
        root.setContentsMargins(10, 8, 10, 8)
        root.setSpacing(4)

        hdr = QHBoxLayout()
        self.title_label = QLabel("權益曲線與水下回撤預覽", self)
        self.title_label.setStyleSheet(f"color: {MIDNIGHT_ANALYST.text_primary}; font-size: 10pt; font-weight: 700; border: none;")
        hdr.addWidget(self.title_label)
        self.stats_label = QLabel("", self)
        self.stats_label.setStyleSheet(f"color: {MIDNIGHT_ANALYST.text_secondary}; font-size: 9pt; border: none;")
        hdr.addWidget(self.stats_label)
        hdr.addStretch(1)
        self.expand_btn = QPushButton("展開完整圖表 →", self)
        self.expand_btn.setObjectName("backtestExpandFullChartsBtn")
        self.expand_btn.clicked.connect(self.expandRequested.emit)
        hdr.addWidget(self.expand_btn)
        root.addLayout(hdr)

        self.canvas = _EquityDrawdownCanvas(self)
        self.canvas.clicked.connect(self.expandRequested.emit)
        root.addWidget(self.canvas)
        self.hide()

    @property
    def point_count(self) -> int:
        return len(self._series.equities)

    @staticmethod
    def _series_fingerprint(equity_series: Any) -> tuple[Any, ...]:
        if equity_series is None:
            return ("none",)
        try:
            n = len(equity_series)
            if n == 0:
                return ("empty", 0)
            first_idx = repr(equity_series.index[0])
            last_idx = repr(equity_series.index[-1])
            first_val = float(equity_series.iloc[0])
            last_val = float(equity_series.iloc[-1])
            return (n, first_idx, last_idx, first_val, last_val)
        except Exception:
            return ("obj", id(equity_series))

    def set_equity_series(self, equity_series: Any) -> None:
        fp = self._series_fingerprint(equity_series)
        if fp == self._last_fingerprint and self._series.equities:
            return
        self._last_fingerprint = fp
        self._series = extract_equity_drawdown_series(equity_series)
        self.canvas.set_series(self._series)
        if len(self._series.equities) < 2:
            self.hide()
            return
        start_eq = self._series.equities[0]
        end_eq = self._series.equities[-1]
        ret_pct = ((end_eq / start_eq) - 1.0) * 100.0 if start_eq > 0 else 0.0
        max_dd = min(0.0, min(self._series.drawdowns_pct))
        self.stats_label.setText(f"區間報酬 {ret_pct:+.2f}%｜最大回撤 {max_dd:.2f}%")
        self.show()


def compute_monthly_return_table(equity_series: Any) -> dict[int, dict[int, Decimal]]:
    """依交易日權益序列計算 {year: {month(1..12): return_pct, 13: annual_return_pct}}。"""
    if equity_series is None:
        return {}
    try:
        items = list(equity_series.dropna().items())
    except Exception:
        return {}
    if len(items) < 2:
        return {}

    month_end: dict[tuple[int, int], Decimal] = {}
    first_eq: Decimal | None = None
    for idx, val in items:
        if not hasattr(idx, "year") or not hasattr(idx, "month"):
            continue
        eq = Decimal(str(val))
        if eq <= 0:
            continue
        if first_eq is None:
            first_eq = eq
        month_end[(int(idx.year), int(idx.month))] = eq

    if not month_end or first_eq is None:
        return {}

    sorted_ym = sorted(month_end.keys())
    result: dict[int, dict[int, Decimal]] = {}
    prev_eq = first_eq
    year_start_eq: dict[int, Decimal] = {}
    year_end_eq: dict[int, Decimal] = {}

    for y, m in sorted_ym:
        cur_eq = month_end[(y, m)]
        if y not in year_start_eq:
            year_start_eq[y] = prev_eq
        if prev_eq > 0:
            ret_pct = ((cur_eq / prev_eq) - Decimal("1")) * Decimal("100")
            result.setdefault(y, {})[m] = ret_pct.quantize(Decimal("0.1"))
        year_end_eq[y] = cur_eq
        prev_eq = cur_eq

    for y, start_v in year_start_eq.items():
        end_v = year_end_eq.get(y)
        if end_v is not None and start_v > 0:
            ann = ((end_v / start_v) - Decimal("1")) * Decimal("100")
            result.setdefault(y, {})[13] = ann.quantize(Decimal("0.1"))
    return result


class _HeatmapCellDelegate(QStyledItemDelegate):
    """直接繪製熱力圖儲存格背景色，避免全域 QSS QTableWidget::item 覆蓋紅綠階梯。"""

    def paint(self, painter: QPainter, option, index) -> None:  # noqa: N802
        bg = index.data(Qt.ItemDataRole.BackgroundRole)
        if isinstance(bg, QColor):
            painter.save()
            painter.fillRect(option.rect, bg)
            painter.restore()
        elif hasattr(bg, "color"):
            painter.save()
            painter.fillRect(option.rect, bg.color())
            painter.restore()
        opt = option
        super().paint(painter, opt, index)


class MonthlyReturnHeatmapWidget(QFrame):
    """年度 × 月份報酬熱力圖（紅正綠負，無交易月份顯示 —）。"""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("backtestMonthlyReturnHeatmap")
        self._years: list[int] = []
        self._last_fingerprint: tuple[Any, ...] | None = None
        self.setStyleSheet(
            f"QFrame#backtestMonthlyReturnHeatmap {{ background: {MIDNIGHT_ANALYST.surface_2}; "
            f"border: 1px solid {MIDNIGHT_ANALYST.border}; border-radius: 6px; }}"
        )
        root = QVBoxLayout(self)
        root.setContentsMargins(10, 6, 10, 6)
        root.setSpacing(2)

        hdr = QHBoxLayout()
        title = QLabel("年度 × 月份報酬熱力圖", self)
        title.setStyleSheet(f"color: {MIDNIGHT_ANALYST.text_primary}; font-size: 10pt; font-weight: 700; border: none;")
        hdr.addWidget(title)
        hdr.addStretch(1)
        note = QLabel("紅：正報酬｜綠：負報酬｜—：無交易月份", self)
        note.setStyleSheet(f"color: {MIDNIGHT_ANALYST.text_muted}; font-size: 8.5pt; border: none;")
        hdr.addWidget(note)
        root.addLayout(hdr)

        cols = ("年份", "1月", "2月", "3月", "4月", "5月", "6月", "7月", "8月", "9月", "10月", "11月", "12月", "年度合計")
        self.table = QTableWidget(0, len(cols), self)
        self.table.setObjectName("backtestMonthlyHeatmapTable")
        self.table.setHorizontalHeaderLabels(cols)
        self.table.verticalHeader().setVisible(False)
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.setSelectionMode(QAbstractItemView.SelectionMode.NoSelection)
        self.table.setStyleSheet(
            f"QTableWidget {{ background: {MIDNIGHT_ANALYST.surface_1}; color: {MIDNIGHT_ANALYST.text_primary}; "
            f"gridline-color: {MIDNIGHT_ANALYST.border}; border: 1px solid {MIDNIGHT_ANALYST.border}; }}"
            f"QTableWidget::item {{ background: transparent; }}"
            f"QHeaderView::section {{ background: {MIDNIGHT_ANALYST.surface_2}; color: {MIDNIGHT_ANALYST.text_secondary}; "
            f"border: 1px solid {MIDNIGHT_ANALYST.border}; padding: 4px; font-weight: 600; }}"
        )
        self._cell_delegate = _HeatmapCellDelegate(self.table)
        self.table.setItemDelegate(self._cell_delegate)
        header = self.table.horizontalHeader()
        for c in range(len(cols)):
            header.setSectionResizeMode(c, QHeaderView.ResizeMode.Stretch)
        root.addWidget(self.table)
        self.hide()

    @property
    def year_count(self) -> int:
        return len(self._years)

    def set_equity_series(self, equity_series: Any) -> None:
        fp = EquityDrawdownPreviewWidget._series_fingerprint(equity_series)
        if fp == self._last_fingerprint and self._years:
            return
        self._last_fingerprint = fp
        table_data = compute_monthly_return_table(equity_series)
        years = sorted(table_data.keys(), reverse=True)
        self._years = years
        if not years:
            self.table.setRowCount(0)
            self.hide()
            return

        was_enabled = self.table.updatesEnabled()
        self.table.setUpdatesEnabled(False)
        try:
            self.table.setRowCount(len(years))
            for r_idx, yr in enumerate(years):
                yr_item = QTableWidgetItem(str(yr))
                yr_item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
                yr_font = yr_item.font()
                yr_font.setBold(True)
                yr_item.setFont(yr_font)
                self.table.setItem(r_idx, 0, yr_item)

                row_map = table_data[yr]
                for m in range(1, 14):
                    val = row_map.get(m)
                    if val is None:
                        cell = QTableWidgetItem("—")
                        cell.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
                        cell.setForeground(QColor(MIDNIGHT_ANALYST.text_muted))
                    elif abs(val) < Decimal("0.05"):
                        cell = QTableWidgetItem("0.0%")
                        cell.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
                        cell.setBackground(QColor(MIDNIGHT_ANALYST.surface_2))
                        cell.setForeground(QColor(MIDNIGHT_ANALYST.text_secondary))
                    else:
                        cell = QTableWidgetItem(f"{val:+.1f}%")
                        cell.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
                        mag = min(1.0, abs(float(val)) / (25.0 if m == 13 else 12.0))
                        alpha = int(45 + mag * 155)
                        bg = QColor(MIDNIGHT_ANALYST.market_up if val >= 0 else MIDNIGHT_ANALYST.market_down)
                        bg.setAlpha(alpha)
                        cell.setBackground(bg)
                        cell.setForeground(QColor("#ffffff"))
                        if m == 13:
                            f = cell.font()
                            f.setBold(True)
                            cell.setFont(f)
                    self.table.setItem(r_idx, m, cell)
        finally:
            self.table.setUpdatesEnabled(was_enabled)

        self.table.resizeRowsToContents()
        hdr_h = self.table.horizontalHeader().height() or 28
        rows_h = sum(self.table.rowHeight(r) for r in range(self.table.rowCount()))
        self.table.setFixedHeight(min(420, max(80, hdr_h + rows_h + 8)))
        self.show()
