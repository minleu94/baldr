"""整理既有選股研究來源，並唯讀呈現來源回傳的母體漏斗。"""

from __future__ import annotations

from dataclasses import dataclass
from collections.abc import Mapping
from html import escape
from typing import Any, Callable, cast
from weakref import WeakSet

from PySide6.QtCore import QEvent, QObject, QPoint, QSignalBlocker, Qt, QTimer
from PySide6.QtGui import QColor, QPainter, QStandardItemModel
from PySide6.QtWidgets import (
    QApplication,
    QComboBox,
    QBoxLayout,
    QFrame,
    QGridLayout,
    QGroupBox,
    QAbstractButton,
    QLabel,
    QLayout,
    QSizePolicy,
    QSplitter,
    QVBoxLayout,
    QHBoxLayout,
    QPushButton,
    QStackedWidget,
    QTableView,
    QToolButton,
    QWidget,
    QScrollArea,
)
from ui_qt.widgets.layout_helpers import (
    bind_scroll_area_viewport_width,
    create_more_actions_button,
)
from ui_qt.widgets.theme_widgets import CollapsibleSectionPanel, EmptyStatePanel
from ui_qt.widgets.screener_lens_rail import ScreenerLensItem, ScreenerLensRail
from ui_qt.widgets.screener_context_header import ScreenerContextHeader
from ui_qt.widgets.screener_drawer import ScreenerDrawer
from ui_qt.widgets.screener_combined_panel import ScreenerCombinedPanel
from ui_qt.widgets.screener_responsive_results import ScreenerResponsiveResults
from ui_qt.widgets.page_header import PageHeader
from ui_qt.widgets.screener_custom_filter_panel import ScreenerCustomFilterWorkspace
from app_module.screener_lens_projection import (
    CombinedLensProjection,
    LensProjectionError,
    LensResult,
    project_combined_lenses,
)
from ui_qt.theme import MIDNIGHT_ANALYST
from ui_qt.views.daily_recommendation_list import DailyRecommendationList
from ui_qt.views.screener_workflow_contract import (
    ScreenerWorkflowSnapshot,
    same_screener_version,
)


@dataclass(frozen=True, slots=True)
class FunnelMetric:
    """保存一個結果所附的母體計數；缺值維持未提供。"""

    domain: str
    denominator: int | None
    match: int | None = None
    no_match: int | None = None
    unknown: int | None = None
    not_evaluated: int | None = None
    not_applicable: int | None = None


@dataclass(frozen=True, slots=True)
class FunnelProjection:
    """呈現所選查詢結果攜帶的來源計數。"""

    schema: str | None
    data_date: str | None
    source_identity: str | None
    query_identity: str | None
    metrics: tuple[FunnelMetric, ...]
    available: bool


_FUNNEL_DISTRIBUTION_STATES = (
    ("match", "符合", "#60A5FA"),
    ("no_match", "不符合", "#52677E"),
    ("unknown", "未知", "#E1A94B"),
    ("not_evaluated", "未評估", "#71839A"),
    ("not_applicable", "不適用", "#927BC6"),
)
_FUNNEL_DISTRIBUTION_LIMIT = 6


class _ResizeCallbackFilter(QObject):
    """在宿主寬度變更時更新局部響應式控制排列。"""

    def __init__(self, callback: Callable[[int], None], parent: QWidget) -> None:
        super().__init__(parent)
        self._callback = callback

    def eventFilter(self, watched: QObject, event: QEvent) -> bool:  # noqa: N802
        if isinstance(watched, QWidget) and event.type() == QEvent.Type.Resize:
            self._callback(watched.width())
        return False


def _complete_funnel_distribution(
    metric: FunnelMetric,
) -> tuple[int, int, int, int, int] | None:
    """只接受五態完整、非負，且分母與原值總和相等的計數。"""

    denominator = metric.denominator
    counts = (
        metric.match,
        metric.no_match,
        metric.unknown,
        metric.not_evaluated,
        metric.not_applicable,
    )
    if (
        type(denominator) is not int
        or denominator < 0
        or any(type(count) is not int or count < 0 for count in counts)
        or sum(counts) != denominator
    ):
        return None
    return cast(tuple[int, int, int, int, int], counts)


class _FunnelDistributionBar(QWidget):
    """單一母體條件的五態相對分布；不比較或累加不同條件。"""

    def __init__(
        self,
        metric: FunnelMetric,
        counts: tuple[int, int, int, int, int],
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._denominator = metric.denominator
        self._counts = counts
        self.setMinimumWidth(100)
        self.setMinimumHeight(14)
        self.setMaximumHeight(18)
        self.setAccessibleName(f"{metric.domain}五態狀態分布")
        details = "；".join(
            f"{label} {count}"
            for (_key, label, _color), count in zip(
                _FUNNEL_DISTRIBUTION_STATES, counts
            )
        )
        description = f"{metric.domain}；分母 {metric.denominator}；{details}"
        self.setAccessibleDescription(description)
        self.setToolTip(description)

    def paintEvent(self, _event: object) -> None:  # noqa: N802 - Qt callback name.
        denominator = self._denominator
        if type(denominator) is not int or denominator <= 0:
            return
        bounds = self.rect().adjusted(0, 1, -1, -1)
        if bounds.width() <= 2 or bounds.height() <= 0:
            return
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(MIDNIGHT_ANALYST.surface_3))
        painter.drawRoundedRect(bounds, 4, 4)
        inner = bounds.adjusted(1, 1, -1, -1)
        available_width = inner.width()
        previous_edge = 0
        accumulated = 0
        for (_key, _label, color), count in zip(
            _FUNNEL_DISTRIBUTION_STATES, self._counts
        ):
            accumulated += count
            edge = accumulated * available_width // denominator
            segment_width = edge - previous_edge
            if count > 0 and segment_width > 0:
                painter.fillRect(
                    inner.left() + previous_edge,
                    inner.top(),
                    segment_width,
                    inner.height(),
                    QColor(color),
                )
            previous_edge = edge
        painter.end()


@dataclass(frozen=True, slots=True)
class _Source:
    key: str
    label: str
    widget: QWidget
    outer_widget: QWidget
    inner_tabs: Any | None = None
    ml: bool = False


_DOMAIN_FIELDS = (
    ("技術", "technical_truth_counts"),
    ("均線", "ma_truth_counts"),
    ("KDJ", "kdj_truth_counts"),
    ("波動", "volatility_truth_counts"),
    ("官方＋技術條件", "composite_truth_counts"),
    ("硬性資格", "hard_eligible_truth_counts"),
    ("可評估", "active_evaluable_truth_counts"),
    ("價格條件", "price_truth_counts"),
    ("最終條件", "final_truth_counts"),
)


def _truth_map(value: object) -> dict[str, int] | None:
    if isinstance(value, Mapping):
        result = value
    elif isinstance(value, tuple):
        try:
            keys = [item[0] for item in value if isinstance(item, tuple) and len(item) == 2]
            if (
                len(keys) != len(value)
                or any(type(key) is not str for key in keys)
                or len(keys) != len(set(keys))
            ):
                return None
            result = dict(value)
        except (TypeError, ValueError):
            return None
    else:
        return None
    states = ("match", "no_match", "unknown", "not_evaluated", "not_applicable")
    if any(state not in result for state in states):
        return None
    picked: dict[str, int] = {}
    for state in states:
        count = result[state]
        if type(count) is not int or count < 0:
            return None
        picked[state] = count
    return picked


def _identity_text(value: object) -> str | None:
    if (
        not isinstance(value, str)
        or len(value) != 64
        or any(character not in "0123456789abcdef" for character in value)
    ):
        return None
    return value[:12]


def _date_text(value: object) -> str | None:
    if value is None:
        return None
    isoformat = getattr(value, "isoformat", None)
    if callable(isoformat):
        rendered = isoformat()
        return rendered if isinstance(rendered, str) and rendered else None
    return value if isinstance(value, str) and value else None


def project_result_funnel(view: object) -> FunnelProjection:
    """只讀公開結果計數，不以列資料或頁面長度推估母體。"""

    result = getattr(view, "current_result", None)
    page = getattr(view, "current_page", None)
    owner = result if result is not None else page
    if owner is None:
        return FunnelProjection(None, None, None, None, (), False)

    query = getattr(owner, "query", None)
    schema = getattr(query, "schema_version", None)
    if not isinstance(schema, str) or not schema:
        schema = getattr(owner, "schema_version", None) or (
            type(query).__name__ if query is not None else None
        )
    if not isinstance(schema, str) or not schema:
        schema = None

    source = getattr(query, "source", None)
    if source is None:
        source = getattr(getattr(query, "f17_query", None), "source", None)
    date_value = getattr(source, "decision_date", None)
    if date_value is None:
        date_value = getattr(query, "decision_date", None)
    if date_value is None:
        date_value = getattr(getattr(query, "f17_query", None), "decision_date", None)
    source_identity = getattr(source, "source_identity_sha256", None)
    if source_identity is None:
        source_identity = getattr(owner, "source_identity_sha256", None)
    if source_identity is None:
        pins = getattr(owner, "source_pins", None)
        if isinstance(pins, tuple):
            pin_map = dict(pins)
            source_identity = pin_map.get("projection_group_session_identity_sha256")
            if source_identity is None:
                source_identity = pin_map.get("price_index_identity_sha256")
    query_identity = getattr(query, "query_identity_sha256", None)
    if query_identity is None:
        query_identity = getattr(owner, "query_identity_sha256", None)

    counts = getattr(owner, "counts", None)
    source_counts = getattr(owner, "source_counts", None)
    price_counts = getattr(owner, "price_counts", None)
    metrics: list[FunnelMetric] = []
    population = getattr(source_counts, "population", None)
    if population is None:
        population = source_counts
    if population is None:
        population = getattr(counts, "population", None)
    if population is None:
        base = getattr(counts, "base_f17_counts", None)
        population = getattr(base, "population", None)
    # v4 頁面直接攜帶已核驗的扁平母體計數，不能以可見列數替代。
    flat_population = population is None and hasattr(counts, "declared_count")
    if flat_population:
        population = counts
    declared = getattr(population, "declared_count", None)
    processed = getattr(population, "processed_count", None)
    if type(declared) is int and declared >= 0:
        metrics.append(FunnelMetric("來源母體", declared))
    elif population is not None:
        metrics.append(FunnelMetric("來源母體", None))
    if type(processed) is int and processed >= 0:
        metrics.append(FunnelMetric("來源已處理", processed))
    elif population is not None:
        metrics.append(FunnelMetric("來源已處理", None))
    pending = getattr(counts, "pending_count", getattr(population, "pending_count", None))
    excluded = getattr(counts, "excluded_count", getattr(population, "excluded_count", None))
    if type(pending) is int and pending >= 0:
        metrics.append(FunnelMetric("尚待處理", pending))
    if type(excluded) is int and excluded >= 0:
        metrics.append(FunnelMetric("來源排除", excluded))
    if flat_population:
        for domain, field in (
            ("來源納入", "included_count"),
            ("已處理但缺資料", "missing_data_count"),
            ("待處理且缺資料", "missing_data_pending_count"),
        ):
            value = getattr(population, field, None)
            metrics.append(FunnelMetric(domain, value if type(value) is int and value >= 0 else None))

    # F07 結果與頁面都帶有經核驗的來源計數及價格三態計數。
    if price_counts is None and page is not None:
        price_counts = getattr(page, "price_counts", None)
    if price_counts is not None:
        base_n = getattr(price_counts, "base_matching_count", None)
        match = getattr(price_counts, "pass_count", None)
        no_match = getattr(price_counts, "fail_count", None)
        unknown = getattr(price_counts, "unknown_count", None)
        if all(type(value) is int and value >= 0 for value in (base_n, match, no_match, unknown)):
            metrics.append(FunnelMetric("價格條件", base_n, match, no_match, unknown))
        else:
            metrics.append(FunnelMetric("價格條件", None))

    composite_counts = getattr(counts, "base_composite_counts", None)
    for domain, field in _DOMAIN_FIELDS:
        raw_truth = getattr(counts, field, None)
        if raw_truth is None and composite_counts is not None:
            raw_truth = getattr(composite_counts, field, None)
        truth = _truth_map(raw_truth)
        if truth is None:
            if raw_truth is not None:
                metrics.append(FunnelMetric(domain, None))
            continue
        denominator = sum(truth.values())
        metrics.append(
            FunnelMetric(
                domain,
                denominator,
                truth.get("match"),
                truth.get("no_match"),
                truth.get("unknown"),
                truth.get("not_evaluated"),
                truth.get("not_applicable"),
            )
        )

    # 官方條件 reader 以名稱成對保存完整三態及未評估計數。
    truth_counts = getattr(counts, "truth_counts", None)
    if isinstance(truth_counts, tuple):
        for name, state_counts in truth_counts:
            truth = _truth_map(
                {
                    "match": getattr(state_counts, "match", None),
                    "no_match": getattr(state_counts, "no_match", None),
                    "unknown": getattr(state_counts, "unknown", None),
                    "not_evaluated": getattr(state_counts, "not_evaluated", None),
                    "not_applicable": getattr(state_counts, "not_applicable", None),
                }
            )
            if truth is not None:
                metrics.append(
                    FunnelMetric(
                        str(name),
                        sum(truth.values()),
                        truth.get("match"),
                        truth.get("no_match"),
                        truth.get("unknown"),
                        truth.get("not_evaluated"),
                        truth.get("not_applicable"),
                    )
                )
            else:
                metrics.append(FunnelMetric(str(name), None))

    return FunnelProjection(
        schema,
        _date_text(date_value),
        _identity_text(source_identity),
        _identity_text(query_identity),
        tuple(metrics),
        bool(metrics),
    )


class UnifiedScreenerWorkspace:
    """在既有 RecommendationView 外提供來源選擇器。"""

    def __init__(
        self, recommendation_view: object, *, daily_list: DailyRecommendationList | None = None
    ) -> None:
        self.recommendation_view = recommendation_view
        self.daily_list = daily_list
        self.tabs = getattr(recommendation_view, "result_source_tabs")
        self.scroll = getattr(recommendation_view, "result_scroll")
        self.splitter: QSplitter = getattr(recommendation_view, "main_splitter")
        self.combo = QComboBox()
        self.combo.setObjectName("unifiedScreenerSourceSelector")
        self.combo.setAccessibleName("選擇其他研究資料來源")
        self.source_selector_label = QLabel("完整研究來源清單")
        self.source_selector_label.setObjectName("unifiedScreenerSourceSelectorLabel")
        self.source_selector_label.setStyleSheet(
            f"color: {MIDNIGHT_ANALYST.text_primary}; font-weight: 700;"
        )
        self.source_usage_label = QLabel("選擇來源只切換目前頁面；不會載入、核驗或查詢資料。")
        self.source_usage_label.setObjectName("unifiedScreenerSourceUsage")
        self.source_usage_label.setWordWrap(True)
        self.source_usage_label.setStyleSheet(
            f"color: {MIDNIGHT_ANALYST.text_secondary}; padding-left: 4px;"
        )
        self.banner = QLabel(
            "研究用｜查詢截至：未提供｜來源識別：未提供｜查詢識別：未提供｜格式：未提供"
        )
        self.banner.setObjectName("unifiedScreenerResearchNotice")
        self.banner.setWordWrap(True)
        self.funnel = QLabel("母體漏斗：未提供")
        self.funnel.setObjectName("unifiedScreenerFunnel")
        self.funnel.setWordWrap(True)
        self.funnel.setStyleSheet(f"color: {MIDNIGHT_ANALYST.text_secondary}; font-size: 12px;")
        self.funnel_details = CollapsibleSectionPanel("母體漏斗明細（可展開）", collapsed=True)
        self.funnel_details.setObjectName("unifiedScreenerFunnelDetails")
        self._compact_disclosure(self.funnel_details)
        self.funnel_distribution_notice = QLabel("")
        self.funnel_distribution_notice.setObjectName("unifiedScreenerDistributionNotice")
        self.funnel_distribution_notice.setWordWrap(True)
        self.funnel_distribution_notice.setStyleSheet(
            f"color: {MIDNIGHT_ANALYST.text_secondary}; font-size: 11px;"
        )
        self.funnel_details.content_layout.addWidget(self.funnel_distribution_notice)
        self.funnel_distribution_legend = QWidget()
        self.funnel_distribution_legend.setObjectName("unifiedScreenerDistributionLegend")
        legend_layout = QHBoxLayout(self.funnel_distribution_legend)
        legend_layout.setContentsMargins(0, 0, 0, 0)
        legend_layout.setSpacing(8)
        self._distribution_rows: dict[str, QWidget] = {}
        self._distribution_layout = QVBoxLayout()
        self._distribution_layout.setContentsMargins(0, 0, 0, 0)
        self._distribution_layout.setSpacing(2)
        self.funnel_distribution_rows = QWidget()
        self.funnel_distribution_rows.setObjectName("unifiedScreenerDistributionRows")
        self.funnel_distribution_rows.setLayout(self._distribution_layout)
        self.funnel_distribution_rows.setMaximumHeight(
            _FUNNEL_DISTRIBUTION_LIMIT * 20 + 2
        )
        self.funnel_distribution_legend.setVisible(False)
        self.funnel_distribution_rows.setVisible(False)
        self._distribution_signature: object | None = None
        for _key, label, color in _FUNNEL_DISTRIBUTION_STATES:
            legend_item = QLabel(f"■ {label}")
            legend_item.setStyleSheet(f"color: {color}; font-size: 10px;")
            legend_layout.addWidget(legend_item)
        legend_layout.addStretch(1)
        self.funnel_details.content_layout.addWidget(self.funnel_distribution_legend)
        self.funnel_details.content_layout.addWidget(self.funnel_distribution_rows)
        self.funnel_detail_text = QLabel("")
        self.funnel_detail_text.setObjectName("unifiedScreenerFunnelDetailText")
        self.funnel_detail_text.setWordWrap(True)
        self.funnel_detail_text.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self.funnel_details.content_layout.addWidget(self.funnel_detail_text)
        self.disabled_note = QLabel(
            "條件捷徑會替換技術規則條件並立即執行唯讀查詢；手動調整條件請按上方「執行查詢」。"
        )
        self.disabled_note.setObjectName("unifiedScreenerUsageHint")
        self.disabled_note.setWordWrap(True)
        self._set_usage_note(self.disabled_note, "info")
        self.quick_routes = QVBoxLayout()
        self.quick_routes.setContentsMargins(0, 0, 0, 0)
        self.quick_routes.setSpacing(4)
        self.technical_source_entry_button = QPushButton("前往來源核驗區")
        self.technical_source_entry_button.setObjectName("unifiedScreenerTechnicalSourceEntry")
        self.technical_source_entry_button.setAccessibleName("前往目前來源的核驗控制")
        self.technical_source_entry_button.setMinimumHeight(34)
        self.technical_source_entry_button.setToolTip(
            "展開目前來源的核驗區；不會替你選版本、核驗來源或執行查詢。"
        )
        self.entry_guidance = QLabel(
            "流程：選研究資料 → 設定條件並核驗來源 → 查看結果。"
            "各來源的核驗順序不同；依各步驟提示操作，結果沿用該來源的資料日期與限制。"
        )
        self.entry_guidance.setObjectName("unifiedScreenerEntryGuidance")
        self.entry_guidance.setWordWrap(True)
        self.entry_guidance.setAccessibleName("綜合選股開始方式")
        self.entry_guidance.setStyleSheet(
            f"color: {MIDNIGHT_ANALYST.text_primary}; font-weight: 600; padding: 2px 4px;"
        )
        self.workflow_panel = QGroupBox("選股流程")
        self.workflow_panel.setObjectName("unifiedScreenerWorkflow")
        self.workflow_panel.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Maximum)
        self.workflow_compact_bar = QWidget()
        self.workflow_compact_bar.setObjectName("unifiedScreenerCompactWorkflow")
        compact_layout = QBoxLayout(
            QBoxLayout.Direction.LeftToRight, self.workflow_compact_bar
        )
        compact_layout.setContentsMargins(6, 3, 6, 3)
        compact_layout.setSpacing(8)
        self.workflow_compact_summary = QLabel()
        self.workflow_compact_summary.setObjectName("unifiedScreenerCompactSummary")
        self.workflow_compact_summary.setWordWrap(True)
        self.workflow_compact_summary.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        compact_layout.addWidget(self.workflow_compact_summary, 1)
        compact_actions = QHBoxLayout()
        compact_actions.setContentsMargins(0, 0, 0, 0)
        compact_actions.setSpacing(6)
        self.workflow_expand_button = QPushButton("展開選股步驟與條件")
        self.workflow_expand_button.setObjectName("unifiedScreenerExpandWorkflow")
        self.workflow_expand_button.clicked.connect(self._expand_compact_workflow)
        compact_actions.addWidget(self.workflow_expand_button)
        self.workflow_compact_conditions_button = QPushButton("條件欄")
        self.workflow_compact_conditions_button.setObjectName("unifiedScreenerCompactConditions")
        self.workflow_compact_conditions_button.setToolTip("展開或收合目前來源的左側條件抽屜")
        self.workflow_compact_conditions_button.clicked.connect(self.open_technical_conditions)
        compact_actions.addWidget(self.workflow_compact_conditions_button)
        self.workflow_compact_results_button = QPushButton("查看目前結果")
        self.workflow_compact_results_button.setObjectName("unifiedScreenerCompactResults")
        self.workflow_compact_results_button.clicked.connect(self._show_compact_results)
        compact_actions.addWidget(self.workflow_compact_results_button)
        compact_layout.addLayout(compact_actions, 0)
        self.workflow_compact_bar.hide()
        self.workflow_collapse_button = QPushButton("收合步驟，增加結果空間")
        self.workflow_collapse_button.setObjectName("unifiedScreenerCollapseWorkflow")
        self.workflow_collapse_button.clicked.connect(self._collapse_compact_workflow)
        self.workflow_collapse_button.hide()
        workflow_layout = QBoxLayout(QBoxLayout.Direction.LeftToRight, self.workflow_panel)
        workflow_layout.setContentsMargins(6, 4, 6, 4)
        workflow_layout.setSpacing(6)
        self.workflow_data_card, self.workflow_data_status = self._workflow_card(
            "1 選來源與核驗", "unifiedScreenerWorkflowData", self.technical_source_entry_button
        )
        self.workflow_condition_button = QPushButton("設定篩選條件")
        self.workflow_condition_button.setObjectName("unifiedScreenerWorkflowConditionsAction")
        self.workflow_condition_button.setToolTip("展開目前來源的實際條件控制；不會執行查詢。")
        self.workflow_condition_card, self.workflow_condition_status = self._workflow_card(
            "2 條件", "unifiedScreenerWorkflowCondition", self.workflow_condition_button
        )
        self.workflow_results_button = QPushButton("執行查詢")
        self.workflow_results_button.setObjectName("unifiedScreenerWorkflowResultsAction")
        self.workflow_results_button.setToolTip(
            "條件有變更時執行目前已核驗來源的唯讀查詢；無變更時定位既有結果。"
        )
        self.workflow_results_card, self.workflow_results_status = self._workflow_card(
            "3 查詢與結果", "unifiedScreenerWorkflowResults", self.workflow_results_button
        )
        for card in (
            self.workflow_data_card,
            self.workflow_condition_card,
            self.workflow_results_card,
        ):
            card.setMinimumWidth(0)
            card.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
            workflow_layout.addWidget(card, 1)
        self.source_routes = QVBoxLayout()
        self.source_routes.setContentsMargins(4, 2, 4, 2)
        self.source_routes.setSpacing(4)
        self.step_progress_header = self._build_step_progress_header()
        self.source_routes.addWidget(self.step_progress_header)
        self.source_route_group_label = QLabel("主要研究來源（篩選用，非推薦）")
        self.source_route_group_label.setObjectName("unifiedScreenerSourceGroupLabel")
        self.source_route_group_label.setStyleSheet(
            f"color: {MIDNIGHT_ANALYST.text_primary}; font-weight: 700;"
        )
        source_route_header = QHBoxLayout()
        source_route_header.addWidget(self.source_route_group_label, 1)
        self.source_choices_toggle = QPushButton("收合來源選擇")
        self.source_choices_toggle.setObjectName("unifiedScreenerSourceChoicesToggle")
        self.source_choices_toggle.setCheckable(True)
        self.source_choices_toggle.setChecked(True)
        self.source_choices_toggle.setAccessibleName("收合主要研究來源選擇")
        self.source_choices_toggle.toggled.connect(self._set_source_choices_expanded)
        source_route_header.addWidget(self.source_choices_toggle)
        self.source_routes.addLayout(source_route_header)
        self.source_route_grid = QGridLayout()
        self.source_route_grid.setContentsMargins(0, 0, 0, 0)
        self.source_route_grid.setHorizontalSpacing(6)
        self.source_route_grid.setVerticalSpacing(6)
        self.source_route_cards: dict[str, QFrame] = {}
        self.source_route_description_labels: dict[str, QLabel] = {}
        self.source_route_status_labels: dict[str, QLabel] = {}
        self.quick_route_buttons: dict[str, QPushButton] = {}
        for index, (key, label, description) in enumerate((
            (
                "official_technical_revenue",
                "月營收研究｜官方＋技術",
                "適合把月營收變化與技術條件一起篩選；來源包含官方限制資料。",
            ),
            (
                "official_technical_price",
                "股價條件研究｜官方＋技術",
                "適合搭配股價區間、技術條件與官方限制資料，縮小研究範圍。",
            ),
            (
                "price_universe",
                "技術價量研究｜價格母體",
                "適合只用保存的價格資料與技術條件；不含月營收或官方限制資料。",
            ),
        )):
            card = QFrame()
            card.setObjectName(f"unifiedScreenerRouteCard_{key}")
            card.setFrameShape(QFrame.Shape.StyledPanel)
            card.setStyleSheet(
                f"QFrame#unifiedScreenerRouteCard_{key} {{ background: {MIDNIGHT_ANALYST.surface_1}; "
                f"border: 1px solid {MIDNIGHT_ANALYST.border}; border-radius: 7px; }}"
            )
            card_layout = QVBoxLayout(card)
            card_layout.setContentsMargins(8, 5, 8, 5)
            card_layout.setSpacing(2)
            description_label = QLabel(description)
            description_label.setObjectName(f"unifiedScreenerRouteDescription_{key}")
            description_label.setWordWrap(True)
            description_label.setStyleSheet(
                f"color: {MIDNIGHT_ANALYST.text_secondary}; border: 0;"
            )
            card_layout.addWidget(description_label)
            button = QPushButton(label)
            button.setObjectName(f"unifiedScreenerRoute_{key}")
            button.setAccessibleName(f"選擇{label}來源")
            button.setAccessibleDescription(description)
            button.setMinimumHeight(32)
            button.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
            button.setToolTip(
                f"{description}選擇後，請到第 1 步明確選取並核驗保存資料，再設定條件和執行查詢。"
                "此入口只切換研究來源，不代表推薦，也不會自動載入或查詢。"
            )
            status = QLabel("來源尚未掛載")
            status.setObjectName(f"unifiedScreenerRouteStatus_{key}")
            status.setWordWrap(True)
            status.setStyleSheet(
                f"color: {MIDNIGHT_ANALYST.text_secondary}; font-size: 11px; border: 0;"
            )
            card_layout.addWidget(button)
            card_layout.addWidget(status)
            self.quick_route_buttons[key] = button
            self.source_route_cards[key] = card
            self.source_route_description_labels[key] = description_label
            self.source_route_status_labels[key] = status
            self._decorate_source_route_card(key, card, card_layout, button, description_label, status)
            self.source_route_grid.addWidget(card, index // 3, index % 3)
        self.source_route_choices = QWidget()
        self.source_route_choices.setObjectName("unifiedScreenerSourceChoices")
        self.source_route_choices.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Minimum)
        self.source_route_choices.setLayout(self.source_route_grid)
        self.source_routes.addWidget(self.source_route_choices)
        self.welcome_hero = self._build_welcome_hero()
        self.source_routes.addWidget(self.welcome_hero)
        self.source_recovery_panel = QFrame()
        self.source_recovery_panel.setObjectName("unifiedScreenerSourceRecovery")
        self.source_recovery_panel.setFrameShape(QFrame.Shape.StyledPanel)
        self.source_recovery_panel.setStyleSheet(
            f"QFrame#unifiedScreenerSourceRecovery {{ background: {MIDNIGHT_ANALYST.surface_2}; "
            f"border: 1px solid {MIDNIGHT_ANALYST.border}; border-radius: 7px; }}"
        )
        recovery_layout = QHBoxLayout(self.source_recovery_panel)
        recovery_layout.setContentsMargins(8, 6, 8, 6)
        recovery_layout.setSpacing(8)
        self.source_recovery_status = QLabel(
            "主要研究來源尚未掛載；可選擇已載入的研究頁，或先載入每日技術來源。"
        )
        self.source_recovery_status.setObjectName("unifiedScreenerSourceRecoveryStatus")
        self.source_recovery_status.setWordWrap(True)
        self.source_recovery_status.setStyleSheet(
            f"color: {MIDNIGHT_ANALYST.text_secondary}; border: 0;"
        )
        self.source_recovery_button = QPushButton("前往來源載入／核驗")
        self.source_recovery_button.setObjectName("unifiedScreenerSourceRecoveryAction")
        self.source_recovery_button.setAccessibleName(
            "在綜合選股工作區選擇已載入來源或前往來源核驗"
        )
        self.source_recovery_button.setMinimumHeight(34)
        self.source_recovery_button.setToolTip(
            "只展開既有來源選擇或核驗控制；不會自動選版本、載入來源或執行查詢。"
        )
        self.source_recovery_button.clicked.connect(self._open_source_recovery)
        recovery_layout.addWidget(self.source_recovery_status, 1)
        recovery_layout.addWidget(self.source_recovery_button)
        self.source_routes.addWidget(self.source_recovery_panel)
        quick_routes_header = QHBoxLayout()
        self.condition_recipe_group_label = QLabel("研究條件捷徑（篩選用，非推薦）")
        self.condition_recipe_group_label.setObjectName("unifiedScreenerConditionGroupLabel")
        self.condition_recipe_group_label.setStyleSheet(
            f"color: {MIDNIGHT_ANALYST.text_primary}; font-weight: 700;"
        )
        quick_routes_header.addWidget(self.condition_recipe_group_label)
        quick_routes_header.addStretch(1)
        self.quick_routes.addLayout(quick_routes_header)
        self.condition_recipe_layout = QGridLayout()
        self.condition_recipe_layout.setContentsMargins(0, 0, 0, 0)
        self.condition_recipe_layout.setHorizontalSpacing(6)
        self.condition_recipe_layout.setVerticalSpacing(2)
        self.condition_recipe_layout.setAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignTop)
        self.condition_recipe_buttons: dict[str, QPushButton] = {}
        for key, label, condition_meaning in (
            (
                "ma5_20_golden_cross",
                "均線｜MA5 上穿 MA20",
                "條件：5 日均線由下往上穿過 20 日均線。",
            ),
            (
                "kd_golden_cross",
                "KD｜K 上穿 D",
                "條件：KD 指標的 K 線由下往上穿過 D 線。",
            ),
            (
                "macd_golden_cross",
                "MACD｜快線上穿訊號線",
                "條件：MACD 快線由下往上穿過訊號線。",
            ),
        ):
            button = QPushButton(label)
            button.setObjectName(f"unifiedScreenerCondition_{key}")
            button.setMinimumHeight(28)
            button.setMaximumWidth(300)
            button.setSizePolicy(QSizePolicy.Fixed, QSizePolicy.Fixed)
            button.setToolTip(
                f"{condition_meaning}"
                "按下會套用這一個條件並查詢已核驗來源，不代表推薦。"
                "研究篩選捷徑，非推薦；會取代全部技術規則篩選，只保留此規則，並將組合設為 AND。"
                "來源、股票與排序等非規則條件保留。"
                "結果出現在下方表格；不代表資料資格或投資建議。"
            )
            button.setStyleSheet(
                f"QPushButton#unifiedScreenerCondition_{key} {{"
                f" background: {MIDNIGHT_ANALYST.surface_2}; color: {MIDNIGHT_ANALYST.text_primary};"
                f" border: 1px solid {MIDNIGHT_ANALYST.border}; border-radius: 14px; padding: 3px 12px; font-size: 11.5px; font-weight: 600; }}"
                f"QPushButton#unifiedScreenerCondition_{key}:hover:enabled {{ border-color: {MIDNIGHT_ANALYST.accent}; color: {MIDNIGHT_ANALYST.accent}; }}"
                f"QPushButton#unifiedScreenerCondition_{key}:disabled {{ color: {MIDNIGHT_ANALYST.text_muted}; border-color: {MIDNIGHT_ANALYST.border_subtle}; }}"
            )
            self.condition_recipe_buttons[key] = button
            self.condition_recipe_layout.addWidget(button, 0, len(self.condition_recipe_buttons) - 1)
        self.condition_recipe_hint = QLabel(
            "每個捷徑會取代全部技術規則篩選，只保留所選規則並設為 AND；"
            "來源、股票與排序等非規則條件保留。這不是推薦。"
            "按下後會使用目前已核驗的來源執行查詢，結果顯示於下方表格。"
        )
        self.condition_recipe_hint.setObjectName("unifiedScreenerConditionRecipeHint")
        self.condition_recipe_hint.setWordWrap(True)
        self.condition_recipe_hint.setAccessibleName("研究線索篩選的下一步")
        self.condition_recipe_hint.setStyleSheet(
            f"color: {MIDNIGHT_ANALYST.text_secondary}; padding-left: 4px;"
        )
        self.save_filter_button = QPushButton("儲存篩選條件")
        self.save_filter_button.setObjectName("unifiedScreenerSaveFilter")
        self.save_filter_button.setMinimumHeight(28)
        self.save_filter_button.setEnabled(False)
        self.save_filter_button.setAccessibleName("儲存目前的研究篩選條件")
        self.save_filter_button.setToolTip(
            "目前來源沒有可用的原生收藏流程。"
        )
        self.save_filter_button.clicked.connect(self.save_current_filter)
        self.save_filter_status_label = QLabel()
        self.save_filter_status_label.setObjectName("unifiedScreenerSaveFilterStatus")
        self.save_filter_status_label.setProperty("statusTone", "info")
        self.save_filter_status_label.setAccessibleName("研究篩選收藏狀態")
        self.save_filter_status_label.setWordWrap(False)
        self.save_filter_status_label.hide()
        quick_routes_header.addWidget(self.save_filter_button)
        self.header_more_button = create_more_actions_button(
            targets=[self.condition_recipe_hint, self.disabled_note],
            expanded=False,
            tooltip_collapsed="展開研究線索篩選說明與操作提示",
            tooltip_expanded="收合研究線索篩選說明與操作提示",
            accessible_name="研究線索篩選更多說明",
        )
        self.header_more_button.setObjectName("unifiedScreenerHeaderMore")
        quick_routes_header.addWidget(self.save_filter_status_label)
        quick_routes_header.addWidget(self.header_more_button)
        self.quick_routes.addLayout(self.condition_recipe_layout)
        self.condition_recipe_explanation = QLabel(
            "這三項是單一技術條件捷徑，不是完整策略或推薦；可用上方「選擇研究資料來源」切換其他篩選方式。"
        )
        self.condition_recipe_explanation.setObjectName("unifiedScreenerConditionExplanation")
        self.condition_recipe_explanation.setWordWrap(True)
        self.condition_recipe_explanation.setStyleSheet(
            f"color: {MIDNIGHT_ANALYST.text_secondary}; padding-left: 4px;"
        )
        self.quick_routes.addWidget(self.condition_recipe_explanation)
        self.condition_recipe_state = QLabel("請先選擇並核驗每日技術來源，才能使用條件捷徑。")
        self.condition_recipe_state.setObjectName("unifiedScreenerConditionAvailability")
        self.condition_recipe_state.setWordWrap(True)
        self.condition_recipe_state.setStyleSheet(
            f"color: {MIDNIGHT_ANALYST.text_secondary}; padding-left: 4px;"
        )
        self.quick_routes.addWidget(self.condition_recipe_state)
        self.quick_routes.addWidget(self.condition_recipe_hint)
        self.quick_routes.addWidget(self.disabled_note)
        self.unavailable_conditions = QLabel(
            "尚未接通：題材條件、財報條件、法人條件。月營收條件需選「月營收研究｜官方＋技術」來源。"
        )
        self.unavailable_conditions.setObjectName("unifiedScreenerUnavailableConditionDetails")
        self.unavailable_conditions.setWordWrap(True)

        self.host = QWidget(self.tabs.parentWidget())
        self.host.setObjectName("unifiedScreenerSourceHost")
        self.host.setMinimumHeight(0)
        self.host.setSizePolicy(
            QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Ignored
        )
        layout = QVBoxLayout(self.host)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(2)
        layout.addWidget(self.entry_guidance)
        layout.addLayout(self.source_routes)
        layout.addWidget(self.workflow_compact_bar)
        layout.addWidget(self.workflow_panel)
        layout.addWidget(self.workflow_collapse_button)
        self.more_source_options = CollapsibleSectionPanel(
            "其他研究來源（進階）", collapsed=True
        )
        self.more_source_options.setObjectName("unifiedScreenerMoreSources")
        self._compact_disclosure(self.more_source_options)
        self.more_source_options.content_layout.addWidget(self.source_selector_label)
        self.more_source_options.content_layout.addWidget(self.combo)
        self.more_source_options.content_layout.addWidget(self.source_usage_label)
        self.quick_routes_container = QWidget()
        self.quick_routes_container.setLayout(self.quick_routes)
        scope_funnel_row = QHBoxLayout()
        scope_funnel_row.setContentsMargins(0, 0, 0, 0)
        scope_funnel_row.setSpacing(8)
        self.research_scope = QLabel("研究用｜查詢截至：未提供；逐筆資料日依原表。")
        self.research_scope.setWordWrap(True)
        self.research_scope.setStyleSheet(f"color: {MIDNIGHT_ANALYST.text_secondary}; font-size: 11px;")
        scope_funnel_row.addWidget(self.research_scope, 1)
        self.inline_funnel_host = QWidget()
        self.inline_funnel_host.setObjectName("unifiedScreenerInlineFunnelHost")
        inline_funnel_layout = QHBoxLayout(self.inline_funnel_host)
        inline_funnel_layout.setContentsMargins(0, 0, 0, 0)
        inline_funnel_layout.setSpacing(6)
        self.inline_funnel_bar_slot = QHBoxLayout()
        self.inline_funnel_bar_slot.setContentsMargins(0, 0, 0, 0)
        inline_funnel_layout.addLayout(self.inline_funnel_bar_slot)
        inline_funnel_layout.addWidget(self.funnel, 0)
        scope_funnel_row.addWidget(self.inline_funnel_host, 0)
        self.source_details = CollapsibleSectionPanel(
            "資料日期、來源版本與可用條件", collapsed=True
        )
        self._compact_disclosure(self.source_details)
        self.source_details.content_layout.addWidget(self.banner)
        self.source_details.content_layout.addWidget(self.unavailable_conditions)

        # 方案 A 單一主工作區：頂部為緊湊上下文與來源/條件捷徑導覽，下方 100% 寬度交給單一主畫面（左條件抽屜＋右全高結果區），消除外層與內層疊床架屋的雙重左欄。
        self._workspace_body = QWidget()
        self._workspace_body.setObjectName("unifiedScreenerWorkspaceBody")
        self._workspace_body_layout = QBoxLayout(QBoxLayout.Direction.TopToBottom, self._workspace_body)
        self._workspace_body_layout.setContentsMargins(0, 2, 0, 0)
        self._workspace_body_layout.setSpacing(6)

        self._screener_left_panel = QFrame()
        self._screener_left_panel.setObjectName("unifiedScreenerLeftPanel")
        self._screener_left_panel.setFrameShape(QFrame.Shape.StyledPanel)
        self._screener_left_panel.setStyleSheet(
            f"QFrame#unifiedScreenerLeftPanel {{ background: {MIDNIGHT_ANALYST.surface_1}; "
            f"border: 1px solid {MIDNIGHT_ANALYST.border}; border-radius: 8px; }}"
        )
        self._screener_left_panel.setSizePolicy(
            QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Maximum
        )
        left_panel_layout = QVBoxLayout(self._screener_left_panel)
        left_panel_layout.setContentsMargins(8, 4, 8, 4)
        left_panel_layout.setSpacing(3)

        top_context_row = QHBoxLayout()
        top_context_row.setContentsMargins(0, 0, 0, 0)
        top_context_row.setSpacing(8)
        left_panel_title = QLabel("篩選條件捷徑與來源工具")
        left_panel_title.setObjectName("unifiedScreenerLeftPanelTitle")
        left_panel_title.setStyleSheet(
            f"color: {MIDNIGHT_ANALYST.text_primary}; font-weight: 700; font-size: 12.5px; border: 0;"
        )
        top_context_row.addWidget(left_panel_title)
        top_context_row.addStretch(1)
        self.shortcut_drawer_toggle = QToolButton()
        self.shortcut_drawer_toggle.setObjectName("unifiedScreenerShortcutDrawerToggle")
        self.shortcut_drawer_toggle.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
        self.shortcut_drawer_toggle.setCheckable(True)
        self.shortcut_drawer_toggle.setChecked(True)
        self.shortcut_drawer_toggle.setAccessibleName("展開或收合篩選捷徑與來源工具")
        self.shortcut_drawer_toggle.toggled.connect(self._set_shortcut_drawer_expanded)
        top_context_row.addWidget(self.shortcut_drawer_toggle, 0)
        self.left_open_conditions_button = QPushButton("展開／收合條件欄")
        self.left_open_conditions_button.setObjectName("unifiedScreenerLeftOpenConditions")
        self.left_open_conditions_button.setMinimumHeight(28)
        self.left_open_conditions_button.clicked.connect(self.workflow_condition_button.click)
        self.left_run_query_button = QPushButton("執行查詢 / 看結果")
        self.left_run_query_button.setObjectName("unifiedScreenerLeftRunQuery")
        self.left_run_query_button.setProperty("variant", "primary")
        self.left_run_query_button.setMinimumHeight(28)
        self.left_run_query_button.clicked.connect(self.workflow_results_button.click)
        top_context_row.addWidget(self.left_open_conditions_button, 0)
        top_context_row.addWidget(self.left_run_query_button, 0)
        left_panel_layout.addLayout(top_context_row)

        self._screener_tools_body = QWidget(self._screener_left_panel)
        self._screener_tools_body.setObjectName("unifiedScreenerToolsBody")
        tools_body_layout = QVBoxLayout(self._screener_tools_body)
        tools_body_layout.setContentsMargins(0, 0, 0, 0)
        tools_body_layout.setSpacing(3)
        tools_body_layout.addWidget(self.quick_routes_container)

        aux_disclosures_row = QBoxLayout(QBoxLayout.Direction.LeftToRight)
        aux_disclosures_row.setContentsMargins(0, 0, 0, 0)
        aux_disclosures_row.setSpacing(8)
        aux_disclosures_row.addWidget(self.more_source_options, 1)
        aux_disclosures_row.addWidget(self.source_details, 1)
        self._aux_disclosures_layout = aux_disclosures_row
        tools_body_layout.addLayout(aux_disclosures_row)
        left_panel_layout.addWidget(self._screener_tools_body)
        self._set_shortcut_drawer_expanded(True)

        self._screener_right_panel = QWidget()
        self._screener_right_panel.setObjectName("unifiedScreenerRightPanel")
        self._screener_right_panel.setSizePolicy(
            QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding
        )
        right_panel_layout = QVBoxLayout(self._screener_right_panel)
        right_panel_layout.setContentsMargins(0, 0, 0, 0)
        right_panel_layout.setSpacing(4)
        right_panel_layout.addLayout(scope_funnel_row)
        right_panel_layout.addWidget(self.funnel_details)

        # 保留原結果捲動區與分頁物件；選擇器放在捲動區上方，不另包捲動區。
        index = self.splitter.indexOf(self.scroll)
        if index < 0:
            raise ValueError("RecommendationView.result_scroll is not in main_splitter")
        self.scroll.setMinimumHeight(0)
        self.scroll.setSizePolicy(
            QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Ignored
        )
        self.splitter.replaceWidget(index, self.host)
        if daily_list is not None:
            self.splitter.setCollapsible(index, False)
        self.result_pages = QStackedWidget()
        self.result_pages.setObjectName("unifiedScreenerResultPages")
        self.result_pages.addWidget(self.scroll)
        self.combined_panel = ScreenerCombinedPanel(inline_screen=daily_list is not None)
        self.combined_panel.lens_requested.connect(self._select_lens)
        self.combined_panel.prepare_requested.connect(self._prepare_combined_lenses)
        self.combined_panel.source_setup_requested.connect(self._open_source_from_combined)
        self.result_pages.addWidget(self.combined_panel)
        self._combined_projection: CombinedLensProjection | None = None
        self._combined_source_widget: QWidget | None = None
        self._combined_cache_identity: str | None = None
        self.native_results = ScreenerResponsiveResults()
        self.native_results.setObjectName("unifiedScreenerNativeResults")
        self.native_results.addWidget(self.result_pages)
        self.native_detail_host = QWidget()
        self.native_detail_host.setObjectName("unifiedScreenerNativeDetail")
        self.native_detail_layout = QVBoxLayout(self.native_detail_host)
        self.native_detail_layout.setContentsMargins(0, 0, 0, 0)
        self.native_results.addWidget(self.native_detail_host)
        self._native_detail_source: QWidget | None = None
        self._native_detail_query: object | None = None
        self._native_detail_page: object | None = None
        self._native_detail_stock_code: str | None = None
        self._native_detail_notice: QLabel | None = None
        right_panel_layout.addWidget(self.native_results, 1)

        self._workspace_body_layout.addWidget(self._screener_left_panel, 0)
        self._lens_selected_key = "all"
        self.result_pages.setCurrentWidget(self.combined_panel)
        self.lens_rail = ScreenerLensRail(show_secondary_actions=daily_list is None)
        self.lens_rail.lens_requested.connect(self._select_lens)
        self.lens_rail.custom_requested.connect(lambda: self._toggle_drawer("conditions"))
        self._lens_content = QWidget()
        self._lens_content.setObjectName("unifiedScreenerLensContent")
        self._lens_content_layout = QBoxLayout(QBoxLayout.Direction.LeftToRight, self._lens_content)
        self._lens_content_layout.setContentsMargins(0, 0, 0, 0)
        self._lens_content_layout.setSpacing(6)
        self._workspace_body_layout.addWidget(self._lens_content, 1)
        layout.addWidget(self._workspace_body, 1)
        self.context_header = ScreenerContextHeader()
        self.context_header.panel_requested.connect(self._toggle_drawer)
        self.context_header.query_requested.connect(self._explicit_requery)
        layout.insertWidget(0, self.context_header)
        self._screener_summary_strip = QFrame(self.host)
        self._screener_summary_strip.setObjectName("unifiedScreenerSummaryStrip")
        self._screener_summary_strip.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self._screener_summary_strip.setStyleSheet(
            f"QFrame#unifiedScreenerSummaryStrip {{ background: {MIDNIGHT_ANALYST.surface_2}; "
            f"border: 1px solid {MIDNIGHT_ANALYST.border}; border-radius: {MIDNIGHT_ANALYST.radius_panel}px; }}"
        )
        summary_strip_layout = QHBoxLayout(self._screener_summary_strip)
        summary_strip_layout.setContentsMargins(10, 4, 10, 4)
        summary_strip_layout.setSpacing(8)
        self._screener_summary_label = QLabel(
            "母體：尚未選擇｜規則：尚未設定｜生效日：未知｜結果筆數：尚未查詢",
            self._screener_summary_strip,
        )
        self._screener_summary_label.setObjectName("unifiedScreenerSummaryLabel")
        # 摘要單行會將整個視窗撐到 790px，阻止結果區切回窄版。
        self._screener_summary_label.setWordWrap(True)
        self._screener_summary_label.setTextFormat(Qt.TextFormat.PlainText)
        self._screener_summary_label.setStyleSheet(
            f"color: {MIDNIGHT_ANALYST.text_secondary}; font-size: 9pt; border: none;"
        )
        summary_strip_layout.addWidget(self._screener_summary_label, 1)
        self._screener_dirty_badge = QLabel("條件已變更，待重新查詢", self._screener_summary_strip)
        self._screener_dirty_badge.setObjectName("unifiedScreenerDirtyIndicator")
        self._screener_dirty_badge.setStyleSheet(
            f"background: {MIDNIGHT_ANALYST.status_warning_bg}; color: {MIDNIGHT_ANALYST.warning}; "
            f"border: 1px solid {MIDNIGHT_ANALYST.warning}; border-radius: {MIDNIGHT_ANALYST.radius_badge}px; "
            "padding: 2px 8px; font-size: 8.5pt; font-weight: 700;"
        )
        self._screener_dirty_badge.setToolTip("篩選條件已修改；下方可能仍顯示上次查詢結果，請按「套用條件」或「重新查詢」更新。")
        self._screener_dirty_badge.hide()
        summary_strip_layout.addWidget(self._screener_dirty_badge, 0)
        layout.insertWidget(1, self._screener_summary_strip)
        self.drawer: ScreenerDrawer | None = None
        self._drawer_condition_source: QWidget | None = None
        layout.removeWidget(self.entry_guidance)
        layout.removeItem(self.source_routes)
        self.source_routes.setParent(None)
        for widget in (self.workflow_compact_bar, self.workflow_panel, self.workflow_collapse_button):
            layout.removeWidget(widget)
            widget.hide()
        self._workspace_body_layout.removeWidget(self._screener_left_panel)
        self.research_scope.hide()
        self.inline_funnel_host.hide()
        if daily_list is None:
            self._lens_content_layout.addWidget(self.lens_rail)
            self._lens_content_layout.addWidget(self._screener_right_panel, 1)
            right_panel_layout.removeWidget(self.funnel_details)
            self._build_legacy_drawer()
        else:
            # 舊流程控件保留給原操作、可用性與來源狀態，正常入口只顯示一次。
            legacy_controls = QWidget(self.host)
            legacy_layout = QVBoxLayout(legacy_controls)
            self.entry_guidance.setParent(legacy_controls)
            legacy_layout.addWidget(self.entry_guidance)
            legacy_layout.addLayout(self.source_routes)
            for widget in (self.workflow_compact_bar, self.workflow_panel, self.workflow_collapse_button,
                           self._screener_left_panel):
                widget.setParent(legacy_controls)
                legacy_layout.addWidget(widget)
            legacy_controls.hide()
            self._build_inline_screen(layout)
        self._source_return_state: tuple[str, QWidget, str | None, int] | None = None
        self._return_from_source_button = QPushButton("返回原篩選結果")
        self._return_from_source_button.setObjectName("unifiedScreenerReturnFromSource")
        self._return_from_source_button.clicked.connect(self._return_from_source_verification)
        self._return_from_source_button.hide()
        self.context_header.add_action(self._return_from_source_button)
        self._wide_two_column_active: bool | None = None
        self._arranging_host_controls = False
        bind_scroll_area_viewport_width(self.scroll, self.tabs)
        self.tabs.tabBar().hide()

        self._sources: list[_Source] = []
        self._source_by_key: dict[str, _Source] = {}
        self._connected_inner_tabs: set[int] = set()
        self._active_key: str | None = None
        self._last_custom_key: str | None = None
        self._last_custom_lens = "all"
        self._changing_source = False
        self._auto_snapshot_requested = False
        self._latest_read_source: QWidget | None = None
        self._compact_result_key: tuple[str, str | None, str | None] | None = None
        self._connected_operation_signals: set[int] = set()
        self._connected_preview_sources: WeakSet[QWidget] = WeakSet()
        self._invalidated_source_widgets: set[int] = set()
        self._condition_recipe_pending_widget: QWidget | None = None
        self._condition_recipe_pending_status_text: str | None = None
        self._ml_mode = False
        self._ml_chrome_active = False
        self._screener_pane_before_ml: QWidget | None = None
        self._explicit_mode_transition = False
        self._last_key_by_mode: dict[bool, str | None] = {False: None, True: None}
        self._previous_splitter_sizes: list[int] | None = None
        self._timer = QTimer(self.host)
        self._timer.setInterval(500)
        self._timer.timeout.connect(self.refresh_funnel)
        self._timer.timeout.connect(self.refresh_workflow)
        self._reveal_timer = QTimer(self.host)
        self._reveal_timer.setSingleShot(True)
        self._pending_reveal: tuple[QWidget, QWidget] | None = None
        self._reveal_timer.timeout.connect(self._finish_explicit_result_reveal)
        self.combo.currentIndexChanged.connect(self._on_combo_changed)
        self.technical_source_entry_button.clicked.connect(self._open_source_from_drawer)
        self.workflow_condition_button.clicked.connect(self.open_technical_conditions)
        self.workflow_results_button.clicked.connect(self.execute_active_query_or_show_results)
        for key, button in self.quick_route_buttons.items():
            button.clicked.connect(lambda _checked=False, route=key: self.select_recipe(route))
        for key, button in self.condition_recipe_buttons.items():
            button.clicked.connect(
                lambda _checked=False, recipe=key: self.apply_condition_recipe(recipe)
            )
        self.tabs.currentChanged.connect(self._on_outer_changed)
        self._quick_routes_resize_filter = _ResizeCallbackFilter(
            self._arrange_host_controls,
            self.host,
        )
        self.host.installEventFilter(self._quick_routes_resize_filter)
        self._condition_recipe_columns: int | None = None
        initial_width = (
            self.host.width()
            if self.host.isVisible()
            else max(self.splitter.width(), 1200)
        )
        self._arrange_host_controls(initial_width)
        self.sync_sources()
        if daily_list is not None:
            self.result_pages.addWidget(daily_list)
            self._daily_navigation = QFrame()
            self._daily_navigation.setObjectName("dailyRecommendationNavigation")
            self._daily_navigation.setStyleSheet(
                "#dailyRecommendationNavigation {"
                f"background: {MIDNIGHT_ANALYST.surface_1};"
                f"border: 1px solid {MIDNIGHT_ANALYST.border};"
                f"border-radius: {MIDNIGHT_ANALYST.radius_panel}px;"
                "}"
                "#dailyRecommendationNavigation QPushButton {"
                "background: transparent;"
                "border: 1px solid transparent;"
                f"color: {MIDNIGHT_ANALYST.text_secondary};"
                "padding: 2px 12px;"
                "min-height: 24px;"
                "border-radius: 6px;"
                "font-weight: 600;"
                "}"
                "#dailyRecommendationNavigation QPushButton:hover {"
                f"background: {MIDNIGHT_ANALYST.surface_2};"
                f"color: {MIDNIGHT_ANALYST.text_primary};"
                "}"
                "#dailyRecommendationNavigation QPushButton:checked {"
                f"background: {MIDNIGHT_ANALYST.surface_3};"
                f"border: 1px solid {MIDNIGHT_ANALYST.accent};"
                f"color: {MIDNIGHT_ANALYST.accent_hover};"
                "font-weight: 700;"
                "}"
                "#dailyRecommendationNavigation QPushButton:focus {"
                f"border-color: {MIDNIGHT_ANALYST.accent_hover};"
                "}"
            )
            navigation_layout = QGridLayout(self._daily_navigation)
            navigation_layout.setContentsMargins(4, 2, 4, 2)
            navigation_layout.setSpacing(6)
            self._daily_tab_grid = navigation_layout
            self._daily_tab_columns = 0
            self._daily_list_button = QPushButton("每日推薦")
            self._daily_list_button.setCheckable(True)
            self._daily_list_button.clicked.connect(self._show_daily_recommendations)
            self._custom_screener_button = QPushButton("自訂篩選")
            self._custom_screener_button.setCheckable(True)
            self._custom_screener_button.clicked.connect(self._show_custom_screener)
            self._strategy_research_button = QPushButton("策略研究")
            self._strategy_research_button.setCheckable(True)
            self._strategy_research_button.clicked.connect(self.show_saved_research)
            self._ml_research_button = QPushButton("ML 模型觀測")
            self._ml_research_button.setObjectName("unifiedScreenerMlTabButton")
            self._ml_research_button.setCheckable(True)
            self._ml_research_button.clicked.connect(self._show_ml_observation)
            self._daily_tabs = (
                self._daily_list_button,
                self._custom_screener_button,
                self._strategy_research_button,
                self._ml_research_button,
            )
            self._arrange_daily_tabs(initial_width)
            self.page_header = PageHeader("綜合選股", info_topic="unified_screener", parent=self.host)
            self.page_header.setObjectName("unifiedScreenerPageHeader")
            for candidate in (self.host, self.recommendation_view):
                old_title_bar = getattr(candidate, "workspace_title_bar", None)
                if old_title_bar is not None:
                    old_title_bar.hide()
            layout.insertWidget(0, self.page_header)
            layout.insertWidget(1, self._daily_navigation)
            layout.removeWidget(self._screener_summary_strip)
            layout.insertWidget(2, self._screener_summary_strip)
            self._screener_summary_strip.hide()
            self.custom_filter_workspace = ScreenerCustomFilterWorkspace(parent=self.host)
            self.result_pages.addWidget(self.custom_filter_workspace)
            self.custom_filter_workspace.verifySourcesRequested.connect(
                lambda: self._show_legacy_custom_sources()
            )
            self._ml_placeholder_panel = EmptyStatePanel(
                "等待可比較的模型結果",
                "每日推薦目前採純規則排序。要評估模型是否有增益，須先用相同候選名單與樣本外資料驗證。\n"
                "此頁預留同日排名對照、預測校準與結果追蹤。",
            )
            self._ml_placeholder_panel.setObjectName("unifiedScreenerMlPlaceholder")
            self.result_pages.addWidget(self._ml_placeholder_panel)
            daily_list.openResultRequested.connect(self._open_daily_result)
            daily_list.stockResearchRequested.connect(self._open_daily_stock_research)
            self.result_pages.currentChanged.connect(self._sync_daily_navigation)
            self._show_daily_recommendations()
        self._open_combined_lenses()
        self.refresh_workflow()
        self._timer.start()
        self._update_step_progress_header(1)
        self._sync_welcome_hero_visibility()
        active_source = (
            self._source_by_key.get(self._active_key or "")
            if hasattr(self, "_source_by_key")
            else None
        )
        if active_source is not None:
            updater = getattr(active_source.widget, "_update_empty_state_panel", None)
            if callable(updater):
                updater()

    def _build_legacy_drawer(self) -> None:
        drawer = ScreenerDrawer(self.host)
        self.drawer = drawer
        drawer.closed.connect(self._on_drawer_closed)
        drawer.source_layout.addWidget(self.entry_guidance)
        drawer.source_layout.addLayout(self.source_routes)
        for widget in (self.workflow_compact_bar, self.workflow_panel, self.workflow_collapse_button,
                       self._screener_left_panel):
            drawer.source_layout.addWidget(widget)
        drawer.funnel_layout.addWidget(self.funnel_details)
        self._drawer_fallback = QLabel("目前來源沒有可移入抽屜的條件控制；請返回來源頁設定。")
        self._drawer_fallback.setWordWrap(True)
        drawer.conditions_layout.addWidget(self._drawer_fallback)
        self._drawer_fallback.hide()
        self._drawer_fallback_button = QPushButton("前往來源條件區")
        self._drawer_fallback_button.clicked.connect(self._open_original_conditions)
        drawer.conditions_layout.addWidget(self._drawer_fallback_button)
        self._drawer_fallback_button.hide()
        self._drawer_return_focus: QWidget = self.context_header.source_button

    def _build_inline_screen(self, host_layout: QVBoxLayout) -> None:
        self._inline_source_toolbar = QWidget(self.host)
        self._inline_source_toolbar.setObjectName("unifiedScreenerInlineSources")
        toolbar = QVBoxLayout(self._inline_source_toolbar)
        toolbar.setContentsMargins(6, 0, 6, 0)
        toolbar.setSpacing(4)
        self._inline_source_grid = QGridLayout()
        self._inline_source_grid.setSpacing(4)
        self._inline_source_buttons: dict[str, QPushButton] = {}
        for key, label in (
            ("technical", "技術規則"),
            ("official_technical_revenue", "月營收研究"),
            ("official_technical_price", "股價條件研究"),
        ):
            button = QPushButton(label)
            button.setObjectName(f"unifiedScreenerDirectSource_{key}")
            button.setCheckable(True)
            button.clicked.connect(lambda _checked=False, route=key: self._pick_inline_source(route))
            self._inline_source_buttons[key] = button
        self._more_inline_sources = QPushButton("其他來源")
        self._more_inline_sources.setCheckable(True)
        self._more_inline_sources.toggled.connect(self.more_source_options.setVisible)
        self._inline_source_grid.addWidget(self._more_inline_sources, 0, 3)
        toolbar.addLayout(self._inline_source_grid)
        self.more_source_options.set_collapsed(False)
        self.more_source_options.toggle_button.hide()
        self.more_source_options.title_label.hide()
        self.source_selector_label.hide()
        self.source_usage_label.hide()
        self.more_source_options.hide()
        toolbar.addWidget(self.more_source_options)
        host_layout.insertWidget(0, self._inline_source_toolbar)
        self._latest_snapshot_button = QPushButton("載入最新快照")
        self._latest_snapshot_button.setObjectName("unifiedScreenerLatestSnapshot")
        self._latest_snapshot_button.clicked.connect(self._read_latest_technical_snapshot)
        self.context_header.source_button.setText("選擇／核驗快照")
        self.context_header.conditions_button.setText("篩選條件")
        self.context_header.funnel_button.setText("篩選統計")
        self.context_header.query_button.setText("套用條件")
        self.context_header.add_action(self._latest_snapshot_button)
        self.funnel_details.hide()
        self.funnel_details.set_collapsed(False)
        self.funnel_details.toggle_button.hide()
        self.funnel_details.title_label.setText("篩選統計與條件分布")

        self._inline_splitter = QSplitter(Qt.Orientation.Horizontal)
        self._inline_splitter.setObjectName("unifiedScreenerInlineSplitter")
        self._inline_sidebar = QWidget()
        sidebar = QVBoxLayout(self._inline_sidebar)
        sidebar.setContentsMargins(0, 0, 0, 0)
        sidebar.setSpacing(4)
        self.lens_rail.setMaximumHeight(246)
        sidebar.addWidget(self.lens_rail)
        self._inline_conditions = QScrollArea()
        self._inline_conditions.setObjectName("unifiedScreenerInlineConditions")
        self._inline_conditions.setWidgetResizable(True)
        self._inline_conditions.setFrameShape(QFrame.Shape.NoFrame)
        self._inline_conditions.setMinimumHeight(0)
        self._inline_conditions.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Ignored)
        sidebar.addWidget(self._inline_conditions, 1)
        self._inline_splitter.addWidget(self._inline_sidebar)
        self._inline_splitter.addWidget(self._screener_right_panel)
        self._inline_splitter.setChildrenCollapsible(False)
        self._inline_splitter.setStretchFactor(1, 1)
        self._inline_splitter.setSizes([270, 730])
        self._lens_content_layout.addWidget(self._inline_splitter, 1)
        self._stacked_inline_screen: bool | None = None
        self._inline_conditions_expanded = True

    def _inline_source(self, route: str) -> _Source | None:
        if route == "technical":
            daily = getattr(self.recommendation_view, "daily_market_research_view", None)
            widget = getattr(daily, "technical_universe_view", None)
            return next((item for item in self._sources if item.widget is widget and not item.ml), None)
        identity = self._RECIPE_CLASSES[route]
        matches = [item for item in self._sources if not item.ml
                   and (type(item.widget).__module__, type(item.widget).__name__) == identity]
        return matches[0] if len(matches) == 1 else None

    def _pick_inline_source(self, route: str) -> None:
        source = self._inline_source(route)
        if source is None:
            return
        if route == "technical":
            self._show_custom_screener(preferred=source)
        else:
            self.select_source(source.key)

    def _sync_inline_sources(self, source: _Source | None) -> None:
        technical = self._inline_source("technical")
        for route, button in self._inline_source_buttons.items():
            target = technical if route == "technical" else self._inline_source(route)
            button.setEnabled(target is not None)
            button.setChecked(target is not None and target is source)
            button.setToolTip(target.label if target else "此來源目前尚未掛載。")
        is_technical = source is not None and source is technical
        supports_lenses = is_technical and (
            callable(getattr(source.widget, "screener_lens_prepare", None))
            if source is not None else False
        )
        self._inline_sidebar.setVisible(supports_lenses)
        self._latest_snapshot_button.setVisible(supports_lenses)
        if supports_lenses and source is not None and self._inline_conditions.widget() is None:
            mount = getattr(source.widget, "mount_screener_conditions", None)
            if callable(mount):
                mount(self._inline_conditions)
        self._sync_inline_conditions()

    def _sync_inline_conditions(self) -> None:
        self._inline_conditions.setVisible(
            self._inline_conditions.widget() is not None and self._inline_conditions_expanded
        )

    def _daily_list_active(self) -> bool:
        return self.daily_list is not None and self.result_pages.currentWidget() is self.daily_list

    def is_ml_observation_active(self) -> bool:
        return self._ml_mode

    def _sync_daily_navigation(self) -> None:
        if not hasattr(self, "_daily_navigation"):
            return
        daily_active = self._daily_list_active()
        ml_active = self.is_ml_observation_active()
        source = self._source_by_key.get(self._active_key or "")
        strategy_active = (
            not daily_active and not ml_active and self.result_pages.currentWidget() is self.scroll
            and source is not None
            and source.widget is getattr(self.recommendation_view, "result_panel", None)
        )
        custom_widget = getattr(self, "custom_filter_workspace", None)
        unified_custom_active = custom_widget is not None and self.result_pages.currentWidget() is custom_widget
        custom_active = not daily_active and not strategy_active and not ml_active
        legacy_custom_active = custom_active and not unified_custom_active
        settings = getattr(self.recommendation_view, "config_scroll", None)
        if settings is not None:
            if strategy_active:
                settings.setMinimumWidth(340)
                if settings.isHidden():
                    settings.show()
                width = max(self.splitter.width(), 900)
                sizes = self._previous_splitter_sizes
                if sizes is None or sizes[0] < 340:
                    setting_width = max(360, min(420, int(width * 0.35)))
                    sizes = [setting_width, max(500, width - setting_width)]
                self.splitter.setSizes(sizes)
            elif not strategy_active and not settings.isHidden():
                sizes = self.splitter.sizes()
                if all(size > 0 for size in sizes):
                    self._previous_splitter_sizes = sizes
                settings.setMinimumWidth(0)
                settings.hide()
        self._daily_navigation.setVisible(True)
        if getattr(self, "page_header", None) is not None:
            self.page_header.setVisible(not self._ml_mode)
        if hasattr(self, "_screener_summary_strip"):
            self._screener_summary_strip.setVisible(custom_active or strategy_active)
            if custom_active or strategy_active:
                self._refresh_screener_summary_strip(source, self._provider_snapshot(source) if source is not None else None)
        self.context_header.setVisible(legacy_custom_active)
        self._inline_source_toolbar.setVisible(legacy_custom_active)
        if legacy_custom_active:
            self._sync_inline_sources(source)
        else:
            self._inline_sidebar.hide()
            self.funnel_details.hide()
            self.inline_funnel_host.hide()
        self._daily_list_button.setChecked(daily_active)
        self._strategy_research_button.setChecked(strategy_active)
        self._custom_screener_button.setChecked(custom_active)
        if hasattr(self, "_ml_research_button"):
            self._ml_research_button.setChecked(ml_active)

    def _show_daily_recommendations(self) -> None:
        if self.daily_list is not None:
            if self._ml_mode:
                self.set_ml_mode(False)
            self._close_native_detail()
            self.result_pages.setCurrentWidget(self.daily_list)
            self._sync_daily_navigation()

    def _show_legacy_custom_sources(self) -> None:
        source = self._source_by_key.get(self._last_custom_key or "") or self._inline_source("technical")
        if source is None:
            rec_panel = getattr(self.recommendation_view, "result_panel", None)
            source = next(
                (item for item in self._sources if not item.ml and item.widget is not rec_panel),
                None,
            )
        if source is not None:
            self.select_source(source.key)
            self._select_lens("all" if source is self._inline_source("technical") else "current")
            if self.result_pages.currentWidget() is getattr(self, "custom_filter_workspace", None):
                self.result_pages.setCurrentWidget(self.scroll)
        self._sync_daily_navigation()

    def _show_custom_screener(self, *, preferred: _Source | None = None) -> None:
        if self._ml_mode:
            self.set_ml_mode(False)
        custom_widget = getattr(self, "custom_filter_workspace", None)
        if preferred is None and custom_widget is not None:
            self._close_native_detail()
            last_source = self._source_by_key.get(self._last_custom_key or "")
            if last_source is not None:
                self.select_source(last_source.key)
            custom_widget.refresh_snapshot_status()
            self.result_pages.setCurrentWidget(custom_widget)
            self._sync_daily_navigation()
            return
        source = preferred or self._source_by_key.get(self._last_custom_key or "") or self._inline_source("technical")
        if source is None:
            saved = getattr(self.recommendation_view, "result_panel", None)
            source = next((item for item in self._sources if not item.ml and item.widget is not saved), None)
        if source is not None:
            is_technical = source is self._inline_source("technical")
            lens = self._last_custom_lens if source.key == self._last_custom_key else (
                "all" if is_technical else "current"
            )
            self.select_source(source.key)
            self._select_lens(lens)
            if is_technical and not self._auto_snapshot_requested:
                self._auto_snapshot_requested = True
                if self._source_query_ready(source):
                    self._open_combined_lenses()
                else:
                    self._read_latest_technical_snapshot()
        self._sync_daily_navigation()
        self.refresh_workflow()

    def _show_ml_observation(self) -> None:
        self._close_native_detail()
        from pathlib import Path
        from app_module.ml_observation_service import read_observation

        folder = Path(__file__).resolve().parents[2] / "output/tasks/colab-adjusted-v27-20261215/evidence/result2"
        try:
            result = read_observation(folder)
            rows = [f"{year}　{data['first']} 至 {data['last']}　{data['days']} 日　{len(data['models'])} 個模型"
                    for year, data in result["folds"].items()]
            message = "研究用途，未通過正式 PIT，未影響推薦排序。\n" + "\n".join(rows)
            self._ml_placeholder_panel.set_content("V27 還原價研究", message)
        except (OSError, ValueError, KeyError, TypeError):
            self._ml_placeholder_panel.set_content("研究結果不可用", "找不到可核對的研究報告，請檢查實驗收據。")
        self.set_ml_mode(True)

    def _open_daily_stock_research(self, code: str) -> None:
        """開啟明選個股的最新研究，原推薦結果仍由既有入口回訪。"""
        from app_module.research_session import ResearchStockContextDTO

        emitter = getattr(self.recommendation_view, "stockResearchRequested", None)
        if emitter is not None and code:
            emitter.emit(ResearchStockContextDTO(
                stock_code=code,
                source_kind="explicit_latest_stock_research",
                source_label="每日推薦名單選取的個股現況",
                source_workspace="stock_lookup",
                ml_scope_mode="current_stock_research",
            ))

    def show_saved_research(self) -> None:
        saved = getattr(self.recommendation_view, "result_panel", None)
        if saved is not None:
            if self._ml_mode:
                self.set_ml_mode(False)
            self.select_widget(saved)

    def _open_daily_result(self, result_id: str) -> None:
        open_saved = getattr(self.recommendation_view, "open_saved_recommendation_result", None)
        if callable(open_saved) and open_saved(result_id):
            set_return_available = getattr(self.recommendation_view, "set_daily_decision_return_available", None)
            if callable(set_return_available):
                set_return_available(False)
            self.show_saved_research()
        elif self.daily_list is not None:
            status = getattr(self.recommendation_view, "result_status_label", None)
            reason = status.text() if status is not None else ""
            self.daily_list.show_open_error(reason)

    def _arrange_host_controls(self, width: int) -> None:
        if getattr(self, "_arranging_host_controls", False):
            return
        self._arranging_host_controls = True
        try:
            compact = width < 900
            self.lens_rail.set_compact(compact)
            self.combined_panel.set_compact(compact)
            self._lens_content_layout.setDirection(
                QBoxLayout.Direction.TopToBottom if compact else QBoxLayout.Direction.LeftToRight
            )
            self._arrange_condition_recipe_buttons(width)
            if self.daily_list is not None:
                self._arrange_inline_screen(width)
            elif self.drawer is not None and not self.drawer.isHidden():
                self._position_drawer()
            else:
                self._arrange_drawer_contents(width)
        finally:
            self._arranging_host_controls = False

    def _arrange_inline_screen(self, width: int) -> None:
        self._arrange_daily_tabs(width)
        buttons = (*self._inline_source_buttons.values(), self._more_inline_sources)
        columns = 4 if width >= 475 else 2
        for index, button in enumerate(buttons):
            self._inline_source_grid.addWidget(button, index // columns, index % columns)
        stacked = width < 820
        if stacked == self._stacked_inline_screen:
            return
        self._stacked_inline_screen = stacked
        self._inline_splitter.setOrientation(Qt.Orientation.Vertical if stacked else Qt.Orientation.Horizontal)
        self._inline_sidebar.setMaximumHeight(220 if stacked else 16777215)
        self._inline_splitter.setSizes([160, 480] if stacked else [275, max(width - 275, 480)])
        self._inline_conditions_expanded = not stacked
        self._sync_inline_conditions()

    def _arrange_daily_tabs(self, width: int) -> None:
        buttons = getattr(self, "_daily_tabs", ())
        if not buttons:
            return
        required = sum(button.sizeHint().width() + 6 for button in buttons) + 8
        columns = 4 if width >= required else 2
        if columns == self._daily_tab_columns:
            return
        self._daily_tab_columns = columns
        for index, button in enumerate(buttons):
            self._daily_tab_grid.addWidget(button, index // columns, index % columns)
        for column in range(5):
            self._daily_tab_grid.setColumnStretch(column, int(column == columns))

    def _arrange_drawer_contents(self, width: int) -> None:
        self._arrange_source_route_cards(width)
        direction = (
            QBoxLayout.Direction.LeftToRight
            if width >= 920
            else QBoxLayout.Direction.TopToBottom
        )
        if self.workflow_panel.layout().direction() != direction:
            self.workflow_panel.layout().setDirection(direction)
            self.workflow_panel.layout().invalidate()
            self.workflow_panel.updateGeometry()
        compact_layout = self.workflow_compact_bar.layout()
        if isinstance(compact_layout, QBoxLayout) and compact_layout.direction() != direction:
            compact_layout.setDirection(direction)
        aux_layout = getattr(self, "_aux_disclosures_layout", None)
        if isinstance(aux_layout, QBoxLayout) and aux_layout.direction() != direction:
            aux_layout.setDirection(direction)

    def _position_drawer(self) -> None:
        drawer = self.drawer
        if drawer is None:
            return
        if drawer.active_page in ("source", "funnel"):
            target_width = min(760, max(480, int(self.host.width() * 0.72)))
        else:
            target_width = 440
        width = min(target_width, max(0, self.host.width()))
        top = self.context_header.geometry().bottom() + 1
        drawer.setGeometry(max(0, self.host.width() - width), top, width, max(0, self.host.height() - top))
        if drawer.active_page == "source" and width > 0:
            self._arrange_drawer_contents(max(0, width - 36))

    def _on_drawer_closed(self) -> None:
        self._drawer_condition_source = None
        self._drawer_return_focus.setFocus(Qt.FocusReason.OtherFocusReason)

    def _toggle_drawer(self, page: str) -> None:
        drawer = self.drawer
        if drawer is None:
            self._open_inline_panel(page)
            return
        if page == drawer.active_page and not drawer.isHidden():
            drawer.close_panel()
            return
        self._drawer_return_focus = {
            "source": self.context_header.source_button,
            "conditions": self.context_header.conditions_button,
            "funnel": self.context_header.funnel_button,
        }.get(page, self.context_header.source_button)
        if page == "source":
            self._drawer_condition_source = None
            self.entry_guidance.show()
            self._screener_left_panel.show()
            self.more_source_options.show()
            self.source_details.show()
            self.source_choices_toggle.setChecked(True)
        elif page == "conditions":
            source = self._source_by_key.get(self._active_key or "")
            view = source.widget if source is not None else None
            self._drawer_condition_source = view
            target = None
            if view is not None:
                target = view.findChild(QGroupBox, "screenerAdvancedConditions")
                if target is None:
                    target = next((candidate for name in ("filter_panel", "controls_group", "filter_group")
                                   if isinstance(candidate := getattr(view, name, None), QWidget)), None)
            attached = isinstance(target, QWidget) and drawer.borrow_control(target)
            self._drawer_fallback.setVisible(not attached)
            self._drawer_fallback_button.setVisible(not attached and source is not None)
        elif page == "funnel":
            self._drawer_condition_source = None
            self.funnel_details.set_collapsed(False)
            self.funnel_details.show()
        drawer.open_panel(page)
        self._position_drawer()

    def _open_inline_panel(self, page: str) -> None:
        if page == "funnel":
            self.funnel_details.setVisible(self.funnel_details.isHidden())
            return
        source = self._source_by_key.get(self._active_key or "")
        if source is None:
            return
        if page == "source":
            self._open_source_from_combined()
        elif page == "conditions":
            if self._inline_sidebar.isVisible() and self._inline_conditions.widget() is not None:
                self._inline_conditions_expanded = not self._inline_conditions_expanded
                self._sync_inline_conditions()
            else:
                toggle = getattr(source.widget, "query_controls_toggle", None)
                if isinstance(toggle, QAbstractButton) and toggle.isChecked():
                    toggle.setChecked(False)
                else:
                    self.open_technical_conditions()

    def _open_source_from_drawer(self) -> None:
        if self.open_technical_source_preparation() and self.drawer is not None:
            self.drawer.close_panel()

    def _open_source_from_combined(self) -> None:
        page = self.result_pages.currentWidget()
        if self._source_return_state is None and page is not None:
            self._source_return_state = (
                self._lens_selected_key, page, self._active_key, self.scroll.verticalScrollBar().value(),
            )
            self._return_from_source_button.show()
        self._close_native_detail()
        self._lens_selected_key = "current"
        self.result_pages.setCurrentWidget(self.scroll)
        if not self.open_technical_source_preparation() and self.drawer is not None:
            self._toggle_drawer("source")
        self.refresh_workflow()

    def _return_from_source_verification(self) -> None:
        state = self._source_return_state
        self._source_return_state = None
        self._return_from_source_button.hide()
        if state is None:
            return
        prev_lens, prev_page, prev_source, scroll_position = state
        if self.drawer is not None and not self.drawer.isHidden():
            self.drawer.close_panel()
        if prev_page is self.combined_panel:
            self._lens_selected_key = "all"
            self.result_pages.setCurrentWidget(self.combined_panel)
            self._open_combined_lenses()
        elif prev_source == self._active_key and self.result_pages.indexOf(prev_page) >= 0:
            # 原結果表仍在原頁，切回顯示即可保留選列，避免重新套用條件。
            self._lens_selected_key = prev_lens
            self.result_pages.setCurrentWidget(prev_page)
            self.scroll.verticalScrollBar().setValue(scroll_position)
        self._sync_daily_navigation()
        self.context_header.source_button.setFocus(Qt.FocusReason.OtherFocusReason)
        self.refresh_workflow()

    def _open_original_conditions(self) -> None:
        # 使用者明確選擇返回來源條件時，先顯示原頁才能定位巢狀捲動區。
        self._close_native_detail()
        self.result_pages.setCurrentWidget(self.scroll)
        if self.open_technical_conditions() and self.drawer is not None:
            self.drawer.close_panel()

    def _read_latest_technical_snapshot(self) -> None:
        source = self._inline_source("technical")
        if source is None or source.key != self._active_key or self._latest_read_source is not None:
            return
        read = getattr(source.widget, "screener_load_latest_verified", None)
        if callable(read) and read():
            self._latest_read_source = source.widget
            self._latest_snapshot_button.setEnabled(False)
            if self.result_pages.currentWidget() is self.combined_panel:
                self.combined_panel.set_unavailable("正在讀取最新保存快照…")

    def _on_latest_technical_snapshot(self, widget: QWidget, success: bool, message: str) -> None:
        if self._latest_read_source is not widget:
            return
        self._latest_read_source = None
        self._latest_snapshot_button.setEnabled(True)
        source = self._source_by_key.get(self._active_key or "")
        if (source is None or source.widget is not widget or self._ml_mode or self._daily_list_active()
                or self.result_pages.currentWidget() is not self.combined_panel):
            return
        if success:
            # 同一來源成功核驗後才可查三個組合。條件有變或使用者已換頁時保留原操作。
            self._open_combined_lenses()
            if self._combined_projection is None:
                self._prepare_combined_lenses(offline=True)
        else:
            self.combined_panel.set_unavailable(message)
        self.refresh_workflow()

    def _explicit_requery(self) -> None:
        """只因使用者明確按下重新查詢而委派來源操作。"""
        source = self._source_by_key.get(self._active_key or "")
        if source is None or source.ml:
            return
        snapshot = self._provider_snapshot(source)
        if snapshot is not None:
            if snapshot.query_state == "running" or snapshot.source_state == "loading":
                return
            execute = getattr(source.widget, "screener_workflow_execute", None)
            if callable(execute):
                if execute() and self.daily_list is not None:
                    self._show_active_query_results()
                self.refresh_workflow()
            return
        action = self._QUERY_ACTIONS.get((type(source.widget).__module__, type(source.widget).__name__))
        if action is not None and self._source_query_ready(source):
            query = getattr(source.widget, action[1], None)
            if callable(query):
                query()
                if self.daily_list is not None:
                    self._show_active_query_results()
                self.refresh_workflow()

    def _show_active_query_results(self) -> None:
        self._close_native_detail()
        self._lens_selected_key = "current"
        self._last_custom_lens = "current"
        self.result_pages.setCurrentWidget(self.scroll)

    def _set_source_choices_expanded(self, expanded: bool) -> None:
        """選好來源後保留摘要，讓結果與條件取得更多空間。"""

        self.source_route_choices.setVisible(expanded)
        self._sync_welcome_hero_visibility()
        active_source = (
            self._source_by_key.get(self._active_key or "")
            if hasattr(self, "_source_by_key")
            else None
        )
        if active_source is not None:
            updater = getattr(active_source.widget, "_update_empty_state_panel", None)
            if callable(updater):
                updater()
        self.source_choices_toggle.setText("收合來源選擇" if expanded else "更換研究資料")
        self.source_choices_toggle.setAccessibleName(
            "收合主要研究來源選擇" if expanded else "展開並更換研究資料"
        )
        source = self._source_by_key.get(self._active_key or "") if hasattr(self, "_source_by_key") else None
        self.source_route_group_label.setText(
            "主要研究來源（篩選用，非推薦）"
            if expanded or source is None
            else f"目前研究資料：{source.label}（篩選用，非推薦）"
        )
        if not expanded and source is not None:
            snapshot = self._provider_snapshot(source)
            if snapshot is not None and snapshot.result_version is None:
                self._refresh_compact_workflow(source, snapshot)

    def _set_shortcut_drawer_expanded(self, expanded: bool) -> None:
        self._screener_tools_body.setVisible(expanded)
        self.shortcut_drawer_toggle.setText(
            "收合捷徑工具" if expanded else "展開捷徑工具"
        )
        self.shortcut_drawer_toggle.setArrowType(
            Qt.ArrowType.DownArrow if expanded else Qt.ArrowType.RightArrow
        )

    def _expand_compact_workflow(self) -> None:
        """保留目前結果，重新顯示來源、條件與查詢操作。"""
        self.workflow_compact_bar.hide()
        self.workflow_panel.show()
        self.entry_guidance.show()
        self._screener_left_panel.show()
        self.more_source_options.show()
        self.quick_routes_container.show()
        self.source_details.show()
        self.workflow_collapse_button.setVisible(self._compact_result_key is not None)
        if hasattr(self, "step_progress_header"):
            self.step_progress_header.show()
        self._sync_welcome_hero_visibility()
        active_source = (
            self._source_by_key.get(self._active_key or "")
            if hasattr(self, "_source_by_key")
            else None
        )
        if active_source is not None:
            updater = getattr(active_source.widget, "_update_empty_state_panel", None)
            if callable(updater):
                updater()

    def _collapse_compact_workflow(self) -> None:
        if self.source_choices_toggle.isChecked():
            self.source_choices_toggle.setChecked(False)
        else:
            self._set_source_choices_expanded(False)
        self.workflow_panel.hide()
        self.entry_guidance.hide()
        self.workflow_collapse_button.hide()
        self.workflow_compact_bar.show()
        self._screener_left_panel.hide()
        self.more_source_options.hide()
        self.quick_routes_container.hide()
        self.research_scope.hide()
        self.funnel.hide()
        self.funnel_details.hide()
        self.source_details.hide()
        if hasattr(self, "step_progress_header"):
            self.step_progress_header.hide()
        if hasattr(self, "welcome_hero"):
            self.welcome_hero.hide()

    def _build_step_progress_header(self) -> QFrame:
        header = QFrame()
        header.setObjectName("unifiedScreenerStepProgressHeader")
        header.setFrameShape(QFrame.Shape.StyledPanel)
        header.setStyleSheet(
            f"QFrame#unifiedScreenerStepProgressHeader {{ background: {MIDNIGHT_ANALYST.surface_1}; "
            f"border: 1px solid {MIDNIGHT_ANALYST.border}; border-radius: 7px; }}"
        )
        layout = QHBoxLayout(header)
        layout.setContentsMargins(12, 6, 12, 6)
        layout.setSpacing(10)
        self.step_badges: dict[int, QLabel] = {}
        self.step_connectors: list[QFrame] = []
        steps = (
            (1, "1. 來源核驗"),
            (2, "2. 條件設定"),
            (3, "3. 查詢結果"),
        )
        for idx, (step_num, text) in enumerate(steps):
            badge = QLabel(text, header)
            badge.setObjectName(f"unifiedScreenerStepBadge_{step_num}")
            badge.setAlignment(Qt.AlignmentFlag.AlignCenter)
            self.step_badges[step_num] = badge
            layout.addWidget(badge, 0)
            if idx < len(steps) - 1:
                line = QFrame(header)
                line.setObjectName(f"unifiedScreenerStepConnector_{step_num}")
                line.setFixedHeight(1)
                line.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
                line.setStyleSheet(f"background: {MIDNIGHT_ANALYST.border}; border: 0;")
                self.step_connectors.append(line)
                layout.addWidget(line, 1)
        self.step_badge_1 = self.step_badges[1]
        self.step_badge_2 = self.step_badges[2]
        self.step_badge_3 = self.step_badges[3]
        return header

    def _update_step_progress_header(self, active_step: int) -> None:
        if not hasattr(self, "step_badges"):
            return
        for step_num, badge in self.step_badges.items():
            if step_num == active_step:
                badge.setStyleSheet(
                    f"color: {MIDNIGHT_ANALYST.accent}; background: {MIDNIGHT_ANALYST.surface_2}; "
                    f"border: 1px solid {MIDNIGHT_ANALYST.accent}; border-radius: 10px; "
                    "padding: 2px 10px; font-size: 12px; font-weight: 700;"
                )
            elif step_num < active_step:
                badge.setStyleSheet(
                    f"color: {MIDNIGHT_ANALYST.text_primary}; background: {MIDNIGHT_ANALYST.surface_1}; "
                    f"border: 1px solid {MIDNIGHT_ANALYST.border}; border-radius: 10px; "
                    "padding: 2px 10px; font-size: 12px; font-weight: 600;"
                )
            else:
                badge.setStyleSheet(
                    f"color: {MIDNIGHT_ANALYST.text_muted}; background: transparent; "
                    "border: 1px solid transparent; padding: 2px 10px; font-size: 12px; font-weight: 500;"
                )
        for idx, line in enumerate(self.step_connectors, start=1):
            color = MIDNIGHT_ANALYST.accent if active_step > idx else MIDNIGHT_ANALYST.border
            line.setStyleSheet(f"background: {color}; border: 0;")

    def _build_welcome_hero(self) -> QFrame:
        hero = QFrame()
        hero.setObjectName("unifiedScreenerWelcomeHero")
        hero.setFrameShape(QFrame.Shape.StyledPanel)
        hero.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Minimum)
        hero.setStyleSheet(
            f"QFrame#unifiedScreenerWelcomeHero {{ background: {MIDNIGHT_ANALYST.surface_1}; "
            f"border: 1px solid {MIDNIGHT_ANALYST.border}; border-radius: 8px; }}"
        )
        layout = QVBoxLayout(hero)
        layout.setContentsMargins(16, 10, 16, 10)
        layout.setSpacing(4)
        self.welcome_hero_badge = QLabel("", hero)
        self.welcome_hero_badge.setObjectName("unifiedScreenerWelcomeHeroBadge")
        self.welcome_hero_badge.setFixedSize(48, 40)
        self.welcome_hero_badge.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.welcome_hero_badge.setStyleSheet(
            f"background: {MIDNIGHT_ANALYST.surface_2}; border: 1px solid {MIDNIGHT_ANALYST.accent}; "
            f"border-radius: 8px; color: {MIDNIGHT_ANALYST.accent}; font-size: 11px; font-weight: 700;"
        )
        self.welcome_hero_badge.hide()
        self.welcome_hero_title = QLabel("選擇研究資料後開始", hero)
        self.welcome_hero_title.setObjectName("unifiedScreenerWelcomeHeroTitle")
        self.welcome_hero_title.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.welcome_hero_title.setStyleSheet(
            f"color: {MIDNIGHT_ANALYST.text_primary}; font-size: 15px; font-weight: 700; border: 0;"
        )
        self.welcome_hero_subtitle = QLabel(
            "請從上方選擇一種研究資料（如：月營收研究、股價條件或技術價量），接著設定篩選條件，即可進行選股並查看結果。",
            hero,
        )
        self.welcome_hero_subtitle.setObjectName("unifiedScreenerWelcomeHeroSubtitle")
        self.welcome_hero_subtitle.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.welcome_hero_subtitle.setWordWrap(True)
        self.welcome_hero_subtitle.setStyleSheet(
            f"color: {MIDNIGHT_ANALYST.text_secondary}; font-size: 12px; border: 0;"
        )
        layout.addWidget(self.welcome_hero_badge, 0, Qt.AlignmentFlag.AlignHCenter)
        layout.addWidget(self.welcome_hero_title)
        layout.addWidget(self.welcome_hero_subtitle)
        return hero

    def _decorate_source_route_card(
        self,
        key: str,
        card: QFrame,
        card_layout: QVBoxLayout,
        button: QPushButton,
        description_label: QLabel,
        status: QLabel,
    ) -> None:
        route_symbols = {
            "official_technical_revenue": "營收",
            "official_technical_price": "股價",
            "price_universe": "技術",
        }
        card.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Minimum)
        while card_layout.count():
            card_layout.takeAt(0)
        card_layout.setContentsMargins(10, 8, 10, 8)
        card_layout.setSpacing(5)
        top_row = QHBoxLayout()
        top_row.setContentsMargins(0, 0, 0, 0)
        top_row.setSpacing(10)
        icon_badge = QLabel(route_symbols.get(key, "研究"), card)
        icon_badge.setObjectName(f"unifiedScreenerRouteIcon_{key}")
        icon_badge.setFixedSize(40, 40)
        icon_badge.setAlignment(Qt.AlignmentFlag.AlignCenter)
        icon_badge.setStyleSheet(
            f"background: {MIDNIGHT_ANALYST.surface_2}; border: 1px solid {MIDNIGHT_ANALYST.border}; "
            f"border-radius: 8px; color: {MIDNIGHT_ANALYST.accent}; font-size: 14px; font-weight: 700;"
        )
        top_row.addWidget(icon_badge, 0, Qt.AlignmentFlag.AlignTop)
        info_col = QVBoxLayout()
        info_col.setContentsMargins(0, 0, 0, 0)
        info_col.setSpacing(3)
        title_row = QHBoxLayout()
        title_row.setContentsMargins(0, 0, 0, 0)
        title_row.setSpacing(4)
        button.setStyleSheet(
            f"QPushButton#unifiedScreenerRoute_{key} {{ text-align: left; font-weight: 700; font-size: 13px; "
            f"padding: 4px 8px; background: {MIDNIGHT_ANALYST.surface_2}; border: 1px solid {MIDNIGHT_ANALYST.border}; "
            f"border-radius: 5px; color: {MIDNIGHT_ANALYST.text_primary}; }} "
            f"QPushButton#unifiedScreenerRoute_{key}:hover {{ border-color: {MIDNIGHT_ANALYST.accent}; }}"
        )
        chevron = QLabel("›", card)
        chevron.setStyleSheet(
            f"color: {MIDNIGHT_ANALYST.text_muted}; font-size: 16px; font-weight: 700; border: 0;"
        )
        title_row.addWidget(button, 1)
        title_row.addWidget(chevron, 0)
        info_col.addLayout(title_row)
        description_label.setSizePolicy(
            QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Minimum
        )
        description_label.setStyleSheet(
            f"color: {MIDNIGHT_ANALYST.text_secondary}; font-size: 12px; border: 0;"
        )
        info_col.addWidget(description_label)
        description_label.hide()
        top_row.addLayout(info_col, 1)
        card_layout.addLayout(top_row)
        status.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Minimum)
        card_layout.addWidget(status)

    def _sync_welcome_hero_visibility(self) -> None:
        if not hasattr(self, "welcome_hero"):
            return
        active = self._source_by_key.get(self._active_key or "") if hasattr(self, "_source_by_key") else None
        ready = self._source_query_ready(active) if active is not None else False
        snapshot = self._provider_snapshot(active) if active is not None else None
        has_result = snapshot is not None and snapshot.result_version is not None
        saved_panel = getattr(self.recommendation_view, "result_panel", None)
        on_saved_placeholder = active is None or (
            saved_panel is not None and active.outer_widget is saved_panel
        )
        show_welcome = (
            self.source_choices_toggle.isChecked()
            and on_saved_placeholder
            and self._compact_result_key is None
            and not ready
            and not has_result
            and not getattr(self, "_ml_mode", False)
        )
        self.welcome_hero.setVisible(show_welcome)
        if hasattr(self, "workflow_panel"):
            self.workflow_panel.setVisible(
                (not show_welcome) and self.workflow_compact_bar.isHidden()
            )
            self.workflow_panel.layout().invalidate()
            self.workflow_panel.updateGeometry()

    def _refresh_mockup4_chrome(
        self,
        active: _Source | None,
        snapshot: ScreenerWorkflowSnapshot | None,
    ) -> None:
        if snapshot is not None:
            if snapshot.result_version is not None and snapshot.conditions_changed is False:
                active_step = 3
            elif snapshot.source_state in ("verified", "degraded") or snapshot.result_version is not None:
                active_step = 2
            else:
                active_step = 1
        elif active is None or not self._source_query_ready(active):
            active_step = 1
        else:
            pending_reader = getattr(active.widget, "workflow_has_unapplied_query_changes", None)
            active_step = 3 if (callable(pending_reader) and not pending_reader()) else 2
        self._update_step_progress_header(active_step)
        active_identity = (
            (type(active.widget).__module__, type(active.widget).__name__)
            if active is not None
            else None
        )
        for key, card in self.source_route_cards.items():
            is_selected = active_identity == self._RECIPE_CLASSES.get(key) and not self.source_choices_toggle.isChecked()
            border_color = MIDNIGHT_ANALYST.accent if is_selected else MIDNIGHT_ANALYST.border
            border_width = 2 if is_selected else 1
            card.setStyleSheet(
                f"QFrame#unifiedScreenerRouteCard_{key} {{ background: {MIDNIGHT_ANALYST.surface_1}; "
                f"border: {border_width}px solid {border_color}; border-radius: 8px; }}"
            )
    def _show_compact_results(self) -> None:
        source = self._source_by_key.get(self._active_key or "")
        if source is not None:
            self._open_provider_stage(source, "results")

    def _refresh_compact_workflow(self, source: _Source, snapshot: ScreenerWorkflowSnapshot) -> None:
        version = snapshot.result_version
        if version is None:
            self._compact_result_key = None
            self.workflow_compact_summary.setText(
                f"<b>研究資料</b>　{escape(self.workflow_data_status.text())}<br>"
                f"<b>條件</b>　{escape(self.workflow_condition_status.text())}"
            )
            return
        self._compact_result_key = (source.key, version.identity, version.decision_date)
        # 完整保留影響判讀的狀態、版本差異、條件及結果限制。
        data = escape(self.workflow_data_status.text().replace("\n", "｜"))
        conditions = escape(self.workflow_condition_status.text().replace("詳細規則與外層限制可在本頁檢視。", "").strip().replace("\n", "｜"))
        results = escape(self.workflow_results_status.text().replace("\n", "｜"))
        data_color = MIDNIGHT_ANALYST.warning if self.workflow_data_status.styleSheet() else MIDNIGHT_ANALYST.text_primary
        self.workflow_compact_summary.setText(
            f'<b>資料與版本</b>　<span style="color:{data_color}">{data}</span><br>'
            f'<b>條件</b>　{conditions}<br>'
            f'<b>結果</b>　{results}'
        )
        self.workflow_compact_summary.setStyleSheet("")

    def _arrange_source_route_cards(self, width: int) -> None:
        """Keep the three source choices readable at desktop and narrow widths."""

        columns = 3 if width >= 820 else 2 if width >= 540 else 1
        if columns == getattr(self, "_source_route_columns", None):
            return
        self._source_route_columns = columns
        layout = self.source_route_grid
        while layout.count():
            layout.takeAt(0)
        for column in range(3):
            layout.setColumnStretch(column, 1 if column < columns else 0)
        for index, card in enumerate(self.source_route_cards.values()):
            card.setMinimumWidth(0)
            layout.addWidget(card, index // columns, index % columns)

    def _arrange_condition_recipe_buttons(self, width: int) -> None:
        """依來源工作區寬度換列，保持研究捷徑緊湊並靠左排列。"""

        columns = 3 if width >= 1080 else 2 if width >= 620 else 1
        if columns == self._condition_recipe_columns:
            return
        layout = self.condition_recipe_layout
        while layout.count():
            layout.takeAt(0)
        for index, button in enumerate(self.condition_recipe_buttons.values()):
            row, column = divmod(index, columns)
            layout.addWidget(button, row, column)
        self._condition_recipe_columns = columns

    @staticmethod
    def _workflow_card(title: str, object_name: str, action: QPushButton) -> tuple[QGroupBox, QLabel]:
        card = QGroupBox(title)
        card.setObjectName(object_name)
        card_layout = QVBoxLayout(card)
        card_layout.setContentsMargins(6, 5, 6, 5)
        card_layout.setSpacing(4)
        status = QLabel("尚未載入目前流程狀態。")
        card.setMinimumHeight(112)
        card.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
        status.setObjectName(object_name + "Status")
        status.setWordWrap(True)
        status.setMinimumHeight(38)
        card_layout.addWidget(status, 1)
        action.setMinimumHeight(30)
        card_layout.addWidget(action)
        return card, status

    @staticmethod
    def _is_ml_widget(widget: QWidget, label: str) -> bool:
        explicit = widget.property("v2_screener_ml_route")
        if explicit is not None:
            return bool(explicit)
        identity = f"{widget.objectName()} {type(widget).__name__} {label}".casefold()
        return "h20" in identity or "machinelearning" in identity or "ml route" in identity

    @staticmethod
    def _source_label(label: str, widget: QWidget) -> str:
        qualified = (type(widget).__module__, type(widget).__name__)
        exact_labels = {
            ("ui_qt.views.daily_market_technical_universe_v4_view", "DailyMarketTechnicalUniverseV4View"): "技術規則｜每日保存母體",
            ("ui_qt.views.daily_market_technical_official_disposition_revenue_view", "DailyMarketTechnicalOfficialDispositionRevenueView"): "月營收研究｜官方＋技術",
            ("ui_qt.views.daily_market_technical_official_disposition_composite_view_v2", "DailyMarketTechnicalOfficialDispositionCompositeViewV2"): "股價條件研究｜官方＋技術",
            ("ui_qt.views.daily_market_technical_universe_price_view_v1", "DailyMarketTechnicalUniversePriceV1View"): "技術價量研究｜價格母體",
        }
        if qualified in exact_labels:
            return exact_labels[qualified]
        normalized = label.strip()
        mapping = {
            "已保存推薦／策略研究": "保存策略研究",
            "每日研究條件": "每日研究",
            "官方市場／處置研究": "官方條件",
            "四均線／官方對照研究": "均線＋官方條件",
            "均線／月營收／官方對照研究": "官方＋技術＋月營收",
            "官方市場與技術條件研究": "官方＋技術研究",
            "官方條件與價格研究": "官方＋技術＋價格",
        }
        if normalized in mapping:
            return mapping[normalized]
        object_name = widget.objectName().casefold()
        if "price" in object_name or "價格選股" in normalized:
            return "技術價量／" + (normalized or "價格選股")
        if "technical" in object_name and "universe" in object_name:
            return "技術母體／" + (normalized or type(widget).__name__)
        return normalized or type(widget).__name__

    def _enumerate_sources(self) -> list[_Source]:
        found: list[_Source] = []
        used: set[str] = set()
        for outer_index in range(self.tabs.count()):
            outer_widget = self.tabs.widget(outer_index)
            if outer_widget is None:
                continue
            outer_label = self.tabs.tabText(outer_index)
            inner_tabs = getattr(outer_widget, "research_sections", None)
            if inner_tabs is not None and callable(getattr(inner_tabs, "count", None)):
                inner_tabs.tabBar().hide()
                if id(inner_tabs) not in self._connected_inner_tabs:
                    inner_tabs.currentChanged.connect(
                        lambda index, tabs=inner_tabs: self._on_inner_changed(index, tabs)
                    )
                    self._connected_inner_tabs.add(id(inner_tabs))
                for inner_index in range(inner_tabs.count()):
                    widget = inner_tabs.widget(inner_index)
                    if widget is None:
                        continue
                    inner_label = inner_tabs.tabText(inner_index)
                    label = self._source_label(inner_label, widget)
                    source_label = f"每日研究／{label}"
                    key = self._key_for(widget, outer_widget, inner_tabs, source_label)
                    if key not in used:
                        used.add(key)
                        found.append(_Source(key, source_label, widget, outer_widget, inner_tabs))
            else:
                label = self._source_label(outer_label, outer_widget)
                key = self._key_for(outer_widget, outer_widget, None, label)
                if key not in used:
                    used.add(key)
                    found.append(
                        _Source(
                            key,
                            label,
                            outer_widget,
                            outer_widget,
                            None,
                            self._is_ml_widget(outer_widget, label),
                        )
                    )
        return found

    @staticmethod
    def _key_for(widget: QWidget, outer: QWidget, inner_tabs: Any | None, label: str) -> str:
        explicit = widget.property("v2_screener_source_key")
        if isinstance(explicit, str) and explicit.strip():
            return explicit.strip()
        object_name = widget.objectName().strip()
        stable = object_name or type(widget).__name__
        return f"{outer.objectName() or type(outer).__name__}:{stable}:{label}"

    def sync_sources(self) -> None:
        """Main 掛載來源頁後，更新來源選擇器與最近頁面。"""

        old_key = self._active_key
        current_outer = self.tabs.currentWidget()
        current_inner = getattr(current_outer, "research_sections", None)
        current_widget = current_inner.currentWidget() if current_inner is not None else current_outer
        self._sources = self._enumerate_sources()
        self._source_by_key = {source.key: source for source in self._sources}
        current_widget_ids = {id(source.widget) for source in self._sources}
        self._connected_operation_signals.intersection_update(current_widget_ids)
        self._invalidated_source_widgets.intersection_update(current_widget_ids)
        for source in self._sources:
            self._connect_source_operation_status(source.widget)
            self._connect_source_preview(source.widget)
        self._refresh_quick_routes()
        if not self._explicit_mode_transition and not self._ml_mode and any(
            source.widget is current_widget and source.ml for source in self._sources
        ):
            self._ml_mode = True
        self._sync_ml_chrome()
        with QSignalBlocker(self.combo):
            self.combo.clear()
            visible = [source for source in self._sources if source.ml == self._ml_mode]
            saved = getattr(self.recommendation_view, "result_panel", None)
            for source in visible:
                if self.daily_list is None or source.widget is not saved:
                    self.combo.addItem(source.label, source.key)
            if self.combo.count() and not self._ml_mode:
                self.combo.insertSeparator(self.combo.count())
                for label, key in (
                    ("法人條件（共用篩選未接線）", "__unwired_institutional__"),
                ):
                    self.combo.addItem(label, key)
                    self._disable_combo_item(
                        self.combo.count() - 1,
                        "此條件尚未接入共用篩選。請使用其來源研究頁，避免套用未核驗條件。",
                    )
            if not visible and self._ml_mode:
                self.combo.addItem("ML H20 尚未掛載", "__ml_unavailable__")
                self._disable_combo_item(0, "ML H20 來源尚未掛載。")
            wanted = next(
                (source for source in visible if source.widget is current_widget),
                next(
                    (
                        source for source in visible
                        if source.key == self._last_key_by_mode[self._ml_mode]
                    ),
                    next((source for source in visible if source.key == old_key), None),
                ),
            )
            if wanted is not None:
                self.combo.setCurrentIndex(self.combo.findData(wanted.key))
                self._active_key = wanted.key
            elif visible:
                self.combo.setCurrentIndex(0)
                self._active_key = visible[0].key
            else:
                self._active_key = None
        active_source = self._source_by_key.get(self._active_key or "")
        if (self.drawer is not None and self.drawer.active_page == "conditions"
                and (active_source.widget if active_source is not None else None) is not self._drawer_condition_source):
            self.drawer.close_panel()
        if self._active_key is not None:
            self._show_source(self._source_by_key[self._active_key], update_outer=True)
        else:
            self.refresh_funnel()

    _RECIPE_CLASSES = {
        "official_technical_revenue": ("ui_qt.views.daily_market_technical_official_disposition_revenue_view", "DailyMarketTechnicalOfficialDispositionRevenueView"),
        "official_technical_price": ("ui_qt.views.daily_market_technical_official_disposition_composite_view_v2", "DailyMarketTechnicalOfficialDispositionCompositeViewV2"),
        "price_universe": ("ui_qt.views.daily_market_technical_universe_price_view_v1", "DailyMarketTechnicalUniversePriceV1View"),
    }
    _RECIPE_LABELS = {
        "official_technical_revenue": "月營收研究｜官方＋技術",
        "official_technical_price": "股價條件研究｜官方＋技術",
        "price_universe": "技術價量研究｜價格母體",
    }
    _CONDITION_RECIPE_SOURCE = (
        "ui_qt.views.daily_market_technical_universe_v4_view",
        "DailyMarketTechnicalUniverseV4View",
    )
    _QUERY_ACTIONS = {
        ("ui_qt.views.daily_market_technical_universe_v4_view", "DailyMarketTechnicalUniverseV4View"): (
            "current_query",
            "apply_query",
        ),
        ("ui_qt.views.daily_market_technical_universe_price_view_v1", "DailyMarketTechnicalUniversePriceV1View"): (
            "current_query",
            "apply_query",
        ),
        ("ui_qt.views.daily_market_technical_official_disposition_composite_view_v2", "DailyMarketTechnicalOfficialDispositionCompositeViewV2"): (
            "_source",
            "apply_filters",
        ),
        ("ui_qt.views.daily_market_technical_official_disposition_revenue_view", "DailyMarketTechnicalOfficialDispositionRevenueView"): (
            "current_query",
            "apply_filters",
        ),
    }
    _CONDITION_RECIPE_LABELS = {
        "ma5_20_golden_cross": "均線：MA5 上穿 MA20",
        "kd_golden_cross": "KD：K 上穿 D",
        "macd_golden_cross": "MACD：快線上穿訊號線",
    }
    _CONDITION_RECIPE_DESCRIPTIONS = {
        "ma5_20_golden_cross": "條件：MA5 由不高於 MA20 轉為高於 MA20。",
        "kd_golden_cross": "條件：K 值由不高於 D 值轉為高於 D 值。",
        "macd_golden_cross": "條件：MACD 快線由不高於訊號線轉為高於訊號線。",
    }

    def _refresh_quick_routes(self) -> None:
        recipe_sources = [
            source for source in self._sources
            if type(source.widget).__module__ == self._CONDITION_RECIPE_SOURCE[0]
            and type(source.widget).__name__ == self._CONDITION_RECIPE_SOURCE[1]
        ]
        for key, (module, class_name) in self._RECIPE_CLASSES.items():
            matches = [
                source for source in self._sources
                if type(source.widget).__module__ == module
                and type(source.widget).__name__ == class_name
            ]
            button = self.quick_route_buttons[key]
            available = len(matches) == 1 and not matches[0].ml
            button.setEnabled(available)
            if available:
                self.source_route_status_labels[key].setText(
                    "來源已掛載；選取後仍要明選並核驗資料，才可查詢。"
                )
            elif len(matches) > 1:
                self.source_route_status_labels[key].setText(
                    "找到多個相同來源，為避免選錯，請從上方來源清單明選。"
                )
            elif len(matches) == 1:
                self.source_route_status_labels[key].setText(
                    "此來源目前屬模型研究，不能由一般選股流程使用。"
                )
            else:
                self.source_route_status_labels[key].setText(
                    "此來源尚未掛載；可從上方來源清單選擇已提供的研究來源。"
                )
            button.setToolTip(
                "開啟既有來源條件頁；這是篩選入口，不是推薦，也不會自動執行查詢。"
                if len(matches) == 1
                else f"此來源尚未掛載：{self._RECIPE_LABELS[key]}。"
            )
        active_source = self._source_by_key.get(self._active_key or "")
        self.technical_source_entry_button.setEnabled(
            active_source is not None
            and not active_source.ml
            and self._source_preparation_target(active_source) is not None
        )
        self.technical_source_entry_button.setToolTip(
            "展開目前來源的核驗區；不會替你選版本、核驗來源或執行查詢。"
            if active_source is not None
            and not active_source.ml
            and self._source_preparation_target(active_source) is not None
            else "請先選擇一個研究來源；模型研究來源不支援此流程。"
        )
        available_quick_routes = any(
            button.isEnabled() for button in self.quick_route_buttons.values()
        )
        if available_quick_routes:
            self.source_recovery_panel.hide()
        else:
            visible_sources = [
                source for source in self._sources
                if source.ml == self._ml_mode
            ]
            technical_sources = [
                source for source in self._sources
                if (type(source.widget).__module__, type(source.widget).__name__)
                == self._CONDITION_RECIPE_SOURCE
                and not source.ml
                and self._source_preparation_target(source) is not None
            ]
            self.source_recovery_panel.show()
            if len(technical_sources) == 1:
                self.source_recovery_status.setText(
                    "主要來源捷徑未掛載；可先載入或核驗每日技術來源，再設定條件。"
                )
                self.source_recovery_button.setText("前往每日技術來源核驗")
                self.source_recovery_button.setEnabled(True)
            elif visible_sources:
                self.source_recovery_status.setText(
                    "主要來源捷徑未掛載；可從完整清單選擇目前已載入的研究頁。"
                )
                self.source_recovery_button.setText("選擇已載入來源")
                self.source_recovery_button.setEnabled(True)
            else:
                self.source_recovery_status.setText(
                    "目前沒有已載入的研究來源；請先返回市場探索載入來源頁，再回到這裡篩選。"
                )
                self.source_recovery_button.setText("尚無可用來源")
                self.source_recovery_button.setEnabled(False)
        self._refresh_condition_recipe_availability(recipe_sources)
        self._refresh_save_filter_action()

    def _open_source_recovery(self) -> bool:
        """導向已掛載的來源準備頁或完整來源清單，不啟動任何讀取。"""

        technical_sources = [
            source for source in self._sources
            if (type(source.widget).__module__, type(source.widget).__name__)
            == self._CONDITION_RECIPE_SOURCE
            and not source.ml
            and self._source_preparation_target(source) is not None
        ]
        if len(technical_sources) == 1 and not self._ml_mode:
            if not self.select_source(technical_sources[0].key):
                return False
            return self.open_technical_source_preparation()

        if not any(source.ml == self._ml_mode for source in self._sources):
            return False
        if self.more_source_options.is_collapsed():
            self.more_source_options.set_collapsed(False)
        self.combo.setFocus(Qt.FocusReason.OtherFocusReason)
        self.refresh_workflow()
        return True

    def _refresh_condition_recipe_availability(self, recipe_sources: list[_Source]) -> None:
        """來源未核驗、忙碌或不支援該規則時，清楚說明並停用捷徑。"""
        widget = recipe_sources[0].widget if len(recipe_sources) == 1 else None
        query = getattr(widget, "current_query", None) if widget is not None else None
        busy = widget is not None and (
            getattr(widget, "_worker", None) is not None
            or getattr(widget, "_pending", None) is not None
            or bool(getattr(widget, "_closing", False))
        )
        if self._ml_mode or widget is None:
            state = "每日技術來源未掛載或目前在模型研究模式；條件捷徑不可用。"
        elif query is None:
            state = (
                "尚未核驗保存來源；按「前往來源核驗區」展開準備區，再查詢版本、明選來源並嚴格核驗。"
                "按鈕只導覽，不會自動核驗或執行查詢。"
            )
        elif busy:
            state = "來源正在處理，完成後才能使用條件捷徑。"
        else:
            decision_date = str(getattr(query, "decision_date", "") or "未知")
            state = (
                f"每日技術保存來源已載入，決策日 {decision_date}。捷徑會使用此來源並取代所有技術規則，"
                "保留非規則條件；按下後會立即查詢。手動調整規則才需另按來源頁的查詢按鈕。"
            )
        self.condition_recipe_state.setText(state)
        recipe_section_available = bool(
            query is not None and not busy and not self._ml_mode
        )
        active = self._source_by_key.get(getattr(self, "_active_key", None) or "")
        is_other_provider = active is not None and self._provider_snapshot(active) is not None
        self.condition_recipe_state.setVisible(not is_other_provider or recipe_section_available)
        self.condition_recipe_group_label.setVisible(recipe_section_available)
        self.condition_recipe_explanation.setVisible(recipe_section_available)
        self.condition_recipe_hint.setVisible(recipe_section_available)
        keys = getattr(query, "method_rule_keys", ()) if query is not None else ()
        controls = getattr(widget, "_rule_filters", {}) if widget is not None else {}
        for key, button in self.condition_recipe_buttons.items():
            enabled = bool(
                widget is not None and query is not None and not busy and not self._ml_mode
                and key in keys and key in controls
            )
            button.setEnabled(enabled)
            button.setVisible(recipe_section_available)
            description = self._CONDITION_RECIPE_DESCRIPTIONS[key]
            button.setToolTip(
                description + (
                    "按下會套用這一個條件並查詢已核驗來源。它會取代全部技術規則；"
                    "來源、股票及排序等其他條件保留。結果顯示於下方，非推薦。"
                    if enabled else state + " 若來源不支援此規則，該捷徑仍不可用。"
                )
            )

    def open_technical_source_preparation(self) -> bool:
        """定位目前來源的準備控制；不替使用者選來源或啟動讀取。"""
        source = self._source_by_key.get(self._active_key or "")
        if source is None or source.ml:
            return False
        if self._provider_snapshot(source) is not None:
            return self._open_provider_stage(source, "source")
        target = self._source_preparation_target(source)
        if target is None:
            return False
        if isinstance(target, CollapsibleSectionPanel) and target.is_collapsed():
            target.toggle_button.click()
        self._ensure_source_target_visible(source, target)
        self.refresh_workflow()
        return True

    @staticmethod
    def _source_preparation_target(source: _Source) -> QWidget | None:
        preparation = source.widget.findChild(
            CollapsibleSectionPanel, "screenerSourcePreparationDisclosure"
        )
        if preparation is not None:
            return preparation
        for name in (
            "sources",
            "refresh_button",
            "refresh_catalog_button",
            "catalog_list",
            "choose_root_button",
        ):
            candidate = getattr(source.widget, name, None)
            if isinstance(candidate, QWidget):
                return candidate
        return None

    def _active_technical_source(self) -> _Source | None:
        source = self._source_by_key.get(self._active_key or "")
        if source is None or source.ml:
            return None
        qualified = (type(source.widget).__module__, type(source.widget).__name__)
        return source if qualified == self._CONDITION_RECIPE_SOURCE else None

    @staticmethod
    def _expand_source_section(source: _Source, object_name: str, target: QWidget) -> bool:
        panel = source.widget.findChild(CollapsibleSectionPanel, object_name)
        if panel is None:
            return False
        if panel.is_collapsed():
            panel.toggle_button.click()
        parent = target.parentWidget()
        while parent is not None:
            if isinstance(parent, QScrollArea):
                parent.ensureWidgetVisible(target)
                break
            parent = parent.parentWidget()
        return not panel.is_collapsed()

    def open_technical_conditions(self) -> bool:
        """定位目前來源的條件控制，不切來源、不執行查詢。"""
        source = self._source_by_key.get(self._active_key or "")
        if source is None:
            return False
        snapshot = self._provider_snapshot(source)
        if snapshot is not None:
            if snapshot.workflow_mode != "configure_then_verify_query" and not self._source_query_ready(source):
                return False
            return self._open_provider_stage(source, "conditions")
        if not self._source_query_ready(source):
            return False
        view = source.widget
        target = next(
            (
                candidate
                for candidate in (
                    getattr(view, "rule_filter_container", None),
                    getattr(view, "filter_panel", None),
                    getattr(view, "filter_group", None),
                    getattr(view, "controls_group", None),
                    getattr(view, "rule_filter_host", None),
                )
                if isinstance(candidate, QWidget)
            ),
            None,
        )
        if target is None:
            return False
        panel = view.findChild(
            CollapsibleSectionPanel, "screenerAdvancedConditionsDisclosure"
        )
        if panel is not None and panel.is_collapsed():
            panel.toggle_button.click()
        controls_toggle = getattr(view, "query_controls_toggle", None)
        if (
            target.isHidden()
            and isinstance(controls_toggle, QAbstractButton)
            and controls_toggle.isCheckable()
            and not controls_toggle.isChecked()
        ):
            controls_toggle.click()
        self._ensure_source_target_visible(source, target)
        self.refresh_workflow()
        return True

    def locate_technical_query_or_results(self) -> bool:
        """定位既有查詢按鈕或結果表；永不代替使用者按下查詢。"""
        source = self._active_technical_source()
        if source is None or getattr(source.widget, "current_query", None) is None:
            return False
        if getattr(source.widget, "workflow_has_unapplied_query_changes", lambda: False)():
            target = getattr(source.widget, "apply_button", None)
            if not isinstance(target, QWidget):
                return False
            result = self._expand_source_section(
                source, "screenerAdvancedConditionsDisclosure", target
            )
        else:
            target = getattr(source.widget, "table", None)
            if not isinstance(target, QWidget):
                return False
            parent = target.parentWidget()
            while parent is not None:
                if isinstance(parent, QScrollArea):
                    parent.ensureWidgetVisible(target)
                    break
                parent = parent.parentWidget()
            result = True
        self.refresh_workflow()
        return result

    def _source_query_ready(self, source: _Source) -> bool:
        snapshot = self._provider_snapshot(source)
        if snapshot is not None:
            return snapshot.source_state in ("verified", "stale", "degraded") and snapshot.result_version is not None
        action = self._QUERY_ACTIONS.get(
            (type(source.widget).__module__, type(source.widget).__name__)
        )
        if action is None:
            return False
        value = getattr(source.widget, action[0], None)
        if callable(value):
            value = value()
        return value is not None

    @staticmethod
    def _provider_snapshot(source: _Source) -> ScreenerWorkflowSnapshot | None:
        reader = getattr(source.widget, "screener_workflow_snapshot", None)
        if not callable(reader):
            return None
        value = reader()
        return value if isinstance(value, ScreenerWorkflowSnapshot) else None

    def _open_provider_stage(self, source: _Source, stage: str) -> bool:
        opener = getattr(source.widget, "screener_workflow_open", None)
        target_reader = getattr(source.widget, "screener_workflow_target", None)
        if not callable(opener) or not callable(target_reader) or not opener(stage):
            return False
        if stage == "results" and self._compact_result_key is not None:
            self._collapse_compact_workflow()
        target = target_reader(stage)
        if isinstance(target, QWidget):
            self._ensure_source_target_visible(source, target, align_top=stage == "results")
            if stage == "results":
                self._pending_reveal = (source.widget, target)
                self._reveal_timer.start(0)
        self.refresh_workflow()
        return True

    def _finish_explicit_result_reveal(self) -> None:
        pending = self._pending_reveal
        self._pending_reveal = None
        if pending is None:
            return
        widget, target = pending
        source = self._source_by_key.get(self._active_key or "")
        reader = getattr(widget, "screener_workflow_target", None)
        if (source is None or source.widget is not widget or not callable(reader)
                or reader("results") is not target or self.result_pages.currentWidget() is not self.scroll):
            return
        self._ensure_source_target_visible(source, target, align_top=True)

    @staticmethod
    def _widget_layout(widget: QWidget | None) -> QLayout | None:
        if widget is None:
            return None
        layout_attr = getattr(widget, "layout", None)
        layout = layout_attr() if callable(layout_attr) else layout_attr
        return layout if isinstance(layout, QLayout) else None

    @staticmethod
    def _activate_widget_hierarchy(target: QWidget) -> None:
        chain: list[QWidget] = []
        current: QWidget | None = target
        while current is not None:
            chain.append(current)
            current = current.parentWidget()
        for widget in reversed(chain):
            layout = UnifiedScreenerWorkspace._widget_layout(widget)
            if layout is not None:
                layout.activate()
            if isinstance(widget, QScrollArea):
                scroll_widget = widget.widget()
                if scroll_widget is not None:
                    scroll_layout = UnifiedScreenerWorkspace._widget_layout(scroll_widget)
                    if scroll_layout is not None:
                        scroll_layout.activate()
                    QApplication.sendEvent(
                        scroll_widget, QEvent(QEvent.Type.LayoutRequest)
                    )
                    if scroll_layout is not None:
                        scroll_layout.activate()
        # 結果從空態切換後，巢狀 splitter 的新最小高度須先由內向外
        # 傳給 QScrollArea；只由外向內 activate 可能沿用空態的舊下限。
        for widget in chain:
            layout = UnifiedScreenerWorkspace._widget_layout(widget)
            if layout is not None:
                layout.invalidate()
                layout.activate()

    @staticmethod
    def _ensure_source_target_visible(source: _Source, target: QWidget, *, align_top: bool = False) -> None:
        UnifiedScreenerWorkspace._activate_widget_hierarchy(target)
        if align_top:
            # 結果表可能比可視區高，Qt 預設置中會把表頭捲出畫面。
            # 由內向外處理各層捲動區，保留可讀的表頭與首列。
            parent = target.parentWidget()
            while parent is not None:
                if isinstance(parent, QScrollArea):
                    if (
                        parent.verticalScrollBarPolicy()
                        == Qt.ScrollBarPolicy.ScrollBarAlwaysOff
                    ):
                        parent.verticalScrollBar().setValue(0)
                    else:
                        parent.ensureWidgetVisible(target, 0, 0)
                        viewport = parent.viewport()
                        top = target.mapTo(viewport, QPoint(0, 0)).y()
                        bar = parent.verticalScrollBar()
                        bar.setValue(bar.value() + top)
                parent = parent.parentWidget()
            return
        # 從目標向外依序定位，來源自身也可能包有內層 QScrollArea。
        parent = target.parentWidget()
        while parent is not None:
            if isinstance(parent, QScrollArea):
                parent.ensureWidgetVisible(target)
            parent = parent.parentWidget()

    def execute_active_query_or_show_results(self) -> bool:
        """由使用者明確執行已變更的查詢，或定位目前來源的既有結果。"""
        source = self._source_by_key.get(self._active_key or "")
        if source is not None and not source.ml:
            snapshot = self._provider_snapshot(source)
            if snapshot is not None:
                if snapshot.query_state == "running" or snapshot.source_state == "loading":
                    return False
                if not self._source_query_ready(source):
                    return self._open_provider_stage(source, "source")
                if snapshot.conditions_changed is False and snapshot.query_state == "complete":
                    return self._open_provider_stage(source, "results")
                execute = getattr(source.widget, "screener_workflow_execute", None)
                if not callable(execute) or not execute():
                    return False
                self.refresh_workflow()
                return True
        if source is None or source.ml or not self._source_query_ready(source):
            self.refresh_workflow()
            return False
        action = self._QUERY_ACTIONS.get(
            (type(source.widget).__module__, type(source.widget).__name__)
        )
        if action is None:
            return False
        query_action = getattr(source.widget, action[1], None)
        if not callable(query_action):
            return False
        pending_reader = getattr(source.widget, "workflow_has_unapplied_query_changes", None)
        page = getattr(source.widget, "_page", None)
        has_pending_changes = bool(pending_reader()) if callable(pending_reader) else True
        if has_pending_changes or page is None:
            query_action()
        result_target = next(
            (
                candidate
                for name in ("table", "results_table", "results_view", "result_table")
                if isinstance(candidate := getattr(source.widget, name, None), QWidget)
            ),
            None,
        )
        if result_target is not None:
            self._ensure_source_target_visible(source, result_target)
        self.refresh_workflow()
        return True

    def refresh_workflow(self) -> None:
        """同步三步狀態；不替使用者載入來源或執行查詢。"""
        if self._ml_mode or self._daily_list_active():
            return
        active = self._source_by_key.get(self._active_key or "")
        if (self.daily_list is not None and active is not None
                and active.widget is getattr(self.recommendation_view, "result_panel", None)):
            return
        recipe_sources = [
            source for source in self._sources
            if (type(source.widget).__module__, type(source.widget).__name__)
            == self._CONDITION_RECIPE_SOURCE and not source.ml
        ]
        self._refresh_condition_recipe_availability(recipe_sources)
        if active is not None:
            snapshot = self._provider_snapshot(active)
            if snapshot is not None:
                self._render_provider_workflow(active, snapshot)
                self._refresh_compact_workflow(active, snapshot)
                self._refresh_mockup4_chrome(active, snapshot)
                self._refresh_lens_rail(active, snapshot)
                self._refresh_screener_summary_strip(active, snapshot)
                return
        self._compact_result_key = None
        self.workflow_data_status.setStyleSheet("")
        self.technical_source_entry_button.setText("前往來源核驗區")
        self.workflow_data_card.setTitle("1 選來源與核驗")
        self.workflow_results_card.setTitle("3 查詢與結果")
        if active is None:
            self.workflow_data_status.setText("目前尚未選取研究來源。")
            self.workflow_condition_status.setText("先選擇資料來源，再查看可用條件。")
            self.workflow_results_status.setText("完成來源核驗與條件設定後，可在此執行查詢。")
        else:
            view = active.widget
            source_reader = getattr(view, "workflow_source_summary", None)
            condition_reader = getattr(view, "workflow_conditions_summary", None)
            pending_reader = getattr(view, "workflow_has_unapplied_query_changes", None)
            result_reader = getattr(view, "workflow_results_summary", None)
            ready = self._source_query_ready(active)
            self.workflow_data_status.setText(
                source_reader()
                if callable(source_reader)
                else f"目前來源：{active.label}｜{'已核驗' if ready else '尚未核驗'}"
            )
            if not ready:
                self.workflow_condition_status.setText("先明確選取並核驗來源，才能設定條件。")
                self.workflow_results_status.setText("完成第 1 步來源核驗後，才能執行查詢。")
            else:
                conditions = (
                    condition_reader() if callable(condition_reader) else "條件摘要未提供。"
                )
                has_changes = bool(pending_reader()) if callable(pending_reader) else False
                self.workflow_condition_status.setText(
                    conditions + ("｜尚未查詢" if has_changes else "｜按第 3 步執行")
                    if callable(condition_reader)
                    else (
                        "來源已核驗；條件控制在下方。設定後按上方「執行查詢」。"
                        if has_changes
                        else "來源已核驗；條件控制在下方，可按上方「執行查詢」。"
                    )
                )
                self.workflow_results_status.setText(
                    result_reader()
                    if callable(result_reader)
                    else "查詢完成後，結果會留在本頁目前來源區。"
                )
        self.workflow_condition_button.setEnabled(
            active is not None and self._source_query_ready(active)
        )
        self.workflow_results_button.setEnabled(
            active is not None and self._source_query_ready(active)
        )
        if active is None or not self._source_query_ready(active):
            self.workflow_results_button.setText("先核驗來源")
        else:
            pending_reader = getattr(
                active.widget, "workflow_has_unapplied_query_changes", None
            )
            self.workflow_results_button.setText(
                "查看結果"
                if callable(pending_reader) and not pending_reader()
                else "執行查詢"
            )

        self._refresh_mockup4_chrome(active, None)
        self._refresh_lens_rail(active, None)
        self._refresh_screener_summary_strip(active, None)

    def _refresh_screener_summary_strip(
        self, source: _Source | None, snapshot: ScreenerWorkflowSnapshot | None
    ) -> None:
        if not hasattr(self, "_screener_summary_strip"):
            return
        display_snapshot = snapshot
        if source is not None and display_snapshot is None:
            reader = getattr(source.widget, "screener_workflow_context_snapshot", None)
            candidate = reader() if callable(reader) else None
            if isinstance(candidate, ScreenerWorkflowSnapshot):
                display_snapshot = candidate
        universe_text = source.label if source is not None else "尚未選擇"
        if self._lens_selected_key == "all" and self._combined_projection is not None:
            rule_text = "三種規則命中名單"
        elif self._lens_selected_key in self._CONDITION_RECIPE_LABELS:
            rule_text = self._CONDITION_RECIPE_LABELS[self._lens_selected_key]
        elif source is not None:
            cond_reader = getattr(source.widget, "workflow_conditions_summary", None)
            raw_cond = cond_reader() if callable(cond_reader) else ""
            rule_text = raw_cond.split("｜")[0] if raw_cond else source.label
        else:
            rule_text = "尚未設定"
        effective_date = "未知"
        if display_snapshot is not None:
            version = display_snapshot.result_version
            effective_date = (
                (version.decision_date if version is not None else None)
                or display_snapshot.research_decision_date
                or (version.data_date if version is not None else None)
                or display_snapshot.source_cutoff_date
                or "未知"
            )
        count_text = "尚未查詢"
        if source is not None and display_snapshot is not None:
            counts = getattr(getattr(source.widget, "_result", None), "counts", None)
            match_count = getattr(counts, "predicate_match_count", None)
            if isinstance(match_count, int) and match_count >= 0:
                count_text = f"{match_count} 檔"
            else:
                count_reader = getattr(source.widget, "screener_workflow_candidate_count", None)
                cand_count = count_reader() if callable(count_reader) else None
                if isinstance(cand_count, int) and cand_count >= 0:
                    count_text = f"{cand_count} 檔"
        dirty = False
        if display_snapshot is not None and display_snapshot.conditions_changed is True:
            dirty = True
        elif source is not None:
            pending_reader = getattr(source.widget, "workflow_has_unapplied_query_changes", None)
            dirty = bool(pending_reader()) if callable(pending_reader) else False
        self._screener_summary_label.setText(
            f"母體：{universe_text}｜規則：{rule_text}｜生效日：{effective_date}｜結果筆數：{count_text}"
        )
        self._screener_dirty_badge.setVisible(dirty)

    def _refresh_lens_rail(
        self, source: _Source | None, snapshot: ScreenerWorkflowSnapshot | None
    ) -> None:
        """讀取來源現有的結果計數；未查詢的組合保留未知。"""
        count_text = "尚未查詢"
        display_snapshot = snapshot
        if source is not None and display_snapshot is None:
            reader = getattr(source.widget, "screener_workflow_context_snapshot", None)
            candidate = reader() if callable(reader) else None
            if isinstance(candidate, ScreenerWorkflowSnapshot):
                display_snapshot = candidate
        self._invalidate_combined_if_changed(source, display_snapshot)
        self.combined_panel.prepare_button.setVisible(
            source is not None and callable(getattr(source.widget, "screener_lens_prepare", None))
        )
        source_ready = (
            display_snapshot is not None
            and display_snapshot.source_state in ("verified", "degraded")
        )
        if self.daily_list is None:
            self.combined_panel.set_source_setup_needed(
                self._combined_projection is None and not source_ready
            )
        else:
            can_prepare = source is not None and callable(getattr(source.widget, "screener_lens_prepare", None))
            self.combined_panel.prepare_button.setVisible(source_ready and can_prepare)
            self.combined_panel.prepare_button.setEnabled(
                source_ready and display_snapshot is not None
                and display_snapshot.conditions_changed is False and display_snapshot.query_state == "complete"
            )
            self.context_header.query_button.setEnabled(
                source is not None and self._source_query_ready(source)
                and (display_snapshot is None or display_snapshot.query_state != "running")
            )
            self._latest_snapshot_button.setEnabled(
                self._latest_read_source is None and (
                    display_snapshot is None
                    or (display_snapshot.source_state != "loading" and display_snapshot.conditions_changed is not True)
                )
            )
        if source is not None and display_snapshot is not None and snapshot is None:
            count_reader = getattr(source.widget, "screener_workflow_candidate_count", None)
            candidate_count = count_reader() if callable(count_reader) else None
            if type(candidate_count) is int and candidate_count >= 0:
                count_text = f"候選 {candidate_count} 檔"
            elif display_snapshot.conditions_changed:
                count_text = "條件已變更，結果待更新"
        if source is not None and snapshot is not None:
            if snapshot.conditions_changed is True:
                count_text = "條件已變更，結果待更新"
            elif snapshot.conditions_changed is None:
                count_text = "條件狀態未知"
            elif snapshot.query_state == "complete" and snapshot.result_version is not None:
                result = getattr(source.widget, "_result", None)
                counts = getattr(result, "counts", None)
                count = getattr(counts, "predicate_match_count", None)
                qualified = (type(source.widget).__module__, type(source.widget).__name__)
                result_query = getattr(result, "query", None)
                revenue_threshold = (
                    qualified == self._RECIPE_CLASSES["official_technical_revenue"]
                    and getattr(result_query, "minimum_yoy_percent", None) is not None
                )
                quality_pins = dict(getattr(result, "source_pins", ()))
                if revenue_threshold and "monthly_formal_quality_identity_sha256" not in quality_pins:
                    count_text = "月營收逐列品質待核對"
                elif snapshot.source_state != "verified":
                    count_text = "來源未完整核驗，計數待確認"
                elif type(count) is int and count >= 0:
                    count_text = f"符合 {count} 檔"
                else:
                    count_text = "結果計數未提供"
        recipe_sources = [
            item for item in self._sources
            if (type(item.widget).__module__, type(item.widget).__name__) == self._CONDITION_RECIPE_SOURCE
            and not item.ml
        ]
        widget = recipe_sources[0].widget if len(recipe_sources) == 1 else None
        query = getattr(widget, "current_query", None) if widget is not None else None
        keys = getattr(query, "method_rule_keys", ()) if query is not None else ()
        controls = getattr(widget, "_rule_filters", {}) if widget is not None else {}
        busy = widget is None or any(
            getattr(widget, name, None) is not None for name in ("_worker", "_pending")
        ) or bool(getattr(widget, "_closing", False))
        combined_stale = bool(
            self._combined_projection is not None
            and (display_snapshot is None or display_snapshot.conditions_changed is not False
                 or display_snapshot.query_state != "complete"
                 or display_snapshot.source_state not in ("verified", "degraded"))
        )
        count_prefix = "上次符合" if combined_stale else "符合"
        combined_count = (
            f"{count_prefix} {len(self._combined_projection.candidates)} 檔"
            if self._combined_projection is not None else "尚未取得可彙整結果"
        )
        items = [
            ScreenerLensItem("all", "三種規則命中名單" if self.daily_list is not None else "★ 綜合名單（全部命中）", combined_count),
            ScreenerLensItem("current", "目前條件", count_text),
        ]
        combined_counts = dict(self._combined_projection.lens_counts) if self._combined_projection else {}
        for key, label in self._CONDITION_RECIPE_LABELS.items():
            is_active_source = source is not None and source.widget is widget
            enabled = bool(is_active_source and not busy and query is not None and key in keys and key in controls and not self._ml_mode)
            lens_count_reader = getattr(widget, "screener_workflow_lens_count", None) if widget is not None else None
            lens_count = lens_count_reader(key) if callable(lens_count_reader) and source is not None and source.widget is widget else None
            value = (f"{count_prefix} {combined_counts[key]} 檔" if key in combined_counts else
                     f"符合 {lens_count} 檔" if type(lens_count) is int and lens_count >= 0 else "尚未查詢")
            items.append(ScreenerLensItem(key, label, value, enabled=enabled or key in combined_counts,
                                          unavailable_reason="請從上方切換來源，並核驗支援此規則的每日技術來源。"))
        if self._combined_projection is not None:
            existing = {item.key for item in items}
            for key, label in self._combined_projection.lens_labels:
                if key not in existing:
                    items.append(ScreenerLensItem(key, label, f"{count_prefix} {combined_counts[key]} 檔"))
        self.lens_rail.set_items(items, self._lens_selected_key)
        if self.daily_list is not None and source is not None and source.key == self._last_custom_key:
            self._last_custom_lens = self._lens_selected_key
        if source is None:
            self.context_header.set_status(source="尚未選擇", decision_date=None, data_date=None,
                                           source_state="來源狀態未知", quality=None, conditions_changed=None)
        elif display_snapshot is None:
            pending_reader = getattr(source.widget, "workflow_has_unapplied_query_changes", None)
            changed = bool(pending_reader()) if callable(pending_reader) else None
            self.context_header.set_status(source=source.label, decision_date=None, data_date=None,
                                           source_state="來源狀態依原頁核對", quality=None, conditions_changed=changed)
        else:
            state = {"verified": "已核驗", "degraded": "已核驗／部分降級", "stale": "資料過期",
                     "not_loaded": "尚未載入", "loading": "處理中", "failed": "來源失敗",
                     "cancelled": "已取消", "unknown": "未知"}.get(display_snapshot.source_state, "未知")
            version = display_snapshot.result_version
            data_date = version.data_date if version is not None else None
            data_label = "資料日"
            if data_date is None and display_snapshot.source_cutoff_date is not None:
                data_date = display_snapshot.source_cutoff_date
                data_label = "來源截止日"
            if data_date is None and self._combined_projection is not None:
                # 投影已由 _invalidate_combined_if_changed 核對來源與版本；
                # 此日期來自同一來源 owner 的完整結果，不從決策日推算。
                data_date = self._combined_projection.source.data_date
                if self._combined_projection.source.availability_basis == "owner_t_plus_one":
                    data_label = "來源截止日"
            decision_date = (self._combined_projection.source.decision_date
                             if self._combined_projection is not None else
                             display_snapshot.research_decision_date
                             if display_snapshot.source_cutoff_date is not None else
                             version.decision_date if version else None)
            self.context_header.set_status(source=source.label,
                                           decision_date=decision_date,
                                           data_date=data_date,
                                           source_state=state, quality=display_snapshot.quality,
                                           conditions_changed=display_snapshot.conditions_changed,
                                           data_date_label=data_label,
                                           version=version.identity if version is not None else None)

    def show_combined_lenses(self) -> None:
        """切換至跨組合綜合名單視圖。"""
        self._select_lens("all")

    def _select_lens(self, key: str) -> None:
        """選擇技術條件只更新來源控制，不會執行查詢。"""
        if key == "custom":
            self._toggle_drawer("conditions")
            self._refresh_lens_rail(self._source_by_key.get(self._active_key or ""),
                                    self._provider_snapshot(self._source_by_key[self._active_key])
                                    if self._active_key in self._source_by_key else None)
            return
        if key == "all":
            self._close_native_detail()
            self._lens_selected_key = key
            self.result_pages.setCurrentWidget(self.combined_panel)
            self._open_combined_lenses()
            self.refresh_workflow()
            return
        if key == "current":
            if key != self._lens_selected_key:
                self._close_native_detail()
                source = self._source_by_key.get(self._active_key or "")
                restore = getattr(source.widget, "screener_lens_restore_current", None) if source is not None else None
                if callable(restore):
                    restore()
            self._lens_selected_key = key
            self.result_pages.setCurrentWidget(self.scroll)
            self.refresh_workflow()
            return
        source = self._source_by_key.get(self._active_key or "")
        if self._combined_projection is not None and key in dict(self._combined_projection.lens_counts) and source is not None:
            select = getattr(source.widget, "screener_lens_select_cached", None)
            if callable(select) and select(key):
                if key != self._lens_selected_key:
                    self._close_native_detail()
                self._lens_selected_key = key
                self.result_pages.setCurrentWidget(self.scroll)
                self.refresh_workflow()
                return
        if key not in self._CONDITION_RECIPE_LABELS:
            return
        matches = [
            item for item in self._sources
            if (type(item.widget).__module__, type(item.widget).__name__) == self._CONDITION_RECIPE_SOURCE
            and not item.ml
        ]
        if len(matches) != 1 or source is None or source.widget is not matches[0].widget:
            return
        restore = getattr(matches[0].widget, "screener_workflow_select_cached_lens", None)
        if callable(restore) and restore(key):
            self._close_native_detail()
            self._lens_selected_key = key
            self.result_pages.setCurrentWidget(self.scroll)
            self.select_source(matches[0].key)
            self.refresh_workflow()
            return
        apply_recipe = getattr(matches[0].widget, "apply_condition_recipe", None)
        if not callable(apply_recipe) or not apply_recipe(key):
            return
        self._close_native_detail()
        self._lens_selected_key = key
        self.result_pages.setCurrentWidget(self.scroll)
        self.select_source(matches[0].key)
        self.refresh_workflow()

    def _invalidate_combined_if_changed(
        self, source: _Source | None, snapshot: ScreenerWorkflowSnapshot | None
    ) -> None:
        projection = self._combined_projection
        if projection is None:
            return
        version = snapshot.result_version if snapshot is not None else None
        reader = getattr(source.widget, "screener_lens_cache_identity", None) if source is not None else None
        try:
            current_identity = reader() if callable(reader) else None
        except Exception:
            current_identity = None
        if (source is None or source.widget is not self._combined_source_widget
                or snapshot is None or version is None or version.identity != projection.source.identity
                or version.decision_date != (projection.source.source_decision_date or projection.source.decision_date)
                or (version.data_date is not None and version.data_date != projection.source.data_date)
                or current_identity != self._combined_cache_identity):
            self._combined_projection = None
            self._combined_source_widget = None
            self._combined_cache_identity = None
            self.combined_panel.set_unavailable("來源、條件或結果已變更，請重新核對已完成的組合。")
            return
        if snapshot.conditions_changed is not False:
            notice = "條件已變更或狀態未知；下方保留上次結果"
        elif snapshot.query_state != "complete" or snapshot.source_state not in ("verified", "degraded"):
            notice = "目前查詢尚未完成或來源狀態改變；下方保留上次結果"
        else:
            notice = ""
        self.combined_panel.set_result_notice(notice)

    def _open_combined_lenses(self) -> None:
        """只讀來源 owner 已提供的完整快取，絕不觸發背景查詢。"""
        source = self._source_by_key.get(self._active_key or "")
        snapshot = self._provider_snapshot(source) if source is not None else None
        if source is not None and snapshot is None:
            read_context = getattr(source.widget, "screener_workflow_context_snapshot", None)
            context = read_context() if callable(read_context) else None
            if isinstance(context, ScreenerWorkflowSnapshot):
                snapshot = context
        # 來源與快取身分仍相同時，返回舊名單應保留原選列及詳情。
        # 條件變更或查詢執行中只加註舊結果，版本失效則由守衛清除。
        if self._combined_projection is not None:
            self._invalidate_combined_if_changed(source, snapshot)
            if self._combined_projection is not None:
                return
        version = snapshot.result_version if snapshot is not None else None
        if (source is None or snapshot is None or snapshot.source_state not in ("verified", "degraded")
                or snapshot.query_state != "complete" or snapshot.conditions_changed is not False
                or version is None or not version.identity or not version.decision_date):
            self.combined_panel.set_unavailable("目前來源或結果版本未完成核驗，或條件尚未套用。")
            return
        read_identity = getattr(source.widget, "screener_lens_cache_identity", None)
        read_results = getattr(source.widget, "screener_lens_cached_results", None)
        if not callable(read_identity) or not callable(read_results):
            read_reason = getattr(source.widget, "screener_lens_unavailable_reason", None)
            reason = read_reason() if callable(read_reason) else None
            self.combined_panel.set_unavailable(
                reason if isinstance(reason, str) and reason else "來源尚未提供可核驗的完整組合結果。"
            )
            return
        try:
            cache_identity = read_identity()
            results = read_results()
            if cache_identity is None and results is None:
                read_reason = getattr(source.widget, "screener_lens_unavailable_reason", None)
                reason = read_reason() if callable(read_reason) else None
                self.combined_panel.set_unavailable(
                    reason if isinstance(reason, str) and reason else "尚未查詢各組合。"
                )
                return
            if (not isinstance(cache_identity, str) or not cache_identity
                    or cache_identity != cache_identity.strip() or read_identity() != cache_identity):
                raise LensProjectionError("cache_identity:unknown_or_changed")
            if not isinstance(results, tuple) or any(not isinstance(item, LensResult) for item in results):
                raise LensProjectionError("results:unavailable")
            projection = project_combined_lenses(results)
            if (projection.source.identity != version.identity
                    or (projection.source.source_decision_date or projection.source.decision_date) != version.decision_date
                    or (version.data_date is not None and projection.source.data_date != version.data_date)):
                raise LensProjectionError("results:source_or_dates_mismatch")
        except Exception:
            self.combined_panel.set_unavailable("來源、日期、完整性或可得時間無法確認一致。")
            return
        self._combined_projection = projection
        self._combined_source_widget = source.widget
        self._combined_cache_identity = cache_identity
        self.combined_panel.set_projection(projection)

    def _prepare_combined_lenses(self, *, offline: bool = False) -> None:
        source = self._source_by_key.get(self._active_key or "")
        prepare = getattr(source.widget, "screener_lens_prepare", None) if source is not None else None
        started = callable(prepare) and (prepare(allow_online_probe=False) if offline else prepare())
        if not started:
            if offline:
                self._show_active_query_results()
            self.combined_panel.status.setText("目前來源未就緒；請先核驗來源並套用條件。")
            return
        self.combined_panel.prepare_button.setEnabled(False)
        self.combined_panel.status.setText("正在唯讀查詢各組合；請稍候。")

    def _on_lens_cache_settled(self, widget: QWidget, success: bool, message: str) -> None:
        source = self._source_by_key.get(self._active_key or "")
        if source is None or source.widget is not widget:
            return
        self.combined_panel.prepare_button.setEnabled(True)
        if success and self.result_pages.currentWidget() is self.combined_panel:
            self._open_combined_lenses()
            self.refresh_workflow()
        elif not success:
            self.combined_panel.status.setText(f"組合查詢未完成：{message}")


    def _render_provider_workflow(
        self, source: _Source, snapshot: ScreenerWorkflowSnapshot
    ) -> None:
        def version_text(version: Any) -> str:
            return f"{version.label}（決策日 {version.decision_date or '未知'}）"

        self.workflow_data_card.setTitle(
            "1 選資料" if snapshot.workflow_mode == "configure_then_verify_query"
            else "1 選資料與核驗"
        )
        self.workflow_results_card.setTitle(
            "3 核驗與結果" if snapshot.workflow_mode == "configure_then_verify_query"
            else "3 查詢與結果"
        )
        source_status = {
            "not_loaded": "尚未載入",
            "loading": "資料處理中",
            "verified": "保存來源已核驗",
            "stale": "保存資料已過期",
            "degraded": "保存來源已核驗，資料品質受限",
            "failed": "來源處理失敗",
            "cancelled": "來源處理已取消",
            "unknown": "來源狀態未知",
        }.get(snapshot.source_state, "來源狀態未知")
        lines = [part for part in (snapshot.source_summary, f"來源狀態：{source_status}") if part]
        version_warning = False
        if snapshot.result_version is not None:
            lines.append(f"結果使用：{version_text(snapshot.result_version)}")
        if snapshot.selected_version is not None:
            lines.append(f"清單選取：{version_text(snapshot.selected_version)}")
        if snapshot.result_version is not None and snapshot.selected_version is not None:
            same = same_screener_version(snapshot.result_version, snapshot.selected_version)
            if same is False:
                lines.append("選取版本與目前結果不同；下方仍顯示原結果。")
                version_warning = True
            elif same is None:
                lines.append("版本身份不足，無法確認選取版本是否與結果相同。")
                version_warning = True
        if snapshot.quality:
            lines.append(f"資料品質：{snapshot.quality}")
        self.workflow_data_status.setText("\n".join(lines))
        self.workflow_data_status.setStyleSheet(
            f"color: {MIDNIGHT_ANALYST.warning};" if version_warning else ""
        )
        self.technical_source_entry_button.setText(
            f"前往核驗所選版本（{snapshot.selected_version.decision_date or '日期未知'}）"
            if snapshot.selected_version is not None and (version_warning or snapshot.result_version is None)
            else "前往來源核驗區"
        )
        condition_note = (
            "條件曾變更；下方仍是上次查詢結果，請核對後再查詢。"
            if snapshot.conditions_changed is True
            else "條件變更狀態未知；請核對後再查詢。"
            if snapshot.conditions_changed is None and snapshot.result_version is not None
            else ""
        )
        self.workflow_condition_status.setText(
            "\n".join(part for part in (snapshot.conditions_summary, condition_note) if part)
        )
        operation_label = {
            "running": "正在處理；",
            "failed": "本次操作失敗；",
            "cancelled": "本次操作已取消；",
        }.get(snapshot.query_state, "")
        if operation_label:
            operation_label += (
                "下方保留原結果。" if snapshot.result_version is not None
                else "目前沒有新結果。"
            )
        self.workflow_results_status.setText(
            "\n".join(part for part in (operation_label, snapshot.results_summary) if part)
        )
        busy = snapshot.source_state == "loading" or snapshot.query_state == "running"
        ready = self._source_query_ready(source)
        self.workflow_condition_button.setEnabled(
            not busy and (ready or snapshot.workflow_mode == "configure_then_verify_query")
        )
        self.workflow_results_button.setEnabled(
            not busy and (ready or snapshot.selected_version is not None)
        )
        if not ready:
            self.workflow_results_button.setText("前往核驗所選版本")
        elif snapshot.conditions_changed is False and snapshot.query_state == "complete":
            self.workflow_results_button.setText("查看目前結果")
        else:
            version = snapshot.result_version
            self.workflow_results_button.setText(
                f"用目前結果版本重新查詢（{version.decision_date or '日期未知'}）"
                if version is not None else "重新查詢目前來源"
            )

    _BOOKMARK_BUTTON_SOURCES = {
        ("ui_qt.views.daily_market_technical_universe_v4_view", "DailyMarketTechnicalUniverseV4View"): "bookmark_button",
        ("ui_qt.views.daily_market_technical_universe_price_view_v1", "DailyMarketTechnicalUniversePriceV1View"): "bookmark_button",
        ("ui_qt.views.daily_market_technical_official_disposition_view", "DailyMarketTechnicalOfficialDispositionView"): "bookmark_button",
        ("ui_qt.views.daily_market_technical_official_disposition_ma_view", "DailyMarketTechnicalOfficialDispositionMaView"): "bookmark_button",
        ("ui_qt.views.daily_market_technical_official_disposition_revenue_view", "DailyMarketTechnicalOfficialDispositionRevenueView"): "bookmark_button",
        ("ui_qt.views.daily_market_technical_official_disposition_composite_view", "DailyMarketTechnicalOfficialDispositionCompositeView"): "bookmark_button",
        ("ui_qt.views.daily_market_technical_official_disposition_composite_view_v2", "DailyMarketTechnicalOfficialDispositionCompositeViewV2"): "bookmark_button",
    }

    def _bookmark_button_for(self, source: _Source | None) -> QPushButton | None:
        if source is None or source.ml:
            return None
        qualified = (type(source.widget).__module__, type(source.widget).__name__)
        attribute = self._BOOKMARK_BUTTON_SOURCES.get(qualified)
        button = getattr(source.widget, attribute, None) if attribute else None
        return button if isinstance(button, QPushButton) else None

    def _refresh_save_filter_action(self) -> QPushButton | None:
        source = self._source_by_key.get(self._active_key or "")
        native_button = self._bookmark_button_for(source)
        if native_button is None:
            self.save_filter_button.setEnabled(False)
            self.save_filter_button.hide()
            self._set_save_filter_status(
                "此來源未提供收藏",
                "此來源尚未提供已接通的原生收藏流程；無法由共用選股頁保存。",
                "info",
            )
            return None
        enabled = native_button.isEnabled()
        self.save_filter_button.setEnabled(enabled)
        native_hint = native_button.toolTip().strip()
        if enabled:
            self.save_filter_button.setText("儲存篩選條件")
            detail = native_button.text().strip() or "來源頁收藏"
            self.save_filter_button.setToolTip(
                f"沿用目前來源的「{detail}」流程；不另建或改寫收藏內容。"
            )
            self.save_filter_status_label.hide()
            self.save_filter_button.show()
        else:
            self.save_filter_button.hide()
            self._set_save_filter_status(
                "目前無法收藏",
                native_hint or "來源頁尚未滿足收藏條件；請核對來源狀態與查詢結果。",
                "warning",
            )
        return native_button

    def _set_save_filter_status(self, text: str, tooltip: str, tone: str) -> None:
        label = self.save_filter_status_label
        label.setText(text)
        label.setToolTip(tooltip)
        if label.property("statusTone") != tone:
            label.setProperty("statusTone", tone)
            label.style().unpolish(label)
            label.style().polish(label)
        label.show()

    @staticmethod
    def _set_usage_note(label: QLabel, level: str) -> None:
        colors = {
            "info": (MIDNIGHT_ANALYST.status_info, "#0b1c27"),
            "warning": (MIDNIGHT_ANALYST.status_warning, "#221a10"),
            "success": (MIDNIGHT_ANALYST.status_success, "#0b2624"),
            "error": (MIDNIGHT_ANALYST.status_error, "#27162d"),
        }
        color, background = colors.get(level, colors["info"])
        label.setProperty("statusLevel", level)
        label.setStyleSheet(
            f"color: {color}; background: {background}; "
            f"border-left: 3px solid {color}; border-radius: 4px; "
            "padding: 4px 7px; font-size: 11px;"
        )

    def save_current_filter(self) -> bool:
        """只點擊目前精確來源已接通的收藏按鈕，沿用原有保存管線。"""
        native_button = self._refresh_save_filter_action()
        if native_button is None or not native_button.isEnabled():
            return False
        native_button.click()
        return True

    def apply_condition_recipe(self, key: str) -> bool:
        """定位既有已核驗技術來源，套用明選條件並啟動查詢。"""
        if key not in self._CONDITION_RECIPE_LABELS:
            return False
        matches = [
            source for source in self._sources
            if (type(source.widget).__module__, type(source.widget).__name__)
            == self._CONDITION_RECIPE_SOURCE
            and source.ml == self._ml_mode
            and not source.ml
        ]
        if len(matches) != 1 or not self.select_source(matches[0].key):
            return False
        apply_recipe = getattr(matches[0].widget, "apply_condition_recipe_and_query", None)
        if not callable(apply_recipe) or not apply_recipe(key):
            self.disabled_note.setText(
                "請先在每日技術規則研究頁嚴格核驗並載入保存來源，並等待背景工作完成。"
                "捷徑只替換規則條件；其他條件與來源保留。"
            )
            self._set_usage_note(self.disabled_note, "warning")
            return False
        self.disabled_note.setText(
            f"已套用條件：{self._CONDITION_RECIPE_LABELS[key]}。"
            "其他技術規則已清除、組合設為 AND；非規則條件與保存來源保留。"
            "已開始查詢；完成後查看下方結果表。"
            "此條件不代表資料資格或投資建議。"
        )
        self._set_usage_note(self.disabled_note, "warning")
        self._condition_recipe_pending_widget = matches[0].widget
        if hasattr(self, "header_more_button"):
            self.header_more_button.setChecked(True)
        source_status = getattr(matches[0].widget, "status", None)
        status_reader = getattr(source_status, "text", None)
        self._condition_recipe_pending_status_text = (
            status_reader() if callable(status_reader) else None
        )
        return True

    def _sync_condition_recipe_status(self) -> None:
        widget = self._condition_recipe_pending_widget
        if widget is None:
            return
        dirty = getattr(widget, "_condition_recipe_dirty", None)
        if dirty is False:
            self.disabled_note.setText(
                "全域查詢完成；下方結果表與母體漏斗已更新。"
            )
            self._set_usage_note(self.disabled_note, "success")
            self._condition_recipe_pending_widget = None
            self._condition_recipe_pending_status_text = None
            return
        state = self._source_operation_state(widget)
        source_status = getattr(widget, "status", None)
        status_reader = getattr(source_status, "text", None)
        status_text = status_reader() if callable(status_reader) else None
        status_changed = (
            isinstance(status_text, str)
            and isinstance(self._condition_recipe_pending_status_text, str)
            and status_text != self._condition_recipe_pending_status_text
        )
        if state == "busy":
            self.disabled_note.setText(
                "全域查詢進行中；完成後查看下方更新的結果表與母體漏斗。"
            )
            self._set_usage_note(self.disabled_note, "info")
        elif state == "failed" or status_changed:
            self.disabled_note.setText(
                "全域查詢失敗或取消；目前條件已套用，但舊結果仍保留。"
                "請核對來源頁狀態訊息後重試查詢。"
            )
            self._set_usage_note(self.disabled_note, "error")

    def select_recipe(self, key: str) -> bool:
        """以來源的精確類別定位來源捷徑，不使用顯示名稱猜測路由。"""
        if key not in self._RECIPE_CLASSES:
            return False
        module, class_name = self._RECIPE_CLASSES[key]
        matches = [
            source for source in self._sources
            if type(source.widget).__module__ == module
            and type(source.widget).__name__ == class_name
            and source.ml == self._ml_mode
        ]
        if len(matches) != 1 or not self.select_source(matches[0].key):
            return False
        self.source_choices_toggle.setChecked(False)
        return True

    def _disable_combo_item(self, index: int, tooltip: str) -> None:
        model = self.combo.model()
        if isinstance(model, QStandardItemModel):
            item = model.item(index)
            if item is not None:
                item.setEnabled(False)
                item.setToolTip(tooltip)

    def select_source(self, key_or_index: str | int) -> bool:
        source: _Source | None = None
        if type(key_or_index) is int:
            if 0 <= key_or_index < self.combo.count():
                key = self.combo.itemData(key_or_index)
                source = self._source_by_key.get(key)
        elif isinstance(key_or_index, str):
            source = self._source_by_key.get(key_or_index)
            if source is not None and source.ml != self._ml_mode:
                return False
        if source is None:
            return False
        show_source_page = self._active_key != source.key or self.result_pages.currentWidget() is not self.scroll
        if show_source_page:
            self._lens_selected_key = "current"
            self._close_native_detail()
        self._show_source(source, update_outer=True)
        if show_source_page:
            self.result_pages.setCurrentWidget(self.scroll)
            self._sync_daily_navigation()
        with QSignalBlocker(self.combo):
            self.combo.setCurrentIndex(self.combo.findData(source.key))
        return True

    def select_widget(self, widget: QWidget) -> bool:
        """以既有頁面實體定位來源；不執行查詢或重建來源身份。"""
        source = next((item for item in self._sources if item.widget is widget), None)
        if source is None:
            return False
        if source.ml != self._ml_mode:
            self.set_ml_mode(source.ml)
        return self.select_source(source.key)

    def set_ml_mode(self, enabled: bool) -> bool:
        self._ml_mode = bool(enabled)
        self._explicit_mode_transition = True
        try:
            self.sync_sources()
        finally:
            self._explicit_mode_transition = False
        if not self._ml_mode:
            return True
        return any(source.ml for source in self._sources)

    def _sync_ml_chrome(self) -> None:
        if self._ml_chrome_active != self._ml_mode:
            self._ml_chrome_active = self._ml_mode
            has_page_header = getattr(self, "page_header", None) is not None
            recommendation_title = getattr(self.recommendation_view, "workspace_title_bar", None)
            if recommendation_title is not None:
                recommendation_title.setVisible(False if has_page_header else (not self._ml_mode))
            if has_page_header:
                self.page_header.setVisible(not self._ml_mode)
            if hasattr(self, "_screener_summary_strip"):
                self._screener_summary_strip.setVisible(not self._ml_mode)
            for widget in (self.context_header, self.lens_rail):
                if widget is not None:
                    widget.setVisible(not self._ml_mode)
            if self._ml_mode:
                self._close_native_detail()
                if self.drawer is not None:
                    self.drawer.close_panel()
                self._screener_pane_before_ml = self.result_pages.currentWidget()
        if self._ml_mode:
            has_source = any(source.ml for source in self._sources)
            placeholder = getattr(self, "_ml_placeholder_panel", None)
            self.result_pages.setCurrentWidget(self.scroll if has_source or placeholder is None else placeholder)
        elif self._screener_pane_before_ml is not None:
            self.result_pages.setCurrentWidget(self._screener_pane_before_ml)
            self._screener_pane_before_ml = None
        self._sync_daily_navigation()

    def _on_combo_changed(self, index: int) -> None:
        if index < 0:
            return
        key = self.combo.itemData(index)
        source = self._source_by_key.get(key)
        if source is not None:
            self.select_source(source.key)

    def _on_outer_changed(self, index: int) -> None:
        if self._changing_source:
            return
        current = self.tabs.currentWidget()
        inner = getattr(current, "research_sections", None)
        widget = inner.currentWidget() if inner is not None else current
        source = next((item for item in self._sources if item.widget is widget), None)
        if source is None:
            if current is not None:
                self._ml_mode = self._is_ml_widget(current, self.tabs.tabText(index))
            self.sync_sources()
            return
        if source.ml != self._ml_mode:
            self._ml_mode = source.ml
            self.sync_sources()
            return
        self.select_source(source.key)

    def _on_inner_changed(self, _index: int, changed_tabs: object) -> None:
        if self._changing_source:
            return
        outer = self.tabs.currentWidget()
        inner = getattr(outer, "research_sections", None)
        if inner is not changed_tabs:
            return
        widget = inner.currentWidget() if inner is not None else None
        source = next(
            (item for item in self._sources if item.outer_widget is outer and item.widget is widget),
            None,
        )
        if source is None:
            return
        if source.ml != self._ml_mode:
            self._ml_mode = source.ml
            self.sync_sources()
            return
        self.select_source(source.key)

    def _show_source(self, source: _Source, *, update_outer: bool) -> None:
        previous = self._source_by_key.get(self._active_key or "")
        if previous is not None and previous.widget is not source.widget:
            disable = getattr(previous.widget, "screener_set_quality_required", None)
            if callable(disable):
                disable(False)
        enable = getattr(source.widget, "screener_set_quality_required", None)
        if callable(enable):
            enable(True)
            ready = getattr(source.widget, "screener_quality_ready", None)
            if (self._native_detail_source is source.widget and callable(ready) and not ready()):
                self._close_native_detail()
        if (self.drawer is not None and self.drawer.active_page == "conditions"
                and source.widget is not self._drawer_condition_source):
            self.drawer.close_panel()
        if self._native_detail_source is not None and self._native_detail_source is not source.widget:
            self._close_native_detail()
        self._active_key = source.key
        is_saved = source.outer_widget is getattr(self.recommendation_view, "result_panel", None)
        if not source.ml and not is_saved:
            self._last_custom_key = source.key
        if self.daily_list is not None:
            self._sync_inline_sources(source)
        self._adapt_source_preparation(source.widget)
        self._changing_source = True
        try:
            if update_outer and self.tabs.currentWidget() is not source.outer_widget:
                self.tabs.setCurrentWidget(source.outer_widget)
            if source.inner_tabs is not None and source.inner_tabs.currentWidget() is not source.widget:
                source.inner_tabs.setCurrentWidget(source.widget)
        finally:
            self._changing_source = False
        if not self.source_choices_toggle.isChecked():
            self._set_source_choices_expanded(False)
        self._refresh_quick_routes()
        self._refresh_source_usage(source)
        self._last_key_by_mode[source.ml] = source.key
        config_scroll = getattr(self.recommendation_view, "config_scroll", None)
        if self.daily_list is None and config_scroll is not None:
            if is_saved and not self._daily_list_active():
                config_scroll.show()
                if self._previous_splitter_sizes is not None:
                    self.splitter.setSizes(self._previous_splitter_sizes)
                else:
                    self.splitter.setSizes([420, max(600, self.splitter.width() - 420)])
            else:
                if config_scroll.isVisible():
                    self._previous_splitter_sizes = self.splitter.sizes()
                config_scroll.hide()
        self.combo.setToolTip(
            "切換已掛載研究資料來源；選擇本身不會載入保存版本、核驗來源或執行查詢。"
        )
        self._set_outer_scroll_policy(source)
        self._sync_daily_navigation()
        if not source.ml:
            self.refresh_funnel()
            self.refresh_workflow()

    def _refresh_source_usage(self, source: _Source) -> None:
        qualified = (type(source.widget).__module__, type(source.widget).__name__)
        guidance = {
            (
                "ui_qt.views.daily_market_technical_universe_v4_view",
                "DailyMarketTechnicalUniverseV4View",
            ): "查已保存的每日技術規則；先核驗來源，再設定規則狀態與排序。",
            (
                "ui_qt.views.daily_market_technical_official_disposition_revenue_view",
                "DailyMarketTechnicalOfficialDispositionRevenueView",
            ): "用已保存的官方限制、技術和月營收資料篩選；各資料仍按自己的資料日判讀。",
            (
                "ui_qt.views.daily_market_technical_official_disposition_composite_view_v2",
                "DailyMarketTechnicalOfficialDispositionCompositeViewV2",
            ): "用已保存的官方限制、技術和價格條件篩選；不代表全市場推薦。",
            (
                "ui_qt.views.daily_market_technical_universe_price_view_v1",
                "DailyMarketTechnicalUniversePriceV1View",
            ): "在已核驗的價格母體上套用價量條件；結果日期沿用原保存來源。",
        }
        self.source_usage_label.setText(
            guidance.get(
                qualified,
                f"目前來源：{source.label}。先核對來源與資料日期，再設定條件。",
            )
        )

    @staticmethod
    def _compact_disclosure(panel: CollapsibleSectionPanel) -> None:
        """工具設定用緊湊展開列，把可視高度留給研究結果。"""
        panel.layout.setContentsMargins(6, 2, 6, 2)
        panel.layout.setSpacing(2)
        panel.title_label.setStyleSheet(
            f"color: {MIDNIGHT_ANALYST.text_secondary}; font-size: 12px; "
            "font-weight: 700; padding: 0; border: none; background: transparent;"
        )
        panel.toggle_button.setStyleSheet("min-height: 0px; padding: 2px 6px;")
        panel.toggle_button.setFixedHeight(28)

    @staticmethod
    def _adapt_source_preparation(widget: QWidget) -> None:
        """收合明示標記的既有來源控制；不重接訊號或自動核驗來源。"""
        if widget.property("v2_source_preparation_adapted"):
            return
        group = widget.findChild(QGroupBox, "screenerSourcePreparation")
        if group is None:
            return
        # 兩種官方來源原本把狀態文字固定在巢狀捲動區之外；嵌入工作區時
        # 會和兩層邊距一起壓縮名單。移入原來源的可捲動內容，仍保留原文字。
        source_type = (type(widget).__module__, type(widget).__name__)
        if source_type in {
            UnifiedScreenerWorkspace._RECIPE_CLASSES["official_technical_revenue"],
            UnifiedScreenerWorkspace._RECIPE_CLASSES["official_technical_price"],
        }:
            page_scroll = getattr(widget, "page_scroll", None)
            status_label = getattr(widget, "status_label", None)
            outer_layout = UnifiedScreenerWorkspace._widget_layout(widget)
            content = page_scroll.widget() if isinstance(page_scroll, QScrollArea) else None
            content_layout = UnifiedScreenerWorkspace._widget_layout(content)
            if (isinstance(outer_layout, QBoxLayout) and isinstance(content_layout, QBoxLayout)
                    and isinstance(status_label, QLabel) and outer_layout.indexOf(status_label) >= 0):
                outer_layout.removeWidget(status_label)
                if content is not None:
                    status_label.setParent(content)
                content_layout.insertWidget(0, status_label)
                outer_layout.setContentsMargins(0, 0, 0, 0)
        owner = group.parentWidget()
        layout = UnifiedScreenerWorkspace._widget_layout(owner)
        if not isinstance(layout, QBoxLayout):
            return
        index = layout.indexOf(group)
        if index < 0:
            return
        panel = CollapsibleSectionPanel("研究來源與資料準備", collapsed=True, parent=owner)
        UnifiedScreenerWorkspace._compact_disclosure(panel)
        panel.setObjectName("screenerSourcePreparationDisclosure")
        layout.removeWidget(group)
        layout.insertWidget(index, panel)
        group.setParent(panel.content_widget)
        panel.content_layout.addWidget(group)
        for name in ("source_pins", "verified_pins"):
            pins = getattr(widget, name, None)
            if isinstance(pins, QWidget) and pins.parentWidget() is owner:
                layout.removeWidget(pins)
                pins.setParent(panel.content_widget)
                panel.content_layout.addWidget(pins)
        filters = widget.findChild(QGroupBox, "screenerAdvancedConditions")
        filter_owner = filters.parentWidget() if filters is not None else None
        filter_layout = UnifiedScreenerWorkspace._widget_layout(filter_owner)
        if filters is not None and isinstance(filter_layout, QBoxLayout):
            filter_index = filter_layout.indexOf(filters)
            if filter_index >= 0:
                advanced = CollapsibleSectionPanel("進階條件與排序", collapsed=True, parent=filter_owner)
                UnifiedScreenerWorkspace._compact_disclosure(advanced)
                advanced.setObjectName("screenerAdvancedConditionsDisclosure")
                filter_layout.removeWidget(filters)
                filter_layout.insertWidget(filter_index, advanced)
                filters.setParent(advanced.content_widget)
                advanced.content_layout.addWidget(filters)
                apply_button = getattr(widget, "apply_button", None)
                if isinstance(apply_button, QPushButton) and apply_button.parentWidget() is filters:
                    original_layout = UnifiedScreenerWorkspace._widget_layout(filters)
                    if original_layout is not None:
                        original_layout.removeWidget(apply_button)
                    if filter_owner is not None:
                        apply_button.setParent(filter_owner)
                    filter_layout.insertWidget(filter_index + 1, apply_button)
        toggle = getattr(widget, "query_controls_toggle", None)
        if isinstance(toggle, QAbstractButton):
            toggle.setChecked(False)
        widget.setProperty("v2_source_preparation_adapted", True)

    def _set_outer_scroll_policy(self, source: _Source) -> None:
        widget = source.widget
        # 收合的來源追溯面板也可能含 QScrollArea；只有目前頁面實際可見的
        # 內層捲動區才能取代外層捲動，否則保存結果的下半部會被裁掉。
        nested = isinstance(widget, QScrollArea) or any(
            area.isVisibleTo(widget) for area in widget.findChildren(QScrollArea)
        )
        self.scroll.setVerticalScrollBarPolicy(
            Qt.ScrollBarPolicy.ScrollBarAlwaysOff
            if nested
            else Qt.ScrollBarPolicy.ScrollBarAsNeeded
        )
        # 隱藏外層垂直捲軸時，讓 tab 頁縮到可視區，交由頁內 QScrollArea 捲動。
        tab_policy = self.tabs.sizePolicy()
        tab_policy.setVerticalPolicy(
            QSizePolicy.Policy.Ignored if nested else QSizePolicy.Policy.Preferred
        )
        self.tabs.setSizePolicy(tab_policy)

    def _connect_source_operation_status(self, widget: QWidget) -> None:
        if id(widget) in self._connected_operation_signals:
            return
        signal = getattr(widget, "operationSettled", None)
        connect = getattr(signal, "connect", None)
        if callable(connect):
            connect(
                lambda kind, success, owner=widget: self._on_source_operation_settled(
                    owner, kind, success
                )
            )
            self._connected_operation_signals.add(id(widget))

    def _connect_source_preview(self, widget: QWidget) -> None:
        """預覽只接至來源原有的唯讀選股讀取，不接原有個股導覽訊號。"""
        if widget in self._connected_preview_sources:
            return
        lens_signal = getattr(widget, "lensCacheSettled", None)
        if lens_signal is not None and callable(getattr(lens_signal, "connect", None)):
            lens_signal.connect(lambda success, message, owner=widget:
                                self._on_lens_cache_settled(owner, success, message))
        latest_signal = getattr(widget, "latestSnapshotSettled", None)
        if self.daily_list is not None and callable(getattr(latest_signal, "connect", None)):
            latest_signal.connect(lambda success, message, owner=widget:
                                  self._on_latest_technical_snapshot(owner, success, message))
        qualified = (type(widget).__module__, type(widget).__name__)
        if qualified not in (self._CONDITION_RECIPE_SOURCE, self._RECIPE_CLASSES["price_universe"]):
            return
        table = getattr(widget, "table", None)
        signal = getattr(widget, "stockPreviewReady", None)
        request = getattr(widget, "open_selected_preview", None)
        if not isinstance(table, QTableView) or not callable(request) or not callable(getattr(signal, "connect", None)):
            return
        table.clicked.connect(lambda _index, owner=widget: self._request_native_preview(owner))
        signal.connect(lambda *values, owner=widget: self._show_native_preview(owner, values))
        model = table.model()
        if model is not None:
            model.modelReset.connect(lambda owner=widget: self._on_native_result_reset(owner))
        self._connected_preview_sources.add(widget)

    def _request_native_preview(self, widget: QWidget) -> None:
        source = self._source_by_key.get(self._active_key or "")
        if (source is None or source.widget is not widget or not self.host.isVisible()
                or self.result_pages.currentWidget() is not self.scroll):
            return
        worker = getattr(widget, "_worker", None)
        if worker is not None and getattr(widget, "_worker_kind", "") != "stock_preview":
            return
        pending = getattr(widget, "_pending", None)
        if pending is not None and getattr(pending, "kind", "") != "stock_preview":
            return
        if self._native_detail_source is widget:
            self._set_native_detail_notice("新選取的詳情尚未顯示；下方仍是上一檔，讀取狀態請見來源。")
        request = getattr(widget, "open_selected_preview", None)
        if callable(request):
            request()

    def _show_native_preview(self, widget: QWidget, values: tuple[object, ...]) -> None:
        source = self._source_by_key.get(self._active_key or "")
        if (source is None or source.widget is not widget or not self.host.isVisible()
                or self.result_pages.currentWidget() is not self.scroll):
            return
        qualified = (type(widget).__module__, type(widget).__name__)
        detail: QWidget
        origin: object
        detail_stock_code: str | None = None
        if qualified == self._CONDITION_RECIPE_SOURCE and len(values) == 1:
            from app_module.daily_market_technical_universe_v4_stock import DailyMarketTechnicalUniverseV4Stock
            from ui_qt.views.daily_market_technical_stock_v4_view import DailyMarketTechnicalStockV4View
            value = values[0]
            if not isinstance(value, tuple) or len(value) != 3:
                return
            query, row, stock = value
            if (not isinstance(stock, DailyMarketTechnicalUniverseV4Stock)
                    or getattr(widget, "current_query", None) != query
                    or stock.origin_query != query
                    or getattr(row, "snapshot_identity_sha256", None) != stock.snapshot.snapshot_identity_sha256):
                return
            panel = DailyMarketTechnicalStockV4View(self.native_detail_host)
            panel.show_stock(stock)
            read_quality = getattr(widget, "screener_stock_quality_evidence", None)
            quality_evidence = read_quality(getattr(row, "stock_code", "")) if callable(read_quality) else None
            if not isinstance(quality_evidence, str) or not quality_evidence:
                panel.deleteLater()
                return
            panel.evidence.setPlainText(panel.evidence.toPlainText() + "\n\n" + quality_evidence)
            detail_stock_code = str(getattr(row, "stock_code"))
            panel.returnRequested.connect(lambda original: self._return_native_detail(widget, original))
            detail, origin = panel, query
        elif qualified == self._RECIPE_CLASSES["price_universe"] and len(values) == 2:
            from app_module.daily_market_technical_universe_price_comparison_v1 import DailyMarketTechnicalUniversePriceSelectionV1
            from app_module.daily_market_technical_universe_price_query_v1 import DailyMarketTechnicalUniversePriceStockV1
            from ui_qt.views.daily_market_technical_price_stock_v1_view import DailyMarketTechnicalPriceStockV1View
            stock, selection = values
            if (not isinstance(stock, DailyMarketTechnicalUniversePriceStockV1)
                    or not isinstance(selection, DailyMarketTechnicalUniversePriceSelectionV1)
                    or getattr(widget, "current_query", None) != selection.query
                    or getattr(getattr(widget, "current_page", None), "page_identity_sha256", None) != selection.page_identity_sha256):
                return
            price_panel = DailyMarketTechnicalPriceStockV1View(self.native_detail_host)
            try:
                price_panel.show_stock(stock, selection)
            except (TypeError, ValueError):
                price_panel.deleteLater()
                return
            price_panel.returnRequested.connect(lambda selected: self._return_native_detail(widget, selected))
            price_panel.latestResearchRequested.connect(lambda: getattr(widget, "stockSelected").emit(stock, selection))
            detail, origin = price_panel, selection
        else:
            return
        self._close_native_detail()
        self.native_detail_layout.addWidget(detail)
        self._native_detail_source = widget
        self._native_detail_query = origin
        self._native_detail_page = getattr(widget, "current_page", None)
        self._native_detail_stock_code = detail_stock_code
        self.native_results.setCurrentIndex(1)

    def _set_native_detail_notice(self, text: str) -> None:
        if self._native_detail_notice is None:
            self._native_detail_notice = QLabel(self.native_detail_host)
            self._native_detail_notice.setWordWrap(True)
            self.native_detail_layout.insertWidget(0, self._native_detail_notice)
        self._native_detail_notice.setText(text)
        self._native_detail_notice.show()

    def _on_native_result_reset(self, widget: QWidget) -> None:
        if widget is not self._native_detail_source:
            return
        if self._native_detail_stock_code is not None:
            read_quality = getattr(widget, "screener_stock_quality_evidence", None)
            if not callable(read_quality) or not read_quality(self._native_detail_stock_code):
                self._close_native_detail()
                return
        query = getattr(self._native_detail_query, "query", self._native_detail_query)
        if (getattr(widget, "current_query", None) != query
                or getattr(widget, "current_page", None) is not self._native_detail_page):
            self._set_native_detail_notice("來源結果已變更；下方為先前個股，請返回目前名單重新選取。")

    def _return_native_detail(self, widget: QWidget, origin: object) -> None:
        if widget is not self._native_detail_source or origin != self._native_detail_query:
            return
        source = self._source_by_key.get(self._active_key or "")
        current = getattr(widget, "current_query", None)
        query = getattr(origin, "query", origin)
        if (source is None or source.widget is not widget or current != query
                or getattr(widget, "current_page", None) is not self._native_detail_page):
            status = getattr(widget, "status", None)
            if isinstance(status, QLabel):
                status.setText("原來源或結果頁已改變；請在目前名單重新選取。")
        self._close_native_detail()
        table = getattr(widget, "table", None)
        if isinstance(table, QTableView):
            table.setFocus(Qt.FocusReason.OtherFocusReason)

    def _close_native_detail(self) -> None:
        self.native_results.setCurrentIndex(0)
        while self.native_detail_layout.count():
            item = self.native_detail_layout.takeAt(0)
            child = item.widget() if item is not None else None
            del item
            if child is not None:
                child.hide()
                child.setParent(None)
                child.deleteLater()
        self._native_detail_source = None
        self._native_detail_query = None
        self._native_detail_page = None
        self._native_detail_stock_code = None
        self._native_detail_notice = None

    def _on_source_operation_settled(
        self, widget: QWidget, _kind: object, success: object
    ) -> None:
        if type(success) is bool:
            if success:
                self._invalidated_source_widgets.discard(id(widget))
            else:
                self._invalidated_source_widgets.add(id(widget))
        if any(
            source.widget is widget and source.key == self._active_key
            for source in self._sources
        ):
            self.refresh_funnel()
            self.refresh_workflow()

    def _source_operation_state(self, widget: QWidget) -> str:
        if id(widget) in self._invalidated_source_widgets:
            return "failed"
        for name in ("busy", "_v2_busy"):
            value = getattr(widget, name, None)
            if type(value) is bool and value:
                return "busy"
        for name in ("active_worker", "_busy_worker", "_worker"):
            if getattr(widget, name, None) is not None:
                return "busy"
        for name in ("status", "status_label"):
            label = getattr(widget, name, None)
            text_reader = getattr(label, "text", None)
            text = text_reader() if callable(text_reader) else ""
            normalized = text.casefold() if isinstance(text, str) else ""
            failure_tokens = (
                "失敗", "錯誤", "取消", "failed", "error", "cancelled", "canceled"
            )
            if any(token in normalized for token in failure_tokens):
                return "failed"
        return "ready"

    def _render_funnel_distributions(
        self,
        metrics: tuple[FunnelMetric, ...],
        *,
        identity: tuple[object, ...],
        state: str = "ready",
    ) -> None:
        raw_signature = tuple(
            (
                metric.domain,
                metric.denominator,
                metric.match,
                metric.no_match,
                metric.unknown,
                metric.not_evaluated,
                metric.not_applicable,
            )
            for metric in metrics
        )
        full_signature = (identity, state, raw_signature)
        if self._distribution_signature != full_signature:
            while self._distribution_layout.count():
                item = self._distribution_layout.takeAt(0)
                widget = item.widget() if item is not None else None
                del item
                if widget is not None:
                    widget.hide()
                    widget.setParent(None)
                    widget.deleteLater()
            self._distribution_rows.clear()

            complete = [
                (metric, counts)
                for metric in metrics
                if (counts := _complete_funnel_distribution(metric)) is not None
            ]
            nonzero = [
                (metric, counts)
                for metric, counts in complete
                if metric.denominator is not None and metric.denominator > 0
            ]
            for metric, counts in nonzero[:_FUNNEL_DISTRIBUTION_LIMIT]:
                row = QWidget(self.funnel_distribution_rows)
                row.setObjectName("unifiedScreenerDistributionRow")
                row.setMaximumHeight(18)
                row_layout = QHBoxLayout(row)
                row_layout.setContentsMargins(0, 0, 0, 0)
                row_layout.setSpacing(6)
                label = QLabel(metric.domain, row)
                label.setObjectName("unifiedScreenerDistributionDomain")
                label.setMinimumWidth(112)
                label.setMaximumWidth(170)
                label.setToolTip(metric.domain)
                bar = _FunnelDistributionBar(metric, counts, row)
                bar.setObjectName("unifiedScreenerDistributionBar")
                row_layout.addWidget(label)
                row_layout.addWidget(bar, 1)
                self._distribution_layout.addWidget(row)
                self._distribution_rows[metric.domain] = row

            self._distribution_signature = full_signature

        complete = [
            metric
            for metric in metrics
            if _complete_funnel_distribution(metric) is not None
        ]
        nonzero_count = sum(
            1 for metric in complete
            if metric.denominator is not None and metric.denominator > 0
        )
        zero_count = len(complete) - nonzero_count
        shown_count = min(nonzero_count, _FUNNEL_DISTRIBUTION_LIMIT)
        self.funnel_distribution_rows.setVisible(shown_count > 0)
        self.funnel_distribution_legend.setVisible(shown_count > 0)

        if state == "busy":
            notice = "來源操作進行中；暫清上一輪圖條，原結果表保留。"
        elif state == "failed":
            notice = "來源操作失敗或取消；已清除圖條，原結果與明細保留。"
        elif shown_count == 0 and zero_count:
            notice = (
                f"{zero_count} 項完整計數的分母為 0；原明細保留其 0 計數，不繪比例條。"
            )
        elif shown_count == 0:
            notice = "沒有完整且分母一致的五態計數可繪；缺值維持未提供，原明細保留。"
        else:
            notice = (
                "各條依自己的分母呈現，條件間可能重疊；不代表逐步淘汰、跨條件排名或資格。"
            )
            if zero_count:
                notice += f" 分母為 0 的 {zero_count} 項保留原始 0 計數，不繪比例條。"
            if nonzero_count > shown_count:
                notice += (
                    f" 圖條顯示 {shown_count}／{nonzero_count} 項；另有 "
                    f"{nonzero_count - shown_count} 項圖條省略，精確計數仍見下方明細。"
                )
            notice += " 五態計數或分母不完整／不一致者不繪條，數值仍按原文呈現。"
        self.funnel_distribution_notice.setText(notice)

    def refresh_funnel(self) -> None:
        self._refresh_save_filter_action()
        self._sync_condition_recipe_status()
        source = self._source_by_key.get(self._active_key or "")
        if source is None:
            self._set_inline_funnel_bar(None, None)
            self.research_scope.setText(
                "研究用｜查詢截至：未提供｜來源識別：未提供｜查詢識別：未提供"
            )
            self.funnel.setText("母體漏斗：未提供")
            self.funnel_detail_text.setText("")
            self._render_funnel_distributions(
                (), identity=(None,), state="unavailable"
            )
            self.banner.setText(
                "研究用｜查詢截至：未提供｜來源識別：未提供｜查詢識別：未提供｜格式：未提供"
            )
            self.research_scope.setToolTip(self.banner.text())
            return
        view = source.widget
        projection = project_result_funnel(view)
        source_identity = projection.source_identity or "未提供"
        query_identity = projection.query_identity or "未提供"
        self.banner.setText(
            "研究用｜查詢截至：{}（逐筆資料日依原表）｜來源識別：{}｜查詢識別：{}｜格式：{}".format(
                projection.data_date or "未提供",
                projection.source_identity or "未提供",
                projection.query_identity or "未提供",
                projection.schema or "未提供",
            )
        )
        self.research_scope.setText(
            f"研究用｜查詢截至：{projection.data_date or '未提供'}｜"
            f"來源識別：{source_identity[:12]}｜查詢識別：{query_identity[:12]}"
        )
        self.research_scope.setToolTip(self.banner.text())
        identity = (
            source.key,
            projection.schema,
            projection.data_date,
            projection.source_identity,
            projection.query_identity,
        )
        operation_state = self._source_operation_state(view)
        if operation_state in {"busy", "failed"}:
            self._set_inline_funnel_bar(None, None)
            self._render_funnel_distributions(
                (), identity=identity, state=operation_state
            )
            self.funnel.setText(
                "母體漏斗：來源操作進行中；上一輪圖條已清除，原結果表保留。"
                if operation_state == "busy"
                else "母體漏斗：來源操作失敗或取消；圖條已清除，原結果保留。"
            )
            return
        if not projection.available:
            self._set_inline_funnel_bar(None, None)
            unavailable = "母體漏斗：未提供（此來源尚無已核結果計數）"
            self.funnel.setText("母體漏斗：未提供")
            self.funnel_detail_text.setText(unavailable)
            self._render_funnel_distributions(
                projection.metrics, identity=identity, state="unavailable"
            )
            return
        lines = ["母體漏斗（目前查詢來源，不跨來源合併；各項可能重疊）："]
        population_pieces: list[str] = []
        for metric in projection.metrics:
            pieces = [f"{metric.domain} {self._format_count(metric.denominator)}"]
            if all(value is None for value in (
                metric.match, metric.no_match, metric.unknown,
                metric.not_evaluated, metric.not_applicable,
            )):
                population_pieces.extend(pieces)
                continue
            if metric.match is not None or metric.no_match is not None or metric.unknown is not None:
                pieces.append(
                    "符合／不符合／未知 "
                    f"{self._format_count(metric.match)}／"
                    f"{self._format_count(metric.no_match)}／"
                    f"{self._format_count(metric.unknown)}"
                )
                if metric.not_evaluated is not None or metric.not_applicable is not None:
                    pieces.append(
                        "未評估／不適用 "
                        f"{self._format_count(metric.not_evaluated)}／"
                        f"{self._format_count(metric.not_applicable)}"
                    )
            lines.append(" · ".join(pieces))
        if population_pieces:
            lines.insert(1, " · ".join(population_pieces))
        detail_text = "\n".join(lines)
        self.funnel_detail_text.setText(detail_text)
        self._render_funnel_distributions(
            projection.metrics, identity=identity, state="ready"
        )
        summary = ["母體漏斗"]
        for metric in projection.metrics:
            if metric.domain in {"來源母體", "來源已處理", "尚待處理", "來源排除"}:
                summary.append(f"{metric.domain} {self._format_count(metric.denominator)}")
            elif metric.match is not None or metric.no_match is not None or metric.unknown is not None:
                summary.append(
                    f"{metric.domain} 符合／不符合／未知 "
                    f"{self._format_count(metric.match)}／{self._format_count(metric.no_match)}／"
                    f"{self._format_count(metric.unknown)}"
                )
            if len(summary) >= 4:
                break
        summary.append("更多計數可展開")
        self.funnel.setText("｜".join(summary))
        first_bar_metric = next(
            (
                (metric, counts)
                for metric in projection.metrics
                if (counts := _complete_funnel_distribution(metric)) is not None
                and metric.denominator is not None
                and metric.denominator > 0
            ),
            None,
        )
        self._set_inline_funnel_bar(identity, first_bar_metric)

    def _set_inline_funnel_bar(self, identity, metric_and_counts) -> None:
        signature = (identity, metric_and_counts)
        if signature == getattr(self, "_inline_funnel_signature", None):
            return
        self._inline_funnel_signature = signature
        while self.inline_funnel_bar_slot.count():
            item = self.inline_funnel_bar_slot.takeAt(0)
            widget = item.widget() if item is not None else None
            del item
            if widget is not None:
                widget.hide()
                widget.setParent(None)
                widget.deleteLater()
        if metric_and_counts is not None:
            metric, counts = metric_and_counts
            bar = _FunnelDistributionBar(metric, counts, self.inline_funnel_host)
            bar.setFixedWidth(130)
            self.inline_funnel_bar_slot.addWidget(bar)

    @staticmethod
    def _format_count(value: int | None) -> str:
        return "未提供" if value is None else str(value)
