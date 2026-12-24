"""無第三方互動依賴的個股價格圖元件與專用輔助函式。"""

from __future__ import annotations

from collections.abc import Sequence
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP, localcontext
from typing import Any

from PySide6.QtCore import QPoint, Qt, Signal
from PySide6.QtGui import QBrush, QColor, QFontMetrics, QPainter, QPen, QPixmap
from PySide6.QtWidgets import QSizePolicy, QToolTip, QWidget

from app_module.stock_research_chart_markers import (
    StockChartMarkerDTO,
    StockChartMarkerKind,
)
from app_module.stock_research_chart_payload import (
    StockChartTechnicalLineDTO,
    StockChartTechnicalPointDTO,
)
from app_module.stock_research_report_dtos import StockPricePointDTO
from ui_qt.stock_research_chart_indicators import (
    DisplayIndicatorSeries,
    derive_display_indicators,
)
from ui_qt.theme import MIDNIGHT_ANALYST


def _decimal_text(value: Decimal | None) -> str:
    if value is None:
        return "—"
    return f"{value:,.2f}"


def _integer_text(value: int | None) -> str:
    return "—" if value is None else f"{value:,}"


def _price_direction_color(
    open_price: Decimal | None, close_price: Decimal | None
) -> str:
    """依台股慣例為價格方向取色；缺值與平盤都使用中性色。"""

    if open_price is None or close_price is None or close_price == open_price:
        return MIDNIGHT_ANALYST.market_flat
    if close_price > open_price:
        return MIDNIGHT_ANALYST.market_up
    return MIDNIGHT_ANALYST.market_down


def _chart_exact_decimal_text(value: Decimal | None) -> str:
    """價格圖與資料表保留來源 Decimal 精度，不做顯示四捨五入。"""

    if value is None:
        return "—（未提供）"
    if not value.is_finite():
        return "—（非有限數值）"
    return format(value, ",f")


def _chart_moving_average_text(value: Decimal | None) -> str:
    """均線只在顯示邊界以 Decimal 四捨五入至小數點後兩位。"""

    if value is None:
        return "—（未提供）"
    if not value.is_finite():
        return "—（非有限數值）"
    precision = max(28, value.adjusted() + 4, len(value.as_tuple().digits) + 3)
    try:
        with localcontext() as context:
            context.prec = precision
            rounded = value.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    except InvalidOperation:
        return "—（無法顯示）"
    return format(rounded, ",.2f")


def _chart_grid_tick_values(
    low: Decimal, high: Decimal
) -> tuple[tuple[Decimal, Decimal], ...]:
    """Return bottom-up positions with matching low-to-high price values."""
    span = high - low
    return tuple(
        (ratio, low + span * ratio)
        for ratio in (Decimal(tick) / Decimal(4) for tick in range(1, 4))
    )


def _chart_integer_text(value: int | None) -> str:
    return _integer_text(value) if value is not None else "—（未提供）"


def _volume_scale_text(max_volume: int) -> str:
    if max_volume > 0:
        return f"成交量刻度（股）：0 至 {_chart_integer_text(max_volume)}"
    return "成交量刻度（股）：0（期間內無正成交量）"


def _price_chart_range_text(points: Sequence[StockPricePointDTO]) -> str:
    if not points:
        return "圖表範圍：目前沒有可繪製的價格資料"
    first_date = str(points[0].data_date or "未提供")
    latest_date = str(points[-1].data_date or "未提供")
    drawable_count = sum(point.close_price is not None for point in points)
    range_label = "圖表範圍" if drawable_count == len(points) else "資料範圍"
    if drawable_count == 0:
        count_text = f"共 {len(points)} 筆原始價格資料，沒有可繪製價格點"
    elif drawable_count == len(points):
        count_text = f"共 {len(points)} 個資料點"
    else:
        count_text = f"共 {len(points)} 筆原始價格資料，圖上可繪製 {drawable_count} 點"
    complete_ohlc, partial_ohlc, missing_ohlc = _ohlc_completeness_counts(points)
    return (
        f"{range_label}：{first_date} 至 {latest_date}（{count_text}）；"
        f"最新涵蓋日：{latest_date}；"
        f"OHLC 完整度：完整 {complete_ohlc}/{len(points)}，"
        f"部分缺欄 {partial_ohlc}，全空 {missing_ohlc}"
    )


_OHLC_FIELD_LABELS = {
    "open_price": "開盤價",
    "high_price": "最高價",
    "low_price": "最低價",
    "close_price": "收盤價",
}


def _ohlc_point_completeness_text(point: StockPricePointDTO) -> str:
    missing = tuple(
        _OHLC_FIELD_LABELS.get(field, field)
        for field in _ohlc_point_missing_fields(point)
    )
    if not missing:
        return "完整"
    if _ohlc_point_completeness(point) == "missing":
        return "全空（缺" + "、".join(missing) + "）"
    return "缺件（缺" + "、".join(missing) + "）"


def _ohlc_point_missing_fields(point: StockPricePointDTO) -> tuple[str, ...]:
    fields = (
        ("open_price", point.open_price),
        ("high_price", point.high_price),
        ("low_price", point.low_price),
        ("close_price", point.close_price),
    )
    return tuple(name for name, value in fields if value is None)


def _ohlc_point_completeness(point: StockPricePointDTO) -> str:
    missing_count = len(_ohlc_point_missing_fields(point))
    if missing_count == 0:
        return "complete"
    if missing_count == 4:
        return "missing"
    return "partial"


def _ohlc_completeness_counts(
    points: Sequence[StockPricePointDTO],
) -> tuple[int, int, int]:
    complete = sum(_ohlc_point_completeness(point) == "complete" for point in points)
    partial = sum(_ohlc_point_completeness(point) == "partial" for point in points)
    missing = sum(_ohlc_point_completeness(point) == "missing" for point in points)
    return complete, partial, missing


class StockPriceChartWidget(QWidget):
    """無第三方互動依賴的 bounded 價格圖，資料不足時明示收盤圖。"""

    dateSelected = Signal(str)

    def __init__(
        self,
        parent: QWidget | None = None,
        *,
        show_indicators: bool = False,
    ) -> None:
        super().__init__(parent)
        self._markers: tuple[StockChartMarkerDTO, ...] = ()
        self.setFocusPolicy(Qt.StrongFocus)
        self._points: tuple[StockPricePointDTO, ...] = ()
        self._technical_lines: tuple[StockChartTechnicalLineDTO, ...] = ()
        self._mode = "close"
        self._show_indicators = bool(show_indicators)
        self._subchart_mode = "all"
        self._weekly_aggregated = False
        self._indicator_source_points: tuple[StockPricePointDTO, ...] | None = None
        self._display_indicators = DisplayIndicatorSeries((), (), (), ())
        self._indicators_by_date: dict[str, tuple[Decimal | None, ...]] = {}
        self._bb_width_by_date: dict[str, Decimal | None] = {}
        self._hover_index: int | None = None
        self._static_pixmap: QPixmap | None = None
        self._static_cache_key: tuple[object, ...] | None = None
        self._cached_hover_geom: tuple[int, int, int, int, int, Decimal, Decimal, int] | None = None
        self._base_tooltip = "目前沒有可繪製的價格資料。"
        self.setMinimumHeight(188)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self.setMouseTracking(True)
        self.setAccessibleName(
            "個股 K 線、成交量、RSI 與 MACD 圖"
            if self._show_indicators
            else "個股價格與均線圖"
        )
        self.setAccessibleDescription(
            "最近有限交易日的價格圖；下方價格表提供同日收盤、均線與成交資料。"
        )

    def _invalidate_static_cache(self) -> None:
        self._static_pixmap = None
        self._static_cache_key = None
        self._cached_hover_geom = None

    def clear_render_cache(self) -> None:
        self._invalidate_static_cache()

    def _data_version_key(self) -> tuple[object, ...]:
        first_pt = self._points[0] if self._points else None
        last_pt = self._points[-1] if self._points else None
        return (
            len(self._points),
            first_pt.data_date if first_pt is not None else "",
            last_pt.data_date if last_pt is not None else "",
            last_pt.close_price if last_pt is not None else None,
            self._mode,
            self._subchart_mode,
            self._show_indicators,
            self._weekly_aggregated,
            len(self._technical_lines),
            len(self._markers),
        )

    def closeEvent(self, event: Any) -> None:  # noqa: N802 - Qt override
        self.clear_render_cache()
        super().closeEvent(event)

    def resizeEvent(self, event: Any) -> None:  # noqa: N802 - Qt override
        self._invalidate_static_cache()
        super().resizeEvent(event)

    def set_weekly_aggregated(self, weekly: bool) -> None:
        """標註目前圖表是否已降採樣為週線彙總。"""
        self._weekly_aggregated = bool(weekly)
        self._invalidate_static_cache()
        self.update()

    def set_subchart_mode(self, mode: str) -> None:
        """切換技術副圖：all / volume / rsi / macd / bb_width。"""
        normalized = mode if mode in {"all", "volume", "rsi", "macd", "bb_width"} else "all"
        if normalized != self._subchart_mode:
            self._subchart_mode = normalized
            self._invalidate_static_cache()
            self.update()

    def set_indicator_source_points(
        self, points: Sequence[StockPricePointDTO]
    ) -> None:
        """以完整同源價格歷史預熱指標，縮放視窗不改變暖機結果。"""

        self._indicator_source_points = tuple(points)
        self._refresh_display_indicators()

    def set_points(self, points: Sequence[StockPricePointDTO]) -> None:
        self._points = tuple(points)
        if self._show_indicators:
            if self._indicator_source_points is None:
                self._indicator_source_points = self._points
            self._refresh_display_indicators()
        self._technical_lines = ()
        self._markers = ()
        self._mode = self._resolve_mode(self._points)
        self._hover_index = None
        self._invalidate_static_cache()
        QToolTip.hideText()
        if self._points:
            last = self._points[-1]
            mode_text = {
                "ohlc_volume": "K 線與成交量",
                "ohlc": "K 線（成交量資料不足）",
                "close": "收盤價走勢",
            }[self._mode]
            volume_scale = _volume_scale_text(
                max(
                    (int(point.volume) for point in self._points if point.volume is not None),
                    default=0,
                )
            ) if self._mode == "ohlc_volume" else ""
            tooltip_parts = [f"{mode_text}；{_price_chart_range_text(self._points)}；"]
            if volume_scale:
                tooltip_parts.append(f"{volume_scale}；")
            tooltip_parts.extend((
                f"最新收盤價：{_decimal_text(last.close_price)}。",
                "將游標移到各資料點查看該日日期、開高低收與成交量；",
                "圖表只作視覺化，不代表預測。",
            ))
            if self._show_indicators:
                tooltip_parts.append(
                    "圖表衍生觀察（同源收盤價）："
                    + self._display_indicator_summary(last.data_date)
                    + "。"
                )
            self._base_tooltip = "".join(tooltip_parts)
            self.setToolTip(self._base_tooltip)
            description_parts = [f"{mode_text}；{_price_chart_range_text(self._points)}；"]
            if volume_scale:
                description_parts.append(f"{volume_scale}；")
            description_parts.extend((
                "將游標移到各資料點查看該日日期、開高低收與成交量；",
                "下方單一摘要表提供可選取的日期、收盤、MA20、MA60、漲跌與成交量。",
            ))
            if self._show_indicators:
                description_parts.append(
                    "圖表下方 RSI(14) 與 MACD(12,26,9) 為同源收盤價衍生顯示，"
                    "不是保存來源指標或推薦訊號。最新顯示值："
                    + self._display_indicator_summary(last.data_date)
                    + "。"
                )
            self.setAccessibleDescription("".join(description_parts))
        else:
            self._base_tooltip = "目前沒有可繪製的價格資料。"
            self.setToolTip(self._base_tooltip)
            self.setAccessibleDescription("目前沒有可繪製的價格資料。")
        self.update()

    def _refresh_display_indicators(self) -> None:
        if not self._show_indicators:
            return
        source_points = self._indicator_source_points or ()
        series = derive_display_indicators(
            tuple(point.close_price for point in source_points)
        )
        self._display_indicators = series
        self._indicators_by_date = {
            point.data_date: (
                series.rsi14[index],
                series.macd[index],
                series.signal[index],
                series.histogram[index],
            )
            for index, point in enumerate(source_points)
        }
        bb_map: dict[str, Decimal | None] = {}
        window: list[Decimal] = []
        for point in source_points:
            if point.close_price is None:
                bb_map[point.data_date] = None
                continue
            window.append(point.close_price)
            if len(window) > 20:
                window.pop(0)
            if len(window) < 20:
                bb_map[point.data_date] = None
                continue
            mean = sum(window, Decimal("0")) / Decimal("20")
            if mean <= 0:
                bb_map[point.data_date] = None
                continue
            var = sum(((x - mean) ** 2 for x in window), Decimal("0")) / Decimal("20")
            std = var.sqrt()
            bb_map[point.data_date] = (Decimal("4") * std / mean) * Decimal("100")
        self._bb_width_by_date = bb_map

    def _display_indicator_summary(self, data_date: str) -> str:
        values = self._indicators_by_date.get(data_date)
        if values is None:
            return "RSI(14)：—；MACD(12,26,9)：—（暖機不足或缺值）"
        rsi, macd, signal, histogram = values
        return (
            f"RSI(14)：{_chart_moving_average_text(rsi)}；"
            f"MACD(12,26,9)：{_chart_moving_average_text(macd)}；"
            f"訊號線：{_chart_moving_average_text(signal)}；"
            f"柱狀圖：{_chart_moving_average_text(histogram)}"
        )

    def set_technical_lines(self, lines: Sequence[StockChartTechnicalLineDTO]) -> None:
        """只更新同源投影線；保留價格日期、模式、游標與 widget 幾何。"""
        self._technical_lines = tuple(lines)
        if self._technical_lines:
            summary = self._technical_display_summary()
            self.setToolTip(f"{self._base_tooltip}\n{summary}")
            self.setAccessibleDescription(f"{self._base_tooltip}\n{summary}")
        self._invalidate_static_cache()
        self.update()

    def _visible_line_observation(
        self, line: StockChartTechnicalLineDTO
    ) -> StockChartTechnicalPointDTO | None:
        visible_dates = {point.data_date for point in self._points}
        return next(
            (
                point
                for point in reversed(line.points)
                if point.data_date in visible_dates and point.value is not None
            ),
            None,
        )

    def _technical_display_summary(self) -> str:
        values = []
        for line in self._technical_lines:
            point = self._visible_line_observation(line)
            value = (
                _chart_moving_average_text(point.value)
                if point is not None
                else "—（未提供）"
            )
            data_date = f"，資料日 {point.data_date}" if point is not None else ""
            values.append(f"{line.key} {value}{data_date}")
        return "均線圖例：" + "；".join(values)

    def set_markers(self, markers: Sequence[StockChartMarkerDTO]) -> None:
        """僅接純投影已驗證標記；viewport 外日期不畫。"""
        dates = {point.data_date for point in self._points}
        self._markers = tuple(marker for marker in markers if marker.event_date in dates)
        self._invalidate_static_cache()
        self.update()

    def _select_point(self, index: int) -> None:
        if not self._points:
            return
        index = max(0, min(len(self._points) - 1, index))
        self._hover_index = index
        point = self._points[index]
        text = self._point_tooltip(point)
        technical_text = self._technical_tooltip(point.data_date)
        if technical_text:
            text += "\n" + technical_text
        if self._show_indicators:
            text += "\n圖表衍生觀察（只用同源收盤價）：" + self._display_indicator_summary(
                point.data_date
            )
        for marker in self._markers:
            if marker.event_date == point.data_date:
                text += f"\n{marker.label}；帳本：{marker.account_id}"
        self.setToolTip(text)
        volume_scale = _volume_scale_text(
            max(
                (int(item.volume) for item in self._points if item.volume is not None),
                default=0,
            )
        ) if self._mode == "ohlc_volume" else ""
        self.setAccessibleDescription(
            f"{_price_chart_range_text(self._points)}"
            + (f"\n{volume_scale}" if volume_scale else "")
            + f"\n{text}"
        )
        self.dateSelected.emit(point.data_date)
        self.update()

    def keyPressEvent(self, event: Any) -> None:  # noqa: N802
        key = event.key()
        if key == Qt.Key_Escape:
            self._clear_hover()
            event.accept()
            return
        if self._points and key in (Qt.Key_Left, Qt.Key_Right, Qt.Key_Home, Qt.Key_End):
            current = self._hover_index if self._hover_index is not None else len(self._points) - 1
            index = (0 if key == Qt.Key_Home else len(self._points) - 1 if key == Qt.Key_End
                     else current - 1 if key == Qt.Key_Left else current + 1)
            self._select_point(index)
            event.accept()
            return
        super().keyPressEvent(event)

    def _technical_segments(
        self, line: StockChartTechnicalLineDTO
    ) -> tuple[tuple[tuple[int, Decimal], ...], ...]:
        """按價格日期對齊；空值或缺收盤日期斷線，不插值。"""
        by_date = {point.data_date: point.value for point in line.points}
        drawable_indices = {point.data_date: i for i, point in enumerate(self._points) if point.close_price is not None}
        segments: list[tuple[tuple[int, Decimal], ...]] = []
        current: list[tuple[int, Decimal]] = []
        for point in self._points:
            value = by_date.get(point.data_date)
            index = drawable_indices.get(point.data_date)
            if value is None or index is None:
                if current:
                    segments.append(tuple(current))
                    current = []
                continue
            current.append((index, value))
        if current:
            segments.append(tuple(current))
        return tuple(segments)

    def _technical_tooltip(self, data_date: str) -> str:
        rows: list[str] = []
        for line in self._technical_lines:
            point = next((point for point in line.points if point.data_date == data_date), None)
            value = point.value if point else None
            formatted = (
                _chart_moving_average_text(value)
                if line.key.upper() in {"MA20", "MA60"}
                else _chart_exact_decimal_text(value)
            )
            if value is not None and line.key.upper() in {"MA20", "MA60"}:
                exact = _chart_exact_decimal_text(value)
                if exact != formatted:
                    formatted += f"（原值 {exact}）"
            rows.append(f"{line.label}：{formatted}")
        return "\n".join(rows)

    def _drawable_points(self) -> tuple[StockPricePointDTO, ...]:
        return tuple(point for point in self._points if point.close_price is not None)

    def _plot_x_bounds(self) -> tuple[int, int]:
        points = self._points
        candidates = tuple(
            value
            for point in points
            for value in (
                (point.high_price, point.low_price)
                if self._mode in {"ohlc", "ohlc_volume"}
                else (point.close_price,)
            )
            if value is not None
        )
        candidates += tuple(
            value
            for line in self._technical_lines
            for segment in self._technical_segments(line)
            for _index, value in segment
        )
        left = 76
        if candidates:
            low, high = min(candidates), max(candidates)
            labels = (_decimal_text(low), _decimal_text(high)) + tuple(
                _decimal_text(value)
                for _ratio, value in _chart_grid_tick_values(low, high)
            )
            label_width = max(
                self.fontMetrics().horizontalAdvance(label) for label in labels
            )
            left = max(left, label_width + 16)
        return left, max(left + 40, self.width() - 18)

    def _nearest_point_index(self, x: int) -> int | None:
        points = self._points
        if not points:
            return None
        left, right = self._plot_x_bounds()
        if x < left or x > right:
            return None
        span = max(1, right - left)
        relative_x = max(0, min(span, x - left))
        index = (
            relative_x * (len(points) - 1) + span // 2
        ) // span
        return min(len(points) - 1, index)

    @staticmethod
    def _point_tooltip(point: StockPricePointDTO) -> str:
        return "\n".join(
            (
                f"資料日：{point.data_date or '未知'}",
                "｜".join(
                    (
                        f"開：{_chart_exact_decimal_text(point.open_price)}",
                        f"高：{_chart_exact_decimal_text(point.high_price)}",
                        f"低：{_chart_exact_decimal_text(point.low_price)}",
                        f"收：{_chart_exact_decimal_text(point.close_price)}",
                        f"漲跌：{_chart_exact_decimal_text(point.change)}",
                    )
                ),
                f"OHLC 完整度：{_ohlc_point_completeness_text(point)}",
                f"資料列品質：{point.quality or '未知'}（與 OHLC 欄位完整度分開判讀）",
                f"成交量：{_chart_integer_text(point.volume)}",
                f"成交額：{_chart_exact_decimal_text(point.turnover)}",
            )
        )

    def _clear_hover(self) -> None:
        self._hover_index = None
        self.setToolTip(self._base_tooltip)
        self.setAccessibleDescription(self._base_tooltip)
        QToolTip.hideText()
        self.update()

    def mouseMoveEvent(self, event: Any) -> None:  # noqa: N802 - Qt override
        index = self._nearest_point_index(int(event.position().x()))
        if index is None:
            self._clear_hover()
        elif index != self._hover_index:
            self._select_point(index)
            QToolTip.showText(self.mapToGlobal(event.position().toPoint()), self.toolTip(), self)
        event.accept()

    def leaveEvent(self, event: Any) -> None:  # noqa: N802 - Qt override
        self._clear_hover()
        super().leaveEvent(event)

    @staticmethod
    def _resolve_mode(points: Sequence[StockPricePointDTO]) -> str:
        """只有每一列都有 OHLC 才進入 K 線模式，不補造缺失欄位。"""

        complete_ohlc = bool(points) and all(
            point.open_price is not None
            and point.high_price is not None
            and point.low_price is not None
            and point.close_price is not None
            for point in points
        )
        if not complete_ohlc:
            return "close"
        if all(point.volume is not None for point in points):
            return "ohlc_volume"
        return "ohlc"

    @property
    def display_mode(self) -> str:
        """供 Qt focused test 與無障礙檢查讀取目前圖表型態。"""

        return self._mode

    def paintEvent(self, event: Any) -> None:  # noqa: N802 - Qt override
        del event
        w, h = max(1, self.width()), max(1, self.height())
        dpr = max(1.0, float(self.devicePixelRatioF() or 1.0))
        cache_key = (self._data_version_key(), w, h, dpr)
        if self._static_pixmap is None or self._static_cache_key != cache_key:
            pixmap = QPixmap(max(1, round(w * dpr)), max(1, round(h * dpr)))
            pixmap.setDevicePixelRatio(dpr)
            pixmap_painter = QPainter(pixmap)
            try:
                self._paint_static_layer(pixmap_painter)
            finally:
                if pixmap_painter.isActive():
                    pixmap_painter.end()
            self._static_pixmap = pixmap
            self._static_cache_key = cache_key

        painter = QPainter(self)
        try:
            painter.drawPixmap(0, 0, self._static_pixmap)
            geom = self._cached_hover_geom
            points = self._points
            if (
                geom is not None
                and self._hover_index is not None
                and 0 <= self._hover_index < len(points)
            ):
                left, right, top, bottom, hover_bottom, low, span, denominator = geom
                point = points[self._hover_index]
                x = left + int(Decimal(right - left) * Decimal(self._hover_index) / Decimal(denominator))
                painter.setPen(QPen(QColor(MIDNIGHT_ANALYST.text_secondary), 1, Qt.DashLine))
                painter.drawLine(x, top, x, hover_bottom)
                if point.close_price is not None:
                    y = bottom - int(Decimal(bottom - top) * (point.close_price - low) / span)
                    painter.drawLine(left, y, right, y)
        finally:
            if painter.isActive():
                painter.end()

    def _paint_static_layer(self, painter: QPainter) -> None:
        self._cached_hover_geom = None
        try:
            painter.setRenderHint(QPainter.Antialiasing, True)
            painter.fillRect(
                self.rect(), QBrush(QColor(MIDNIGHT_ANALYST.surface_1))
            )
            points = self._points
            if not any(point.close_price is not None for point in points):
                painter.setPen(QPen(QColor(MIDNIGHT_ANALYST.text_muted)))
                painter.drawText(self.rect(), Qt.AlignCenter, "無價格資料")
                return

            left, right = self._plot_x_bounds()
            show_technical_legend = (
                bool(self._technical_lines) or self._show_indicators
            ) and self.height() >= 280
            top = 48 if show_technical_legend else 25
            volume_enabled = self._mode == "ohlc_volume"
            submode = self._subchart_mode if self._show_indicators else "volume"
            if self._show_indicators and submode == "all":
                macd_bottom = self.height() - 30
                macd_top = macd_bottom - 76
                rsi_bottom = macd_top - 14
                rsi_top = rsi_bottom - 70
                price_bottom = rsi_top - 14
                volume_top = max(top + 70, price_bottom - 43)
                bottom = max(top + 50, volume_top - 22 if volume_enabled else price_bottom)
            elif self._show_indicators and submode in {"rsi", "macd", "bb_width"}:
                sub_bottom = self.height() - 30
                sub_top = sub_bottom - 96
                rsi_top, rsi_bottom = sub_top, sub_bottom
                macd_top, macd_bottom = sub_top, sub_bottom
                price_bottom = sub_top - 14
                volume_top = max(top + 70, price_bottom - 48)
                bottom = max(top + 50, volume_top - 22 if volume_enabled else price_bottom)
            else:
                macd_top = macd_bottom = rsi_top = rsi_bottom = 0
                price_bottom = self.height() - 27
                volume_top = max(top + 70, self.height() - 48)
                bottom = max(
                    top + 50,
                    volume_top - 24 if volume_enabled else self.height() - 32,
                )
            if self._mode in {"ohlc", "ohlc_volume"}:
                values = tuple(
                    value
                    for point in points
                    for value in (point.high_price, point.low_price)
                    if value is not None
                )
            else:
                values = tuple(
                    point.close_price
                    for point in points
                    if point.close_price is not None
                )
            overlay_values = tuple(
                value for line in self._technical_lines
                for segment in self._technical_segments(line)
                for _index, value in segment
            )
            low = min((*values, *overlay_values))
            high = max((*values, *overlay_values))
            span = high - low
            if span == 0:
                span = Decimal("1")

            painter.setPen(QPen(QColor(MIDNIGHT_ANALYST.border)))
            painter.drawLine(left, bottom, right, bottom)
            painter.drawLine(left, top, left, bottom)
            for ratio, value in _chart_grid_tick_values(low, high):
                y = bottom - int(Decimal(bottom - top) * ratio)
                painter.setPen(QPen(QColor(MIDNIGHT_ANALYST.border), 1, Qt.DotLine))
                painter.drawLine(left, y, right, y)
                painter.setPen(QPen(QColor(MIDNIGHT_ANALYST.text_secondary)))
                painter.drawText(6, y + 4, _decimal_text(value))
            painter.setPen(QPen(QColor(MIDNIGHT_ANALYST.text_secondary)))
            painter.drawText(
                6,
                top + 4,
                (
                    ("週線彙總（TWD）" if self._weekly_aggregated else "K 線（TWD）")
                    if self._mode in {"ohlc", "ohlc_volume"}
                    else ("週線收盤（TWD）" if self._weekly_aggregated else "收盤價（TWD）")
                ),
            )
            fm = QFontMetrics(painter.font())
            label_y = self.height() - 8
            first_date = points[0].data_date
            first_x = left
            first_width = fm.horizontalAdvance(first_date)
            painter.drawText(first_x, label_y, first_date)
            last_date = points[-1].data_date
            last_width = fm.horizontalAdvance(last_date)
            last_x = max(left, right - last_width - 2)
            has_distinct_last = len(points) > 1 and last_x >= first_x + first_width + 12
            if has_distinct_last:
                painter.drawText(last_x, label_y, last_date)
            if len(points) >= 8 and right - left >= 360:
                prev_right = first_x + first_width
                right_limit = last_x if has_distinct_last else right
                for frac in (0.25, 0.5, 0.75):
                    mid_idx = min(len(points) - 2, max(1, int((len(points) - 1) * frac)))
                    mx = left + int((right - left) * mid_idx / max(1, len(points) - 1))
                    painter.setPen(QPen(QColor(MIDNIGHT_ANALYST.border_subtle), 1, Qt.DotLine))
                    painter.drawLine(mx, top, mx, bottom)
                    mid_date = points[mid_idx].data_date
                    mid_width = fm.horizontalAdvance(mid_date)
                    mid_x = mx - (mid_width // 2)
                    # 與首日／前一個已繪製日期標籤及最末日標籤至少保留 12px 安全間距，避免重疊
                    if (
                        mid_x >= prev_right + 12
                        and (not has_distinct_last or mid_x + mid_width + 12 <= right_limit)
                        and mid_x + mid_width <= right
                    ):
                        painter.setPen(QPen(QColor(MIDNIGHT_ANALYST.text_secondary)))
                        painter.drawText(mid_x, label_y, mid_date)
                        prev_right = mid_x + mid_width
            painter.setPen(QPen(QColor(MIDNIGHT_ANALYST.text_secondary)))
            painter.drawText(6, top + 22, _decimal_text(high))
            painter.drawText(6, bottom - 5, _decimal_text(low))

            if show_technical_legend:
                legend_x = left + 12
                legend_y = 24
                for line in self._technical_lines:
                    color = "#fbbf24" if line.key.upper() == "MA20" else "#60a5fa"
                    observation = self._visible_line_observation(line)
                    value = (
                        _chart_moving_average_text(observation.value)
                        if observation is not None
                        else "—"
                    )
                    legend_text = f"{line.key} {value}"
                    painter.setPen(QPen(QColor(color), 3))
                    painter.drawLine(legend_x, legend_y - 4, legend_x + 10, legend_y - 4)
                    painter.setPen(QPen(QColor(color)))
                    painter.drawText(legend_x + 15, legend_y, legend_text)
                    legend_x += painter.fontMetrics().horizontalAdvance(legend_text) + 38
                if self._show_indicators:
                    last_date = self._points[-1].data_date
                    indicator_values = self._indicators_by_date.get(last_date)
                    rsi_value = indicator_values[0] if indicator_values else None
                    macd_value = indicator_values[1] if indicator_values else None
                    signal_value = indicator_values[2] if indicator_values else None
                    rsi_text = f"RSI(14) {_chart_moving_average_text(rsi_value)}"
                    painter.setPen(QPen(QColor("#c084fc"), 3))
                    painter.drawLine(legend_x, legend_y - 4, legend_x + 10, legend_y - 4)
                    painter.setPen(QPen(QColor("#c084fc")))
                    painter.drawText(legend_x + 15, legend_y, rsi_text)
                    legend_x += painter.fontMetrics().horizontalAdvance(rsi_text) + 34
                    macd_text = f"MACD {_chart_moving_average_text(macd_value)}"
                    painter.setPen(QPen(QColor("#60a5fa"), 3))
                    painter.drawLine(legend_x, legend_y - 4, legend_x + 10, legend_y - 4)
                    painter.setPen(QPen(QColor("#60a5fa")))
                    painter.drawText(legend_x + 15, legend_y, macd_text)
                    legend_x += painter.fontMetrics().horizontalAdvance(macd_text) + 34
                    signal_text = f"訊號 {_chart_moving_average_text(signal_value)}"
                    painter.setPen(QPen(QColor("#fbbf24"), 3))
                    painter.drawLine(legend_x, legend_y - 4, legend_x + 10, legend_y - 4)
                    painter.setPen(QPen(QColor("#fbbf24")))
                    painter.drawText(legend_x + 15, legend_y, signal_text)

            denominator = max(1, len(points) - 1)
            if self._mode in {"ohlc", "ohlc_volume"}:
                body_width = max(2, min(10, (right - left) // max(1, len(points) * 2)))
                for index, point in enumerate(points):
                    assert (
                        point.open_price is not None
                        and point.high_price is not None
                        and point.low_price is not None
                        and point.close_price is not None
                    )
                    x = left + int(
                        Decimal(right - left) * Decimal(index) / Decimal(denominator)
                    )
                    y_high = bottom - int(
                        Decimal(bottom - top) * (point.high_price - low) / span
                    )
                    y_low = bottom - int(
                        Decimal(bottom - top) * (point.low_price - low) / span
                    )
                    y_open = bottom - int(
                        Decimal(bottom - top) * (point.open_price - low) / span
                    )
                    y_close = bottom - int(
                        Decimal(bottom - top) * (point.close_price - low) / span
                    )
                    color = _price_direction_color(
                        point.open_price, point.close_price
                    )
                    pen = QPen(QColor(color))
                    pen.setWidth(1)
                    painter.setPen(pen)
                    painter.drawLine(x, y_high, x, y_low)
                    body_top = min(y_open, y_close)
                    body_height = max(1, abs(y_close - y_open))
                    painter.fillRect(
                        x - body_width // 2,
                        body_top,
                        body_width,
                        body_height,
                        QBrush(QColor(color)),
                    )
                if volume_enabled:
                    volumes = tuple(
                        int(point.volume or 0) for point in points
                    )
                    max_volume = max(volumes, default=0)
                    volume_base = max(volume_top + 1, self.height() - 27)
                    if self._show_indicators:
                        volume_base = max(volume_top + 1, price_bottom - 2)
                    volume_area_top = volume_top + 4
                    volume_area_height = max(1, volume_base - volume_area_top)
                    painter.setPen(QPen(QColor(MIDNIGHT_ANALYST.border)))
                    painter.drawLine(left, volume_top, right, volume_top)
                    painter.setPen(QPen(QColor(MIDNIGHT_ANALYST.text_secondary)))
                    painter.drawText(6, volume_top + 14, "成交量")
                    painter.drawText(
                        left,
                        volume_top - 6,
                        _volume_scale_text(max_volume),
                    )
                    for index, volume in enumerate(volumes):
                        x = left + int(
                            Decimal(right - left) * Decimal(index) / Decimal(denominator)
                        )
                        bar_height = (
                            int(
                                Decimal(volume_area_height)
                                * Decimal(volume)
                                / Decimal(max_volume)
                            )
                            if max_volume
                            else 0
                        )
                        color = _price_direction_color(
                            points[index].open_price,
                            points[index].close_price,
                        )
                        painter.fillRect(
                            x - body_width // 2,
                            volume_base - bar_height,
                            body_width,
                            max(1, bar_height),
                            QBrush(QColor(color)),
                        )
            else:
                # 日期槽與 hover 相同；缺價格保留空槽並中斷收盤線。
                segments: list[list[QPoint]] = [[]]
                for index, point in enumerate(points):
                    if point.close_price is None:
                        if segments[-1]:
                            segments.append([])
                        continue
                    x = left + int(Decimal(right - left) * Decimal(index) / Decimal(denominator))
                    y = bottom - int(Decimal(bottom - top) * (point.close_price - low) / span)
                    segments[-1].append(QPoint(x, y))
                line_pen = QPen(QColor(MIDNIGHT_ANALYST.accent))
                line_pen.setWidth(2)
                painter.setPen(line_pen)
                for segment in segments:
                    for first, second in zip(segment, segment[1:]):
                        painter.drawLine(first, second)
                painter.setBrush(QBrush(QColor(MIDNIGHT_ANALYST.accent)))
                for segment in segments:
                    if segment:
                        painter.drawEllipse(segment[-1], 3, 3)
            if self._show_indicators:
                if self._subchart_mode == "all":
                    self._paint_rsi_panel(
                        painter, left, right, denominator, rsi_top, rsi_bottom
                    )
                    self._paint_macd_panel(
                        painter, left, right, denominator, macd_top, macd_bottom
                    )
                elif self._subchart_mode == "rsi":
                    self._paint_rsi_panel(
                        painter, left, right, denominator, rsi_top, rsi_bottom
                    )
                elif self._subchart_mode == "macd":
                    self._paint_macd_panel(
                        painter, left, right, denominator, macd_top, macd_bottom
                    )
                elif self._subchart_mode == "bb_width":
                    self._paint_bb_width_panel(
                        painter, left, right, denominator, rsi_top, rsi_bottom
                    )
            for line in self._technical_lines:
                color = "#fbbf24" if line.key.upper() == "MA20" else "#60a5fa"
                painter.setPen(QPen(QColor(color), 2))
                painter.setBrush(QBrush(QColor(color)))
                for segment in self._technical_segments(line):
                    vertices = tuple(
                        QPoint(
                            left + int(Decimal(right - left) * Decimal(index) / Decimal(denominator)),
                            bottom - int(Decimal(bottom - top) * (value - low) / span),
                        )
                        for index, value in segment
                    )
                    for first, second in zip(vertices, vertices[1:]):
                        painter.drawLine(first, second)
                    if len(vertices) == 1:
                        painter.drawEllipse(vertices[0], 2, 2)
            by_date = {point.data_date: i for i, point in enumerate(points)}
            marker_kinds_by_date: dict[str, set[StockChartMarkerKind]] = {}
            for marker in self._markers:
                marker_kinds_by_date.setdefault(marker.event_date, set()).add(marker.kind)
            for marker_date, kinds in marker_kinds_by_date.items():
                index = by_date.get(marker_date)
                if index is None:
                    continue
                x = left + int(Decimal(right - left) * Decimal(index) / Decimal(denominator))
                painter.setPen(QPen(QColor(MIDNIGHT_ANALYST.text_primary)))
                token = "".join(text for kind, text in (
                    (StockChartMarkerKind.RECOMMENDATION_CONFIRMED, "研"),
                    (StockChartMarkerKind.RECORDED_BUY, "買"),
                    (StockChartMarkerKind.RECORDED_SELL, "賣"),
                ) if kind in kinds)
                token_width = painter.fontMetrics().horizontalAdvance(token)
                painter.drawText(max(left, min(right - token_width, x - token_width // 2)), top - 5, token)
            hover_bottom = macd_bottom if self._show_indicators else bottom
            self._cached_hover_geom = (left, right, top, bottom, hover_bottom, low, span, denominator)
        finally:
            pass

    def _paint_rsi_panel(
        self,
        painter: QPainter,
        left: int,
        right: int,
        denominator: int,
        top: int,
        bottom: int,
    ) -> None:
        painter.setPen(QPen(QColor(MIDNIGHT_ANALYST.border)))
        painter.drawLine(left, top, right, top)
        painter.drawLine(left, bottom, right, bottom)
        painter.setPen(QPen(QColor(MIDNIGHT_ANALYST.text_secondary)))
        painter.drawText(6, top + 14, "RSI(14)")
        height = max(1, bottom - top)
        for level in (Decimal(70), Decimal(50), Decimal(30)):
            y = bottom - int(Decimal(height) * level / Decimal(100))
            painter.setPen(
                QPen(
                    QColor(MIDNIGHT_ANALYST.border),
                    1,
                    Qt.DotLine if level != Decimal(50) else Qt.DashLine,
                )
            )
            painter.drawLine(left, y, right, y)
            painter.setPen(QPen(QColor(MIDNIGHT_ANALYST.text_muted)))
            painter.drawText(48, y + 4, str(int(level)))
        values = tuple(
            self._indicators_by_date.get(point.data_date, (None, None, None, None))[0]
            for point in self._points
        )
        if not any(value is not None for value in values):
            painter.setPen(QPen(QColor(MIDNIGHT_ANALYST.text_muted)))
            painter.drawText(left + 12, top + 38, "資料不足：需 15 筆連續有效收盤價")
            return
        self._paint_indicator_line(
            painter,
            values,
            left,
            right,
            denominator,
            top,
            bottom,
            Decimal(0),
            Decimal(100),
            "#c084fc",
        )

    def _paint_macd_panel(
        self,
        painter: QPainter,
        left: int,
        right: int,
        denominator: int,
        top: int,
        bottom: int,
    ) -> None:
        painter.setPen(QPen(QColor(MIDNIGHT_ANALYST.border)))
        painter.drawLine(left, top, right, top)
        painter.drawLine(left, bottom, right, bottom)
        painter.setPen(QPen(QColor(MIDNIGHT_ANALYST.text_secondary)))
        painter.drawText(6, top + 14, "MACD")
        mapped = tuple(
            self._indicators_by_date.get(point.data_date, (None, None, None, None))
            for point in self._points
        )
        macd_values = tuple(value[1] for value in mapped)
        signal_values = tuple(value[2] for value in mapped)
        histogram_values = tuple(value[3] for value in mapped)
        numeric_values = tuple(
            value
            for series in (macd_values, signal_values, histogram_values)
            for value in series
            if value is not None
        )
        if not numeric_values:
            painter.setPen(QPen(QColor(MIDNIGHT_ANALYST.text_muted)))
            painter.drawText(left + 12, top + 38, "資料不足：需 34 筆連續有效收盤價")
            return
        maximum = max(abs(value) for value in numeric_values)
        if maximum == 0:
            maximum = Decimal(1)
        baseline = top + (bottom - top) // 2
        painter.setPen(QPen(QColor(MIDNIGHT_ANALYST.border), 1, Qt.DotLine))
        painter.drawLine(left, baseline, right, baseline)
        bar_width = max(2, min(8, (right - left) // max(1, len(self._points) * 2)))
        for index, value in enumerate(histogram_values):
            if value is None:
                continue
            x = left + int(Decimal(right - left) * Decimal(index) / Decimal(denominator))
            y = baseline - int(
                Decimal((bottom - top) // 2) * value / maximum
            )
            color = (
                MIDNIGHT_ANALYST.market_up
                if value >= 0
                else MIDNIGHT_ANALYST.market_down
            )
            painter.fillRect(
                x - bar_width // 2,
                min(y, baseline),
                bar_width,
                max(1, abs(baseline - y)),
                QBrush(QColor(color)),
            )
        self._paint_indicator_line(
            painter, macd_values, left, right, denominator, top, bottom,
            -maximum, maximum, "#60a5fa",
        )
        self._paint_indicator_line(
            painter, signal_values, left, right, denominator, top, bottom,
            -maximum, maximum, "#fbbf24",
        )

    def _paint_bb_width_panel(
        self,
        painter: QPainter,
        left: int,
        right: int,
        denominator: int,
        top: int,
        bottom: int,
    ) -> None:
        painter.setPen(QPen(QColor(MIDNIGHT_ANALYST.border)))
        painter.drawLine(left, top, right, top)
        painter.drawLine(left, bottom, right, bottom)
        painter.setPen(QPen(QColor(MIDNIGHT_ANALYST.text_secondary)))
        painter.drawText(6, top + 14, "布林寬%")
        values = tuple(self._bb_width_by_date.get(point.data_date) for point in self._points)
        numeric = tuple(v for v in values if v is not None)
        if not numeric:
            painter.setPen(QPen(QColor(MIDNIGHT_ANALYST.text_muted)))
            painter.drawText(left + 12, top + 38, "資料不足：需 20 筆連續有效收盤價")
            return
        v_min = min(numeric)
        v_max = max(numeric)
        if v_max == v_min:
            v_max = v_min + Decimal("1")
        painter.setPen(QPen(QColor(MIDNIGHT_ANALYST.text_secondary)))
        painter.drawText(6, top + 28, f"{v_max:.1f}%")
        painter.drawText(6, bottom - 4, f"{v_min:.1f}%")
        self._paint_indicator_line(
            painter, values, left, right, denominator, top, bottom,
            v_min, v_max, "#38bdf8",
        )

    def _paint_indicator_line(
        self,
        painter: QPainter,
        values: Sequence[Decimal | None],
        left: int,
        right: int,
        denominator: int,
        top: int,
        bottom: int,
        low: Decimal,
        high: Decimal,
        color: str,
    ) -> None:
        span = high - low
        if span == 0:
            span = Decimal(1)
        painter.setPen(QPen(QColor(color), 2))
        current: list[QPoint] = []
        for index, value in enumerate(values):
            if value is None:
                for first, second in zip(current, current[1:]):
                    painter.drawLine(first, second)
                current = []
                continue
            x = left + int(Decimal(right - left) * Decimal(index) / Decimal(denominator))
            y = bottom - int(Decimal(bottom - top) * (value - low) / span)
            current.append(QPoint(x, y))
        for first, second in zip(current, current[1:]):
            painter.drawLine(first, second)
