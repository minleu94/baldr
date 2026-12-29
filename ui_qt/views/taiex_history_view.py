"""TAIEX 歷史原值檢視頁。"""

from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal, ROUND_HALF_UP
from typing import Callable, Sequence
from zoneinfo import ZoneInfo

from PySide6.QtCore import QPointF, Qt, Signal
from PySide6.QtGui import QColor, QPainter, QPainterPath, QPen, QPixmap
from PySide6.QtWidgets import (
    QBoxLayout,
    QComboBox,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QSizePolicy,
    QToolTip,
    QVBoxLayout,
    QWidget,
)

from app_module.taiex_history_presentation import (
    TaiexHistoryBarDTO,
    TaiexHistoryDTO,
)
from ui_qt.theme import MIDNIGHT_ANALYST
from ui_qt.workers.task_worker import TaskWorker


MAX_VISIBLE_BARS = 120
MA_WARMUP_BARS = 60
MAX_FETCH_BARS = MAX_VISIBLE_BARS + MA_WARMUP_BARS
SOURCE_ID = "sqlite.market_indices:TAIEX"
TAIPEI_TIMEZONE = ZoneInfo("Asia/Taipei")
SESSION_WINDOWS = (20, 60, 120)
QUALITY_LABELS = {
    "complete": "完整",
    "partial": "部分",
    "missing": "缺件",
    "unavailable": "來源不可用",
}
EMPTY_CHART_HINT = "尚未載入 TAIEX 歷史資料。"
LOADING_CHART_HINT = "歷史指數載入中…"
ERROR_CHART_HINT = "歷史指數載入失敗；請重新整理或檢查來源。"
CANCELLED_CHART_HINT = "歷史指數讀取已取消；可重新整理。"
UNAVAILABLE_CHART_HINT = "歷史指數來源不可用；請檢查來源狀態後重新整理。"
NO_CLOSE_CHART_HINT = "沒有可繪製的收盤值；缺值保留未知。"
LOADED_CHART_HINT = "將游標移至資料點查看日期、SQLite 現存指數值與成交量；鍵盤方向鍵可選取日期。"


def _decimal_text(value: Decimal | None) -> str:
    return "未提供" if value is None else format(value, "f")


def format_chart_price(value: Decimal | None, *, grouped: bool = False) -> str:
    """圖表顯示保留兩位小數，原始行情及均線精度維持不變。"""
    if value is None:
        return "—"
    return format(value.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP),
                  ",.2f" if grouped else ".2f")


def _bar_direction_color(bar: TaiexHistoryBarDTO) -> str:
    """只對完整 OHLC 觀測值按 close/open 選擇市場方向色。"""

    if not _has_ohlc(bar):
        return MIDNIGHT_ANALYST.accent
    open_value, close_value = bar.open, bar.close
    if open_value is None or close_value is None:
        return MIDNIGHT_ANALYST.accent
    if close_value > open_value:
        return MIDNIGHT_ANALYST.market_up
    if close_value < open_value:
        return MIDNIGHT_ANALYST.market_down
    return MIDNIGHT_ANALYST.market_flat


def _bounded_warning_text(lines: Sequence[str], *, limit: int = 480) -> str:
    """只在次要警示區顯示有限原始診斷，不把任意例外放入狀態首行。"""

    first_lines = []
    for line in lines[:3]:
        parts = str(line).splitlines()
        first_lines.append((parts[0] if parts else "未提供技術細節")[:160])
    detail = "；".join(first_lines)
    return detail[:limit]


def _read_history(
    reader: Callable[..., TaiexHistoryDTO], as_of_date: date
) -> tuple[TaiexHistoryDTO, tuple[Decimal | None, ...], tuple[Decimal | None, ...]]:
    """在 worker 中呼叫注入的唯讀 reader（多讀 60 筆供 MA60 暖機計算）並於背景預先計算 MA20/MA60。"""

    dto = reader(as_of_date, max_sessions=MAX_FETCH_BARS)
    all_bars = tuple(dto.bars)
    ma20 = _compute_moving_average_series(all_bars, 20)
    ma60 = _compute_moving_average_series(all_bars, 60)
    return dto, ma20, ma60


def _compute_moving_average_series(
    bars: Sequence[TaiexHistoryBarDTO], window: int
) -> tuple[Decimal | None, ...]:
    """依收盤價序列計算移動平均（使用 Decimal，資料不足時回傳 None）。"""
    if window <= 0 or not bars:
        return ()
    result: list[Decimal | None] = []
    for idx in range(len(bars)):
        if idx + 1 < window:
            result.append(None)
            continue
        window_closes = [bars[j].close for j in range(idx - window + 1, idx + 1)]
        if any(c is None for c in window_closes):
            result.append(None)
            continue
        total = sum((c for c in window_closes if c is not None), Decimal("0"))
        result.append(total / Decimal(window))
    return tuple(result)


class TaiexHistoryChart(QWidget):
    """以原始日值繪製收盤線或完整 OHLC 蠟燭圖。"""

    dateSelected = Signal(str)
    barHovered = Signal(int)
    visible_limit = MAX_VISIBLE_BARS

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._bars: tuple[TaiexHistoryBarDTO, ...] = ()
        self._ma20: tuple[Decimal | None, ...] = ()
        self._ma60: tuple[Decimal | None, ...] = ()
        self._selected_index: int | None = None
        self._hover_index: int | None = None
        self._mode = "empty"
        self._empty_state_message = EMPTY_CHART_HINT
        self._static_pixmap: QPixmap | None = None
        self._static_cache_key: tuple[object, ...] | None = None
        self._cache_generation = 0
        self.setMinimumHeight(300)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        self.setMouseTracking(True)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setAccessibleName("TAIEX 歷史走勢圖")
        self.setAccessibleDescription(EMPTY_CHART_HINT)
        self.setToolTip(EMPTY_CHART_HINT)

    @property
    def bars(self) -> tuple[TaiexHistoryBarDTO, ...]:
        return self._bars

    def bar_values(self, index: int) -> tuple[TaiexHistoryBarDTO, Decimal | None, Decimal | None] | None:
        """依可視資料列取得同一交易日的行情及兩條均線。負索引回到最新交易日。"""
        if not self._bars:
            return None
        if index < 0:
            index = len(self._bars) - 1
        if index >= len(self._bars):
            return None
        ma20 = self._ma20[index] if index < len(self._ma20) else None
        ma60 = self._ma60[index] if index < len(self._ma60) else None
        return self._bars[index], ma20, ma60

    @property
    def selected_date(self) -> str | None:
        if self._selected_index is None:
            return None
        return self._bars[self._selected_index].trade_date.isoformat()

    @property
    def render_mode(self) -> str:
        return self._mode

    @property
    def empty_state_message(self) -> str:
        return self._empty_state_message

    def _invalidate_static_cache(self) -> None:
        self._cache_generation += 1
        self._static_pixmap = None
        self._static_cache_key = None

    def clear_render_cache(self) -> None:
        self._invalidate_static_cache()

    def _cache_version_key(self) -> tuple[object, ...]:
        first_b = self._bars[0] if self._bars else None
        last_b = self._bars[-1] if self._bars else None
        return (
            self._cache_generation,
            self._mode,
            len(self._bars),
            first_b.trade_date if first_b is not None else None,
            last_b.trade_date if last_b is not None else None,
            last_b.close if last_b is not None else None,
            len(self._ma20),
            len(self._ma60),
        )

    def resizeEvent(self, event) -> None:  # noqa: N802 - Qt override
        self._invalidate_static_cache()
        super().resizeEvent(event)

    def closeEvent(self, event) -> None:  # noqa: N802 - Qt override
        self.clear_render_cache()
        super().closeEvent(event)

    def set_empty_state(self, message: str) -> None:
        QToolTip.hideText()
        self._bars = ()
        self._ma20 = ()
        self._ma60 = ()
        self._selected_index = None
        self._hover_index = None
        self._mode = "empty"
        self._empty_state_message = message
        self._invalidate_static_cache()
        self.setToolTip(message)
        self.setAccessibleDescription(message)
        self.update()

    def clear(self, message: str = EMPTY_CHART_HINT) -> None:
        self.set_empty_state(message)

    def set_bars(
        self,
        bars: Sequence[TaiexHistoryBarDTO],
        *,
        ma20: Sequence[Decimal | None] = (),
        ma60: Sequence[Decimal | None] = (),
        preserve_selected_date: str | None = None,
    ) -> None:
        QToolTip.hideText()
        visible = tuple(bars[-self.visible_limit:])
        self._bars = visible
        self._ma20 = tuple(ma20[-len(visible):]) if visible and ma20 else ()
        self._ma60 = tuple(ma60[-len(visible):]) if visible and ma60 else ()
        self._selected_index = None
        if preserve_selected_date:
            for idx, b in enumerate(visible):
                if b.trade_date.isoformat() == preserve_selected_date:
                    self._selected_index = idx
                    break
        self._hover_index = None
        self._invalidate_static_cache()
        self._mode = "ohlc" if visible and all(_has_ohlc(bar) for bar in visible) else "close"
        if not any(bar.close is not None for bar in visible):
            self._mode = "empty"
            self._empty_state_message = NO_CLOSE_CHART_HINT
            self.setToolTip(NO_CLOSE_CHART_HINT)
            self.setAccessibleDescription(
                NO_CLOSE_CHART_HINT + ("；可用方向鍵查看原始日值。" if visible else "")
            )
            self.update()
            return
        self._empty_state_message = ""
        self.setToolTip("")
        self.setAccessibleDescription(LOADED_CHART_HINT)
        self.update()

    def _plot_rect(self):
        volume_complete = bool(self._bars) and all(bar.volume is not None for bar in self._bars)
        left, top, right = 66.0, 18.0, max(70.0, float(self.width()) - 18.0)
        bottom = max(top + 40.0, float(self.height()) - (88.0 if volume_complete else 46.0))
        return left, top, right, bottom, volume_complete

    def _index_at_x(self, x: float) -> int | None:
        if not self._bars:
            return None
        left, _top, right, _bottom, _volume = self._plot_rect()
        if x < left or x > right:
            return None
        span = max(1.0, right - left)
        index = round((x - left) / span * max(0, len(self._bars) - 1))
        return max(0, min(len(self._bars) - 1, index))

    def _select_index(self, index: int) -> None:
        if not self._bars:
            return
        self._selected_index = max(0, min(len(self._bars) - 1, index))
        bar = self._bars[self._selected_index]
        self.setToolTip(_bar_tooltip(bar))
        self.setAccessibleDescription(_bar_tooltip(bar))
        self.dateSelected.emit(bar.trade_date.isoformat())
        self.update()

    def mouseMoveEvent(self, event) -> None:  # noqa: N802 - Qt override
        point = event.position().toPoint()
        index = self._index_at_x(float(point.x()))
        if index != self._hover_index:
            self._hover_index = index
            self.barHovered.emit(index if index is not None else -1)
        self.update()
        super().mouseMoveEvent(event)

    def leaveEvent(self, event) -> None:  # noqa: N802 - Qt override
        if self._hover_index is not None:
            self._hover_index = None
            self.barHovered.emit(-1)
        self.update()
        super().leaveEvent(event)

    def mousePressEvent(self, event) -> None:  # noqa: N802 - Qt override
        if event.button() == Qt.MouseButton.LeftButton:
            index = self._index_at_x(float(event.position().x()))
            if index is not None:
                self._select_index(index)
                event.accept()
                return
        super().mousePressEvent(event)

    def keyPressEvent(self, event) -> None:  # noqa: N802 - Qt override
        key = event.key()
        if self._bars and key in (Qt.Key.Key_Left, Qt.Key.Key_Right, Qt.Key.Key_Home, Qt.Key.Key_End):
            current = self._selected_index if self._selected_index is not None else len(self._bars) - 1
            target = 0 if key == Qt.Key.Key_Home else len(self._bars) - 1 if key == Qt.Key.Key_End else current - 1 if key == Qt.Key.Key_Left else current + 1
            self._select_index(target)
            event.accept()
            return
        if key == Qt.Key.Key_Escape:
            self._selected_index = None
            hint = LOADED_CHART_HINT if self._mode != "empty" else self._empty_state_message
            self.setToolTip(hint)
            self.setAccessibleDescription(
                hint + ("；可用方向鍵查看原始日值。" if self._mode == "empty" and self._bars else "")
            )
            self.dateSelected.emit("")
            self.update()
            event.accept()
            return
        super().keyPressEvent(event)

    def paintEvent(self, _event) -> None:  # noqa: N802 - Qt override
        if self._mode == "empty":
            painter = QPainter(self)
            try:
                painter.setRenderHint(QPainter.RenderHint.Antialiasing)
                painter.fillRect(self.rect(), QColor(MIDNIGHT_ANALYST.surface_1))
                painter.setPen(QColor(MIDNIGHT_ANALYST.text_muted))
                painter.drawText(self.rect(), Qt.AlignmentFlag.AlignCenter, self._empty_state_message)
            finally:
                if painter.isActive():
                    painter.end()
            return

        w = max(1, self.width())
        h = max(1, self.height())
        dpr = max(1.0, float(self.devicePixelRatioF() or 1.0))
        cache_key = (self._cache_version_key(), w, h, dpr)
        if self._static_pixmap is None or self._static_cache_key != cache_key:
            pm = QPixmap(max(1, round(w * dpr)), max(1, round(h * dpr)))
            pm.setDevicePixelRatio(dpr)
            sp = QPainter(pm)
            try:
                sp.setRenderHint(QPainter.RenderHint.Antialiasing)
                self._paint_static_layer(sp)
            finally:
                if sp.isActive():
                    sp.end()
            self._static_pixmap = pm
            self._static_cache_key = cache_key

        painter = QPainter(self)
        try:
            painter.setRenderHint(QPainter.RenderHint.Antialiasing)
            painter.drawPixmap(0, 0, self._static_pixmap)
            self._paint_hover_overlay(painter)
        finally:
            if painter.isActive():
                painter.end()

    def _value_range(self) -> tuple[float, float, float]:
        values = [bar.close for bar in self._bars if bar.close is not None]
        if self._mode == "ohlc":
            values.extend(value for bar in self._bars for value in (bar.high, bar.low) if value is not None)
        values.extend(v for v in self._ma20 if v is not None)
        values.extend(v for v in self._ma60 if v is not None)
        low_value, high_value = min(values), max(values)
        numeric_low, numeric_high = float(low_value), float(high_value)
        span = numeric_high - numeric_low
        if span == 0:
            span = 1.0
        return numeric_low, numeric_high, span

    def _paint_static_layer(self, painter: QPainter) -> None:
        painter.fillRect(self.rect(), QColor(MIDNIGHT_ANALYST.surface_1))
        left, top, right, bottom, volume_complete = self._plot_rect()
        values = [bar.close for bar in self._bars if bar.close is not None]
        if self._mode == "ohlc":
            values.extend(value for bar in self._bars for value in (bar.high, bar.low) if value is not None)
        values.extend(v for v in self._ma20 if v is not None)
        values.extend(v for v in self._ma60 if v is not None)
        low_value, high_value = min(values), max(values)
        numeric_low, _numeric_high, span = self._value_range()
        y = lambda value: bottom - (float(value) - numeric_low) / span * (bottom - top)

        grid_pen = QPen(QColor(MIDNIGHT_ANALYST.border_subtle))
        grid_pen.setWidth(1)
        painter.setPen(grid_pen)
        for step in range(4):
            grid_y = top + (bottom - top) * step / 3
            painter.drawLine(QPointF(left, grid_y), QPointF(right, grid_y))
        painter.setPen(QColor(MIDNIGHT_ANALYST.text_muted))
        painter.drawText(4, int(top + 5), format_chart_price(high_value))
        painter.drawText(4, int(bottom), format_chart_price(low_value))

        usable = max(1.0, right - left)
        count = len(self._bars)
        x_for = lambda index: left + (usable * index / max(1, count - 1))
        accent = QColor(MIDNIGHT_ANALYST.accent)
        series_pen = QPen(accent, 1.8)
        painter.setPen(series_pen)
        if self._mode == "ohlc":
            spacing = usable / max(1, count - 1) if count > 1 else usable
            candle_width = max(2.0, min(9.0, spacing * 0.56))
            for index, bar in enumerate(self._bars):
                x = x_for(index)
                high_y, low_y, open_y, close_y = (y(bar.high), y(bar.low), y(bar.open), y(bar.close))
                direction = QColor(_bar_direction_color(bar))
                painter.setPen(QPen(direction, 1.4))
                painter.setBrush(direction)
                painter.drawLine(QPointF(x, high_y), QPointF(x, low_y))
                body_top, body_bottom = min(open_y, close_y), max(open_y, close_y)
                painter.drawRect(int(x - candle_width / 2), int(body_top), int(candle_width), max(1, int(body_bottom - body_top)))
        else:
            path = QPainterPath()
            started = False
            for index, bar in enumerate(self._bars):
                if bar.close is None:
                    started = False
                    continue
                point = QPointF(x_for(index), y(bar.close))
                if started:
                    path.lineTo(point)
                else:
                    path.moveTo(point)
                    started = True
            painter.drawPath(path)

        for ma_series, ma_color in ((self._ma20, "#f59e0b"), (self._ma60, "#a855f7")):
            if not ma_series:
                continue
            ma_path = QPainterPath()
            ma_started = False
            for index in range(min(count, len(ma_series))):
                ma_val = ma_series[index]
                if ma_val is None:
                    ma_started = False
                    continue
                pt = QPointF(x_for(index), y(ma_val))
                if ma_started:
                    ma_path.lineTo(pt)
                else:
                    ma_path.moveTo(pt)
                    ma_started = True
            if ma_started:
                painter.setPen(QPen(QColor(ma_color), 1.6))
                painter.setBrush(Qt.BrushStyle.NoBrush)
                painter.drawPath(ma_path)

        if volume_complete:
            volume_top = bottom + 23.0
            volume_bottom = float(self.height()) - 24.0
            max_volume = max((bar.volume or 0 for bar in self._bars), default=0)
            baseline_pen = QPen(QColor(MIDNIGHT_ANALYST.border_subtle))
            painter.setPen(baseline_pen)
            painter.drawLine(QPointF(left, volume_top), QPointF(right, volume_top))
            painter.setPen(QColor(MIDNIGHT_ANALYST.text_muted))
            painter.drawText(int(left), int(volume_top - 5), "成交量（原欄位單位未核）")
            slot = usable / max(1, count)
            if max_volume > 0:
                for index, bar in enumerate(self._bars):
                    volume_y = volume_bottom - (bar.volume or 0) / max_volume * (volume_bottom - volume_top)
                    x = x_for(index)
                    painter.setPen(QPen(QColor(_bar_direction_color(bar)), max(1.0, min(5.0, slot * 0.7))))
                    painter.drawLine(QPointF(x, volume_bottom), QPointF(x, volume_y))

        painter.setPen(QColor(MIDNIGHT_ANALYST.text_secondary))
        painter.drawText(int(left), self.height() - 4, self._bars[0].trade_date.isoformat())
        last_date = self._bars[-1].trade_date.isoformat()
        painter.drawText(int(right - 90), self.height() - 4, last_date)

    def _paint_hover_overlay(self, painter: QPainter) -> None:
        if not self._bars:
            return
        left, top, right, bottom, _volume_complete = self._plot_rect()
        numeric_low, _numeric_high, span = self._value_range()
        y = lambda value: bottom - (float(value) - numeric_low) / span * (bottom - top)
        usable = max(1.0, right - left)
        count = len(self._bars)
        x_for = lambda index: left + (usable * index / max(1, count - 1))
        for index in {self._hover_index, self._selected_index} - {None}:
            if not (0 <= index < count):
                continue
            bar = self._bars[index]
            value = bar.close
            if value is None:
                continue
            x, point_y = x_for(index), y(value)
            painter.setPen(QPen(QColor(MIDNIGHT_ANALYST.warning), 1.2))
            painter.drawLine(QPointF(x, top), QPointF(x, bottom))
            painter.drawEllipse(QPointF(x, point_y), 4.0, 4.0)


class TaiexHistoryView(QWidget):
    """注入唯讀 reader，首次進入時背景載入有限 TAIEX 歷史原值。"""

    effectiveDateChanged = Signal(str)

    def __init__(
        self,
        reader: Callable[..., TaiexHistoryDTO],
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.reader = reader
        self._active_request_id = 0
        self._workers: list[TaskWorker] = []
        self._loaded = False
        self._current_result: TaiexHistoryDTO | None = None
        self._selected_session_count = MAX_VISIBLE_BARS
        self._visible_ma20: tuple[Decimal | None, ...] = ()
        self._visible_ma60: tuple[Decimal | None, ...] = ()
        self._cached_full_ma: tuple[int, tuple[Decimal | None, ...], tuple[Decimal | None, ...]] | None = None
        self._setup_ui()

    def _setup_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(12, 8, 12, 8)
        root.setSpacing(6)

        # 精簡頂部工具列：標題 + 走勢範圍 + 重新整理（讓下方 K 線圖有更大垂直空間）
        top_bar = QHBoxLayout()
        top_bar.setSpacing(10)
        heading = QLabel("台股加權指數（TAIEX）走勢")
        heading.setObjectName("TaiexHistoryTitle")
        heading.setStyleSheet(f"font-size: 15pt; font-weight: 600; color: {MIDNIGHT_ANALYST.text_primary};")
        top_bar.addWidget(heading)
        top_bar.addStretch(1)

        range_caption = QLabel("走勢範圍：")
        range_caption.setStyleSheet(f"color: {MIDNIGHT_ANALYST.text_secondary};")
        top_bar.addWidget(range_caption)
        self.period_selector = QComboBox()
        self.period_selector.setObjectName("TaiexHistoryPeriod")
        self.period_selector.setAccessibleName("TAIEX 最近資料日範圍")
        for session_count in SESSION_WINDOWS:
            self.period_selector.addItem(f"最近 {session_count} 個資料日", session_count)
        self.period_selector.setCurrentIndex(self.period_selector.findData(MAX_VISIBLE_BARS))
        self.period_selector.currentIndexChanged.connect(self._on_period_changed)
        top_bar.addWidget(self.period_selector)

        self.refresh_button = QPushButton("重新整理")
        self.refresh_button.setObjectName("TaiexHistoryRefresh")
        self.refresh_button.clicked.connect(self.refresh)
        top_bar.addWidget(self.refresh_button)
        root.addLayout(top_bar)

        # 保留 status_label / selection_label 供狀態與無障礙追蹤，不在畫面多佔文字行
        self.status_label = QLabel("尚未載入；首次開啟時讀取最近可用資料。")
        self.status_label.setObjectName("TaiexHistoryStatus")
        self.status_label.setVisible(False)
        root.addWidget(self.status_label)

        self.selection_label = QLabel("選取日期：尚未選取")
        self.selection_label.setObjectName("TaiexHistorySelection")
        self.selection_label.setVisible(False)
        root.addWidget(self.selection_label)

        # 加權指數摘要卡片列（即時對應滑鼠 hover / 選取 / 最新 K 棒：指數、單日變動、開高低收、成交量）
        self.hero_strip = QFrame(self)
        self.hero_strip.setObjectName("taiexHistoryHeroStrip")
        self.hero_strip.setStyleSheet(
            f"QFrame#taiexHistoryHeroStrip {{"
            f" background-color: {MIDNIGHT_ANALYST.surface_2};"
            f" border: 1px solid {MIDNIGHT_ANALYST.border};"
            f" border-radius: {MIDNIGHT_ANALYST.radius_panel}px;"
            "}"
        )
        hero_grid = QGridLayout(self.hero_strip)
        hero_grid.setContentsMargins(10, 6, 10, 6)
        hero_grid.setHorizontalSpacing(10)
        hero_grid.setVerticalSpacing(3)
        self._hero_grid = hero_grid
        self._hero_columns = 6
        self._hero_items: list[tuple[QLabel, QLabel, int]] = []
        self._hero_values: dict[str, QLabel] = {}
        for idx, (hkey, htitle, init_val, stretch) in enumerate((
            ("close", "指數（日期）", "尚未載入", 1),
            ("change", "單日變動（較前筆）", "—", 1),
            ("ohlc", "開／高／低／收", "—", 2),
            ("ma20", "MA20（月線）", "—", 1),
            ("ma60", "MA60（季線）", "—", 1),
            ("volume", "成交量", "—", 1),
        )):
            ht = QLabel(htitle, self.hero_strip)
            ht.setStyleSheet(f"font-size: 10px; font-weight: bold; color: {MIDNIGHT_ANALYST.text_muted};")
            hv = QLabel(init_val, self.hero_strip)
            hv.setObjectName(f"taiexHeroValue_{hkey}")
            hv.setWordWrap(True)
            if hkey == "ohlc":
                hv.setTextFormat(Qt.TextFormat.RichText)
                hv.setStyleSheet(f"font-size: 11px; font-weight: 600; color: {MIDNIGHT_ANALYST.text_primary};")
            else:
                hv.setStyleSheet(f"font-size: 13px; font-weight: bold; color: {MIDNIGHT_ANALYST.text_primary};")
            hero_grid.addWidget(ht, 0, idx)
            hero_grid.addWidget(hv, 1, idx)
            hero_grid.setColumnStretch(idx, stretch)
            self._hero_items.append((ht, hv, stretch))
            self._hero_values[hkey] = hv
        root.addWidget(self.hero_strip)

        self.chart = TaiexHistoryChart(self)
        self.chart.dateSelected.connect(self._on_date_selected)
        self.chart.barHovered.connect(self._on_bar_hovered)
        root.addWidget(self.chart, 1)

        self.metadata_label = QLabel(
            f"來源：{SOURCE_ID}；可得時間：未知；歷史 PIT：未建立；成交量單位：原欄位單位未核"
        )
        self.metadata_label.setObjectName("TaiexHistoryMetadata")
        self.metadata_label.setWordWrap(True)
        self.metadata_label.setStyleSheet(f"font-size: 11px; color: {MIDNIGHT_ANALYST.text_muted};")
        root.addWidget(self.metadata_label)

        self.warning_label = QLabel("")
        self.warning_label.setObjectName("TaiexHistoryWarnings")
        self.warning_label.setWordWrap(True)
        self.warning_label.setStyleSheet(f"color: {MIDNIGHT_ANALYST.warning};")
        self.warning_label.setVisible(False)
        root.addWidget(self.warning_label)

    def resizeEvent(self, event) -> None:  # noqa: N802 - Qt override
        super().resizeEvent(event)
        cols = 6 if event.size().width() >= 760 else 3
        if cols != getattr(self, "_hero_columns", 6) and hasattr(self, "_hero_grid"):
            self._hero_columns = cols
            grid = self._hero_grid
            for ht, hv, _stretch in self._hero_items:
                grid.removeWidget(ht)
                grid.removeWidget(hv)
            for c in range(6):
                grid.setColumnStretch(c, 0)
            for idx, (ht, hv, stretch) in enumerate(self._hero_items):
                r_base = (idx // cols) * 2
                c = idx % cols
                grid.addWidget(ht, r_base, c)
                grid.addWidget(hv, r_base + 1, c)
                grid.setColumnStretch(c, max(grid.columnStretch(c), stretch))

    def load_data_if_needed(self) -> None:
        if not self._loaded and not self._workers:
            self.refresh()

    def refresh(self) -> None:
        self._active_request_id += 1
        request_id = self._active_request_id
        self._loaded = False
        self._current_result = None
        self.effectiveDateChanged.emit("")
        self.chart.set_empty_state(LOADING_CHART_HINT)
        self.selection_label.setText("選取日期：尚未選取")
        self.warning_label.clear()
        self.warning_label.setVisible(False)
        self.metadata_label.setText(
            f"來源：{SOURCE_ID}；可得時間：未知；歷史 PIT：未建立；成交量單位：原欄位單位未核"
        )
        self._reset_hero_strip("歷史指數載入中…")
        self.status_label.setText("歷史指數載入中…")
        self.status_label.setToolTip("")
        self.status_label.setAccessibleDescription("歷史指數資料載入中。")
        self.refresh_button.setEnabled(False)
        try:
            as_of_date = datetime.now(TAIPEI_TIMEZONE).date()
        except Exception as exc:  # noqa: BLE001 - 顯示明確失敗狀態
            self._on_history_error(str(exc), request_id)
            return
        worker = TaskWorker(_read_history, self.reader, as_of_date)
        worker.finished.connect(lambda result, rid=request_id: self._on_history_loaded(result, rid))
        worker.error.connect(lambda message, rid=request_id: self._on_history_error(message, rid))
        worker.cancelled.connect(lambda rid=request_id: self._on_history_cancelled(rid))
        worker.native_thread_finished.connect(lambda item=worker: self._release_worker(item))
        self._workers.append(worker)
        worker.start()

    def _on_history_loaded(self, result: object, request_id: int) -> None:
        if request_id != self._active_request_id:
            return
        if isinstance(result, tuple) and len(result) == 3 and isinstance(result[0], TaiexHistoryDTO):
            dto, full_ma20, full_ma60 = result
            self._cached_full_ma = (id(dto), full_ma20, full_ma60)
        else:
            dto = result  # type: ignore[assignment]
            self._cached_full_ma = None
        self._loaded = True
        self.refresh_button.setEnabled(True)
        self._current_result = dto
        self._render_current_period()
        self.effectiveDateChanged.emit(dto.effective_date.isoformat() if dto.effective_date else "")

    def _on_period_changed(self, _index: int) -> None:
        value = self.period_selector.currentData()
        if type(value) is not int or value not in SESSION_WINDOWS:
            return
        self._selected_session_count = value
        self.chart.clear(self.chart.empty_state_message)
        self.selection_label.setText("選取日期：尚未選取")
        if self._current_result is not None:
            self._render_current_period()

    def _render_current_period(self) -> None:
        result = self._current_result
        if result is None:
            return
        requested_count = self._selected_session_count
        all_bars = tuple(result.bars)
        cached = self._cached_full_ma
        if cached is not None and cached[0] == id(result):
            full_ma20, full_ma60 = cached[1], cached[2]
        else:
            full_ma20 = _compute_moving_average_series(all_bars, 20)
            full_ma60 = _compute_moving_average_series(all_bars, 60)
            self._cached_full_ma = (id(result), full_ma20, full_ma60)
        bars = tuple(all_bars[-requested_count:])
        self._visible_ma20 = tuple(full_ma20[-len(bars):]) if bars else ()
        self._visible_ma60 = tuple(full_ma60[-len(bars):]) if bars else ()
        self.chart.set_bars(bars, ma20=self._visible_ma20, ma60=self._visible_ma60)
        effective = result.effective_date.isoformat() if result.effective_date else "未知"
        quality_code = result.quality
        quality_label = QUALITY_LABELS.get(quality_code.casefold(), "狀態未知")
        self.metadata_label.setText(
            f"來源：{result.source_id}；SQLite 觀測截至：{effective}；"
            f"資料品質：{quality_label}；顯示 {len(bars)}/{requested_count} 筆；"
            "可得時間：未知；歷史 PIT：未建立；成交量單位：原欄位單位未核"
        )
        warning_text = _bounded_warning_text(result.warnings)
        self.warning_label.setText(warning_text)
        self.warning_label.setVisible(bool(warning_text))
        quality_detail = f"資料品質：{quality_label}；讀取狀態原碼：{quality_code}"
        self.status_label.setToolTip(quality_detail)
        self.status_label.setAccessibleDescription(quality_detail)
        count_detail = f"最近 {requested_count} 個資料日；實際顯示 {len(bars)} 筆"
        if result.quality.casefold() == "unavailable":
            self.chart.set_empty_state(UNAVAILABLE_CHART_HINT)
            self._reset_hero_strip("來源不可用")
            self.status_label.setText(f"來源不可用；{count_detail}。請檢查來源狀態後重新整理。")
        elif not bars or not any(bar.close is not None for bar in bars):
            self.status_label.setText(f"{quality_label}；{count_detail}；沒有可顯示的收盤值，缺值保留未知。")
            self._reset_hero_strip("無收盤資料")
        else:
            self.status_label.setText(f"{quality_label}；{count_detail}；顯示 SQLite 現存觀測值。")
            self._update_hero_strip(bars)

    def _reset_hero_strip(self, close_text: str) -> None:
        if not hasattr(self, "_hero_values"):
            return
        self._hero_values["close"].setText(close_text)
        self._hero_values["change"].setText("—")
        self._hero_values["change"].setStyleSheet(
            f"font-size: 13px; font-weight: bold; color: {MIDNIGHT_ANALYST.text_primary};"
        )
        self._hero_values["ohlc"].setText("—")
        if "ma20" in self._hero_values:
            self._hero_values["ma20"].setText("—")
        if "ma60" in self._hero_values:
            self._hero_values["ma60"].setText("—")
        self._hero_values["volume"].setText("—")

    def _update_hero_strip(
        self,
        bars: tuple[TaiexHistoryBarDTO, ...],
        selected_date: str = "",
        target_index: int | None = None,
    ) -> None:
        if not hasattr(self, "_hero_values") or not bars:
            return
        if target_index is not None and 0 <= target_index < len(bars):
            target_idx = target_index
        else:
            target_idx = len(bars) - 1
            if selected_date:
                for idx, bar in enumerate(bars):
                    if bar.trade_date.isoformat() == selected_date:
                        target_idx = idx
                        break
        bar = bars[target_idx]
        prev = bars[target_idx - 1] if target_idx > 0 else None
        close_str = _decimal_text(bar.close) if bar.close is not None else "未知"
        self._hero_values["close"].setText(f"{close_str} ({bar.trade_date.isoformat()})")

        if bar.close is not None and prev is not None and prev.close is not None and prev.close != 0:
            delta = bar.close - prev.close
            pct = (delta / prev.close) * Decimal("100")
            if delta > 0:
                arrow, color = "▲ ", MIDNIGHT_ANALYST.market_up
            elif delta < 0:
                arrow, color = "▼ ", MIDNIGHT_ANALYST.market_down
            else:
                arrow, color = "", MIDNIGHT_ANALYST.market_flat
            self._hero_values["change"].setText(f"{arrow}{delta:+,.2f} ({pct:+.2f}%)")
            self._hero_values["change"].setStyleSheet(
                f"font-size: 13px; font-weight: bold; color: {color};"
            )
        else:
            self._hero_values["change"].setText("未提供前筆（不推算）")
            self._hero_values["change"].setStyleSheet(
                f"font-size: 13px; font-weight: bold; color: {MIDNIGHT_ANALYST.text_muted};"
            )

        ref_close = prev.close if prev is not None and prev.close is not None else bar.open
        open_color = MIDNIGHT_ANALYST.text_primary
        if bar.open is not None and prev is not None and prev.close is not None:
            if bar.open > prev.close:
                open_color = MIDNIGHT_ANALYST.market_up
            elif bar.open < prev.close:
                open_color = MIDNIGHT_ANALYST.market_down
        high_color = MIDNIGHT_ANALYST.text_primary
        if bar.high is not None and ref_close is not None:
            if bar.high > ref_close:
                high_color = MIDNIGHT_ANALYST.market_up
            elif bar.high < ref_close:
                high_color = MIDNIGHT_ANALYST.market_down
        low_color = MIDNIGHT_ANALYST.text_primary
        if bar.low is not None and ref_close is not None:
            if bar.low < ref_close:
                low_color = MIDNIGHT_ANALYST.market_down
            elif bar.low > ref_close:
                low_color = MIDNIGHT_ANALYST.market_up
        close_color = MIDNIGHT_ANALYST.text_primary
        if bar.close is not None and ref_close is not None:
            if bar.close > ref_close:
                close_color = MIDNIGHT_ANALYST.market_up
            elif bar.close < ref_close:
                close_color = MIDNIGHT_ANALYST.market_down
            else:
                close_color = MIDNIGHT_ANALYST.market_flat

        self._hero_values["ohlc"].setText(
            f"<span style='color:{MIDNIGHT_ANALYST.text_muted};'>開</span> "
            f"<span style='color:{open_color};'>{_decimal_text(bar.open)}</span>"
            f"&nbsp;&nbsp;"
            f"<span style='color:{MIDNIGHT_ANALYST.text_muted};'>高</span> "
            f"<span style='color:{high_color};'>{_decimal_text(bar.high)}</span>"
            f"&nbsp;&nbsp;"
            f"<span style='color:{MIDNIGHT_ANALYST.text_muted};'>低</span> "
            f"<span style='color:{low_color};'>{_decimal_text(bar.low)}</span>"
            f"&nbsp;&nbsp;"
            f"<span style='color:{MIDNIGHT_ANALYST.text_muted};'>收</span> "
            f"<span style='color:{close_color};'>{close_str}</span>"
        )
        volume_text = "未提供" if bar.volume is None else f"{bar.volume:,}"
        self._hero_values["volume"].setText(volume_text)
        for ma_key, ma_series, line_color in (
            ("ma20", getattr(self, "_visible_ma20", ()), "#f59e0b"),
            ("ma60", getattr(self, "_visible_ma60", ()), "#a855f7"),
        ):
            lbl = self._hero_values.get(ma_key)
            if lbl is None:
                continue
            ma_val = ma_series[target_idx] if target_idx < len(ma_series) else None
            if ma_val is None:
                lbl.setText("樣本不足")
                lbl.setStyleSheet(f"font-size: 11px; font-weight: bold; color: {MIDNIGHT_ANALYST.text_muted};")
            elif bar.close is not None and ma_val != 0:
                ma_rounded = ma_val.quantize(Decimal("0.001"))
                bias_pct = ((bar.close - ma_val) / ma_val) * Decimal("100")
                bias_color = MIDNIGHT_ANALYST.market_up if bias_pct >= 0 else MIDNIGHT_ANALYST.market_down
                lbl.setTextFormat(Qt.TextFormat.RichText)
                lbl.setText(
                    f"<span style='color:{line_color};'>{ma_rounded:,.3f}</span>"
                    f"<br/><span style='font-size:10px; color:{bias_color};'>乖離 {bias_pct:+.2f}%</span>"
                )
            else:
                ma_rounded = ma_val.quantize(Decimal("0.001"))
                lbl.setTextFormat(Qt.TextFormat.PlainText)
                lbl.setText(f"{ma_rounded:,.3f}")
                lbl.setStyleSheet(f"font-size: 12px; font-weight: bold; color: {line_color};")

    def _on_history_error(self, message: str, request_id: int) -> None:
        if request_id != self._active_request_id:
            return
        self._loaded = False
        self._current_result = None
        self.refresh_button.setEnabled(True)
        self.chart.set_empty_state(ERROR_CHART_HINT)
        self.selection_label.setText("選取日期：尚未選取")
        self._reset_hero_strip("來源讀取失敗")
        self.status_label.setText("歷史指數載入失敗；請重新整理或檢查來源。")
        self.status_label.setToolTip("")
        self.status_label.setAccessibleDescription("歷史指數來源讀取失敗。")
        self.warning_label.setText(f"技術細節：{_bounded_warning_text((message,))}")
        self.warning_label.setVisible(True)

    def _on_history_cancelled(self, request_id: int) -> None:
        if request_id != self._active_request_id:
            return
        self._loaded = False
        self._current_result = None
        self.refresh_button.setEnabled(True)
        self.chart.set_empty_state(CANCELLED_CHART_HINT)
        self.selection_label.setText("選取日期：尚未選取")
        self._reset_hero_strip("讀取已取消")
        self.warning_label.clear()
        self.warning_label.setVisible(False)
        self.status_label.setText("歷史指數讀取已取消；可重新整理。")
        self.status_label.setToolTip("")
        self.status_label.setAccessibleDescription("歷史指數讀取已取消。")

    def _on_date_selected(self, selected_date: str) -> None:
        self.selection_label.setText(
            f"選取日期：{selected_date or '尚未選取'}"
        )
        self._update_hero_strip(self.chart.bars, selected_date=selected_date)

    def _on_bar_hovered(self, index: int) -> None:
        bars = self.chart.bars
        if not bars:
            return
        if 0 <= index < len(bars):
            self._update_hero_strip(bars, target_index=index)
            return
        self._update_hero_strip(bars, selected_date=self.chart.selected_date or "")

    def _release_worker(self, worker: TaskWorker) -> None:
        if worker in self._workers:
            self._workers.remove(worker)

    def begin_shutdown(self) -> None:
        """視窗關閉或切換離開前取消背景查詢並清理靜態繪圖快取。"""
        self._active_request_id += 1
        for worker in tuple(self._workers):
            try:
                worker.cancel(cooperative=True, wait=False)
                # TaskWorker defers deletion until its native thread exits.
                worker.deleteLater()
            except RuntimeError:
                if worker in self._workers:
                    self._workers.remove(worker)
        if hasattr(self, "chart") and hasattr(self.chart, "clear_render_cache"):
            self.chart.clear_render_cache()

    def closeEvent(self, event) -> None:  # noqa: N802 - Qt override
        self.begin_shutdown()
        super().closeEvent(event)


def _has_ohlc(bar: TaiexHistoryBarDTO) -> bool:
    return all(value is not None for value in (bar.open, bar.high, bar.low, bar.close))


def _bar_tooltip(bar: TaiexHistoryBarDTO) -> str:
    return "\n".join(
        (
            f"資料日：{bar.trade_date.isoformat()}",
            f"開：{_decimal_text(bar.open)}",
            f"高：{_decimal_text(bar.high)}",
            f"低：{_decimal_text(bar.low)}",
            f"收：{_decimal_text(bar.close)}",
            f"成交量（原欄位單位未核）：{'未提供' if bar.volume is None else str(bar.volume)}",
        )
    )
