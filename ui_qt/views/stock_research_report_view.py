"""可互動的單股研究報告視圖。

畫面只呈現 ``StockResearchReportDTO``；所有真資料查詢都由
``TaskWorker`` 執行，且以 request id + stock code 丟棄過期回傳。
"""

from __future__ import annotations

from collections import Counter, OrderedDict
from collections.abc import Callable, Mapping, Sequence
import calendar
import csv
from dataclasses import replace
from datetime import date, datetime, timezone
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP, localcontext
from html import escape as html_escape
import inspect
import hashlib
import json
import re
import time
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

from ui_qt.stock_research_visuals import (
    ResearchVisualGroup, fundamental_visuals, metric_visuals, flow_visuals, shareholding_tier_visuals,
)
from ui_qt.widgets.research_metric_chart import ResearchMetricChart
from ui_qt.widgets.stock_research_tab_cards import (
    FlowsVisualDashboard,
    FundamentalPairedComparisonCard,
    FundamentalSummaryStrip,
    TechnicalDiagnosticsPanel,
)
from ui_qt.widgets.stock_research_deep_visuals import (
    FlowsDeepDashboardWidget,
    FundamentalDeepDashboardWidget,
)
from ui_qt.stock_research_chart_indicators import (
    DisplayIndicatorSeries,
    derive_display_indicators,
)

from PySide6.QtCore import QAbstractTableModel, QEvent, QModelIndex, QPoint, QSize, Qt, Signal, QUrl, QSignalBlocker, QTimer
from PySide6.QtGui import QColor, QFont, QFontMetrics, QPainter, QPen, QBrush, QDesktopServices, QGuiApplication, QPixmap
from PySide6.QtWidgets import (
    QDialog,
    QBoxLayout,
    QAbstractItemView,
    QButtonGroup,
    QFrame,
    QGroupBox,
    QGridLayout,
    QHeaderView,
    QHBoxLayout,
    QLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QComboBox,
    QPushButton,
    QToolButton,
    QScrollArea,
    QSizePolicy,
    QTabWidget,
    QTableView,
    QToolTip,
    QVBoxLayout,
    QWidget,
)

from app_module.stock_research_chart_markers import StockChartMarkerDTO, StockChartMarkerIdentityDTO, StockChartMarkerKind
from app_module.stock_research_chart_marker_reader import StockResearchChartMarkerReader, StockChartMarkerReadRequest
from app_module.stock_research_external_chart import stock_external_chart_link
from app_module.chart_viewport_state import ChartViewportIdentity, ChartViewportState
from app_module.research_session import (
    ResearchStockContextDTO,
    format_research_workflow_path,
)
from app_module.recommendation.personal_h20_product_evidence import PersonalH20ProductEvidence
from app_module.stock_research_product_summary import build_stock_research_product_summary
from app_module.stock_research_report_snapshot_codec import (
    StockResearchReportProjectionSnapshot,
    create_stock_research_report_projection_snapshot,
    read_stock_research_report_projection_snapshot,
)
from app_module.recommendation.personal_h20_price_chart import (
    PersonalH20PriceChartProjectionV1,
    assert_personal_h20_price_chart_projection_binding,
)
from app_module.stock_research_report_dtos import (
    ReportSectionStatus,
    StockAdviceSnapshotDTO,
    StockEvidenceEventDTO,
    StockFlowObservationDTO,
    StockFundamentalObservationDTO,
    StockFundamentalComparisonDTO,
    StockMarketStatusEvidenceDTO,
    StockMarketStatusSnapshotDTO,
    StockOfficialAttentionDTO,
    StockOfficialAttentionRowDTO,
    StockMetricDTO,
    StockPositionSnapshotDTO,
    StockPricePointDTO,
    StockResearchReportDTO,
    StockReportSourceDTO,
    StockTechnicalSnapshotDTO,
    StockTradingRestrictionDTO,
    technical_history_saved_scope_limitation,
)
from app_module.decision_presentation import (
    DecisionPresentationService,
    decision_reason_label,
    format_decision_presentation,
)
from app_module.decision_continuity_controller import DecisionContinuityController
from app_module.decision_outcome_journey import DecisionOutcomeJourneyService
from app_module.research_result_presentation import (
    ResearchTablePresentation,
    is_research_data_limitation,
    research_limitation_text,
    research_risk_text,
    build_shareholding_tier_table,
    build_stock_research_event_table,
)
from app_module.stock_research_report_service import StockResearchReportReadService
from app_module.stock_chart_history_service import StockChartHistoryReadService, StockChartHistoryResult
from app_module.stock_chart_history_projection import (
    StockChartHistoryProjection,
    StockChartHistoryProjectionError,
    project_current_chart_history,
)
from app_module.portfolio_research_stock_projection import PortfolioScenarioStockProjection
from app_module.stock_research_chart_payload import (
    StockChartTechnicalLineDTO,
    StockChartTechnicalPointDTO,
    StockChartPayloadDTO,
    project_stock_chart_payload,
)
from ui_qt.theme import MIDNIGHT_ANALYST
from ui_qt.widgets.lightweight_stock_chart import LightweightStockChartWidget
from ui_qt.status_vocabulary import status_detail, status_label
from ui_qt.widgets.decision_outcome_journey_widget import DecisionOutcomeJourneyWidget
from ui_qt.widgets.layout_helpers import (
    bind_scroll_area_viewport_width,
    create_more_actions_button,
    ensure_visible_rows,
    set_scroll_content_constraints,
)
from ui_qt.widgets.theme_widgets import CollapsibleSectionPanel, StatusBadge
from ui_qt.widgets.table_delegates import NumericTableDelegate
from ui_qt.widgets.table_style import apply_financial_table_style
from ui_qt.widgets.v5_research_summary import V5ResearchSummary
from ui_qt.workers.task_worker import TaskWorker


def _price_direction_color(
    open_price: Decimal | None, close_price: Decimal | None
) -> str:
    """依台股慣例為價格方向取色；缺值與平盤都使用中性色。"""

    if open_price is None or close_price is None or close_price == open_price:
        return MIDNIGHT_ANALYST.market_flat
    if close_price > open_price:
        return MIDNIGHT_ANALYST.market_up
    return MIDNIGHT_ANALYST.market_down


_COMPANY_REGISTRY_SEARCH_CACHE: dict[
    Path,
    tuple[tuple[int, int, int, int], tuple[tuple[str, str], ...]],
] = {}


def _load_company_registry_rows(
    registry_path: Path,
) -> tuple[tuple[str, str], ...] | None:
    """依檔案 stat 簽章快取 companies.csv 代號與名稱，檔改動即失效重讀。"""

    try:
        resolved = registry_path.resolve()
        info = resolved.stat()
    except OSError:
        return None
    signature = (int(info.st_dev), int(info.st_ino), int(info.st_size), int(info.st_mtime_ns))
    cached = _COMPANY_REGISTRY_SEARCH_CACHE.get(resolved)
    if cached is not None and cached[0] == signature:
        return cached[1]
    try:
        rows = csv.DictReader(resolved.read_text(encoding="utf-8-sig").splitlines())
        entries = tuple(
            (
                str(row.get("stock_id") or "").strip(),
                str(row.get("stock_name") or "").strip(),
            )
            for row in rows
        )
    except (OSError, UnicodeError, csv.Error):
        return None
    _COMPANY_REGISTRY_SEARCH_CACHE[resolved] = (signature, entries)
    return entries


def _company_registry_search_matches(
    meta_data_dir: object, query: str
) -> tuple[tuple[tuple[str, str], ...], bool] | None:
    """唯讀搜尋 companies.csv 的現況名稱；不查詢行情資料表。"""

    if meta_data_dir is None:
        return None
    entries = _load_company_registry_rows(Path(meta_data_dir) / "companies.csv")
    if entries is None:
        return None
    normalized_query = query.strip().casefold()
    matches: dict[str, set[str]] = {}
    exact_stock_code = False
    for code, name in entries:
        if code.casefold() == normalized_query:
            exact_stock_code = True
        if code and name and normalized_query in name.casefold():
            matches.setdefault(code, set()).add(name)
    return (
        tuple(
            (code, "、".join(sorted(matches[code], key=str.casefold)))
            for code in sorted(matches)
        ),
        exact_stock_code,
    )


def _monthly_revenue_rows_have_visible_chart(
    rows: Sequence[StockFundamentalObservationDTO],
    rendered_groups: Sequence[ResearchVisualGroup],
) -> bool:
    """只在唯一可見月營收柱圖逐列對應原表時收合原表。"""

    column_groups = tuple(group for group in rendered_groups if group.chart_kind == "column")
    if not rows or len(column_groups) != 1:
        return False

    def value_identity(value: Decimal | None) -> Decimal | None:
        return value if isinstance(value, Decimal) and value.is_finite() else None

    table_rows = Counter((row.period, value_identity(row.value)) for row in rows)
    chart_points = Counter(
        (point.label, value_identity(point.value)) for point in column_groups[0].points
    )
    return bool(table_rows) and table_rows == chart_points


class StockReportTableModel(QAbstractTableModel):
    """針對有限 DTO rows 的小型 Qt model，保留完整 tooltip 文字。"""

    def __init__(
        self,
        columns: Sequence[str],
        rows: Sequence[Sequence[str]],
        parent: QWidget | None = None,
        *,
        tooltips: Sequence[Sequence[str]] | None = None,
        numeric_columns: Sequence[int] = (),
        foregrounds: Sequence[Sequence[str | None]] | None = None,
    ) -> None:
        super().__init__(parent)
        self._columns = tuple(columns)
        self._rows = tuple(tuple(str(cell) for cell in row) for row in rows)
        self._tooltips = (
            tuple(tuple(str(cell) for cell in row) for row in tooltips)
            if tooltips is not None
            else ()
        )
        self._numeric_columns = frozenset(int(column) for column in numeric_columns)
        self._foregrounds = (
            tuple(tuple(cell for cell in row) for row in foregrounds)
            if foregrounds is not None
            else ()
        )

    def rowCount(self, parent: QModelIndex = QModelIndex()) -> int:  # noqa: N802
        return 0 if parent.isValid() else len(self._rows)

    def columnCount(self, parent: QModelIndex = QModelIndex()) -> int:  # noqa: N802
        return 0 if parent.isValid() else len(self._columns)

    def data(self, index: QModelIndex, role: int = Qt.DisplayRole) -> Any:
        if not index.isValid() or index.row() >= len(self._rows):
            return None
        row = self._rows[index.row()]
        if index.column() >= len(row):
            return None
        value = row[index.column()]
        if role == Qt.DisplayRole:
            return value
        if role == Qt.ToolTipRole:
            if index.row() < len(self._tooltips):
                tooltip_row = self._tooltips[index.row()]
                if index.column() < len(tooltip_row) and tooltip_row[index.column()]:
                    return tooltip_row[index.column()]
            return value
        if role == Qt.TextAlignmentRole:
            if index.column() in self._numeric_columns:
                return Qt.AlignRight | Qt.AlignVCenter
            return Qt.AlignLeft | Qt.AlignVCenter
        if role == Qt.ForegroundRole and index.row() < len(self._foregrounds):
            fg_row = self._foregrounds[index.row()]
            if index.column() < len(fg_row) and fg_row[index.column()]:
                return QColor(str(fg_row[index.column()]))
        return None

    def headerData(
        self,
        section: int,
        orientation: Qt.Orientation,
        role: int = Qt.DisplayRole,
    ) -> Any:
        if role != Qt.DisplayRole:
            return None
        if orientation == Qt.Horizontal and section < len(self._columns):
            return self._columns[section]
        if orientation == Qt.Vertical:
            return str(section + 1)
        return None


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


class StockResearchReportView(QWidget):
    """報告內容本體，可被非模態 QDialog 或測試直接使用。"""

    reportLoaded = Signal(object)
    reportFailed = Signal(str)
    activeStockChanged = Signal(str)
    activeContextChanged = Signal(object)
    returnRequested = Signal()
    createAnalysisRequested = Signal(str)
    rankBookmarkRequested = Signal(object)
    latestResearchRequested = Signal(object)
    sourceBrokerRequested = Signal(object)
    readyToClose = Signal()
    personalH20Requested = Signal(object)

    def __init__(
        self,
        service: StockResearchReportReadService,
        context: ResearchStockContextDTO | None = None,
        *,
        stock_codes: Sequence[str] = (),
        parent: QWidget | None = None,
        presentation_service: DecisionPresentationService | None = None,
        saved_snapshot_only: bool = False,
    ) -> None:
        super().__init__(parent)
        self.service = service
        self._saved_snapshot_only = saved_snapshot_only
        self._saved_projection_snapshot: StockResearchReportProjectionSnapshot | None = None
        self._completed_report_request_id: int | None = None
        self.context = context
        self.research_bookmark_context_resolver: Callable[
            [ResearchStockContextDTO, str], ResearchStockContextDTO | None
        ] | None = None
        self.theme_member_context_resolver: Callable[
            [ResearchStockContextDTO, str], ResearchStockContextDTO | None
        ] | None = None
        self.presentation_service = presentation_service or DecisionPresentationService()
        self.stock_codes = tuple(str(code).strip() for code in stock_codes if str(code).strip())
        self._request_id = 0
        self._active_code = ""
        self._active_worker: TaskWorker | None = None
        self._workers: set[TaskWorker] = set()
        self._closing = False
        self._loaded_report: StockResearchReportDTO | None = None
        self._loaded_context_identity: tuple[str, ...] | None = None
        self._loaded_request_context: ResearchStockContextDTO | None = None
        self._saved_decision_context: ResearchStockContextDTO | None = None
        self._rendered_report_tabs: set[str] = set()
        self._page_warmup = QTimer(self)
        self._page_warmup.setSingleShot(True)
        self._page_warmup.setInterval(300)
        self._page_warmup.timeout.connect(self._prepare_next_report_tab)
        self._chart_render_serial = 0
        self._chart_marker_candidates: tuple[StockChartMarkerDTO, ...] = ()
        self._chart_marker_identities: tuple[StockChartMarkerIdentityDTO, ...] = ()
        self._chart_marker_reader: StockResearchChartMarkerReader | None = None
        self._chart_marker_read_request: StockChartMarkerReadRequest | None = None
        self._chart_marker_diagnostics: tuple[str, ...] = ()
        self._chart_viewport = ChartViewportState()
        self._chart_widget: StockPriceChartWidget | LightweightStockChartWidget | None = None
        self._chart_history_worker: TaskWorker | None = None
        self._chart_history_projection: StockChartHistoryProjection | None = None
        self._chart_history_request_id: int | None = None
        self._chart_history_error = ""
        self._extended_chart_history_cache: dict[tuple[str, str], StockChartHistoryProjection] = {}
        # 一般最新查詢（explicit_latest_stock_research）的記憶體 LRU 快取，避免在側欄快切同股時重跑 SQLite
        self._general_report_cache: OrderedDict[
            tuple[str, tuple[str, ...]], tuple[float, StockResearchReportDTO]
        ] = OrderedDict()
        self._general_report_cache_max_entries = 8
        self._general_report_cache_ttl_seconds = 180.0
        self._selected_price_window = "6M"
        self._summary_question_full_text: dict[str, str] = {}
        self._responsive_summary_timer = QTimer(self)
        self._responsive_summary_timer.setSingleShot(True)
        self._responsive_summary_timer.timeout.connect(self._arrange_responsive_summary)
        self._setup_ui()
        if context is not None and context.stock_code:
            self.set_context(context)

    def minimumSizeHint(self) -> Any:  # noqa: N802 - Qt override
        return QSize(320, 0)

    def _setup_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(12, 12, 12, 12)
        root.setSpacing(8)

        self.search_panel = QWidget(self)
        self.search_panel.setObjectName("stockResearchSearchPanel")
        search_row = QHBoxLayout(self.search_panel)
        search_row.setContentsMargins(0, 0, 0, 0)
        search_row.setSpacing(4)
        self.stock_search = QLineEdit(self.search_panel)
        self.stock_search.setClearButtonEnabled(True)
        self.stock_search.setObjectName("stockResearchSearch")
        self.stock_search.setPlaceholderText("輸入股票代號或公司名稱，例如 2330／台積電")
        self.stock_search.setMaxLength(64)
        self.stock_search.setAccessibleName("搜尋股票代號或公司名稱")
        self.stock_search.setToolTip("輸入股票代號或公司名稱後按 Enter，或按「載入個股報告」。")
        self.stock_search.returnPressed.connect(self._load_from_search)
        search_row.addWidget(self.stock_search, 1)

        self.load_button = QPushButton("載入個股報告", self.search_panel)
        self.load_button.setProperty("variant", "primary")
        self.load_button.setAccessibleName("載入個股研究報告")
        self.load_button.clicked.connect(self._load_from_search)
        search_row.addWidget(self.load_button)
        self.reload_button = QPushButton("重新載入", self.search_panel)
        self.reload_button.setAccessibleName("重新讀取目前個股報告")
        self.reload_button.clicked.connect(self._reload)
        root.addWidget(self.search_panel)
        self._search_row = search_row

        self._navigation_row_widget = QWidget(self)
        self._navigation_row_widget.setObjectName("stockResearchCompactActions")
        self._navigation_row_widget.setStyleSheet(
            "QPushButton { padding: 1px 7px; min-height: 19px; font-size: 9pt; } "
            "QToolButton { padding: 1px 7px; min-height: 19px; font-size: 9pt; }"
        )
        navigation_row = QHBoxLayout(self._navigation_row_widget)
        navigation_row.setContentsMargins(0, 0, 0, 0)
        navigation_row.setSpacing(4)
        self.switch_stock_button = QToolButton(self._navigation_row_widget)
        self.switch_stock_button.setObjectName("stockResearchSwitchStockToggle")
        self.switch_stock_button.setText("切換股票")
        self.switch_stock_button.setAccessibleName("展開搜尋欄以切換股票")
        self.switch_stock_button.setCheckable(True)
        self.switch_stock_button.toggled.connect(self._toggle_stock_search)
        self.switch_stock_button.hide()
        navigation_row.addWidget(self.switch_stock_button)
        self.reload_button.setParent(self._navigation_row_widget)
        navigation_row.addWidget(self.reload_button)
        self.previous_button = QPushButton("上一檔", self._navigation_row_widget)
        self.previous_button.setAccessibleName("載入上一檔個股")
        self.previous_button.setToolTip("在來源清單代碼中載入上一檔；沒有清單時停用。")
        self.previous_button.clicked.connect(lambda: self._step_stock(-1))
        navigation_row.addWidget(self.previous_button)
        self.next_button = QPushButton("下一檔", self._navigation_row_widget)
        self.next_button.setAccessibleName("載入下一檔個股")
        self.next_button.setToolTip("在來源清單代碼中載入下一檔；沒有清單時停用。")
        self.next_button.clicked.connect(lambda: self._step_stock(1))
        navigation_row.addWidget(self.next_button)
        self.return_button = QPushButton("返回來源清單", self._navigation_row_widget)
        self.return_button.setAccessibleName("返回原持倉或觀察清單")
        self.return_button.setToolTip("關閉報告並回到原清單；原篩選與選取由來源頁保留。")
        self.return_button.clicked.connect(self._return_to_source)
        navigation_row.addWidget(self.return_button)
        navigation_row.addStretch()
        root.addWidget(self._navigation_row_widget)
        self._navigation_row = navigation_row

        self.identity_label = QLabel("尚未選取股票")
        self.identity_label.setObjectName("stockResearchIdentity")
        self.identity_label.setProperty("role", "page-title")
        self.identity_label.setStyleSheet(
            "QLabel#stockResearchIdentity { font-size: 18pt; font-weight: 700; }"
        )
        self.identity_label.setAccessibleName("個股識別")
        self.identity_quote_row = QWidget(self)
        self.identity_quote_row.setObjectName("stockResearchIdentityQuoteRow")
        self.identity_quote_row.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Maximum)
        self._identity_quote_outer_layout = QVBoxLayout(self.identity_quote_row)
        self._identity_quote_outer_layout.setContentsMargins(0, 0, 0, 0)
        self._identity_quote_outer_layout.setSpacing(4)
        self.identity_quote_layout = QBoxLayout(QBoxLayout.LeftToRight)
        self.identity_quote_layout.setContentsMargins(0, 0, 0, 0)
        self.identity_quote_layout.setSpacing(8)
        self._identity_quote_outer_layout.addLayout(self.identity_quote_layout)
        self._identity_secondary_row = QWidget(self.identity_quote_row)
        self._identity_secondary_row.setObjectName("stockResearchIdentitySecondaryRow")
        self._identity_secondary_layout = QHBoxLayout(self._identity_secondary_row)
        self._identity_secondary_layout.setContentsMargins(0, 0, 0, 0)
        self._identity_secondary_layout.setSpacing(8)
        self._identity_secondary_layout.addStretch(1)
        self._identity_secondary_row.hide()
        self._identity_quote_outer_layout.addWidget(self._identity_secondary_row)
        self._realtime_quote_panel: QWidget | None = None
        self._identity_aux_stacked = False
        self._lens_identity_data: object | None = None
        self.identity_quote_layout.addWidget(self.identity_label, 1)
        self.context_scope_badge = QLabel("研究來源待載入｜行情日未知", self.identity_quote_row)
        self.context_scope_badge.setObjectName("stockResearchContextScopeBadge")
        self.context_scope_badge.setTextFormat(Qt.TextFormat.PlainText)
        self.context_scope_badge.setWordWrap(True)
        self.context_scope_badge.setStyleSheet(
            f"color: {MIDNIGHT_ANALYST.text_secondary}; background: {MIDNIGHT_ANALYST.surface_2}; "
            f"border: 1px solid {MIDNIGHT_ANALYST.border}; border-radius: 5px; "
            "padding: 2px 8px; font-size: 8.5pt; font-weight: 600;"
        )
        self.identity_quote_layout.addWidget(self.context_scope_badge, 0, Qt.AlignmentFlag.AlignVCenter)
        self.quote_panel = QWidget(self.identity_quote_row)
        self.quote_panel.setObjectName("stockResearchQuotePanel")
        self.quote_panel.setSizePolicy(QSizePolicy.Policy.Minimum, QSizePolicy.Policy.Fixed)
        quote_layout = QVBoxLayout(self.quote_panel)
        quote_layout.setContentsMargins(0, 0, 0, 0)
        quote_layout.setSpacing(0)
        self.quote_close_label = QLabel("收盤 未知 TWD", self.quote_panel)
        self.quote_close_label.setObjectName("stockResearchQuoteClose")
        self.quote_close_label.setStyleSheet(
            "QLabel#stockResearchQuoteClose { font-size: 22pt; font-weight: 700; }"
        )
        self.quote_close_label.setAccessibleName("原報告收盤價")
        self.quote_summary_label = QLabel("漲跌 未知 TWD｜行情日 未知", self.quote_panel)
        self.quote_summary_label.setObjectName("stockResearchQuoteSummary")
        self.quote_summary_label.setTextFormat(Qt.TextFormat.RichText)
        self.quote_summary_label.setStyleSheet(self._quote_summary_stylesheet(MIDNIGHT_ANALYST.market_flat))
        self.quote_summary_label.setAccessibleName("原報告價格、漲跌與行情日")
        self.quote_summary_label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self.quote_summary_label.setWordWrap(False)
        self._quote_summary_plain_text = "漲跌 未知 TWD｜行情日 未知"
        self.quote_close_label.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        self.quote_summary_label.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        quote_layout.addWidget(self.quote_close_label)
        quote_layout.addWidget(self.quote_summary_label)
        self.identity_quote_layout.addWidget(self.quote_panel)
        root.addWidget(self.identity_quote_row)

        self.detail_tabs: QTabWidget | None = None
        self._flow_details_toggle: QToolButton | None = None
        self._pending_flow_detail_tab: str | None = None
        self.source_broker_button = QPushButton("以題材來源日查看券商分點", self)
        self.source_broker_button.setObjectName("stockResearchSourceBroker")
        self.source_broker_button.setToolTip(
            "使用已選題材版本的資料日，開啟相同股票的分點研究。"
            "分點涵蓋與資料可得時間須另行判讀。"
        )
        self.source_broker_button.clicked.connect(self._request_source_broker)
        self.source_broker_button.setEnabled(False)
        self.source_broker_button.hide()
        root.addWidget(self.source_broker_button, 0, Qt.AlignmentFlag.AlignLeft)
        self.activeContextChanged.connect(self._sync_source_broker)

        self._product_layout_enabled = False
        self._suppress_shell_duplicate_nav = False
        self.section_navigation_row = QWidget(self)
        section_navigation_layout = QHBoxLayout(self.section_navigation_row)
        section_navigation_layout.setContentsMargins(0, 0, 0, 0)
        self.section_navigation_row.setStyleSheet(
            "QPushButton, QToolButton { padding: 1px 7px; min-height: 19px; font-size: 9pt; } "
            "QComboBox { padding: 1px 6px; min-height: 19px; font-size: 9pt; }"
        )
        section_navigation_layout.addWidget(QLabel("研究章節", self.section_navigation_row))
        self.section_selector = QComboBox(self.section_navigation_row)
        self.section_selector.setObjectName("stockResearchSectionSelector")
        self.section_selector.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToContents)
        self.section_selector.setAccessibleName("個股研究章節選擇")
        self._section_pill_buttons: dict[str, QPushButton] = {}
        self._section_pill_bar = QWidget(self.section_navigation_row)
        self._section_pill_bar.setObjectName("stockResearchSectionPillBar")
        self._section_pill_bar.setMinimumWidth(0)
        self._section_pill_bar.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)
        pill_layout = QHBoxLayout(self._section_pill_bar)
        pill_layout.setContentsMargins(0, 0, 0, 0)
        pill_layout.setSpacing(6)
        section_specs = (
            ("summary", "① 摘要與五問"),
            ("price", "② 價格與技術"),
            ("fundamental", "③ 基本面與營收"),
            ("flows", "④ 籌碼與事件"),
            ("position", "⑤ 持倉與退出"),
            ("decision", "⑥ 策略／ML與稽核"),
        )
        for key, title in section_specs:
            self.section_selector.addItem(title, key)
            pill = QPushButton(title, self._section_pill_bar)
            pill.setObjectName(f"stockResearchSectionPill_{key}")
            pill.setCheckable(True)
            pill.setStyleSheet(
                f"QPushButton {{ background: {MIDNIGHT_ANALYST.surface_2}; color: {MIDNIGHT_ANALYST.text_secondary}; "
                f"border: 1px solid {MIDNIGHT_ANALYST.border}; border-radius: 12px; padding: 3px 11px; font-size: 9pt; }}"
                f"QPushButton:hover {{ border-color: {MIDNIGHT_ANALYST.accent}; color: {MIDNIGHT_ANALYST.text_primary}; }}"
                f"QPushButton:checked {{ background: {MIDNIGHT_ANALYST.surface_3}; color: {MIDNIGHT_ANALYST.text_primary}; "
                f"border: 1.5px solid {MIDNIGHT_ANALYST.accent}; font-weight: 700; }}"
            )
            pill.clicked.connect(lambda _c=False, k=key: self.focus_section(k))
            self._section_pill_buttons[key] = pill
            pill_layout.addWidget(pill)
        pill_layout.addStretch(1)
        self.section_selector.currentIndexChanged.connect(
            self._select_section_from_combo
        )
        section_navigation_layout.addWidget(self.section_selector, 0)
        section_navigation_layout.addWidget(self._section_pill_bar, 1)
        self._section_pill_bar.hide()
        self.main_chart_button = QPushButton("主圖", self.section_navigation_row)
        self.main_chart_button.setObjectName("stockResearchMainChartShortcut")
        self.main_chart_button.setAccessibleName("定位個股研究主圖")
        self.main_chart_button.clicked.connect(
            lambda: self.focus_section("main_chart")
        )
        section_navigation_layout.addWidget(self.main_chart_button)
        self.section_navigation_row.hide()
        root.addWidget(self.section_navigation_row)

        self.query_as_of_label = QLabel("本次研究查詢日（as_of）：尚未載入")
        self.query_as_of_label.setObjectName("stockResearchQueryAsOf")
        self.query_as_of_label.setAccessibleName("本次研究查詢日")
        self.query_as_of_label.setWordWrap(True)
        self.query_as_of_label.setStyleSheet(
            f"color: {MIDNIGHT_ANALYST.text_secondary}; font-size: 11px;"
        )

        self.context_path_label = QLabel("研究路徑：" + format_research_workflow_path())
        self.context_path_label.setWordWrap(True)
        self.context_path_label.setTextInteractionFlags(Qt.TextSelectableByMouse)
        self.context_path_label.setAccessibleName("個股研究來源脈絡")
        self.context_path_label.setStyleSheet(
            f"color: {MIDNIGHT_ANALYST.text_secondary}; font-size: 11px;"
        )
        self.header_details = QWidget(self)
        header_details_layout = QVBoxLayout(self.header_details)
        header_details_layout.setContentsMargins(0, 0, 0, 0)
        header_details_layout.addWidget(self.query_as_of_label)
        header_details_layout.addWidget(self.context_path_label)
        self.header_details_toggle = QToolButton(self)
        self.header_details_toggle.setObjectName("stockResearchHeaderDetailsToggle")
        self.header_details_toggle.setText("來源與研究日期明細（展開）")
        self.header_details_toggle.setCheckable(True)
        self.header_details_toggle.setStyleSheet(
            "QToolButton { padding: 1px 6px; min-height: 18px; font-size: 9pt; }"
        )
        self.header_details_toggle.setAccessibleName("展開來源與研究日期明細")
        self.header_details_toggle.toggled.connect(self.header_details.setVisible)
        self.header_details.hide()

        self.screener_origin_notice = QLabel("")
        self.screener_origin_notice.setObjectName("stockResearchScreenerOriginNotice")
        self.screener_origin_notice.setAccessibleName("選股來源與目前個股資料的差異")
        self.screener_origin_notice.setWordWrap(True)
        self.screener_origin_notice.setTextInteractionFlags(Qt.TextSelectableByMouse)
        self.screener_origin_notice.setStyleSheet(
            f"color: {MIDNIGHT_ANALYST.text_primary}; "
            f"background: {MIDNIGHT_ANALYST.surface_2}; "
            f"border: 1px solid {MIDNIGHT_ANALYST.border}; border-radius: 6px; padding: 7px;"
        )
        self.screener_origin_notice.hide()
        root.addWidget(self.screener_origin_notice)

        self.daily_market_research_condition_label = QLabel("")
        self.daily_market_research_condition_label.setObjectName(
            "stockResearchDailyMarketCondition"
        )
        self.daily_market_research_condition_label.setAccessibleName(
            "每日研究快照整體條件與理由"
        )
        self.daily_market_research_condition_label.setWordWrap(True)
        self.daily_market_research_condition_label.setTextInteractionFlags(
            Qt.TextSelectableByMouse
        )
        self.daily_market_research_condition_label.setStyleSheet(
            f"color: {MIDNIGHT_ANALYST.text_primary}; "
            f"background: {MIDNIGHT_ANALYST.surface_2}; "
            f"border: 1px solid {MIDNIGHT_ANALYST.border}; border-radius: 6px; padding: 7px;"
        )
        self.daily_market_research_condition_label.setVisible(False)
        root.addWidget(self.daily_market_research_condition_label)

        self.original_ranking_label = QLabel("")
        self.original_ranking_label.setObjectName("stockResearchOriginalRanking")
        self.original_ranking_label.setAccessibleName("已核驗原始排名來源")
        self.original_ranking_label.setWordWrap(True)
        self.original_ranking_label.setTextInteractionFlags(Qt.TextSelectableByMouse)
        self.original_ranking_label.setStyleSheet(
            f"color: {MIDNIGHT_ANALYST.text_primary}; "
            f"background: {MIDNIGHT_ANALYST.surface_2}; "
            f"border: 1px solid {MIDNIGHT_ANALYST.border}; border-radius: 6px; padding: 7px;"
        )
        self.original_ranking_label.setVisible(False)
        root.addWidget(self.original_ranking_label)

        rank_action_row = QHBoxLayout()
        self.favorite_original_ranking_button = QPushButton("收藏此原排名研究")
        self.favorite_original_ranking_button.setObjectName(
            "favoriteOriginalRankingResearch"
        )
        self.favorite_original_ranking_button.setAccessibleName("收藏此原排名研究")
        self.favorite_original_ranking_button.setToolTip(
            "只收藏目前 context 所指向的原始排名版本，不讀取其他模式或最新排名。"
        )
        self.favorite_original_ranking_button.clicked.connect(
            self.request_rank_bookmark
        )
        self.favorite_original_ranking_button.setVisible(False)
        rank_action_row.addWidget(self.favorite_original_ranking_button)
        self.open_latest_rank_research_button = QPushButton("另開最新研究")
        self.open_latest_rank_research_button.setObjectName(
            "openLatestResearchFromOriginalRanking"
        )
        self.open_latest_rank_research_button.setAccessibleName("另開最新研究")
        self.open_latest_rank_research_button.setToolTip(
            "以新 context 開啟當下個股研究；不變更或覆蓋原保存來源。"
        )
        self.open_latest_rank_research_button.clicked.connect(
            self.request_latest_research
        )
        self.open_latest_rank_research_button.setVisible(False)
        rank_action_row.addWidget(self.open_latest_rank_research_button)
        rank_action_row.addStretch()
        root.addLayout(rank_action_row)
        self._rank_action_row = rank_action_row

        status_row = QHBoxLayout()
        status_row.setContentsMargins(0, 0, 0, 0)
        status_row.setSpacing(6)
        self._status_row = status_row
        self.status_badge = StatusBadge("尚未載入", "info")
        self.status_badge.setObjectName("stockResearchStatusBadge")
        self.status_badge.setAccessibleName("報告讀取狀態")
        status_row.addWidget(self.status_badge)
        self.status_label = QLabel("選取股票後載入既有研究來源。")
        self.status_label.setWordWrap(True)
        self.status_label.setTextInteractionFlags(Qt.TextSelectableByMouse)
        status_row.addWidget(self.status_label, 1)
        status_row.addWidget(self.header_details_toggle)
        status_row.addStretch(1)
        root.addLayout(status_row)
        root.addWidget(self.header_details)

        self.tabs = QTabWidget()
        self.tabs.setObjectName("stockResearchTabs")
        self.tabs.setDocumentMode(True)
        self.tabs.currentChanged.connect(self._on_report_tab_changed)
        root.addWidget(self.tabs, 1)
        self._page_layouts: dict[str, QVBoxLayout] = {}
        self._create_page("summary", "摘要")
        self._create_page("price", "價格／技術")
        self._create_page("fundamental", "基本面／營收財報")
        self._create_page("flows", "籌碼／產業事件")
        self._create_page("position", "持倉／健康狀態／退出分析")
        self._create_page("decision", "Rule／ML／歷史")

        self._summary_values: dict[str, QLabel] = {}
        self._personal_h20_evidence: PersonalH20ProductEvidence | None = None
        self._personal_h20_price_chart_projection: PersonalH20PriceChartProjectionV1 | None = None
        self._personal_h20_price_chart_reason_code: str | None = None
        self._build_summary_shell()
        self._render_context_path()
        QWidget.setTabOrder(self.switch_stock_button, self.stock_search)
        QWidget.setTabOrder(self.stock_search, self.load_button)
        QWidget.setTabOrder(self.load_button, self.reload_button)
        QWidget.setTabOrder(self.reload_button, self.previous_button)
        QWidget.setTabOrder(self.previous_button, self.next_button)
        QWidget.setTabOrder(self.next_button, self.return_button)
        QWidget.setTabOrder(self.return_button, self.section_selector)
        QWidget.setTabOrder(self.section_selector, self.main_chart_button)
        QWidget.setTabOrder(self.main_chart_button, self.tabs)
        self._set_navigation_state()

    def enable_product_layout(self) -> None:
        """以章節選擇器取代報告頁籤列，保留原六個捲動頁與來源內容。"""

        if not self._product_layout_enabled:
            # 合併同一組操作，讓首屏高度留給圖表與證據，不建立第二套導航。
            root = self.layout()
            if root is not None:
                root.setContentsMargins(6, 3, 6, 3)
                root.setSpacing(2)
            # 公司身份與報價同列；窄版會在 resizeEvent 改為直向排列。
            self.identity_label.setWordWrap(True)
            self.identity_label.setMinimumWidth(0)
            self.identity_label.setStyleSheet(
                "QLabel#stockResearchIdentity { font-size: 14.5pt; font-weight: 700; }"
            )
            self.quote_close_label.setStyleSheet(
                "QLabel#stockResearchQuoteClose { font-size: 14.5pt; font-weight: 700; }"
            )
            self.quote_close_label.setWordWrap(False)
            self.quote_close_label.setMinimumWidth(0)
            section_layout = self.section_navigation_row.layout()
            if isinstance(section_layout, QHBoxLayout):
                section_layout.setSpacing(6)
                section_layout.setStretch(section_layout.indexOf(self._section_pill_bar), 1)
                # 將狀態徽章與來源明細切換鈕對齊到同一精簡導航／狀態列，避免空白列浮動占高
                main_chart_idx = section_layout.indexOf(self.main_chart_button)
                if main_chart_idx < 0:
                    main_chart_idx = section_layout.count()
                for badge_widget in (self.status_badge, self.header_details_toggle):
                    self._status_row.removeWidget(badge_widget)
                    badge_widget.setParent(self.section_navigation_row)
                    section_layout.insertWidget(main_chart_idx, badge_widget, 0, Qt.AlignmentFlag.AlignVCenter)
                    main_chart_idx += 1
            self._rank_action_row.removeWidget(self.open_latest_rank_research_button)
            self._navigation_row.addWidget(self.open_latest_rank_research_button)
            QWidget.setTabOrder(self.return_button, self.open_latest_rank_research_button)
            QWidget.setTabOrder(self.open_latest_rank_research_button, self.section_selector)
        self._product_layout_enabled = True
        self.tabs.tabBar().hide()
        self.status_label.hide()
        self.section_navigation_row.show()
        self._sync_stock_search_controls()
        self._arrange_overview()
        if self._loaded_report is not None:
            self._render_overview_chart(self._loaded_report)
        else:
            self.overview_price_group.hide()
            self.overview_price_status_label.setText(
                "尚未載入個股報告。選取股票並載入後，這裡會顯示同來源價格與報酬研究狀態。"
            )
            self.overview_price_status_label.show()
        self._sync_section_selector(self.tabs.currentIndex())

    def resizeEvent(self, event: Any) -> None:  # noqa: N802 - Qt override
        super().resizeEvent(event)
        self._arrange_overview()

    def _arrange_overview(self) -> None:
        if not hasattr(self, "overview_layout"):
            return
        self.overview_layout.setDirection(
            QBoxLayout.TopToBottom if self.width() < 900 else QBoxLayout.LeftToRight
        )
        self._arrange_summary_facets()
        self._arrange_summary_questions()
        self.identity_quote_layout.setDirection(
            QBoxLayout.TopToBottom if self.width() < 640 else QBoxLayout.LeftToRight
        )
        self._arrange_identity_quote_row()
        quote_alignment = (
            Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter
            if self.width() < 640
            else Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter
        )
        self.quote_close_label.setAlignment(quote_alignment)
        self.quote_summary_label.setAlignment(quote_alignment)
        if self._product_layout_enabled:
            pills_width = self._section_pill_bar.sizeHint().width()
            extra_status_w = 0
            if self.status_badge.parentWidget() is self.section_navigation_row:
                extra_status_w = (
                    self.status_badge.sizeHint().width()
                    + self.header_details_toggle.sizeHint().width()
                    + 24
                )
            required = pills_width + self.main_chart_button.sizeHint().width() + extra_status_w + 108
            wide = self.width() >= required
            self._section_pill_bar.setVisible(wide)
            self.section_selector.setVisible(not wide)
        self.quote_summary_label.setWordWrap(self.width() < 640)
        if self.width() < 640:
            self.quote_summary_label.setMinimumWidth(0)
        else:
            # Main 的導覽列會吃掉視窗寬度；保留行情日完整顯示所需空間，
            # 讓次要報價與來源徽章自動換至第二列，而不擠壓個股名稱或裁掉右端。
            self.quote_summary_label.setMinimumWidth(
                self.quote_summary_label.fontMetrics().horizontalAdvance(
                    self._quote_summary_plain_text
                ) + 8
            )
        # Qt 會在此 resizeEvent 後才完成子版面幾何更新；使用視窗持有的 timer，
        # 避免 widget 關閉後仍執行無 owner 的 static singleShot callback。
        self._responsive_summary_timer.start(0)

    def attach_realtime_quote_panel(self, panel: QWidget) -> None:
        """掛載即時盤口卡片並納入自適應雙列排布，避免展開側欄時擠壓股票名稱。"""
        old_parent = panel.parentWidget()
        if old_parent is not None and old_parent is not self.identity_quote_row:
            old_layout = old_parent.layout()
            if old_layout is not None:
                old_layout.removeWidget(panel)
        self.identity_quote_layout.removeWidget(panel)
        if hasattr(self, "_identity_secondary_layout"):
            self._identity_secondary_layout.removeWidget(panel)
        self._realtime_quote_panel = panel
        panel.setParent(self.identity_quote_row)
        panel.installEventFilter(self)
        self._arrange_identity_quote_row(force=True)

    def _resolve_display_stock_name(
        self, report: StockResearchReportDTO | None, code: str
    ) -> str:
        clean_code = str(code or "").strip().upper()
        for candidate in (
            getattr(report, "stock_name", None) if report is not None else None,
            getattr(getattr(report, "market_status", None), "name", None) if report is not None else None,
            getattr(getattr(report, "market_status", None), "stock_name", None) if report is not None else None,
            getattr(self.context, "stock_name", None) if self.context is not None else None,
        ):
            text = str(candidate or "").strip()
            if text and text != clean_code and text != "未提供名稱":
                return text
        lens = getattr(self, "current_lens", None)
        lens_data = getattr(lens, "data", None)
        if lens_data is not None and clean_code:
            if self._lens_identity_data is not lens_data:
                changed_sig = getattr(lens_data, "changed", None)
                if changed_sig is not None:
                    try:
                        changed_sig.connect(self._on_lens_identity_changed)
                        self._lens_identity_data = lens_data
                    except Exception:  # noqa: BLE001
                        pass
            stocks = getattr(lens_data, "stocks", None)
            if isinstance(stocks, dict):
                row = stocks.get(clean_code)
                if isinstance(row, dict):
                    name = str(row.get("name") or "").strip()
                    if name and name != clean_code:
                        return name
        return ""

    def _on_lens_identity_changed(self, _key: str = "") -> None:
        if getattr(self, "_closing", False):
            return
        self._sync_identity_label()

    def _sync_identity_label(self, report: StockResearchReportDTO | None = None) -> None:
        target = report if report is not None else getattr(self, "_loaded_report", None)
        if target is None:
            return
        display_name = self._resolve_display_stock_name(target, target.stock_code)
        self.identity_label.setText(
            f"{target.stock_code} {display_name or '未提供名稱'}｜{target.market}"
            + (f"｜{target.industry}" if target.industry else "")
        )

    def _discover_realtime_quote_panel(self) -> QWidget | None:
        if self._realtime_quote_panel is not None:
            return self._realtime_quote_panel
        known = {
            self.identity_label,
            self.reload_button,
            self.context_scope_badge,
            self.quote_panel,
            self._identity_secondary_row,
        }
        # 直接走訪 identity_quote_row 的直接子元件，避免呼叫 itemAt() 註冊 QWidgetItem wrapper。
        for w in self.identity_quote_row.findChildren(
            QWidget, options=Qt.FindChildOption.FindDirectChildrenOnly
        ):
            if w not in known and self.identity_quote_layout.indexOf(w) >= 0:
                self._realtime_quote_panel = w
                w.installEventFilter(self)
                return w
        return None

    def eventFilter(self, watched: Any, event: Any) -> bool:  # noqa: N802 - Qt override
        if watched is self._realtime_quote_panel and event.type() in (
            QEvent.Type.Show,
            QEvent.Type.Hide,
            QEvent.Type.Resize,
            QEvent.Type.LayoutRequest,
        ):
            self._arrange_identity_quote_row(force=True)
        return super().eventFilter(watched, event)

    def _arrange_identity_quote_row(self, *, force: bool = False) -> None:
        """寬度足夠時單列顯示；否則將即時報價條拉寬置於第二列，並隱藏重複的一般查詢行情日卡片。"""
        if not hasattr(self, "_identity_secondary_row"):
            return
        self._sync_identity_label()
        rt_panel = self._discover_realtime_quote_panel()
        width = self.width()
        # 確保股票名稱於標準寬度維持單行不被拆成多行垂直截斷
        self.identity_label.setWordWrap(width < 640)
        # 一般最新個股查詢已在右側收盤價列明示行情日，不再重複顯示「一般個股查詢｜行情日」卡片；
        # 歷史／保存／釘定來源仍保留徽章以明確區分非最新行情。
        is_redundant_general_badge = bool(
            not self._saved_snapshot_only
            and self.context is not None
            and self.context.source_kind == "explicit_latest_stock_research"
        )
        self.context_scope_badge.setVisible(not is_redundant_general_badge)

        identity_text = self.identity_label.text() or "2330 台積電"
        identity_needed = max(
            240,
            min(360, self.identity_label.fontMetrics().horizontalAdvance(identity_text) + 16),
        )
        reload_w = (
            self.reload_button.sizeHint().width()
            if (self.reload_button.parent() is self.identity_quote_row and not self.reload_button.isHidden())
            else 0
        )
        rt_visible = rt_panel is not None and not rt_panel.isHidden()
        rt_w = max(rt_panel.sizeHint().width(), rt_panel.minimumSizeHint().width()) if rt_visible else 0
        badge_visible = not self.context_scope_badge.isHidden()
        badge_w = self.context_scope_badge.sizeHint().width() if badge_visible else 0
        quote_w = max(
            self.quote_close_label.sizeHint().width(),
            self.quote_summary_label.fontMetrics().horizontalAdvance(self._quote_summary_plain_text) + 12,
        )
        single_row_needed = identity_needed + reload_w + rt_w + badge_w + quote_w + 48
        # 即時報價條在寬度不足單列容納時自動拉寬獨佔第二列（單行精簡 28px）
        should_stack_aux = (rt_visible or badge_visible) and width < single_row_needed

        if not force and should_stack_aux == self._identity_aux_stacked:
            self._identity_secondary_row.setVisible(should_stack_aux and (rt_visible or badge_visible))
            return

        self._identity_aux_stacked = should_stack_aux
        # 先把兩項輔助元件從舊位置卸下，再依目標列放入
        for aux in (rt_panel, self.context_scope_badge):
            if aux is None:
                continue
            self.identity_quote_layout.removeWidget(aux)
            self._identity_secondary_layout.removeWidget(aux)
        # 清理第二列殘留 stretch
        while self._identity_secondary_layout.count():
            item = self._identity_secondary_layout.takeAt(0)
            w = item.widget() if item is not None else None
            del item
            if w is not None:
                w.setParent(self.identity_quote_row)

        if should_stack_aux:
            if rt_panel is not None:
                rt_panel.setParent(self._identity_secondary_row)
                self._identity_secondary_layout.addWidget(rt_panel, 1)
            self.context_scope_badge.setParent(self._identity_secondary_row)
            self._identity_secondary_layout.addWidget(self.context_scope_badge, 0, Qt.AlignmentFlag.AlignVCenter)
            if not rt_visible:
                self._identity_secondary_layout.addStretch(1)
            self._identity_secondary_row.setVisible(rt_visible or badge_visible)
        else:
            quote_idx = self.identity_quote_layout.indexOf(self.quote_panel)
            if quote_idx < 0:
                quote_idx = self.identity_quote_layout.count()
            if rt_panel is not None:
                rt_panel.setParent(self.identity_quote_row)
                self.identity_quote_layout.insertWidget(
                    quote_idx, rt_panel, 1, Qt.AlignmentFlag.AlignVCenter
                )
                quote_idx += 1
            self.context_scope_badge.setParent(self.identity_quote_row)
            self.identity_quote_layout.insertWidget(
                quote_idx, self.context_scope_badge, 0, Qt.AlignmentFlag.AlignVCenter
            )
            self._identity_secondary_row.hide()

    def _arrange_responsive_summary(self) -> None:
        self._arrange_summary_facets()
        self._arrange_summary_questions()

    def _arrange_summary_facets(self) -> None:
        layout = getattr(self, "summary_facets_layout", None)
        if layout is None or not layout.count():
            return
        container = layout.parentWidget()
        available_width = container.width() if container is not None else self.width()
        margins = layout.contentsMargins()
        available_width -= margins.left() + margins.right()
        # 卡片需要足夠空間同時閱讀日期／頻率、品質狀態與原值；含左側標的清單 Rail 於 1280 寬桌面版仍可單列四卡入鏡。
        columns = 4 if available_width >= 1000 else 2 if available_width >= 700 else 1
        if getattr(self, "_summary_facet_columns", None) == columns:
            return
        if container is not None:
            cards = [
                w
                for w in container.findChildren(
                    QWidget, options=Qt.FindChildOption.FindDirectChildrenOnly
                )
                if layout.indexOf(w) >= 0
            ]
            for card in cards:
                layout.removeWidget(card)
        else:
            cards = []
        while layout.count():
            item = layout.takeAt(0)
            w = item.widget() if item is not None else None
            del item
            if w is not None and w not in cards:
                cards.append(w)
        for index, card in enumerate(cards):
            layout.addWidget(card, index // columns, index % columns)
        self._summary_facet_columns = columns

    def _arrange_summary_questions(self) -> None:
        grid = getattr(self, "_summary_question_grid", None)
        labels = getattr(self, "_summary_question_labels", ())
        if grid is None or not labels:
            return
        available_width = self.summary_question_group.width()
        if available_width <= 1:
            available_width = self.summary_focus.width()
        columns = 2 if available_width >= 720 else 1
        if getattr(self, "_summary_question_columns", None) == columns:
            return
        for label in labels:
            grid.removeWidget(label)
        while grid.count():
            item = grid.takeAt(0)
            del item
        for index, label in enumerate(labels):
            grid.addWidget(label, index // columns, index % columns)
        grid.setColumnStretch(0, 1)
        grid.setColumnStretch(1, 1 if columns == 2 else 0)
        self._summary_question_columns = columns

    def _set_quote_summary(
        self,
        close_text: str,
        change_text: str,
        data_date: str,
        *,
        change: Decimal | None = None,
        source_id: str = "",
        available_at: str = "",
        quality: str = "",
    ) -> None:
        """展示報告原行情值；來源與可得時間保留在可存取描述及提示中。"""
        close_label = f"收盤 {close_text} TWD"
        detail_label = f"漲跌 {change_text} TWD｜行情日 {data_date or '未知'}"
        provenance = (
            f"來源：{source_id or '未提供'}｜可得時間：{available_at or '未提供'}｜"
            f"品質：{quality or '未提供'}"
        )
        # 同頁並列本機快覽時，明確區分原報告與更新後的行情。
        lens = getattr(self, "current_lens", None)
        show_origin = lens is not None and self.context is not None and (
            self.context.source_kind == "explicit_latest_stock_research"
        )
        if show_origin:
            close_label = "報告未提供收盤價" if close_text == "未知" else f"報告{close_label}"
        self.quote_close_label.setText(close_label)
        color = MIDNIGHT_ANALYST.market_flat
        if isinstance(change, Decimal) and change.is_finite():
            if change > 0:
                color = MIDNIGHT_ANALYST.market_up
            elif change < 0:
                color = MIDNIGHT_ANALYST.market_down
        change_phrase = f"漲跌 {change_text} TWD"
        date_phrase = f"｜行情日 {data_date or '未知'}"
        if show_origin and close_text == change_text == "未知" and data_date in ("", "未知"):
            change_phrase, date_phrase = "行情請見摘要中的本機現況", ""
        self.quote_summary_label.setText(
            f'<span style="color: {color};">{html_escape(change_phrase)}</span>'
            f'<span style="color: {MIDNIGHT_ANALYST.market_flat};">'
            f"{html_escape(date_phrase)}</span>"
        )
        self._quote_summary_plain_text = f"{change_phrase}{date_phrase}"
        self.quote_summary_label.setStyleSheet(
            self._quote_summary_stylesheet(MIDNIGHT_ANALYST.market_flat)
        )
        full_description = f"{close_label}｜{detail_label}｜{provenance}"
        self.quote_close_label.setAccessibleDescription(full_description)
        self.quote_summary_label.setAccessibleDescription(full_description)
        self.quote_panel.setToolTip(full_description)
        self._arrange_overview()

    @staticmethod
    def _quote_summary_stylesheet(color: str) -> str:
        return (
            "QLabel#stockResearchQuoteSummary { font-size: 11pt; font-weight: 600; "
            f"color: {color}; }}"
        )

    def set_shell_duplicate_nav_suppressed(self, suppressed: bool) -> None:
        """外層殼層麵包屑已顯示返回與全域查找時，隱藏頁內重複按鈕。"""
        if self._suppress_shell_duplicate_nav == suppressed:
            return
        self._suppress_shell_duplicate_nav = suppressed
        self._sync_stock_search_controls()
        self._set_navigation_state()

    def _toggle_stock_search(self, expanded: bool) -> None:
        self.search_panel.setVisible(expanded)
        self.switch_stock_button.setText("收合搜尋欄" if expanded else "切換股票")
        self.switch_stock_button.setAccessibleName(
            "收合股票搜尋欄" if expanded else "展開搜尋欄以切換股票"
        )

    def _sync_stock_search_controls(self) -> None:
        compact = self._product_layout_enabled and bool(self._active_code)
        suppressed = self._suppress_shell_duplicate_nav
        self.switch_stock_button.setVisible(compact and not suppressed)
        if suppressed:
            self.switch_stock_button.setChecked(False)
            self.search_panel.hide()
            return
        if compact:
            self.search_panel.setVisible(self.switch_stock_button.isChecked())
        else:
            blocker = QSignalBlocker(self.switch_stock_button)
            self.switch_stock_button.setChecked(False)
            del blocker
            self._toggle_stock_search(False)
            self.search_panel.show()

    def _render_overview_chart(self, report: StockResearchReportDTO) -> None:
        """首屏沿用同股、同日期、同來源投影；不啟動讀取或重算金融資料。"""
        if not self._product_layout_enabled:
            return
        version_identity = self._overview_version_identity()
        self.overview_price_group.setTitle("價格走勢｜本報告價格資料")
        projection = project_stock_chart_payload(
            report,
            cutoff_date=_stock_chart_cutoff_date(report, self._loaded_request_context),
            expected_stock_code=self._active_code or report.stock_code,
            expected_source_context=_stock_chart_expected_source_context(
                self._loaded_request_context
            ),
        )
        payload = projection.payload
        if projection.status == "rejected" or payload is None:
            if self.overview_chart is not None:
                self.overview_chart.hide()
            self.overview_chart_caption.setText(
                "來源或日期核對失敗；不顯示其他版本價格。請查看價格與技術章節。"
            )
            self.overview_price_group.hide()
            self.overview_price_status_label.setText(
                self.overview_chart_caption.text() + "\n" + self.overview_return_label.text()
            )
            self.overview_price_status_label.show()
            return

        if not payload.price_points:
            if self.overview_chart is not None:
                self.overview_chart.hide()
            self.overview_chart_caption.setText(
                "這份研究沒有可核驗價格；不借用最新行情補圖。"
            )
            self.overview_price_group.hide()
            self.overview_price_status_label.setText(
                self.overview_chart_caption.text() + "\n" + self.overview_return_label.text()
            )
            self.overview_price_status_label.show()
            return
        try:
            if self.overview_chart is None:
                chart = StockPriceChartWidget()
                chart.setMinimumHeight(320)
                chart.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
                chart.setObjectName("stockResearchOverviewChart")
                self._overview_price_layout.insertWidget(1, chart, 1)
                self.overview_chart = chart

            verified_tech_lines = _verified_chart_technical_lines(report, payload.technical_lines)
            if not hasattr(self, "_overview_window_bar"):
                bar_row = QHBoxLayout()
                bar_row.setContentsMargins(0, 0, 0, 0)
                bar_row.setSpacing(4)
                self._overview_window_group = QButtonGroup(self)
                self._overview_window_group.setExclusive(True)
                self._overview_window_group.buttonClicked.connect(
                    lambda button: self._apply_overview_window(button.text())
                )
                self._overview_window_buttons: dict[str, QPushButton] = {}
                for win_key in ("3M", "6M", "1Y", "3Y", "ALL"):
                    btn = QPushButton(win_key, self.overview_price_group)
                    btn.setObjectName(f"stockResearchOverviewWindow_{win_key}")
                    btn.setCheckable(True)
                    btn.setFixedHeight(22)
                    btn.setChecked(win_key == "6M")
                    btn.setStyleSheet(
                        f"QPushButton {{ padding: 1px 8px; font-size: 8.5pt; border-radius: 10px; "
                        f"color: {MIDNIGHT_ANALYST.text_secondary}; background: {MIDNIGHT_ANALYST.surface_2}; }}"
                        f"QPushButton:checked {{ color: {MIDNIGHT_ANALYST.text_primary}; "
                        f"background: {MIDNIGHT_ANALYST.accent}; font-weight: 700; }}"
                    )
                    self._overview_window_group.addButton(btn)
                    self._overview_window_buttons[win_key] = btn
                    bar_row.addWidget(btn)
                bar_row.addStretch(1)
                self._overview_window_bar = bar_row
                self._overview_price_layout.insertLayout(0, bar_row)

            def _apply_overview_window(win_key: str, *, _payload=payload, _tech=verified_tech_lines, _rep=report) -> None:
                if self.overview_chart is None:
                    return
                sliced = _slice_points_for_window(_payload.price_points, win_key)
                display_pts, is_weekly = _aggregate_weekly_price_points(sliced)
                self.overview_chart.set_points(display_pts)
                self.overview_chart.set_weekly_aggregated(is_weekly)
                self.overview_chart.set_technical_lines(_tech)
                freq_txt = "週線彙總" if is_weekly else "日線"
                ctx_txt = f"研究脈絡：{self._overview_version_identity()}"
                if display_pts:
                    self.overview_chart_caption.setText(
                        f"{display_pts[0].data_date} 至 {display_pts[-1].data_date}（{len(display_pts)} 根{freq_txt}）｜{ctx_txt}"
                    )
                else:
                    self.overview_chart_caption.setText("無可繪製價格資料")

            self._apply_overview_window = _apply_overview_window
            active_win = next((k for k, b in self._overview_window_buttons.items() if b.isChecked()), "6M")
            _apply_overview_window(active_win)
            preview_points = _slice_points_for_window(payload.price_points, active_win)
        except Exception:
            if self.overview_chart is not None:
                self.overview_chart.hide()
            self.overview_chart_caption.setText(
                "圖表目前無法呈現；請到價格與技術章節查看同來源精確價格表。"
            )
            self.overview_price_group.hide()
            self.overview_price_status_label.setText(
                self.overview_chart_caption.text() + "\n" + self.overview_return_label.text()
            )
            self.overview_price_status_label.show()
            return
        self.overview_chart.show()
        self.overview_price_status_label.hide()
        self.overview_price_group.show()
        price_source_summary = _stock_chart_price_source_summary(
            report, payload, points=preview_points
        )
        research_context = f"研究脈絡：{version_identity}"
        disclaimer_tip = (
            f"{research_context}。{price_source_summary}。\n"
            "歷史價格不是即時報價；圖表僅供視覺化研究，完整歷史與指標見「開啟完整圖表」。"
        )
        self.overview_chart_caption.setToolTip(disclaimer_tip)
        chart_source_accessible = (
            f"{research_context}。{price_source_summary}。"
            "工程核對詳情："
            f"price_source_status={payload.price_source_status or 'unknown'}；"
            f"price_hash_status={payload.price_hash_status or 'unknown'}；"
            f"price_availability_status={payload.price_availability_status or 'unknown'}。"
            "價格列精確指紋可由價格明細資料列提示查閱。"
        )
        self.overview_chart.setToolTip(
            self.overview_chart.toolTip() + "\n" + chart_source_accessible
        )
        self.overview_chart.setAccessibleDescription(
            self.overview_chart.accessibleDescription() + " " + chart_source_accessible
        )

    def _overview_version_identity(self) -> str:
        """只用已載入的研究脈絡標示摘要圖版本，身份不足時保持未知。"""

        context = self._loaded_request_context or self.context
        source_kind = str(getattr(context, "source_kind", "") or "")
        if self._saved_snapshot_only:
            return "已保存報告版本"
        if source_kind == "industry_theme_snapshot":
            return "題材版本"
        if source_kind == "explicit_latest_stock_research":
            return "目前一般個股研究"
        if source_kind in {"official_revenue_saved_selection", "official_price_saved_selection"}:
            return "目前一般個股研究（非原選股版本行情）"
        if context is None or not source_kind:
            return "原研究版本未知"
        source_label = str(getattr(context, "source_label", "") or "").strip()
        if source_label:
            return f"原研究來源：{_bounded_display_label(source_label)}"
        return "原研究版本未知"

    @property
    def loaded_request_context(self) -> ResearchStockContextDTO | None:
        return self._loaded_request_context

    def current_flow_detail_tab(self) -> str | None:
        """回傳籌碼頁目前啟用的內部子分頁標題，供跨頁返回還原。"""
        tabs = getattr(self, "detail_tabs", None)
        if tabs is None or tabs.currentIndex() < 0:
            return getattr(self, "_pending_flow_detail_tab", None)
        return tabs.tabText(tabs.currentIndex())

    def _select_flow_detail_tab(self, detail_tab: str | None) -> bool:
        tabs = getattr(self, "detail_tabs", None)
        target = str(detail_tab or "").strip()
        if tabs is None or not target:
            return False
        matched_index = -1
        for idx in range(tabs.count()):
            if tabs.tabText(idx) == target:
                matched_index = idx
                break
        if matched_index < 0:
            for idx in range(tabs.count()):
                if target in tabs.tabText(idx) or tabs.tabText(idx) in target:
                    matched_index = idx
                    break
        if matched_index < 0:
            return False
        tabs.setCurrentIndex(matched_index)
        toggle = getattr(self, "_flow_details_toggle", None)
        if toggle is not None and toggle.isCheckable() and not toggle.isChecked():
            toggle.setChecked(True)
        return True

    def focus_section(self, key: str, *, detail_tab: str | None = None) -> bool:
        """切到既有報告章節；main_chart 另定位同頁主圖，flows／chips 可指定內部子分頁。"""

        aliases = {
            "summary": "summary",
            "price": "price",
            "main_chart": "price",
            "fundamental": "fundamental",
            "flows": "flows",
            "chips": "flows",
            "position": "position",
            "decision": "decision",
        }
        section = aliases.get(key)
        keys = ("summary", "price", "fundamental", "flows", "position", "decision")
        if section is None:
            return False
        index = keys.index(section)
        if index >= self.tabs.count():
            return False
        self.tabs.setCurrentIndex(index)
        if section == "flows" and detail_tab is not None:
            clean_tab = str(detail_tab).strip()
            if clean_tab:
                if not self._select_flow_detail_tab(clean_tab):
                    self._pending_flow_detail_tab = clean_tab
                else:
                    self._pending_flow_detail_tab = None
        if key == "main_chart":
            scroll = self.tabs.widget(index)
            if isinstance(scroll, QScrollArea) and self._chart_widget is not None:
                scroll.ensureWidgetVisible(self._chart_widget)
        return True

    def _select_section_from_combo(self, index: int) -> None:
        if index < 0:
            return
        key = self.section_selector.itemData(index)
        self.focus_section(str(key))

    def _sync_section_selector(self, index: int) -> None:
        if not self._product_layout_enabled or index < 0:
            return
        blocker = QSignalBlocker(self.section_selector)
        self.section_selector.setCurrentIndex(index)
        del blocker
        active_key = str(self.section_selector.itemData(index) or "")
        for key, pill in getattr(self, "_section_pill_buttons", {}).items():
            pill_blocker = QSignalBlocker(pill)
            pill.setChecked(key == active_key)
            del pill_blocker

    def _create_page(self, page_id: str, title: str) -> None:
        inner = QWidget()
        inner.setObjectName(f"stockResearchPage_{page_id}")
        layout = QVBoxLayout(inner)
        layout.setContentsMargins(4, 4, 4, 4)
        layout.setSpacing(10)
        set_scroll_content_constraints(inner, horizontal_scroll=True)
        layout.addStretch()
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.NoFrame)
        scroll.setVerticalScrollBarPolicy(Qt.ScrollBarAsNeeded)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAsNeeded)
        scroll.setMinimumSize(0, 0)
        scroll.setObjectName(f"stockResearchScroll_{page_id}")
        scroll.setWidget(inner)
        bind_scroll_area_viewport_width(scroll, inner)
        scroll.setAccessibleName(f"{title}內容")
        self.tabs.addTab(scroll, title)
        self._page_layouts[page_id] = layout

    def _build_summary_shell(self) -> None:
        layout = self._page_layouts["summary"]
        self._remove_all_content(layout)
        self.summary_focus = V5ResearchSummary("研究結論與下一步", compact=False)
        self.summary_focus.setAccessibleName("個股研究日常摘要")
        self.summary_focus.setToolTip(
            "摘要只整理報告 DTO 已提供的證據；完整來源、代碼與歷史請開啟進階內容。"
        )
        self.summary_focus.layout().setSpacing(3)
        self.summary_focus.layout().setContentsMargins(6, 5, 6, 5)
        for label in (
            self.summary_focus.conclusion_label, self.summary_focus.evidence_label,
            self.summary_focus.change_label, self.summary_focus.risk_label,
            self.summary_focus.sufficiency_label, self.summary_focus.reasons_label,
            self.summary_focus.next_step_label,
        ):
            label.setTextFormat(Qt.TextFormat.PlainText)
            label.setStyleSheet(f"color: {MIDNIGHT_ANALYST.text_primary}; font-size: 9.5pt;")
        for label in (
            self.summary_focus.evidence_label,
            self.summary_focus.risk_label,
            self.summary_focus.change_label,
            self.summary_focus.sufficiency_label,
        ):
            label.setMinimumWidth(0)
            label.setStyleSheet(
                f"color: {MIDNIGHT_ANALYST.text_primary}; background: {MIDNIGHT_ANALYST.surface_2}; "
                f"border: 1px solid {MIDNIGHT_ANALYST.border_subtle}; border-radius: {MIDNIGHT_ANALYST.radius_sm}px; "
                "padding: 4px 7px; font-size: 9pt;"
            )
        self.summary_focus.risk_label.setStyleSheet(
            f"color: {MIDNIGHT_ANALYST.text_primary}; background: {MIDNIGHT_ANALYST.surface_2}; "
            f"border: 1px solid {MIDNIGHT_ANALYST.border_subtle}; "
            f"border-radius: {MIDNIGHT_ANALYST.radius_sm}px; padding: 4px 7px; font-size: 9pt;"
        )
        self.summary_focus.conclusion_label.setStyleSheet(
            f"color: {MIDNIGHT_ANALYST.text_primary}; background: {MIDNIGHT_ANALYST.surface_2}; "
            f"border: 1px solid {MIDNIGHT_ANALYST.border}; "
            f"border-radius: {MIDNIGHT_ANALYST.radius_md}px; padding: 6px 9px; font-size: 10.5pt; font-weight: 700;"
        )
        self.summary_focus.next_step_label.setStyleSheet(
            f"color: {MIDNIGHT_ANALYST.accent_hover}; background: {MIDNIGHT_ANALYST.surface_1}; "
            f"border: 1px solid {MIDNIGHT_ANALYST.border_subtle}; "
            f"border-radius: {MIDNIGHT_ANALYST.radius_sm}px; padding: 4px 7px; font-size: 9pt; font-weight: 600;"
        )
        summary_layout = self.summary_focus.layout()
        for label in (
            self.summary_focus.evidence_label, self.summary_focus.change_label,
            self.summary_focus.risk_label, self.summary_focus.sufficiency_label,
            self.summary_focus.reasons_label, self.summary_focus.next_step_label,
        ):
            summary_layout.removeWidget(label)
        self.summary_question_group = QGroupBox("五問摘要")
        self.summary_question_group.setObjectName("stockResearchFiveQuestionEvidence")
        self.summary_question_group.setStyleSheet(
            "QGroupBox#stockResearchFiveQuestionEvidence { background: transparent; border: none; margin-top: 16px; }"
            f"QGroupBox#stockResearchFiveQuestionEvidence::title {{ left: 0px; padding: 0 4px 0 0; background: transparent; color: {MIDNIGHT_ANALYST.text_secondary}; }}"
        )
        question_grid = QGridLayout(self.summary_question_group)
        question_grid.setContentsMargins(4, 3, 4, 3)
        question_grid.setHorizontalSpacing(8)
        question_grid.setVerticalSpacing(3)
        self._summary_question_grid = question_grid
        self._summary_question_labels = (
            self.summary_focus.evidence_label,
            self.summary_focus.risk_label,
            self.summary_focus.change_label,
            self.summary_focus.sufficiency_label,
        )
        self._summary_question_columns = None
        self._arrange_summary_questions()
        summary_layout.addWidget(self.summary_focus.next_step_label)
        summary_layout.addWidget(self.summary_question_group)
        summary_layout.addWidget(self.summary_focus.reasons_label)
        self.summary_questions_toggle = QToolButton()
        self.summary_questions_toggle.setObjectName("stockResearchFiveQuestionsToggle")
        self.summary_questions_toggle.setText("展開五問證據與限制")
        self.summary_questions_toggle.setAccessibleName("展開完整五問證據與限制")
        self.summary_questions_toggle.setCheckable(True)
        self.summary_questions_toggle.setToolTip(
            "卡片內先顯示精簡證據；展開後可閱讀五問的完整證據、變化、風險與限制。"
        )
        self.summary_questions_toggle.toggled.connect(self._toggle_five_question_details)
        self.summary_focus.layout().addWidget(
            self.summary_questions_toggle, 0, Qt.AlignmentFlag.AlignLeft
        )
        self.overview_layout = QBoxLayout(QBoxLayout.LeftToRight)
        self.overview_layout.setSpacing(12)
        self.overview_price_group = QGroupBox("價格走勢｜本報告價格資料")
        self.overview_price_group.setObjectName("stockResearchOverviewPrice")
        overview_price_layout = QVBoxLayout(self.overview_price_group)
        overview_price_layout.setContentsMargins(8, 8, 8, 8)
        overview_price_layout.setSpacing(6)
        self._overview_price_layout = overview_price_layout
        self.overview_chart: StockPriceChartWidget | None = None
        chart_header_row = QHBoxLayout()
        chart_header_row.setContentsMargins(0, 0, 0, 0)
        chart_header_row.setSpacing(8)
        self.overview_chart_caption = self._wrapped_label("尚未載入同來源價格。")
        self.overview_chart_caption.setStyleSheet(f"color: {MIDNIGHT_ANALYST.text_secondary}; font-size: 9pt;")
        chart_header_row.addWidget(self.overview_chart_caption, 1)
        self.overview_open_chart_button = QPushButton("開啟完整圖表")
        self.overview_open_chart_button.setProperty("variant", "secondary")
        self.overview_open_chart_button.setObjectName(
            "stockResearchOverviewOpenFullChart"
        )
        self.overview_open_chart_button.setAccessibleName(
            "從個股研究摘要開啟完整價格與技術圖表"
        )
        self.overview_open_chart_button.setToolTip(
            "切到「價格與技術」並定位完整互動圖；不改變本次研究來源。"
        )
        self.overview_open_chart_button.clicked.connect(
            lambda: self.focus_section("main_chart")
        )
        chart_header_row.addWidget(self.overview_open_chart_button, 0, Qt.AlignmentFlag.AlignTop)
        overview_price_layout.addLayout(chart_header_row)
        self.overview_return_label = self._wrapped_label(
            "報酬研究：尚無可核驗估計；不能判定獲利機率。"
        )
        self.overview_return_label.setObjectName("stockResearchOverviewReturn")
        self.overview_return_label.setStyleSheet(f"color: {MIDNIGHT_ANALYST.text_secondary}; font-size: 9pt;")
        overview_price_layout.addWidget(self.overview_return_label)
        self.overview_price_group.hide()
        self.overview_layout.addWidget(self.overview_price_group, 3)
        self.overview_layout.addWidget(self.summary_focus, 2)
        layout.addLayout(self.overview_layout)
        self.overview_price_status_label = self._wrapped_label(
            "選取股票並載入報告後，這裡會顯示同來源價格狀態。"
        )
        self.overview_price_status_label.setObjectName("stockResearchOverviewPriceStatus")
        self.overview_price_status_label.setTextInteractionFlags(
            Qt.TextInteractionFlag.TextSelectableByMouse
        )
        self.overview_price_status_label.setStyleSheet(
            f"color: {MIDNIGHT_ANALYST.text_secondary}; "
            f"background: {MIDNIGHT_ANALYST.surface_1}; "
            f"border: 1px solid {MIDNIGHT_ANALYST.border}; padding: 8px;"
        )
        self.overview_price_status_label.hide()
        layout.addWidget(self.overview_price_status_label)
        self.summary_facets_heading = QLabel("營收、法人、信用與集保摘要｜日期與品質狀態")
        self.summary_facets_heading.setObjectName("stockResearchSummaryFacetsHeading")
        self.summary_facets_heading.setAccessibleName("四項個股研究資料摘要")
        self.summary_facets_heading.setWordWrap(True)
        self.summary_facets_heading.setStyleSheet(
            f"color: {MIDNIGHT_ANALYST.text_primary}; font-weight: 700; padding: 2px 1px;"
        )
        layout.addWidget(self.summary_facets_heading)
        self.summary_facets_layout = QGridLayout()
        self.summary_facets_layout.setSpacing(6)
        layout.addLayout(self.summary_facets_layout)
        self.summary_saved_advice_label = QLabel("當時保存的推薦判斷：尚未載入。")
        self.summary_saved_advice_label.setObjectName("stockResearchSavedAdviceSummary")
        self.summary_saved_advice_label.setAccessibleName("當時保存的推薦判斷摘要")
        self.summary_saved_advice_label.setWordWrap(True)
        self.summary_saved_advice_label.setTextFormat(Qt.TextFormat.PlainText)
        self.summary_saved_advice_label.setTextInteractionFlags(
            Qt.TextInteractionFlag.TextSelectableByMouse
        )
        self.summary_saved_advice_label.setSizePolicy(
            QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Minimum
        )
        self.summary_saved_advice_label.setMinimumSize(0, 0)
        self.summary_saved_advice_label.setToolTip("")
        layout.addWidget(self.summary_saved_advice_label)
        self.personal_h20_price_chart_group = QGroupBox("原保存 H20 價格圖")
        self.personal_h20_price_chart_group.setObjectName("stockResearchPersonalH20PriceChart")
        h20_chart_layout = QVBoxLayout(self.personal_h20_price_chart_group)
        self.personal_h20_price_chart_status = self._wrapped_label(
            "此來源尚未載入同次核驗的 OHLCV 價格資料。"
        )
        self.personal_h20_price_chart_status.setObjectName(
            "stockResearchPersonalH20PriceChartStatus"
        )
        h20_chart_layout.addWidget(self.personal_h20_price_chart_status)
        # 原保存來源尚未簽發圖表時不建立空圖，避免一般報告的圖表查找命中此空元件。
        self.personal_h20_price_chart_widget: StockPriceChartWidget | None = None
        self.personal_h20_price_table = QTableView()
        self.personal_h20_price_table.setObjectName("stockResearchPersonalH20PriceTable")
        self.personal_h20_price_table.setAccessibleName("原保存 H20 OHLCV 明細")
        apply_financial_table_style(self.personal_h20_price_table)
        self.personal_h20_price_table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.personal_h20_price_table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.personal_h20_price_table.setSelectionMode(QAbstractItemView.SingleSelection)
        ensure_visible_rows(self.personal_h20_price_table, 5)
        self.personal_h20_price_table.setMinimumHeight(180)
        h20_chart_layout.addWidget(self.personal_h20_price_table)
        self.personal_h20_price_chart_group.hide()
        layout.addWidget(self.personal_h20_price_chart_group)
        self.personal_h20_label = QLabel("個人 H20 模型：等待受驗預測")
        self.personal_h20_label.setObjectName("stockResearchPersonalH20")
        self.personal_h20_label.setWordWrap(True)
        self.personal_h20_label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self.personal_h20_load_button = QPushButton("核驗此股 H20 保存預測")
        self.personal_h20_load_button.setObjectName("stockResearchLoadPersonalH20")
        self.personal_h20_load_button.setToolTip("核驗可能需要讀取大型保存來源；不會重新訓練模型。")
        self.personal_h20_load_button.setSizePolicy(QSizePolicy.Maximum, QSizePolicy.Fixed)
        self.personal_h20_load_button.setEnabled(False)
        self.personal_h20_load_button.clicked.connect(self._request_personal_h20)
        layout.addWidget(self.personal_h20_load_button, 0, Qt.AlignLeft)

        self.market_status_group = QGroupBox("當下上市／交易狀態（不作建議或排名）")
        self.market_status_group.setObjectName("stockResearchMarketStatusGroup")
        market_status_layout = QVBoxLayout(self.market_status_group)
        self.market_status_label = self._wrapped_label("尚未載入當下狀態。")
        self.market_status_label.setObjectName("stockResearchMarketStatus")
        market_status_layout.addWidget(self.market_status_label)
        self.market_status_evidence_label = self._wrapped_label("")
        self.market_status_evidence_label.setObjectName(
            "stockResearchMarketStatusEvidence"
        )
        market_status_layout.addWidget(self.market_status_evidence_label)
        layout.addWidget(self.market_status_group)

        self.official_attention_group = QGroupBox("TWSE 官方注意公告（原文證據展示）")
        self.official_attention_group.setObjectName("stockResearchOfficialAttentionGroup")
        official_attention_layout = QVBoxLayout(self.official_attention_group)
        self.official_attention_label = self._wrapped_label(
            "TWSE 官方注意公告：尚未載入本股。"
        )
        self.official_attention_label.setObjectName("stockResearchOfficialAttention")
        self.official_attention_label.setTextFormat(Qt.TextFormat.PlainText)
        self.official_attention_label.setTextInteractionFlags(
            Qt.TextInteractionFlag.TextSelectableByMouse
        )
        official_attention_layout.addWidget(self.official_attention_label)
        self.official_attention_evidence_label = self._wrapped_label(
            "尚未載入官方注意公告來源證據。"
        )
        self.official_attention_evidence_label.setObjectName(
            "stockResearchOfficialAttentionEvidence"
        )
        self.official_attention_evidence_label.setTextFormat(Qt.TextFormat.PlainText)
        self.official_attention_evidence_label.setTextInteractionFlags(
            Qt.TextInteractionFlag.TextSelectableByMouse
        )
        official_attention_layout.addWidget(self.official_attention_evidence_label)
        layout.addWidget(self.official_attention_group)

        self.summary_limitations_panel = self._label_panel(
            "資料、模型與等待狀態",
            "目前尚未載入。",
            "stockResearchLimitations",
        )
        layout.addWidget(self.summary_limitations_panel)

        self.summary_detail_toggle = QPushButton("展開資料稽核：摘要欄位與原始診斷")
        self.summary_detail_toggle.setCheckable(True)
        self.summary_detail_toggle.setProperty("variant", "secondary")
        self.summary_detail_toggle.setAccessibleName("顯示個股研究逐項證據")
        self.summary_detail_toggle.setToolTip(
            "展開完整欄位用途與讀取值；不會重新評分或重新讀取資料。"
        )
        self.summary_detail_toggle.toggled.connect(self._toggle_summary_details)
        layout.addWidget(self.summary_detail_toggle)

        self.summary_detail_group = QGroupBox("進階：逐項證據與欄位")
        form = QVBoxLayout(self.summary_detail_group)
        form.setSpacing(6)
        for key, label in (
            ("latest_price", "最新可用價格"),
            ("attention", "值得看原因"),
            ("change", "較前變化"),
            ("risk", "主要風險／反證"),
            ("sufficiency", "資料是否足夠"),
            ("freshness", "資料更新狀態"),
            ("advice", "現有建議"),
            ("next_step", "下一步"),
        ):
            value = QLabel("—")
            value.setObjectName(f"stockResearch_{key}")
            value.setWordWrap(True)
            value.setTextInteractionFlags(
                Qt.TextSelectableByMouse | Qt.TextSelectableByKeyboard
            )
            form.addWidget(QLabel(label))
            form.addWidget(value)
            self._summary_values[key] = value
        detail_limitations = QGroupBox("完整限制與資料缺口")
        detail_limitations_layout = QVBoxLayout(detail_limitations)
        self.summary_limitations_detail_label = self._wrapped_label("目前尚未載入。")
        self.summary_limitations_detail_label.setObjectName(
            "stockResearchLimitationsDetail"
        )
        detail_limitations_layout.addWidget(self.summary_limitations_detail_label)
        form.addWidget(detail_limitations)
        self.summary_detail_group.setVisible(False)
        layout.addWidget(self.summary_detail_group)
        self.summary_source_toggle = QPushButton("顯示進階：來源與各區塊日期")
        self.summary_source_toggle.setCheckable(True)
        self.summary_source_toggle.setProperty("variant", "secondary")
        self.summary_source_toggle.setAccessibleName("顯示個股研究來源與日期明細")
        self.summary_source_toggle.setToolTip(
            "展開來源、品質、資料日、可得時間與版本；不會重新讀取報告。"
        )
        self.summary_source_toggle.toggled.connect(self._toggle_summary_sources)
        layout.addWidget(self.summary_source_toggle)
        self.summary_source_group = QGroupBox("進階：來源與各區塊日期")
        source_layout = QVBoxLayout(self.summary_source_group)
        self.summary_source_trace_label = self._wrapped_label(
            "完整來源 trace：尚未選取股票。"
        )
        self.summary_source_trace_label.setObjectName("stockResearchSourceTrace")
        self.summary_source_trace_label.setStyleSheet(
            f"color: {MIDNIGHT_ANALYST.text_secondary}; "
            f"background: {MIDNIGHT_ANALYST.surface_1}; "
            f"border: 1px solid {MIDNIGHT_ANALYST.border}; padding: 6px;"
        )
        self.summary_source_trace_label.setAccessibleName("個股研究完整來源 trace")
        source_layout.addWidget(self.summary_source_trace_label)
        source_layout.addWidget(self.personal_h20_label)
        source_layout.addWidget(self.market_status_evidence_label)
        self.sources_table = QTableView()
        apply_financial_table_style(self.sources_table)
        self.sources_table.setAccessibleName("個股研究報告來源表")
        self.sources_table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.sources_table.setFocusPolicy(Qt.StrongFocus)
        self.sources_table.setTabKeyNavigation(True)
        self.sources_table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.sources_table.setSelectionMode(QAbstractItemView.SingleSelection)
        self.sources_table.verticalHeader().setDefaultSectionSize(28)
        self.sources_table.verticalHeader().setMinimumSectionSize(28)
        ensure_visible_rows(self.sources_table, 5)
        source_layout.addWidget(self.sources_table)
        self.summary_source_group.setVisible(False)
        layout.addWidget(self.summary_source_group)
        layout.addStretch()

    def _toggle_summary_details(self, expanded: bool) -> None:
        """展開逐項證據，日常摘要仍維持固定高度。"""

        self.summary_detail_group.setVisible(expanded)
        self.summary_detail_toggle.setText(
            "收合資料稽核：摘要欄位與原始診斷"
            if expanded
            else "展開資料稽核：摘要欄位與原始診斷"
        )

    def _toggle_summary_sources(self, expanded: bool) -> None:
        """切換來源明細；來源 model 已載入時只改變可見性。"""

        self.summary_source_group.setVisible(expanded)
        self.summary_source_toggle.setText(
            "隱藏進階：來源與各區塊日期"
            if expanded
            else "顯示進階：來源與各區塊日期"
        )

    def _toggle_five_question_details(self, expanded: bool) -> None:
        for key, label in (
            ("evidence", self.summary_focus.evidence_label),
            ("change", self.summary_focus.change_label),
            ("risk", self.summary_focus.risk_label),
            ("sufficiency", self.summary_focus.sufficiency_label),
        ):
            full_text = self._summary_question_full_text.get(key, "")
            label.setText(f"{_summary_question_prefix(key)}{full_text if expanded else _short_summary_question(full_text)}")
            label.setVisible(True)
        self.summary_questions_toggle.setText(
            "收合五問證據與限制" if expanded else "展開五問證據與限制"
        )

    def _set_five_question_summary(self, **kwargs: Any) -> None:
        """保留五問全文，收合時仍讓每題短摘要常顯。"""
        self._summary_question_full_text = {
            key: str(kwargs.get(key, "")).strip() or _summary_question_missing_text(key)
            for key in ("evidence", "change", "risk", "sufficiency")
        }
        shortened = dict(kwargs)
        shortened.update({key: _short_summary_question(value) for key, value in self._summary_question_full_text.items()})
        self.summary_focus.set_summary(**shortened)
        self._toggle_five_question_details(self.summary_questions_toggle.isChecked())
        report = self._loaded_report
        point = report.price_points[-1] if report is not None and report.price_points else None
        exact_change = (
            f"精確漲跌原值：{_chart_exact_decimal_text(point.change)} TWD；"
            f"資料日：{point.data_date or '未知'}。"
            if point is not None
            else "精確漲跌原值：未知。"
        )
        self.summary_focus.change_label.setAccessibleDescription(
            f"摘要數值顯示至小數點後兩位。{exact_change}"
        )

    def set_stock_codes(self, stock_codes: Sequence[str]) -> None:
        self.stock_codes = tuple(str(code).strip() for code in stock_codes if str(code).strip())
        self._set_navigation_state()

    def _request_personal_h20(self) -> None:
        report = self._loaded_report
        if (report is not None and not self._closing
                and self._completed_report_request_id == self._request_id
                and report.stock_code == self._active_code):
            self.personalH20Requested.emit(report)

    def set_context(self, context: ResearchStockContextDTO) -> None:
        if self._saved_snapshot_only:
            self._set_status("此頁只讀保存時報告；請回一般報告頁另行查詢。", "warning")
            return
        self._saved_projection_snapshot = None
        self._pending_flow_detail_tab = None
        if context.result_id:
            if (
                context.ml_scope_mode != "current_stock_research"
                or self._saved_decision_context is None
            ):
                self._saved_decision_context = replace(
                    context,
                    ml_scope_mode="selected_saved_decision",
                )
        else:
            self._saved_decision_context = None
        self.context = context
        self._sync_source_broker(context)
        self.stock_search.setText(context.stock_code)
        self._render_context_path()
        self._load_stock(context.stock_code)

    def _sync_source_broker(self, context: object) -> None:
        source_context = context if isinstance(context, ResearchStockContextDTO) else None
        if (
            source_context is None
            or not str(source_context.stock_code or "").strip()
            or self._saved_snapshot_only
        ):
            self.source_broker_button.setVisible(False)
            self.source_broker_button.setEnabled(False)
            return

        if source_context.source_kind == "industry_theme_snapshot":
            valid_date = False
            try:
                valid_date = (
                    date.fromisoformat(source_context.data_date).isoformat()
                    == source_context.data_date
                )
            except (ValueError, TypeError):
                pass
            self.source_broker_button.setVisible(True)
            self.source_broker_button.setEnabled(valid_date)
            self.source_broker_button.setText(
                f"以 {source_context.data_date} 題材來源日查看券商分點"
                if valid_date
                else "題材來源日未核驗，無法開啟分點"
            )
            self.source_broker_button.setToolTip(
                "使用已選題材版本的資料日，開啟相同股票的分點研究。"
                "分點涵蓋與資料可得時間須另行判讀。"
            )
            return

        allowed_kinds = {
            "explicit_latest_stock_research",
            "portfolio",
            "manual",
            "paper_portfolio_snapshot",
            "watchlist",
            "watchlist_current_stock_research",
            "watchlist_latest_request",
            "daily_market_research_snapshot",
        }
        eligible = source_context.source_kind in allowed_kinds or (
            source_context.source_kind == "recommendation_result"
            and source_context.source_workspace == "portfolio"
        )
        if not eligible:
            self.source_broker_button.setVisible(False)
            self.source_broker_button.setEnabled(False)
            return

        raw_date = str(source_context.data_date or "").strip()
        if not raw_date and source_context.result_id:
            self.source_broker_button.setVisible(True)
            self.source_broker_button.setEnabled(False)
            self.source_broker_button.setText("已鎖定來源未提供資料日，無法開啟分點")
            self.source_broker_button.setToolTip(
                "已鎖定歷史來源缺少有效資料日，不以最新分點替代。"
            )
            return
        if raw_date:
            try:
                valid_iso = date.fromisoformat(raw_date).isoformat() == raw_date
            except (ValueError, TypeError):
                valid_iso = False
            if not valid_iso:
                self.source_broker_button.setVisible(True)
                self.source_broker_button.setEnabled(False)
                self.source_broker_button.setText("來源資料日格式無效，無法開啟分點")
                self.source_broker_button.setToolTip(
                    "資料日無法核對，未開啟分點研究。"
                )
                return

        self.source_broker_button.setVisible(True)
        self.source_broker_button.setEnabled(True)
        if raw_date:
            self.source_broker_button.setText(f"查看分點籌碼（{raw_date}）")
            self.source_broker_button.setToolTip(
                f"以目前研究標的與資料日 {raw_date} 開啟分點總覽；分點涵蓋與資料可得時間須另行判讀。"
            )
        else:
            self.source_broker_button.setText("查看分點籌碼")
            self.source_broker_button.setToolTip(
                "以目前研究標的與資料日開啟分點總覽（來源未指定日期時開啟最新可用分點）。"
            )

    def _request_source_broker(self) -> None:
        if self.source_broker_button.isEnabled() and self.context is not None:
            self.sourceBrokerRequested.emit(self.context)

    def loaded_report_identity(self) -> tuple[str, ResearchStockContextDTO | None] | None:
        """供畫面狀態使用，沿用已載入報告的身份驗證。"""
        if self._closing:
            return None
        if self._saved_projection_snapshot is not None:
            snapshot = self._saved_projection_snapshot
            return snapshot.stock_code, snapshot.context
        report = self._loaded_report
        if (
            self._completed_report_request_id != self._request_id
            or report is None
            or report.stock_code != self._active_code
            or self._loaded_context_identity != self._context_identity(self.context, self._active_code)
        ):
            return None
        return report.stock_code, self.context

    def get_loaded_report_snapshot(self) -> StockResearchReportProjectionSnapshot | None:
        """只擷取本次已完成且與可見股票／來源一致的報告。"""
        if self.loaded_report_identity() is None:
            return None
        if self._saved_projection_snapshot is not None:
            snapshot = self._saved_projection_snapshot
            return read_stock_research_report_projection_snapshot(
                snapshot.canonical_json, expected_identity_sha256=snapshot.identity_sha256,
            )
        report = self._loaded_report
        assert report is not None
        return create_stock_research_report_projection_snapshot(report, self.context)

    def show_saved_report_snapshot(self, snapshot: StockResearchReportProjectionSnapshot) -> None:
        """核驗後只畫固定 projection；不發出重新查詢或 Main 附加資料訊號。"""
        if type(snapshot) is not StockResearchReportProjectionSnapshot:
            raise ValueError("saved report must be a typed projection snapshot")
        exact = read_stock_research_report_projection_snapshot(
            snapshot.canonical_json, expected_identity_sha256=snapshot.identity_sha256,
        )
        self._request_id += 1
        self._reset_chart_history()
        self._completed_report_request_id = None
        self._cancel_active_worker()
        self._clear_loaded_report()
        self._saved_projection_snapshot = exact
        self._saved_snapshot_only = True
        self.context = exact.context
        self._active_code = exact.stock_code
        self.stock_codes = ()
        self.stock_search.setText(exact.stock_code)
        self._loaded_request_context = exact.context
        self._loaded_context_identity = self._context_identity(exact.context, exact.stock_code)
        self._saved_decision_context = None
        self._chart_marker_candidates = ()
        self._chart_marker_identities = ()
        self._chart_marker_diagnostics = ("saved_report_projection_has_no_live_markers",)
        self._render_context_path()
        self._render_report(exact.report)
        self.daily_market_research_condition_label.hide()
        self.personal_h20_label.setText("保存時報告副本；頁外另查的個人 H20 與交易標記未保存。")
        self.query_as_of_label.setText(
            f"保存時報告｜查詢截至 {exact.report.as_of or '未知'}｜原產生時間 {exact.report.generated_at or '未知'}"
        )
        self._set_status(
            "正在閱讀保存時的報告與原缺件；未重查來源，不代表歷史 PIT 或上游資料用途已接受。"
            f" 版本 {exact.identity_sha256[:12]}", "completed",
        )

    @staticmethod
    def _context_identity(
        context: ResearchStockContextDTO | None,
        stock_code: str,
    ) -> tuple[str, ...]:
        fields = (
            "decision_date",
            "data_date",
            "result_id",
            "identity_status",
            "source_snapshot_id",
            "source_snapshot_hash",
            "profile_id",
            "profile_version",
            "source_id",
            "source_version",
            "mapping_source_id",
            "mapping_version",
            "mapping_observed_date",
            "source_kind",
            "source_workspace",
            "ml_scope_mode",
            "daily_snapshot_root",
            "daily_snapshot_cohort_id",
            "daily_snapshot_condition_keys",
            "daily_snapshot_combine_mode",
        )
        outer_identity = tuple(
            str(getattr(context, field, "") or "").strip() if context is not None else ""
            for field in fields
        )
        rank_context = getattr(context, "rank_context", None) if context is not None else None
        rank_fields = (
            "rank_kind",
            "period",
            "direction",
            "rank_snapshot_id",
            "source_hash",
            "parent_snapshot_id",
            "parent_snapshot_hash",
            "decision_date",
            "selected_stock_code",
            "selected_rank",
            "comparison_date",
            "latest_date",
        )
        rank_identity = tuple(
            str(getattr(rank_context, field, "") or "")
            if rank_context is not None
            else ""
            for field in rank_fields
        )
        return (str(stock_code or "").strip(),) + outer_identity + rank_identity

    @staticmethod
    def _context_with_saved_analysis_data_date(
        context: ResearchStockContextDTO | None,
        stock_code: str,
        report: StockResearchReportDTO,
    ) -> ResearchStockContextDTO | None:
        """只沿用同一已保存結果中可驗證的行情日，不推測或改寫來源身份。"""

        if context is None or str(context.data_date or "").strip():
            return context
        code = str(stock_code or "").strip()
        analysis = report.advice.saved_analysis
        if (
            not code
            or str(context.stock_code or "").strip() != code
            or str(report.stock_code or "").strip() != code
            or analysis is None
            or analysis.status not in {"saved", "not_in_result"}
            or str(analysis.stock_code or "").strip() != code
        ):
            return context

        context_result_id = str(context.result_id or "").strip()
        analysis_result_id = str(analysis.result_id or "").strip()
        if not context_result_id or analysis_result_id != context_result_id:
            return context

        raw_decision_date = str(context.decision_date or "")
        analysis_decision_date = str(analysis.decision_date or "")
        if not raw_decision_date or analysis_decision_date != raw_decision_date:
            return context
        try:
            decision_date = date.fromisoformat(raw_decision_date)
        except ValueError:
            return context
        if decision_date.isoformat() != raw_decision_date:
            return context

        raw_data_date = analysis.data_date
        if not isinstance(raw_data_date, str) or not raw_data_date:
            return context
        try:
            data_date = date.fromisoformat(raw_data_date)
        except ValueError:
            return context
        if data_date.isoformat() != raw_data_date or data_date > decision_date:
            return context

        return replace(context, data_date=raw_data_date)

    @staticmethod
    def _daily_snapshot_readback_problem(
        context: ResearchStockContextDTO | None,
        report: StockResearchReportDTO,
    ) -> str:
        """確認個股報告仍讀回 context 指定的 manifest 與 cohort。"""

        if context is None:
            return "每日研究快照缺少來源 context"
        shared = report.shared_daily_features
        if not isinstance(shared, Mapping):
            return "報告沒有共用每日特徵讀回"
        if str(shared.get("projection_status") or "") == "failed":
            return str(shared.get("projection_error") or "每日特徵投影失敗")
        readback = shared.get("readback")
        if not isinstance(readback, Mapping):
            return "已發布 manifest 讀回缺件"
        if str(readback.get("mode") or "") != "verified_pinned_daily_market_research_snapshot":
            return "讀回模式不是已驗證研究快照"
        if str(readback.get("manifest_sha256") or "") != context.source_snapshot_hash:
            return "manifest SHA-256 與來源 context 不一致"
        if (
            str(readback.get("manifest_identity_sha256") or "")
            != context.source_snapshot_id
        ):
            return "manifest identity 與來源 context 不一致"
        if (
            str(readback.get("cohort_id") or "")
            != getattr(context, "daily_snapshot_cohort_id", "")
        ):
            return "cohort 與來源 context 不一致"
        expected_source_id = str(readback.get("source_snapshot_id") or "")
        if expected_source_id and expected_source_id != context.source_snapshot_id:
            return "讀回的 source snapshot identity 不一致"
        expected_source_hash = str(readback.get("source_snapshot_hash") or "")
        if expected_source_hash and expected_source_hash != context.source_snapshot_hash:
            return "讀回的 source snapshot hash 不一致"
        payload_code = str(shared.get("stock_code") or "").strip()
        readback_code = str(readback.get("stock_code") or "").strip()
        if readback_code and readback_code != str(context.stock_code or "").strip():
            return "讀回股票代碼與目前研究股票不一致"
        if payload_code and payload_code != str(context.stock_code or "").strip():
            return "快照股票代碼與目前研究股票不一致"
        expected_keys = tuple(
            key.strip()
            for key in str(getattr(context, "daily_snapshot_condition_keys", "")).split(",")
            if key.strip()
        )
        expected_mode = str(getattr(context, "daily_snapshot_combine_mode", "") or "")
        evaluation = readback.get("filter_evaluation")
        if not isinstance(evaluation, Mapping):
            return "context 指定的整體條件讀回缺件"
        actual_keys = tuple(str(key) for key in evaluation.get("condition_keys", ()) or ())
        if actual_keys != expected_keys:
            return "整體條件 keys 與來源 context 不一致"
        if str(evaluation.get("combine_mode") or "") != expected_mode:
            return "整體條件 AND／OR 與來源 context 不一致"
        return ""

    @classmethod
    def _context_with_daily_snapshot_data_date(
        cls,
        context: ResearchStockContextDTO,
        stock_code: str,
        report: StockResearchReportDTO,
    ) -> ResearchStockContextDTO:
        """只從同股、同 manifest 的已核驗 artifact 讀取資料日。"""

        # 圖表獨立核驗 pinned artifact；方法投影失敗不清空圖表資料日。
        if report.saved_technical_chart_json and context.stock_code == stock_code:
            projection = project_stock_chart_payload(
                report, expected_source_context=_stock_chart_expected_source_context(context)
            )
            if projection.payload is not None and report.price_points:
                return replace(context, data_date=report.price_points[-1].data_date)
        if (
            str(context.stock_code or "").strip() != str(stock_code or "").strip()
            or str(report.stock_code or "").strip() != str(stock_code or "").strip()
            or cls._daily_snapshot_readback_problem(context, report)
        ):
            return context
        shared = report.shared_daily_features
        readback = shared.get("readback") if isinstance(shared, Mapping) else None
        features = shared.get("features") if isinstance(shared, Mapping) else None
        close_feature = features.get("close") if isinstance(features, Mapping) else None
        raw_data_date = str(
            (
                readback.get("data_date")
                if isinstance(readback, Mapping)
                else ""
            )
            or shared.get("market_date")
            or (
                close_feature.get("data_date")
                if isinstance(close_feature, Mapping)
                else ""
            )
            or ""
        ).strip()
        if not raw_data_date:
            return context
        try:
            parsed_data_date = date.fromisoformat(raw_data_date)
            parsed_decision_date = date.fromisoformat(context.decision_date)
        except ValueError:
            return replace(context, data_date="")
        if (
            parsed_data_date.isoformat() != raw_data_date
            or parsed_data_date > parsed_decision_date
        ):
            return replace(context, data_date="")
        if raw_data_date == context.data_date:
            return context
        return replace(context, data_date=raw_data_date)

    def _render_context_path(self) -> None:
        """日常只留必要脈絡，完整 identity 保留在來源進階與 tooltip。"""

        context = self.context
        if context is None:
            self.screener_origin_notice.hide()
            visible = "來源：未標示｜決策日：未知｜資料日：未知｜沒有可返回來源"
            full_trace = (
                "研究路徑：" + format_research_workflow_path() + "\n" + visible
            )
            self.context_path_label.setText(visible)
            self.context_path_label.setToolTip(full_trace)
            self.context_path_label.setAccessibleDescription(full_trace)
            self.summary_source_trace_label.setText("完整來源 trace：\n" + full_trace)
            return
        if context.source_kind in {"official_revenue_saved_selection", "official_price_saved_selection"}:
            self.screener_origin_notice.setText(
                f"原選股來源：{context.source_label or '選股日期未知'}。"
                "下方個股報告使用另讀的資料，未以目前資料重新驗證原選股結果。"
            )
            self.screener_origin_notice.show()
        else:
            self.screener_origin_notice.hide()
        source = context.source_label or context.source_id or "未標示"
        return_text = "可返回來源" if context.has_source else "沒有可返回來源"
        ml_scope_text = (
            "當下 ML 獨立研究，不合併保存 Advice"
            if context.ml_scope_mode == "current_stock_research"
            else "選定保存來源"
            if context.ml_scope_mode == "selected_saved_decision"
            else "依來源身分判定"
        )
        data_date_label = (
            "題材版本資料日" if context.source_kind == "industry_theme_snapshot" else "資料日"
        )
        visible = (
            f"來源：{source}｜決策日：{context.decision_date or '未知'}｜"
            f"{data_date_label}：{context.data_date or '未知'}｜ML範圍：{ml_scope_text}｜{return_text}"
        )
        if context.source_kind == "daily_market_research_snapshot":
            visible += (
                f"｜研究 cohort：{getattr(context, 'daily_snapshot_cohort_id', '') or '未知'}"
                f"｜條件：{getattr(context, 'daily_snapshot_condition_keys', '') or '未知'}"
                f"（{getattr(context, 'daily_snapshot_combine_mode', '') or '未知'}）"
            )
        full_trace = _context_trace_text(context, source=source, return_text=return_text)
        self.context_path_label.setText(visible)
        self.context_path_label.setToolTip(full_trace)
        self.context_path_label.setAccessibleDescription(full_trace)
        self.summary_source_trace_label.setText("完整來源 trace：\n" + full_trace)

    def _load_from_search(self) -> None:
        value = self.stock_search.text().strip()
        if not value:
            self._load_stock(value)
            return
        registry_result = _company_registry_search_matches(
            getattr(getattr(self.service, "config", None), "meta_data_dir", None),
            value,
        )
        matches, exact_stock_code = registry_result or ((), False)
        if exact_stock_code:
            self._load_stock(value)
            return
        # 數字代號及目前來源清單中的自訂代號維持原本直載行為；
        # 未命中名錄的 ASCII token 也保留為代號輸入相容路徑。
        if value.isascii() and value.isalnum() and (
            value.isdigit() or value in self.stock_codes or not matches
        ):
            self._load_stock(value)
            return
        if registry_result is None:
            self._set_status("無法讀取公司名錄；請改輸入完整股票代號。", "warning")
            return
        if len(matches) == 1:
            code, name = matches[0]
            answer = QMessageBox.question(
                self,
                "確認股票",
                f"名稱「{value}」解析為 {code} {name}。要載入這檔個股報告嗎？",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.Yes,
            )
            if answer == QMessageBox.StandardButton.Yes:
                self._load_stock(code)
            return
        if len(matches) > 1:
            candidates = "、".join(f"{code} {name}" for code, name in matches[:10])
            suffix = f"；另有 {len(matches) - 10} 筆" if len(matches) > 10 else ""
            self._set_status(
                f"名稱符合多筆：{candidates}{suffix}。請輸入完整股票代號再載入。",
                "warning",
            )
            return
        if any(ord(character) > 127 for character in value) or any(
            character.isspace() for character in value
        ):
            self._set_status(
                f"公司名錄找不到「{value}」；請改輸入完整股票代號或名稱片段。",
                "warning",
            )
            return
        self._load_stock(value)

    def _reload(self) -> None:
        if self._active_code:
            self._load_stock(self._active_code, force_refresh=True)
        else:
            self._load_from_search()

    def _step_stock(self, step: int) -> None:
        if not self.stock_codes:
            return
        current = self._active_code or self.stock_search.text().strip()
        try:
            index = self.stock_codes.index(current)
        except ValueError:
            index = 0 if step > 0 else len(self.stock_codes) - 1
        next_index = (index + step) % len(self.stock_codes)
        self._load_stock(self.stock_codes[next_index])

    def _load_stock(self, value: object, *, force_refresh: bool = False) -> None:
        if self._saved_snapshot_only:
            self._set_status("此頁只讀保存時報告；請回一般報告頁另行查詢。", "warning")
            return
        code = str(value or "").strip()
        if not code:
            self._set_status("請輸入股票代碼。", "warning")
            return
        context = self.context
        if (
            context is not None
            and context.source_kind == "industry_theme_snapshot"
            and context.stock_code.strip() != code
        ):
            resolver = self.theme_member_context_resolver
            resolved = resolver(context, code) if callable(resolver) else None
            if (
                not isinstance(resolved, ResearchStockContextDTO)
                or resolved.stock_code != code
                or replace(context, stock_code=code, stock_name=resolved.stock_name)
                != resolved
            ):
                self._set_status(
                    "目標股票不在同一題材版本的原成員列，或題材來源已變更；已拒絕切換。",
                    "warning",
                )
                self.stock_search.setText(context.stock_code)
                return
            self.context = resolved
            self._render_context_path()
        if (
            context is not None
            and context.source_workspace == "watchlist"
            and context.source_kind in {
                "daily_market_research_snapshot",
                "original_stock_ranking_bookmark",
            }
            and context.stock_code.strip() != code
        ):
            resolver = self.research_bookmark_context_resolver
            resolved = resolver(context, code) if callable(resolver) else None
            if resolved is None:
                self._set_status(
                    "目標股票沒有同版本、同查詢的精確收藏，無法沿用目前來源；請明確另開研究。",
                    "warning",
                )
                return
            if (
                context.source_kind == "original_stock_ranking_bookmark"
                and (
                    resolved.rank_context is None
                    or resolved.rank_context.selected_stock_code != code
                )
            ):
                self._set_status("目標收藏的原排名股票身份不符；已拒絕切換。", "warning")
                return
            self.context = resolved
        elif (
            context is not None
            and context.rank_context is not None
            and context.source_kind == "original_stock_ranking"
            and context.rank_context.selected_stock_code != code
        ):
            try:
                from app_module.original_stock_ranking import (
                    load_original_stock_ranking_from_context,
                    research_context_for_original_stock_ranking,
                )

                config = getattr(self.service, "config", None)
                db_path = getattr(config, "db_file", None) or getattr(
                    config, "sqlite_db_file", None
                )
                if not db_path:
                    raise ValueError("沒有資料庫路徑可重驗原排名來源")
                snapshot, ranking = load_original_stock_ranking_from_context(
                    context.rank_context,
                    db_path=db_path,
                )
                inherited = replace(context, stock_code=code, stock_name="", rank_context=None)
                resolved = research_context_for_original_stock_ranking(
                    snapshot,
                    ranking,
                    ranking_root=context.rank_context.ranking_root,
                    stock_code=code,
                    source_workspace=context.source_workspace,
                    source_label=context.source_label or "原始日／週排名研究",
                    inherited_context=inherited,
                    filter_state=context.rank_context.filter_state,
                    sort_key=context.rank_context.sort_key,
                    descending=context.rank_context.descending,
                )
            except Exception as exc:
                code_text = str(getattr(exc, "code", "") or "").strip()
                reason = f"{code_text}: {exc}" if code_text else str(exc)
                self._set_status(
                    f"無法從同一份 pinned 原排名切換到 {code}；請使用「另開最新研究」。原因：{reason}",
                    "warning",
                )
                return
            if (
                resolved.rank_context is None
                or resolved.rank_context.period != context.rank_context.period
                or resolved.rank_context.direction != context.rank_context.direction
                or resolved.rank_context.rank_snapshot_id
                != context.rank_context.rank_snapshot_id
                or resolved.rank_context.source_hash != context.rank_context.source_hash
            ):
                self._set_status("目標列不屬於同一 pinned 排名版本；已拒絕切換。", "warning")
                return
            self.context = resolved
        self._request_id += 1
        self._reset_chart_history()
        self._completed_report_request_id = None
        self.personal_h20_load_button.setEnabled(False)
        request_id = self._request_id
        self._active_code = code
        self.stock_search.setText(code)
        self.activeStockChanged.emit(code)
        self._cancel_active_worker()

        context = self.context
        if context is not None and context.stock_code.strip() != code:
            # 來源清單切到另一檔時保留 result/source lineage，但不能把原股票
            # 名稱／身份快取帶到新代碼；service 會再以新代碼的實際資料辨識名稱。
            context = replace(
                context,
                stock_code=code,
                stock_name="",
                data_date=(
                    ""
                    if context.source_kind == "daily_market_research_snapshot"
                    else context.data_date
                ),
            )
            self.context = context
            self._render_context_path()
        elif context is not None and context.source_kind == "daily_market_research_snapshot":
            # 每次重讀都要由該股票的 pinned artifact 回填資料日；來源核驗失敗時
            # 不把上次載入日期留在目前 context 上。
            pinned_chart = (
                project_stock_chart_payload(
                    self._loaded_report,
                    expected_source_context=_stock_chart_expected_source_context(context),
                )
                if self._loaded_report is not None
                and self._loaded_report.saved_technical_chart_json
                else None
            )
            if pinned_chart is None or pinned_chart.payload is None:
                context = replace(context, data_date="")
            self.context = context
            self._render_context_path()
        requested_identity = self._context_identity(context, code)
        is_cacheable_general = (
            context is not None
            and context.source_kind == "explicit_latest_stock_research"
            and not _stock_chart_requested_cutoff(context)
        )
        cache_key = (code, requested_identity)
        if force_refresh:
            self._general_report_cache.pop(cache_key, None)
        elif is_cacheable_general and cache_key in self._general_report_cache:
            cached_at, cached_report = self._general_report_cache[cache_key]
            if (
                (time.monotonic() - cached_at) <= self._general_report_cache_ttl_seconds
                and str(cached_report.stock_code).strip() == code
            ):
                self._general_report_cache.move_to_end(cache_key)
                self.activeContextChanged.emit(context)
                self._on_report_loaded(request_id, code, cached_report, context, from_cache=True)
                return
            self._general_report_cache.pop(cache_key, None)
        if (
            self._loaded_report is not None
            and str(self._loaded_report.stock_code).strip() == code
            and self._loaded_context_identity != requested_identity
        ):
            # 同一股票更換保存 run／日期／scope 時，不能在背景載入期間
            # 把上一份 Advice 或 ML 暫時掛到新來源標籤下。
            self._clear_loaded_report()
        self._set_loading_state(code)
        self.activeContextChanged.emit(context)

        def task(cancel_callback=None) -> StockResearchReportDTO:
            return _read_report_with_context_cutoff(
                self.service,
                code,
                context=context,
                cancel_callback=cancel_callback,
            )

        worker = TaskWorker(task)
        self._workers.add(worker)
        self._active_worker = worker
        worker.started.connect(
            lambda rid=request_id, requested_code=code: self._on_report_started(
                rid, requested_code
            )
        )
        worker.finished.connect(
            lambda report, rid=request_id, requested_code=code, requested_context=context: self._on_report_loaded(
                rid, requested_code, report, requested_context
            )
        )
        worker.error.connect(
            lambda error, rid=request_id, requested_code=code: self._on_report_error(
                rid, requested_code, error
            )
        )
        worker.cancelled.connect(
            lambda rid=request_id, requested_code=code: self._on_report_cancelled(
                rid, requested_code
            )
        )
        worker.native_thread_finished.connect(lambda current=worker: self._worker_finished(current))
        worker.start()

    def _cancel_active_worker(self) -> None:
        worker = self._active_worker
        if worker is not None and worker.isRunning():
            worker.cancel(cooperative=True, wait=False)

    def _cancel_chart_history_worker(self) -> None:
        worker = self._chart_history_worker
        if worker is not None and worker.isRunning():
            worker.cancel(cooperative=True, wait=False)
        self._chart_history_worker = None

    def _reset_chart_history(self) -> None:
        self._cancel_chart_history_worker()
        self._chart_history_projection = None
        self._chart_history_request_id = None
        self._chart_history_error = ""

    def request_close(self) -> bool:
        """取消目前 worker；回傳 True 表示現在可安全關閉。"""

        self._closing = True
        self._request_id += 1
        if self._chart_widget is not None:
            if hasattr(self._chart_widget, "begin_shutdown"):
                self._chart_widget.begin_shutdown()
            elif hasattr(self._chart_widget, "clear_render_cache"):
                self._chart_widget.clear_render_cache()
        worker = self._active_worker
        active_workers = [item for item in self._workers if item.isRunning()]
        if worker is not None and worker.isRunning() and worker not in active_workers:
            active_workers.append(worker)
        if active_workers:
            for current in active_workers:
                current.cancel(cooperative=True, wait=False)
            self._set_status("正在安全取消報告讀取…", "warning")
            return False
        return True

    def is_busy(self) -> bool:
        return any(worker.isRunning() for worker in self._workers)

    def closeEvent(self, event: Any) -> None:  # noqa: N802 - Qt override
        if not self.request_close():
            event.ignore()
            return
        super().closeEvent(event)

    def _worker_finished(self, worker: TaskWorker) -> None:
        self._workers.discard(worker)
        if self._active_worker is worker:
            self._active_worker = None
        # 報告結果訊號可能早於 native thread 完成送達；依實際 worker 集合
        # 同步導覽狀態，讓剛完成清理的載入仍可安全返回來源。
        self._set_navigation_state()
        worker.deleteLater()
        if self._closing and not self.is_busy():
            self.readyToClose.emit()

    def _on_report_started(self, request_id: int, code: str) -> None:
        """忽略切股後才送達的舊 worker started 訊號。"""

        if request_id != self._request_id or code != self._active_code:
            return
        self._set_status("背景讀取中…", "info")

    def _on_report_loaded(
        self,
        request_id: int,
        code: str,
        report: object,
        context: ResearchStockContextDTO | None = None,
        *,
        from_cache: bool = False,
    ) -> None:
        if request_id != self._request_id or code != self._active_code:
            return
        if not isinstance(report, StockResearchReportDTO):
            self._on_report_error(request_id, code, "service returned an invalid report DTO")
            return
        if str(report.stock_code).strip() != str(code).strip():
            self._on_report_error(
                request_id,
                code,
                f"報告股票代碼不符：要求 {code}，收到 {report.stock_code}",
            )
            return
        request_context = context if context is not None else self.context
        requested_cutoff = _stock_chart_requested_cutoff(request_context)
        if requested_cutoff and str(report.as_of).strip() != requested_cutoff:
            self._on_report_error(
                request_id,
                code,
                f"報告資料日不符：要求 {requested_cutoff}，收到 {report.as_of or '未知'}",
            )
            return
        if context is not None and context.source_kind == "daily_market_research_snapshot":
            loaded_context = self._context_with_daily_snapshot_data_date(
                context,
                code,
                report,
            )
        else:
            loaded_context = self._context_with_saved_analysis_data_date(context, code, report)
        context_was_enriched = loaded_context is not None and loaded_context != context
        if context_was_enriched and self.context == context:
            self.context = loaded_context
            self._render_context_path()
            saved_context = self._saved_decision_context
            if (
                saved_context is not None
                and not str(saved_context.data_date or "").strip()
                and saved_context.stock_code == loaded_context.stock_code
                and saved_context.result_id == loaded_context.result_id
                and saved_context.decision_date == loaded_context.decision_date
            ):
                self._saved_decision_context = replace(
                    saved_context,
                    data_date=loaded_context.data_date,
                )
            self.activeContextChanged.emit(loaded_context)
        else:
            loaded_context = context
        self._loaded_request_context = context if context is not None else self.context
        self._loaded_context_identity = self._context_identity(loaded_context, code)
        if (
            not from_cache
            and loaded_context is not None
            and loaded_context.source_kind == "explicit_latest_stock_research"
            and not _stock_chart_requested_cutoff(loaded_context)
        ):
            cache_key = (code, self._loaded_context_identity)
            self._general_report_cache[cache_key] = (time.monotonic(), report)
            self._general_report_cache.move_to_end(cache_key)
            while len(self._general_report_cache) > self._general_report_cache_max_entries:
                self._general_report_cache.popitem(last=False)
        self._render_report(report)
        daily_snapshot_problem = (
            self._daily_snapshot_readback_problem(loaded_context, report)
            if loaded_context is not None
            and loaded_context.source_kind == "daily_market_research_snapshot"
            else ""
        )
        self._render_daily_market_research_condition(
            loaded_context,
            report,
            source_problem=daily_snapshot_problem,
        )
        incomplete = report.advice.recommendation is None or any(section.status in {'missing','error','partial','unavailable'} for section in report.sections)
        if daily_snapshot_problem:
            self._set_status(
                "每日研究快照來源無法核驗；條件保持未知。返回每日研究條件更新快照，"
                f"重讀來源後再下鑽。原因：{daily_snapshot_problem}",
                "warning",
            )
        elif (
            loaded_context is not None
            and loaded_context.source_kind == "daily_market_research_snapshot"
        ):
            if incomplete:
                self._set_status(
                    "研究條件已核驗；其他報告資料缺件分開列示。返回每日研究條件確認或更新來源。",
                    "partial",
                )
            else:
                self._set_status(
                    "研究條件與來源已核驗；可返回每日研究條件查看同一 cohort。",
                    "observed",
                )
        else:
            self._set_status("部分讀回；可用資料與缺件分開列示。" if incomplete else "報告已讀回；資料可用狀態見摘要。", "partial" if incomplete else "observed")
        self._completed_report_request_id = request_id
        self.reportLoaded.emit(report)

    def _render_daily_market_research_condition(
        self,
        context: ResearchStockContextDTO | None,
        report: StockResearchReportDTO,
        *,
        source_problem: str,
    ) -> None:
        """首屏只呈現 service 對 pinned row 已算好的整體三態。"""

        label = self.daily_market_research_condition_label
        if context is None or context.source_kind != "daily_market_research_snapshot":
            label.clear()
            label.setToolTip("")
            label.setVisible(False)
            return
        label.setVisible(True)
        if source_problem:
            label.setText(
                "每日研究條件：未知（來源未核驗）｜返回每日研究條件更新快照重讀；"
                f"原因：{source_problem}。此狀態不是不符合，也不取代報告內既有 Advice。"
            )
            label.setToolTip(
                f"manifest identity：{context.source_snapshot_id}\n"
                f"manifest SHA-256：{context.source_snapshot_hash}\n"
                f"cohort：{getattr(context, 'daily_snapshot_cohort_id', '')}\n"
                f"source root：{getattr(context, 'daily_snapshot_root', '')}"
            )
            return

        shared = report.shared_daily_features
        readback = shared.get("readback") if isinstance(shared, Mapping) else None
        evaluation = readback.get("filter_evaluation") if isinstance(readback, Mapping) else None
        if not isinstance(evaluation, Mapping):
            label.setText(
                "每日研究條件：未知（整體條件讀回缺件）；返回每日研究條件更新快照重讀。"
            )
            return
        state = str(evaluation.get("combined_state") or "unknown")
        state_label = {
            "match": "符合",
            "no_match": "不符合",
            "unknown": "未知",
        }.get(state, "未知")
        keys = tuple(str(key) for key in evaluation.get("condition_keys", ()) or ())
        names = {
            "close_above_ma20": "收盤價高於 MA20",
            "close_above_ma60": "收盤價高於 MA60",
        }
        condition_names = "、".join(names.get(key, key) for key in keys) or "未知條件"
        mode = str(evaluation.get("combine_mode") or "未知")
        why = self._daily_snapshot_reason_text(evaluation.get("why", ()))
        why_not = self._daily_snapshot_reason_text(evaluation.get("why_not", ()))
        conditions = evaluation.get("conditions", ())
        condition_texts: list[str] = []
        if isinstance(conditions, Sequence) and not isinstance(conditions, (str, bytes)):
            for condition in conditions:
                if not isinstance(condition, Mapping):
                    continue
                key = str(condition.get("key") or "")
                condition_state = str(condition.get("state") or "unknown")
                condition_label = {
                    "match": "符合",
                    "no_match": "不符合",
                    "unknown": "未知",
                }.get(condition_state, "未知")
                relation = {
                    "above": "高於",
                    "below": "低於",
                    "equal": "相等",
                    "unknown": "關係未知",
                }.get(str(condition.get("relation") or "unknown"), "")
                detail = str(condition.get("reason") or "").strip()
                entry = f"{names.get(key, key)}：{condition_label}"
                if relation:
                    entry += f"（{relation}）"
                if detail:
                    entry += f"；{detail}"
                condition_texts.append(entry)
        reason_parts = [
            f"條件明細：{'；'.join(condition_texts)}" if condition_texts else "",
            f"支持：{why}" if why else "",
            f"不符合／未知原因：{why_not}" if why_not else "",
        ]
        detail = "｜".join(part for part in reason_parts if part)
        label.setText(
            f"每日研究條件（研究用途，非正式推薦）：{condition_names}（{mode}）→ {state_label}。"
            f"資料日：{readback.get('data_date') or '未知'}。"
            + (f" {detail}" if detail else "")
        )
        label.setToolTip(
            f"manifest identity：{context.source_snapshot_id}\n"
            f"manifest SHA-256：{context.source_snapshot_hash}\n"
            f"cohort：{getattr(context, 'daily_snapshot_cohort_id', '')}\n"
            f"condition keys：{getattr(context, 'daily_snapshot_condition_keys', '')}\n"
            f"combine mode：{getattr(context, 'daily_snapshot_combine_mode', '')}\n"
            f"source root：{getattr(context, 'daily_snapshot_root', '')}\n"
            "此整體條件來自個股報告 verified readback，不在 UI 重算。"
        )

    @staticmethod
    def _daily_snapshot_reason_text(value: object) -> str:
        if isinstance(value, str):
            return value.strip()
        if isinstance(value, Sequence):
            return "；".join(str(item).strip() for item in value if str(item).strip())
        return str(value or "").strip()

    def _on_report_error(self, request_id: int, code: str, error: object) -> None:
        if request_id != self._request_id or code != self._active_code:
            return
        self._completed_report_request_id = None
        message = str(error).splitlines()[0].strip() or "未知讀取錯誤"
        previous_report = self._loaded_report
        if previous_report is not None and str(previous_report.stock_code).strip() == code:
            last_good_report = replace(previous_report, portfolio_scenario=None) if previous_report.portfolio_scenario is not None else previous_report
            self._loaded_report = last_good_report
            self._render_position(last_good_report.position)
            self._rendered_report_tabs.add("position")
            self._show_last_good_state(
                last_good_report,
                conclusion="重新讀取失敗；畫面仍保留同一檔股票的上次可用資料。",
                reason=f"本次讀取失敗：{message}",
                next_step="確認資料來源狀態後按「重新載入」再試一次。",
            )
        else:
            layout = self._reset_page("position")
            layout.addWidget(
                self._wrapped_label("報告讀取失敗；已清除封存情境投影，尚無本次可讀的持倉內容。")
            )
            layout.addStretch()
            self._show_unavailable_state(
                code,
                conclusion="目前沒有可閱讀的個股報告。",
                reason=f"本次讀取失敗：{message}",
                next_step="確認資料來源狀態後重新載入，或返回來源清單。",
            )
        self._set_status(f"報告讀取失敗：{message}", "error")
        self.reportFailed.emit(message)

    def _on_report_cancelled(self, request_id: int, code: str) -> None:
        if request_id == self._request_id and code == self._active_code and not self._closing:
            self._completed_report_request_id = None
            previous_report = self._loaded_report
            if previous_report is not None and str(previous_report.stock_code).strip() == code:
                last_good_report = replace(previous_report, portfolio_scenario=None) if previous_report.portfolio_scenario is not None else previous_report
                self._loaded_report = last_good_report
                self._render_position(last_good_report.position)
                self._rendered_report_tabs.add("position")
                self._show_last_good_state(
                    last_good_report,
                    conclusion="讀取已取消；畫面仍保留同一檔股票的上次可用資料。",
                    reason="本次讀取未完成，未以不完整內容覆蓋上次資料。",
                    next_step="需要最新內容時按「重新載入」再試一次。",
                )
            else:
                layout = self._reset_page("position")
                layout.addWidget(
                    self._wrapped_label("讀取已取消；已清除封存情境投影，尚無本次可讀的持倉內容。")
                )
                layout.addStretch()
                self._show_unavailable_state(
                    code,
                    conclusion="讀取已取消，尚無可閱讀的個股報告。",
                    reason="本次讀取未完成。",
                    next_step="按「重新載入」再試一次，或返回來源清單。",
                )
            self._set_status("報告讀取已取消。", "warning")

    def _set_loading_state(self, code: str) -> None:
        if self._product_layout_enabled:
            self.switch_stock_button.setChecked(False)
            self._sync_stock_search_controls()
        previous_report = self._loaded_report
        if previous_report is not None and str(previous_report.stock_code).strip() == code:
            self._show_last_good_state(
                previous_report,
                conclusion="重新載入中；以下內容是同一檔股票的上次可用資料。",
                reason="背景讀取尚未完成，畫面不會把新股票或半成品資料混入目前報告。",
                next_step="等待載入完成；若取消，仍保留這筆上次可用資料。",
            )
        else:
            self._clear_loaded_report()
            self._show_unavailable_state(
                code,
                conclusion="報告載入中，尚不能形成判讀。",
                reason="資料仍在背景讀取。",
                next_step="等待載入完成；若取消，保持目前股票與來源脈絡。",
            )
        self._set_status("正在背景讀取有限研究資料…", "info")
        self._set_navigation_state()

    def _clear_loaded_report(self) -> None:
        """跨股票切換時清掉可見舊頁，避免新代碼下殘留舊 DTO。"""

        self._reset_chart_history()
        self._completed_report_request_id = None
        self._clear_saved_advice_summary()
        self._personal_h20_evidence = None
        self.personal_h20_load_button.setEnabled(False)
        self.clear_personal_h20_price_chart()
        self.personal_h20_label.setToolTip("")
        self.personal_h20_label.setText("個人 H20 模型：等待此股受驗預測")
        self._chart_viewport = ChartViewportState()
        self._chart_widget = None
        self._loaded_report = None
        self._deferred_saved_source_options: dict[tuple[str, str], tuple[StockSavedSourceOptionDTO, ...]] = {}
        if self.overview_chart is not None:
            try:
                self.overview_chart.set_points(())
            except Exception:
                self.overview_chart.hide()
        self.overview_chart_caption.setText("尚未載入本股同來源價格。")
        self.overview_return_label.setText("報酬研究：尚無本股可核驗估計；不能判定獲利機率。")
        if self._product_layout_enabled:
            self.overview_price_group.hide()
            self.overview_price_status_label.setText(
                "正在切換股票；舊股票的價格已清除，等待本股報告讀回。"
            )
            self.overview_price_status_label.show()
        self._loaded_context_identity = None
        self._loaded_request_context = None
        self._rendered_report_tabs = set()
        self._remove_all_content(self.summary_facets_layout)
        self._set_five_question_summary(
            conclusion="所選股票尚未有可讀報告。",
            reasons=("正在切換來源；舊股票的模型估計已清除。",),
            next_step="等待本股報告讀回，或重新載入。",
        )
        self._toggle_five_question_details(False)
        self._set_quote_summary("未知", "未知", "未知")
        self.context_scope_badge.setText("研究來源待載入｜行情日未知")
        self.summary_questions_toggle.setChecked(False)
        self.header_details_toggle.setChecked(False)
        self.query_as_of_label.setText("本次研究查詢日（as_of）：未知")
        self.market_status_label.setText("當下上市／交易狀態：尚未載入本股。")
        self.market_status_evidence_label.setText("尚未載入本股的狀態來源證據。")
        self.official_attention_label.setText("TWSE 官方注意公告：尚未載入本股。")
        self.official_attention_evidence_label.setText("尚未載入官方注意公告來源證據。")
        self.official_attention_evidence_label.setToolTip("")
        for value in self._summary_values.values():
            value.setText("尚未載入。")
        self.summary_detail_toggle.setChecked(False)
        self.summary_source_toggle.setChecked(False)
        self.sources_table.setModel(None)
        self.summary_limitations_detail_label.setText("目前尚未載入。")
        self._find_widget("stockResearchLimitations").setText("目前尚未載入。")
        for page_id in ("price", "fundamental", "flows", "position", "decision"):
            layout = self._reset_page(page_id)
            layout.addWidget(self._wrapped_label("尚未載入此股票的報告內容。"))
            layout.addStretch()
        self._sync_stock_search_controls()

    def _show_unavailable_state(
        self,
        code: str,
        *,
        conclusion: str,
        reason: str,
        next_step: str,
    ) -> None:
        self._clear_saved_advice_summary()
        self.identity_label.setText(f"{code}｜尚無可用報告")
        self._set_quote_summary("未知", "未知", "未知")
        self.context_scope_badge.setText("研究來源待載入｜行情日未知")
        self.personal_h20_label.setText("個人 H20 模型：目前無法核驗本股")
        self.query_as_of_label.setText("本次研究查詢日（as_of）：未知")
        self._set_five_question_summary(
            conclusion=conclusion,
            reasons=(reason,),
            next_step=next_step,
        )
        self._toggle_five_question_details(self.summary_questions_toggle.isChecked())
        self.summary_limitations_detail_label.setText(reason)
        self._find_widget("stockResearchLimitations").setText(reason)

    def _show_last_good_state(
        self,
        report: StockResearchReportDTO,
        *,
        conclusion: str,
        reason: str,
        next_step: str,
    ) -> None:
        self._clear_saved_advice_summary()
        data_date = _report_data_date(report)
        self.personal_h20_label.setText("個人 H20 模型：報告讀取失敗，未以舊預測代替本次核驗")
        self.query_as_of_label.setText(f"上次可用報告查詢日（as_of）：{report.as_of or '未知'}")
        identity = (
            f"{report.stock_code} {report.stock_name or '未提供名稱'}｜{report.market}"
            f"｜上次可用資料 {data_date}"
        )
        if report.industry:
            identity += f"｜{report.industry}"
        self.identity_label.setText(identity)
        self._set_five_question_summary(
            conclusion=conclusion,
            reasons=(f"上次可用資料：{data_date}", reason),
            next_step=next_step,
            evidence=_report_evidence_text(report),
            change=_price_change_text(report.price_points),
            risk=_join_or_missing(
                report.key_risks,
                "目前沒有可呈現的風險／反證 row；不代表風險不存在。",
            ),
            sufficiency=_report_sufficiency_text(report),
            reasons_title="目前狀態",
        )
        self._toggle_five_question_details(self.summary_questions_toggle.isChecked())

    def _set_status(self, text: str, quality: str) -> None:
        self.status_label.setText(text)
        self.status_badge.setText(_quality_label(quality, dimension="load"))
        self.status_badge.set_quality(_quality_tone(quality))
        self.status_badge.setMinimumWidth(
            self.status_badge.fontMetrics().horizontalAdvance(self.status_badge.text()) + 30
        )
        self.status_badge.setAccessibleDescription(
            f"報告狀態：{text}；{_quality_detail(quality, dimension='load')}"
        )

    def _set_navigation_state(self) -> None:
        has_codes = bool(self.stock_codes)
        self.previous_button.setEnabled(has_codes)
        self.next_button.setEnabled(has_codes)
        self.load_button.setEnabled(not self._closing)
        self.reload_button.setEnabled(bool(self._active_code) and not self._closing)
        # 返回來源本身就是取消載入的安全路徑；關閉 dialog 時由
        # request_close() 合作式取消 worker，不應因 native thread／queued
        # signal 的短暫競態讓使用者失去返回按鈕。
        suppressed = self._suppress_shell_duplicate_nav
        compact_general = bool(
            suppressed and not has_codes and not self._saved_snapshot_only
            and self.context and self.context.source_kind == "explicit_latest_stock_research"
        )
        if compact_general and self.reload_button.parent() is self._navigation_row_widget:
            self._navigation_row.removeWidget(self.reload_button)
            self.reload_button.setParent(self.identity_quote_row)
            self.reload_button.setStyleSheet("padding: 2px 8px; min-height: 22px; font-size: 9pt;")
            self.identity_quote_layout.insertWidget(1, self.reload_button, 0, Qt.AlignmentFlag.AlignLeft)
            self.reload_button.show()
            self._arrange_identity_quote_row(force=True)
        elif not compact_general and self.reload_button.parent() is self.identity_quote_row:
            self.identity_quote_layout.removeWidget(self.reload_button)
            self.reload_button.setParent(self._navigation_row_widget)
            self.reload_button.setStyleSheet("")
            self._navigation_row.insertWidget(1, self.reload_button)
            self.reload_button.show()
            self._arrange_identity_quote_row(force=True)
        self._navigation_row_widget.setVisible(not compact_general)
        self.return_button.setEnabled(not self._closing)
        self.return_button.setVisible(
            not suppressed and bool(self.context and self.context.has_source)
        )
        self._sync_original_rank_actions()
        if self._saved_snapshot_only:
            self.stock_search.setReadOnly(True)
            for button in (self.load_button, self.reload_button, self.previous_button, self.next_button):
                button.setEnabled(False)
            self.return_button.setVisible(True)
            self.return_button.setText("返回我的判斷")

    def request_rank_bookmark(self) -> bool:
        """只提出收藏目前已核驗的原排名 context，由 host 確認後保存。"""

        context = self.context
        report = self._loaded_report
        ranking = report.original_ranking if report is not None else None
        if (
            context is None
            or context.rank_context is None
            or ranking is None
            or ranking.status != "available"
            or context.rank_context.selected_stock_code != self._active_code
        ):
            reason = (
                ranking.reason
                if ranking is not None and ranking.status == "unknown"
                else "目前沒有已核驗、且與報告股票一致的原排名來源。"
            )
            self.favorite_original_ranking_button.setToolTip(
                f"來源未知或身份不一致，已停用收藏。原因：{reason}"
            )
            self._set_status(
                f"無法收藏原排名研究；來源仍保持未知。原因：{reason}",
                "warning",
            )
            return False
        self.rankBookmarkRequested.emit(context)
        return True

    def request_latest_research(self) -> bool:
        """以獨立 host 路由另開最新研究，保留目前 pinned context。"""

        context = self.context
        if context is None:
            return False
        if context.rank_context is not None:
            self.latestResearchRequested.emit(context)
        elif (
            context.source_kind
            in {"personal_h20_saved_cohort", "personal_h20_research_bookmark"}
            and self._loaded_report is not None
            and self._loaded_request_context == context
        ):
            evidence = self._personal_h20_evidence
            if (
                evidence is None
                or evidence.status != "available"
                or evidence.stock_code != context.stock_code
                or evidence.gross_return_bp is None
            ):
                return False
            # H20 來源仍由 host 以原 context 核身；host 另開乾淨的現況 context。
            self.latestResearchRequested.emit(context)
        elif self._has_historical_latest_action():
            # Host 需要原 context 建立並重驗歷史返回 frame；由 host 再建立乾淨的新查詢。
            self.latestResearchRequested.emit(context)
        elif self._loaded_report is not None and technical_history_saved_scope_limitation(self._loaded_report.research_context) is not None:
            self.latestResearchRequested.emit(ResearchStockContextDTO(
                stock_code=context.stock_code, stock_name=context.stock_name,
                source_kind="explicit_latest_stock_research", source_workspace="stock_research",
                source_label="使用者明確要求另開最新個股研究",
            ))
        else:
            return False
        return True

    def _has_historical_latest_action(self) -> bool:
        context = self.context
        report = self._loaded_report
        if (
            context is None
            or report is None
            or not context.stock_code
            or context.stock_code != self._active_code
            or report.stock_code != self._active_code
        ):
            return False
        snapshot = self._saved_projection_snapshot
        return bool(
            type(snapshot) is StockResearchReportProjectionSnapshot
            and snapshot.stock_code == self._active_code
            and snapshot.context == context
        )

    def _sync_original_rank_actions(self) -> None:
        context = self.context
        is_rank_context = bool(context is not None and context.rank_context is not None)
        report = self._loaded_report
        ranking = report.original_ranking if report is not None else None
        missing_saved_chart = bool(report is not None and not report.saved_technical_chart_json
                                  and technical_history_saved_scope_limitation(report.research_context) is not None)
        report_source_kind = (
            str(report.research_context.get("source_kind", "") or "")
            if report is not None
            else ""
        )
        context_source_kind = str(getattr(context, "source_kind", "") or "")
        is_personal_h20_saved = context_source_kind in {
            "personal_h20_saved_cohort",
            "personal_h20_research_bookmark",
        } and report_source_kind == context_source_kind
        h20_estimate_available = bool(
            is_personal_h20_saved
            and self._personal_h20_evidence is not None
            and self._personal_h20_evidence.status == "available"
            and self._personal_h20_evidence.stock_code == getattr(context, "stock_code", None)
            and self._personal_h20_evidence.gross_return_bp is not None
        )
        self.original_ranking_label.setVisible(is_rank_context)
        self.favorite_original_ranking_button.setVisible(is_rank_context)
        historical_latest_available = self._has_historical_latest_action()
        self.open_latest_rank_research_button.setVisible(
            is_rank_context or historical_latest_available or missing_saved_chart
        )
        if is_personal_h20_saved:
            self.open_latest_rank_research_button.setText(
                "查看目前個股行情與資料（獨立研究）"
            )
            self.open_latest_rank_research_button.setAccessibleName(
                "查看目前個股行情與資料（獨立研究）"
            )
            self.open_latest_rank_research_button.setToolTip(
                "原保存 H20 沒有綁定同版本價格／技術圖表。僅在 H20 預測已核驗可用時，"
                "另開目前一般個股研究；不修改原保存內容。"
            )
        elif is_rank_context:
            self.open_latest_rank_research_button.setText("另開最新研究")
            self.open_latest_rank_research_button.setAccessibleName("另開最新研究")
            self.open_latest_rank_research_button.setToolTip(
                "以新 context 開啟當下個股研究；不變更或覆蓋原保存來源。"
            )
        else:
            self.open_latest_rank_research_button.setText("另開最新可用資料")
            self.open_latest_rank_research_button.setAccessibleName("另開最新可用資料")
            self.open_latest_rank_research_button.setToolTip(
                "以獨立的新 context 查詢目前可用資料；保留原保存報告與來源身份。"
            )
        available = bool(
            is_rank_context
            and report is not None
            and ranking is not None
            and ranking.status == "available"
            and ranking.rank is not None
            and context is not None
            and context.rank_context is not None
            and context.rank_context.selected_stock_code == self._active_code
            and context.rank_context.period in {"day", "week"}
            and context.rank_context.direction in {"strong", "weak"}
        )
        self.favorite_original_ranking_button.setEnabled(
            available and not self._closing
        )
        self.open_latest_rank_research_button.setEnabled(
            (is_rank_context or historical_latest_available or missing_saved_chart)
            and (
                is_rank_context
                or (
                    report is not None
                    and bool(context is not None and context.stock_code == self._active_code)
                )
            )
            and (not is_personal_h20_saved or h20_estimate_available)
            and not self._closing
        )
        if not is_rank_context:
            self.original_ranking_label.clear()
            self.original_ranking_label.setToolTip("")
            return
        if ranking is None or ranking.status != "available":
            reason = (
                ranking.reason
                if ranking is not None and ranking.reason
                else "報告尚未取得已核驗的原排名 row。"
            )
            requested_mode = "週" if context.rank_context.period == "week" else "日"
            requested_direction = (
                "強勢 Top" if context.rank_context.direction == "strong" else "弱勢 Bottom"
            )
            self.original_ranking_label.setText(
                f"原始排名：未知（{requested_mode}／{requested_direction}）；"
                f"不以其他模式、價格或最新排名回填。原因：{reason}。"
                "可另開最新研究；這不會覆蓋原來源。"
            )
            self.favorite_original_ranking_button.setToolTip(
                f"目前原排名來源未核驗，禁止收藏。原因：{reason}"
            )
        else:
            requested_mode = "週" if ranking.period == "week" else "日"
            requested_direction = "強勢 Top" if ranking.direction == "strong" else "弱勢 Bottom"
            self.original_ranking_label.setText(
                f"已核驗原始排名：{requested_mode}／{requested_direction}｜"
                f"第 {ranking.rank} 名｜publisher 原始標籤：{ranking.native_score_label}｜"
                f"比較日 {ranking.comparison_date} → 最新日 {ranking.latest_date}｜"
                f"決策日 {ranking.decision_date}｜週期規則 {ranking.comparison_window_rule}"
            )
            self.favorite_original_ranking_button.setToolTip(
                "收藏此已核驗原排名版本；確認後保存來源 hash、研究母體與方法版本。"
            )
        context_rank = context.rank_context
        self.original_ranking_label.setToolTip(
            "\n".join(
                (
                    f"排名 manifest identity：{context_rank.rank_snapshot_id}",
                    f"排名 manifest SHA-256：{context_rank.source_hash}",
                    f"排名 root：{context_rank.ranking_root}",
                    f"父快照 identity／SHA-256：{context_rank.parent_snapshot_id}／{context_rank.parent_snapshot_hash}",
                    f"研究母體 SHA-256：{context_rank.research_universe_sha256}",
                    f"研究母體：{context_rank.research_universe_json}",
                    f"方法：{context_rank.method_name} {context_rank.method_version}｜契約 SHA-256：{context_rank.method_contract_sha256}",
                    f"引擎 SHA-256：{context_rank.engine_file_sha256}",
                    f"實際比較窗口：{'、'.join(context_rank.comparison_window_dates)}",
                    f"排名 row 保存順序：{context_rank.sort_key}／descending={context_rank.descending}",
                    "publisher numeric score 未公開；本報告不推導分數或勝率。",
                )
            )
        )

    def _render_report(self, report: StockResearchReportDTO) -> None:
        self._clear_saved_advice_summary()
        self._deferred_saved_source_options = {}
        self._loaded_report = report
        self._personal_h20_evidence = None
        self.personal_h20_label.setText("個人 H20 模型：等待此股受驗預測")
        self.personal_h20_load_button.setEnabled(True)
        self.personal_h20_load_button.setVisible(
            not self._saved_snapshot_only
            and getattr(self.context, "source_kind", "") not in {
                "personal_h20_research_bookmark", "personal_h20_saved_cohort",
            }
        )
        self.detail_tabs = None
        self._flow_details_toggle = None
        self._rendered_report_tabs = {"summary"}
        position_layout = self._reset_page("position")
        position_layout.addWidget(
            self._wrapped_label("尚未載入本次報告的持倉或封存情境投影。")
        )
        position_layout.addStretch()
        context = self.context
        if context is not None and context.ml_scope_mode == "current_stock_research":
            advice_identity = (
                f"保存 Advice 決策日：{context.decision_date or '未選保存來源'}"
            )
            self.query_as_of_label.setText(
                f"本次當下觀測日（as_of）：{report.as_of or '未知'}｜{advice_identity}｜"
                "當下 ML 為獨立研究，不併入保存 Advice。"
            )
        else:
            self.query_as_of_label.setText(
                f"本次研究查詢日（as_of）：{report.as_of or '未知'}"
            )
        self._sync_identity_label(report)
        self._arrange_identity_quote_row(force=True)
        if report.price_points:
            latest = report.price_points[-1]
            price_text = _decimal_text(latest.close_price) if latest.close_price is not None else "未知"
            change_text = _decimal_text(latest.change) if latest.change is not None else "未知"
            self._set_quote_summary(
                price_text,
                change_text,
                latest.data_date or "未知",
                change=latest.change,
                source_id=latest.source_id,
                available_at=latest.available_at,
                quality=latest.quality,
            )
        else:
            self._set_quote_summary("未知", "未知", "未知")
        latest_price_date = (report.price_points[-1].data_date if report.price_points else None) or "未知"
        identity = self._overview_version_identity()
        if identity == "目前一般個股研究":
            identity = "一般個股查詢（非即時報價）"
        self.context_scope_badge.setText(f"{identity}｜行情日 {latest_price_date}")
        self._render_market_status(report.market_status)
        self._render_official_attention(report.official_attention)
        self._summary_values["latest_price"].setText(_latest_price_text(report.price_points))
        self._summary_values["attention"].setText(
            _join_or_missing(
                report.attention_reasons,
                "目前沒有足夠資料支持額外關注理由。",
            )
        )
        self._summary_values["change"].setText(_price_change_text(report.price_points))
        self._summary_values["risk"].setText(
            _join_or_missing(
                report.key_risks,
                "目前沒有可呈現的風險／反證 row；不代表風險不存在。",
            )
        )
        self._summary_values["sufficiency"].setText(_report_sufficiency_text(report))
        self._summary_values["freshness"].setText(_freshness_text(report))
        self._summary_values["advice"].setText(_advice_summary(report.advice))
        next_step = _report_next_step(report)
        self._summary_values["next_step"].setText(next_step)
        self._set_five_question_summary(
            conclusion=_report_conclusion(report),
            reasons=(_report_pending_text(report),),
            next_step=next_step,
            evidence=_report_evidence_text(report),
            change=_price_change_text(report.price_points),
            risk=_report_risk_text(report),
            sufficiency=_report_limitations_text(report),
            reasons_title="待驗證條件",
        )
        self._toggle_five_question_details(self.summary_questions_toggle.isChecked())
        self.summary_focus.sufficiency_label.setText(
            "資料／模型限制：" + _report_limitations_text(report)
        )
        self._summary_question_full_text["sufficiency"] = (
            "資料／模型限制：" + _report_limitations_text(report)
        )
        self._toggle_five_question_details(self.summary_questions_toggle.isChecked())
        limitations = _join_or_missing(
            report.limitations,
            "來源未提供其他限制說明。",
        )
        self._find_widget("stockResearchLimitations").setText("完整來源限制與診斷請展開資料稽核。")
        self.summary_limitations_detail_label.setText(limitations)
        historical = _historical_portfolio_alert_summary(report.events)
        if historical:
            self.summary_limitations_detail_label.setText(limitations + "\n\n" + historical)

        self._render_sources(report)
        self._render_product_summary(report)
        self._render_summary_facets(report)
        self._render_overview_chart(report)
        lens = getattr(self, "current_lens", None)
        if lens is not None and lens.isVisible() and lens.code == report.stock_code:
            lens.replot()
        self._render_report_tab(self.tabs.currentIndex())
        self._page_warmup.start()
        self._set_navigation_state()
        self._sync_stock_search_controls()

    def _render_summary_facets(self, report: StockResearchReportDTO) -> None:
        self._remove_all_content(self.summary_facets_layout)
        revenue, revenue_ambiguous = _latest_monthly_revenue_observation(report.fundamentals)
        self._add_summary_facet(
            self.summary_facets_layout, "營收",
            value=("來源組別不唯一；摘要保留未知" if revenue_ambiguous else
                   _metric_text(revenue) if revenue is not None else "目前缺件"),
            date=(
                f"資料日 {revenue.as_of_date or '未知'}"
                + (f"｜期間 {revenue.period}" if revenue.period else "")
            ) if revenue is not None else "來源／期間待核對" if revenue_ambiguous else "資料日未知",
            frequency=_source_frequency_text(
                report.sources,
                (revenue.source_id,) if revenue is not None else (),
            ),
            state=_daily_status_text(revenue.quality) if revenue is not None else "待核對" if revenue_ambiguous else "缺件",
            tone=(
                "warning" if revenue_ambiguous
                else _quality_tone(revenue.quality) if revenue is not None
                else "missing"
            ),
            target="fundamental",
            tooltip=(status_detail(revenue.quality) if revenue is not None else
                     "月營收有多個無法合併的來源／版本／市場／單位組別。" if revenue_ambiguous else ""),
        )
        institutional_net = _flow_facet_summary_metrics("法人", report.institutional)
        self._add_metric_summary_facet(
            self.summary_facets_layout, "法人", institutional_net, "flows",
            missing_text="法人買賣超欄位缺件",
            required_keys=("foreign_investor_net", "investment_trust_net", "dealer_net"),
            sources=report.sources,
            compact=True,
        )
        credit_balances = _flow_facet_summary_metrics("信用", report.credit)
        self._add_metric_summary_facet(
            self.summary_facets_layout, "信用", credit_balances, "flows",
            missing_text="融資／融券餘額缺件",
            required_keys=("margin_balance", "short_balance"),
            sources=report.sources,
            compact=True,
        )
        tiers = _flow_facet_summary_metrics("集保", report.shareholding)
        if tiers:
            self._add_metric_summary_facet(
                self.summary_facets_layout, "集保", tiers, "flows",
                required_keys=("large_holder_ratio_bp", "retail_holder_ratio_bp", "dispersion_index_bp"),
                sources=report.sources,
                compact=True,
            )
        else:
            tier = next((item for item in report.shareholding if item.key == "shareholding_tiers"), None)
            self._add_summary_facet(
                self.summary_facets_layout, "集保",
                value="級距原表可查" if tier is not None else "目前缺件",
                date=(tier.data_as_of or "資料日未知") if tier is not None else "資料日未知",
                frequency=_source_frequency_text(
                    report.sources, (tier.source_id,) if tier is not None else (),
                ),
                state=_daily_status_text(tier.quality) if tier is not None else "缺件",
                tone=_quality_tone(tier.quality) if tier is not None else "missing",
                target="flows",
                tooltip=status_detail(tier.quality) if tier is not None else "",
            )
        self._summary_facet_columns = None
        self._arrange_summary_facets()

    def _add_summary_facet(
        self, layout: QGridLayout, title: str, *, value: str,
        date: str, frequency: str = "未知", state: str, target: str,
        tone: str = "info", tooltip: str = "",
    ) -> None:
        card = QGroupBox(title)
        card.setObjectName(f"stockResearchSummaryFacet_{title}")
        card_layout = QVBoxLayout(card)
        card_layout.setContentsMargins(6, 6, 6, 6)
        card_layout.setSpacing(3)
        meta_row = QHBoxLayout()
        meta_row.setContentsMargins(0, 0, 0, 0)
        meta_row.setSpacing(4)
        date_with_frequency = f"{date}｜頻率 {frequency}"
        date_label = QLabel(date_with_frequency)
        date_label.setObjectName(f"stockResearchSummaryFacetDate_{title}")
        date_label.setAccessibleName(f"{title}資料日、期間與頻率")
        date_label.setWordWrap(True)
        date_label.setTextFormat(Qt.TextFormat.PlainText)
        date_label.setToolTip(f"{title}資料日期／期間：{date}；頻率：{frequency}")
        date_label.setStyleSheet(
            f"color: {MIDNIGHT_ANALYST.text_secondary}; font-size: 9pt; padding: 2px 0;"
        )
        state_label = QLabel(state)
        state_label.setObjectName(f"stockResearchSummaryFacetState_{title}")
        state_label.setAccessibleName(f"{title}資料品質與狀態")
        state_label.setWordWrap(True)
        state_label.setTextFormat(Qt.TextFormat.PlainText)
        state_label.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        state_label.setToolTip(f"{title}資料狀態：{state}")
        tone = tone if tone in {"observed", "warning", "missing", "info"} else "info"
        tone_color = {
            "observed": MIDNIGHT_ANALYST.status_success,
            "warning": MIDNIGHT_ANALYST.status_warning,
            "missing": MIDNIGHT_ANALYST.status_error,
            "info": MIDNIGHT_ANALYST.status_info,
        }[tone]
        state_label.setProperty("qualityTone", tone)
        state_label.setStyleSheet(
            f"color: {tone_color}; background: {MIDNIGHT_ANALYST.surface_1}; "
            f"border: 1px solid {tone_color}; border-radius: 5px; "
            "padding: 2px 5px; font-size: 9pt; font-weight: 700;"
        )
        meta_row.addWidget(date_label, 1)
        meta_row.addWidget(state_label)
        card_layout.addLayout(meta_row)

        label = QLabel(value)
        label.setObjectName(f"stockResearchSummaryFacetText_{title}")
        label.setAccessibleName(f"{title}原值與缺件說明")
        label.setWordWrap(True)
        label.setTextFormat(Qt.TextFormat.PlainText)
        label.setStyleSheet(
            f"color: {MIDNIGHT_ANALYST.text_primary}; font-size: 10pt; font-weight: 600;"
        )
        label.setToolTip(
            (f"資料日期／期間：{date}\n資料頻率：{frequency}\n資料品質／狀態：{state}\n" + tooltip).strip()
            if tooltip else f"資料日期／期間：{date}\n資料頻率：{frequency}\n資料品質／狀態：{state}"
        )
        card_layout.addWidget(label)
        action_row = QHBoxLayout()
        action_row.setContentsMargins(0, 0, 0, 0)
        action_row.addStretch(1)
        button = QToolButton()
        button.setText("查看 →")
        button.setObjectName(f"stockResearchSummaryFacetOpen_{title}")
        button.setStyleSheet(
            "QToolButton { padding: 1px 4px; min-height: 18px; font-size: 9pt; }"
        )
        button.setAutoRaise(True)
        button.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextOnly)
        button.setAccessibleName(f"查看{title}研究章節")
        button.setToolTip(f"前往完整的{title}研究章節；不會重新查詢資料。")
        button.clicked.connect(lambda _checked=False, key=target: self.focus_section(key))
        action_row.addWidget(button)
        card_layout.addLayout(action_row)
        layout.addWidget(card, layout.count(), 0)

    def _add_metric_summary_facet(
        self, layout: QGridLayout, title: str, metrics: Sequence[StockMetricDTO],
        target: str, *, missing_text: str = "目前缺件", required_keys: Sequence[str] = (),
        sources: Sequence[StockReportSourceDTO] = (), compact: bool = False,
    ) -> None:
        value, date, state, tooltip = _summary_metric_payload(
            metrics, missing_text, include_all=bool(required_keys) and not compact,
        )
        missing_keys = tuple(key for key in required_keys if not any(item.key == key for item in metrics))
        if missing_keys and metrics:
            labels = {
                "foreign_investor_net": "外資買賣超",
                "investment_trust_net": "投信買賣超",
                "dealer_net": "自營商買賣超",
                "margin_balance": "融資餘額",
                "short_balance": "融券餘額",
                "large_holder_ratio_bp": "大額持有人比例",
                "retail_holder_ratio_bp": "小額持有人比例",
                "dispersion_index_bp": "持股分散指標",
            }
            value += "\n缺件：" + "、".join(labels.get(key, key) for key in missing_keys)
            state = "部分缺件"
        self._add_summary_facet(
            layout, title, value=value, date=date,
            frequency=_source_frequency_text(sources, tuple(item.source_id for item in metrics)),
            state=state,
            tone=_summary_facet_quality_tone(metrics, required_keys),
            tooltip=tooltip,
            target=target,
        )

    def _render_product_summary(self, report: StockResearchReportDTO) -> None:
        """首屏同步來源可用性與操作；原始 pins 留於進階明細。"""
        self._clear_saved_advice_summary()
        refusal = ""
        try:
            summary = build_stock_research_product_summary(
                report,
                self._personal_h20_evidence,
                h20_price_chart=self._current_h20_price_chart_projection(report),
            )
        except (TypeError, ValueError) as exc:
            self._personal_h20_evidence = None
            refusal = str(exc)
            summary = build_stock_research_product_summary(report)
            self.personal_h20_label.setText("個人 H20 模型：與所選保存來源不一致，這份估計不可使用。")
            self.personal_h20_label.setToolTip(refusal)
        next_step = (
            "返回原模型名單核對來源後重新載入；目前報告仍可研究。"
            if refusal else summary.next_step
        )
        # 使用既有產品投影的白話相對基準判讀，也沿用其欄位衝突拒絕。
        return_notes = tuple(
            note for note in summary.advanced_notes
            if note.startswith(("另一份 H5 研究：", "H5 "))
        )
        if return_notes:
            prediction_count = sum(
                1
                for value in report.ml.predicted_benchmark_excess_return_bp.values()
                if type(value) is int
            )
            full_prediction_note = (
                f"\n完整 ML 估計共 {prediction_count} 項，請至「資料稽核」查看。"
                if prediction_count > 3
                else ""
            )
            return_text = (
                "\n".join(return_notes)
                + full_prediction_note
                + "\n僅供研究，不是獲利機率或已驗證收益；期間定義與資格請核對完整模型證據。"
            )
        elif report.ml.predicted_benchmark_excess_return_bp:
            return_text = _ml_estimate_summary(
                report.ml, personal_h20_context=bool(
                    self._personal_h20_evidence is not None
                    and self._personal_h20_evidence.status == "available"
                )
            )
        else:
            return_text = "報酬研究：這份報告沒有可核驗的基準超額報酬估計；不能判定獲利機率。"
        self.overview_return_label.setText(return_text)
        has_h20_estimate = (
            self._personal_h20_evidence is not None
            and self._personal_h20_evidence.status == "available"
        )
        context = self.context
        explicit_h20_context = bool(
            context is not None and context.source_kind.startswith("personal_h20")
        )
        if self._product_layout_enabled and not has_h20_estimate and not explicit_h20_context and not refusal:
            next_step = "先核對行情日與主要反證；需要追蹤時可保存這次研究判斷。"
        self._summary_values["next_step"].setText(next_step)
        evidence_text = _report_evidence_text(report)
        if summary.holding_relation:
            evidence_text += (
                "\n持倉關係（獨立持倉欄位，非上述行情來源）："
                + summary.holding_relation
            )
        if has_h20_estimate:
            reasons = summary.reasons
            reasons_title = "模型研究依據（H20）"
            raw_current_reasons: tuple[str, ...] = ()
        elif context is not None and context.ml_scope_mode == "current_stock_research":
            current_reasons = _current_stock_research_rule_reasons(report)
            raw_current_reasons = current_reasons
            reasons = tuple(_display_current_technical_reason(item) for item in current_reasons) or (
                "目前沒有可追溯的當下技術線索。",
            )
            reasons_title = (
                f"本次技術線索（查詢日 {report.as_of or '未知'}；各欄資料日另列）"
            )
        else:
            raw_current_reasons = ()
            saved_advice, _status = self._bound_saved_advice(report)
            selected_rules = (
                report.advice.rule_reasons if saved_advice is not None else ()
            )
            reasons = selected_rules or (
                "沒有可核對的已選保存推薦理由；不以其他來源代替。",
            )
            reasons_title = "當時保存的推薦判斷"
        sufficiency = "" if has_h20_estimate else _report_limitations_text(report)
        if self._product_layout_enabled and not has_h20_estimate:
            sufficiency = (
                _report_sufficiency_text(report)
                + f"；模型：{_quality_label(report.ml.status)}。僅供研究，不能當正式建議；完整缺件原因見資料稽核。"
            )
        self._set_five_question_summary(
            conclusion=summary.conclusion if has_h20_estimate else _report_conclusion(report),
            reasons=reasons,
            next_step=next_step, evidence=evidence_text,
            change=_price_change_text(report.price_points),
            risk=summary.risks if has_h20_estimate else _report_risk_text(report),
            sufficiency=sufficiency,
            reasons_title=reasons_title,
        )
        raw_reasons_text = "\n".join(raw_current_reasons)
        self.summary_focus.reasons_label.setToolTip(
            "<qt>" + "<br>".join(html_escape(item) for item in raw_current_reasons) + "</qt>"
            if raw_current_reasons else ""
        )
        self.summary_focus.reasons_label.setAccessibleDescription(raw_reasons_text)
        self._toggle_five_question_details(self.summary_questions_toggle.isChecked())
        self._render_saved_advice_summary(report)
        states = list(summary.status_lines)
        if refusal:
            states[2] = "模型可用性：H20 與所選保存來源不一致；這份估計不可使用。"
        self._find_widget("stockResearchLimitations").setText("\n".join(states))
        details = "\n".join(summary.advanced_notes)
        if refusal:
            details += "\nH20 來源拒絕診斷：" + refusal
        historical = _historical_portfolio_alert_summary(report.events)
        self.summary_limitations_detail_label.setText(
            details + ("\n\n" + historical if historical else "")
        )

    def _bound_saved_advice(self, report: StockResearchReportDTO) -> tuple[Any | None, str]:
        """只回傳明選、同股、同來源且原日期吻合的保存 Advice。"""

        context = self.context
        if context is None or not str(context.result_id or "").strip():
            return None, "not_selected"
        recommendation = report.advice.recommendation
        if (
            context.stock_code.strip() != report.stock_code.strip()
            or recommendation is None
            or recommendation.stock_code.strip() != report.stock_code.strip()
        ):
            return None, "stock_mismatch"
        if (
            self._loaded_context_identity is None
            or self._loaded_context_identity
            != self._context_identity(context, report.stock_code)
        ):
            return None, "source_mismatch"
        if (
            not context.decision_date
            or not context.data_date
            or not recommendation.decision_date
            or not recommendation.data_as_of_date
            or recommendation.decision_date != context.decision_date
            or recommendation.data_as_of_date != context.data_date
        ):
            return None, "date_mismatch"
        return recommendation, "bound"

    @staticmethod
    def _summary_reason_excerpt(reason: str, *, limit: int = 52) -> str:
        return reason if len(reason) <= limit else reason[:limit].rstrip() + "…"

    def _render_saved_advice_summary(self, report: StockResearchReportDTO) -> None:
        recommendation, status = self._bound_saved_advice(report)
        label = self.summary_saved_advice_label
        if recommendation is None:
            if status == "not_selected":
                text = (
                    "當時保存的推薦判斷：尚未明確選取保存來源；"
                    "不以本次技術線索或 ML 補入。"
                )
                tooltip = text
            else:
                text = (
                    "當時保存的推薦判斷：無法核對目前股票、來源或原決策日／資料日；"
                    "理由不顯示。"
                )
                tooltip = text
            label.setText(text)
            label.setToolTip(tooltip)
            return

        positive = tuple(reason for reason in recommendation.why_reasons if reason.strip())
        negative = tuple(reason for reason in recommendation.why_not_reasons if reason.strip())
        positive_excerpt = (
            self._summary_reason_excerpt(positive[0]) if positive else "未提供"
        )
        negative_excerpt = (
            self._summary_reason_excerpt(negative[0])
            if negative
            else "未提供反對理由；缺少反對證據不代表支持。"
        )
        text = (
            f"當時保存的推薦判斷（決策日 {recommendation.decision_date}｜"
            f"資料日 {recommendation.data_as_of_date}）\n"
            f"支持理由：{positive_excerpt}\n反對／限制：{negative_excerpt}"
        )
        tooltip = (
            f"當時保存的推薦判斷（決策日 {recommendation.decision_date}｜"
            f"資料日 {recommendation.data_as_of_date}）\n"
            f"支持理由：{'；'.join(positive) if positive else '未提供'}\n"
            f"反對／限制：{'；'.join(negative) if negative else '未提供；缺少反對證據不代表支持。'}\n"
            f"風險：{'；'.join(recommendation.risk_reasons) if recommendation.risk_reasons else '未提供'}\n"
            f"失效條件：{'；'.join(recommendation.invalidation_conditions) if recommendation.invalidation_conditions else '未提供'}"
        )
        label.setText(text)
        label.setToolTip(tooltip)

    def _clear_saved_advice_summary(self) -> None:
        label = getattr(self, "summary_saved_advice_label", None)
        if label is not None:
            label.setText("")
            label.setToolTip("")

    def set_personal_h20_evidence(self, evidence: object) -> None:
        if self._saved_projection_snapshot is not None:
            return
        from app_module.recommendation.personal_h20_product_evidence import (
            PersonalH20ProductEvidence, personal_h20_product_text,
        )
        if not isinstance(evidence, PersonalH20ProductEvidence):
            return
        context = self._loaded_request_context or self.context
        if context is None or evidence.stock_code != context.stock_code:
            return
        if self._loaded_request_context is not None and self.context != self._loaded_request_context:
            return
        is_saved_h20 = context.source_kind in {
            "personal_h20_saved_cohort",
            "personal_h20_research_bookmark",
        }
        if is_saved_h20:
            if evidence.status == "available":
                expected_source = (
                    evidence.prediction_id
                    if context.source_kind == "personal_h20_saved_cohort"
                    else context.source_id
                )
                if (
                    evidence.candidate_id != context.profile_id
                    or evidence.decision_date != context.decision_date
                    or evidence.source_date != context.data_date
                    or context.source_id != expected_source
                ):
                    return
                try:
                    observed_at = datetime.fromisoformat(evidence.observed_at or "")
                except ValueError:
                    return
                if observed_at.tzinfo is None or observed_at.utcoffset() is None:
                    return
                if observed_at > datetime.now(timezone.utc):
                    return
            self._personal_h20_evidence = evidence
            self.personal_h20_label.setToolTip(evidence.reason)
            self.personal_h20_label.setText(personal_h20_product_text(evidence))
            if self._loaded_report is None:
                return
        elif self._loaded_report is None or evidence.stock_code != self._loaded_report.stock_code:
            return
        cutoff = _stock_chart_cutoff_date(self._loaded_report, context)
        if evidence.status == "available":
            observed = datetime.fromisoformat(evidence.observed_at or "")
            now = datetime.now(timezone.utc)
            if observed > now:
                return
            current_scope = context is not None and (
                context.source_kind == "explicit_latest_stock_research"
                or (context.ml_scope_mode == "current_stock_research"
                    and context.source_kind != "daily_market_research_snapshot")
            )
            if current_scope and not _current_h20_observation_allows(
                evidence, self._loaded_report, context, now=now
            ):
                return
        if evidence.decision_date and (not cutoff or evidence.decision_date > cutoff):
            if not _current_h20_observation_allows(
                evidence, self._loaded_report, context, now=datetime.now(timezone.utc)
            ):
                return
        if evidence.status == "unavailable":
            self._personal_h20_evidence = evidence
            self._render_product_summary(self._loaded_report)
            self.personal_h20_label.setText(
                "個人 H20 模型：模型資料暫時無法驗證；查看提示中的來源診斷，重新載入可重試。"
            )
            self.personal_h20_label.setToolTip(evidence.reason)
            self._sync_original_rank_actions()
            return
        self.personal_h20_label.setToolTip("")
        self.personal_h20_label.setText(personal_h20_product_text(evidence))
        self._personal_h20_evidence = evidence
        self._render_product_summary(self._loaded_report)
        self._sync_original_rank_actions()

    def set_personal_h20_price_chart(
        self,
        projection: object,
        *,
        context: ResearchStockContextDTO,
        expected_capture_sha256: str | None = None,
        expected_origin_identity_sha256: str | None = None,
        reason_code: str | None = None,
    ) -> bool:
        """顯示由 H20 verified view 純投影的同次來源價格；不讀報告服務。"""

        if self._saved_projection_snapshot is not None:
            return False
        if (self.context != context
                or context.source_kind not in {
                    "personal_h20_saved_cohort",
                    "personal_h20_research_bookmark",
                }
                or self._loaded_request_context not in (None, context)):
            return False
        if projection is None:
            self._personal_h20_price_chart_projection = None
            self._personal_h20_price_chart_reason_code = reason_code
            self._render_personal_h20_price_chart(None, context, reason_code=reason_code)
            return True
        if type(projection) is not PersonalH20PriceChartProjectionV1:
            return False
        evidence = self._personal_h20_evidence
        if (
            evidence is None
            or evidence.status != "available"
            or expected_capture_sha256 is None
            or expected_origin_identity_sha256 is None
        ):
            return False
        try:
            assert_personal_h20_price_chart_projection_binding(
                projection,
                stock_code=context.stock_code,
                source_kind=context.source_kind,
                manifest_sha256=context.source_snapshot_hash,
                decision_date=context.decision_date,
                candidate_id=evidence.candidate_id or "",
                contract_hash=context.source_version,
                cycle_id=context.source_snapshot_id,
                sample_id=evidence.sample_id or "",
                prediction_id=evidence.prediction_id or "",
                source_date=evidence.source_date,
                feature_as_of_date=evidence.feature_date,
                capture_sha256=expected_capture_sha256,
                origin_identity_sha256=expected_origin_identity_sha256,
            )
        except (TypeError, ValueError):
            return False
        self._personal_h20_price_chart_reason_code = None
        self._personal_h20_price_chart_projection = projection
        self._render_personal_h20_price_chart(projection, context, reason_code=None)
        report = self._loaded_report
        if (report is not None and report.stock_code == context.stock_code
                and self._loaded_request_context == context):
            self._render_product_summary(report)
        return True

    def clear_personal_h20_price_chart(self) -> None:
        """清除切換或取消操作前的 H20 同次來源圖，避免舊圖殘留。"""

        self._personal_h20_price_chart_projection = None
        self._personal_h20_price_chart_reason_code = None
        self.personal_h20_price_chart_group.hide()
        self._remove_personal_h20_price_chart_widget()
        self.personal_h20_price_chart_status.setToolTip("")
        self.personal_h20_price_table.setModel(
            StockReportTableModel(("資料日", "開盤", "最高", "最低", "收盤", "成交量"), (), self.personal_h20_price_table)
        )

    def _remove_personal_h20_price_chart_widget(self) -> None:
        chart = self.personal_h20_price_chart_widget
        if chart is None:
            return
        layout = self.personal_h20_price_chart_group.layout()
        if layout is not None:
            layout.removeWidget(chart)
        chart.hide()
        chart.setParent(None)
        chart.deleteLater()
        self.personal_h20_price_chart_widget = None

    def _current_h20_price_chart_projection(
        self,
        report: StockResearchReportDTO,
    ) -> PersonalH20PriceChartProjectionV1 | None:
        context = self._loaded_request_context or self.context
        projection = self._personal_h20_price_chart_projection
        if (projection is None or context is None
                or context.source_kind not in {
                    "personal_h20_saved_cohort",
                    "personal_h20_research_bookmark",
                }
                or context.stock_code != report.stock_code
                or projection.stock_code != report.stock_code
                or projection.manifest_sha256 != context.source_snapshot_hash
                or projection.decision_date != context.decision_date):
            return None
        evidence = self._personal_h20_evidence
        if evidence is None or evidence.status != "available":
            return None
        try:
            assert_personal_h20_price_chart_projection_binding(
                projection,
                stock_code=context.stock_code,
                source_kind=context.source_kind,
                manifest_sha256=context.source_snapshot_hash,
                decision_date=context.decision_date,
                candidate_id=evidence.candidate_id or "",
                contract_hash=context.source_version,
                cycle_id=context.source_snapshot_id,
                sample_id=evidence.sample_id or "",
                prediction_id=evidence.prediction_id or "",
                source_date=evidence.source_date,
                feature_as_of_date=evidence.feature_date,
                capture_sha256=projection.capture_sha256,
                origin_identity_sha256=(
                    context.source_id
                    if context.source_kind == "personal_h20_research_bookmark"
                    else None
                ),
            )
        except (TypeError, ValueError):
            return None
        return projection

    def _render_personal_h20_price_chart(
        self,
        projection: PersonalH20PriceChartProjectionV1 | None,
        context: ResearchStockContextDTO,
        *,
        reason_code: str | None,
    ) -> None:
        is_saved_h20 = context.source_kind in {
            "personal_h20_saved_cohort",
            "personal_h20_research_bookmark",
        }
        self.personal_h20_price_chart_group.setVisible(is_saved_h20)
        if not is_saved_h20:
            return
        if projection is None:
            self._remove_personal_h20_price_chart_widget()
            self.personal_h20_price_chart_status.setToolTip("")
            self.personal_h20_price_table.setModel(
                StockReportTableModel(
                    ("資料日", "開盤", "最高", "最低", "收盤", "成交量"),
                    (),
                    self.personal_h20_price_table,
                )
            )
            reason = {
                "chart_capacity_exceeded": "價格圖超出受限顯示容量",
                "chart_observer_failed": "價格旁路讀取未能完整核驗",
            }.get(reason_code or "", "尚無同次終態核驗的 H20 OHLCV 價格")
            self.personal_h20_price_chart_status.setText(
                f"{reason}；保留缺件，不混入其他報告或目前行情。"
                "MA20／MA60 未由此來源提供，本頁不重算。"
            )
            return
        if projection.status != "available" or not projection.points:
            self._remove_personal_h20_price_chart_widget()
            self.personal_h20_price_chart_status.setToolTip("")
            self.personal_h20_price_table.setModel(
                StockReportTableModel(
                    ("資料日", "開盤", "最高", "最低", "收盤", "成交量"),
                    (),
                    self.personal_h20_price_table,
                )
            )
            self.personal_h20_price_chart_status.setText(
                "H20 價格來源仍未知或未完整核驗；此圖保留缺件。"
                "資料可得時間未知；不授歷史 PIT 或可交易資格。"
            )
            return
        points = tuple(
            StockPricePointDTO(
                data_date=point.trading_date,
                open_price=point.open_price,
                high_price=point.high_price,
                low_price=point.low_price,
                close_price=point.close_price,
                volume=point.volume,
                source_id="personal_h20_saved_source",
                source_snapshot_hash=projection.manifest_sha256,
                quality="research_only",
            )
            for point in projection.points
        )
        first_date = points[0].data_date
        last_date = points[-1].data_date
        available_status = (
            f"H20 同次來源 OHLCV：{first_date} 至 {last_date}，共 {len(points)} 列。"
            "資料可得時間未知；只供保存來源重述，不授歷史 PIT 或可交易資格。"
            "成交量沿來源正規化；MA20／MA60 未核驗，不重算。"
        )
        rows = tuple(
            (
                point.data_date,
                _chart_exact_decimal_text(point.open_price),
                _chart_exact_decimal_text(point.high_price),
                _chart_exact_decimal_text(point.low_price),
                _chart_exact_decimal_text(point.close_price),
                _chart_integer_text(point.volume),
            )
            for point in points
        )
        self.personal_h20_price_table.setModel(
            StockReportTableModel(
                ("資料日", "開盤", "最高", "最低", "收盤", "成交量"),
                rows,
                self.personal_h20_price_table,
                numeric_columns=(1, 2, 3, 4, 5),
            )
        )
        self.personal_h20_price_chart_status.setText(available_status)
        self.personal_h20_price_chart_status.setToolTip("")
        chart = self.personal_h20_price_chart_widget
        try:
            if chart is None:
                chart = StockPriceChartWidget()
                chart.setObjectName("stockResearchPersonalH20PriceChartWidget")
            chart.set_points(points)
            if self.personal_h20_price_chart_widget is None:
                layout = self.personal_h20_price_chart_group.layout()
                if layout is None:
                    raise RuntimeError("personal_h20_price_chart_layout_unavailable")
                layout.addWidget(chart)
                self.personal_h20_price_chart_widget = chart
            chart.show()
        except Exception as exc:
            if chart is not None:
                layout = self.personal_h20_price_chart_group.layout()
                if layout is not None:
                    layout.removeWidget(chart)
                chart.hide()
                chart.setParent(None)
                chart.deleteLater()
            self.personal_h20_price_chart_widget = None
            self.personal_h20_price_chart_status.setText(
                available_status + "原生圖表無法呈現；下方仍保留同次來源精確 OHLCV 資料。"
            )
            self.personal_h20_price_chart_status.setToolTip(
                str(exc).splitlines()[0][:300] if str(exc) else "H20 圖表初始化失敗"
            )

    def _on_report_tab_changed(self, index: int) -> None:
        """只在使用者進入分頁時繪製有限內容，不重讀 service。"""

        self._sync_section_selector(index)
        self._render_report_tab(index)
        self._page_warmup.start()

    def _prepare_next_report_tab(self) -> None:
        if self._closing or self._loaded_report is None or not self.isVisible():
            return
        for index, key in ((1, "price"), (3, "flows"), (2, "fundamental"),
                           (4, "position"), (5, "decision")):
            if key not in self._rendered_report_tabs:
                self._render_report_tab(index)
                self._page_warmup.start()
                break

    def showEvent(self, event: Any) -> None:  # noqa: N802
        super().showEvent(event)
        self._page_warmup.start()

    def _render_report_tab(self, index: int) -> None:
        report = self._loaded_report
        page_ids = ("summary", "price", "fundamental", "flows", "position", "decision")
        if report is None or index < 0 or index >= len(page_ids):
            return
        page_id = page_ids[index]
        if page_id in self._rendered_report_tabs:
            return
        if page_id == "price":
            self._render_price(report)
        elif page_id == "fundamental":
            self._render_fundamental(report)
        elif page_id == "flows":
            self._render_flows(report)
        elif page_id == "position":
            self._render_position(report.position, report.portfolio_scenario)
        elif page_id == "decision":
            self._render_decision(report)
        self._rendered_report_tabs.add(page_id)

    def _render_sources(self, report: StockResearchReportDTO) -> None:
        rows = []
        for source in report.sources:
            rows.append(
                (
                    source.source_label,
                    _quality_label(source.status, dimension="load"),
                    _quality_label(source.quality),
                    source.data_as_of or "—",
                    source.available_at or "—",
                    _coverage_status_label(source.coverage_status)
                    if source.coverage_status
                    else _quality_label(source.freshness),
                    source.version or "—",
                    str(source.row_count),
                    source.frequency or "—",
                    source.expected_period or "—",
                    source.freshness_reason or "—",
                )
            )
        if not rows:
            rows = [("—", "缺資料", "—", "—", "—", "未知", "—", "0", "—", "—", "—")]
        self.sources_table.setModel(
            StockReportTableModel(
                (
                    "來源",
                    "來源狀態",
                    "品質",
                    "資料日",
                    "資料可得時間",
                    "更新狀態",
                    "版本",
                    "筆數",
                    "更新週期",
                    "預期資料期",
                    "更新說明",
                ),
                rows,
                self.sources_table,
                tooltips=(
                    tuple(
                        "\n".join(
                            item
                            for item in (
                                f"來源狀態：{_quality_detail(source.status, dimension='load')}",
                                f"資料品質：{_quality_detail(source.quality)}",
                                f"更新狀態：{_quality_detail(source.freshness)}",
                                f"市場 coverage：{_coverage_status_label(source.coverage_status)}"
                                if source.coverage_status
                                else "",
                                "；".join(source.limitations),
                            )
                            if item
                        )
                        for _ in range(11)
                    )
                    for source in report.sources
                ) if report.sources else None,
            )
        )
        self.sources_table.resizeColumnsToContents()
        ensure_visible_rows(self.sources_table, 5)

    def set_chart_marker_evidence(
        self, candidates: Sequence[StockChartMarkerDTO],
        identities: Sequence[StockChartMarkerIdentityDTO],
    ) -> None:
        """中央 reader 可注入已核記錄 pins；不讀帳本、不從研究 event 猜成交。"""
        if self._saved_projection_snapshot is not None:
            return
        self._chart_marker_candidates = tuple(candidates)
        self._chart_marker_identities = tuple(identities)
        if self._loaded_report is not None and "price" in self._rendered_report_tabs:
            self._render_price(self._loaded_report)

    def set_chart_marker_reader(
        self, reader: StockResearchChartMarkerReader | None,
        request: StockChartMarkerReadRequest | None,
    ) -> None:
        """注入既存唯讀來源與獨立 custody pins；每次畫圖重新核對 scope。"""
        if self._saved_projection_snapshot is not None:
            return
        if (
            reader is None
            and request is None
            and self._chart_marker_reader is None
            and self._chart_marker_read_request is None
            and not self._chart_marker_candidates
            and not self._chart_marker_identities
            and not self._chart_marker_diagnostics
        ):
            return
        self._chart_marker_reader = reader
        self._chart_marker_read_request = request
        self._chart_marker_candidates = ()
        self._chart_marker_identities = ()
        self._chart_marker_diagnostics = ()
        if self._loaded_report is not None and "price" in self._rendered_report_tabs:
            self._render_price(self._loaded_report)

    def _current_chart_history_scope(
        self, report: StockResearchReportDTO
    ) -> dict[str, object] | None:
        """只允許明確的目前個股查詢讀取額外 SQLite 歷史。"""
        if self._saved_snapshot_only or self._saved_projection_snapshot is not None:
            return None
        context: dict[str, object] = dict(report.research_context)
        if not context and self._loaded_request_context is None:
            # 無來源脈絡是本頁直接輸入代號的一般查詢；保存頁在上方已拒絕。
            context = {
                "source_kind": "explicit_latest_stock_research",
                "ml_scope_mode": "current_stock_research",
            }
        if technical_history_saved_scope_limitation(context):
            return None
        if any(str(context.get(key, "") or "").strip() for key in (
            "result_id", "source_snapshot_id", "source_snapshot_hash"
        )):
            return None
        if not (
            context.get("source_kind") == "explicit_latest_stock_research"
            or context.get("ml_scope_mode") == "current_stock_research"
        ):
            return None
        return context

    def _start_chart_history_read(
        self, report: StockResearchReportDTO, cutoff_date: str | None
    ) -> None:
        """背景讀長歷史；結果必須仍屬目前報告才可套用。"""
        if (
            self._chart_history_request_id == self._request_id
            or self._closing
            or self._loaded_report is not report
            or self._active_code != report.stock_code
        ):
            return
        scope = self._current_chart_history_scope(report)
        config = getattr(self.service, "config", None)
        db_path = getattr(config, "db_file", None) or getattr(config, "sqlite_db_file", None)
        if scope is None or not db_path or not cutoff_date or not report.price_points:
            return
        if cutoff_date != report.as_of:
            return
        request_id = self._request_id
        context_identity = self._loaded_context_identity
        self._chart_history_request_id = request_id
        self._chart_history_error = ""

        def task(cancel_callback=None) -> StockChartHistoryResult:
            return StockChartHistoryReadService(db_path).read_history(
                report.stock_code, research_context=scope,
                saved_projection_snapshot=False, cutoff_date=cutoff_date,
                cancel_callback=cancel_callback,
            )

        worker = TaskWorker(task)
        self._chart_history_worker = worker
        self._workers.add(worker)

        def still_current() -> bool:
            return bool(
                not self._closing
                and request_id == self._request_id
                and self._loaded_report is report
                and self._active_code == report.stock_code
                and self._loaded_context_identity == context_identity
                and self._current_chart_history_scope(report) == scope
                and _stock_chart_cutoff_date(report, self._loaded_request_context) == cutoff_date
            )

        def completed(result: object) -> None:
            if not still_current():
                return
            try:
                if not isinstance(result, StockChartHistoryResult):
                    raise StockChartHistoryProjectionError("invalid_history_result")
                self._chart_history_projection = project_current_chart_history(
                    report, result, scope=scope,
                    saved_projection_snapshot=False, cutoff_date=cutoff_date,
                )
                self._extended_chart_history_cache[(report.stock_code, cutoff_date or "")] = self._chart_history_projection
                self._chart_history_error = ""
            except (StockChartHistoryProjectionError, ValueError) as exc:
                self._chart_history_projection = None
                self._chart_history_error = str(exc) or "history_projection_failed"
            self._render_price(report)

        def failed(error: object) -> None:
            if still_current():
                self._chart_history_projection = None
                self._chart_history_error = (str(error).splitlines() or ["history_read_failed"])[0]
                self._render_price(report)

        def cleanup() -> None:
            if self._chart_history_worker is worker:
                self._chart_history_worker = None
            self._worker_finished(worker)

        worker.finished.connect(completed)
        worker.error.connect(failed)
        worker.native_thread_finished.connect(cleanup)
        worker.start()

    def _sync_chart_date_to_tables(
        self, chart: StockPriceChartWidget | LightweightStockChartWidget, data_date: str
    ) -> None:
        if self._chart_widget is not chart or self._closing:
            return
        page = self._page_layouts["price"].parentWidget()
        if page is None:
            return
        for name in ("stockResearchPriceHistoryTable",):
            tables = page.findChildren(QTableView, name)
            table = tables[-1] if tables else None
            if table is None or table.model() is None:
                continue
            model = table.model()
            for row in range(model.rowCount()):
                index = model.index(row, 0)
                if index.data() == data_date:
                    table.setCurrentIndex(index)
                    table.selectRow(row)
                    table.scrollTo(index)
                    break

    @staticmethod
    def _chart_viewport_identity(
        report: StockResearchReportDTO, payload: StockChartPayloadDTO,
        *, extension_identity: str = "",
    ) -> ChartViewportIdentity:
        """使用核驗後來源與完整列版本；未知身份不得跨載入保留範圍。"""
        source_ids = tuple(sorted({point.source_id for point in payload.price_points}))
        source_id = "|".join(source_ids) if source_ids and all(source_ids) else "unknown"
        version = "unknown"
        if extension_identity:
            version = extension_identity
        elif report.saved_technical_chart_json:
            version = str(json.loads(report.saved_technical_chart_json)["content_sha256"])
        elif payload.price_points and payload.price_hash_status == "verified":
            hashes = tuple(point.source_snapshot_hash for point in payload.price_points)
            technical_hashes = tuple(point.source_row_hash for line in payload.technical_lines for point in line.points)
            if all(hashes) and all(technical_hashes):
                version = hashlib.sha256(json.dumps((hashes, technical_hashes), separators=(",", ":")).encode()).hexdigest()
        return ChartViewportIdentity(payload.stock_code, source_id, version, payload.cutoff_date,
                                     tuple((key, value) for key, value in payload.source_context if value.strip()))

    def _add_chart_viewport_controls(self, layout: QVBoxLayout, chart: StockPriceChartWidget, payload: StockChartPayloadDTO) -> None:
        """按鈕只切原 DTO；下方完整日期範圍表不跟著縮放。"""
        row = QHBoxLayout()
        controls: dict[str, QPushButton] = {}
        label = QLabel()
        label.setObjectName("stockResearchChartViewportRange")
        label.setWordWrap(True)

        def refresh() -> None:
            bounds = self._chart_viewport.range
            label.setText(f"顯示 {bounds.first_date or '—'} ～ {bounds.last_date or '—'}（{bounds.count}/{bounds.total} 筆）；下方精確表仍為全量。")
            enabled = self._chart_widget is chart and bounds.count > 0
            controls["ZoomIn"].setEnabled(enabled and bounds.count > 1)
            controls["ZoomOut"].setEnabled(enabled and not bounds.is_full)
            controls["PanOlder"].setEnabled(enabled and bounds.start > 0)
            controls["PanNewer"].setEnabled(enabled and bounds.stop < bounds.total)
            controls["Reset"].setEnabled(enabled and not bounds.is_full)

        def change(action: str) -> None:
            if self._chart_widget is not chart or self._closing:
                return
            if action == "ZoomIn":
                self._chart_viewport.zoom(1, 2)
            elif action == "ZoomOut":
                self._chart_viewport.zoom(2)
            elif action == "Reset":
                self._chart_viewport.reset()
            else:
                step = max(1, self._chart_viewport.range.count // 4)
                self._chart_viewport.pan(-step if action == "PanOlder" else step)
            try:
                chart.set_points(self._chart_viewport.slice_points(payload.price_points))
                chart.set_technical_lines(payload.technical_lines)
                chart.set_markers(payload.verified_markers)
                refresh()
            except (RuntimeError, ValueError) as exc:
                chart.hide()
                self._chart_widget = None
                for button in controls.values():
                    button.setEnabled(False)
                label.setText("圖表目前無法重畫；下方同源精確表仍完整。")
                label.setToolTip(str(exc))

        for action, text in (("ZoomIn", "放大"), ("ZoomOut", "縮小"), ("PanOlder", "往較早"), ("PanNewer", "往較新"), ("Reset", "重設全部")):
            button = QPushButton(text)
            button.setObjectName("stockResearchChart" + action)
            button.setFocusPolicy(Qt.StrongFocus)
            button.setAccessibleName("圖表" + text)
            button.setToolTip("只調整圖表可見日期槽；不查新行情、不改下方完整日期範圍表。")
            button.clicked.connect(lambda checked=False, key=action: change(key))
            controls[action] = button
            row.addWidget(button)
        row.addStretch()
        layout.addLayout(row)
        layout.addWidget(label)
        refresh()

    def _add_interactive_chart_controls(
        self, layout: QVBoxLayout, chart: LightweightStockChartWidget,
        payload: StockChartPayloadDTO,
        *, is_current: Callable[[], bool] | None = None,
    ) -> None:
        """依已載入日期切換區間；滑鼠縮放／平移不需重新讀取資料。"""
        dates = tuple(point.data_date for point in payload.price_points)
        current = is_current or (lambda: self._chart_widget is chart)
        row = QHBoxLayout()
        range_label = QLabel("時間範圍")
        range_label.setToolTip("手動縮放或平移到自訂範圍時，期間按鈕會取消選取。")
        row.addWidget(range_label)
        range_group = QButtonGroup(self)
        range_group.setExclusive(True)
        button_ranges: dict[QPushButton, tuple[str, str]] = {}

        def visible_dates_for(months: int | None) -> tuple[str, str] | None:
            if not dates:
                return None
            end = date.fromisoformat(dates[-1])
            if months is None:
                return dates[0], dates[-1]
            else:
                ordinal = max(12, end.year * 12 + end.month - 1 - months)
                year, month_index = divmod(ordinal, 12)
                month = month_index + 1
                day = min(end.day, calendar.monthrange(year, month)[1])
                threshold = date(year, month, day).isoformat()
                first = next((item for item in dates if item >= threshold), dates[0])
            return first, dates[-1]

        def show_months(months: int | None) -> None:
            visible = visible_dates_for(months)
            if not current() or visible is None:
                return
            chart.set_visible_dates(*visible)

        def sync_range_buttons(first_date: str, last_date: str) -> None:
            if not current():
                return
            matching = next(
                (button for button, date_range in button_ranges.items()
                 if date_range == (first_date, last_date)),
                None,
            )
            if matching is not None:
                matching.setChecked(True)
                return
            range_group.setExclusive(False)
            for button in range_group.buttons():
                button.setChecked(False)
            range_group.setExclusive(True)

        for label, months in (("1 個月", 1), ("3 個月", 3), ("6 個月", 6),
                              ("1 年", 12), ("5 年", 60), ("全部歷史", None)):
            button = QPushButton(label)
            button.setObjectName(f"stockResearchInteractiveRange{months or 'All'}")
            button.setAccessibleName(
                "顯示本機資料庫可讀取的全部歷史圖表" if months is None else f"顯示最近{label}圖表"
            )
            button.setEnabled(bool(dates))
            button.setCheckable(True)
            range_group.addButton(button)
            visible = visible_dates_for(months)
            if visible is not None:
                button_ranges[button] = visible
            button.setStyleSheet(
                "QPushButton:checked { "
                f"background-color: {MIDNIGHT_ANALYST.accent}; "
                f"color: {MIDNIGHT_ANALYST.text_primary}; "
                f"border: 1px solid {MIDNIGHT_ANALYST.accent}; }}"
            )
            if months == 6:
                button.setChecked(True)
            button.setToolTip(
                "顯示本機 daily_prices 截至本次資料日可讀取的全部日線；不代表資料庫以外的完整性，"
                "也不判定未出現的日期是休市、停牌或缺行情。"
                if months is None
                else "只切換已載入的圖表日期；不重新查詢、補值或改動價格資料。"
            )
            button.clicked.connect(lambda checked=False, value=months: show_months(value))
            row.addWidget(button)
        row.addStretch(1)
        layout.addLayout(row)
        chart.visibleDateRangeChanged.connect(sync_range_buttons)
        chart.chartReady.connect(lambda: show_months(6))

    def _open_interactive_chart_window(
        self, report: StockResearchReportDTO, payload: StockChartPayloadDTO,
        original_chart: StockPriceChartWidget | LightweightStockChartWidget,
        indicator_points: Sequence[StockPricePointDTO], *, extended: bool,
        reference_gap_dates: Sequence[str] = (), comparison_notice: str = "",
    ) -> None:
        """放大開啟當下已核對的圖表，保持與原來源及時間隔離。"""
        if self._closing or self._loaded_report is not report or self._chart_widget is not original_chart:
            return
        request_id = self._request_id
        dialog = QDialog(self)
        dialog.setObjectName("stockResearchExpandedChartWindow")
        dialog.setWindowTitle(f"{report.stock_code} {report.stock_name}｜價格與技術")
        layout = QVBoxLayout(dialog)
        heading = QLabel(f"{report.stock_code} {report.stock_name}｜圖表截止日 {payload.cutoff_date}")
        heading.setWordWrap(True)
        layout.addWidget(heading)
        if extended:
            detail = "目前本機 SQLite 較長歷史，已核對報告重疊資料；來源品質與可得時間未知，非歷史 PIT。"
        else:
            detail = "使用開啟當下的報告價格資料；保存版本不借用目前行情。"
        notice = QLabel(
            detail + " 此視窗固定開啟時的資料，不會自動更新。\n"
            + comparison_notice
        )
        notice.setWordWrap(True)
        layout.addWidget(notice)
        chart = LightweightStockChartWidget(dialog)
        chart.setMinimumHeight(360)
        chart.set_data(payload, indicator_source_points=indicator_points,
                       reference_gap_dates=reference_gap_dates)
        self._add_interactive_chart_controls(
            layout, chart, payload,
            is_current=lambda: not self._closing and self._request_id == request_id and self._loaded_report is report,
        )
        chart.dateSelected.connect(
            lambda day: self._sync_chart_date_to_tables(original_chart, day)
        )
        layout.addWidget(chart, 1)
        close_button = QPushButton("關閉放大圖表")
        close_button.setObjectName("stockResearchCloseExpandedChart")
        close_button.clicked.connect(dialog.accept)
        layout.addWidget(close_button)
        guard = QTimer(dialog)
        guard.setInterval(250)
        guard.timeout.connect(
            lambda: dialog.reject() if self._closing or self._request_id != request_id or self._loaded_report is not report else None
        )
        guard.start()
        dialog.showMaximized()
        dialog.exec()
        if hasattr(chart, "begin_shutdown"):
            chart.begin_shutdown()
        dialog.deleteLater()

    def _render_price(self, report: StockResearchReportDTO) -> None:
        self._chart_render_serial += 1
        render_serial = self._chart_render_serial
        if self._chart_widget is not None:
            if hasattr(self._chart_widget, "begin_shutdown"):
                self._chart_widget.begin_shutdown()
            elif hasattr(self._chart_widget, "clear_render_cache"):
                self._chart_widget.clear_render_cache()
        self._chart_widget = None
        layout = self._reset_page("price")
        layout.addWidget(
            self._section_heading("價格與技術指標", report, "price")
        )
        context = self._loaded_request_context
        cutoff_date = _stock_chart_cutoff_date(report, context)
        if self._chart_marker_reader is not None and self._saved_projection_snapshot is None:
            request = self._chart_marker_read_request
            self._chart_marker_candidates = ()
            self._chart_marker_identities = ()
            if (request is not None and request.stock_code == (self._active_code or report.stock_code)
                    and request.cutoff_date == cutoff_date
                    and request.source_context == tuple(sorted(report.research_context.items()))):
                result = self._chart_marker_reader.read(request, price_points=report.price_points,
                    cancelled=lambda: self._closing or self._chart_render_serial != render_serial)
                self._chart_marker_candidates = result.candidates
                self._chart_marker_identities = result.identities
                self._chart_marker_diagnostics = result.diagnostics
            else:
                self._chart_marker_diagnostics = ("marker_request_scope_stale",)
        cached_ext = self._extended_chart_history_cache.get((report.stock_code, cutoff_date or ""))
        if (
            self._chart_history_projection is None
            and cached_ext is not None
            and not self._saved_snapshot_only
            and self._saved_projection_snapshot is None
        ):
            self._chart_history_projection = cached_ext
            self._chart_history_request_id = self._request_id
        extension = (
            self._chart_history_projection
            if self._chart_history_request_id == self._request_id
            and self._loaded_report is report else None
        )
        chart_report = extension.report if extension is not None else report
        projection = project_stock_chart_payload(
            chart_report,
            cutoff_date=cutoff_date,
            expected_stock_code=self._active_code or report.stock_code,
            expected_source_context=_stock_chart_expected_source_context(context),
            marker_candidates=self._chart_marker_candidates,
            marker_identities=self._chart_marker_identities,
        )
        if extension is not None and (projection.status == "rejected" or projection.payload is None):
            self._chart_history_error = projection.reason or "extended_projection_rejected"
            self._chart_history_projection = None
            extension = None
            projection = project_stock_chart_payload(
                report, cutoff_date=cutoff_date,
                expected_stock_code=self._active_code or report.stock_code,
                expected_source_context=_stock_chart_expected_source_context(context),
                marker_candidates=self._chart_marker_candidates,
                marker_identities=self._chart_marker_identities,
            )
        payload = projection.payload
        if projection.status == "rejected" or payload is None:
            self._chart_viewport = ChartViewportState()
            panel = self._missing_panel(
                "股號、日期或來源核對失敗；已隱藏不一致資料。"
            )
            panel.setToolTip(projection.reason or "來源核對失敗")
            layout.addWidget(panel)
            layout.addStretch()
            return

        if self._selected_price_window in {"1Y", "3Y", "ALL"} and extension is None:
            self._start_chart_history_read(report, cutoff_date)
        chart_limit_details: list[QWidget] = []
        chart_status_parts: list[str] = []
        if extension is not None:
            warmup_count = max(0, len(extension.indicator_source_points) - len(payload.price_points))
            warmup_note = (
                f"指標前置歷史 {warmup_count} 筆，資料不足的前段保留空白；有限暖機不保證完全收斂。"
            )
            history_notice = self._wrapped_label(
                "一般個股查詢｜圖表另讀目前本機 SQLite 的較長歷史，"
                "已與報告重疊日期逐列核對。來源品質與可得時間未知，"
                "不是原保存版本或歷史 PIT 證據。\n" + warmup_note
            )
            history_notice.setObjectName("stockResearchExtendedChartStatus")
            history_notice.setToolTip("\n".join(extension.limitations))
            chart_limit_details.append(history_notice)
            chart_status_parts.append(
                f"較長歷史 {len(payload.price_points)} 筆已與報告重疊日期核對；來源品質與可得時間未知"
            )
        elif self._chart_history_error:
            history_notice = self._wrapped_label(
                "較長歷史無法與本次報告核對；目前保留報告原有價格資料。"
            )
            history_notice.setObjectName("stockResearchExtendedChartStatus")
            history_notice.setToolTip(self._chart_history_error)
            chart_limit_details.append(history_notice)
            chart_status_parts.append("較長歷史未通過核對；目前顯示報告原有價格")
        elif self._chart_history_worker is not None:
            history_notice = self._wrapped_label("正在背景核對較長歷史；目前先顯示報告原有資料。")
            history_notice.setObjectName("stockResearchExtendedChartStatus")
            chart_limit_details.append(history_notice)
            chart_status_parts.append("正在核對較長歷史；目前先顯示報告原有價格")
        else:
            chart_status_parts.append(
                f"本次圖表使用報告綁定的 {len(payload.price_points)} 筆價格"
            )

        comparison_text = "本次圖表未對照目前指數資料；無法區分休市與缺行情，折線可能跨過缺日。"
        comparison_details = comparison_text
        gap_dates: tuple[str, ...] = ()
        if extension is not None:
            gap_dates = extension.comparison_gap_dates
            if extension.comparison_index_status in {"observed", "partial"}:
                preview = "、".join(gap_dates[:8]) or "無"
                if len(gap_dates) > 8:
                    preview += "等"
                partial = "對照資料不完整；" if extension.comparison_index_status == "partial" else ""
                indicator_gap_note = (
                    "可能缺行情日的價格與指標留白；RSI／MACD 只按有行情的收盤序列計算，"
                    "跨缺口接續，不插值、不重置。"
                    if gap_dates
                    else "目前沒有檢出的指數參考缺口；RSI／MACD 只按有行情的收盤序列計算。"
                )
                comparison_text = (
                    f"{partial}本機 TAIEX 有紀錄但個股無行情：{len(gap_dates)} 日（{preview}）。"
                    "原因未知，非停牌判定；指數未涵蓋的日期可能漏掉，與個股市場的對應尚未核實。"
                    + indicator_gap_note
                )
                gap_detail = "、".join(gap_dates[:50]) or "無"
                if len(gap_dates) > 50:
                    gap_detail += f"……另有 {len(gap_dates) - 50} 日"
                comparison_details = (
                    comparison_text + f"\n日期清單前 50 筆（共 {len(gap_dates)} 日）：" + gap_detail
                )
            else:
                comparison_text = (
                    "本機 TAIEX 指數日期不可用或無有效資料，無法對照可能缺行情的日期；"
                    "無法區分休市與缺行情，折線可能跨過缺日。"
                )
                comparison_details = comparison_text
        if payload.price_points:
            calendar_notice = self._wrapped_label(comparison_text)
            calendar_notice.setObjectName("stockResearchChartCalendarLimit")
            calendar_notice.setToolTip(comparison_details)
            calendar_notice.setAccessibleDescription(comparison_details)
            chart_limit_details.append(calendar_notice)
            if extension is not None and extension.comparison_index_status in {"observed", "partial"}:
                chart_status_parts.append(
                    f"指數對照出 {len(gap_dates)} 個可能缺行情日；原因未知，不代表停牌"
                )
                if gap_dates:
                    chart_status_parts.append(
                        "RSI／MACD 按有行情的收盤序列跨缺口接續計算，不插值、不重置；缺口日期留白"
                    )
            else:
                chart_status_parts.append("無法完整對照可能缺行情日；圖線可能跨過缺日")

        if technical_history_saved_scope_limitation(report.research_context) is not None:
            if report.saved_technical_chart_json:
                chart_limit_details.append(self._wrapped_label(
                    "使用原保存版本的價格與MA20／MA60；不讀最新資料補圖。"
                    "價格未校正，來源可得時間未知不代表PIT。"
                ))
                chart_status_parts.append("顯示原保存圖表；不以目前行情補值")
            else:
                is_personal_h20 = report.research_context.get("source_kind") in {
                    "personal_h20_saved_cohort",
                    "personal_h20_research_bookmark",
                }
                missing_text = (
                    "這筆保存的 H20 結果沒有綁定同版本價格／技術圖表；此處保留缺件，"
                    "不混入目前行情。上方 H20 狀態仍依原保存證據顯示；可另開目前個股資料，"
                    "那是不同來源的獨立研究。"
                    if is_personal_h20
                    else "這筆保存結果沒有可核驗的同版價格／MA圖表；保留缺件，不借今天資料。可使用「另開最新研究」獨立查看現況。"
                )
                panel = self._missing_panel(missing_text)
                panel.setObjectName("stockResearchSavedChartMissing")
                chart_limit_details.append(panel)
                chart_status_parts.append("原保存版本未綁定同版價格圖；未以目前行情代替")

        chart_status = QLabel("資料狀態｜" + "。".join(chart_status_parts) + "。")
        chart_status.setObjectName("stockResearchChartStatusSummary")
        chart_status.setProperty("role", "hint")
        chart_status.setWordWrap(True)
        layout.addWidget(chart_status)
        if chart_limit_details:
            details = CollapsibleSectionPanel(
                f"來源與缺行情詳情（{len(chart_limit_details)} 項）",
                collapsed=True,
            )
            details.setObjectName("stockResearchChartLimitDetails")
            details.toggle_button.setAccessibleName("展開圖表來源與缺行情詳情")
            for detail in chart_limit_details:
                details.content_layout.addWidget(detail)
            layout.addWidget(details)

        chart: StockPriceChartWidget | LightweightStockChartWidget | None = None
        try:
            self._chart_viewport.load(
                tuple(point.data_date for point in payload.price_points),
                self._chart_viewport_identity(
                    report, payload,
                    extension_identity=extension.source_identity_sha256 if extension else "",
                ),
            )
            native = StockPriceChartWidget(parent=self.tabs.widget(1), show_indicators=True)
            chart = native
            full_points = extension.indicator_source_points if extension else payload.price_points
            native.set_indicator_source_points(full_points)
            native.setFixedHeight(520)

            # 時間窗切換 (3M | 6M | 1Y | 3Y | ALL) + 副圖切換 (成交量 | RSI(14) | MACD | 布林通道寬度)
            ctrl_bar = QWidget()
            ctrl_row = QHBoxLayout(ctrl_bar)
            ctrl_row.setContentsMargins(0, 0, 0, 0)
            ctrl_row.setSpacing(6)
            win_group = QButtonGroup(ctrl_bar)
            win_group.setExclusive(True)
            win_info = QLabel("", ctrl_bar)
            win_info.setObjectName("stockResearchPriceWindowInfo")
            win_info.setStyleSheet(f"color: {MIDNIGHT_ANALYST.text_secondary}; font-size: 9pt;")

            def _set_price_window(win_key: str, _nat=native, _pts=payload.price_points, _tech=payload.technical_lines, _mk=payload.verified_markers, _lbl=win_info, _rep=report, _cut=cutoff_date, _ext=extension) -> None:
                self._selected_price_window = win_key
                if win_key in {"1Y", "3Y", "ALL"} and _ext is None:
                    self._start_chart_history_read(_rep, _cut)
                sliced = _slice_points_for_window(_pts, win_key)
                disp, weekly = _aggregate_weekly_price_points(sliced)
                _nat.set_points(disp)
                _nat.set_weekly_aggregated(weekly)
                _nat.set_technical_lines(_tech)
                _nat.set_markers(_mk)
                freq = "週線彙總" if weekly else "日線"
                if disp:
                    _lbl.setText(f"{disp[0].data_date} ～ {disp[-1].data_date}（{len(disp)} 根{freq}）")

            initial_win = self._selected_price_window if self._selected_price_window in {"3M", "6M", "1Y", "3Y", "ALL"} else "6M"
            for win_key in ("3M", "6M", "1Y", "3Y", "ALL"):
                wb = QPushButton(win_key, ctrl_bar)
                wb.setObjectName(f"stockResearchPriceWindow_{win_key}")
                wb.setCheckable(True)
                wb.setFixedHeight(24)
                wb.setChecked(win_key == initial_win)
                wb.setStyleSheet(
                    f"QPushButton {{ padding: 1px 9px; font-size: 9pt; border-radius: 10px; "
                    f"color: {MIDNIGHT_ANALYST.text_secondary}; background: {MIDNIGHT_ANALYST.surface_2}; }}"
                    f"QPushButton:checked {{ color: {MIDNIGHT_ANALYST.text_primary}; "
                    f"background: {MIDNIGHT_ANALYST.accent}; font-weight: 700; }}"
                )
                wb.clicked.connect(lambda _c=False, k=win_key: _set_price_window(k))
                win_group.addButton(wb)
                ctrl_row.addWidget(wb)
            ctrl_row.addWidget(win_info)
            ctrl_row.addStretch(1)

            sub_group = QButtonGroup(ctrl_bar)
            sub_group.setExclusive(True)
            for sub_key, sub_label in (("volume", "成交量"), ("rsi", "RSI(14)"), ("macd", "MACD"), ("bb_width", "布林通道寬度")):
                sb = QPushButton(sub_label, ctrl_bar)
                sb.setObjectName(f"stockResearchSubchart_{sub_key}")
                sb.setCheckable(True)
                sb.setFixedHeight(24)
                sb.setChecked(sub_key == "rsi")
                sb.setStyleSheet(
                    f"QPushButton {{ padding: 1px 9px; font-size: 9pt; border-radius: 10px; "
                    f"color: {MIDNIGHT_ANALYST.text_secondary}; background: {MIDNIGHT_ANALYST.surface_2}; }}"
                    f"QPushButton:checked {{ color: {MIDNIGHT_ANALYST.text_primary}; "
                    f"background: {MIDNIGHT_ANALYST.surface_3}; border: 1px solid {MIDNIGHT_ANALYST.accent}; font-weight: 700; }}"
                )
                sb.clicked.connect(lambda _c=False, k=sub_key, _nat=native: _nat.set_subchart_mode(k))
                sub_group.addButton(sb)
                ctrl_row.addWidget(sb)
            native.set_subchart_mode("rsi")
            # 同一份報告重新載入時保留縮放範圍。
            if self._chart_viewport.range.is_full or not self._chart_viewport.range.count:
                _set_price_window(initial_win)
            else:
                initial_points = self._chart_viewport.slice_points(payload.price_points)
                native.set_points(initial_points)
                native.set_weekly_aggregated(False)
                native.set_technical_lines(payload.technical_lines)
                native.set_markers(payload.verified_markers)
                win_info.setText(f"{initial_points[0].data_date} ～ {initial_points[-1].data_date}（{len(initial_points)} 根日線）")
            layout.addWidget(ctrl_bar)

            if gap_dates:
                layout.addWidget(self._wrapped_label(
                    "原生替代圖無法標示上述缺口；請依日期清單核對。"
                ))
            chart.dateSelected.connect(lambda day, current=chart: self._sync_chart_date_to_tables(current, day))
            self._chart_widget = chart
            if QGuiApplication.platformName().lower() not in {"offscreen", "minimal"}:
                expand = QPushButton("放大互動圖表")
                expand.setObjectName("stockResearchExpandInteractiveChart")
                expand.clicked.connect(
                    lambda _checked=False, current=chart: self._open_interactive_chart_window(
                        report, payload, current,
                        extension.indicator_source_points if extension else payload.price_points,
                        extended=extension is not None, reference_gap_dates=gap_dates,
                        comparison_notice=comparison_text,
                    )
                )
                layout.addWidget(expand, 0, Qt.AlignmentFlag.AlignRight)
            layout.addWidget(chart)
            if isinstance(chart, StockPriceChartWidget):
                self._add_chart_viewport_controls(layout, chart, payload)
            chart_mode_text = {
                "ohlc_volume": "圖表：OHLC K 線、成交量、RSI(14) 與 MACD(12,26,9)；均線沿用既有技術來源。RSI／MACD 只由同源收盤價衍生作圖，不回用為推薦訊號。",
                "ohlc": "圖表：OHLC K 線、RSI(14) 與 MACD(12,26,9)；成交量缺值保留。指標只由同源收盤價衍生作圖。",
                "close": "圖表：收盤線、RSI(14) 與 MACD(12,26,9)；不完整 OHLC 不補值，指標只由同源收盤價衍生作圖。",
            }[chart.display_mode]
        except Exception as exc:
            self._chart_widget = None
            if chart is not None:
                chart.hide()
                chart.deleteLater()
            fallback_label = QLabel(
                "原生圖表目前無法呈現；下方仍保留同一投影的精確價格資料。"
            )
            fallback_label.setObjectName("stockResearchPriceChartFallback")
            fallback_label.setProperty("role", "muted")
            fallback_label.setWordWrap(True)
            fallback_label.setToolTip(
                str(exc).splitlines()[0] if str(exc) else "圖表初始化失敗"
            )
            layout.addWidget(fallback_label)
            chart_mode_text = "原生圖表無法呈現；價格明細仍可檢視。"

        keyboard_label = self._wrapped_label("鍵盤：Tab 到圖表，左右鍵移動資料日，Home／End 到首末日，Esc 清除十字線；Tab 到日期範圍按鈕，以空白鍵操作。選取日同步下方同源精確表。")
        keyboard_label.setObjectName("stockResearchChartKeyboardHelp")
        layout.addWidget(keyboard_label)
        link = stock_external_chart_link(payload.stock_code)
        external_button = QPushButton("TradingView 外部參考")
        external_button.setObjectName("stockResearchExternalChart")
        external_button.setFocusPolicy(Qt.StrongFocus)
        external_button.setEnabled(link is not None)
        external_button.setToolTip("另開瀏覽器，需要連線；外部價格與本機保存來源獨立，無法鎖定原截止日，不回寫研究結果。" if link is not None else "此商品的交易所與 TradingView 代碼尚未核實，外部入口停用。")
        if link is not None:
            url = link.url
            external_button.clicked.connect(lambda checked=False, serial=render_serial, code=payload.stock_code, target=url: QDesktopServices.openUrl(QUrl(target)) if self._chart_render_serial == serial and self._active_code == code and not self._closing else False)
        layout.addWidget(external_button)
        layout.addWidget(self._wrapped_label("本機圖表與外部圖分開；外部圖不共用行情、截止日或歷史 PIT 資格。"))
        self._add_chart_marker_details(layout, payload.verified_markers)

        chart_mode_label = QLabel(chart_mode_text)
        chart_mode_label.setObjectName("stockResearchPriceChartMode")
        chart_mode_label.setProperty("role", "muted")
        chart_mode_label.setWordWrap(True)
        layout.addWidget(chart_mode_label)

        chart_range_label = QLabel(
            _stock_chart_metadata_text(
                report,
                payload.price_points,
                cutoff_date=payload.cutoff_date,
            ).replace("圖表範圍：", "完整來源範圍：", 1).replace(
                "資料範圍：", "完整來源範圍：", 1
            )
        )
        chart_range_label.setObjectName("stockResearchPriceChartRange")
        chart_range_label.setProperty("role", "muted")
        chart_range_label.setWordWrap(True)
        chart_range_label.setToolTip(
            _stock_chart_metadata_tooltip(
                report,
                payload.source_context,
                projection_reason=projection.reason,
                source_context_status=payload.source_context_status,
                price_source_status=payload.price_source_status,
                price_hash_status=payload.price_hash_status,
                price_availability_status=payload.price_availability_status,
                technical_status=payload.technical_status,
                marker_status=payload.marker_status,
                historical_pit_eligible=payload.historical_pit_eligible,
            )
        )
        layout.addWidget(chart_range_label)

        technical = payload.technical_snapshot
        history_label = QLabel(
            "RSI(14) 與 MACD(12,26,9) 由圖表同源收盤價以 Decimal 衍生，僅供視覺研究；"
            "暖機不足或價格缺值時保留空白，不插值。這不是保存來源指標、推薦訊號或歷史 PIT 證據。"
            " MA20（金色）／MA60（藍色）沿用既存歷史值，空值或缺列處斷線；"
            "暖機與可得時間未確認，不代表歷史 PIT。"
            if payload.technical_lines
            else "RSI(14) 與 MACD(12,26,9) 由圖表同源收盤價以 Decimal 衍生，只作圖表觀察；"
            "暖機不足或缺值處留白，不插值，亦不作推薦訊號或歷史 PIT 證據。"
            "沒有可核對的歷史 MA20／MA60 序列；不以單日快照或最新值補線。"
        )
        history_label.setObjectName("stockResearchTechnicalHistoryStatus")
        history_label.setWordWrap(True)
        history_label.setProperty("role", "muted")
        history_label.setToolTip("\n".join(payload.limitations))
        layout.addWidget(history_label)
        if payload.price_points:
            self._add_technical_metric_cards(layout, technical, latest_close=payload.price_points[-1].close_price)
            self._add_price_technical_table(layout, payload)
        else:
            layout.addWidget(self._missing_panel("沒有可顯示的價格資料；每日行情欄位未提供。"))
            self._add_technical_metric_cards(layout, technical)
        layout.addStretch()

    def _add_price_technical_table(
        self, layout: QVBoxLayout, payload: StockChartPayloadDTO
    ) -> None:
        """以一張窄表對齊每日收盤、均線與成交；精確欄位留在提示中。"""
        values_by_key: dict[str, dict[str, StockChartTechnicalPointDTO]] = {
            line.key.upper(): {point.data_date: point for point in line.points}
            for line in payload.technical_lines
        }

        def moving_average(key: str, data_date: str) -> str:
            point = values_by_key.get(key, {}).get(data_date)
            return _chart_moving_average_text(point.value if point is not None else None)

        table_points = tuple(reversed(payload.table_rows))
        rows = []
        foregrounds: list[tuple[str | None, ...]] = []
        for point in table_points:
            chg = point.change
            if chg is not None and chg > 0:
                chg_txt = f"▲ +{_chart_price_display_text(chg)}"
                chg_fg: str | None = MIDNIGHT_ANALYST.market_up
            elif chg is not None and chg < 0:
                chg_txt = f"▼ {_chart_price_display_text(chg)}"
                chg_fg = MIDNIGHT_ANALYST.market_down
            else:
                chg_txt = _chart_price_display_text(chg)
                chg_fg = None
            rows.append((
                point.data_date,
                _chart_price_display_text(point.close_price),
                moving_average("MA20", point.data_date),
                moving_average("MA60", point.data_date),
                chg_txt,
                _chart_integer_text(point.volume),
            ))
            foregrounds.append((None, None, None, None, chg_fg, None))
        rows_tuple = tuple(rows)
        row_tooltips = []
        for point in table_points:
            details = [
                f"精確價量原值：開 {_chart_exact_decimal_text(point.open_price)}；"
                f"高 {_chart_exact_decimal_text(point.high_price)}；"
                f"低 {_chart_exact_decimal_text(point.low_price)}；"
                f"收 {_chart_exact_decimal_text(point.close_price)}；"
                f"漲跌 {_chart_exact_decimal_text(point.change)}；"
                f"成交量 {_chart_integer_text(point.volume)}；"
                f"成交額 {_chart_exact_decimal_text(point.turnover)}。",
                _price_point_source_tooltip(point),
            ]
            for key in ("MA20", "MA60"):
                line_point = values_by_key.get(key, {}).get(point.data_date)
                if line_point is not None:
                    details.append(
                        f"{key} 顯示 {_chart_moving_average_text(line_point.value)}；"
                        f"原始 Decimal {_chart_exact_decimal_text(line_point.value)}；"
                        f"來源 {line_point.source_id or '未知'}；"
                        f"可得時間 {line_point.available_at or '未知'}；"
                        f"列 SHA-256 {line_point.source_row_hash or '未知'}。"
                    )
            row_tooltips.append(tuple("\n".join(details) for _ in range(6)))

        group = QGroupBox("近期價格與均線")
        group.setObjectName("stockResearchPriceTechnicalGroup")
        group.setAccessibleName("近期價格與 MA20、MA60 明細")
        group_layout = QVBoxLayout(group)
        group_layout.setContentsMargins(8, 8, 8, 8)
        group_layout.setSpacing(6)
        description = self._wrapped_label(
            "以同一資料日對照收盤、MA20、MA60、漲跌與成交量；"
            "滑過圖表或表格可查完整 OHLC、成交額與來源。均線只在畫面顯示時四捨五入至兩位；"
            "漲跌缺值或方向不明時保留未提供，不補成 0 或推測漲跌方向。"
        )
        description.setObjectName("stockResearchPriceTechnicalHelp")
        group_layout.addWidget(description)
        table = self._add_table(
            group_layout,
            ("資料日", "收盤", "MA20", "MA60", "漲跌", "成交量"),
            rows_tuple,
            390,
            tooltips=tuple(row_tooltips),
            object_name="stockResearchPriceHistoryTable",
            numeric_columns=(1, 2, 3, 4, 5),
            max_visible_rows=6,
            balanced_columns=True,
            foregrounds=tuple(foregrounds),
        )
        table.setMaximumHeight(280)
        layout.addWidget(group)

    def _add_technical_metric_cards(
        self,
        layout: QVBoxLayout,
        technical: StockTechnicalSnapshotDTO | None,
        *,
        latest_close: Decimal | None = None,
    ) -> None:
        if technical is None:
            layout.addWidget(self._missing_panel("截至日期沒有可核對的技術指標快照。"))
            return
        indicators = tuple(getattr(technical, "indicators", ()) or ())
        group = QGroupBox(
            f"結構化技術指標診斷｜資料日 {technical.data_date or '未知'}"
        )
        group.setObjectName("stockResearchTechnicalMetricCards")
        group.setToolTip(
            "單日快照，只表示原來源提供的該日指標，不補成歷史序列。\n"
            f"來源：{technical.source_id or '未知'}；"
            f"可得時間：{technical.available_at or '未知'}；"
            f"品質：{technical.quality or '未知'}。"
        )
        group_layout = QVBoxLayout(group)
        group_layout.setContentsMargins(8, 8, 8, 8)
        group_layout.setSpacing(6)
        if not indicators:
            empty = self._wrapped_label("本次快照未提供可顯示的指標列。")
            empty.setObjectName("stockResearchTechnicalMetricCardsEmpty")
            group_layout.addWidget(empty)
        else:
            panel = TechnicalDiagnosticsPanel(
                technical,
                latest_close,
                quality_label_fn=_quality_label,
                exact_text_fn=_chart_exact_decimal_text,
                metric_text_fn=_technical_metric_text,
                parent=group,
            )
            group_layout.addWidget(panel)
        limitations = technical.limitations
        if limitations:
            group_layout.addWidget(self._wrapped_label(_join_or_missing(limitations, "")))
        layout.addWidget(group)

    def _add_chart_marker_details(
        self, layout: QVBoxLayout, markers: Sequence[StockChartMarkerDTO]
    ) -> None:
        if not markers:
            return
        toggle = QToolButton()
        toggle.setObjectName("stockResearchChartMarkerDetailsToggle")
        toggle.setText(f"圖上已核驗標記（{len(markers)}）展開")
        toggle.setCheckable(True)
        toggle.setAccessibleName(f"展開圖上已核驗標記，共 {len(markers)} 筆")
        details = QWidget()
        details.setObjectName("stockResearchChartMarkerDetails")
        details.setVisible(False)
        details_layout = QGridLayout(details)
        details_layout.setContentsMargins(0, 0, 0, 0)
        details_layout.setHorizontalSpacing(8)
        details_layout.setVerticalSpacing(6)
        columns = 2 if self.width() < 840 else 3
        for index, marker in enumerate(markers):
            card = QFrame(details)
            card.setObjectName("stockResearchChartMarkerCard")
            card.setFrameShape(QFrame.Shape.StyledPanel)
            card.setStyleSheet(
                f"QFrame#stockResearchChartMarkerCard {{ background: {MIDNIGHT_ANALYST.surface_2}; "
                f"border: 1px solid {MIDNIGHT_ANALYST.border}; border-radius: 6px; }}"
            )
            card.setAccessibleName(f"{marker.event_date} {marker.label} 標記")
            card.setToolTip(
                f"類型：{marker.label}；帳本：{marker.account_id or '未知'}；"
                f"帳本種類：{marker.account_kind or '未知'}；來源：{marker.source_id or '未知'}；"
                f"列 SHA-256：{marker.source_row_hash or '未知'}。"
            )
            card_layout = QVBoxLayout(card)
            card_layout.setContentsMargins(8, 6, 8, 6)
            label = QLabel(f"{marker.event_date}  ·  {marker.label}  ·  {marker.account_id or '帳本未知'}")
            label.setWordWrap(True)
            card_layout.addWidget(label)
            details_layout.addWidget(card, index // columns, index % columns)
        toggle.toggled.connect(details.setVisible)
        toggle.toggled.connect(
            lambda checked, button=toggle, count=len(markers): button.setText(
                f"圖上已核驗標記（{count}）{'收合' if checked else '展開'}"
            )
        )
        layout.addWidget(toggle)
        layout.addWidget(details)

    def _render_fundamental(self, report: StockResearchReportDTO) -> None:
        layout = self._reset_page("fundamental")
        if not self._product_layout_enabled:
            layout.addWidget(self._section_heading("基本面／營收財報", report, "fundamental"))
        monthly_dates = sorted(
            {item.available_at or item.announced_date for item in report.fundamentals if item.kind == "monthly_revenue" and (item.available_at or item.announced_date)}
        )
        quarterly_dates = sorted(
            {item.available_at or item.announced_date for item in report.fundamentals if item.kind not in {"monthly_revenue", "valuation", "valuation_metric"} and (item.available_at or item.announced_date)}
        )
        valuation_dates = sorted(
            {item.available_at or item.announced_date for item in report.fundamentals if item.kind in {"valuation", "valuation_metric"} and (item.available_at or item.announced_date)}
        )
        cadence_banner = QFrame(self)
        cadence_banner.setObjectName("fundamentalCadenceBanner")
        cadence_banner.setStyleSheet(
            f"QFrame#fundamentalCadenceBanner {{ background: {MIDNIGHT_ANALYST.surface_2}; "
            f"border: 1px solid {MIDNIGHT_ANALYST.border}; border-radius: {MIDNIGHT_ANALYST.radius_sm}px; }}"
        )
        cadence_layout = QHBoxLayout(cadence_banner)
        cadence_layout.setContentsMargins(10, 5, 10, 5)
        cadence_text = (
            f"資料頻率與可得日分離｜"
            f"月頻（月營收 available_date）：{monthly_dates[-1] if monthly_dates else '未知'}｜"
            f"季頻（財報 available_date）：{quarterly_dates[-1] if quarterly_dates else '未知'}｜"
            f"估值基準（available_date）：{valuation_dates[-1] if valuation_dates else '未知'}"
        )
        cadence_label = self._wrapped_label(cadence_text)
        cadence_label.setStyleSheet(f"color: {MIDNIGHT_ANALYST.text_secondary}; font-size: 9pt; border: none;")
        cadence_layout.addWidget(cadence_label)
        layout.addWidget(cadence_banner)
        for message in _fundamental_missing_source_notices(report.sources):
            layout.addWidget(self._wrapped_label(message))

        valuations = tuple(
            item for item in report.fundamentals if item.kind in {"valuation", "valuation_metric"}
        )
        sql_monthly_rows: tuple[dict[str, object], ...] = ()
        sql_statement_rows: tuple[dict[str, object], ...] = ()
        sql_valuation_rows: tuple[dict[str, object], ...] = ()
        hist_reader = getattr(self.service, "_read_fundamentals_history_candidate_unqualified", None)
        if not self._saved_snapshot_only and self._saved_projection_snapshot is None and callable(hist_reader) and getattr(report, "stock_code", ""):
            try:
                as_of = report.as_of or None
                hist = hist_reader(report.stock_code, as_of_date=as_of)
                if isinstance(hist, dict):
                    sql_monthly_rows = tuple(hist.get("monthly_revenues", ()) or ())
                    sql_statement_rows = tuple(hist.get("statement_items", ()) or ())
                    sql_valuation_rows = tuple(hist.get("valuation_metrics", ()) or ())
            except Exception:  # noqa: BLE001
                pass

        if report.fundamentals or sql_monthly_rows or sql_statement_rows or sql_valuation_rows:
            try:
                dashboard = FundamentalDeepDashboardWidget(
                    fundamentals=report.fundamentals,
                    valuations=valuations,
                    sql_monthly_rows=sql_monthly_rows,
                    sql_statement_rows=sql_statement_rows,
                    sql_valuation_rows=sql_valuation_rows,
                    as_of=report.as_of,
                    parent=self,
                )
                layout.addWidget(dashboard)
            except Exception:  # noqa: BLE001
                layout.addWidget(self._wrapped_label("基本面圖卡暫時無法顯示；下方仍保留報告原表。"))
        else:
            latest_rev, rev_ambiguous = _latest_monthly_revenue_observation(report.fundamentals)
            layout.addWidget(
                FundamentalSummaryStrip(
                    latest_revenue=latest_rev,
                    revenue_text=_metric_text(latest_rev) if latest_rev is not None else "目前缺件",
                    revenue_ambiguous=rev_ambiguous,
                    comparisons=report.fundamental_comparisons,
                    valuations=valuations,
                    comparison_value_fn=_comparison_value_text,
                    parent=self,
                )
            )

        total_raw = len(sql_monthly_rows) + len(sql_statement_rows)
        if total_raw > 0:
            raw_panel = CollapsibleSectionPanel(
                f"▸ 展開核對原始明細表（共 {total_raw} 筆）",
                collapsed=True,
                parent=self,
            )
            raw_panel.setObjectName("fundamentalRawDetailsPanel")
            raw_panel_populated = {"done": False}

            def _on_raw_panel_toggled(checked: bool, btn=raw_panel.toggle_button, n=total_raw, _panel=raw_panel, _m_rows=sql_monthly_rows, _s_rows=sql_statement_rows, _state=raw_panel_populated) -> None:
                btn.setText(f"{'▾ 收合' if checked else '▸ 展開'}核對原始明細表（共 {n} 筆）")
                if checked and not _state["done"]:
                    _state["done"] = True
                    if _m_rows:
                        _panel.content_layout.addWidget(
                            self._wrapped_label("月營收歷史候補原值：單位、來源及期間基礎未由此查詢核實；不納入回測口徑。")
                        )
                        tbl_m = self._add_table(
                            _panel.content_layout,
                            ("月份", "原值（單位未核）", "來源", "版本", "品質", "可得日"),
                            tuple((str(row.get("period") or "—"), f"{float(row['revenue']):,.0f}" if isinstance(row.get("revenue"), (int, float)) else str(row.get("revenue") if row.get("revenue") is not None else "未知"),
                                   str(row.get("source") or "未知"), str(row.get("source_version") or "未知"),
                                   str(row.get("quality") or "未知"), str(row.get("available_date") or "未知"))
                                  for row in _m_rows),
                            240,
                            object_name="fundamentalCandidateMonthlyTable",
                            numeric_columns=(1,),
                        )
                        tbl_m.verticalHeader().setVisible(False)
                    if _s_rows:
                        _panel.content_layout.addWidget(
                            self._wrapped_label("財報歷史候補原值：來源單位與期間基礎未由此查詢核實；僅供核對。")
                        )
                        tbl_s = self._add_table(
                            _panel.content_layout,
                            ("期間", "項目", "原值（單位未核）", "來源", "品質", "可得日"),
                            tuple((str(row.get("period") or "未知"), str(row.get("item_name") or "未知"),
                                   f"{float(row['value']):,.2f}" if isinstance(row.get("value"), (int, float)) else str(row.get("value") if row.get("value") is not None else "未知"),
                                   str(row.get("source") or "未知"), str(row.get("quality") or "未知"),
                                   str(row.get("available_date") or "未知")) for row in _s_rows),
                            240,
                            object_name="fundamentalCandidateStatementTable",
                            numeric_columns=(2,),
                        )
                        tbl_s.verticalHeader().setVisible(False)

            raw_panel.toggle_button.toggled.connect(_on_raw_panel_toggled)
            layout.addWidget(raw_panel)
        visual_groups = fundamental_visuals(report)
        represented: set[tuple[str, str, str, str]] = set()
        if report.fundamental_comparisons:
            comparisons = report.fundamental_comparisons
            layout.addWidget(
                FundamentalPairedComparisonCard(
                    comparisons,
                    comparison_value_fn=_comparison_value_text,
                    parent=self,
                )
            )
            represented = {(item.current_source_id, item.current_source_version, item.metric_name, item.current_period) for item in comparisons}
        visible_visual_groups: tuple[ResearchVisualGroup, ...] = ()

        source_details = QWidget()
        source_details.setObjectName("fundamentalSourceDetails")
        source_layout = QVBoxLayout(source_details)
        source_layout.setContentsMargins(0, 0, 0, 0)
        for source in report.sources:
            if source.source_id.startswith(("official.twse.operating_summary.", "official.issuer.financial_comparison.", "official.issuer.quanta.monthly_sales.")):
                source_layout.addWidget(self._wrapped_label("\n".join((source.source_label, *source.limitations))))
                if source.status == "unavailable":
                    layout.addWidget(self._wrapped_label(f"{source.source_label}：缺少已核原件；不以月營收替代半年財報。"))
        source_toggle = QToolButton()
        source_toggle.setObjectName("fundamentalSourceDetailsToggle")
        source_toggle.setText("來源、單位與使用限制（展開）")
        source_toggle.setCheckable(True)
        source_toggle.toggled.connect(source_details.setVisible)
        if source_layout.count() == 0:
            source_toggle.hide()
        source_details.hide()
        if not report.fundamentals:
            layout.addWidget(self._missing_panel("沒有可用的公告／可得日基本面 row；不補零。"))
            layout.addWidget(source_toggle)
            layout.addWidget(source_details)
            layout.addStretch()
            return
        remaining = tuple(item for item in report.fundamentals if (item.source_id, item.source_version, item.metric_name, item.period) not in represented)
        monthly = tuple(item for item in remaining if item.kind == "monthly_revenue")

        def add_monthly_table(target: QVBoxLayout) -> None:
            self._add_table(
                target, ("項目", "值／原披露單位", "期間", "公告日", "資料可得時間"),
                tuple((item.label, _metric_text(item), item.period or "—",
                       item.announced_date or "缺公告時間", item.available_at or "—") for item in monthly),
                240, tooltips=tuple(tuple(_fundamental_basis_tooltip(item) for _ in range(5)) for item in monthly),
                object_name="fundamentalMonthlyRevenueTable", balanced_columns=True, numeric_columns=(1,),
            )

        if 0 < len(monthly) <= 12:
            values = QVBoxLayout()
            add_monthly_table(values)
            layout.insertLayout(0, values)
        elif monthly:
            monthly_table_details = QWidget()
            monthly_table_details.setObjectName("fundamentalMonthlyRevenueTableDetails")
            monthly_table_layout = QVBoxLayout(monthly_table_details)
            monthly_table_layout.setContentsMargins(0, 0, 0, 0)
            monthly_table_toggle = QToolButton()
            monthly_table_toggle.setObjectName("fundamentalMonthlyRevenueTableToggle")
            monthly_table_toggle.setCheckable(True)
            monthly_table_toggle.setAccessibleName("展開逐筆月營收原值與來源明細")
            monthly_table_toggle.setToolTip(
                "表格保留原報告的值、期間與可得時間；欄位提示可核對資料日、品質與來源。"
            )
            monthly_populated = {"done": False}

            def update_monthly_table_toggle(expanded: bool, _m=monthly, _lay=monthly_table_layout, _det=monthly_table_details, _state=monthly_populated) -> None:
                action = "收合" if expanded else "展開"
                monthly_table_toggle.setText(
                    f"{action}逐筆月營收原值與來源明細（{len(_m)} 筆）"
                )
                monthly_table_toggle.setAccessibleName(
                    f"{action}逐筆月營收原值與來源明細"
                )
                if expanded and not _state["done"]:
                    _state["done"] = True
                    add_monthly_table(_lay)
                _det.setVisible(expanded)

            monthly_table_toggle.toggled.connect(update_monthly_table_toggle)
            update_monthly_table_toggle(False)
            layout.addWidget(monthly_table_toggle)
            layout.addWidget(monthly_table_details)
        remaining = tuple(item for item in remaining if item.kind != "monthly_revenue")
        rows = tuple(
            (
                {"monthly_revenue": "月營收", "statement_item": "財報項目", "valuation": "估值", "valuation_metric": "估值"}.get(item.kind, item.kind),
                item.label,
                item.period or "—",
                item.as_of_date or "—",
                item.announced_date or ("缺公告時間" if item.kind == "monthly_revenue" else "—"),
                item.available_at or "—",
                _metric_text(item),
                item.quality,
                item.source_version or "—",
            )
            for item in remaining
        )
        value_tooltips = tuple(
            tuple(
                _fundamental_basis_tooltip(item) if column in {6, 7, 8} else ""
                for column in range(9)
            )
            for item in remaining
        )
        raw_drawer = CollapsibleSectionPanel(
            f"展開完整財報原表、可得時間與口徑稽核（{len(rows)} 筆）",
            collapsed=True,
        )
        raw_drawer.setObjectName("fundamentalRawDetailsDrawer")
        raw_drawer_populated = {"done": False}

        def _populate_raw_drawer(
            expanded: bool,
            _drawer: CollapsibleSectionPanel = raw_drawer,
            _state: dict[str, bool] = raw_drawer_populated,
            _report: StockResearchReportDTO = report,
            _rows: tuple[tuple[str, ...], ...] = rows,
            _tips: tuple[tuple[str, ...], ...] = value_tooltips,
            _src_toggle: QToolButton = source_toggle,
            _src_details: QWidget = source_details,
        ) -> None:
            if not expanded or _state["done"]:
                return
            _state["done"] = True
            if _report.fundamental_comparisons:
                first = _report.fundamental_comparisons[0]
                comparison_rows = tuple(
                    (
                        item.label,
                        _comparison_value_text(item.current_value, item.value_unit),
                        _comparison_value_text(item.prior_value, item.value_unit),
                        _comparison_value_text(item.change_value, item.change_unit),
                    )
                    for item in _report.fundamental_comparisons
                )
                comparison_tips = tuple(
                    tuple(item.note for _ in range(4)) for item in _report.fundamental_comparisons
                )
                self._add_table(
                    _drawer.content_layout,
                    ("項目", first.current_period, first.prior_period, "同比變化"),
                    comparison_rows,
                    200,
                    tooltips=comparison_tips,
                )
            if _rows:
                self._add_table(
                    _drawer.content_layout,
                    ("類型", "項目", "期間", "資料日", "公告日", "資料可得時間", "值", "品質", "版本"),
                    _rows,
                    360,
                    tooltips=_tips,
                )
            _drawer.content_layout.addWidget(_src_toggle)
            _drawer.content_layout.addWidget(_src_details)
            _drawer.content_layout.addWidget(
                self._wrapped_label(
                    "已核單位的金額才顯示幣別及原披露單位；百萬元整數不表示個位元精度。來源單位未核或金額無法解析時，值欄明示不可用，原件仍保留。"
                    "值欄提示說明期間基礎、基礎核實與特徵彙總資格。"
                    + (
                        "具名比較只依其已核來源方法計算，不授其他累計、策略或聚合特徵資格。"
                        if _report.fundamental_comparisons
                        else "未核實或不具彙總資格時，不推算累計或比率。"
                    )
                    + "目前查閱含已實際觀測的官方快照；歷史日期查詢只使用符合可得日限制的資料。"
                    "現況快照沒有原公告日，不作歷史回測證據；各項資料日期可能不同。"
                )
            )

        raw_drawer.toggle_button.toggled.connect(_populate_raw_drawer)
        layout.addWidget(raw_drawer)
        layout.addStretch()

    @staticmethod
    def _flow_dates(rows: Sequence[StockMetricDTO | StockFlowObservationDTO]) -> str:
        """最新資料日只配對當日的可得時間，不用其他日期或資料日補值。"""
        if not rows:
            return "無資料"
        pairs = [
            (row.data_date if isinstance(row, StockFlowObservationDTO) else row.data_as_of,
             row.available_at)
            for row in rows
        ]
        latest = max((day for day, _ in pairs if day), default="")
        stamps = {stamp for day, stamp in pairs if day == latest}
        if not all(stamps):
            available = "未知" if len(stamps) == 1 else "部分未知"
        else:
            available = next(iter(stamps)) if len(stamps) == 1 else "多個時間，見明細"
        return f"資料日 {latest or '未知'}　可得 {available}"

    def _render_flows(self, report: StockResearchReportDTO) -> None:
        layout = self._reset_page("flows")
        layout.addWidget(self._section_heading("籌碼資料與產業事件", report, "flows"))
        flows_cadence_banner = QFrame(self)
        flows_cadence_banner.setObjectName("flowsCadenceBanner")
        flows_cadence_banner.setStyleSheet(
            f"QFrame#flowsCadenceBanner {{ background: {MIDNIGHT_ANALYST.surface_2}; "
            f"border: 1px solid {MIDNIGHT_ANALYST.border}; border-radius: {MIDNIGHT_ANALYST.radius_sm}px; }}"
        )
        flows_cadence_layout = QGridLayout(flows_cadence_banner)
        flows_cadence_layout.setColumnStretch(0, 1)
        flows_cadence_layout.setColumnStretch(1, 1)
        flows_cadence_layout.setContentsMargins(10, 5, 10, 5)
        groups: tuple[tuple[str, Sequence[StockMetricDTO | StockFlowObservationDTO]], ...] = (
            ("法人 · 日", report.institutional), ("信用 · 日", report.credit),
            ("分點 · 日", report.flows), ("集保 · 週", report.shareholding),
        )
        for index, (title, rows) in enumerate(groups):
            dates = self._flow_dates(rows)
            display = dates
            stamp = dates.partition("　可得 ")[2]
            if "T" in stamp:
                try:
                    instant = datetime.fromisoformat(stamp)
                except ValueError:
                    pass
                else:
                    display = dates.replace("　可得 " + stamp, "\n可得 " + instant.isoformat(" ", timespec="seconds"))
            label = self._wrapped_label(f"{title}　{display}")
            label.setTextFormat(Qt.TextFormat.PlainText)
            label.setToolTip(f"{title}　{dates}")
            label.setAccessibleName(f"{title} {dates}")
            label.setStyleSheet(f"color: {MIDNIGHT_ANALYST.text_secondary}; font-size: 9pt; border: none;")
            flows_cadence_layout.addWidget(label, index // 2, index % 2)
        layout.addWidget(flows_cadence_banner)
        layout.addWidget(
            self._wrapped_label(
                "本頁分開顯示分點、法人、信用、集保與產業／事件。"
                "各區資料日與品質以來源實際提供內容為準；缺資料不補零。"
            )
        )
        detail_panel = QWidget()
        detail_panel.setObjectName("stockResearchFlowDetails")
        detail_layout = QVBoxLayout(detail_panel)
        detail_layout.setContentsMargins(0, 0, 0, 0)
        detail_layout.addWidget(self._wrapped_label("詳細圖表與原表；日期、品質及來源沿用原 DTO。"))

        detail_visuals_host = QWidget(detail_panel)
        detail_visuals_layout = QVBoxLayout(detail_visuals_host)
        detail_visuals_layout.setContentsMargins(0, 0, 0, 0)
        detail_layout.addWidget(detail_visuals_host)

        detail_tabs = QTabWidget(detail_panel)
        detail_tabs.setObjectName("stockResearchFlowDetailTabs")
        self.detail_tabs = detail_tabs

        inst_tab = QWidget()
        inst_tab_layout = QVBoxLayout(inst_tab)
        inst_tab_layout.setContentsMargins(4, 4, 4, 4)
        detail_tabs.addTab(inst_tab, "法人原表")

        cred_tab = QWidget()
        cred_tab_layout = QVBoxLayout(cred_tab)
        cred_tab_layout.setContentsMargins(4, 4, 4, 4)
        detail_tabs.addTab(cred_tab, "信用原表")

        tdcc_tab = QWidget()
        tdcc_tab_layout = QVBoxLayout(tdcc_tab)
        tdcc_tab_layout.setContentsMargins(4, 4, 4, 4)
        detail_tabs.addTab(tdcc_tab, "集保級距")

        branch_tab = QWidget()
        branch_tab_layout = QVBoxLayout(branch_tab)
        branch_tab_layout.setContentsMargins(4, 4, 4, 4)
        detail_tabs.addTab(branch_tab, "分點明細")

        events_tab = QWidget()
        events_tab_layout = QVBoxLayout(events_tab)
        events_tab_layout.setContentsMargins(4, 4, 4, 4)
        detail_tabs.addTab(events_tab, "事件證據")

        detail_layout.addWidget(detail_tabs)
        detail_layout.addStretch()

        flow_detail_state: dict[str, object] = {"visuals_done": False, "tabs_done": set()}

        def _populate_flow_tab(tab_idx: int) -> None:
            done_tabs = flow_detail_state["tabs_done"]
            if not isinstance(done_tabs, set) or tab_idx in done_tabs:
                return
            done_tabs.add(tab_idx)
            if tab_idx == 0:
                inst_tab_layout.addWidget(
                    self._render_metric_group(
                        "法人資料",
                        report.institutional,
                        missing_text="目前沒有法人資料；不補零。",
                    )
                )
            elif tab_idx == 1:
                cred_tab_layout.addWidget(
                    self._render_metric_group(
                        "信用資料",
                        report.credit,
                        missing_text="目前沒有信用資料；不補零。",
                    )
                )
            elif tab_idx == 2:
                tdcc_tab_layout.addWidget(self._render_shareholding_group(report.shareholding))
            elif tab_idx == 3:
                if report.flows:
                    rows = tuple(
                        (
                            flow.data_date,
                            flow.branch_name,
                            _integer_text(flow.buy_shares),
                            _integer_text(flow.sell_shares),
                            _integer_text(flow.net_shares),
                            _decimal_text(flow.net_amount_thousand),
                            flow.trade_type or "—",
                            flow.quality,
                        )
                        for flow in report.flows
                    )
                    self._add_table(
                        branch_tab_layout,
                        ("日期", "分點", "買進股數", "賣出股數", "買賣超股數", "淨額千元", "類型", "品質"),
                        rows,
                        320,
                    )
                else:
                    branch_tab_layout.addWidget(
                        self._missing_panel("目前無可用分點籌碼資料；可至「資料與更新」檢查分點更新狀態。")
                    )
            elif tab_idx == 4:
                events = QGroupBox("產業／事件證據")
                event_layout = QVBoxLayout(events)
                self._add_event_table(event_layout, report.events)
                events_tab_layout.addWidget(events)

        def _ensure_flow_details_populated() -> None:
            if not flow_detail_state["visuals_done"]:
                flow_detail_state["visuals_done"] = True
                inst_groups = metric_visuals("法人原觀測", report.institutional)
                tier_groups = shareholding_tier_visuals(report.shareholding)
                credit_groups = metric_visuals("信用原觀測", report.credit)
                shareholding_groups = metric_visuals("集保原觀測", report.shareholding)
                flow_groups = flow_visuals(report.flows)

                primary_groups = []
                secondary_groups = []
                if inst_groups:
                    primary_groups.append(inst_groups[0])
                    secondary_groups.extend(inst_groups[1:])
                if credit_groups:
                    primary_groups.append(credit_groups[0])
                    secondary_groups.extend(credit_groups[1:])
                if tier_groups:
                    primary_groups.append(tier_groups[0])
                    secondary_groups.extend(tier_groups[1:])
                elif shareholding_groups:
                    primary_groups.append(shareholding_groups[0])
                    secondary_groups.extend(shareholding_groups[1:])
                if flow_groups:
                    primary_groups.append(flow_groups[0])
                    secondary_groups.extend(flow_groups[1:])
                if tier_groups and shareholding_groups:
                    secondary_groups.extend(shareholding_groups)

                self._add_research_visuals(
                    detail_visuals_layout,
                    (*primary_groups, *secondary_groups),
                    "目前沒有同日、同來源且已知單位的籌碼數值可繪圖；原表仍可查。",
                )
            _populate_flow_tab(detail_tabs.currentIndex())

        detail_tabs.currentChanged.connect(
            lambda idx: _populate_flow_tab(idx) if flow_detail_state["visuals_done"] else None
        )

        scroll = self.findChild(QScrollArea, "stockResearchScroll_flows")
        def open_details() -> None:
            details_toggle.setChecked(True)
            if isinstance(scroll, QScrollArea):
                scroll.ensureWidgetVisible(detail_panel)

        flows_reader = getattr(self.service, "_read_flows_history_candidate_unqualified", None)
        inst_history: tuple[dict[str, object], ...] = ()
        credit_history: tuple[dict[str, object], ...] = ()
        shareholding_history: tuple[dict[str, object], ...] = ()
        broker_summary: tuple[dict[str, object], ...] = ()
        if not self._saved_snapshot_only and self._saved_projection_snapshot is None and callable(flows_reader) and getattr(report, "stock_code", ""):
            try:
                as_of = report.as_of or None
                fhist = flows_reader(report.stock_code, as_of_date=as_of)
                if isinstance(fhist, dict):
                    inst_history = tuple(fhist.get("institutional", ()) or ())
                    credit_history = tuple(fhist.get("credit", ()) or ())
                    shareholding_history = tuple(fhist.get("shareholding", ()) or ())
                    broker_summary = tuple(fhist.get("broker_summary", ()) or ())
            except Exception:  # noqa: BLE001
                pass

        if inst_history or credit_history or shareholding_history or broker_summary:
            price_points = getattr(report, "price_points", ()) or ()
            dashboard = FlowsDeepDashboardWidget(
                price_points=price_points,
                inst_history=inst_history,
                credit_history=credit_history,
                shareholding_history=shareholding_history,
                broker_summary=broker_summary,
                flows=report.flows,
                events=report.events,
                opener=open_details,
                parent=self,
            )
        else:
            dashboard = FlowsVisualDashboard(
                institutional=report.institutional,
                credit=report.credit,
                shareholding=report.shareholding,
                flows=report.flows,
                events=report.events,
                metric_text_fn=_ownership_metric_text,
                daily_status_fn=_daily_status_text,
                opener=open_details,
                parent=self,
            )
        layout.addWidget(dashboard)
        details_toggle = QToolButton()
        details_toggle.setObjectName("stockResearchFlowDetailsToggle")
        details_toggle.setText("展開詳細圖表與原表")
        details_toggle.setAccessibleName("展開法人、信用、集保、分點與事件詳細資料")
        details_toggle.setCheckable(True)
        def _on_flow_details_toggled(checked: bool) -> None:
            if checked:
                _ensure_flow_details_populated()
            detail_panel.setVisible(checked)

        details_toggle.toggled.connect(_on_flow_details_toggled)
        self._flow_details_toggle = details_toggle
        layout.addWidget(details_toggle)
        detail_panel.hide()
        layout.addWidget(detail_panel)
        layout.addStretch()
        if self._pending_flow_detail_tab:
            pending_tab = self._pending_flow_detail_tab
            self._pending_flow_detail_tab = None
            _ensure_flow_details_populated()
            self._select_flow_detail_tab(pending_tab)

    def _add_flow_facet(
        self, layout: QHBoxLayout, title: str, metrics: Sequence[StockMetricDTO], *,
        section: str, opener: Callable[[], None], value_override: str = "",
        date_override: str = "", state_override: str = "", tooltip_override: str = "",
    ) -> None:
        card = QGroupBox(title)
        card.setObjectName(f"stockResearchFacet_{title}")
        card.setProperty("section", section)
        card_layout = QVBoxLayout(card)
        summary_metrics = _flow_facet_summary_metrics(title, metrics)
        value, date, state, tooltip = _summary_metric_payload(
            summary_metrics,
            "目前缺件",
            include_all=title in {"法人", "信用", "集保"},
        )
        if summary_metrics and all(item.key == "shareholding_tiers" for item in summary_metrics):
            value = "級距原表可查"
        value = value_override or value
        date = date_override or date
        state = state_override or state
        tooltip = tooltip_override or tooltip
        summary = QLabel(f"{value}\n{date}｜{state}")
        summary.setObjectName(f"stockResearchFacetSummary_{title}")
        summary.setWordWrap(True)
        summary.setAccessibleName(f"{title}原觀測摘要、資料日與狀態")
        if tooltip:
            summary.setToolTip(tooltip)
        card_layout.addWidget(summary)
        button = QPushButton("看明細")
        button.setAccessibleName(f"前往{title}原始章節明細")
        button.clicked.connect(opener)
        card_layout.addWidget(button)
        layout.addWidget(card, 1)

    def _add_research_visuals(
        self, layout: QVBoxLayout, groups: Sequence[ResearchVisualGroup], missing: str,
    ) -> tuple[ResearchVisualGroup, ...]:
        """圖卡先行；原表始終保留，不額外取得或改寫報告。"""
        if not groups:
            layout.addWidget(self._wrapped_label(missing))
            return ()
        visible_groups: list[ResearchVisualGroup] = []
        for group in groups[:4]:
            if self._add_research_chart(layout, group):
                visible_groups.append(group)
        if len(groups) > 4:
            extra = QWidget()
            extra_layout = QVBoxLayout(extra)
            for group in groups[4:]:
                self._add_research_chart(extra_layout, group)
            toggle = QToolButton()
            toggle.setText(f"其他原觀測圖卡（{len(groups) - 4} 組）")
            toggle.setCheckable(True)
            toggle.toggled.connect(extra.setVisible)
            extra.hide()
            layout.addWidget(toggle)
            layout.addWidget(extra)
        return tuple(visible_groups)

    def _add_research_chart(self, layout: QVBoxLayout, group: ResearchVisualGroup) -> bool:
        try:
            chart_kind = getattr(group, "chart_kind", "bar")
            semantic = getattr(group, "semantic", "generic")
            orientation = {
                "column": "column",
                "paired_column": "paired_column",
            }.get(chart_kind, "bar")
            periods = tuple(point.label for point in group.points) if chart_kind in {"column", "paired_column"} else None
            chart = ResearchMetricChart(
                group.title, group.unit, group.points, group.note,
                orientation=orientation,
                directional=semantic == "directional",
                periods=periods,
                detail_note=getattr(group, "detail_note", ""),
            )
        except Exception:
            layout.addWidget(self._wrapped_label(f"{group.title}圖卡暫時無法顯示；下方原表仍可查閱。"))
            return False
        layout.addWidget(chart)
        return True

    def _render_metric_group(
        self,
        title: str,
        metrics: Sequence[StockMetricDTO],
        *,
        missing_text: str,
    ) -> QGroupBox:
        group = QGroupBox(title)
        group_layout = QVBoxLayout(group)
        if not metrics:
            group_layout.addWidget(self._missing_panel(missing_text))
            return group
        rows = tuple(
            (
                metric.label,
                _ownership_metric_text(metric),
                metric.data_as_of or "—",
                _quality_label(metric.quality),
            )
            for metric in metrics
        )
        tooltips = tuple(_metric_tooltip_row(metric) for metric in metrics)
        self._add_table(
            group_layout,
            ("項目", "值", "資料日", "品質"),
            rows,
            300,
            tooltips=tooltips,
            compact_columns=True,
            numeric_columns=(1,),
        )
        group_layout.addWidget(
            self._wrapped_label("資料可得時間與來源識別請滑過列中內容查看；完整來源仍保留在摘要的來源明細。")
        )
        return group

    def _render_shareholding_group(
        self,
        metrics: Sequence[StockMetricDTO],
    ) -> QGroupBox:
        group = QGroupBox("集保股權分散")
        group_layout = QVBoxLayout(group)
        summary_metrics = tuple(
            metric for metric in metrics if metric.key != "shareholding_tiers"
        )
        if summary_metrics:
            rows = tuple(
                (
                    metric.label,
                    _ownership_metric_text(metric),
                    metric.data_as_of or "—",
                    _quality_label(metric.quality),
                )
                for metric in summary_metrics
            )
            tooltips = tuple(_metric_tooltip_row(metric) for metric in summary_metrics)
            self._add_table(
                group_layout,
                ("摘要項目", "值", "資料日", "品質"),
                rows,
                220,
                tooltips=tooltips,
                compact_columns=True,
                numeric_columns=(1,),
            )
        tier_metric = next(
            (metric for metric in metrics if metric.key == "shareholding_tiers"),
            None,
        )
        if tier_metric is None:
            group_layout.addWidget(self._missing_panel("目前沒有持股級距明細；不補零。"))
            return group

        tier_group = QGroupBox("持股級距明細")
        tier_layout = QVBoxLayout(tier_group)
        tier_layout.addWidget(
            self._wrapped_label(
                "每列顯示級距、人數、持有股數與占集保庫存比例。"
                "滑過資料列可查看來源明細；「—」表示未提供。"
            )
        )
        tier_presentation = build_shareholding_tier_table(tier_metric.value_text)
        if tier_presentation.rows:
            self._add_presentation_table(
                tier_layout,
                ("級距", "人數", "股數", "比例"),
                tier_presentation,
                560,
                object_name="stockResearchShareholdingTiers",
                compact_columns=False,
                numeric_columns=(1, 2, 3),
                max_visible_rows=None,
                balanced_columns=True,
            )
            if tier_presentation.note:
                tier_layout.addWidget(self._wrapped_label(tier_presentation.note))
        else:
            missing = tier_presentation.note or "目前沒有可辨識的持股級距明細。"
            missing_panel = self._missing_panel(missing)
            missing_panel.setToolTip(tier_metric.value_text or "來源未提供原始級距內容。")
            tier_layout.addWidget(missing_panel)
        group_layout.addWidget(tier_group)
        return group

    def _render_position(
        self,
        position: StockPositionSnapshotDTO | None,
        portfolio_scenario: PortfolioScenarioStockProjection | None = None,
    ) -> None:
        layout = self._reset_page("position")
        layout.addWidget(
            QLabel(
                "封存配置投影優先呈現原保存證據；無封存投影時才顯示既有 "
                "PortfolioService、持倉健康狀態／退出分析唯讀契約。"
            )
        )
        if portfolio_scenario is not None:
            self._render_portfolio_scenario_position(layout, portfolio_scenario)
            return
        if position is None:
            layout.addWidget(self._missing_panel("沒有此股票的持倉資料列；持倉健康狀態與退出分析不會對非持倉股票推導動作。"))
            layout.addStretch()
            return
        summary = QGroupBox("持倉與風險速覽")
        summary.setObjectName("stockPositionRiskSummary")
        summary_layout = QVBoxLayout(summary)
        summary_layout.setContentsMargins(8, 8, 8, 8)
        summary_layout.setSpacing(6)
        cards = QGridLayout()
        cards.setContentsMargins(0, 0, 0, 0)
        cards.setHorizontalSpacing(6)
        cards.setVerticalSpacing(6)
        pnl_color = ""
        if position.unrealized_pnl is not None:
            if position.unrealized_pnl > 0:
                pnl_color = MIDNIGHT_ANALYST.market_up
            elif position.unrealized_pnl < 0:
                pnl_color = MIDNIGHT_ANALYST.market_down
        pnl_pct_color = ""
        if position.unrealized_pnl_pct is not None:
            if position.unrealized_pnl_pct > 0:
                pnl_pct_color = MIDNIGHT_ANALYST.market_up
            elif position.unrealized_pnl_pct < 0:
                pnl_pct_color = MIDNIGHT_ANALYST.market_down
        card_values = (
            (
                "未實現損益",
                _decimal_text(position.unrealized_pnl) if position.unrealized_pnl is not None else "未提供",
                "stockPositionSummaryValue_pnl",
                pnl_color,
            ),
            (
                "未實現損益率",
                _percent_text(position.unrealized_pnl_pct) if position.unrealized_pnl_pct is not None else "未提供",
                "stockPositionSummaryValue_pnlPct",
                pnl_pct_color,
            ),
            (
                "健康狀態",
                _position_read_status(
                    position.health_label or position.health_status,
                    raw_value=position.health_status,
                ),
                "stockPositionSummaryValue_health",
                "",
            ),
            (
                "退出分析",
                _position_read_status(position.exit_status),
                "stockPositionSummaryValue_exit",
                "",
            ),
        )
        for index, (title, value, object_name, value_color) in enumerate(card_values):
            card = QFrame()
            card.setObjectName(f"{object_name}Card")
            card.setFrameShape(QFrame.Shape.StyledPanel)
            card.setStyleSheet(
                f"QFrame#{object_name}Card {{ background: {MIDNIGHT_ANALYST.surface_2}; "
                f"border: 1px solid {MIDNIGHT_ANALYST.border}; border-radius: 6px; }}"
            )
            card.setAccessibleName(f"持倉速覽{title}卡片")
            card_layout = QVBoxLayout(card)
            card_layout.setContentsMargins(8, 5, 8, 5)
            card_layout.setSpacing(2)
            title_label = QLabel(title)
            title_label.setStyleSheet(f"color: {MIDNIGHT_ANALYST.text_secondary};")
            title_label.setAccessibleName(f"持倉速覽{title}欄位")
            value_label = QLabel(value)
            value_label.setObjectName(object_name)
            value_label.setWordWrap(True)
            value_label.setStyleSheet(
                f"color: {value_color or MIDNIGHT_ANALYST.text_primary}; font-weight: 700;"
            )
            value_label.setAccessibleName(f"本次持倉{title}原值")
            card_layout.addWidget(title_label)
            card_layout.addWidget(value_label)
            cards.addWidget(card, index // 2, index % 2)
        summary_layout.addLayout(cards)
        date_strip = QLabel(
            f"持倉：{'持有中' if position.is_holding else '非持倉'}｜"
            f"讀取日：{position.position_as_of or '未提供'}｜"
            f"行情資料日：{position.quote_data_date or '未提供'}"
        )
        date_strip.setObjectName("stockPositionSummaryDateStrip")
        date_strip.setWordWrap(True)
        date_strip.setAccessibleName("本次持倉狀態與讀取日期")
        date_strip.setStyleSheet(f"color: {MIDNIGHT_ANALYST.text_secondary};")
        summary_layout.addWidget(date_strip)
        summary_layout.addWidget(
            self._wrapped_label("僅整理本次持倉讀取值與既有狀態；缺值維持未提供，不推導交易動作。")
        )
        layout.addWidget(summary)
        health_exit_row = QHBoxLayout()
        health_exit_row.setSpacing(8)
        health = QGroupBox(
            "持倉健康狀態｜"
            + _position_read_status(
                position.health_label or position.health_status,
                raw_value=position.health_status,
            )
        )
        health_layout = QVBoxLayout(health)
        health_layout.addWidget(self._wrapped_label(_join_or_missing(position.health_reasons, "沒有持倉健康狀態理由。")))
        health_exit_row.addWidget(health, 1)
        exit_group = QGroupBox(
            f"退出分析｜{_position_read_status(position.exit_status)}"
        )
        exit_layout = QVBoxLayout(exit_group)
        exit_layout.addWidget(self._wrapped_label(_join_or_missing(position.exit_reasons, "目前沒有可用的持倉退出分析；不推導賣出動作。")))
        exit_details = (
            ("退出分析來源", position.exit_source_id or "未提供"),
            ("退出分析可得時間", position.exit_available_at or "未提供"),
            ("研究用途限定", "是" if position.exit_research_only else "否"),
            ("允許自動動作", "是" if position.exit_auto_action_allowed else "否"),
        )
        exit_layout.addWidget(self._wrapped_label("；".join(f"{label}：{value}" for label, value in exit_details)))
        health_exit_row.addWidget(exit_group, 1)
        layout.addLayout(health_exit_row)

        pos_drawer = CollapsibleSectionPanel(
            "展開持倉原始欄位、成本明細與健康來源追蹤（13 欄）",
            collapsed=True,
        )
        pos_drawer.setObjectName("stockPositionRawDetailsDrawer")
        rows = (
            ("持倉狀態", "持有中" if position.is_holding else "非持倉"),
            ("持倉讀取日", position.position_as_of or "—"),
            ("持有股數", _decimal_text(position.quantity)),
            ("平均成本", _decimal_text(position.average_cost)),
            ("投入金額", _decimal_text(position.invested_amount)),
            ("持倉估值行情價格", _decimal_text(position.current_price)),
            ("行情資料日", position.quote_data_date or "—"),
            ("行情可得時間", position.quote_available_at or "來源未提供"),
            ("未實現損益", _decimal_text(position.unrealized_pnl)),
            ("未實現損益%", _percent_text(position.unrealized_pnl_pct)),
            ("曝險", _bp_text(position.exposure_bp)),
            ("來源", position.source_type or position.source_id or "—"),
            ("最後交易日", position.last_trade_date or "—"),
        )
        self._add_table(pos_drawer.content_layout, ("欄位", "值"), rows, 300)
        if position.health_status:
            pos_drawer.content_layout.addWidget(self._wrapped_label("原始狀態碼：" + position.health_status))
        if position.health_source_trace:
            pos_drawer.content_layout.addWidget(self._wrapped_label("健康狀態來源追蹤：" + "；".join(position.health_source_trace)))
        layout.addWidget(pos_drawer)
        if position.limitations:
            layout.addWidget(self._missing_panel(_join_or_missing(position.limitations, "")))
        layout.addStretch()

    def _render_portfolio_scenario_position(
        self,
        layout: QVBoxLayout,
        projection: PortfolioScenarioStockProjection,
    ) -> None:
        layout.addWidget(
            self._scenario_label(
                "這是原封存情境對單股的唯讀投影，屬於舊保存證據與假設；"
                "不代表今日帳本、目前行情或已成交交易，也不建立新的建議或退出分析。"
            )
        )

        reference = projection.reference
        identity_lines = (
            f"原帳種：{reference.account_kind}",
            f"原 portfolio_id：{reference.portfolio_id}",
            f"原 snapshot_id：{projection.snapshot_id}",
            f"原 artifact_id：{reference.artifact_id}",
            f"帳戶來源 hash：{projection.account_source_hash}",
            f"研究來源 hash：{projection.research_source_hash}",
            f"context 來源 hash：{projection.context_source_hash}",
            f"帳戶資料日：{projection.account_as_of_date or '未提供'}",
            f"帳戶可得時間：{projection.account_available_at or '未提供'}",
            f"決策時間：{projection.decision_at or '未提供'}",
            f"context 可得時間：{projection.context_available_at or '未提供'}",
        )
        layout.addWidget(self._scenario_label("\n".join(identity_lines)))

        account_group = QGroupBox("原完整帳本與此股估值欄位")
        account_layout = QVBoxLayout(account_group)
        account_rows = (
            ("股票代碼", projection.stock_code),
            ("原帳戶現金", str(projection.cash_amount)),
            ("原帳戶 NAV", str(projection.total_value)),
            ("原 snapshot 持有股數", str(projection.quantity)),
            ("原 mark_price", self._scenario_value_text(projection.mark_price)),
            ("原 market_value", self._scenario_value_text(projection.market_value)),
            ("原 current_weight", f"{projection.current_weight_bp} bp"),
            ("原健康狀態", self._scenario_value_text(projection.health_state)),
            ("原健康狀態已知", "是" if projection.health_known else "否"),
        )
        self._add_table(account_layout, ("欄位", "封存值"), account_rows, 330)
        account_layout.addWidget(
            self._scenario_label(
                "原 mark_price 的發布／可得時間沒有單獨欄位；帳戶及 context 時鐘不等於 mark 發布時間。"
            )
        )
        if projection.quantity == 0:
            account_layout.addWidget(
                self._scenario_label(
                    "原完整帳戶投影已提供，此股在該 snapshot 的數量為 0；"
                    "這與沒有載入封存來源不同。"
                )
            )
        layout.addWidget(account_group)

        targets_group = QGroupBox("原封存情境 targets（研究投影，不是交易指令）")
        targets_layout = QVBoxLayout(targets_group)
        target_rows = tuple(
            (
                target.scenario_kind,
                self._scenario_value_text(target.rule_requested_weight_bp),
                self._scenario_value_text(target.target_weight_bp),
                self._scenario_value_text(target.current_weight_bp),
                self._scenario_value_text(target.gap_weight_bp),
                self._scenario_value_text(target.executable_shares),
                self._scenario_value_text(target.executable_amount),
                self._scenario_value_text(target.estimated_cost),
            )
            for target in projection.targets
        )
        if target_rows:
            self._add_table(
                targets_layout,
                (
                    "原情境",
                    "requested bp",
                    "target bp",
                    "current bp",
                    "gap bp",
                    "數量（股）",
                    "金額",
                    "估計成本",
                ),
                target_rows,
                360,
                max_visible_rows=None,
            )
            for target in projection.targets:
                diagnostics = "；".join(target.diagnostics) or "無診斷列"
                targets_layout.addWidget(
                    self._scenario_label(
                        f"{target.scenario_kind} 原診斷：{diagnostics}"
                    )
                )
        else:
            targets_layout.addWidget(
                self._scenario_label("封存 target：未提供。")
            )
        layout.addWidget(targets_group)
        layout.addStretch()

    @classmethod
    def _scenario_label(cls, text: str) -> QLabel:
        label = cls._wrapped_label(text)
        label.setTextFormat(Qt.TextFormat.PlainText)
        return label

    @staticmethod
    def _scenario_value_text(value: object) -> str:
        if value is None or value == "":
            return "未提供"
        return str(value)

    def _render_market_status(
        self, status: StockMarketStatusSnapshotDTO | None
    ) -> None:
        """顯示當下市場狀態證據，並保留非 PIT／非建議用途界線。"""

        if status is None:
            self.market_status_label.setText("當下上市／交易狀態：未提供。")
            self.market_status_evidence_label.setText(
                "缺少狀態快照；不得由缺少行情推論停牌或下市。"
            )
            return

        status_labels = {
            "available": "來源可用",
            "partial": "部分來源可用",
            "unknown": "未核實",
            "unavailable": "不可用",
        }
        listing_labels = {
            "listed": "已上市",
            "delisted": "已下市",
            "conflict": "來源衝突",
            "unknown": "未核實",
        }
        status_text = _market_status_label(status.status, status_labels)
        listing_text = listing_labels.get(
            status.listing_status, f"未知狀態（{status.listing_status}）"
        )
        loaded_name = getattr(getattr(self, "_loaded_report", None), "stock_name", None)
        display_name = status.name or loaded_name or "未提供"
        lines = [
            f"核對狀態：{status_text}｜上市狀態：{listing_text}｜市場：{status.market or '未提供'}｜名稱：{display_name}",
            f"範圍：{status.scope or '未提供'}｜可用於歷史 PIT：{'是' if status.pit_eligible else '否'}｜觀測時間：{status.observed_at or '未提供'}",
            "行情／事件資料日：" + ("、".join(status.source_data_dates) or "未提供"),
        ]
        for restriction in status.trading_restrictions:
            lines.append(self._market_restriction_text(restriction))
        if not status.trading_restrictions and status.status in {"unknown", "unavailable"}:
            lines.append("目前沒有經核實的交易限制內容；不得由缺少行情推論停牌或下市。")
        if status.source_warnings:
            lines.append("來源警示：" + "；".join(status.source_warnings))
        if status.partial_failure:
            lines.append("部分來源讀取失敗；本狀態不是完整查核結果。")
        if status.limitations:
            lines.append("限制：" + "；".join(status.limitations))
        self.market_status_label.setText("\n".join(lines))

        evidence_lines = []
        for evidence in status.status_evidence:
            evidence_lines.append(self._market_status_evidence_text(evidence))
        if status.source_ids:
            evidence_lines.append("來源 ID：" + "、".join(status.source_ids))
        self.market_status_evidence_label.setText(
            "\n".join(evidence_lines) if evidence_lines else "來源證據明細未提供。"
        )

    @staticmethod
    def _official_attention_value(value: str) -> str:
        return value if value else "未提供"

    @staticmethod
    def _official_attention_short_sha(value: str) -> str:
        if not value:
            return "未提供"
        if len(value) <= 32:
            return value
        return f"{value[:16]}…{value[-8:]}"

    def _render_official_attention(
        self, attention: StockOfficialAttentionDTO | None
    ) -> None:
        """逐字展示 TWSE 注意公告原文，不混入市場限制或研究理由。"""

        if attention is None:
            self.official_attention_label.setText("TWSE 官方注意公告：未提供。")
            self.official_attention_evidence_label.setText(
                "缺少官方注意公告快照；不據此推論無公告或其他市場狀態。"
            )
            self.official_attention_evidence_label.setToolTip("")
            return

        lines: list[str] = []
        if attention.status == "available":
            if not attention.rows:
                lines.append("此TWSE公告日查無此代碼；未判定其他市場。")
            else:
                lines.append("TWSE 官方注意公告原文：")
                for row in attention.rows:
                    lines.extend(self._official_attention_row_lines(row))
            lines.extend(f"來源限制：{item}" for item in attention.limitations if item)
        elif attention.status == "unknown":
            lines.append("TWSE 官方注意公告狀態：未知。")
            limitations = tuple(item for item in attention.limitations if item)
            lines.extend(
                f"來源限制：{item}" for item in limitations
            )
            if not limitations:
                lines.append("具名來源限制未提供；不得推論查無公告。")
        else:
            lines.append(
                "TWSE 官方注意公告狀態："
                f"{self._official_attention_value(attention.status)}。"
            )
            lines.extend(
                f"來源限制：{item}"
                for item in attention.limitations
                if item
            )
        self.official_attention_label.setText("\n".join(lines))

        manifest_sha = self._official_attention_short_sha(attention.manifest_sha256)
        receipt_sha = self._official_attention_short_sha(attention.receipt_sha256)
        evidence_lines = (
            f"查詢日期：{self._official_attention_value(attention.query_date)}",
            f"來源 URL：{self._official_attention_value(attention.source_url)}",
            f"資料可用小時：{self._official_attention_value(attention.available_hour)}",
            f"可用時間依據：{self._official_attention_value(attention.availability_basis)}",
            f"Manifest SHA-256：{manifest_sha}",
            f"Receipt SHA-256：{receipt_sha}",
        )
        self.official_attention_evidence_label.setText("\n".join(evidence_lines))
        self.official_attention_evidence_label.setToolTip(
            "完整 Manifest SHA-256："
            f"{self._official_attention_value(attention.manifest_sha256)}\n"
            "完整 Receipt SHA-256："
            f"{self._official_attention_value(attention.receipt_sha256)}"
        )

    @classmethod
    def _official_attention_row_lines(
        cls, row: StockOfficialAttentionRowDTO
    ) -> tuple[str, ...]:
        return (
            f"股票：{cls._official_attention_value(row.stock_code)} "
            f"{cls._official_attention_value(row.stock_name)}",
            f"公告日期（原文）：{cls._official_attention_value(row.official_date_original_text)}",
            "原累計公告次數（原文；不代表連續日數）："
            f"{cls._official_attention_value(row.announcement_count_original_text)}",
            f"原因（原文）：{cls._official_attention_value(row.reason_text)}",
            f"收盤價（原文）：{cls._official_attention_value(row.closing_price_original_text)}",
            f"本益比（原文）：{cls._official_attention_value(row.pe_original_text)}",
        )

    @staticmethod
    def _market_restriction_text(restriction: StockTradingRestrictionDTO) -> str:
        effective = " 至 ".join(
            value or "未提供"
            for value in (restriction.effective_from, restriction.effective_to)
        )
        return (
            f"交易限制註記：{restriction.restriction_type}／{restriction.restriction_state}｜"
            f"有效期間：{effective}｜公告日：{restriction.published_date or '未提供'}｜"
            f"復牌日：{restriction.resumed_on or '未提供'}｜"
            f"來源：{restriction.source_id or '未提供'}｜{restriction.details or '未提供明細'}。"
            "此註記只呈現來源證據，不代表交易建議。"
        )

    @staticmethod
    def _market_status_evidence_text(evidence: StockMarketStatusEvidenceDTO) -> str:
        valid_from = evidence.effective_from or "未提供"
        valid_to = evidence.effective_to or "未提供"
        return (
            f"證據：{evidence.evidence_type}｜來源：{evidence.source_id}｜"
            f"資料日：{'、'.join(evidence.source_data_dates) or '未提供'}｜"
            f"公告日：{evidence.published_date or '未提供'}｜"
            f"有效期間：{valid_from} 至 {valid_to}｜"
            f"擷取時間：{evidence.observed_at or '未提供'}｜"
            f"公告參照：{evidence.notice_reference or '未提供'}"
        )

    def _resolve_saved_source_options(
        self,
        report: StockResearchReportDTO,
    ) -> tuple[StockSavedSourceOptionDTO, ...]:
        if report.saved_source_options:
            return report.saved_source_options
        cache = getattr(self, "_deferred_saved_source_options", None)
        if cache is None:
            cache = {}
            self._deferred_saved_source_options = cache
        key = (report.stock_code, report.as_of)
        return cache.get(key, ())

    def _populate_saved_source_combo(
        self,
        options: Sequence[StockSavedSourceOptionDTO],
        *,
        loading: bool = False,
        error: bool = False,
    ) -> None:
        combo = getattr(self, "saved_source_combo", None)
        status_lbl = getattr(self, "saved_source_status_label", None)
        use_btn = getattr(self, "use_saved_source_button", None)
        if combo is None:
            return
        combo.clear()
        if error:
            combo.addItem("讀取失敗，請重新載入報告後再試", None)
            combo.setEnabled(False)
            if use_btn is not None:
                use_btn.setEnabled(False)
            if status_lbl is not None:
                status_lbl.setText("無法讀取保存推薦來源，尚不能判定清單是否為空。")
                status_lbl.setStyleSheet(f"color: {MIDNIGHT_ANALYST.warning}; font-size: 11px;")
            return
        if loading:
            combo.addItem("正在背景掃描此股可用的已保存推薦來源…", None)
            combo.setEnabled(False)
            if use_btn is not None:
                use_btn.setEnabled(False)
            if status_lbl is not None:
                status_lbl.setText("狀態：正在背景讀取並核對包含此股的已保存推薦結果（頁面已先顯示，不卡操作）…")
                status_lbl.setStyleSheet(f"color: {MIDNIGHT_ANALYST.accent}; font-size: 11px; font-weight: 600;")
            return
        combo.setEnabled(True)
        if use_btn is not None:
            use_btn.setEnabled(True)
        combo.addItem("請明確選擇；不自動套用最新結果", None)
        for option in options:
            combo.addItem(
                f"{option.label}｜決策 {option.decision_date or '未知'}｜資料 {option.data_date or '未知'}",
                option.result_id,
            )
        if status_lbl is not None:
            if options:
                status_lbl.setText(f"✓ 已完成掃描：共 {len(options)} 筆包含此股的已保存推薦來源可供選擇")
                status_lbl.setStyleSheet(f"color: {MIDNIGHT_ANALYST.text_secondary}; font-size: 11px;")
            else:
                status_lbl.setText("已完成掃描：目前無包含此股的已保存推薦來源（可點下方前往推薦分析建立並保存）")
                status_lbl.setStyleSheet(f"color: {MIDNIGHT_ANALYST.text_muted}; font-size: 11px;")

    def _ensure_saved_source_options_loaded(self, report: StockResearchReportDTO) -> None:
        if report.saved_source_options:
            self._populate_saved_source_combo(report.saved_source_options, loading=False)
            return
        if self._saved_snapshot_only:
            self._populate_saved_source_combo((), error=True)
            self.saved_source_status_label.setText("此保存快照未提供可選來源清單。")
            return
        cache = getattr(self, "_deferred_saved_source_options", None)
        if cache is None:
            cache = {}
            self._deferred_saved_source_options = cache
        key = (report.stock_code, report.as_of)
        if key in cache:
            self._populate_saved_source_combo(cache[key], loading=False)
            return
        reader = getattr(self.service, "read_saved_source_options", None)
        if not callable(reader):
            self._populate_saved_source_combo((), error=True)
            return

        # 保存資料庫的單一檔案也可能包含大量結果，正式來源一律背景讀取。
        runs_dir = getattr(getattr(self.service, "watchlist_analysis_service", None), "runs_dir", None)
        if runs_dir is None:
            try:
                opts_sync = tuple(reader(report.stock_code, as_of_date=report.as_of or None))
            except Exception:  # noqa: BLE001
                self._populate_saved_source_combo((), error=True)
                return
            cache[key] = opts_sync
            self._populate_saved_source_combo(opts_sync, loading=False)
            return

        self._populate_saved_source_combo((), loading=True)
        holder: list[TaskWorker] = []
        request_id = self._request_id

        def _job() -> tuple[StockSavedSourceOptionDTO, ...]:
            w = holder[0] if holder else None
            parameters = inspect.signature(reader).parameters.values()
            if any(
                parameter.name == "cancel_callback"
                or parameter.kind is inspect.Parameter.VAR_KEYWORD
                for parameter in parameters
            ):
                return tuple(
                    reader(
                        report.stock_code,
                        as_of_date=report.as_of or None,
                        cancel_callback=lambda: bool(self._closing or (w is not None and w.is_cancelled())),
                    )
                )
            return tuple(reader(report.stock_code, as_of_date=report.as_of or None))

        worker = TaskWorker(_job)
        holder.append(worker)

        def _on_done(result: object) -> None:
            opts = tuple(result) if isinstance(result, (tuple, list)) else ()
            if self._loaded_report is report and self._request_id == request_id:
                cache[key] = opts
                self._populate_saved_source_combo(opts, loading=False)

        def _on_err(_msg: str) -> None:
            if self._loaded_report is report and self._request_id == request_id:
                self._populate_saved_source_combo((), error=True)

        self._workers.add(worker)
        worker.finished.connect(_on_done)
        worker.error.connect(_on_err)
        worker.native_thread_finished.connect(lambda item=worker: self._worker_finished(item))
        worker.start()

    def _render_decision(self, report: StockResearchReportDTO) -> None:
        layout = self._reset_page("decision")
        section_then = QGroupBox("一、當時可知（研究快照、保存來源與原 Rule 條件）")
        section_then.setObjectName("stockResearchDecisionThenSection")
        then_layout = QVBoxLayout(section_then)
        then_layout.setSpacing(6)
        section_verified = QGroupBox("二、後續驗證（歷史保存事件與實際成果追蹤）")
        section_verified.setObjectName("stockResearchDecisionVerifiedSection")
        verified_layout = QVBoxLayout(section_verified)
        verified_layout.setSpacing(6)
        section_current = QGroupBox("三、現況研究（當下獨立 ML 研究與規則觀測）")
        section_current.setObjectName("stockResearchDecisionCurrentSection")
        current_layout = QVBoxLayout(section_current)
        current_layout.setSpacing(6)
        layout.addWidget(section_then)
        layout.addWidget(section_verified)
        layout.addWidget(section_current)

        source_group = QGroupBox("明確選擇此股的保存推薦來源")
        source_layout = QVBoxLayout(source_group)
        self.saved_source_status_label = QLabel("", source_group)
        self.saved_source_status_label.setObjectName("stockResearchSavedSourceStatus")
        self.saved_source_status_label.setWordWrap(True)
        source_layout.addWidget(self.saved_source_status_label)
        self.saved_source_combo = QComboBox()
        self.saved_source_combo.setObjectName("stockResearchSavedSource")
        self.use_saved_source_button = QPushButton("載入選定來源")
        self.use_saved_source_button.setObjectName("stockResearchUseSavedSource")
        self.use_saved_source_button.clicked.connect(self._use_saved_source)
        self._ensure_saved_source_options_loaded(report)
        self.create_analysis_button = QPushButton(f"前往推薦分析，分析 {report.stock_code} 並保存")
        self.create_analysis_button.setObjectName("stockResearchCreateAnalysis")
        self.create_analysis_button.clicked.connect(lambda: self.createAnalysisRequested.emit(self._active_code))
        self.current_ml_mode_button = QPushButton("查看當下獨立 ML 研究（保留保存 Advice）")
        self.current_ml_mode_button.setObjectName("stockResearchCurrentMLMode")
        self.current_ml_mode_button.setToolTip(
            "以目前觀測日期讀取此股的獨立 ML 研究；保留已選保存 Advice 身分，不將 ML 合併進 Advice。"
        )
        self.current_ml_mode_button.clicked.connect(self._use_current_stock_research_mode)
        self.current_ml_mode_button.setEnabled(
            self.context is None
            or self.context.ml_scope_mode != "current_stock_research"
        )
        saved_context = self._saved_decision_context
        self.saved_ml_mode_button = QPushButton("返回此股已選保存來源與 Advice")
        self.saved_ml_mode_button.setObjectName("stockResearchSavedDecisionMode")
        self.saved_ml_mode_button.clicked.connect(self._use_selected_saved_decision_mode)
        self.saved_ml_mode_button.setVisible(
            bool(saved_context and saved_context.stock_code == report.stock_code)
        )
        self.saved_ml_mode_button.setEnabled(
            bool(saved_context and saved_context.stock_code == report.stock_code)
            and not (
                self.context is not None
                and self.context.ml_scope_mode == "selected_saved_decision"
            )
        )
        self.saved_source_hint_label = self._wrapped_label(
            "只列查詢日期內且包含此股的最近保存來源（最多檢查30筆）。若無來源，可建立指定股票分析、保存後返回本頁重新載入，再明確選取。未入選時仍保留排除理由，不補造 Advice／ML 機率。"
        )
        self.decision_source_more_button = create_more_actions_button(
            targets=[self.saved_source_hint_label],
            expanded=False,
            tooltip_collapsed="展開保存推薦來源說明",
            tooltip_expanded="收合保存推薦來源說明",
            accessible_name="保存推薦來源更多說明",
        )
        self.decision_source_more_button.setObjectName("stockResearchDecisionSourceMore")
        source_primary_row = QHBoxLayout()
        source_primary_row.setContentsMargins(0, 0, 0, 0)
        source_primary_row.addWidget(self.saved_source_combo, 1)
        source_primary_row.addWidget(self.use_saved_source_button, 0)
        source_primary_row.addWidget(self.decision_source_more_button, 0)
        source_layout.addLayout(source_primary_row)
        source_actions_row = QHBoxLayout()
        source_actions_row.setContentsMargins(0, 0, 0, 0)
        source_actions_row.addWidget(self.create_analysis_button)
        source_actions_row.addWidget(self.current_ml_mode_button)
        source_actions_row.addWidget(self.saved_ml_mode_button)
        source_actions_row.addStretch(1)
        source_layout.addLayout(source_actions_row)
        source_layout.addWidget(self.saved_source_hint_label)
        then_layout.addWidget(source_group)
        advice_group = QGroupBox("Advice（沿用既有 AdviceComposer）")
        advice_layout = QVBoxLayout(advice_group)
        self._render_advice_content(advice_layout, report.advice, report.position)
        then_layout.addWidget(advice_group)

        rule_group = QGroupBox("Rule 證據")
        rule_layout = QVBoxLayout(rule_group)
        context = self.context
        if context is not None and context.ml_scope_mode == "current_stock_research":
            current_rule_reasons = _current_stock_research_rule_reasons(report)
            rule_group.setTitle(
                f"當下技術／Rule 證據（本次查詢日：{report.as_of or '未知'}）"
            )
            rule_layout.addWidget(
                self._wrapped_label(
                    _join_or_missing(
                        tuple(
                            _display_current_technical_reason(item)
                            for item in current_rule_reasons
                        ),
                        "目前沒有可追溯的當下技術／Rule 理由。",
                    )
                )
            )
            if context.result_id:
                saved_group = QGroupBox(
                    f"已保存 Advice 原 Rule 理由（原決策日：{context.decision_date or '未知'}）"
                )
                saved_layout = QVBoxLayout(saved_group)
                saved_layout.addWidget(
                    self._wrapped_label(
                        _join_or_missing(
                            report.advice.rule_reasons,
                            "所選保存來源沒有可呈現的原 Rule 理由。",
                        )
                    )
                )
                rule_layout.addWidget(saved_group)
        else:
            rule_layout.addWidget(
                self._wrapped_label(
                    _join_or_missing(report.rule_reasons, "目前沒有可追溯 Rule reason。")
                )
            )
        then_layout.addWidget(rule_group)

        ml_group = QGroupBox("ML 研究輸出（以 bp／H5 呈現；不是機率或交易指令）")
        ml_group.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Maximum)
        ml_layout = QVBoxLayout(ml_group)
        ml = report.ml
        ml_scope = getattr(ml, "scope_mode", "")
        context = self.context
        is_personal_h20_context = bool(
            context is not None
            and context.source_kind in {
                "personal_h20_saved_cohort",
                "personal_h20_research_bookmark",
            }
        )
        if ml_scope == "current_stock_research":
            ml_group.setTitle(f"當前ML研究（研究日：{report.as_of or '未提供'}）")
        elif ml_scope == "selected_saved_decision":
            ml_group.setTitle(
                f"所選保存決策ML研究（模型事件日：{ml.event_date or '未提供'}）"
            )
        if is_personal_h20_context:
            ml_group.setTitle("另一份個股 ML 報告（與上方 H20 毛報酬分開）")
        ml_group.setObjectName("stockResearchMLGroup")
        scope_label = {
            "current_stock_research": "當下個股獨立研究（不併入保存 Advice）",
            "selected_saved_decision": "精確選定的保存決策來源",
        }.get(ml_scope, "未提供／未識別")
        if is_personal_h20_context:
            scope_label = {
                "current_stock_research": "個股報告 ML 的當下研究範圍",
                "selected_saved_decision": "個股報告 ML 的保存決策範圍",
            }.get(ml_scope, "個股報告 ML 範圍未提供")
            separation_note = self._wrapped_label(
                "本區只呈現個股報告 ML 的讀取結果，與上方個人 H20 保存預測分開核驗。"
                "本區顯示「未提供」只代表沒有符合本區條件的報告 ML 估計；"
                "H20 的來源狀態與數值請看上方保存 H20 區，本區不替代或否定它。"
            )
            separation_note.setObjectName("stockResearchMLH20Separation")
            ml_layout.addWidget(separation_note)
        ml_layout.addWidget(self._wrapped_label(
            _ml_estimate_summary(ml, personal_h20_context=is_personal_h20_context)
        ))
        audit_group = QGroupBox("資料稽核：模型身份、來源與原始診斷")
        audit_group.setObjectName("stockResearchMLAudit")
        audit_layout = QVBoxLayout(audit_group)
        audit_group.setVisible(False)
        audit_toggle = QPushButton("展開資料稽核（版本／Run／雜湊／原始診斷）")
        audit_toggle.setObjectName("stockResearchMLAuditToggle")
        audit_toggle.setCheckable(True)
        audit_toggle.toggled.connect(audit_group.setVisible)
        audit_toggle.toggled.connect(
            lambda expanded: audit_toggle.setText(
                "收合資料稽核（版本／Run／雜湊／原始診斷）"
                if expanded else "展開資料稽核（版本／Run／雜湊／原始診斷）"
            )
        )
        ml_rows = [
            ("範圍", scope_label),
            ("狀態", ml.status or "未提供"),
            ("事件日", getattr(ml, "event_date", "") or "—"),
            ("Run ID", getattr(ml, "run_id", "") or "—"),
            ("目標", getattr(ml, "target_metric", "") or "基準超額報酬"),
            ("模型版本", ml.model_version or "—"),
            ("Dataset 版本", ml.dataset_version or "—"),
            ("推論時間", ml.inference_at or "—"),
            ("模型 manifest SHA-256", getattr(ml, "model_manifest_sha256", "") or "—"),
            ("模型 bundle SHA-256", getattr(ml, "model_bundle_sha256", "") or "—"),
            ("來源 snapshot SHA-256", getattr(ml, "source_snapshot_hash", "") or "—"),
            ("研究股票範圍", "、".join(getattr(ml, "scope_symbols", ()) or ()) or "—"),
        ]
        self._add_table(
            audit_layout,
            ("項目", "內容"),
            ml_rows,
            360,
            object_name="stockResearchMLIdentityTable",
            compact_columns=True,
            max_visible_rows=None,
        )
        predictions = getattr(ml, "predicted_benchmark_excess_return_bp", {}) or {}
        prediction_rows = [
            (str(horizon), f"{value:+d} bp" if value > 0 else f"{value} bp")
            for horizon, value in sorted(predictions.items(), key=lambda item: str(item[0]))
            if type(value) is int
        ]
        if prediction_rows:
            prediction_group = QGroupBox("研究估算：成本後基準超額報酬")
            prediction_layout = QVBoxLayout(prediction_group)
            prediction_table = self._add_table(
                prediction_layout,
                ("Horizon／Expert", "估算值"),
                prediction_rows,
                140,
                object_name="stockResearchMLBenchmarkExcessTable",
                compact_columns=True,
                numeric_columns=(1,),
                max_visible_rows=None,
            )
            prediction_table.setFixedHeight(
                max(64, prediction_table.horizontalHeader().sizeHint().height()
                    + min(3, len(prediction_rows)) * 28 + 8)
            )
            audit_layout.addWidget(prediction_group)
        h5_rows = (
            ("H5 狀態", getattr(ml, "h5_status", "unknown") or "unknown"),
            ("H5 Horizon", str(getattr(ml, "h5_horizon", "") or "—")),
            ("H5 結束日", getattr(ml, "h5_horizon_end_date", "") or "—"),
            ("股票總報酬", _bp_text(getattr(ml, "h5_gross_stock_return_bp", None))),
            ("基準總報酬", _bp_text(getattr(ml, "h5_gross_benchmark_return_bp", None))),
            ("基準超額（扣標準 80bp）", _bp_text(getattr(ml, "h5_benchmark_excess_after_standard_80bp_cost", None))),
            ("股票報酬（扣此 lane 成本）", _bp_text(getattr(ml, "h5_after_lane_cost_stock_return_bp", None))),
        )
        h5_group = QGroupBox("H5 成熟度與實際觀測")
        h5_layout = QVBoxLayout(h5_group)
        self._add_table(
            h5_layout,
            ("項目", "內容"),
            h5_rows,
            240,
            object_name="stockResearchMLH5Table",
            compact_columns=True,
            max_visible_rows=None,
        )
        ml_layout.addWidget(self._wrapped_label(_report_pending_text(report)))
        if ml.h5_status == "mature":
            ml_layout.addWidget(h5_group)
        else:
            audit_layout.addWidget(h5_group)
        if ml.qualification:
            audit_layout.addWidget(self._wrapped_label("資格狀態：" + "；".join(ml.qualification)))
        if ml.explanations:
            audit_layout.addWidget(self._wrapped_label("可解釋輸出：" + _join_or_missing(ml.explanations, "未提供")))
        if ml.status in {"unavailable", "missing"}:
            missing_output_text = (
                "另一份個股 ML 報告（與上方 H20 毛報酬分開）沒有合格輸出；"
                "不補造估計或機率。請依上方保存 H20 區的來源狀態判讀。"
                if is_personal_h20_context
                else "目前沒有合格的個股 ML 研究輸出；不補造估計或機率。"
            )
            ml_layout.addWidget(self._missing_panel(missing_output_text))
        if ml.limitations:
            prefix = "ML 品質降級：" if ml.status == "degraded" else "ML 限制："
            ml_layout.addWidget(self._wrapped_label(prefix + "；".join(
                "H5 實際結果尚未成熟；不顯示實際報酬或成功結果，研究估計仍可查看。"
                if x == "H5 標籤尚未成熟；不顯示報酬或成功結果。"
                else research_limitation_text(x) for x in ml.limitations[:2]
            )))
            audit_layout.addWidget(self._wrapped_label("ML 原始限制：" + "；".join(ml.limitations)))
        elif ml.status == "degraded":
            ml_layout.addWidget(self._wrapped_label("ML 品質降級：原因未提供。"))
        rec = report.advice.recommendation
        advice_text = (
            f"原保存 Advice（決策 {rec.decision_date or '未提供'}｜資料 {rec.data_as_of_date or '未提供'}）："
            f"{_advice_action_label(rec.advice_action.value)}；不當作另一日期的當期建議。"
            if rec is not None else "保存 Advice 尚未選定或未提供；可選此股原始來源，當下 ML 仍是獨立研究。"
        )
        then_layout.insertWidget(0, self._wrapped_label(advice_text))
        ml_layout.addWidget(audit_toggle)
        ml_layout.addWidget(audit_group)
        current_layout.addWidget(ml_group)

        saved_analysis = report.advice.saved_analysis
        saved_date = (
            rec.decision_date if rec is not None
            else saved_analysis.decision_date
            if saved_analysis is not None and saved_analysis.result_id and saved_analysis.decision_date
            else "未選定"
        )
        history_group = QGroupBox(f"歷史保存決策回顧（所選決策日：{saved_date or '未提供'}）")
        history_group.setObjectName("stockResearchHistoryGroup")
        history_layout = QVBoxLayout(history_group)
        history_layout.addWidget(self._wrapped_label(
            f"{len(report.events)} 筆歷史保存事件；不代表目前持倉或本次研究結論。"
            + (f" 最近事件日 {report.events[0].event_date or '未提供'}。" if report.events else "")
        ))
        history_audit = QGroupBox("歷史資料稽核：原始事件與後續結果")
        history_audit.setObjectName("stockResearchHistoryAudit")
        history_audit_layout = QVBoxLayout(history_audit)
        self._add_event_table(history_audit_layout, report.events)
        history_audit.setVisible(False)
        history_toggle = QPushButton("展開歷史資料稽核")
        history_toggle.setCheckable(True)
        history_toggle.toggled.connect(history_audit.setVisible)
        history_layout.addWidget(history_toggle)
        history_layout.addWidget(history_audit)
        verified_layout.addWidget(history_group)
        layout.addWidget(self._wrapped_label("研究報告不觸發自動下單；持倉修改仍沿既有確認與記錄流程。"))
        layout.addStretch()

    def _use_current_stock_research_mode(self) -> None:
        report = self._loaded_report
        context = self.context
        if report is None or report.stock_code != self._active_code:
            self._set_status("目前報告尚未就緒，無法切換現況研究範圍。", "warning")
            return
        if context is None or context.stock_code != report.stock_code:
            context = ResearchStockContextDTO(
                stock_code=report.stock_code,
                stock_name=report.stock_name,
                source_workspace="",
            )
        elif (
            context.result_id
            and context.ml_scope_mode != "current_stock_research"
            and (
                self._saved_decision_context is None
                or (
                    self._saved_decision_context.stock_code == context.stock_code
                    and self._saved_decision_context.result_id == context.result_id
                )
            )
        ):
            self._saved_decision_context = replace(
                context,
                ml_scope_mode="selected_saved_decision",
            )
        self.set_context(
            replace(
                context,
                ml_scope_mode="current_stock_research",
            )
        )

    def _use_selected_saved_decision_mode(self) -> None:
        report = self._loaded_report
        context = self._saved_decision_context
        if (
            report is None
            or context is None
            or context.stock_code != report.stock_code
            or not context.result_id
        ):
            self._set_status("目前沒有此股可返回的精確保存來源。", "warning")
            return
        self.set_context(replace(context, ml_scope_mode="selected_saved_decision"))

    def _use_saved_source(self) -> None:
        report = self._loaded_report
        if report is None or report.stock_code != self._active_code:
            return
        selected_id = self.saved_source_combo.currentData()
        option = next((item for item in self._resolve_saved_source_options(report) if item.result_id == selected_id), None)
        if option is None:
            self._set_status("請先明確選取保存來源。", "warning")
            return
        selected_context = ResearchStockContextDTO(stock_code=report.stock_code, stock_name=report.stock_name,
            result_id=option.result_id, source_id=option.result_id, decision_date=option.decision_date,
            data_date=option.data_date, source_kind="recommendation", source_label=option.label,
            source_workspace="recommendation", ml_scope_mode="selected_saved_decision")
        self._saved_decision_context = selected_context
        self.set_context(selected_context)

    def _render_advice_content(
        self,
        layout: QVBoxLayout,
        advice: StockAdviceSnapshotDTO,
        position: StockPositionSnapshotDTO | None = None,
    ) -> None:
        # StockPositionSnapshotDTO has no stock_code; its read model is rendered
        # in the holding tab, rather than passed to the position domain adapter.
        presentation = (
            self.presentation_service.from_report_parts(advice, position)
            if advice.recommendation is not None else None
        )
        if presentation is not None and advice.recommendation is not None:
            layout.addWidget(
                self._wrapped_label(
                    "共用呈現契約（唯讀）\n" + format_decision_presentation(presentation)
                )
            )
        if advice.recommendation is None:
            if advice.saved_analysis is not None:
                saved = advice.saved_analysis
                layout.addWidget(self._wrapped_label(
                    f"保存分析狀態：{saved.status}\n{saved.message or '沒有可顯示的保存分析。'}"
                ))
            layout.addWidget(self._missing_panel(_join_or_missing(advice.limitations, "目前沒有適用 Advice。")))
            return
        rec = advice.recommendation
        action = _advice_action_label(rec.advice_action.value)
        text = (
            f"適用狀態：{action}\n"
            f"分類：{rec.classification.value}\n"
            f"資料品質：{rec.data_quality or '—'}\n"
            f"決策日：{rec.decision_date or '—'}｜資料日：{rec.data_as_of_date or '—'}\n"
            f"適用期間：{rec.holding_horizon or '未提供'}｜檢視頻率：{rec.review_cadence or '未提供'}"
        )
        layout.addWidget(self._wrapped_label(text))
        for title, values in (
            ("觸發條件／進場論點", (rec.entry_thesis,) if rec.entry_thesis else ()),
            ("支持理由", rec.why_reasons),
            (
                "反對證據／政策限制",
                tuple(decision_reason_label(value) for value in rec.why_not_reasons),
            ),
            ("失效條件", rec.invalidation_conditions),
            ("主要風險", tuple(decision_reason_label(value) for value in rec.risk_reasons)),
            (
                "警告／拒絕理由",
                tuple(
                    decision_reason_label(value)
                    for value in (*rec.warnings, *rec.refusal_reasons)
                ),
            ),
        ):
            if values:
                layout.addWidget(self._wrapped_label(f"{title}：" + "；".join(values)))
        if rec.source_trace:
            layout.addWidget(self._wrapped_label("來源追溯：" + "；".join(rec.source_trace)))
        if advice.rule_reasons:
            layout.addWidget(self._wrapped_label("Rule reasons：" + "；".join(advice.rule_reasons)))
        if advice.ml_reasons:
            layout.addWidget(self._wrapped_label("ML reasons（分開呈現）：" + "；".join(advice.ml_reasons)))
        layout.addWidget(self._wrapped_label(
            f"Rule／ML 關係：{advice.agreement}\n"
            "此 Advice 不代表機率、目標價、勝率或自動交易指令。"
        ))
        if advice.portfolio is not None:
            portfolio = advice.portfolio
            layout.addWidget(self._wrapped_label(
                "持倉風控限制：已有既有 Portfolio Advice snapshot；"
                f"目前權重 {_bp_text(portfolio.current_weight_bp)}、"
                f"可執行權重 {_bp_text(portfolio.executable_weight_bp)}，詳見持倉分頁。"
            ))
        elif position is None or not position.is_holding:
            layout.addWidget(self._wrapped_label(
                "持倉風控限制：目前沒有持有中的持倉 row，未套用持倉限制。"
            ))
        else:
            layout.addWidget(self._wrapped_label(
                "持倉風控限制：已有持倉，但本次沒有既有 Portfolio Advice snapshot；"
                "請依持倉健康狀態／退出分析既有唯讀契約判讀，不由報告 UI 推導。"
            ))

    def _section_heading(
        self,
        title: str,
        report: StockResearchReportDTO,
        section_id: str,
    ) -> QWidget:
        frame = QFrame()
        frame.setObjectName("stockSectionHeading")
        frame.setStyleSheet(
            f"QFrame#stockSectionHeading {{ background: {MIDNIGHT_ANALYST.surface_2}; border: 1px solid {MIDNIGHT_ANALYST.border}; "
            f"border-radius: {MIDNIGHT_ANALYST.radius_panel}px; }}"
        )
        layout = QHBoxLayout(frame)
        layout.setContentsMargins(10, 7, 10, 7)
        label = QLabel(title)
        label.setStyleSheet(f"color: {MIDNIGHT_ANALYST.text_primary}; font-weight: 700;")
        layout.addWidget(label)
        section = next((item for item in report.sections if item.section_id == section_id), None)
        status = section.status if section is not None else "missing"
        badge = StatusBadge(_quality_label(status), _quality_tone(status))
        badge.setAccessibleDescription(
            f"{title}狀態：{_quality_label(status)}；資料日：{section.data_as_of if section else '—'}；"
            f"資料可得時間：{section.available_at if section else '—'}"
        )
        layout.addStretch()
        layout.addWidget(badge)
        data_as_of = section.data_as_of if section and section.data_as_of else "—"
        available_at = section.available_at if section and section.available_at else "—"
        date_label = QLabel(f"資料日：{data_as_of}\n可得時間：{available_at}")
        date_label.setWordWrap(True)
        date_label.setMinimumWidth(date_label.fontMetrics().horizontalAdvance("資料日：2026-12-31") + 12)
        date_label.setToolTip(
            f"資料日：{data_as_of}\n資料可得時間：{available_at}"
        )
        date_label.setAccessibleName(f"{title}資料日期與可得時間")
        date_label.setStyleSheet(f"color: {MIDNIGHT_ANALYST.text_secondary};")
        layout.addWidget(date_label)
        return frame

    def _reset_page(self, page_id: str) -> QVBoxLayout:
        layout = self._page_layouts[page_id]
        self._remove_all_content(layout)
        return layout

    @staticmethod
    def _remove_all_content(layout: QLayout) -> None:
        while layout.count():
            item = layout.takeAt(0)
            if item is None:
                continue
            sub_layout = item.layout()
            widget = item.widget()
            del item
            if sub_layout is not None:
                StockResearchReportView._remove_all_content(sub_layout)
                sub_layout.setParent(None)
                sub_layout.deleteLater()
            elif widget is not None:
                widget.hide()
                widget.deleteLater()

    def _add_table(
        self,
        layout: QVBoxLayout,
        columns: Sequence[str],
        rows: Sequence[Sequence[str]],
        maximum_height: int,
        *,
        tooltips: Sequence[Sequence[str]] | None = None,
        object_name: str = "",
        compact_columns: bool = False,
        numeric_columns: Sequence[int] = (),
        max_visible_rows: int | None = 15,
        balanced_columns: bool = False,
        foregrounds: Sequence[Sequence[str | None]] | None = None,
    ) -> QTableView:
        table = QTableView()
        apply_financial_table_style(table)
        table.setModel(
            StockReportTableModel(
                columns,
                rows,
                table,
                tooltips=tooltips,
                numeric_columns=numeric_columns,
                foregrounds=foregrounds,
            )
        )
        if object_name:
            table.setObjectName(object_name)
        table.setWordWrap(False)
        preferred_visible_rows = (
            len(rows) if max_visible_rows is None else min(len(rows), max_visible_rows)
        )
        header_height = max(30, table.horizontalHeader().sizeHint().height())
        row_height = max(28, table.verticalHeader().defaultSectionSize())
        horizontal_scroll_height = (
            table.horizontalScrollBar().sizeHint().height() if not compact_columns else 0
        )
        preferred_height = max(
            72,
            header_height
            + max(5, preferred_visible_rows) * row_height
            + 2 * table.frameWidth()
            + horizontal_scroll_height
            + 4,
        )
        # 舊參數保留作為預設展示高度提示；它不再限制可見列或縮放高度。
        table.setMinimumHeight(min(maximum_height, preferred_height))
        table.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
        table.setSelectionBehavior(QAbstractItemView.SelectRows)
        table.setSelectionMode(QAbstractItemView.SingleSelection)
        table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        table.setFocusPolicy(Qt.StrongFocus)
        table.setTabKeyNavigation(True)
        table.verticalHeader().setDefaultSectionSize(28)
        table.verticalHeader().setVisible(False)
        if numeric_columns:
            num_delegate = NumericTableDelegate(parent=table)
            for col in numeric_columns:
                table.setItemDelegateForColumn(col, num_delegate)
        table.verticalHeader().setMinimumSectionSize(28)
        table.setAccessibleDescription("可使用鍵盤方向鍵選取；完整欄位文字可由 tooltip 讀取。")
        if not compact_columns and not balanced_columns:
            # 以表頭與前 32 列字型寬度估算初始欄寬，避免全表 resizeColumnsToContents 觸發數萬次 model.data()
            header = table.horizontalHeader()
            header.setStretchLastSection(False)
            fm = table.fontMetrics()
            sample_rows = rows[:32]
            for col_idx, col_name in enumerate(columns):
                max_px = fm.horizontalAdvance(str(col_name)) + 26
                for r in sample_rows:
                    if col_idx < len(r):
                        cell_px = fm.horizontalAdvance(str(r[col_idx])[:60]) + 22
                        if cell_px > max_px:
                            max_px = cell_px
                header.setSectionResizeMode(col_idx, QHeaderView.Interactive)
                header.resizeSection(col_idx, max(68, min(max_px, 340)))
        if compact_columns:
            header = table.horizontalHeader()
            for column in range(len(columns)):
                header.setSectionResizeMode(column, QHeaderView.Stretch)
            table.setHorizontalScrollBarPolicy(Qt.ScrollBarAsNeeded)
        elif balanced_columns:
            header = table.horizontalHeader()
            header.setStretchLastSection(False)
            header.setMinimumSectionSize(105)
            for column in range(len(columns)):
                header.setSectionResizeMode(column, QHeaderView.Stretch)
            if columns:
                header.setSectionResizeMode(0, QHeaderView.Interactive)
                header.resizeSection(0, 165)
            table.setHorizontalScrollBarPolicy(Qt.ScrollBarAsNeeded)
        ensure_visible_rows(table, 5)
        layout.addWidget(table)
        return table

    def _add_presentation_table(
        self,
        layout: QVBoxLayout,
        columns: Sequence[str],
        presentation: ResearchTablePresentation,
        maximum_height: int,
        *,
        object_name: str = "",
        compact_columns: bool = True,
        numeric_columns: Sequence[int] = (),
        max_visible_rows: int | None = 15,
        balanced_columns: bool = False,
    ) -> QTableView:
        return self._add_table(
            layout,
            columns,
            presentation.rows,
            maximum_height,
            tooltips=presentation.tooltips,
            object_name=object_name,
            compact_columns=compact_columns,
            numeric_columns=numeric_columns,
            max_visible_rows=max_visible_rows,
            balanced_columns=balanced_columns,
        )

    def _add_event_table(
        self,
        layout: QVBoxLayout,
        events: Sequence[StockEvidenceEventDTO],
    ) -> None:
        if not events:
            layout.addWidget(self._missing_panel("目前沒有可追溯的 Evidence event 或後續 outcome。"))
            return
        presentation = build_stock_research_event_table(events)
        layout.addWidget(
            self._wrapped_label(
                "表格先列日期、事件、品質與摘要；選取一列查看來源、原因、風險與後續結果。"
            )
        )
        table = self._add_presentation_table(
            layout,
            ("日期", "事件", "品質", "摘要"),
            presentation,
            420,
            object_name="stockResearchEvidenceEvents",
        )
        details_label = self._wrapped_label("選取事件查看詳細說明。")
        details_label.setObjectName("stockResearchEvidenceEventDetails")
        details_label.setProperty("role", "muted")
        layout.addWidget(details_label)
        if presentation.details:
            details_label.setText(presentation.details[0])
            selection_model = table.selectionModel()
            if selection_model is not None:
                selection_model.currentChanged.connect(
                    lambda current, _previous, label=details_label, data=presentation.details:
                    label.setText(data[current.row()] if 0 <= current.row() < len(data) else "選取事件查看詳細說明。")
                )
            table.selectRow(0)

    def _label_panel(self, title: str, text: str, object_name: str) -> QWidget:
        group = QGroupBox(title)
        group_layout = QVBoxLayout(group)
        label = self._wrapped_label(text)
        label.setObjectName(object_name)
        group_layout.addWidget(label)
        return group

    def _missing_panel(self, text: str) -> QWidget:
        label = self._wrapped_label(f"資料不足：{text}")
        label.setStyleSheet(
            f"color: {MIDNIGHT_ANALYST.warning}; background: {MIDNIGHT_ANALYST.surface_2}; "
            f"border: 1px solid {MIDNIGHT_ANALYST.border}; padding: 8px;"
        )
        label.setAccessibleDescription("資料不足；此狀態不等於看多或看空。" + text)
        return label

    @staticmethod
    def _wrapped_label(text: str) -> QLabel:
        label = QLabel(text)
        label.setWordWrap(True)
        label.setTextInteractionFlags(Qt.TextSelectableByMouse | Qt.TextSelectableByKeyboard)
        label.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Minimum)
        return label

    def _find_widget(self, object_name: str) -> QLabel:
        widget = self.findChild(QLabel, object_name)
        if widget is None:
            raise RuntimeError(f"missing report widget: {object_name}")
        return widget

    def _return_to_source(self) -> None:
        self.returnRequested.emit()
        parent = self.parentWidget()
        if isinstance(parent, QDialog):
            parent.close()


class StockResearchReportDialog(QDialog):
    """非模態單股報告視窗；關閉前會合作式取消背景讀取。"""

    def __init__(
        self,
        service: StockResearchReportReadService,
        context: ResearchStockContextDTO,
        *,
        stock_codes: Sequence[str] = (),
        journey_service: DecisionOutcomeJourneyService | None = None,
        continuity_controller: DecisionContinuityController | None = None,
        current_research_notice: str | None = None,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.setAttribute(Qt.WA_DeleteOnClose, True)
        self.setModal(False)
        self._title_prefix = (
            "目前個股行情與資料（獨立研究）"
            if current_research_notice is not None
            else "個股研究報告"
        )
        self.setWindowTitle(f"{self._title_prefix}｜{context.stock_code}")
        self.setMinimumSize(360, 280)
        self.resize(1120, 760)
        layout = QVBoxLayout(self)
        if current_research_notice is not None:
            notice = QLabel(current_research_notice, self)
            notice.setObjectName("stockResearchIndependentCurrentNotice")
            notice.setWordWrap(True)
            notice.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
            layout.addWidget(notice)
        self.dialog_tabs = QTabWidget()
        self.dialog_tabs.setObjectName("stockResearchDialogTabs")
        self.dialog_tabs.setDocumentMode(True)
        self.report_view = StockResearchReportView(
            service,
            context,
            stock_codes=stock_codes,
            parent=self,
        )
        self.report_view.activeStockChanged.connect(self._on_report_stock_changed)
        if current_research_notice is not None:
            self.report_view.return_button.setText("關閉並返回原 H20 報告")
            self.report_view.return_button.setAccessibleName("關閉並返回原 H20 報告")
            self.report_view.return_button.setToolTip(
                "關閉這份目前行情的獨立研究；原保存 H20 報告與來源保持不變。"
            )
        self.report_view.activeContextChanged.connect(self._on_report_context_changed)
        self.dialog_tabs.addTab(self.report_view, "個股研究報告")
        self.journey_view: DecisionOutcomeJourneyWidget | None = None
        if journey_service is not None:
            self.journey_view = DecisionOutcomeJourneyWidget(
                journey_service,
                context,
                continuity_controller=continuity_controller,
                parent=self,
            )
            self.dialog_tabs.addTab(self.journey_view, "決策 → 結果")
        layout.addWidget(self.dialog_tabs)
        self._close_requested = False
        self.report_view.readyToClose.connect(self._maybe_accept_after_close)
        self.report_view.returnRequested.connect(self._begin_close)
        if self.journey_view is not None:
            self.journey_view.readyToClose.connect(self._maybe_accept_after_close)

    def set_context(
        self,
        context: ResearchStockContextDTO,
        *,
        stock_codes: Sequence[str] | None = None,
    ) -> None:
        self.setWindowTitle(f"{self._title_prefix}｜{context.stock_code}")
        if stock_codes is not None:
            self.report_view.set_stock_codes(stock_codes)
        self.report_view.set_context(context)

    def _on_report_stock_changed(self, stock_code: str) -> None:
        """同步報告頁內搜尋／上一檔切換後的外層視窗標題。"""

        code = str(stock_code).strip()
        if code:
            self.setWindowTitle(f"{self._title_prefix}｜{code}")

    def _on_report_context_changed(
        self,
        context: ResearchStockContextDTO | None,
    ) -> None:
        """讓 Journey 重新以 exact result_id + stock_code 驗證候選。"""

        if self.journey_view is not None:
            self.journey_view.set_context(context)

    def closeEvent(self, event: Any) -> None:  # noqa: N802 - Qt override
        self._close_requested = True
        report_ready = self.report_view.request_close()
        journey_ready = (
            True
            if self.journey_view is None
            else self.journey_view.request_close()
        )
        if not report_ready or not journey_ready:
            event.ignore()
            return
        super().closeEvent(event)

    def _begin_close(self) -> None:
        self._close_requested = True
        self.close()

    def _maybe_accept_after_close(self) -> None:
        if self._close_requested and not self.is_busy():
            self.accept()

    def is_busy(self) -> bool:
        return self.report_view.is_busy() or bool(
            self.journey_view is not None and self.journey_view.is_busy()
        )


def _quality_label(value: str, *, dimension: str = "data") -> str:
    labels = {
        "available": "可用",
        "observed": "已觀測",
        "partial": "部分可用",
        "stale": "過期",
        "fresh": "新鮮",
        "not_applicable": "不適用（該市場無此股估值列）",
        "error": "讀取失敗",
        "estimated": "估計",
        "info": "讀取中",
        "warning": "注意",
    }
    raw = getattr(value, "value", value)
    token = str(raw if raw is not None else "unknown").strip() or "unknown"
    shared_label = status_label(value, dimension=dimension)
    if shared_label != token:
        return shared_label
    local_label = labels.get(token.lower())
    return local_label if local_label is not None else shared_label


def _daily_status_text(value: object) -> str:
    """日常卡片只顯示現有詞彙；未知原碼留在可展開提示。"""
    label = status_label(value)
    raw = getattr(value, "value", value)
    token = str(raw if raw is not None else "unknown").strip() or "unknown"
    return label if label != token else "狀態待確認"


def _source_frequency_text(
    sources: Sequence[StockReportSourceDTO], source_ids: Sequence[str],
) -> str:
    """只在來源身份與頻率唯一時顯示頻率；缺資料不推測更新週期。"""
    requested_ids = {str(source_id).strip() for source_id in source_ids if str(source_id).strip()}
    matched = tuple(source for source in sources if source.source_id in requested_ids)
    frequencies = {source.frequency.strip() for source in matched if source.frequency.strip()}
    if len(requested_ids) > 1 or len(frequencies) > 1:
        return "待核對"
    if not frequencies:
        return "未知"
    raw = next(iter(frequencies))
    normalized = raw.casefold().replace("_", "-").replace(" ", "-")
    labels = {
        "daily": "每日",
        "day": "每日",
        "weekly": "每週",
        "week": "每週",
        "monthly": "每月",
        "month": "每月",
        "quarterly": "每季",
        "quarter": "每季",
        "yearly": "每年",
        "annual": "每年",
        "year": "每年",
    }
    return labels.get(normalized, raw)


def _summary_metric_payload(
    metrics: Sequence[StockMetricDTO], missing_text: str, *, include_all: bool = False,
) -> tuple[str, str, str, str]:
    """同一面向只並列同來源同資料日原值；身份有歧義時不挑一列代表。"""
    if not metrics:
        return missing_text, "資料日未知", "缺件", ""
    identities = {(item.source_id, item.data_as_of, item.unit) for item in metrics}
    details = "\n".join(
        f"{item.label}｜來源 {item.source_id or '未知'}｜資料日 {item.data_as_of or '未知'}｜"
        f"單位 {item.unit or '未知'}｜可得時間 {item.available_at or '未知'}｜"
        f"{status_detail(item.quality)}"
        for item in metrics
    )
    if len(identities) != 1 or any(not source or not day or not unit for source, day, unit in identities):
        return "來源、日期或單位不一致；摘要保留未知", "來源／資料日／單位待核對", "待核對", details
    _source, day, _unit = next(iter(identities))
    observed = tuple(item for item in metrics if item.value is not None)
    if not observed:
        return "沒有可用原值", f"資料日 {day}", _daily_status_text(metrics[0].quality), details
    shown = tuple(f"{item.label}：{_metric_text(item)}" for item in (observed if include_all else observed[:2]))
    if len(observed) > 2 and not include_all:
        shown += (f"另有 {len(observed) - 2} 項原值，請看章節",)
    states = {_daily_status_text(item.quality) for item in observed}
    state = next(iter(states)) if len(states) == 1 else "狀態不同"
    return "\n".join(shown), f"資料日 {day}", state, details


def _flow_facet_summary_metrics(
    title: str, metrics: Sequence[StockMetricDTO],
) -> tuple[StockMetricDTO, ...]:
    """選取總覽與籌碼面向摘要共用的原始欄位。"""
    preferred_keys = {
        "法人": ("foreign_investor_net", "investment_trust_net", "dealer_net"),
        "信用": ("margin_balance", "short_balance"),
        "集保": (
            "large_holder_ratio_bp", "retail_holder_ratio_bp", "dispersion_index_bp",
        ),
    }.get(title)
    if preferred_keys is None:
        return tuple(metrics)
    selected = tuple(item for item in metrics if item.key in preferred_keys)
    if selected:
        return selected
    if title == "集保":
        return tuple(item for item in metrics if item.key == "shareholding_tiers")
    return ()


def _latest_monthly_revenue_observation(
    fundamentals: Sequence[StockFundamentalObservationDTO],
) -> tuple[StockFundamentalObservationDTO | None, bool]:
    """只取單一、已核期間基礎組別中 YYYY-MM 最大的原觀測。"""
    monthly_rows = tuple(
        item for item in fundamentals
        if item.kind == "monthly_revenue" and item.metric_name != "revenue_yoy_comparator"
    )
    if not monthly_rows:
        return None, False
    candidates = tuple(
        item for item in monthly_rows
        if item.metric_name.strip()
        and item.source_id.strip()
        and item.source_version.strip()
        and item.market.strip()
        and item.unit.strip()
        and item.basis_verified is True
        and item.period_basis.strip()
        and len(item.period) == 7
        and item.period[4] == "-"
        and item.period[:4].isdigit()
        and item.period[5:].isdigit()
        and 1 <= int(item.period[5:]) <= 12
    )
    if not candidates:
        return None, True
    groups: dict[tuple[str, str, str, str, str], list[StockFundamentalObservationDTO]] = {}
    for item in candidates:
        identity = (
            item.metric_name, item.source_id,
            item.market, item.unit, item.period_basis,
        )
        groups.setdefault(identity, []).append(item)
    if not groups:
        return None, False
    if len(groups) != 1:
        return None, True
    rows = next(iter(groups.values()))
    latest_period = max(item.period for item in rows)
    latest_rows = tuple(item for item in rows if item.period == latest_period)
    latest_values = {
        (item.value, item.value_text, item.as_of_date, item.announced_date, item.available_at,
         item.source_snapshot_hash, item.quality)
        for item in latest_rows
    }
    if len(latest_values) != 1:
        return None, True
    return latest_rows[0], False


def _summary_question_prefix(key: str) -> str:
    return {
        "evidence": "主要證據／資料日：",
        "change": "較前變化：",
        "risk": "主要風險／反證：",
        "sufficiency": "資料是否足夠：",
    }.get(key, "")


def _summary_question_missing_text(key: str) -> str:
    return {
        "evidence": "目前沒有可核對的證據列。",
        "change": "目前沒有足夠原值比較前後變化。",
        "risk": "目前沒有可呈現的風險列；不代表風險不存在。",
        "sufficiency": "完整度與限制請查看資料稽核。",
    }.get(key, "尚未提供可核對內容。")


def _short_summary_question(value: str) -> str:
    text = str(value).strip()
    if not text:
        return "尚未提供可核對內容。"
    limit = 56
    if len(text) <= limit:
        return text
    min_cut = int(limit * 0.55)
    search_window = text[: limit + 1]
    # 優先於語句邊界標點／空白處截斷，避免從詞彙中段生硬切開
    cut_index = max((search_window.rfind(sep) for sep in ("。", "；", ";", "、", "，", ",", " ")), default=-1)
    if cut_index >= min_cut:
        trimmed = text[:cut_index].rstrip("。；;、，, ")
        if trimmed:
            return trimmed + "…（展開可讀全文）"
    return text[:limit].rstrip("。；;、，, ") + "…（展開可讀全文）"


def _quality_detail(value: object, *, dimension: str = "data") -> str:
    label = _quality_label(value, dimension=dimension)
    shared_label = status_label(value, dimension=dimension)
    if label == shared_label:
        return status_detail(value, dimension=dimension)
    raw = getattr(value, "value", value)
    raw_text = str(raw if raw is not None else "unknown").strip() or "unknown"
    return f"{label}（原始狀態：{raw_text}）"


def _market_status_label(value: object, local_labels: dict[str, str]) -> str:
    raw = getattr(value, "value", value)
    token = str(raw if raw is not None else "unknown").strip() or "unknown"
    local_label = local_labels.get(token.lower())
    if local_label is not None:
        return local_label
    dimension = (
        "event"
        if token.lower()
        in {"waiting_for_time", "not_due", "market_closed", "skipped_market_closed", "skipped_non_trading_day"}
        else "data"
    )
    shared_label = status_label(value, dimension=dimension)
    return shared_label if shared_label != token else f"未知狀態（{token}）"


def _quality_tone(value: str) -> str:
    token = str(value).lower()
    if token in {"available", "observed", "fresh"}:
        return "observed"
    if token in {"partial", "stale", "degraded", "estimated", "warning"}:
        return "warning"
    if token in {"missing", "error", "failed", "unavailable"}:
        return "missing"
    return "info"


def _summary_facet_quality_tone(
    metrics: Sequence[StockMetricDTO], required_keys: Sequence[str],
) -> str:
    """Highlight partial/degraded summary evidence without changing its values."""
    if not metrics:
        return "missing"
    available = tuple(item for item in metrics if item.value is not None)
    if not available:
        return "missing"
    missing_required = any(
        not any(item.key == key and item.value is not None for item in metrics)
        for key in required_keys
    )
    tones = {_quality_tone(item.quality) for item in available}
    if missing_required or len(available) < len(metrics) or tones & {"warning", "missing"}:
        return "warning"
    return "info" if "info" in tones else "observed"


def _decimal_text(value: Decimal | None) -> str:
    if value is None:
        return "—"
    return f"{value:,.2f}"


def _position_read_status(value: str, *, raw_value: str = "") -> str:
    token = str(value or "").strip()
    if not token:
        return "未提供"
    if any("\u4e00" <= character <= "\u9fff" for character in token):
        raw = str(raw_value or "").strip()
        return f"{token}（{raw}）" if raw and raw.lower() not in token.lower() else token
    labels = {
        "healthy": "健康",
        "available": "可用",
        "watch": "待檢視",
        "reduce_candidate": "減碼候選（研究狀態）",
        "exit_candidate": "退出候選（研究狀態）",
        "closed": "已結束",
        "unknown": "未知",
        "unavailable": "不可用",
        "missing": "缺少資料",
        "partial": "部分資料",
        "error": "讀取錯誤",
    }
    label = labels.get(token.lower())
    if label is None:
        return f"未知狀態（{token}）"
    return f"{label}（{token}）"


def _integer_text(value: int | None) -> str:
    return "—" if value is None else f"{value:,}"


def _chart_decimal_text(value: Decimal | None) -> str:
    return _decimal_text(value) if value is not None else "未知"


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


def _chart_price_display_text(value: Decimal | None) -> str:
    """價格表用兩位小數快速掃讀；資料列提示仍保留完整 Decimal 原值。"""

    return _chart_moving_average_text(value)


def _chart_grid_tick_values(
    low: Decimal, high: Decimal
) -> tuple[tuple[Decimal, Decimal], ...]:
    """Return bottom-up positions with matching low-to-high price values."""
    span = high - low
    return tuple(
        (ratio, low + span * ratio)
        for ratio in (Decimal(tick) / Decimal(4) for tick in range(1, 4))
    )


def _technical_metric_text(metric: StockMetricDTO) -> str:
    if metric.key.upper() not in {"MA20", "MA60"} or metric.value is None:
        return _metric_text(metric)
    number = _chart_moving_average_text(metric.value)
    value = number + (f" {metric.unit}" if metric.unit else "")
    note = str(metric.value_text or "").strip()
    return f"{value}（{note}）" if note else value


def _chart_integer_text(value: int | None) -> str:
    return _integer_text(value) if value is not None else "—（未提供）"


def _volume_scale_text(max_volume: int) -> str:
    if max_volume > 0:
        return f"成交量刻度（股）：0 至 {_chart_integer_text(max_volume)}"
    return "成交量刻度（股）：0（期間內無正成交量）"


def _price_point_source_tooltip(point: StockPricePointDTO) -> str:
    return "\n".join(
        (
            f"來源：{point.source_id or '未知'}",
            f"可得時間：{point.available_at or '未知（來源未提供）'}",
            f"資料列 SHA-256：{point.source_snapshot_hash or '未知'}",
            f"OHLC 完整度：{_ohlc_point_completeness_text(point)}",
            f"資料列品質：{point.quality or '未知'}（與 OHLC 欄位完整度分開判讀）",
        )
    )


_STOCK_CHART_SOURCE_CONTEXT_FIELDS = (
    "decision_date",
    "data_date",
    "result_id",
    "identity_status",
    "source_snapshot_id",
    "source_snapshot_hash",
    "profile_id",
    "profile_version",
    "source_id",
    "source_version",
    "mapping_source_id",
    "mapping_version",
    "mapping_observed_date",
    "source_kind",
    "source_workspace",
    "ml_scope_mode",
    "daily_snapshot_root",
    "daily_snapshot_cohort_id",
    "daily_snapshot_condition_keys",
    "daily_snapshot_combine_mode",
)


def _stock_chart_expected_source_context(
    context: ResearchStockContextDTO | None,
) -> dict[str, str] | None:
    if context is None:
        return None
    expected = {
        field: value
        for field in _STOCK_CHART_SOURCE_CONTEXT_FIELDS
        if (value := str(getattr(context, field, "") or "").strip())
    }
    return expected or None


def _stock_chart_requested_cutoff(
    context: ResearchStockContextDTO | None,
) -> str | None:
    if context is None:
        return None
    current_scope = (
        context.ml_scope_mode == "current_stock_research"
        and context.source_kind != "daily_market_research_snapshot"
    )
    if current_scope:
        return None
    return str(context.decision_date or "").strip() or None


def _current_h20_observation_allows(
    evidence: object,
    report: StockResearchReportDTO,
    context: ResearchStockContextDTO | None,
    *,
    now: datetime,
) -> bool:
    """當下預測沿原觀測時鐘；行情日期不替代模型決策日。"""
    from app_module.recommendation.personal_h20_product_evidence import PersonalH20ProductEvidence

    if not isinstance(evidence, PersonalH20ProductEvidence) or evidence.status != "available":
        return False
    if context is None or context.stock_code != report.stock_code or evidence.stock_code != report.stock_code:
        return False
    if not (
        context.source_kind == "explicit_latest_stock_research"
        or (context.ml_scope_mode == "current_stock_research"
            and context.source_kind != "daily_market_research_snapshot")
    ):
        return False
    try:
        observed = datetime.fromisoformat(evidence.observed_at or "")
        decision = date.fromisoformat(evidence.decision_date or "")
        source = date.fromisoformat(evidence.source_date or "")
        feature = date.fromisoformat(evidence.feature_date or "")
        price_date = max(point.data_date for point in report.price_points if point.data_date)
        return (
            observed.tzinfo is not None and observed.utcoffset() is not None
            and now.tzinfo is not None and now.utcoffset() is not None
            and observed <= now
            and observed.astimezone(ZoneInfo("Asia/Taipei")).date() == decision
            and decision <= now.astimezone(ZoneInfo("Asia/Taipei")).date()
            and source.isoformat() == price_date and source <= decision and feature < decision
        )
    except (ValueError, TypeError):
        return False


def _stock_chart_cutoff_date(
    report: StockResearchReportDTO,
    context: ResearchStockContextDTO | None,
) -> str | None:
    if context is not None:
        current_scope = (
            context.ml_scope_mode == "current_stock_research"
            and context.source_kind != "daily_market_research_snapshot"
        )
        if not current_scope:
            pinned_date = str(context.decision_date or "").strip()
            if pinned_date:
                return pinned_date
    return str(report.as_of or "").strip() or None


def _slice_points_for_window(
    points: Sequence[StockPricePointDTO],
    window_key: str,
) -> tuple[StockPricePointDTO, ...]:
    """依 3M / 6M / 1Y / 3Y / ALL 視窗切割同源價格序列。"""
    normalized = tuple(points)
    if not normalized or window_key == "ALL":
        return normalized
    months_map = {"3M": 3, "6M": 6, "1Y": 12, "3Y": 36}
    months = months_map.get(window_key)
    if months is None:
        return normalized
    try:
        end = max(date.fromisoformat(point.data_date) for point in normalized)
    except (TypeError, ValueError):
        return normalized
    month_ordinal = end.year * 12 + end.month - 1 - months
    year, month_index = divmod(month_ordinal, 12)
    month = month_index + 1
    day = min(end.day, calendar.monthrange(year, month)[1])
    threshold = date(year, month, day).isoformat()
    visible = tuple(point for point in normalized if point.data_date >= threshold)
    return visible or normalized[-1:]


def _aggregate_weekly_price_points(
    points: Sequence[StockPricePointDTO],
    *,
    threshold_bars: int = 350,
) -> tuple[tuple[StockPricePointDTO, ...], bool]:
    """當可見 K 棒超過 threshold_bars 時，依 ISO 週彙總為週 K 線以維持可讀性。"""
    normalized = tuple(points)
    if len(normalized) <= threshold_bars:
        return normalized, False
    buckets: dict[tuple[int, int], list[StockPricePointDTO]] = {}
    for pt in normalized:
        try:
            iso = date.fromisoformat(pt.data_date).isocalendar()
            key = (iso.year, iso.week)
        except (TypeError, ValueError):
            return normalized, False
        buckets.setdefault(key, []).append(pt)
    weekly: list[StockPricePointDTO] = []
    for _key in sorted(buckets):
        grp = buckets[_key]
        first, last = grp[0], grp[-1]
        opens = [p.open_price for p in grp if p.open_price is not None]
        highs = [p.high_price for p in grp if p.high_price is not None]
        lows = [p.low_price for p in grp if p.low_price is not None]
        vols = [p.volume for p in grp if p.volume is not None]
        turns = [p.turnover for p in grp if p.turnover is not None]
        weekly.append(
            StockPricePointDTO(
                data_date=last.data_date,
                open_price=opens[0] if opens else None,
                high_price=max(highs) if highs else None,
                low_price=min(lows) if lows else None,
                close_price=last.close_price,
                volume=sum(vols) if vols else None,
                turnover=sum(turns, Decimal("0")) if turns else None,
                change=last.change,
                source_id=last.source_id,
                source_snapshot_hash=last.source_snapshot_hash,
                quality=last.quality,
            )
        )
    return tuple(weekly), True


def _stock_chart_preview_points(
    points: Sequence[StockPricePointDTO],
) -> tuple[StockPricePointDTO, ...]:
    """摘要圖只畫最新資料日往前六個月；完整資料仍由價格頁呈現。"""

    normalized = tuple(points)
    if not normalized:
        return ()
    try:
        end = max(date.fromisoformat(point.data_date) for point in normalized)
    except (TypeError, ValueError):
        # DTO 投影已驗證日期；若遇到 legacy malformed row，保持來源原貌，
        # 不丟資料或自行猜測其日期。
        return normalized
    month_ordinal = end.year * 12 + end.month - 1 - 6
    year, month_index = divmod(month_ordinal, 12)
    month = month_index + 1
    day = min(end.day, calendar.monthrange(year, month)[1])
    threshold = date(year, month, day).isoformat()
    visible = tuple(point for point in normalized if point.data_date >= threshold)
    return visible or normalized[-1:]


def _stock_chart_metadata_text(
    report: StockResearchReportDTO,
    points: Sequence[StockPricePointDTO],
    *,
    cutoff_date: str | None,
) -> str:
    range_text = _price_chart_range_text(points)
    source_labels = {
        str(source.source_id).strip(): str(source.source_label).strip()
        for source in report.sources
        if str(source.source_id).strip()
    }
    source_ids = tuple(
        dict.fromkeys(
            point.source_id.strip()
            for point in points
            if point.source_id.strip()
        )
    )
    source_text = (
        "、".join(source_labels.get(source_id) or source_id for source_id in source_ids)
        if source_ids
        else "未知"
    )
    availability = tuple(dict.fromkeys(point.available_at.strip() for point in points))
    if not availability or all(not value for value in availability):
        availability_text = "未知（來源未提供）"
    elif len(availability) == 1:
        availability_text = availability[0] or "未知（來源未提供）"
    else:
        availability_text = "各資料列不同，詳見資料提示"
    return (
        f"{range_text}；截止日：{cutoff_date or '未知'}；"
        f"報告 as_of：{report.as_of or '未知'}；本機來源：{source_text}；"
        f"可得時間：{availability_text}；"
        "歷史可得性（PIT）尚未核證，不代表決策當下可得。"
    )


def _bounded_display_label(value: str, *, limit: int = 40) -> str:
    """摘要標籤限制長度；完整來源文字仍由來源明細保留。"""

    text = str(value or "未知").strip() or "未知"
    if len(text) <= limit:
        return text
    return text[: max(1, limit - 1)].rstrip() + "…"


def _stock_chart_price_source_summary(
    report: StockResearchReportDTO,
    payload: StockChartPayloadDTO,
    *,
    points: Sequence[StockPricePointDTO] | None = None,
) -> str:
    """摘要只呈現報告價格列的來源欄位與投影核對狀態。"""

    displayed_points = tuple(payload.price_points if points is None else points)

    source_labels = {
        str(source.source_id).strip(): str(source.source_label).strip()
        for source in report.sources
        if str(source.source_id).strip()
    }
    source_ids = tuple(
        dict.fromkeys(
            str(point.source_id or "").strip()
            for point in displayed_points
            if str(point.source_id or "").strip()
        )
    )
    if source_ids:
        visible_sources = tuple(
            _bounded_display_label(source_labels.get(source_id) or source_id)
            for source_id in source_ids[:2]
        )
        source_text = "、".join(visible_sources)
        if len(source_ids) > 2:
            source_text += f"、另有 {len(source_ids) - 2} 個來源"
        if any(not str(point.source_id or "").strip() for point in displayed_points):
            source_text += "；另有資料列未提供來源 ID"
    else:
        source_text = "未知（價格列未提供來源 ID）"

    dates = tuple(
        str(point.data_date or "未知")
        for point in displayed_points
        if point.data_date
    )
    date_text = (
        f"{dates[0]} 至 {dates[-1]}"
        if dates
        else "未知"
    )
    source_status = (
        "報告來源欄位可對應"
        if payload.price_source_status == "verified"
        else "來源欄位尚未完整核對"
    )
    availability_note = (
        "來源可得時間未知，不能推定歷史 PIT"
        if payload.price_availability_status != "verified"
        else "來源可得時間有資料，但不代表歷史 PIT"
    )
    return (
        f"價格來源／資料日期：{source_text}（{date_text}）；{source_status}；"
        f"{availability_note}"
    )


def _stock_chart_metadata_tooltip(
    report: StockResearchReportDTO,
    source_context: Sequence[tuple[str, str]],
    *,
    projection_reason: str,
    source_context_status: str,
    price_source_status: str,
    price_hash_status: str,
    price_availability_status: str,
    technical_status: str,
    marker_status: str,
    historical_pit_eligible: bool,
) -> str:
    context_text = "\n".join(f"{key}：{value}" for key, value in source_context)
    statuses = "\n".join(
        (
            f"投影結果：{projection_reason or '未知'}",
            f"來源情境核對：{source_context_status or 'unknown'}",
            f"價格來源核對：{price_source_status or 'unknown'}",
            f"價格列指紋核對：{price_hash_status or 'unknown'}",
            f"可得時間核對：{price_availability_status or 'unknown'}",
            f"技術快照狀態：{technical_status or 'unknown'}",
            f"事件標記狀態：{marker_status or 'unknown'}",
            f"歷史 PIT 核證：{'eligible' if historical_pit_eligible else 'not eligible'}",
        )
    )
    return "\n".join(
        part
        for part in (
            f"股票代碼：{report.stock_code}",
            f"報告 as_of：{report.as_of or '未知'}",
            statuses,
            context_text,
        )
        if part
    )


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


def _percent_text(value: Decimal | None) -> str:
    return "—" if value is None else f"{value * Decimal('100'):+.2f}%"


def _bp_text(value: int | None) -> str:
    return "—" if value is None else f"{value:,} bp"


def _comparison_value_text(value: Decimal | None, unit: str) -> str:
    if value is None:
        return "未提供"
    return _decimal_text(value) + {"TWD": " TWD", "percent": "%", "percentage_point": " 百分點"}[unit]


def _metric_text(metric: StockMetricDTO | StockFundamentalObservationDTO) -> str:
    note = str(metric.value_text or "").strip()
    if metric.value is not None:
        if (
            isinstance(metric, StockMetricDTO)
            and metric.key in {"large_holder_ratio_bp", "retail_holder_ratio_bp"}
            and metric.unit in {"bp", "基點"}
        ):
            pct = f"{metric.value / Decimal('100'):.2f}%"
            return f"{pct}（{note}）" if note else pct
        number = _decimal_text(metric.value)
        unit_label = "張" if metric.unit == "交易單位" else metric.unit
        if unit_label in {"股", "張"}:
            number = f"{metric.value:,.0f}"
        elif isinstance(metric, StockFundamentalObservationDTO) and metric.source_id.startswith("official.issuer.quanta.monthly_sales."):
            if metric.unit == "百萬元（TWD）":
                number = f"{metric.value:,.0f}"
            elif metric.unit == "%":
                number = f"{metric.value:,.1f}"
        value = number + (f" {unit_label}" if unit_label else "")
        return f"{value}（{note}）" if note else value
    return note or ("缺值" if isinstance(metric, StockFundamentalObservationDTO) and metric.kind == "monthly_revenue" else "—")


def _fundamental_missing_source_notices(
    sources: Sequence[StockReportSourceDTO],
) -> tuple[str, ...]:
    """將基本面來源的零列與特定期別缺件判斷分開呈現。"""
    notices: list[str] = []
    source_labels = {
        "sqlite.fundamental_monthly_revenues": "SQLite 月營收",
        "sqlite.fundamental_statement_items": "SQLite 財報項目",
    }
    for source in sources:
        label = source_labels.get(source.source_id)
        if label is None or source.row_count != 0:
            continue
        expected = source.expected_period.strip()
        if expected:
            notices.append(
                f"{label}：目前查詢沒有可用列；來源回執預期資料期為 {expected}。"
                "零列不代表該期未申報，請依來源公告／覆蓋證據核對。"
            )
        else:
            notices.append(
                f"{label}：目前查詢沒有可用列，且來源未提供可核的預期資料期；"
                "無法判定特定月份／季度是否缺件。"
            )
    return tuple(notices)


def _fundamental_basis_tooltip(metric: StockFundamentalObservationDTO) -> str:
    basis = metric.period_basis or "unknown"
    basis_verified = "已核實" if metric.basis_verified else "未核實"
    if metric.aggregate_feature_eligible is True:
        aggregate = "可供符合範圍的聚合特徵使用"
    elif metric.aggregate_feature_eligible is False:
        aggregate = "未具聚合特徵資格；不供累計或比率運算"
    else:
        aggregate = "聚合特徵資格未提供"
    basis_note = (
        "期間基礎尚未核實；不得推算累計或比率。"
        if basis == "unknown" or not metric.basis_verified
        else f"期間基礎為 {basis}。"
    )
    pit = "符合正式 PIT" if metric.formal_pit_eligible else "不具正式 PIT 資格"
    announced_part = (
        f"公告時間：{metric.announced_date if metric.announced_date else '缺公告時間'}\n"
        if metric.kind == "monthly_revenue"
        else ""
    )
    value_part = "數值狀態：缺值\n" if metric.value is None and metric.kind == "monthly_revenue" else ""
    return (
        f"報告顯示值：{_metric_text(metric)}\n"
        f"{value_part}"
        f"期間基礎：{basis}（{basis_verified}）\n"
        f"{announced_part}"
        f"特徵聚合資格：{aggregate}\n"
        f"歷史資格：{pit}\n{basis_note}"
    )


def _coverage_status_label(status: str) -> str:
    labels = {
        "ready": "市場來源已完成",
        "not_applicable": "已完成擷取；此市場沒有該股估值列",
        "partial": "市場來源部分完成",
        "missing": "缺少市場來源",
        "unavailable": "市場來源不可用",
        "failed": "市場來源失敗",
        "invalid": "市場來源驗證失敗",
        "stale": "市場來源資料過期",
        "out_of_sync": "市場日期不同步",
        "freshness_unverified": "市場新鮮度未核實",
        "blocked_ambiguous_market": "跨市場代碼歧義",
    }
    local_label = labels.get(status)
    if local_label is not None:
        return local_label
    dimension = (
        "event"
        if status
        in {
            "waiting_for_time",
            "not_due",
            "market_closed",
            "skipped_market_closed",
            "skipped_non_trading_day",
        }
        else "data"
    )
    shared_label = status_label(status, dimension=dimension)
    return shared_label if shared_label != status else f"市場狀態未核實（{status}）"


def _ownership_metric_text(metric: StockMetricDTO) -> str:
    """將法人／信用／集保摘要轉成帶語意的值，不改變 DTO 數值。"""

    if metric.value is not None and metric.key.endswith("_bp"):
        return f"{(metric.value / Decimal('100')).quantize(Decimal('0.01'))}%"
    return _metric_text(metric)


def _metric_tooltip_row(metric: StockMetricDTO) -> tuple[str, ...]:
    detail = (
        f"原始項目：{metric.label}\n"
        f"原始 key：{metric.key}\n"
        f"資料可得時間：{metric.available_at or '未提供'}\n"
        f"來源：{metric.source_id or '未提供'}\n"
        f"原始品質：{metric.quality or '未提供'}"
    )
    return (detail, detail, detail, detail)


def _latest_price_text(points: Sequence[StockPricePointDTO]) -> str:
    if not points:
        return "資料不足：沒有不晚於查詢日的價格。"
    point = points[-1]
    return (
        f"{_decimal_text(point.close_price)} TWD｜資料日 {point.data_date}｜"
        f"成交股數 {_integer_text(point.volume)}｜成交金額 {_decimal_text(point.turnover)}"
    )


def _report_data_date(report: StockResearchReportDTO) -> str:
    """取得可對使用者說明的最後資料日，不建立新的資料判斷。"""

    if report.price_points:
        return str(report.price_points[-1].data_date or report.as_of or "未知")
    if report.technical is not None and report.technical.data_date:
        return str(report.technical.data_date)
    for section in report.sections:
        if section.data_as_of:
            return str(section.data_as_of)
    return str(report.as_of or "未知")


def _current_stock_research_rule_reasons(
    report: StockResearchReportDTO,
) -> tuple[str, ...]:
    """Return current Rule clues after removing saved and historical reasons."""

    saved_rule_reasons = set(report.advice.rule_reasons)
    historical_rule_reasons = {
        reason
        for event in report.events
        for reason in (*event.reasons, *event.why_not_reasons, *event.risk_reasons)
    }
    return tuple(
        dict.fromkeys(
            reason
            for reason in report.rule_reasons
            if reason not in saved_rule_reasons
            and reason not in historical_rule_reasons
        )
    )


def _display_current_technical_reason(reason: str) -> str:
    """只格式化已知技術指標原句；其他線索保持原文。"""
    match = re.fullmatch(
        r"技術觀察：(RSI|MACD|ADX)=(.+?)（資料日 (.+?)；來源 (.+?)）", reason
    )
    if match is None:
        return reason
    try:
        value = Decimal(match.group(2))
    except InvalidOperation:
        return reason
    if not value.is_finite():
        return reason
    source = match.group(4)
    if source == "sqlite.technical_indicators":
        source = "本機技術指標"
    return f"{match.group(1)} {_chart_moving_average_text(value)}（資料日 {match.group(3)}；來源 {source}）"


def _context_trace_text(
    context: ResearchStockContextDTO,
    *,
    source: str,
    return_text: str,
) -> str:
    """保留跨頁 context 的完整可查 identity，避免日常標籤塞滿 metadata。"""

    return "\n".join(
        (
            f"研究路徑：{format_research_workflow_path()}",
            f"股票：{context.stock_code} {context.stock_name or '未提供名稱'}",
            f"來源：{source}｜來源 ID：{context.source_id or '未知'}｜"
            f"工作區：{context.source_workspace or '未知'}｜"
            f"來源型態：{context.source_kind or '未知'}｜狀態：{return_text}",
            f"決策日：{context.decision_date or '未知'}｜資料日：{context.data_date or '未知'}",
            f"source_snapshot_id：{context.source_snapshot_id or '未知'}｜"
            f"source_snapshot_hash：{context.source_snapshot_hash or '未知'}",
            f"daily_snapshot_root：{getattr(context, 'daily_snapshot_root', '') or '未知'}｜"
            f"daily_snapshot_cohort_id：{getattr(context, 'daily_snapshot_cohort_id', '') or '未知'}",
            f"daily_snapshot_condition_keys：{getattr(context, 'daily_snapshot_condition_keys', '') or '未知'}｜"
            f"daily_snapshot_combine_mode：{getattr(context, 'daily_snapshot_combine_mode', '') or '未知'}",
            f"source_version：{context.source_version or '未知'}｜"
            f"mapping_source_id：{context.mapping_source_id or '未知'}｜"
            f"mapping_version：{context.mapping_version or '未知'}｜"
            f"mapping_observed_date：{context.mapping_observed_date or '未知'}",
            f"profile_id：{context.profile_id or '未知'}｜"
            f"profile_version：{context.profile_version or '未知'}",
        )
    )


def _price_change_text(points: Sequence[StockPricePointDTO]) -> str:
    """只使用 DTO 已提供的漲跌欄位，沒有欄位就明示無法比較。"""

    if not points:
        return "沒有價格資料，無法比較。"
    point = points[-1]
    if point.change is None:
        return "漲跌資料或方向不足，無法確認。"
    value_text = _chart_moving_average_text(point.change)
    if point.change.is_finite() and point.change >= 0:
        value_text = "+" + value_text
    return f"最新一日漲跌：{value_text} TWD（資料日 {point.data_date}）。"


def _verified_chart_technical_lines(
    report: StockResearchReportDTO | None,
    lines: tuple[StockChartTechnicalLineDTO, ...],
) -> tuple[StockChartTechnicalLineDTO, ...]:
    """確保圖表均線與結論引擎共用相同的暖機與有效點數契約，未過暖機者不繪製。"""
    if report is None or not getattr(report, "shared_daily_features", None):
        return lines
    verified: list[StockChartTechnicalLineDTO] = []
    for line in lines:
        key_upper = line.key.upper()
        if key_upper in {"MA20", "MA60"}:
            relation, _val, _reason = _shared_ma_observation(report, key_upper)
            if not relation:
                continue
        verified.append(line)
    return tuple(verified)


def _shared_ma_observation(report: StockResearchReportDTO, key: str) -> tuple[str, Decimal | None, str]:
    """新快照的三態為唯一比較依據；不完整快照不退回自行比較。"""
    snapshot = report.shared_daily_features
    conditions = snapshot.get("conditions", {})
    condition = conditions.get("close_above_" + key.lower(), {}) if isinstance(conditions, Mapping) else {}
    if not isinstance(condition, Mapping):
        condition = {}
    state = condition.get("state")
    relation = condition.get("relation")
    date_text = report.price_points[-1].data_date if report.price_points else ""
    expected_state = "match" if relation == "above" else "no_match"
    if (
        isinstance(relation, str)
        and relation in {"above", "below", "equal"}
        and state == expected_state
        and date_text
        and condition.get("data_date") == date_text
        and snapshot.get("market_date") == date_text
    ):
        try:
            value = Decimal(str(condition.get("reference_value")))
        except (InvalidOperation, ValueError):
            value = None
        if value is not None and value.is_finite() and value > 0:
            return {"above": "高於", "below": "低於", "equal": "等於"}[str(relation)], value, ""
    features = snapshot.get("features", {})
    feature = features.get(key, {}) if isinstance(features, Mapping) else {}
    if isinstance(feature, Mapping) and feature.get("warmup_state") == "unknown":
        count, required = feature.get("warmup_observed_count"), feature.get("warmup_required_count")
        if isinstance(count, int) and isinstance(required, int):
            return "", None, f"連續有效 OHLC {count}/{required} 筆，必要暖機尚未確認"
    return "", None, "來源日期、品質或必要暖機尚未確認"


def _report_evidence_text(report: StockResearchReportDTO) -> str:
    """At most three existing facts; comparisons require the same market date."""
    if not report.price_points:
        return "沒有可引用的行情證據。"
    point = report.price_points[-1]
    if point.close_price is None:
        return "收盤價格未提供。"
    change = f"（漲跌 {point.change:+,.2f}）" if point.change is not None else "（漲跌方向未提供）"
    facts = [f"{point.data_date} 收盤 {_decimal_text(point.close_price)} TWD{change}"]
    if report.shared_daily_features:
        for key in ("MA20", "MA60"):
            relation, value, reason = _shared_ma_observation(report, key)
            facts.append(
                f"收盤{relation} {key} {_chart_moving_average_text(value)}"
                if relation
                else f"{key} 尚無法判讀（{reason}）"
            )
        return "；".join(facts)
    if report.technical is not None:
        metrics = {metric.key: metric.value for metric in report.technical.indicators}
        for key in ("MA20", "MA60"):
            value = metrics.get(key)
            if value is not None:
                if report.technical.data_date == point.data_date:
                    relation = "高於" if point.close_price > value else "低於" if point.close_price < value else "等於"
                    facts.append(f"收盤{relation} {key} {_chart_moving_average_text(value)}")
                else:
                    facts.append(f"{key} {_chart_moving_average_text(value)}（{report.technical.data_date}；日期不同，不直接比較）")
    return "；".join(facts[:3])


def _report_risk_text(report: StockResearchReportDTO) -> str:
    risks = [research_risk_text(reason) for reason in report.key_risks if not is_research_data_limitation(reason)]
    return "；".join(risks[:3]) if risks else "目前未讀到可確認的股票／持倉風險依據；不代表沒有風險。"


def _report_limitations_text(report: StockResearchReportDTO) -> str:
    section_limits = [_report_sufficiency_text(report)]
    errors = [f"{section.label}讀取失敗；詳見資料稽核。" for section in report.sections if section.status == "error"]
    health = report.position.health_reasons if report.position is not None else ()
    diagnostics = [research_limitation_text(reason) for reason in health if is_research_data_limitation(reason)]
    ml = report.ml
    if ml.status not in {"available", "verified"}:
        diagnostics.append(f"ML 狀態：{_quality_label(ml.status)}；" + ("；".join(research_limitation_text(x) for x in ml.limitations[:1]) or "資格／降級原因未提供，不能當正式建議。"))
    diagnostics.extend(research_limitation_text(x) for x in report.limitations)
    unique = list(dict.fromkeys((*errors, *section_limits, *diagnostics)))
    text = "；".join(unique[:3]) if unique else _report_sufficiency_text(report)
    return text + ("；其餘限制保留於資料稽核。" if len(unique) > 3 else "")


def _ml_estimate_summary(ml: object, *, personal_h20_context: bool = False) -> str:
    predictions = getattr(ml, "predicted_benchmark_excess_return_bp", {}) or {}
    estimates = [
        f"{horizon}：{value:+d} bp"
        for horizon, value in predictions.items()
        if type(value) is int
    ]
    estimate = "  ·  ".join(estimates[:3]) if estimates else "未提供合格估計值"
    omitted_count = max(0, len(estimates) - 3)
    omitted_note = (
        f"；另有 {omitted_count} 項，請至「資料稽核」查看完整估計"
        if omitted_count
        else ""
    )
    formal = getattr(ml, "formal_qualified", False)
    research = getattr(ml, "research_only", True)
    qualification = (
        "來源標記正式資格；本頁仍只讀研究"
        if formal and not research
        else status_label("research_only", dimension="qualification")
    )
    target = str(getattr(ml, "target_metric", "") or "")
    after_cost_targets = {
        "cost-adjusted benchmark excess bp", "cost_adjusted_benchmark_excess_bp",
        "benchmark_excess_after_cost_bp", "cost_adjusted_benchmark_excess_return_bp",
        "benchmark_excess_after_standard_80bp_cost", "成本後基準超額報酬",
    }
    cost_label = "成本後基準超額報酬" if target.casefold() in after_cost_targets else "基準超額報酬（成本定義未提供）"
    from app_module.stock_research_report_provider_adapters import _validated_target_costs
    total, buy, sell = _validated_target_costs(target, {
        "total_round_trip_cost_bp": getattr(ml, "target_round_trip_cost_bp", None),
        "buy_side_cost_bp": getattr(ml, "target_buy_side_cost_bp", None),
        "sell_side_cost_bp": getattr(ml, "target_sell_side_cost_bp", None),
    })
    cost_context = "估計所扣成本情境與數值未提供。"
    if total is not None and buy is not None and sell is not None:
        percentages = tuple(format(Decimal(value) / Decimal(100), "f") for value in (total, buy, sell))
        cost_context = (
            f"本次模型假設總成本{percentages[0]}%（買進{percentages[1]}%、賣出{percentages[2]}%）；"
            "這是模型成本情境，不是你的實際交易成本。"
        )
    estimate_heading = (
        "另一份個股 ML 報告（與上方 H20 毛報酬分開）的估計"
        if personal_h20_context else "研究估計"
    )
    return (
        f"{estimate_heading}（{cost_label}）：{estimate}{omitted_note}。原始目標定義保留於稽核。"
        "基準名稱、期間的交易日／日曆日定義未提供。"
        f"{cost_context}"
        f"{qualification}；不是股價漲跌預測、獲利機率或已驗證收益。"
    )


def _report_pending_text(report: StockResearchReportDTO) -> str:
    ml = report.ml
    if ml.h5_status == "mature":
        return f"H5 已有觀測結果（結束日 {ml.h5_horizon_end_date or '未提供'}）；仍需核對基準、成本與資格。"
    if ml.h5_status in {"blocked", "failed", "error"}:
        return "H5 結果驗證受阻，先核對來源／成熟條件；不能當作單純等待。"
    raw_status = str(getattr(ml, "h5_status", None) or "unknown").strip()
    if raw_status in {
        "waiting_for_time",
        "not_due",
        "market_closed",
        "skipped_market_closed",
        "skipped_non_trading_day",
    }:
        maturity_label = status_label(raw_status, dimension="event")
    elif raw_status in {"pending", "unknown", "unavailable", "not_mature", "not_mature_as_of_cutoff"}:
        maturity_label = {
            "pending": status_label(raw_status, dimension="research"),
            "unknown": "成熟條件未知",
            "unavailable": "結果未提供",
            "not_mature": "原保存結果尚未成熟／尚待合格結果讀回；研究估計仍可查看",
            "not_mature_as_of_cutoff": "截至本次查詢日結果尚未成熟；研究估計仍可查看",
        }[raw_status]
    else:
        shared_label = status_label(raw_status, dimension="research")
        maturity_label = (
            shared_label
            if shared_label != raw_status
            else f"來源成熟狀態未識別（{raw_status}）"
        )
    return f"H5 尚未確認成熟（{maturity_label}）；結束日 {ml.h5_horizon_end_date or '未提供'}，等待合格結果讀回。"


def _report_sufficiency_text(report: StockResearchReportDTO) -> str:
    """依既有 section status 說明覆蓋，不把缺資料補成正常。"""

    if not report.sections:
        return "未知：報告沒有可用的區塊狀態。"
    missing = tuple(
        section.label
        for section in report.sections
        if section.status in {
            ReportSectionStatus.MISSING.value,
            ReportSectionStatus.ERROR.value,
        }
    )
    partial = tuple(
        section.label
        for section in report.sections
        if section.status in {
            ReportSectionStatus.PARTIAL.value,
            ReportSectionStatus.STALE.value,
        }
    )
    if missing:
        return "不足：" + "、".join(missing[:3]) + " 缺資料或讀取失敗。"
    if partial:
        return "部分可用：" + "、".join(partial[:3]) + " 需要核對日期與品質。"
    return "目前主要區塊都有可讀狀態；仍需逐區核對資料日。"


def _report_conclusion(report: StockResearchReportDTO) -> str:
    """挑出既有 evidence 的一句話作結，不生成新投資結論。"""

    if report.shared_daily_features:
        observations = [(key, *_shared_ma_observation(report, key)) for key in ("MA20", "MA60")]
        known = [relation + key for key, relation, _value, _reason in observations if relation]
        unknown = [key for key, relation, _value, _reason in observations if not relation]
        parts = (["收盤" + "、".join(known)] if known else []) + (["、".join(unknown) + " 尚無法判讀"] if unknown else [])
        return "；".join(parts) + "；僅為研究技術觀察，不是買賣建議。"
    if report.price_points and report.price_points[-1].close_price is not None and report.technical is not None:
        point = report.price_points[-1]
        if report.technical.data_date == point.data_date:
            metrics = {metric.key: metric.value for metric in report.technical.indicators}
            relations = []
            for key in ("MA20", "MA60"):
                value = metrics.get(key)
                if value is not None:
                    relation = "高於" if point.close_price > value else "低於" if point.close_price < value else "等於"
                    relations.append(relation + key)
            if relations:
                return "收盤" + "、".join(relations) + "；僅為同日技術觀察，不是買賣建議。"

    if report.attention_reasons:
        reason = report.attention_reasons[0]
        if not report.price_points or report.price_points[-1].close_price is None:
            return f"資料不足，需核對：{reason}"
        return f"需核對資料：{reason}"
    historical_reasons = {reason for event in report.events for reason in (*event.reasons, *event.why_not_reasons, *event.risk_reasons)}
    current_rules = [reason for reason in report.rule_reasons if reason not in historical_reasons and not is_research_data_limitation(reason)]
    if current_rules:
        return f"值得深入核對：{research_risk_text(current_rules[0])}"
    return "目前沒有足夠資料支持「值得看」結論。"


def _historical_portfolio_alert_summary(events: Sequence[StockEvidenceEventDTO]) -> str:
    alert = next(
        (
            event
            for event in events
            if event.event_type.casefold().startswith("portfolio_alert")
            or event.source_type.casefold()
            in {
                "daily_decision_desk_portfolio_alert",
                "daily_decision_desk.portfolio_alert",
                "portfolio_alert",
                "portfolio-alert",
            }
        ),
        None,
    )
    if alert is None:
        return ""
    presentation = build_stock_research_event_table((alert,))
    if not presentation.rows:
        return ""
    date_text, event_label, _quality, reason = presentation.rows[0]
    detail = presentation.details[0] if presentation.details else ""
    source_text = next(
        (line for line in detail.splitlines() if line.startswith("來源：")),
        "來源：未提供",
    )
    reason_text = reason or "原因未提供"
    return (
        f"歷史持倉警示：{date_text}｜{event_label}｜{source_text}｜{reason_text}；"
        "這是事件當時的保存記錄，不代表目前持倉狀態。"
    )


def _read_report_with_context_cutoff(
    service: object,
    stock_code: str,
    *,
    context: ResearchStockContextDTO | None,
    cancel_callback: object = None,
) -> StockResearchReportDTO:
    """將下鑽 context 的決策日傳入報告查詢；壞日期不回退到今天。"""

    read_report = getattr(service, "read_report")
    kwargs: dict[str, object] = {
        "context": context,
        "cancel_callback": cancel_callback,
    }
    raw_date = context.decision_date.strip() if context is not None else ""
    pinned_daily_snapshot = bool(
        context is not None
        and context.source_kind == "daily_market_research_snapshot"
    )
    current_ml_scope = bool(
        context is not None
        and context.ml_scope_mode == "current_stock_research"
        and not pinned_daily_snapshot
    )
    parameters = inspect.signature(read_report).parameters.values()
    accepts_cutoff = any(
        parameter.name == "as_of_date"
        or parameter.kind is inspect.Parameter.VAR_KEYWORD
        for parameter in parameters
    )
    accepts_deferred_sources = any(
        parameter.name == "include_saved_source_options"
        or parameter.kind is inspect.Parameter.VAR_KEYWORD
        for parameter in parameters
    )
    if accepts_deferred_sources:
        kwargs["include_saved_source_options"] = False
    if any(p.name == "price_limit" or p.kind is inspect.Parameter.VAR_KEYWORD for p in parameters):
        kwargs["price_limit"] = 190
    if any(p.name == "include_current_ownership" or p.kind is inspect.Parameter.VAR_KEYWORD for p in parameters):
        kwargs["include_current_ownership"] = False
    if current_ml_scope:
        if not accepts_cutoff:
            raise TypeError("研究報告 service 不接受明確的當下觀測 cutoff")
        # 明確以 service 的當下時鐘為報告查詢日，不沿用 saved Advice 的歷史決策日。
        kwargs["as_of_date"] = None
        return read_report(stock_code, **kwargs)
    if pinned_daily_snapshot and not raw_date:
        raise ValueError("每日研究快照 context 缺少決策日期，不能改查當下或最新行情")
    if raw_date:
        try:
            cutoff = date.fromisoformat(raw_date)
        except ValueError as exc:
            raise ValueError("研究 context 決策日必須是 YYYY-MM-DD") from exc
        if cutoff.isoformat() != raw_date:
            raise ValueError("研究 context 決策日必須是 YYYY-MM-DD")
        if not accepts_cutoff:
            raise TypeError("研究報告 service 不接受 context 決策日 cutoff")
        kwargs["as_of_date"] = raw_date
    return read_report(stock_code, **kwargs)


def _report_next_step(report: StockResearchReportDTO) -> str:
    """依缺件與既有入口給出可執行的研究下一步。"""

    price_section = next(
        (section for section in report.sections if section.section_id == "price"),
        None,
    )
    if not report.price_points or (
        price_section is not None
        and price_section.status in {
            ReportSectionStatus.MISSING.value,
            ReportSectionStatus.ERROR.value,
        }
    ):
        return "先從「數據更新」補齊價格資料，再回來查看價格／技術分頁。"
    if report.advice.recommendation is None and report.advice.limitations:
        return "若要核對推薦理由，回到推薦分析明確選定原始來源；不要用同股或最新結果代替。"
    if report.position is not None and report.position.is_holding:
        return "若是持倉，先到持倉／健康狀態／退出分析分頁核對成本、資料日與失效條件。"
    return "先核對價格、基本面與籌碼的資料日，再按需開啟進階來源與歷史內容。"


def _join_or_missing(values: Sequence[str], fallback: str) -> str:
    cleaned = tuple(str(value).strip() for value in values if str(value).strip())
    return "；".join(cleaned) if cleaned else fallback


def _freshness_text(report: StockResearchReportDTO) -> str:
    parts = [f"查詢日期：{report.as_of or '—'}"]
    for section in report.sections:
        parts.append(f"{section.label}：{_quality_label(section.freshness)}（{section.data_as_of or '—'}）")
    return "；".join(parts)


def _advice_summary(advice: StockAdviceSnapshotDTO) -> str:
    if advice.recommendation is None:
        return _join_or_missing(advice.limitations, "目前沒有適用 Advice；資料不足不等於看空。")
    rec = advice.recommendation
    return (
        f"{_advice_action_label(rec.advice_action.value)}｜"
        f"資料品質 {rec.data_quality or '—'}｜"
        f"依據 {_join_or_missing(rec.why_reasons, '未提供')}"
    )


def _advice_action_label(value: str) -> str:
    return {
        "RESEARCH": "觀察／資料不足",
        "ADD_CANDIDATE": "買進候選",
        "HOLD": "續抱",
        "REDUCE_CANDIDATE": "減碼候選",
        "EXIT_CANDIDATE": "賣出候選",
        "AVOID": "避免／觀察",
        "NO_NEW_POSITION": "暫不新增",
    }.get(value, value or "資料不足")
