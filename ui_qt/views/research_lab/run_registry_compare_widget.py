"""Research Run Registry 跨 run 比較子頁。"""

from __future__ import annotations

from typing import Any, Callable, TYPE_CHECKING
from copy import deepcopy
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation

import pandas as pd
from PySide6.QtCore import QPoint, QRectF, QSize, QSignalBlocker, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QFont, QPainter, QPainterPath, QPen, QPixmap, QTextOption
from PySide6.QtWidgets import (
    QBoxLayout,
    QComboBox,
    QFrame,
    QGridLayout,
    QGroupBox,
    QHeaderView,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMessageBox,
    QPushButton,
    QTableView,
    QTableWidget,
    QTableWidgetItem,
    QTextBrowser,
    QToolTip,
    QScrollArea,
    QSizePolicy,
    QSplitter,
    QStyledItemDelegate,
    QVBoxLayout,
    QWidget,
)

from app_module.research_run_comparison_service import (
    ComparabilityStatus,
    CostConflict,
    NormalizedEquityResult,
    ResearchRunComparisonService,
    condition_state,
    condition_has_missing,
    comparison_conditions,
    known_cost,
)
from app_module.research_run_dated_equity import _validated_daily_date_keys
from app_module.research_run_dtos import ResearchRunMetadataDTO
from app_module.research_run_service import ResearchRunService
from app_module.exceptions import BacktestCancelledError
from app_module.single_backtest_metrics_contract import (
    SINGLE_BACKTEST_METRICS_KEY, decode_single_backtest_metrics_contract,
)
from app_module.recommendation_portfolio_full_period_pair_v1 import FullPeriodPairReadV1
from app_module.saved_strategy_rule_card import metadata_sha256
from ui_qt.theme import MIDNIGHT_ANALYST
from ui_qt.models.pandas_table_model import PandasTableModel
from ui_qt.models.research_table_sort import ResearchSortItem, research_sort_key
from ui_qt.widgets.layout_helpers import ensure_visible_rows
from ui_qt.widgets.page_header import PageHeader
from ui_qt.widgets.table_style import apply_financial_table_style
from ui_qt.widgets.theme_widgets import CollapsibleSectionPanel
from ui_qt.widgets.comparison_evidence_panel import compact_comparison_audit


if TYPE_CHECKING:
    from ui_qt.workers.task_worker import TaskWorker
    from app_module.basic_strategy_saved_pair import BasicStrategySavedPair, BasicStrategySavedPairReader
    from app_module.research_history_lookup import ResearchHistoryLookup, ResearchHistoryResult
    from app_module.portfolio_research_scenario_workspace import PortfolioResearchScenarioWorkspace
    from ui_qt.widgets.portfolio_scenario_registry_widget import PortfolioScenarioRegistryWidget


RUN_TYPE_LABELS = {
    "single_backtest": "單股回測",
    "batch_backtest_stock": "批次股票回測",
    "fixed_basket_stock": "固定組合（逐檔）",
    "recommendation_portfolio": "推薦回放",
}

COMPARABILITY_LABELS = {
    ComparabilityStatus.COMPARABLE: "保存條件相同（績效資格另核）",
    ComparabilityStatus.CAUTION: "保存條件有差異或未核齊，僅供參考",
    ComparabilityStatus.INCOMPATIBLE: "不可直接比較",
}

COMPARABILITY_TONES = {
    ComparabilityStatus.COMPARABLE: MIDNIGHT_ANALYST.success,
    ComparabilityStatus.CAUTION: MIDNIGHT_ANALYST.warning,
    ComparabilityStatus.INCOMPATIBLE: MIDNIGHT_ANALYST.danger,
}


_known_cost = known_cost


def _original_performance_metrics(run_data: Any) -> dict[str, Any]:
    run = run_data.metadata
    metrics = dict(run.metrics)
    if SINGLE_BACKTEST_METRICS_KEY in run.data_manifest:
        projection = decode_single_backtest_metrics_contract(
            run.data_manifest, run.metrics, run_type=run.run_type, universe=run.universe,
        )
        if projection is not None:
            for key in metrics:
                metrics[key] = projection.get("completed_trades" if key == "total_trades" else key)
    fills = run.data_manifest.get("execution_summary")
    count = fills.get("trade_count") if isinstance(fills, dict) else None
    metrics["execution_fill_count"] = count if type(count) is int and count >= 0 else None
    metrics["fee_bps"] = _known_cost(run, "fee_bp_x100", "fee_bps")
    metrics["slippage_bps"] = _known_cost(run, "slippage_bp_x100", "slippage_bps")
    equity = run_data.equity
    position = None
    dates = [key for key in ("date", "日期") if key in equity.columns]
    if len(dates) == 1 and "position" in equity.columns and not equity.empty:
        try:
            _validated_daily_date_keys(equity[dates[0]].tolist(), source="原權益")
            last = Decimal(str(equity["position"].iat[-1]))
            if last.is_finite() and last >= 0 and last == last.to_integral_value():
                position = int(last)
        except (ValueError, InvalidOperation):
            pass
    metrics["terminal_position"] = position
    return metrics


@dataclass(frozen=True)
class _PerformanceComparisonRead:
    metadata: list[ResearchRunMetadataDTO]
    status: ComparabilityStatus
    reasons: list[str]
    metrics: dict[str, dict[str, Any]]
    normalized: NormalizedEquityResult | None
    condition_state: str = "未核齊"


class _NormalizedEquityChart(QWidget):
    """只把已核 DTO 的共同日期與正規化整數值轉成畫面座標。"""

    _COLORS = (
        MIDNIGHT_ANALYST.accent,
        MIDNIGHT_ANALYST.status_warning,
        MIDNIGHT_ANALYST.status_success,
        MIDNIGHT_ANALYST.status_info,
        MIDNIGHT_ANALYST.accent_warm,
    )

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._dates: tuple[str, ...] = ()
        self._series: tuple[tuple[str, str, tuple[int, ...]], ...] = ()
        self._active_index = 0
        self.lookup_text = ""
        self._static_pixmap: QPixmap | None = None
        self._static_cache_key: tuple[object, ...] | None = None
        self._cache_generation = 0
        self.setObjectName("normalizedEquityChart")
        self.setAccessibleName("可比策略同起點正規化淨值圖")
        self.setAccessibleDescription(
            "只顯示可比 run 在共同日期上的已正規化淨值。"
            "滑鼠移動或使用左右方向鍵可查閱日期與各策略數值。"
        )
        self.setMinimumHeight(190)
        self.setMinimumWidth(0)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setMouseTracking(True)
        self.hide()

    def set_result(
        self,
        result: NormalizedEquityResult | None,
        *,
        status: ComparabilityStatus,
        run_labels: dict[str, str],
    ) -> bool:
        self.clear()
        if result is None or status is not ComparabilityStatus.COMPARABLE:
            return False
        dates = tuple(result.date_intersection)
        if not dates or not 2 <= len(result.normalized) <= 5:
            return False
        series: list[tuple[str, str, tuple[int, ...]]] = []
        for index, (run_id, frame) in enumerate(result.normalized.items()):
            if "date" not in frame.columns or "normalized_value" not in frame.columns:
                self.clear()
                return False
            frame_dates = tuple(str(value) for value in frame["date"].tolist())
            values = tuple(frame["normalized_value"].tolist())
            if frame_dates != dates or len(values) != len(dates) or any(type(value) is not int for value in values):
                self.clear()
                return False
            series.append((run_id, run_labels.get(run_id, run_id), values))
        if len(series) < 2:
            self.clear()
            return False
        self._dates = dates
        self._series = tuple(series)
        self._active_index = 0
        self._update_lookup_text()
        self.show()
        self.update()
        return True

    def _invalidate_static_cache(self) -> None:
        self._cache_generation += 1
        self._static_pixmap = None
        self._static_cache_key = None

    def clear_render_cache(self) -> None:
        self._invalidate_static_cache()

    def resizeEvent(self, event) -> None:  # noqa: N802
        self._invalidate_static_cache()
        super().resizeEvent(event)

    def closeEvent(self, event) -> None:  # noqa: N802
        self.clear_render_cache()
        super().closeEvent(event)

    def clear(self) -> None:
        self._dates = ()
        self._series = ()
        self._active_index = 0
        self.lookup_text = ""
        self._invalidate_static_cache()
        self.setToolTip("")
        self.hide()
        self.update()

    def _chart_area(self) -> QRectF:
        return QRectF(54, 10, max(1, self.width() - 66), max(1, self.height() - 58))

    def _index_for_x(self, x: float) -> int:
        if len(self._dates) <= 1:
            return 0
        area = self._chart_area()
        ratio = min(1.0, max(0.0, (x - area.left()) / max(1.0, area.width())))
        return min(len(self._dates) - 1, max(0, round(ratio * (len(self._dates) - 1))))

    def _update_lookup_text(self) -> None:
        if not self._dates or not self._series:
            self.lookup_text = ""
            return
        date_value = self._dates[self._active_index]
        self.lookup_text = "\n".join(
            (date_value, *(f"{label}：{values[self._active_index]}" for _, label, values in self._series))
        )
        self.setToolTip(self.lookup_text)
        self.setAccessibleDescription(
            "目前查值：" + self.lookup_text.replace("\n", "；")
            + "。使用左右方向鍵移動日期，或移動滑鼠查值。"
        )

    def _show_lookup(self, index: int, position: QPoint) -> None:
        if not self._dates:
            return
        self._active_index = min(len(self._dates) - 1, max(0, index))
        self._update_lookup_text()
        QToolTip.showText(position, self.lookup_text, self)
        self.update()

    def mouseMoveEvent(self, event) -> None:  # noqa: N802 - Qt callback name.
        if self._dates:
            self._show_lookup(self._index_for_x(event.position().x()), event.globalPosition().toPoint())
        super().mouseMoveEvent(event)

    def keyPressEvent(self, event) -> None:  # noqa: N802 - Qt callback name.
        if self._dates and event.key() in (
            Qt.Key.Key_Left, Qt.Key.Key_Right, Qt.Key.Key_Home, Qt.Key.Key_End
        ):
            if event.key() == Qt.Key.Key_Left:
                target = self._active_index - 1
            elif event.key() == Qt.Key.Key_Right:
                target = self._active_index + 1
            elif event.key() == Qt.Key.Key_Home:
                target = 0
            else:
                target = len(self._dates) - 1
            self._show_lookup(target, self.mapToGlobal(QPoint(self.width() // 2, self.height() // 2)))
            event.accept()
            return
        super().keyPressEvent(event)

    def paintEvent(self, _event) -> None:  # noqa: N802 - Qt callback name.
        if not self._dates or not self._series:
            return
        w = max(1, self.width())
        h = max(1, self.height())
        dpr = max(1.0, float(self.devicePixelRatioF() or 1.0))
        cache_key = (self._cache_generation, self._dates, self._series, w, h, dpr)
        if self._static_pixmap is None or self._static_cache_key != cache_key:
            pm = QPixmap(max(1, round(w * dpr)), max(1, round(h * dpr)))
            pm.setDevicePixelRatio(dpr)
            pm.fill(Qt.GlobalColor.transparent)
            sp = QPainter(pm)
            try:
                sp.setRenderHint(QPainter.RenderHint.Antialiasing, True)
                self._paint_static_layer(sp)
            finally:
                if sp.isActive():
                    sp.end()
            self._static_pixmap = pm
            self._static_cache_key = cache_key

        painter = QPainter(self)
        try:
            painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
            painter.drawPixmap(0, 0, self._static_pixmap)
            area = self._chart_area()
            marker_x = area.left() + area.width() * self._active_index / max(1, len(self._dates) - 1)
            painter.setPen(QPen(QColor(MIDNIGHT_ANALYST.text_secondary), 1, Qt.PenStyle.DashLine))
            painter.drawLine(int(marker_x), int(area.top()), int(marker_x), int(area.bottom()))
        finally:
            if painter.isActive():
                painter.end()

    def _paint_static_layer(self, painter: QPainter) -> None:
        area = self._chart_area()
        all_values = [value for _, _, values in self._series for value in values]
        low, high = min(all_values), max(all_values)
        spread = max(1, high - low)
        painter.setFont(self.font())
        painter.setPen(QPen(QColor(MIDNIGHT_ANALYST.border), 1))
        for tick in range(3):
            ratio = tick / 2
            y = area.bottom() - ratio * area.height()
            painter.drawLine(int(area.left()), int(y), int(area.right()), int(y))
            tick_value = low + (high - low) * tick // 2
            painter.setPen(QColor(MIDNIGHT_ANALYST.text_muted))
            painter.drawText(2, int(y + 4), str(tick_value))
            painter.setPen(QPen(QColor(MIDNIGHT_ANALYST.border), 1))

        for series_index, (_run_id, _label, values) in enumerate(self._series):
            path = QPainterPath()
            for value_index, value in enumerate(values):
                x_ratio = value_index / max(1, len(values) - 1)
                y_ratio = (value - low) / spread
                point_x = area.left() + area.width() * x_ratio
                point_y = area.bottom() - area.height() * y_ratio
                if value_index == 0:
                    path.moveTo(point_x, point_y)
                else:
                    path.lineTo(point_x, point_y)
            color = QColor(self._COLORS[series_index % len(self._COLORS)])
            painter.setPen(QPen(color, 2.2))
            painter.drawPath(path)

        painter.setPen(QColor(MIDNIGHT_ANALYST.text_secondary))
        painter.drawText(int(area.left()), self.height() - 4, self._dates[0])
        last_width = painter.fontMetrics().horizontalAdvance(self._dates[-1])
        painter.drawText(max(int(area.left()), int(area.right()) - last_width), self.height() - 4, self._dates[-1])

        legend_x = 54
        legend_y = int(area.bottom()) + 18
        for series_index, (_run_id, label, _values) in enumerate(self._series):
            color = QColor(self._COLORS[series_index % len(self._COLORS)])
            painter.setPen(QPen(color, 3))
            painter.drawLine(legend_x, legend_y - 4, legend_x + 14, legend_y - 4)
            painter.setPen(QColor(MIDNIGHT_ANALYST.text_secondary))
            painter.drawText(legend_x + 18, legend_y, label)
            legend_x += 34 + painter.fontMetrics().horizontalAdvance(label)


def _read_performance_comparison(
    registry: Any,
    comparison: ResearchRunComparisonService,
    selection: tuple[ResearchRunMetadataDTO, ...],
    cancel_callback: Callable[[], bool] | None = None,
) -> _PerformanceComparisonRead:
    run_data = []
    for selected in selection:
        if cancel_callback is not None and cancel_callback():
            raise BacktestCancelledError()
        if isinstance(registry, ResearchRunService):
            item = registry.load_run_data(
                selected.run_id, max_artifact_bytes=64 * 1024 * 1024,
                max_total_bytes=128 * 1024 * 1024, check_cancel=cancel_callback,
            )
        else:
            item = registry.load_run_data(selected.run_id)
        if metadata_sha256(item.metadata) != metadata_sha256(selected):
            raise ValueError(f"保存 run {selected.run_id} 的原身分已更新，請重新選取。")
        run_data.append(item)
    metadata: list[ResearchRunMetadataDTO] = [item.metadata for item in run_data]
    result = comparison.evaluate_comparability(metadata)
    reasons = list(result.reasons)
    incompatible = result.status == ComparabilityStatus.INCOMPATIBLE
    if all(run.run_type == "single_backtest" for run in metadata):
        incompatible = incompatible or result.has_blocking_difference
    if incompatible:
        return _PerformanceComparisonRead(metadata, ComparabilityStatus.INCOMPATIBLE, list(dict.fromkeys(reasons)), {}, None, result.condition_state)
    if cancel_callback is not None and cancel_callback():
        raise BacktestCancelledError()
    try:
        normalized = comparison.build_normalized_equity(
            {item.metadata.run_id: item.equity for item in run_data},
            run_types={item.metadata.run_id: item.metadata.run_type for item in run_data},
        )
        metrics = {item.metadata.run_id: _original_performance_metrics(item) for item in run_data}
    except (ValueError, TypeError, ArithmeticError) as exc:
        return _PerformanceComparisonRead(
            metadata, ComparabilityStatus.INCOMPATIBLE, [f"原保存權益或指標不可比較：{exc}"], {}, None,
        )
    return _PerformanceComparisonRead(metadata, result.status, reasons, metrics, normalized, result.condition_state)


class _ComparisonDifferenceModel(PandasTableModel):
    def __init__(self, frame: pd.DataFrame, labels: dict[str, str], aliases: dict[str, str]) -> None:
        super().__init__(frame, sort_key=research_sort_key)
        self._labels = labels
        self._aliases = aliases

    def data(self, index, role=Qt.ItemDataRole.DisplayRole):
        if index.isValid():
            row = self._dataframe.iloc[index.row()]
            if role == Qt.ItemDataRole.UserRole:
                return bool(row["differs"])
            if role == Qt.ItemDataRole.BackgroundRole and row["differs"]:
                return QColor(MIDNIGHT_ANALYST.warning).darker(420)
            if role == Qt.ItemDataRole.DisplayRole:
                if index.column() == 0:
                    return self._labels.get(row["parameter"], row["parameter"])
                value = row[self._visible_columns[index.column()]]
                if isinstance(value, CostConflict):
                    return str(value)
                if value is None:
                    return "未知"
        return super().data(index, role)

    def headerData(self, section, orientation, role=Qt.ItemDataRole.DisplayRole):  # noqa: N802
        label = super().headerData(section, orientation, role)
        if orientation == Qt.Orientation.Horizontal and role == Qt.ItemDataRole.DisplayRole:
            return "條件" if label == "parameter" else self._aliases.get(label, label)
        return label


class _ComparisonDifferenceDelegate(QStyledItemDelegate):
    def paint(self, painter, option, index) -> None:
        super().paint(painter, option, index)
        if index.data(Qt.ItemDataRole.UserRole):
            accent = QColor(MIDNIGHT_ANALYST.warning)
            wash = QColor(accent)
            wash.setAlpha(36)
            painter.fillRect(option.rect, wash)
            if index.column() == 0:
                stripe = option.rect.adjusted(0, 0, 3 - option.rect.width(), 0)
                painter.fillRect(stripe, accent)


class RunRegistryCompareWidget(QWidget):
    """顯示 Research Run Registry 的比較入口。"""

    openBacktestRequested = Signal()

    _PERIOD_OBSERVATIONS_PAGE_SIZE = 100

    def __init__(
        self,
        research_run_service: Any,
        *,
        comparison_service: ResearchRunComparisonService | None = None,
        on_open_recommendation_run: Callable[[ResearchRunMetadataDTO], object] | None = None,
        on_compare_period_pair: Callable[
            [ResearchRunMetadataDTO, ResearchRunMetadataDTO], None
        ] | None = None,
        on_period_pair_selection_changed: Callable[[], None] | None = None,
        on_cancel_period_pair: Callable[[], None] | None = None,
        page_size: int = 25,
        parent=None,
    ):
        super().__init__(parent)
        self.research_run_service = research_run_service
        self.comparison_service = comparison_service or ResearchRunComparisonService()
        self.on_open_recommendation_run = on_open_recommendation_run
        self.on_compare_period_pair = on_compare_period_pair
        self.on_period_pair_selection_changed = on_period_pair_selection_changed
        self.on_cancel_period_pair = on_cancel_period_pair
        self.page_size = page_size
        self.current_page = 1
        self._loaded_once = False
        self._request_id = 0
        self._run_list_snapshot_loaded = False
        self._run_list_loading = False
        self._run_list_error = ""
        self._run_list_worker: TaskWorker | None = None
        self._run_list_workers: list[TaskWorker] = []
        self._all_runs: list[ResearchRunMetadataDTO] = []
        self._filtered_runs: list[ResearchRunMetadataDTO] = []
        self._run_aliases: dict[str, str] = {}
        self._run_display_names: dict[str, str] = {}
        self._selected_run_ids: list[str] = []
        self._last_compared_runs: list[ResearchRunMetadataDTO] = []
        self._comparison_generation = 0
        self._comparison_request: tuple[ResearchRunMetadataDTO, ...] | None = None
        self._comparison_error_run_ids: tuple[str, ...] = ()
        self._comparison_workers: list[TaskWorker] = []
        self._comparison_worker: TaskWorker | None = None
        self._comparison_closed = False
        self._basket_pending_run_id = ""
        self._rule_worker: TaskWorker | None = None
        self._rule_active_request_id = 0
        self._rule_active_run_id = ""
        self._rule_request_id = 0
        self._rule_closed = False
        self._basic_pair_reader: BasicStrategySavedPairReader | None = None
        self._basic_pair_lookup: ResearchHistoryLookup | None = None
        self._on_open_basic_detail: Callable[[ResearchHistoryResult], None] | None = None
        self._on_basic_pair_invalidated: Callable[[], None] | None = None
        self._basic_pair_worker: TaskWorker | None = None
        self._basic_pair_request_id = 0
        self._basic_pair_selection: tuple[tuple[str, str], ...] | None = None
        self._basic_pair_result: BasicStrategySavedPair | None = None
        self._period_pair_available = False
        self._period_pair_availability_reason = "尚未確認完整期間來源。"
        self._period_pair_busy = False
        self._period_pair_cancel_requested = False
        self._period_pair_request_pending = False
        self._period_pair_result: FullPeriodPairReadV1 | None = None
        self._period_pair_selection_snapshot: tuple[tuple[str, str], ...] | None = None
        self.scenario_registry_widget: PortfolioScenarioRegistryWidget | None = None
        self._product_splitter: QSplitter | None = None
        self._setup_ui()

    def use_product_layout(self) -> None:
        """將已保存 run 清單與比較結果並排呈現（窄窗改上下），主操作固定於頂端。"""
        if self.property("strategyLabProductLayout"):
            return
        self.setProperty("strategyLabProductLayout", True)
        layout = self.layout()
        assert isinstance(layout, QVBoxLayout)
        actions = QHBoxLayout()
        actions.addWidget(self.compare_button)
        actions.addWidget(self.refresh_button)
        actions.addStretch(1)

        self._product_selection_actions = QWidget(self)
        self._product_selection_layout = QBoxLayout(QBoxLayout.LeftToRight, self._product_selection_actions)
        self._product_selection_layout.setContentsMargins(0, 0, 0, 0)
        for button in (self.clear_selection_button, self.rule_result_button, self.open_recommendation_button):
            self._product_selection_layout.addWidget(button)
        self._product_selection_layout.addStretch(1)
        self._product_selection_actions.hide()

        left_pane = QWidget(self)
        left_layout = QVBoxLayout(left_pane)
        left_layout.setContentsMargins(0, 0, 4, 0)
        left_layout.setSpacing(8)
        for item_layout in (self._basic_pair_row, self._filter_grid):
            layout.removeItem(item_layout)
            left_layout.addLayout(item_layout)
        for widget in (
            self._list_group,
            self.signal_comparison_section,
            self.basic_pair_group,
            self.period_pair_result_group,
        ):
            layout.removeWidget(widget)
            left_layout.addWidget(widget)
        left_layout.setStretchFactor(self._list_group, 1)

        right_pane = QWidget(self)
        right_layout = QVBoxLayout(right_pane)
        right_layout.setContentsMargins(4, 0, 0, 0)
        right_layout.setSpacing(8)
        layout.removeWidget(self.comparison_results_container)
        right_layout.addWidget(self.comparison_results_container)
        right_layout.addStretch(1)

        self._left_pane = left_pane
        self._right_pane = right_pane
        self.run_list.setMinimumHeight(140)
        splitter = QSplitter(
            Qt.Orientation.Vertical if self.width() < 900 else Qt.Orientation.Horizontal,
            self,
        )
        splitter.setObjectName("runCompareProductSplitter")
        splitter.setChildrenCollapsible(False)
        splitter.addWidget(left_pane)
        splitter.addWidget(right_pane)
        splitter.setStretchFactor(0, 2)
        splitter.setStretchFactor(1, 3)
        splitter.setSizes([380, 620])
        self._product_splitter = splitter

        layout.removeWidget(self.comparability_badge)
        layout.removeWidget(self.empty_registry_panel)
        layout.insertLayout(0, actions)
        layout.insertWidget(1, self.comparability_badge)
        layout.insertWidget(2, self.empty_registry_panel)
        layout.insertWidget(3, self._product_selection_actions)
        layout.insertWidget(4, splitter, 1)
        self.comparability_badge.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Maximum)
        self.empty_registry_panel.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Maximum)
        self._product_empty_space = QWidget(self)
        layout.addWidget(self._product_empty_space, 1)
        self.purpose_banner.hide()
        self._sync_product_splitter_layout()

    def _sync_product_splitter_layout(self) -> None:
        splitter = self._product_splitter
        if splitter is None:
            return
        vertical = self.width() < 1024
        actions_direction = QBoxLayout.TopToBottom if self.width() < 520 else QBoxLayout.LeftToRight
        self._product_selection_layout.setDirection(actions_direction)
        self._empty_registry_layout.setDirection(actions_direction)
        has_results = not self.comparison_results_container.isHidden()
        registry_empty = not self.empty_registry_panel.isHidden() and not self._all_runs
        self._product_empty_space.setVisible(registry_empty and not has_results)
        self.comparability_badge.setVisible(not registry_empty or has_results)
        self.compare_button.setVisible(not registry_empty)
        self._left_pane.setVisible(not registry_empty)
        self._right_pane.setVisible(has_results)
        self._list_group.setVisible(bool(self._filtered_runs))
        splitter.setVisible(not registry_empty or has_results)
        target = Qt.Orientation.Vertical if vertical else Qt.Orientation.Horizontal
        if splitter.orientation() != target:
            splitter.setOrientation(target)
        show_results_first = vertical and has_results
        first_widget = self._right_pane if show_results_first else self._left_pane
        second_widget = self._left_pane if show_results_first else self._right_pane
        if splitter.widget(0) is not first_widget:
            splitter.insertWidget(0, first_widget)
            splitter.insertWidget(1, second_widget)
        if has_results and not registry_empty:
            splitter.setSizes([240, 120] if vertical else [380, 620])

    def resizeEvent(self, event) -> None:  # noqa: N802 - Qt override
        super().resizeEvent(event)
        self._sync_product_splitter_layout()

    def configure_scenario_registry(self, workspace: PortfolioResearchScenarioWorkspace,
                                    on_open: Callable[[object], None]) -> None:
        """同一 Registry 的配置研究型別區；不送入回測比較或 promote。"""
        if self.scenario_registry_widget is not None:
            return
        from ui_qt.widgets.portfolio_scenario_registry_widget import PortfolioScenarioRegistryWidget
        widget = PortfolioScenarioRegistryWidget(workspace, parent=self)
        widget.openRequested.connect(on_open)
        self.scenario_registry_widget = widget
        self.layout().insertWidget(1, widget)

    def configure_basic_pair(
        self,
        reader: BasicStrategySavedPairReader,
        lookup: ResearchHistoryLookup,
        on_open_detail: Callable[[ResearchHistoryResult], None],
        on_invalidated: Callable[[], None],
    ) -> None:
        """接入原歷史 reader；只用所選兩筆保存來源。"""
        self._basic_pair_reader = reader
        self._basic_pair_lookup = lookup
        self._on_open_basic_detail = on_open_detail
        self._on_basic_pair_invalidated = on_invalidated
        self._update_compare_button_state()

    def _setup_ui(self) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(5, 5, 5, 5)
        layout.setSpacing(8)

        self.page_header = PageHeader(
            "研究比較與升級",
            info_topic="run_registry_compare",
            parent=self,
        )
        layout.addWidget(self.page_header)

        self.purpose_banner = QLabel(
            "研究 Registry：正式研究 run 比較與 promotion evidence 入口；"
            "比較只讀原保存數值；資料條件相同不代表歷史績效／PIT 可評，也不會補算或遷移。"
        )
        self.purpose_banner.setWordWrap(True)
        self.purpose_banner.setAccessibleName("研究 Registry 目的說明")
        self.purpose_banner.setToolTip("正式研究 evidence 入口；比較與 promotion 是不同判斷")
        self.purpose_banner.setStyleSheet(
            f"padding: 8px; color: {MIDNIGHT_ANALYST.text_secondary}; background: {MIDNIGHT_ANALYST.surface_2}; "
            f"border: 1px solid {MIDNIGHT_ANALYST.border}; border-left: 4px solid {MIDNIGHT_ANALYST.info};"
        )
        layout.addWidget(self.purpose_banner)

        self.compare_basic_pair_button = QPushButton("對照兩個基本策略")
        self.compare_basic_pair_button.setToolTip(
            "各選一筆已保存的穩健與積極策略；先核對相同股票、期間、資料、撮合與成本。"
        )
        self.compare_basic_pair_button.clicked.connect(self.compare_selected_basic_pair)
        self.compare_basic_pair_button.setEnabled(False)
        self.compare_basic_pair_button.setMaximumWidth(220)
        basic_pair_row = QHBoxLayout()
        self._basic_pair_row = basic_pair_row
        basic_pair_row.addWidget(self.compare_basic_pair_button)
        basic_pair_hint = QLabel("穩健與積極各一筆 → 核對原來源 → 看保存數值與原明細")
        basic_pair_hint.setWordWrap(True)
        basic_pair_hint.setStyleSheet(f"color: {MIDNIGHT_ANALYST.text_secondary};")
        basic_pair_row.addWidget(basic_pair_hint, 1)
        self.open_basic_stable_button = QPushButton("查看穩健原明細")
        self.open_basic_stable_button.setMaximumWidth(220)
        self.open_basic_stable_button.clicked.connect(
            lambda: self.open_basic_pair_detail("stable_conservative_v1")
        )
        self.open_basic_stable_button.setEnabled(False)
        self.open_basic_momentum_button = QPushButton("查看積極原明細")
        self.open_basic_momentum_button.setMaximumWidth(220)
        self.open_basic_momentum_button.clicked.connect(
            lambda: self.open_basic_pair_detail("momentum_aggressive_v1")
        )
        self.open_basic_momentum_button.setEnabled(False)
        layout.addLayout(basic_pair_row)

        filter_grid = QGridLayout()
        self._filter_grid = filter_grid
        filter_grid.setColumnStretch(1, 1)
        filter_grid.setColumnStretch(3, 1)
        filter_grid.addWidget(QLabel("類型"), 0, 0)
        self.run_type_filter = QComboBox()
        self.run_type_filter.addItem("全部", "")
        self.run_type_filter.addItem(RUN_TYPE_LABELS["single_backtest"], "single_backtest")
        self.run_type_filter.addItem(
            RUN_TYPE_LABELS["batch_backtest_stock"], "batch_backtest_stock"
        )
        self.run_type_filter.addItem(
            RUN_TYPE_LABELS["fixed_basket_stock"], "fixed_basket_stock"
        )
        self.run_type_filter.addItem(
            RUN_TYPE_LABELS["recommendation_portfolio"],
            "recommendation_portfolio",
        )
        self.run_type_filter.currentTextChanged.connect(self._on_run_filter_changed)
        filter_grid.addWidget(self.run_type_filter, 0, 1)

        filter_grid.addWidget(QLabel("策略"), 0, 2)
        self.strategy_filter = QLineEdit()
        self.strategy_filter.setClearButtonEnabled(True)
        self.strategy_filter.setPlaceholderText("strategy_id")
        self.strategy_filter.textChanged.connect(self._on_run_filter_changed)
        filter_grid.addWidget(self.strategy_filter, 0, 3)

        filter_grid.addWidget(QLabel("標籤"), 1, 0)
        self.tag_filter = QLineEdit()
        self.tag_filter.setClearButtonEnabled(True)
        self.tag_filter.setPlaceholderText("tag")
        self.tag_filter.textChanged.connect(self._on_run_filter_changed)
        filter_grid.addWidget(self.tag_filter, 1, 1)

        self.refresh_button = QPushButton("重新整理")
        self.refresh_button.clicked.connect(self.refresh_runs_async)
        filter_grid.addWidget(self.refresh_button, 1, 2)
        self.run_list_status_label = QLabel("尚未載入")
        self.run_list_status_label.setAccessibleName("Research Runs 清單狀態")
        self.run_list_status_label.setAccessibleDescription(
            "顯示 Research Registry 載入或刷新狀態，以及目前本地篩選符合的 run 筆數。"
        )
        self.run_list_status_label.setToolTip(
            "類型、策略與標籤只篩選已載入的清單；按重新整理才重新讀取 Registry。"
        )
        self.run_list_status_label.setWordWrap(True)
        filter_grid.addWidget(self.run_list_status_label, 1, 3)
        layout.addLayout(filter_grid)

        list_group = QGroupBox("Research Runs 清單")
        self._list_group = list_group
        list_layout = QVBoxLayout(list_group)
        self.run_list = QListWidget()
        self.run_list.setSelectionMode(QListWidget.ExtendedSelection)
        self.run_list.setMinimumHeight(240)
        self.run_list.setSpacing(2)
        self.run_list.setToolTip(
            "可用 Ctrl（macOS 為 Command）點擊多選；選取會跨頁保留，最多 5 筆。"
        )
        self.run_list.itemSelectionChanged.connect(self._on_visible_selection_changed)
        ensure_visible_rows(self.run_list, 5)
        list_layout.addWidget(self.run_list)

        selection_row = QHBoxLayout()
        self.selection_hint_label = QLabel(
            "已選 0 / 5；比較績效／權益後顯示結果。逐日訊號與基本策略對照在下方選用區。"
        )
        self.selection_hint_label.setWordWrap(True)
        self.selection_hint_label.setStyleSheet(
            f"color: {MIDNIGHT_ANALYST.text_secondary};"
        )
        selection_row.addWidget(self.selection_hint_label, stretch=1)
        self.clear_selection_button = QPushButton("清除選取")
        self.clear_selection_button.setToolTip("清除所有頁面已選取的 research run。")
        self.clear_selection_button.clicked.connect(self.clear_selection)
        selection_row.addWidget(self.clear_selection_button)
        list_layout.addLayout(selection_row)

        self.selection_preview_label = QLabel()
        self.selection_preview_label.setTextFormat(Qt.TextFormat.PlainText)
        self.selection_preview_label.setWordWrap(True)
        self.selection_preview_label.setAccessibleName("目前選取與上次比較身份狀態")
        self.selection_preview_label.setStyleSheet(
            f"color: {MIDNIGHT_ANALYST.text_secondary};"
        )
        self.selection_preview_label.hide()
        list_layout.addWidget(self.selection_preview_label)

        page_row = QGridLayout()
        page_row.setColumnStretch(1, 1)
        self.prev_page_btn = QPushButton("上一頁")
        self.prev_page_btn.clicked.connect(self.previous_page)
        page_row.addWidget(self.prev_page_btn, 0, 0)
        self.page_label = QLabel("第 0 / 0 頁")
        page_row.addWidget(self.page_label, 0, 1)
        self.next_page_btn = QPushButton("下一頁")
        self.next_page_btn.clicked.connect(self.next_page)
        page_row.addWidget(self.next_page_btn, 0, 2)
        self.compare_button = QPushButton("比較績效／權益")
        self.compare_button.setProperty("variant", "primary")
        self.compare_button.setToolTip(
            "選 2 至 5 筆已保存 run，比較績效摘要與標準化權益。需有完整研究及可讀權益；"
            "資料指紋、成交假設或部位 sizing 模式不同會判為不相容；單股 run 的股票、日期或成本不同也會停止績效混排。"
            "這不是逐日訊號對照。"
        )
        self.compare_button.clicked.connect(self.compare_selected_runs)
        self.compare_button.setEnabled(False)
        page_row.addWidget(self.compare_button, 1, 0)
        self.open_recommendation_button = QPushButton("開啟推薦回放")
        self.open_recommendation_button.setToolTip(
            "只開啟一筆已保存的推薦回放 DTO；不會重新執行回測。"
        )
        self.open_recommendation_button.clicked.connect(
            self.open_selected_recommendation_run
        )
        self.open_recommendation_button.setEnabled(False)
        page_row.addWidget(self.open_recommendation_button, 1, 1)
        self.rule_result_button = QPushButton("查看單筆結果與規則")
        self.rule_result_button.setToolTip("背景核對已保存來源；不重跑回測或替來源補版本／成本。")
        self.rule_result_button.clicked.connect(self.open_selected_rule_result)
        self.rule_result_button.setEnabled(False)
        page_row.addWidget(self.rule_result_button, 1, 2)
        list_layout.addLayout(page_row)
        period_pair_row = QHBoxLayout()
        self.compare_period_pair_button = QPushButton("比較完整期間")
        self.compare_period_pair_button.setToolTip("只讀取兩筆已選取推薦回放的完整期間診斷。")
        self.compare_period_pair_button.clicked.connect(self.compare_selected_period_pair)
        self.compare_period_pair_button.setEnabled(False)
        period_pair_row.addWidget(self.compare_period_pair_button)
        self.period_pair_selection_status_label = QLabel("請選取兩筆不同的推薦回放。")
        self.period_pair_selection_status_label.setWordWrap(True)
        self.period_pair_selection_status_label.setStyleSheet(
            f"color: {MIDNIGHT_ANALYST.text_secondary};"
        )
        period_pair_row.addWidget(self.period_pair_selection_status_label, stretch=1)
        list_layout.addLayout(period_pair_row)
        self.rule_result_status = QLabel("")
        self.rule_result_status.setWordWrap(True)
        list_layout.addWidget(self.rule_result_status)
        layout.addWidget(list_group, stretch=1)
        from ui_qt.widgets.saved_strategy_signal_compare_widget import SavedStrategySignalCompareWidget
        self.signal_comparison = SavedStrategySignalCompareWidget(self.research_run_service, self)
        self.signal_comparison_section = CollapsibleSectionPanel(
            "逐日策略訊號對照（選用；原保存訊號只讀）", collapsed=True
        )
        self.signal_comparison_section.content_layout.addWidget(self.signal_comparison)
        layout.addWidget(self.signal_comparison_section)

        self.basic_pair_group = CollapsibleSectionPanel(
            "兩個基本策略｜對照結果與來源明細（選用）", collapsed=True
        )
        basic_layout = self.basic_pair_group.content_layout
        self.basic_pair_status = QLabel("各選一筆穩健與積極策略，按「對照兩個基本策略」。")
        self.basic_pair_status.setWordWrap(True)
        self.basic_pair_status.setTextInteractionFlags(Qt.TextSelectableByMouse)
        basic_layout.addWidget(self.basic_pair_status)
        basic_actions = QHBoxLayout()
        basic_actions.addWidget(self.open_basic_stable_button)
        basic_actions.addWidget(self.open_basic_momentum_button)
        basic_actions.addStretch(1)
        basic_layout.addLayout(basic_actions)
        self.basic_pair_metrics = QTableWidget()
        self.basic_pair_metrics.setColumnCount(3)
        self.basic_pair_metrics.setHorizontalHeaderLabels(["原保存欄位", "穩健", "積極"])
        self.basic_pair_metrics.setEditTriggers(QTableWidget.NoEditTriggers)
        self.basic_pair_metrics.setMinimumHeight(180)
        apply_financial_table_style(self.basic_pair_metrics)
        self.basic_pair_metrics.verticalHeader().hide()
        self.basic_pair_metrics.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.ResizeToContents)
        for column in (1, 2):
            self.basic_pair_metrics.horizontalHeader().setSectionResizeMode(column, QHeaderView.ResizeMode.Stretch)
        self.basic_pair_metrics.hide()
        basic_layout.addWidget(self.basic_pair_metrics)
        self.basic_pair_sources = CollapsibleSectionPanel("完整來源與原假設", collapsed=True)
        compact_comparison_audit(self.basic_pair_sources)
        self.basic_pair_source_text = QTextBrowser()
        self.basic_pair_source_text.setWordWrapMode(QTextOption.WrapMode.WrapAnywhere)
        self.basic_pair_source_text.setMinimumHeight(140)
        self.basic_pair_source_text.setMaximumHeight(320)
        self.basic_pair_sources.content_layout.addWidget(self.basic_pair_source_text)
        self.basic_pair_sources.hide()
        basic_layout.addWidget(self.basic_pair_sources)
        layout.addWidget(self.basic_pair_group)

        self.period_pair_result_group = QGroupBox("完整期間比較結果")
        period_pair_layout = QVBoxLayout(self.period_pair_result_group)
        self.period_pair_status_label = self._new_summary_label("")
        self.period_pair_result_label = self._new_summary_label("")
        self.period_pair_result_label.setTextInteractionFlags(Qt.TextSelectableByMouse)
        period_pair_layout.addWidget(self.period_pair_status_label)
        period_pair_layout.addWidget(self.period_pair_result_label)
        self.period_observations_summary_label = self._new_summary_label("")
        self.period_observations_summary_label.setTextInteractionFlags(
            Qt.TextSelectableByMouse
        )
        self.period_observations_summary_label.hide()
        period_pair_layout.addWidget(self.period_observations_summary_label)
        self.period_observations_table = QTableWidget()
        self.period_observations_table.setColumnCount(13)
        self.period_observations_table.setHorizontalHeaderLabels(
            [
                "日期",
                "左側股票",
                "左側現金",
                "左側持倉估值",
                "左側權益",
                "左側已實現 P&L",
                "左側未實現 P&L",
                "右側股票",
                "右側現金",
                "右側持倉估值",
                "右側權益",
                "右側已實現 P&L",
                "右側未實現 P&L",
            ]
        )
        self.period_observations_table.setEditTriggers(QTableWidget.NoEditTriggers)
        self.period_observations_table.setSelectionBehavior(QTableWidget.SelectRows)
        self.period_observations_table.verticalHeader().setVisible(False)
        self.period_observations_table.setAlternatingRowColors(True)
        self.period_observations_table.setWordWrap(False)
        self.period_observations_table.setMinimumHeight(180)
        self.period_observations_table.setMaximumHeight(420)
        period_obs_header = self.period_observations_table.horizontalHeader()
        period_obs_header.setSectionResizeMode(QHeaderView.Interactive)
        period_obs_header.setDefaultSectionSize(95)
        period_obs_header.setSectionResizeMode(0, QHeaderView.ResizeToContents)
        apply_financial_table_style(self.period_observations_table)
        self.period_observations_table.hide()
        period_pair_layout.addWidget(self.period_observations_table)
        period_observations_actions = QHBoxLayout()
        self.period_observations_prev_button = QPushButton("上一頁原觀測")
        self.period_observations_prev_button.clicked.connect(
            self._previous_period_observations_page
        )
        self.period_observations_prev_button.hide()
        period_observations_actions.addWidget(self.period_observations_prev_button)
        self.period_observations_page_label = QLabel("")
        self.period_observations_page_label.setWordWrap(True)
        self.period_observations_page_label.setTextInteractionFlags(
            Qt.TextSelectableByMouse
        )
        self.period_observations_page_label.hide()
        period_observations_actions.addWidget(
            self.period_observations_page_label, stretch=1
        )
        self.period_observations_next_button = QPushButton("下一頁原觀測")
        self.period_observations_next_button.clicked.connect(
            self._next_period_observations_page
        )
        self.period_observations_next_button.hide()
        period_observations_actions.addWidget(self.period_observations_next_button)
        period_pair_layout.addLayout(period_observations_actions)
        self._period_observations_page = 0
        self._period_observation_dates: tuple[str, ...] = ()
        period_pair_actions = QHBoxLayout()
        self.cancel_period_pair_button = QPushButton("取消完整期間讀取")
        self.cancel_period_pair_button.clicked.connect(self._request_period_pair_cancel)
        self.cancel_period_pair_button.setEnabled(False)
        period_pair_actions.addWidget(self.cancel_period_pair_button)
        period_pair_actions.addStretch()
        self.return_to_selected_runs_button = QPushButton("返回所選 run")
        self.return_to_selected_runs_button.clicked.connect(self._return_to_selected_runs)
        self.return_to_selected_runs_button.hide()
        period_pair_actions.addWidget(self.return_to_selected_runs_button)
        period_pair_layout.addLayout(period_pair_actions)
        self.period_pair_result_group.hide()
        layout.addWidget(self.period_pair_result_group)

        self.comparability_badge = QLabel("尚未比較")
        self.comparability_badge.setAlignment(Qt.AlignLeft | Qt.AlignVCenter)
        self.comparability_badge.setFont(QFont("Segoe UI", 10, QFont.Bold))
        self.comparability_badge.setWordWrap(True)
        self._style_comparability_badge(MIDNIGHT_ANALYST.text_muted)
        layout.addWidget(self.comparability_badge)
        self.empty_registry_panel = QFrame()
        self.empty_registry_panel.setObjectName("runRegistryEmptyCard")
        self.empty_registry_panel.setStyleSheet(
            f"QFrame#runRegistryEmptyCard {{ background: {MIDNIGHT_ANALYST.surface_2}; "
            f"border: 1px solid {MIDNIGHT_ANALYST.border}; "
            f"border-radius: {MIDNIGHT_ANALYST.radius_panel}px; padding: 14px; }}"
        )
        empty_layout = self._empty_registry_layout = QBoxLayout(QBoxLayout.TopToBottom, self.empty_registry_panel)
        empty_layout.setContentsMargins(12, 10, 12, 10)
        empty_layout.setSpacing(8)
        self.empty_registry_label = QLabel()
        self.empty_registry_label.setWordWrap(True)
        self.empty_registry_label.setStyleSheet(f"color: {MIDNIGHT_ANALYST.text_secondary}; font-size: 10pt; border: none;")
        empty_layout.addWidget(self.empty_registry_label, 1)
        self.open_backtest_button = QPushButton("前往回測分析")
        self.open_backtest_button.clicked.connect(self.openBacktestRequested.emit)
        empty_layout.addWidget(self.open_backtest_button)
        self.clear_filters_button = QPushButton("清除篩選")
        self.clear_filters_button.clicked.connect(self._clear_run_filters)
        empty_layout.addWidget(self.clear_filters_button)
        self.empty_registry_panel.hide()
        layout.addWidget(self.empty_registry_panel)
        self.selected_runs_label = QLabel("尚未選取比較 run。")
        self.selected_runs_label.setWordWrap(True)
        self.selected_runs_label.setTextInteractionFlags(Qt.TextSelectableByMouse)
        self.selected_runs_label.setStyleSheet(
            f"background: {MIDNIGHT_ANALYST.surface_1}; color: {MIDNIGHT_ANALYST.text_secondary}; "
            f"border: 1px solid {MIDNIGHT_ANALYST.border}; "
            f"border-radius: {MIDNIGHT_ANALYST.radius_panel}px; padding: 8px 10px;"
        )
        self.selected_runs_label.hide()

        self.params_diff_table = self._new_table()
        self.params_diff_table.setItemDelegate(_ComparisonDifferenceDelegate(self.params_diff_table))
        self.params_diff_table.verticalHeader().hide()
        self.metrics_table = self._new_table()
        self.regime_table = self._new_table()
        self.benchmark_table = self._new_table()
        for table in (
            self.params_diff_table,
            self.metrics_table,
            self.regime_table,
            self.benchmark_table,
        ):
            table.hide()

        comparison_results_container = QWidget()
        comparison_results_layout = QVBoxLayout(comparison_results_container)
        self._comparison_results_layout = comparison_results_layout
        comparison_results_layout.setContentsMargins(0, 0, 0, 0)
        comparison_results_layout.setSpacing(8)
        comparison_results_layout.addWidget(self.selected_runs_label)
        self.comparison_jump_bar = QWidget(comparison_results_container)
        self.comparison_jump_bar.setObjectName("runCompareResultNavigation")
        jump_layout = QHBoxLayout(self.comparison_jump_bar)
        jump_layout.setContentsMargins(0, 0, 0, 0)
        jump_layout.setSpacing(6)
        self.chart_jump = QPushButton("權益與共同期間", self.comparison_jump_bar)
        self.metrics_jump = QPushButton("原績效", self.comparison_jump_bar)
        self.conditions_jump = QPushButton("條件差異", self.comparison_jump_bar)
        for button in (self.chart_jump, self.metrics_jump, self.conditions_jump):
            button.setProperty("variant", "secondary")
            jump_layout.addWidget(button)
        jump_layout.addStretch(1)
        comparison_results_layout.addWidget(self.comparison_jump_bar)
        difference_group = self._wrap_table("原條件差異（標亮有差異的欄位）", self.params_diff_table)
        self.difference_group = difference_group
        difference_group.hide()
        comparison_results_layout.addWidget(difference_group)

        summary_grid = QGridLayout()
        summary_grid.setSpacing(10)
        self.params_summary_label = self._new_summary_label("尚未比較。選擇 2 至 5 筆 run 後，這裡會只列出有差異的參數。")
        self.metrics_summary_label = self._new_summary_label("尚未比較。比較後會以 A / B / C 欄位對照主要績效指標。")
        self.metrics_summary_table = self._new_summary_table()
        self.metrics_summary_table.hide()
        self.regime_summary_label = self._new_summary_label("尚未比較。比較後會摘要各 run 的市場 Regime 分布。")
        self.benchmark_summary_label = self._new_summary_label("尚未比較。比較後會摘要 Benchmark / excess return 等基準資訊。")
        self.original_metrics_group = self._wrap_summary(
            "原績效指標", self.metrics_summary_label, self.metrics_summary_table
        )
        comparison_results_layout.addWidget(self.original_metrics_group)
        summary_grid.addWidget(self._wrap_summary("參數差異", self.params_summary_label), 1, 0)
        summary_grid.addWidget(self._wrap_summary("Benchmark 基準", self.benchmark_summary_label), 1, 1)
        summary_grid.addWidget(self._wrap_summary("市場 Regime", self.regime_summary_label), 2, 0, 1, 2)
        summary_grid.setColumnStretch(0, 1)
        summary_grid.setColumnStretch(1, 1)
        comparison_results_layout.addLayout(summary_grid, stretch=2)

        hidden_tables = QWidget()
        hidden_layout = QHBoxLayout(hidden_tables)
        hidden_layout.setContentsMargins(0, 0, 0, 0)
        hidden_layout.setSpacing(0)
        hidden_layout.addWidget(self.metrics_table)
        hidden_layout.addWidget(self.regime_table)
        hidden_layout.addWidget(self.benchmark_table)
        hidden_tables.hide()
        layout.addWidget(hidden_tables)

        self.normalized_equity_table = self._new_table()
        self.normalized_equity_chart = _NormalizedEquityChart()
        normalized_group = QGroupBox("標準化權益")
        self._normalized_group = normalized_group
        normalized_layout = QVBoxLayout(normalized_group)
        self.normalized_equity_empty_label = QLabel(
            "尚未觸發比較。\n"
            "操作方式：在上方清單選 2 至 5 筆 run，按「比較績效／權益」。\n"
            "顯示條件：研究須完整、權益曲線可讀且有共同日期；第一個共同日期會標準化為 10000。"
            "逐日策略訊號是下方另一項只讀檢視，仍要求原保存規則／訊號綁定相同股票、日期與價量內容；"
            "本處不相容不保證訊號可對照，缺件或不一致時該入口也會拒絕。"
        )
        self.normalized_equity_empty_label.setWordWrap(True)
        self.normalized_equity_empty_label.setStyleSheet(
            f"background: {MIDNIGHT_ANALYST.surface_2}; color: {MIDNIGHT_ANALYST.text_secondary}; "
            f"border: 1px solid {MIDNIGHT_ANALYST.border}; "
            f"border-radius: {MIDNIGHT_ANALYST.radius_panel}px; padding: 10px; line-height: 145%;"
        )
        normalized_layout.addWidget(self.normalized_equity_empty_label)
        normalized_layout.addWidget(self.normalized_equity_chart)
        normalized_layout.addWidget(self.normalized_equity_table)
        self.normalized_equity_table.hide()
        comparison_results_layout.addWidget(normalized_group, stretch=1)
        self.chart_jump.clicked.connect(lambda: self._focus_comparison_result(self._normalized_group))
        self.metrics_jump.clicked.connect(lambda: self._focus_comparison_result(self.original_metrics_group))
        self.conditions_jump.clicked.connect(lambda: self._focus_comparison_result(self.difference_group))
        self.comparison_results_container = comparison_results_container
        self.comparison_results_container.hide()
        layout.addWidget(self.comparison_results_container)

    def _focus_comparison_result(self, target: QWidget) -> None:
        """定位本次比較中的現有結果，不觸發新查詢或變更選擇。"""
        if target.isHidden():
            return
        parent = target.parentWidget()
        while parent is not None:
            if isinstance(parent, QScrollArea):
                parent.ensureWidgetVisible(target, 12, 24)
            parent = parent.parentWidget()
        target.setFocus(Qt.FocusReason.ShortcutFocusReason)

    def showEvent(self, event) -> None:  # noqa: N802 - Qt override
        if event is not None:
            super().showEvent(event)
        if self._loaded_once:
            return
        self._loaded_once = True
        self.refresh_runs_async()

    def hideEvent(self, event) -> None:  # noqa: N802 - Qt override
        self.cancel_pending_comparison()
        self._update_compare_button_state()
        super().hideEvent(event)

    def refresh_runs(self) -> None:
        """保留同步讀取相容入口；互動操作使用 refresh_runs_async。"""
        self._cancel_active_run_list_worker()
        request_id = self.begin_run_list_request()
        self._run_list_loading = True
        self._run_list_error = ""
        self._update_run_list_status()
        try:
            runs = self.research_run_service.list_runs(include_archived=False)
        except Exception as exc:
            self._on_run_list_error(request_id, str(exc))
            raise
        self.apply_run_list_response(request_id, runs)

    def refresh_runs_async(self, *_args: object) -> None:
        """在背景讀取 Registry，讓首次開啟與手動刷新不阻塞 Qt 主執行緒。"""
        from ui_qt.workers.task_worker import TaskWorker

        self._cancel_active_run_list_worker()
        request_id = self.begin_run_list_request()
        self._run_list_loading = True
        self._run_list_error = ""
        self._update_run_list_status()

        worker = TaskWorker(
            lambda: self.research_run_service.list_runs(include_archived=False)
        )
        self._run_list_worker = worker
        self._run_list_workers.append(worker)
        worker.finished.connect(
            lambda runs, rid=request_id: self.apply_run_list_response(rid, runs)
        )
        worker.error.connect(
            lambda message, rid=request_id: self._on_run_list_error(rid, message)
        )
        worker.cancelled.connect(
            lambda rid=request_id: self._on_run_list_cancelled(rid)
        )
        worker.native_thread_finished.connect(self._on_run_list_worker_finished)
        worker.native_thread_finished.connect(worker.deleteLater)
        worker.start()

    def _cancel_active_run_list_worker(self) -> None:
        worker = self._run_list_worker
        if worker is not None:
            worker.cancel(cooperative=True, wait=False)

    def _on_run_filter_changed(self, *_args: object) -> None:
        self._apply_filters_and_render()

    def _update_run_list_status(self) -> None:
        total = len(self._all_runs)
        matched = len(self._filtered_runs)
        if self._run_list_loading:
            if self._run_list_snapshot_loaded:
                text = f"重新整理中；保留 {total} 筆（目前符合 {matched} 筆）"
            else:
                text = "Research Registry 載入中…"
        elif self._run_list_error:
            if self._run_list_snapshot_loaded:
                text = f"更新失敗；保留 {total} 筆（目前符合 {matched} 筆）"
            else:
                text = "載入失敗；按「重新整理」重試"
        elif self._run_list_snapshot_loaded:
            text = f"已載入 {total} 筆；目前符合 {matched} 筆"
        else:
            text = "尚未載入"
        self.run_list_status_label.setText(text)
        self.run_list_status_label.setToolTip(
            "類型、策略與標籤只篩選已載入的清單；按重新整理才重新讀取 Registry。"
            + (f"\n讀取錯誤：{self._run_list_error}" if self._run_list_error else "")
        )

    def _on_run_list_error(self, request_id: int, message: str) -> None:
        if request_id != self._request_id:
            return
        self._run_list_loading = False
        self._run_list_error = str(message).strip() or "未知錯誤"
        self._update_run_list_status()

    def _on_run_list_cancelled(self, request_id: int) -> None:
        if request_id != self._request_id:
            return
        self._run_list_loading = False
        self._run_list_error = "清單讀取已取消。"
        self._update_run_list_status()

    def _on_run_list_worker_finished(self) -> None:
        from ui_qt.workers.task_worker import TaskWorker

        worker = self.sender()
        if not isinstance(worker, TaskWorker):
            return
        if worker in self._run_list_workers:
            self._run_list_workers.remove(worker)
        if worker is self._run_list_worker:
            self._run_list_worker = None

    def begin_run_list_request(self) -> int:
        self._request_id += 1
        self.empty_registry_panel.hide()
        self._sync_product_splitter_layout()
        return self._request_id

    def apply_run_list_response(
        self, request_id: int, runs: list[ResearchRunMetadataDTO]
    ) -> None:
        if request_id != self._request_id:
            return
        self._run_list_snapshot_loaded = True
        self._run_list_loading = False
        self._run_list_error = ""
        self._all_runs = list(runs)
        available_ids = {run.run_id for run in self._all_runs}
        self._selected_run_ids = [
            run_id for run_id in self._selected_run_ids if run_id in available_ids
        ]
        self.current_page = 1
        self._apply_filters_and_render()
        if self._basket_pending_run_id:
            pending = self._basket_pending_run_id
            self._basket_pending_run_id = ""
            if not self._select_basket_run(pending):
                self.selection_hint_label.setText("找不到指定的保存 run，請重新整理後核對保存 ID。")

    def next_page(self) -> None:
        total_pages = self._total_pages()
        if self.current_page < total_pages:
            self.current_page += 1
            self._render_run_list()

    def previous_page(self) -> None:
        if self.current_page > 1:
            self.current_page -= 1
            self._render_run_list()

    def selected_run_ids(self) -> list[str]:
        selected = set(self._selected_run_ids)
        return [run.run_id for run in self._filtered_runs if run.run_id in selected][:5]

    def add_run_to_basket(self, run_id: str) -> None:
        if not self._select_basket_run(run_id):
            self._basket_pending_run_id = run_id
            if not self._run_list_loading:
                self.refresh_runs_async()

    def _select_basket_run(self, run_id: str) -> bool:
        if not any(run.run_id == run_id for run in self._all_runs):
            return False
        if not any(run.run_id == run_id for run in self._filtered_runs):
            with QSignalBlocker(self.run_type_filter), QSignalBlocker(self.strategy_filter), QSignalBlocker(self.tag_filter):
                self.run_type_filter.setCurrentIndex(0)
                self.strategy_filter.clear()
                self.tag_filter.clear()
            self._apply_filters_and_render()
        replaced = run_id not in self._selected_run_ids and len(self._selected_run_ids) == 5
        self._selected_run_ids = [run_id, *(value for value in self._selected_run_ids if value != run_id)][:5]
        index = next(index for index, run in enumerate(self._filtered_runs) if run.run_id == run_id)
        self.current_page = index // self.page_size + 1
        self._clear_basic_pair_if_selection_changed()
        self.cancel_pending_comparison()
        self._clear_performance_result()
        self._render_run_list()
        self._sync_period_pair_selection()
        self.run_list.scrollToItem(self.run_list.item(index % self.page_size))
        if replaced:
            self.selection_hint_label.setText("已加入當次 run；比較籃滿 5 筆時替換最後一筆選取。")
        return True

    def clear_selection(self) -> None:
        self._selected_run_ids = []
        self._rule_request_id += 1
        self._clear_basic_pair_result()
        blocker = QSignalBlocker(self.run_list)
        try:
            self.run_list.clearSelection()
        finally:
            del blocker
        self._sync_period_pair_selection()
        self._sync_run_list_check_prefixes()
        self._update_compare_button_state()

    def _on_visible_selection_changed(self) -> None:
        """把目前頁面選取同步回全域，避免翻頁遺失選取。"""
        page_ids = {
            str(self.run_list.item(index).data(Qt.ItemDataRole.UserRole))
            for index in range(self.run_list.count())
        }
        visible_selected = {
            str(item.data(Qt.ItemDataRole.UserRole))
            for item in self.run_list.selectedItems()
        }
        selected = set(self._selected_run_ids)
        selected.difference_update(page_ids)
        selected.update(visible_selected)
        ordered = [run.run_id for run in self._filtered_runs if run.run_id in selected]
        if len(ordered) > 5:
            ordered = ordered[:5]
            keep = set(ordered)
            blocker = QSignalBlocker(self.run_list)
            try:
                for index in range(self.run_list.count()):
                    item = self.run_list.item(index)
                    run_id = str(item.data(Qt.ItemDataRole.UserRole))
                    item.setSelected(run_id in keep)
            finally:
                del blocker
        self._selected_run_ids = ordered
        self._rule_request_id += 1
        self._clear_basic_pair_if_selection_changed()
        if self._rule_worker is not None:
            self._rule_worker.cancel()
        self._sync_period_pair_selection()
        self._sync_run_list_check_prefixes()
        self._update_compare_button_state()

    def compare_selected_runs(self) -> None:
        from ui_qt.workers.task_worker import TaskWorker

        selection = self._selected_metadata()
        if len(selection) < 2 or len(selection) > 5:
            QMessageBox.warning(self, "提示", "請選擇 2 至 5 個 research run")
            return
        if self._comparison_closed or self._comparison_workers:
            return
        self._comparison_generation += 1
        generation = self._comparison_generation
        self._comparison_request = selection
        self._clear_performance_result()
        self.comparability_badge.setText("比較載入中｜正在讀取已保存結果")
        self.comparability_badge.setToolTip("")
        self._style_comparability_badge(MIDNIGHT_ANALYST.info)
        self._update_compare_button_state()

        worker = TaskWorker(
            _read_performance_comparison, self.research_run_service,
            self.comparison_service, selection,
        )
        self._comparison_worker = worker
        self._comparison_workers.append(worker)
        worker.finished.connect(lambda value: self._on_comparison_loaded(generation, value))
        worker.error.connect(lambda message: self._on_comparison_error(generation, message))
        worker.cancelled.connect(lambda: self._on_comparison_error(generation, "原保存結果讀取已取消。"))
        worker.native_thread_finished.connect(self._on_comparison_thread_finished)
        worker.native_thread_finished.connect(worker.deleteLater)
        worker.start()

    def _selected_metadata(self) -> tuple[ResearchRunMetadataDTO, ...]:
        run_ids = set(self.selected_run_ids())
        return tuple(run for run in self._filtered_runs if run.run_id in run_ids)

    def _comparison_selection_matches(self) -> bool:
        requested = self._comparison_request
        current = self._selected_metadata()
        return requested is not None and len(requested) == len(current) and all(
            left is right for left, right in zip(requested, current)
        )

    def cancel_pending_comparison(self) -> None:
        if self._comparison_request is None:
            return
        self._comparison_generation += 1
        self._comparison_request = None
        worker = self._comparison_worker
        self._comparison_worker = None
        if worker is not None:
            worker.cancel(cooperative=True, wait=False)
        self.comparability_badge.setText("尚未比較｜請使用目前選取重新比較")
        self.comparability_badge.setToolTip("")
        self._style_comparability_badge(MIDNIGHT_ANALYST.text_muted)

    def _on_comparison_thread_finished(self) -> None:
        from ui_qt.workers.task_worker import TaskWorker

        worker = self.sender()
        if isinstance(worker, TaskWorker) and worker in self._comparison_workers:
            self._comparison_workers.remove(worker)
        if self._comparison_worker is worker:
            self._comparison_worker = None
        self._update_compare_button_state()

    def _clear_performance_result(self) -> None:
        for table in (self.params_diff_table, self.metrics_table, self.regime_table,
                      self.benchmark_table, self.normalized_equity_table):
            self._set_table_model(table, pd.DataFrame())
        self._run_aliases = {}
        self._run_display_names = {}
        self._last_compared_runs = []
        self._comparison_error_run_ids = ()
        self._render_metrics_summary_table(pd.DataFrame())
        self.normalized_equity_chart.clear()
        self.normalized_equity_table.hide()
        self.params_diff_table.hide()
        self.difference_group.hide()
        self.comparison_results_container.hide()
        self._sync_product_splitter_layout()
        self.selected_runs_label.hide()

    def _on_comparison_error(self, generation: int, message: str) -> None:
        if generation != self._comparison_generation or not self._comparison_selection_matches():
            return
        self._comparison_request = None
        self._comparison_error_run_ids = tuple(self.selected_run_ids())
        self.normalized_equity_chart.clear()
        self._render_comparability_badge(ComparabilityStatus.INCOMPATIBLE, [message.splitlines()[0] if message else "保存來源讀取失敗"])
        self.comparability_badge.setToolTip(message)
        self.selected_runs_label.setText("研究載入失敗；未產生新的比較結果。")
        self.normalized_equity_empty_label.setText("保存來源讀取失敗；未進行修復或重算。")
        self._update_compare_button_state()

    def _on_comparison_loaded(self, generation: int, read: _PerformanceComparisonRead) -> None:
        if generation != self._comparison_generation or not self._comparison_selection_matches():
            return
        self._comparison_request = None
        self._prepare_run_aliases(read.metadata)
        run_summary = self._selected_runs_summary(read.metadata)
        self.selected_runs_label.setText(
            " ｜ ".join(
                f"{self._alias_for_run(run.run_id)} {self._compact_identity_part(run.run_name, limit=20)}"
                for run in read.metadata
            ) if self.property("strategyLabProductLayout") else run_summary
        )
        self.selected_runs_label.setToolTip(run_summary)
        self.selected_runs_label.show()
        self._last_compared_runs = list(read.metadata)
        self._update_compare_button_state()
        self._render_comparability_badge(read.status, read.reasons, read.condition_state)
        self.comparison_results_container.show()
        self._sync_product_splitter_layout()

        params_diff = self._build_params_diff(read.metadata)
        self._set_table_model(self.params_diff_table, params_diff)
        self.params_diff_table.setVisible(not params_diff.empty)
        self.difference_group.setVisible(not params_diff.empty)
        self.conditions_jump.setEnabled(not params_diff.empty)
        self.params_summary_label.setText(self._params_summary_text(params_diff))
        normalized = read.normalized
        self.normalized_equity_chart.set_result(
            normalized,
            status=read.status,
            run_labels={run.run_id: self._alias_for_run(run.run_id) for run in read.metadata},
        )
        self._comparison_results_layout.insertWidget(2, self.original_metrics_group)
        self._comparison_results_layout.insertWidget(3, self._normalized_group)
        self.metrics_jump.setEnabled(normalized is not None)
        self.original_metrics_group.setVisible(normalized is not None)
        if normalized is None:
            self.regime_summary_label.setText("比較已阻擋")
            self.benchmark_summary_label.setText("比較已阻擋")
            self.normalized_equity_empty_label.setText(
                "績效／權益比較已停止。"
                + ("原因：" + "、".join(read.reasons) + "。" if read.reasons else "")
                + "逐日訊號入口另核對原規則、股票、日期與價量。"
            )
            return

        metrics = self._flatten_mapping_by_run(read.metrics)
        regime = self._flatten_run_dicts(read.metadata, "regime_breakdown")
        benchmark = self.comparison_service.collect_benchmark_attribution(read.metadata)
        benchmark_frame = self._flatten_mapping_by_run(benchmark)
        self._set_table_model(self.metrics_table, metrics)
        self._set_table_model(self.regime_table, regime)
        self._set_table_model(self.benchmark_table, benchmark_frame)
        self._render_metrics_summary_table(metrics)
        if read.status != ComparabilityStatus.COMPARABLE:
            self.metrics_summary_label.setText("主要指標對照：原保存指標僅供參考；條件有差異或未核齊，不能據此排名。")
        self.regime_summary_label.setText(self._run_mapping_summary_text(regime, "尚無 Regime 分布資料"))
        self.benchmark_summary_label.setText(
            self._run_mapping_summary_text(benchmark_frame, "尚無 Benchmark 基準資料")
        )

        normalized_frame = self._normalized_equity_frame(normalized.normalized)
        if normalized_frame.empty:
            self.normalized_equity_empty_label.setText(
                "無法產生標準化權益。\n"
                "原因：沒有共同日期可標準化比較，或某些 run 缺少 equity curve / portfolio_value。"
            )
        else:
            self.normalized_equity_empty_label.setText(
                f"已產生標準化權益。\n"
                f"共同日期：{len(normalized.date_intersection)} 筆；第一個共同日期標準化為 10000。\n"
                "注意：這只呈現共同日期的原保存權益走勢，不重新計算績效或證明比較資格。"
            )
        self.normalized_equity_table.setVisible(not normalized_frame.empty)
        self._set_table_model(self.normalized_equity_table, normalized_frame)

    def _apply_filters_and_render(self) -> None:
        run_type = str(self.run_type_filter.currentData() or "")
        strategy = self.strategy_filter.text().strip().lower()
        tag = self.tag_filter.text().strip().lower()

        filtered: list[ResearchRunMetadataDTO] = []
        for run in self._all_runs:
            if run_type and run.run_type != run_type:
                continue
            if strategy and strategy not in run.strategy_id.lower():
                continue
            if tag and tag not in self._run_tags_text(run):
                continue
            filtered.append(run)

        self._filtered_runs = filtered
        filtered_ids = {run.run_id for run in self._filtered_runs}
        self._selected_run_ids = [
            run_id for run_id in self._selected_run_ids if run_id in filtered_ids
        ]
        self._clear_basic_pair_if_selection_changed()
        self._render_run_list()
        self._sync_period_pair_selection()
        self._update_run_list_status()
        empty = self._run_list_snapshot_loaded and not self._run_list_loading and not self._run_list_error and not filtered
        self.empty_registry_panel.setVisible(empty)
        self.open_backtest_button.setVisible(empty and not self._all_runs)
        self.clear_filters_button.setVisible(empty and bool(self._all_runs))
        self.empty_registry_label.setText(
            "尚無保存結果。請先前往回測分析，執行並保存結果後再比較。"
            if not self._all_runs else "目前篩選沒有符合的保存結果。"
        )
        self._sync_product_splitter_layout()

    def _clear_run_filters(self) -> None:
        with QSignalBlocker(self.run_type_filter), QSignalBlocker(self.strategy_filter), QSignalBlocker(self.tag_filter):
            self.run_type_filter.setCurrentIndex(0)
            self.strategy_filter.clear()
            self.tag_filter.clear()
        self.current_page = 1
        self._apply_filters_and_render()

    def _render_run_list(self) -> None:
        selected_ids = set(self._selected_run_ids)
        blocker = QSignalBlocker(self.run_list)
        try:
            self.run_list.clear()
            total_pages = self._total_pages()
            self.current_page = min(max(self.current_page, 1), total_pages)
            start = (self.current_page - 1) * self.page_size
            end = start + self.page_size

            for run in self._filtered_runs[start:end]:
                prefix = "[✓] " if run.run_id in selected_ids else "[ ] "
                text = (
                    f"{prefix}{run.run_name}\n"
                    f"類型：{self._run_type_label(run.run_type)}　策略：{run.strategy_id}　時間：{run.created_at[:16]}"
                )
                item = QListWidgetItem(text)
                item.setSizeHint(QSize(0, 60))
                item.setData(Qt.ItemDataRole.UserRole, run.run_id)
                item.setData(Qt.ItemDataRole.UserRole + 1, run.run_name)
                item.setData(
                    Qt.ItemDataRole.UserRole + 2,
                    f"類型：{self._run_type_label(run.run_type)}　策略：{run.strategy_id}　時間：{run.created_at[:16]}",
                )
                item.setToolTip(
                    f"名稱：{run.run_name}\n"
                    f"run_id：{run.run_id}\n"
                    f"類型：{self._run_type_label(run.run_type)}\n"
                    f"策略：{run.strategy_id}\n"
                    f"建立時間：{run.created_at[:16]}"
                )
                self.run_list.addItem(item)
                # QListWidgetItem 只有加入清單後設定選取，Qt 才會保留
                # selection model 狀態；這也是跨頁恢復選取的關鍵。
                item.setSelected(run.run_id in selected_ids)
        finally:
            del blocker

        ensure_visible_rows(self.run_list, 3 if self._product_splitter is not None else 5)
        self.page_label.setText(f"第 {self.current_page} / {total_pages} 頁")
        self.prev_page_btn.setEnabled(self.current_page > 1)
        self.next_page_btn.setEnabled(self.current_page < total_pages)
        self._update_compare_button_state()

    def _sync_run_list_check_prefixes(self) -> None:
        selected_ids = set(self._selected_run_ids)
        for index in range(self.run_list.count()):
            item = self.run_list.item(index)
            run_id = str(item.data(Qt.ItemDataRole.UserRole) or "")
            run_name = item.data(Qt.ItemDataRole.UserRole + 1)
            meta_line = item.data(Qt.ItemDataRole.UserRole + 2)
            if isinstance(run_name, str) and isinstance(meta_line, str):
                prefix = "[✓] " if run_id in selected_ids else "[ ] "
                item.setText(f"{prefix}{run_name}\n{meta_line}")

    def _update_compare_button_state(self) -> None:
        if self._comparison_request is not None and not self._comparison_selection_matches():
            self.cancel_pending_comparison()
        selected_ids = self.selected_run_ids()
        selected_count = len(selected_ids)
        selected_runs = {
            run.run_id: run for run in self._filtered_runs if run.run_id in selected_ids
        }
        self._render_selection_preview(selected_ids, selected_runs)
        self.signal_comparison.set_selection(tuple(selected_runs[run_id] for run_id in selected_ids if run_id in selected_runs))
        has_replay = any(
            run.run_type == "recommendation_portfolio"
            for run in selected_runs.values()
        )
        self.rule_result_button.setEnabled(selected_count == 1 and self._rule_worker is None)
        self.compare_button.setEnabled(
            2 <= selected_count <= 5 and not has_replay and not self._comparison_workers
            and self._comparison_request is None
            and not self._comparison_closed
        )
        basic_pair = self._selected_basic_pair()
        self.compare_basic_pair_button.setEnabled(
            basic_pair is not None and self._basic_pair_reader is not None
            and self._basic_pair_worker is None
        )
        selected_run = self._single_selected_recommendation_run()
        self.open_recommendation_button.setEnabled(
            selected_run is not None and self.on_open_recommendation_run is not None
        )
        if self._product_splitter is not None:
            self._product_selection_actions.setVisible(selected_count > 0)
            self.rule_result_button.setVisible(selected_count == 1)
            self.open_recommendation_button.setVisible(selected_run is not None)
        if has_replay:
            hint = f"已選 {selected_count} / 5；" + (
                "兩筆推薦回放先固定日曆版本，再按「比較完整期間」。"
                if selected_count == 2 and len(selected_runs) == 2
                and all(run.run_type == "recommendation_portfolio" for run in selected_runs.values())
                else "含推薦回放時不可使用績效／權益比較；完整期間只接受兩筆推薦回放。"
            )
        else:
            hint = (
                f"已選 {selected_count} / 5；可跨頁多選。比較績效／權益後顯示結果；逐日訊號與基本策略對照在下方選用區。"
                + (" 已達上限。" if selected_count >= 5 else "")
            )
        self.selection_hint_label.setText(hint)
        if self._comparison_error_run_ids != tuple(selected_ids):
            self._comparison_error_run_ids = ()
        if self._comparison_request is None and not self._last_compared_runs and not self._comparison_error_run_ids:
            if not selected_count:
                status = "尚未選取｜按住 Ctrl 可從清單多選 2 至 5 筆"
            elif has_replay:
                status = hint
            elif selected_count == 1:
                status = "已選 1 筆｜再選一筆即可比較"
            else:
                status = f"已選 {selected_count} 筆｜可比較績效／權益"
            self.comparability_badge.setText(status)
            self.comparability_badge.setToolTip("")
            self._style_comparability_badge(MIDNIGHT_ANALYST.info if selected_count else MIDNIGHT_ANALYST.text_secondary)
        self._update_period_pair_controls()

    def _render_selection_preview(
        self,
        selected_ids: list[str],
        selected_runs: dict[str, ResearchRunMetadataDTO],
    ) -> None:
        aliases = ["A", "B", "C", "D", "E"]
        visible_entries: list[str] = []
        current_tooltip_entries = ["目前選取；比較表代號依此順序對應："]
        for alias, run_id in zip(aliases, selected_ids):
            run = selected_runs.get(run_id)
            if run is None:
                continue
            run_type = self._run_type_label(run.run_type)
            visible_name = self._compact_identity_part(run.run_name, limit=28)
            visible_type = self._compact_identity_part(run_type, limit=20)
            visible_strategy = self._compact_identity_part(run.strategy_id, limit=24)
            visible_entries.append(
                f"{alias}={visible_name}｜{visible_type}｜{visible_strategy}"
                f"（{self._short_run_id(run.run_id)}）"
            )
            current_tooltip_entries.append(
                f"{alias}：{run.run_name}｜{run_type}｜{run.strategy_id}｜run_id：{run.run_id}"
            )

        last_ids = [run.run_id for run in self._last_compared_runs]
        selection_changed_since_compare = bool(last_ids) and selected_ids != last_ids
        if not visible_entries and not selection_changed_since_compare:
            self.selection_preview_label.clear()
            self.selection_preview_label.setToolTip("")
            self.selection_preview_label.setAccessibleDescription("")
            self.selection_preview_label.hide()
            return

        text_lines: list[str] = []
        tooltip_entries: list[str] = []
        if visible_entries:
            text_lines.append("目前選取 A–E：" + "；".join(visible_entries))
            tooltip_entries.extend(current_tooltip_entries)
        elif selection_changed_since_compare:
            text_lines.append("目前沒有選取的 run。")

        if selection_changed_since_compare:
            previous_entries: list[str] = []
            previous_tooltip_entries = ["下方仍保留上次比較的 run 身份："]
            for alias, run in zip(aliases, self._last_compared_runs):
                run_type = self._run_type_label(run.run_type)
                previous_name = self._compact_identity_part(run.run_name, limit=20)
                previous_entries.append(
                    f"{alias}={previous_name}（{self._short_run_id(run.run_id)}）"
                )
                previous_tooltip_entries.append(
                    f"{alias}：{run.run_name}｜{run_type}｜{run.strategy_id}｜run_id：{run.run_id}"
                )
            text_lines.append(
                "下方仍保留上次比較：" + "；".join(previous_entries)
            )
            tooltip_entries.extend(previous_tooltip_entries)

        text = "\n".join(text_lines)
        tooltip = "\n".join(tooltip_entries)
        self.selection_preview_label.setText(text)
        self.selection_preview_label.setToolTip(tooltip)
        self.selection_preview_label.setAccessibleDescription(tooltip)
        self.selection_preview_label.show()

    def _selected_basic_pair(self) -> tuple[ResearchRunMetadataDTO, ResearchRunMetadataDTO] | None:
        ids = self.selected_run_ids()
        if len(ids) != 2:
            return None
        selected = {run.run_id: run for run in self._filtered_runs if run.run_id in ids}
        if len(selected) != 2:
            return None
        runs = selected[ids[0]], selected[ids[1]]
        if (any(run.run_type != "single_backtest" for run in runs)
                or {run.strategy_id for run in runs}
                != {"stable_conservative_v1", "momentum_aggressive_v1"}):
            return None
        return runs

    def _basic_pair_fingerprint(self) -> tuple[tuple[str, str], ...] | None:
        selected = self._selected_basic_pair()
        if selected is None:
            return None
        return tuple((run.run_id, metadata_sha256(run)) for run in selected)

    def _clear_basic_pair_result(self) -> None:
        self._basic_pair_request_id += 1
        if self._basic_pair_worker is not None:
            self._basic_pair_worker.cancel()
        self._basic_pair_result = None
        self._basic_pair_selection = None
        self.basic_pair_metrics.setRowCount(0)
        self.basic_pair_metrics.hide()
        self.basic_pair_source_text.clear()
        self.basic_pair_sources.set_collapsed(True)
        self.basic_pair_sources.hide()
        self.open_basic_stable_button.setEnabled(False)
        self.open_basic_momentum_button.setEnabled(False)
        self.basic_pair_status.setText("各選一筆穩健與積極策略，按「對照兩個基本策略」。")
        if self._on_basic_pair_invalidated is not None:
            self._on_basic_pair_invalidated()

    def _clear_basic_pair_if_selection_changed(self) -> None:
        if (self._basic_pair_selection is not None
                and self._basic_pair_fingerprint() != self._basic_pair_selection):
            self._clear_basic_pair_result()

    def compare_selected_basic_pair(self) -> None:
        from ui_qt.workers.task_worker import TaskWorker

        selected = self._selected_basic_pair()
        reader = self._basic_pair_reader
        if selected is None or reader is None or self._basic_pair_worker is not None:
            return
        self.basic_pair_group.set_collapsed(False)
        self._clear_basic_pair_result()
        expected = (deepcopy(selected[0]), deepcopy(selected[1]))
        self._basic_pair_selection = tuple((run.run_id, metadata_sha256(run)) for run in expected)
        request_id = self._basic_pair_request_id

        def read(cancel_callback: Callable[[], bool] | None = None) -> object:
            return reader.read_selected(expected, check_cancel=cancel_callback)

        worker = TaskWorker(read)
        self._basic_pair_worker = worker
        worker.finished.connect(lambda result: self._on_basic_pair_loaded(request_id, result))
        worker.error.connect(lambda message: self._on_basic_pair_error(request_id, message))
        worker.native_thread_finished.connect(self._on_basic_pair_worker_finished)
        worker.native_thread_finished.connect(worker.deleteLater)
        self.basic_pair_status.setText("核對兩筆原保存結果與規則來源中…")
        self._update_compare_button_state()
        worker.start()

    def _on_basic_pair_loaded(self, request_id: int, result: object) -> None:
        from app_module.basic_strategy_saved_pair import BasicStrategySavedPair

        if (self._rule_closed or request_id != self._basic_pair_request_id
                or self._basic_pair_selection != self._basic_pair_fingerprint()
                or not isinstance(result, BasicStrategySavedPair)):
            return
        if result.state != "saved_conditions_match":
            self.basic_pair_status.setText("不能並列保存數值：" + "；".join(result.reasons))
            return
        self._basic_pair_result = result
        by_strategy = {card.identity.strategy_id: card for card in result.cards if card.identity is not None}
        if set(by_strategy) != {"stable_conservative_v1", "momentum_aggressive_v1"}:
            self._basic_pair_result = None
            self.basic_pair_status.setText("保存結果策略身分不符，已停止並列。")
            return
        stable = by_strategy["stable_conservative_v1"].summary
        momentum = by_strategy["momentum_aggressive_v1"].summary
        fields = (
            ("已完成進出場配對", "completed_trades", False),
            ("總報酬率", "total_return", True),
            ("年化報酬率", "cagr", True),
            ("最大回撤", "max_drawdown", True),
            ("夏普比率", "sharpe_ratio", False),
            ("勝率", "win_rate", True),
            ("單筆期望值", "expectancy", True),
        )
        self.basic_pair_metrics.setRowCount(len(fields))
        for row, (title, key, percent) in enumerate(fields):
            self.basic_pair_metrics.setItem(row, 0, QTableWidgetItem(title))
            for column, summary in ((1, stable), (2, momentum)):
                value = getattr(summary, key)
                if value is None:
                    display = "不可用"
                elif percent and isinstance(value, Decimal):
                    display = f"{value * Decimal('100'):.2f}%"
                else:
                    display = str(value)
                item = ResearchSortItem(display, value)
                item.setToolTip(f"原保存值：{value}" if value is not None else "原結果不可用；不補零。")
                self.basic_pair_metrics.setItem(row, column, item)
        self.basic_pair_metrics.resizeRowsToContents()
        ensure_visible_rows(self.basic_pair_metrics, len(fields))
        self.basic_pair_metrics.show()
        self.open_basic_stable_button.setEnabled(True)
        self.open_basic_momentum_button.setEnabled(True)
        identities = {card.identity.strategy_id: card.identity for card in result.cards if card.identity}
        reference = identities["stable_conservative_v1"]
        self.basic_pair_status.setText(
            "保存條件相同；僅並列原保存研究輸出，兩筆歷史績效／PIT 資格均不可評，不作排名或升級證據。\n"
            f"股票：{', '.join(reference.universe or ())}；期間：{reference.start_date} 至 {reference.end_date}。\n"
            f"共同原假設｜資金 {Decimal(reference.capital_cents) / 100:,.2f}；"
            f"手續費 {Decimal(reference.fee_bp_x100) / 100} bps／滑價 {Decimal(reference.slippage_bp_x100) / 100} bps。"
        )
        self.basic_pair_source_text.setPlainText(
            "\n".join(f"{entry.run_name}：{entry.run_id}\nmetadata SHA {entry.metadata_sha256}\ncontext SHA {entry.context_sha256}"
                      for entry in result.entries)
            + f"\n原撮合：{reference.execution_price}／{reference.execution_contract}"
            + "\n費率是原假設，不代表實際扣款合計；沒有重算成本或淨報酬。"
        )
        self.basic_pair_sources.show()
        QTimer.singleShot(0, self.focus_basic_pair_result)

    def focus_basic_pair_result(self) -> None:
        if self._basic_pair_result is None or self._rule_closed:
            return
        ancestor = self.parentWidget()
        while ancestor is not None and not isinstance(ancestor, QScrollArea):
            ancestor = ancestor.parentWidget()
        if isinstance(ancestor, QScrollArea):
            ancestor.ensureWidgetVisible(self.basic_pair_metrics, 0, 0)

    def _on_basic_pair_error(self, request_id: int, message: str) -> None:
        if request_id == self._basic_pair_request_id and not self._rule_closed:
            self._basic_pair_result = None
            self.basic_pair_metrics.setRowCount(0)
            self.basic_pair_metrics.hide()
            self.basic_pair_source_text.clear()
            self.basic_pair_sources.hide()
            self.open_basic_stable_button.setEnabled(False)
            self.open_basic_momentum_button.setEnabled(False)
            self.basic_pair_status.setText("兩筆原來源讀取失敗；未顯示數值。" + message)

    def _on_basic_pair_worker_finished(self) -> None:
        self._basic_pair_worker = None
        self._update_compare_button_state()

    def open_basic_pair_detail(self, strategy_id: str) -> None:
        from ui_qt.workers.task_worker import TaskWorker

        result = self._basic_pair_result
        lookup = self._basic_pair_lookup
        if (result is None or lookup is None or self._on_open_basic_detail is None
                or self._basic_pair_worker is not None
                or self._basic_pair_selection != self._basic_pair_fingerprint()):
            return
        entry = next((item for item in result.entries if item.run_id in {
            card.identity.run_id for card in result.cards
            if card.identity is not None and card.identity.strategy_id == strategy_id
        }), None)
        if entry is None:
            return
        request_id = self._basic_pair_request_id

        def read(cancel_callback: Callable[[], bool] | None = None) -> object:
            return lookup.resolve(entry, check_cancel=cancel_callback)

        worker = TaskWorker(read)
        self._basic_pair_worker = worker
        worker.finished.connect(
            lambda loaded: self._on_basic_detail_loaded(request_id, entry, loaded)
        )
        worker.error.connect(lambda message: self._on_basic_pair_error(request_id, message))
        worker.native_thread_finished.connect(self._on_basic_pair_worker_finished)
        worker.native_thread_finished.connect(worker.deleteLater)
        self.basic_pair_status.setText("精確讀取所選原 run 明細中…")
        self.open_basic_stable_button.setEnabled(False)
        self.open_basic_momentum_button.setEnabled(False)
        worker.start()

    def _on_basic_detail_loaded(self, request_id: int, entry: ResearchHistoryEntry,
                                loaded: object) -> None:
        from app_module.research_history_lookup import ResearchHistoryResult

        if (self._rule_closed or request_id != self._basic_pair_request_id
                or self._basic_pair_selection != self._basic_pair_fingerprint()
                or not isinstance(loaded, ResearchHistoryResult)
                or loaded.entry != entry or self._on_open_basic_detail is None):
            return
        self._on_open_basic_detail(loaded)
        self.basic_pair_status.setText("原 run 明細已開啟；在摘要頁按「返回兩策略對照」回到同一對選取。")
        self.open_basic_stable_button.setEnabled(True)
        self.open_basic_momentum_button.setEnabled(True)

    def _selected_period_pair(self) -> tuple[ResearchRunMetadataDTO, ResearchRunMetadataDTO] | None:
        selected_ids = self.selected_run_ids()
        if len(selected_ids) != 2 or selected_ids[0] == selected_ids[1]:
            return None
        selected_runs = {
            run.run_id: run for run in self._filtered_runs if run.run_id in selected_ids
        }
        if len(selected_runs) != 2:
            return None
        left = selected_runs.get(selected_ids[0])
        right = selected_runs.get(selected_ids[1])
        if (
            left is None
            or right is None
            or left.run_type != "recommendation_portfolio"
            or right.run_type != "recommendation_portfolio"
        ):
            return None
        return left, right

    def _period_pair_fingerprint(
        self,
    ) -> tuple[tuple[str, str], ...] | None:
        selected = self._selected_period_pair()
        if selected is None:
            return None
        return tuple(
            (run.run_id, metadata_sha256(run)) for run in selected
        )

    def _sync_period_pair_selection(self) -> None:
        current = self._period_pair_fingerprint()
        if current == self._period_pair_selection_snapshot:
            return
        self._period_pair_selection_snapshot = current
        self._period_pair_available = False
        self._period_pair_availability_reason = "所選 run 已變更，等待來源能力重新核對。"
        self._period_pair_request_pending = False
        self.clear_period_pair_result()
        if self.on_period_pair_selection_changed is not None:
            self.on_period_pair_selection_changed()
        self._update_period_pair_controls()

    def _update_period_pair_controls(self) -> None:
        selected_count = len(self.selected_run_ids())
        selected_pair = self._selected_period_pair()
        if self._period_pair_busy:
            status = "完整期間讀取進行中；可要求 Root 合作式取消。"
        elif self._period_pair_request_pending:
            status = "已送交 Root；等待背景讀取狀態。"
        elif selected_pair is None:
            if selected_count == 2:
                status = "完整期間比較只接受兩筆不同的推薦回放。"
            else:
                status = "請恰好選取兩筆不同的推薦回放。"
        elif self.on_compare_period_pair is None:
            status = "完整期間比較尚未接線。"
        elif not self._period_pair_available:
            status = self._period_pair_availability_reason or "完整期間來源尚未就緒。"
        else:
            status = "已選兩筆推薦回放，可比較完整期間。"
        self.period_pair_selection_status_label.setText(status)
        self.compare_period_pair_button.setToolTip(status)
        self.compare_period_pair_button.setEnabled(
            selected_pair is not None
            and self._period_pair_available
            and self.on_compare_period_pair is not None
            and not self._period_pair_busy
            and not self._period_pair_request_pending
        )
        self.cancel_period_pair_button.setEnabled(
            self._period_pair_busy
            and not self._period_pair_cancel_requested
            and self.on_cancel_period_pair is not None
        )

    def compare_selected_period_pair(self) -> None:
        selected = self._selected_period_pair()
        if (
            selected is None
            or not self._period_pair_available
            or self._period_pair_busy
            or self.on_compare_period_pair is None
        ):
            return
        self.clear_period_pair_result()
        self._period_pair_request_pending = True
        self._update_period_pair_controls()
        self._update_period_pair_result_panel()
        self.on_compare_period_pair(deepcopy(selected[0]), deepcopy(selected[1]))

    def set_period_pair_availability(self, enabled: bool, reason: str = "") -> None:
        if type(enabled) is not bool:
            raise TypeError("enabled 必須是 bool")
        if not isinstance(reason, str):
            raise TypeError("reason 必須是字串")
        self._period_pair_available = enabled
        self._period_pair_availability_reason = reason.strip()
        self._update_period_pair_controls()

    def set_period_pair_busy(self, busy: bool) -> None:
        if type(busy) is not bool:
            raise TypeError("busy 必須是 bool")
        self._period_pair_busy = busy
        self._period_pair_cancel_requested = False
        self._period_pair_request_pending = False
        self._update_period_pair_controls()
        self._update_period_pair_result_panel()

    def set_period_pair_result(self, result: FullPeriodPairReadV1) -> None:
        if type(result) is not FullPeriodPairReadV1:
            raise TypeError("result 必須是 FullPeriodPairReadV1")
        selected = self._selected_period_pair()
        if selected is None:
            raise ValueError("目前選取必須是兩筆不同的推薦回放")
        left, right = selected
        if (result.left.registry_run_id, result.right.registry_run_id) != (
            left.run_id, right.run_id,
        ):
            raise ValueError("完整期間結果的 run ID 與目前選取不一致")
        if (
            result.left.metadata_identity_sha256 != metadata_sha256(left)
            or result.right.metadata_identity_sha256 != metadata_sha256(right)
        ):
            raise ValueError("完整期間結果的 metadata 身分與目前選取不一致")
        self._period_pair_result = result
        self._period_pair_busy = False
        self._period_pair_cancel_requested = False
        self._period_pair_request_pending = False
        self._render_period_pair_result(result)
        self._update_period_pair_controls()
        self._update_period_pair_result_panel()

    def clear_period_pair_result(self) -> None:
        self._period_pair_result = None
        self._period_observations_page = 0
        self._period_observation_dates = ()
        self.period_pair_result_label.clear()
        self.period_observations_summary_label.clear()
        self.period_observations_page_label.clear()
        self.period_observations_table.clearContents()
        self.period_observations_table.setRowCount(0)
        self.period_observations_summary_label.hide()
        self.period_observations_page_label.hide()
        self.period_observations_table.hide()
        self.period_observations_prev_button.hide()
        self.period_observations_next_button.hide()
        self.return_to_selected_runs_button.hide()
        self._update_period_pair_result_panel()

    def _request_period_pair_cancel(self) -> None:
        if (
            not self._period_pair_busy
            or self._period_pair_cancel_requested
            or self.on_cancel_period_pair is None
        ):
            return
        self._period_pair_cancel_requested = True
        self.period_pair_status_label.setText("已通知 Root 合作式取消；等待讀取自然結束。")
        self._update_period_pair_controls()
        self.on_cancel_period_pair()

    def _update_period_pair_result_panel(self) -> None:
        if self._period_pair_busy:
            self.period_pair_status_label.setText("正在核對兩筆已保存 run 與完整期間來源…")
            self.cancel_period_pair_button.show()
            self.return_to_selected_runs_button.hide()
            self.period_pair_result_group.show()
        elif self._period_pair_result is not None:
            self.cancel_period_pair_button.hide()
            self.return_to_selected_runs_button.show()
            self.period_pair_result_group.show()
        elif self._period_pair_request_pending:
            self.period_pair_status_label.setText("已送交 Root；等待背景讀取狀態。")
            self.cancel_period_pair_button.hide()
            self.return_to_selected_runs_button.hide()
            self.period_pair_result_group.show()
        else:
            self.period_pair_status_label.clear()
            self.cancel_period_pair_button.hide()
            self.return_to_selected_runs_button.hide()
            self.period_pair_result_group.hide()

    def _render_period_pair_result(self, result: FullPeriodPairReadV1) -> None:
        status = "結構可比較" if result.status == "structure_comparable" else "已阻擋"
        reason_lines = [
            f"• {self._period_pair_reason_label(reason)}（{reason}）"
            for reason in result.reasons
        ]
        if not reason_lines:
            reason_lines = ["• 無具名阻擋原因。"]
        lines = [
            f"狀態：{status}；日期覆蓋完整：{'是' if result.coverage_complete else '否'}",
            f"市場：{result.market}",
            f"日曆外部 SHA-256：{result.calendar_external_sha256}",
            f"日曆證據 SHA-256：{result.calendar_evidence_sha256}",
            "",
            f"左側 Registry run ID：{result.left.registry_run_id}",
            f"左側 Parent ID：{result.left.parent_id or '未保存'}",
            f"左側策略：{result.left.strategy_id or '未保存'}｜版本：{result.left.strategy_version or '未保存'}",
            f"左側 metadata SHA-256：{result.left.metadata_identity_sha256}",
            f"右側 Registry run ID：{result.right.registry_run_id}",
            f"右側 Parent ID：{result.right.parent_id or '未保存'}",
            f"右側策略：{result.right.strategy_id or '未保存'}｜版本：{result.right.strategy_version or '未保存'}",
            f"右側 metadata SHA-256：{result.right.metadata_identity_sha256}",
            "",
            f"預期交易日：{self._period_pair_dates_text(result.expected_session_dates)}",
            f"左側實際交易日：{self._period_pair_dates_text(result.left_actual_session_dates)}",
            f"右側實際交易日：{self._period_pair_dates_text(result.right_actual_session_dates)}",
            f"左側缺少日期：{self._period_pair_dates_text(result.left_missing_session_dates)}",
            f"右側缺少日期：{self._period_pair_dates_text(result.right_missing_session_dates)}",
            f"左側非預期日期：{self._period_pair_dates_text(result.left_unexpected_session_dates)}",
            f"右側非預期日期：{self._period_pair_dates_text(result.right_unexpected_session_dates)}",
            "",
            "具名阻擋原因：",
            *reason_lines,
            "",
            "此頁呈現來源身份、日期覆蓋與已保存原觀測，不建立可排名績效。",
        ]
        daily = result.daily_calendar_source
        if daily is not None:
            lines[4:4] = [
                f"每日日曆批次：{daily.batch_id}",
                f"批次 manifest SHA-256：{daily.manifest_sha256}",
                f"成功收據 SHA-256：{daily.receipt_sha256}",
                f"原件 capture SHA-256：{daily.capture_sha256}",
                f"首次保存：{daily.first_persisted_at}；成功完成：{daily.successful_batch_completed_at}",
                f"本版可用小時：{daily.available_hour}（{daily.availability_basis}）",
                f"本次讀取截止：{daily.decision_cutoff}",
                f"獨立來源用途接受：{'、'.join(daily.acceptance_ids)}",
            ]
        self.period_pair_status_label.setText(f"完整期間診斷：{status}")
        self.period_pair_result_label.setText("\n".join(lines))
        self._render_period_observations(result, page=0)

    def _render_period_observations(
        self, result: FullPeriodPairReadV1, *, page: int
    ) -> None:
        left_capture = result.left.capture
        right_capture = result.right.capture
        left_rows = (
            {row.session_date: row for row in left_capture.observations}
            if left_capture is not None
            else {}
        )
        right_rows = (
            {row.session_date: row for row in right_capture.observations}
            if right_capture is not None
            else {}
        )
        # 僅聯集兩個 capture 實際列出的日期，不使用 expected calendar 補觀測。
        self._period_observation_dates = tuple(sorted(set(left_rows) | set(right_rows)))
        total_dates = len(self._period_observation_dates)
        total_pages = max(
            1,
            (total_dates + self._PERIOD_OBSERVATIONS_PAGE_SIZE - 1)
            // self._PERIOD_OBSERVATIONS_PAGE_SIZE,
        )
        self._period_observations_page = min(max(page, 0), total_pages - 1)
        start = self._period_observations_page * self._PERIOD_OBSERVATIONS_PAGE_SIZE
        page_dates = self._period_observation_dates[
            start : start + self._PERIOD_OBSERVATIONS_PAGE_SIZE
        ]

        def side_summary(label: str, run: Any, capture: Any) -> str:
            currency = (
                run.precision.currency_code
                if run.precision is not None
                else None
            )
            if capture is None:
                return (
                    f"{label}側：股票／本金／期間／完成未提供；"
                    f"precision 幣別：{currency or '未提供'}"
                )
            return (
                f"{label}側：股票 {capture.stock_code}；"
                f"capture 本金 {capture.initial_capital_decimal}；"
                f"期間 {capture.requested_start_date}–{capture.requested_end_date}；"
                f"capture {capture.capture_status}／完成 {capture.completion_status}；"
                f"{label}側 precision 幣別：{currency or '未提供'}"
            )

        self.period_observations_summary_label.setText(
            "逐日已保存原觀測（研究用途；不重算、不填補，資格仍依上方狀態）。\n"
            + side_summary("左", result.left, left_capture)
            + "\n"
            + side_summary("右", result.right, right_capture)
        )
        self.period_observations_table.setRowCount(len(page_dates))
        for row_index, session_date in enumerate(page_dates):
            self.period_observations_table.setItem(
                row_index, 0, ResearchSortItem(session_date, session_date, column="日期")
            )
            for offset, observation in (
                (1, left_rows.get(session_date)),
                (7, right_rows.get(session_date)),
            ):
                if observation is None:
                    values = ("無觀測",) * 6
                else:
                    values = (
                        observation.stock_code,
                        observation.cash_decimal,
                        observation.position_value_decimal,
                        observation.equity_decimal,
                        (
                            observation.realized_pnl_decimal
                            if observation.realized_pnl_decimal is not None
                            else "未提供"
                        ),
                        (
                            observation.unrealized_pnl_decimal
                            if observation.unrealized_pnl_decimal is not None
                            else "未提供"
                        ),
                    )
                for column_offset, value in enumerate(values):
                    self.period_observations_table.setItem(
                        row_index, offset + column_offset, ResearchSortItem(value, value if observation is not None else None)
                    )

        if total_dates:
            last_date_index = min(
                start + len(page_dates), total_dates
            )
            page_text = (
                f"第 {self._period_observations_page + 1} / {total_pages} 頁；"
                f"本頁日期 {start + 1}–{last_date_index} / "
                f"共 {total_dates} 個實際 observation 日期"
            )
        else:
            page_text = f"第 1 / 1 頁；共 0 個實際 observation 日期"
        self.period_observations_page_label.setText(page_text)
        self.period_observations_prev_button.setEnabled(
            self._period_observations_page > 0
        )
        self.period_observations_next_button.setEnabled(
            self._period_observations_page + 1 < total_pages
        )
        self.period_observations_summary_label.show()
        self.period_observations_table.show()
        self.period_observations_prev_button.show()
        self.period_observations_page_label.show()
        self.period_observations_next_button.show()

    def _change_period_observations_page(self, delta: int) -> None:
        result = self._period_pair_result
        if result is None:
            return
        self._render_period_observations(
            result, page=self._period_observations_page + delta
        )

    def _previous_period_observations_page(self) -> None:
        self._change_period_observations_page(-1)

    def _next_period_observations_page(self) -> None:
        self._change_period_observations_page(1)

    def _period_pair_dates_text(self, dates: tuple[str, ...]) -> str:
        return "、".join(dates) if dates else "無"

    def _period_pair_reason_label(self, reason: str) -> str:
        labels = {
            "calendar_candidate_only": "日曆仍是候選來源",
            "expected_sessions_empty": "預期交易日清單為空",
            "same_portfolio_parent": "兩筆 run 使用相同組合 parent",
            "same_strategy_version": "兩筆 run 使用相同策略版本",
            "precision_capture_missing": "缺少精確期間 capture",
            "capture_cancelled": "期間 capture 已取消",
            "capture_incomplete": "期間 capture 未完整完成",
            "calendar_period_mismatch": "capture 期間與日曆期間不一致",
            "session_coverage_mismatch": "capture 交易日與預期清單不一致",
            "precision_evidence_missing": "缺少精度證據",
            "source_evidence_unknown": "來源資格未知",
            "currency_evidence_unknown": "幣別依據未知",
            "calendar_evidence_mismatch": "capture 日曆證據不一致",
            "execution_evidence_unknown": "撮合依據未知",
            "cost_evidence_unknown": "成本依據未知",
            "money_not_comparable": "金額不具可比資格",
            "initial_capital_mismatch": "初始資金不同",
            "stock_code_mismatch": "股票代碼不同",
            "requested_period_mismatch": "請求期間不同",
            "source_identity_mismatch": "來源身分不同",
            "currency_identity_mismatch": "幣別身分不同",
            "execution_identity_mismatch": "撮合契約身分不同",
            "cost_identity_mismatch": "成本模型身分不同",
        }
        for side in ("left", "right"):
            prefix = f"{side}_"
            if reason.startswith(prefix):
                suffix = reason[len(prefix):]
                return labels.get(suffix, reason)
        return labels.get(reason, reason)

    def _return_to_selected_runs(self) -> None:
        if self._period_pair_busy:
            return
        self.clear_period_pair_result()
        self.run_list.setFocus()

    def _single_selected_recommendation_run(
        self,
    ) -> ResearchRunMetadataDTO | None:
        selected_ids = self.selected_run_ids()
        if len(selected_ids) != 1:
            return None
        selected_id = selected_ids[0]
        for run in self._filtered_runs:
            if run.run_id == selected_id and run.run_type == "recommendation_portfolio":
                return run
        return None

    def open_selected_recommendation_run(self) -> None:
        run = self._single_selected_recommendation_run()
        if run is None or self.on_open_recommendation_run is None:
            QMessageBox.warning(
                self,
                "無法開啟",
                "請只選取一筆推薦回放 Registry run。",
            )
            return
        self.on_open_recommendation_run(run)

    def open_selected_rule_result(self) -> None:
        from app_module.saved_strategy_rule_card import load_saved_strategy_rule_card, metadata_sha256
        from ui_qt.workers.task_worker import TaskWorker
        ids = self.selected_run_ids()
        if len(ids) != 1 or self._rule_worker is not None:
            return
        expected = next((run for run in self._filtered_runs if run.run_id == ids[0]), None)
        if expected is None:
            return
        expected = deepcopy(expected)
        self._rule_closed = False
        self._rule_request_id += 1
        request_id = self._rule_request_id
        self._rule_active_request_id = request_id
        self._rule_active_run_id = expected.run_id
        def read(cancel_callback: Callable[[], bool] | None = None) -> dict[str, Any] | None:
            if cancel_callback and cancel_callback():
                return None
            result = load_saved_strategy_rule_card(self.research_run_service, expected)
            if cancel_callback and cancel_callback():
                return None
            return {"request_id": request_id, "run_id": expected.run_id,
                    "metadata_sha256": metadata_sha256(expected), "result": result}
        self._rule_worker = TaskWorker(read)
        self._rule_worker.finished.connect(self._on_rule_result_loaded)
        self._rule_worker.error.connect(self._on_rule_result_error)
        self._rule_worker.native_thread_finished.connect(self._on_rule_worker_finished)
        self._rule_worker.native_thread_finished.connect(self._rule_worker.deleteLater)
        self.rule_result_status.setText("核對保存來源中…")
        self.rule_result_button.setToolTip("背景核對已保存來源；不重跑回測或替來源補版本／成本。")
        self.rule_result_button.setText("核對保存來源中…")
        self._update_compare_button_state()
        self._rule_worker.start()

    def _on_rule_result_loaded(self, payload: object) -> None:
        from app_module.saved_strategy_rule_card import metadata_sha256
        from ui_qt.widgets.strategy_rule_card_dialog import StrategyRuleCardDialog
        if self._rule_closed or not isinstance(payload, dict) or payload.get("request_id") != self._rule_request_id:
            return
        if self.selected_run_ids() != [payload.get("run_id")]:
            return
        current = next((run for run in self._filtered_runs if run.run_id == payload["run_id"]), None)
        if current is None or metadata_sha256(current) != payload["metadata_sha256"]:
            return
        result = payload["result"]
        self.rule_result_status.setText("保存來源已讀回；規則連結及缺件見結果卡。")
        StrategyRuleCardDialog(result.rule_card, self, result=result).exec()

    def _on_rule_result_error(self, message: str) -> None:
        if (not self._rule_closed and self._rule_active_request_id == self._rule_request_id
                and self.selected_run_ids() == [self._rule_active_run_id]):
            self.rule_result_status.setText("保存來源核對失敗；未連結規則。可重試或重新整理來源。")
            self.rule_result_button.setToolTip("保存來源核對失敗，沒有連結規則。\n" + message)
            self.rule_result_button.setText("來源核對失敗；可重試")

    def _on_rule_worker_finished(self) -> None:
        self._rule_worker = None
        if self.rule_result_status.text() == "核對保存來源中…":
            self.rule_result_status.setText("讀取已結束；舊選取未套用，可重新選取單筆來源。")
        self.rule_result_button.setText("查看單筆結果與規則")
        self._update_compare_button_state()

    def closeEvent(self, event) -> None:
        self.signal_comparison.begin_shutdown()
        if self.scenario_registry_widget is not None:
            self.scenario_registry_widget.begin_shutdown()
            if self.scenario_registry_widget.has_running_worker():
                event.ignore()
                return
        self.begin_run_list_shutdown()
        self._rule_closed = True
        self._rule_request_id += 1
        if self._rule_worker is not None:
            self._rule_worker.cancel()
        self._basic_pair_request_id += 1
        if self._basic_pair_worker is not None:
            self._basic_pair_worker.cancel(cooperative=True, wait=False)
        if (
            (self._period_pair_busy or self._period_pair_request_pending)
            and self.on_cancel_period_pair is not None
        ):
            self._period_pair_cancel_requested = True
            self.on_cancel_period_pair()
        super().closeEvent(event)

    def begin_basic_pair_shutdown(self) -> None:
        self.signal_comparison.begin_shutdown()
        self.begin_run_list_shutdown()
        self._rule_closed = True
        self._basic_pair_request_id += 1
        if self._basic_pair_worker is not None:
            self._basic_pair_worker.cancel(cooperative=True, wait=False)

    def begin_run_list_shutdown(self) -> None:
        """使關閉期間的 Registry 清單回覆過期，並合作取消尚在讀取的 worker。"""
        self._request_id += 1
        self._loaded_once = False
        self._run_list_loading = False
        self._comparison_closed = True
        self.cancel_pending_comparison()
        for worker in tuple(self._comparison_workers):
            worker.cancel(cooperative=True, wait=False)
        for worker in tuple(self._run_list_workers):
            worker.cancel(cooperative=True, wait=False)
        self._update_run_list_status()

    def _total_pages(self) -> int:
        if not self._filtered_runs:
            return 1
        return (len(self._filtered_runs) + self.page_size - 1) // self.page_size

    def _run_tags_text(self, run: ResearchRunMetadataDTO) -> str:
        tags = run.original_input.get("tags", [])
        if isinstance(tags, list):
            return " ".join(str(tag).lower() for tag in tags)
        return str(tags).lower()

    def _run_type_label(self, run_type: str) -> str:
        return RUN_TYPE_LABELS.get(run_type, run_type)

    def _render_comparability_badge(
        self, status: ComparabilityStatus, reasons: list[str], condition: str | None = None
    ) -> None:
        reason_text = "" if not reasons else " | 差異原因：" + "、".join(reasons)
        conclusion = (
            "績效比較已阻擋" if status == ComparabilityStatus.INCOMPATIBLE
            else COMPARABILITY_LABELS.get(status, status.value)
        )
        if condition is not None:
            conclusion = f"{conclusion}｜保存條件：{condition}"
        if len(reasons) > 2 and self.property("strategyLabProductLayout"):
            self.comparability_badge.setText(f"{conclusion}｜{reasons[0]}，共 {len(reasons)} 項")
        else:
            self.comparability_badge.setText(f"{conclusion}{reason_text}")
        self.comparability_badge.setToolTip(f"{conclusion}{reason_text}")
        self._style_comparability_badge(COMPARABILITY_TONES[status])

    def _style_comparability_badge(self, color: str) -> None:
        self.comparability_badge.setStyleSheet(
            f"background: {MIDNIGHT_ANALYST.surface_2}; color: {MIDNIGHT_ANALYST.text_primary}; "
            f"border: 1px solid {MIDNIGHT_ANALYST.border}; border-left: 5px solid {color}; "
            f"border-radius: {MIDNIGHT_ANALYST.radius_panel}px; padding: 9px 12px;"
        )

    def _build_params_diff(self, runs: list[ResearchRunMetadataDTO]) -> pd.DataFrame:
        conditions = comparison_conditions(runs)
        rows = []
        for key, values in conditions:
            state = condition_state(values)
            differs = state == "不同"
            status = {"不同": "● 有差異", "未核齊": "？原值未齊", "相同": "一致"}[state]
            if differs and condition_has_missing(values):
                status = "● 有差異（原值未齊）"
            row = {"parameter": key, "狀態": status, "differs": differs}
            row.update((run.run_id, value) for run, value in zip(runs, values))
            rows.append(row)
        return pd.DataFrame(
            rows, columns=["parameter", "狀態", *(run.run_id for run in runs), "differs"], dtype=object
        ).sort_values("differs", ascending=False, kind="stable", ignore_index=True)

    def _flatten_run_dicts(
        self, runs: list[ResearchRunMetadataDTO], field_name: str
    ) -> pd.DataFrame:
        mapping = {
            run.run_id: getattr(run, field_name)
            for run in runs
        }
        return self._flatten_mapping_by_run(mapping)

    def _flatten_mapping_by_run(self, mapping: dict[str, dict[str, Any]]) -> pd.DataFrame:
        rows = []
        for run_id, values in mapping.items():
            flattened = self._flatten_dict(values)
            if not flattened:
                rows.append({"run_id": run_id, "key": "", "value": ""})
                continue
            for key, value in flattened.items():
                rows.append({"run_id": run_id, "key": key, "value": value})
        return pd.DataFrame(rows)

    def _flatten_dict(self, value: dict[str, Any], prefix: str = "") -> dict[str, Any]:
        flattened: dict[str, Any] = {}
        for key, item in value.items():
            full_key = f"{prefix}.{key}" if prefix else str(key)
            if isinstance(item, dict):
                flattened.update(self._flatten_dict(item, full_key))
            else:
                flattened[full_key] = item
        return flattened

    def _normalized_equity_frame(self, normalized: dict[str, pd.DataFrame]) -> pd.DataFrame:
        rows = []
        for run_id, frame in normalized.items():
            for record in frame.to_dict(orient="records"):
                rows.append({"run_id": run_id, **record})
        return pd.DataFrame(rows)

    def _new_table(self) -> QTableView:
        table = QTableView()
        apply_financial_table_style(table)
        table.setSortingEnabled(True)
        table.sortByColumn(-1, Qt.SortOrder.AscendingOrder)
        table.setSelectionBehavior(QTableView.SelectRows)
        table.horizontalHeader().setStretchLastSection(True)
        return table

    def _new_summary_label(self, text: str) -> QLabel:
        label = QLabel(text)
        label.setWordWrap(True)
        label.setTextInteractionFlags(Qt.TextSelectableByMouse)
        label.setAlignment(Qt.AlignTop | Qt.AlignLeft)
        label.setStyleSheet(
            f"color: {MIDNIGHT_ANALYST.text_secondary}; font-size: 12px; line-height: 145%;"
        )
        return label

    def _new_summary_table(self) -> QTableWidget:
        table = QTableWidget()
        table.setEditTriggers(QTableWidget.NoEditTriggers)
        table.setSelectionMode(QTableWidget.NoSelection)
        table.setFocusPolicy(Qt.NoFocus)
        table.verticalHeader().setVisible(False)
        table.setAlternatingRowColors(True)
        table.setStyleSheet(
            f"""
            QTableWidget {{
                background: {MIDNIGHT_ANALYST.surface_1};
                alternate-background-color: {MIDNIGHT_ANALYST.surface_2};
                color: {MIDNIGHT_ANALYST.text_primary};
                gridline-color: {MIDNIGHT_ANALYST.border_subtle};
                border: 1px solid {MIDNIGHT_ANALYST.border};
                border-radius: {MIDNIGHT_ANALYST.radius_panel}px;
            }}
            QHeaderView::section {{
                background: {MIDNIGHT_ANALYST.surface_2};
                color: {MIDNIGHT_ANALYST.text_secondary};
                padding: 5px 7px;
                border: 0;
                border-right: 1px solid {MIDNIGHT_ANALYST.border};
                border-bottom: 1px solid {MIDNIGHT_ANALYST.border};
                font-weight: 700;
            }}
            QTableWidget::item {{
                padding: 5px 7px;
            }}
            """
        )
        return table

    def _wrap_summary(self, title: str, label: QLabel, extra_widget: QWidget | None = None) -> QFrame:
        frame = QFrame()
        frame.setObjectName("registryCompareSummaryCard")
        frame.setStyleSheet(
            f"#registryCompareSummaryCard {{ background: {MIDNIGHT_ANALYST.surface_1}; "
            f"border: 1px solid {MIDNIGHT_ANALYST.border}; "
            f"border-radius: {MIDNIGHT_ANALYST.radius_panel}px; }}"
        )
        layout = QVBoxLayout(frame)
        layout.setContentsMargins(12, 10, 12, 10)
        layout.setSpacing(8)
        title_label = QLabel(title)
        title_label.setStyleSheet(
            f"color: {MIDNIGHT_ANALYST.text_primary}; font-size: 13px; font-weight: 800;"
        )
        layout.addWidget(title_label)
        layout.addWidget(label, 1)
        if extra_widget is not None:
            layout.addWidget(extra_widget, 2)
        return frame

    def _wrap_table(self, title: str, table: QTableView) -> QGroupBox:
        group = QGroupBox(title)
        layout = QVBoxLayout(group)
        layout.addWidget(table)
        return group

    def _set_table_model(self, table: QTableView, frame: pd.DataFrame) -> None:
        if table is self.params_diff_table and "differs" in frame.columns:
            labels = {key: self._label_for_key(key) for key in frame["parameter"]}
            model: PandasTableModel = _ComparisonDifferenceModel(frame, labels, self._run_aliases)
            model.setVisibleColumns([column for column in frame.columns if column != "differs"])
        else:
            model = PandasTableModel(frame, sort_key=research_sort_key)
        table.setModel(model)
        table.resizeColumnsToContents()
        header = table.horizontalHeader()
        if header is not None and model is not None:
            for col in range(model.columnCount()):
                if header.sectionSize(col) > 280:
                    header.resizeSection(col, 280)
            if table is self.params_diff_table and model.columnCount() > 2:
                header.setStretchLastSection(False)
                header.setMinimumSectionSize(92)
                for column in range(2, model.columnCount()):
                    header.setSectionResizeMode(column, QHeaderView.ResizeMode.Stretch)
                if model.rowCount() > 0:
                    table.setMinimumHeight(min(260, 42 + model.rowCount() * 30))

    def _params_summary_text(self, frame: pd.DataFrame) -> str:
        if frame.empty:
            return "沒有參數可比較。"
        diff_frame = frame[frame["differs"] == True] if "differs" in frame.columns else frame
        if diff_frame.empty:
            return "未觀測到已知差異；仍請查看未核齊的原值。" if (frame["狀態"] == "？原值未齊").any() else "參數一致：目前選取的 run 沒有觀測到參數差異。"
        lines: list[str] = []
        run_columns = [col for col in diff_frame.columns if col not in {"parameter", "differs", "狀態"}]
        for _, row in diff_frame.head(8).iterrows():
            values = " / ".join(
                f"{self._alias_for_run(str(run_id))}={self._format_summary_value(row[run_id])}"
                for run_id in run_columns
            )
            lines.append(f"• {self._label_for_key(str(row['parameter']))}：{values}")
        remaining = len(diff_frame) - len(lines)
        if remaining > 0:
            lines.append(f"• 另有 {remaining} 個差異參數，完整內容保留於資料 model。")
        return "\n".join(lines)

    def _run_mapping_summary_text(self, frame: pd.DataFrame, empty_text: str) -> str:
        if frame.empty:
            return empty_text
        lines: list[str] = []
        for run_id, run_frame in frame.groupby("run_id", sort=False):
            pairs: list[str] = []
            for _, row in run_frame.head(5).iterrows():
                key = str(row.get("key", "")).strip()
                value = self._format_summary_value(row.get("value", ""))
                if not key and not value:
                    continue
                pairs.append(f"{self._label_for_key(key)}={value}" if key else value)
            summary = "；".join(pairs) if pairs else "沒有可顯示欄位"
            extra = max(len(run_frame) - 5, 0)
            suffix = f"；另 {extra} 項" if extra else ""
            lines.append(f"• {self._alias_for_run(str(run_id))}：{summary}{suffix}")
        return "\n".join(lines)

    def _render_metrics_summary_table(self, frame: pd.DataFrame) -> None:
        if frame.empty:
            self.metrics_summary_table.setRowCount(0)
            self.metrics_summary_table.hide()
            self.metrics_summary_label.show()
            self.metrics_summary_label.setText("尚無指標資料。")
            return

        pivot: dict[str, dict[str, Any]] = {}
        aliases: list[str] = []
        for run_id, run_frame in frame.groupby("run_id", sort=False):
            alias = self._alias_for_run(str(run_id))
            aliases.append(alias)
            for _, row in run_frame.iterrows():
                key = str(row.get("key", "")).strip()
                if not key:
                    continue
                pivot.setdefault(key, {})[alias] = row.get("value")

        if not pivot:
            self.metrics_summary_table.hide()
            self.metrics_summary_label.show()
            self.metrics_summary_label.setText("尚無可顯示的指標欄位。")
            return

        row_keys = list(pivot)
        self.metrics_summary_table.setColumnCount(len(aliases) + 1)
        self.metrics_summary_table.setRowCount(len(row_keys))
        self.metrics_summary_table.setHorizontalHeaderLabels(["指標", *aliases])
        for row_index, key in enumerate(row_keys):
            label = self._label_for_key(key)
            label_item = QTableWidgetItem(label)
            label_item.setToolTip(label)
            self.metrics_summary_table.setItem(row_index, 0, label_item)
            for column_index, alias in enumerate(aliases, start=1):
                raw = pivot[key].get(alias)
                display = self._format_metric_value(key, raw)
                item = ResearchSortItem(display, raw)
                item.setToolTip(f"原保存值 {raw}" if raw is not None else "原保存來源未提供可用數值")
                self.metrics_summary_table.setItem(row_index, column_index, item)

        self.metrics_summary_table.resizeColumnsToContents()
        header = self.metrics_summary_table.horizontalHeader()
        header.setSectionResizeMode(0, QHeaderView.ResizeToContents)
        for column_index in range(1, self.metrics_summary_table.columnCount()):
            header.setSectionResizeMode(column_index, QHeaderView.Stretch)
        self.metrics_summary_table.setMinimumHeight(min(260, 42 + len(row_keys) * 31))
        self.metrics_summary_label.setText("主要指標對照：")
        self.metrics_summary_label.show()
        self.metrics_summary_table.show()

    def _short_run_id(self, run_id: str) -> str:
        if len(run_id) <= 18:
            return run_id
        return f"{run_id[:12]}…{run_id[-4:]}"

    @staticmethod
    def _compact_identity_part(value: str, *, limit: int) -> str:
        compact = " ".join(str(value).split())
        if len(compact) <= limit:
            return compact
        return f"{compact[: limit - 1]}…"

    def _prepare_run_aliases(self, runs: list[ResearchRunMetadataDTO]) -> None:
        labels = ["A", "B", "C", "D", "E"]
        self._run_aliases = {
            run.run_id: labels[index] for index, run in enumerate(runs[: len(labels)])
        }
        self._run_display_names = {
            run.run_id: f"{run.run_name}｜{self._run_type_label(run.run_type)}｜{run.strategy_id}"
            for run in runs
        }

    def _alias_for_run(self, run_id: str) -> str:
        return self._run_aliases.get(run_id, self._short_run_id(run_id))

    def _selected_runs_summary(self, runs: list[ResearchRunMetadataDTO]) -> str:
        if not runs:
            return "尚未選取比較 run。"
        lines = ["比較代號："]
        for run in runs:
            alias = self._alias_for_run(run.run_id)
            lines.append(
                f"{alias}：{run.run_name}｜{self._run_type_label(run.run_type)}｜{run.strategy_id}｜{run.created_at[:16]}"
            )
        return "\n".join(lines)

    def _label_for_key(self, key: str) -> str:
        labels = {
            "allocation_method": "配置方式",
            "annual_return": "年化報酬",
            "avg_holding_days": "平均持有天數",
            "buy_confirm_days": "買進確認天數",
            "buy_quantile_bp": "買進百分位門檻",
            "buy_score": "買進分數",
            "capital_used": "已用資金",
            "capital": "原本金",
            "cooldown_days": "冷卻天數",
            "credibility_status": "可信度狀態",
            "credibility_warning_count": "可信度警告數",
            "end_date": "結束日期",
            "start_date": "開始日期",
            "data_cutoff_date": "資料截至日",
            "data_fingerprint": "資料指紋",
            "data_quality": "資料品質",
            "source_quality": "來源品質",
            "execution_price": "成交假設",
            "execution_contract": "執行契約",
            "execution_fill_count": "實際成交筆數",
            "fee_bps": "手續費假設 (bps)",
            "slippage_bps": "滑價假設 (bps)",
            "sizing_mode": "部位配置",
            "universe": "標的",
            "run_status": "完成狀態",
            "price_input_preparation": "行情前處理",
            "stop_loss_bp": "停損 (bp)",
            "take_profit_bp": "停利 (bp)",
            "terminal_position": "期末未平倉",
            "ending_cash": "期末現金",
            "expectancy": "期望值",
            "holding_days": "持有天數",
            "initial_capital": "初始資金",
            "max_drawdown": "最大回撤",
            "profit_factor": "獲利因子",
            "sharpe_ratio": "Sharpe 比率",
            "taiex.excess_return_bp": "相對大盤超額報酬 bp",
            "total_return": "總報酬",
            "total_trades": "完成進出場配對",
            "trend.trades": "趨勢交易數",
            "win_rate": "勝率",
        }
        return labels.get(key, key.replace("_", " "))

    def _format_metric_value(self, key: str, value: Any) -> str:
        if value is None:
            return "未知"
        if key == "terminal_position":
            return f"有（{value:,} 股）" if value > 0 else "無（0 股）"
        if key in {"annual_return", "expectancy", "max_drawdown", "total_return", "win_rate"}:
            try:
                number = Decimal(str(value))
            except InvalidOperation:
                return "未知"
            return f"{number * Decimal(100):,.2f}%" if number.is_finite() else "未知"
        return self._format_summary_value(value)

    def _format_summary_value(self, value: Any) -> str:
        if value is None:
            return "空白"
        text = str(value).strip()
        if not text:
            return "空白"
        try:
            number = Decimal(text)
        except InvalidOperation:
            number = None
        if number is not None and number.is_finite():
            return f"{number:.4f}".rstrip("0").rstrip(".")
        if text == "equal_weight":
            return "等權重"
        if text == "limited":
            return "樣本有限"
        if len(text) > 32:
            return f"{text[:18]}…{text[-8:]}"
        return text
