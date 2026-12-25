"""籌碼與產業／事件頁籤（flows）獨立呈現模組。

此模組由 ``stock_research_report_view`` 抽離，不得反向 import
``ui_qt.views.stock_research_report_view``。所有資料來源與事件表渲染皆透過
明確參數或回呼注入。
"""

from __future__ import annotations

from collections.abc import Callable, Sequence
from dataclasses import dataclass
from datetime import datetime

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QFrame,
    QGridLayout,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QScrollArea,
    QTabWidget,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from app_module.research_result_presentation import build_shareholding_tier_table
from app_module.stock_research_report_dtos import (
    StockEvidenceEventDTO,
    StockFlowObservationDTO,
    StockMetricDTO,
    StockResearchReportDTO,
)
from ui_qt.stock_research_visuals import (
    ResearchVisualGroup,
    flow_visuals,
    metric_visuals,
    shareholding_tier_visuals,
)
from ui_qt.theme import MIDNIGHT_ANALYST
from ui_qt.views.stock_research.formatters import (
    _daily_status_text,
    _decimal_text,
    _flow_facet_summary_metrics,
    _integer_text,
    _metric_tooltip_row,
    _ownership_metric_text,
    _quality_label,
    _summary_metric_payload,
)
from ui_qt.views.stock_research.tab_primitives import (
    add_presentation_table,
    add_table,
    missing_panel,
    wrapped_label,
)
from ui_qt.widgets.research_metric_chart import ResearchMetricChart
from ui_qt.widgets.stock_research_deep_visuals import FlowsDeepDashboardWidget
from ui_qt.widgets.stock_research_tab_cards import FlowsVisualDashboard


@dataclass
class FlowsTabRenderResult:
    """籌碼頁籤渲染後回傳給 View 保留的互動控制項參照。"""

    detail_tabs: QTabWidget
    flow_details_toggle: QToolButton
    ensure_details_populated: Callable[[], None]


def flow_dates(rows: Sequence[StockMetricDTO | StockFlowObservationDTO]) -> str:
    """最新資料日只配對當日的可得時間，不用其他日期或資料日補值。"""
    if not rows:
        return "無資料"
    pairs = [
        (
            row.data_date if isinstance(row, StockFlowObservationDTO) else row.data_as_of,
            row.available_at,
        )
        for row in rows
    ]
    latest = max((day for day, _ in pairs if day), default="")
    stamps = {stamp for day, stamp in pairs if day == latest}
    if not all(stamps):
        available = "未知" if len(stamps) == 1 else "部分未知"
    else:
        available = next(iter(stamps)) if len(stamps) == 1 else "多個時間，見明細"
    return f"資料日 {latest or '未知'}　可得 {available}"


def add_flow_facet(
    layout: QHBoxLayout,
    title: str,
    metrics: Sequence[StockMetricDTO],
    *,
    section: str,
    opener: Callable[[], None],
    value_override: str = "",
    date_override: str = "",
    state_override: str = "",
    tooltip_override: str = "",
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


def add_research_chart(layout: QVBoxLayout, group: ResearchVisualGroup) -> bool:
    try:
        chart_kind = getattr(group, "chart_kind", "bar")
        semantic = getattr(group, "semantic", "generic")
        orientation = {
            "column": "column",
            "paired_column": "paired_column",
        }.get(chart_kind, "bar")
        periods = (
            tuple(point.label for point in group.points)
            if chart_kind in {"column", "paired_column"}
            else None
        )
        chart = ResearchMetricChart(
            group.title,
            group.unit,
            group.points,
            group.note,
            orientation=orientation,
            directional=semantic == "directional",
            periods=periods,
            detail_note=getattr(group, "detail_note", ""),
        )
    except Exception:  # noqa: BLE001
        layout.addWidget(wrapped_label(f"{group.title}圖卡暫時無法顯示；下方原表仍可查閱。"))
        return False
    layout.addWidget(chart)
    return True


def add_research_visuals(
    layout: QVBoxLayout,
    groups: Sequence[ResearchVisualGroup],
    missing: str,
) -> tuple[ResearchVisualGroup, ...]:
    """圖卡先行；原表始終保留，不額外取得或改寫報告。"""
    if not groups:
        layout.addWidget(wrapped_label(missing))
        return ()
    visible_groups: list[ResearchVisualGroup] = []
    for group in groups[:4]:
        if add_research_chart(layout, group):
            visible_groups.append(group)
    if len(groups) > 4:
        extra = QWidget()
        extra_layout = QVBoxLayout(extra)
        for group in groups[4:]:
            add_research_chart(extra_layout, group)
        toggle = QToolButton()
        toggle.setText(f"其他原觀測圖卡（{len(groups) - 4} 組）")
        toggle.setCheckable(True)
        toggle.toggled.connect(extra.setVisible)
        extra.hide()
        layout.addWidget(toggle)
        layout.addWidget(extra)
    return tuple(visible_groups)


def render_metric_group(
    title: str,
    metrics: Sequence[StockMetricDTO],
    *,
    missing_text: str,
) -> QGroupBox:
    group = QGroupBox(title)
    group_layout = QVBoxLayout(group)
    if not metrics:
        group_layout.addWidget(missing_panel(missing_text))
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
    add_table(
        group_layout,
        ("項目", "值", "資料日", "品質"),
        rows,
        300,
        tooltips=tooltips,
        compact_columns=True,
        numeric_columns=(1,),
    )
    group_layout.addWidget(
        wrapped_label("資料可得時間與來源識別請滑過列中內容查看；完整來源仍保留在摘要的來源明細。")
    )
    return group


def render_shareholding_group(metrics: Sequence[StockMetricDTO]) -> QGroupBox:
    group = QGroupBox("集保股權分散")
    group_layout = QVBoxLayout(group)
    summary_metrics = tuple(metric for metric in metrics if metric.key != "shareholding_tiers")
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
        add_table(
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
        group_layout.addWidget(missing_panel("目前沒有持股級距明細；不補零。"))
        return group

    tier_group = QGroupBox("持股級距明細")
    tier_layout = QVBoxLayout(tier_group)
    tier_layout.addWidget(
        wrapped_label(
            "每列顯示級距、人數、持有股數與占集保庫存比例。"
            "滑過資料列可查看來源明細；「—」表示未提供。"
        )
    )
    tier_presentation = build_shareholding_tier_table(tier_metric.value_text)
    if tier_presentation.rows:
        add_presentation_table(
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
            tier_layout.addWidget(wrapped_label(tier_presentation.note))
    else:
        missing = tier_presentation.note or "目前沒有可辨識的持股級距明細。"
        missing_box = missing_panel(missing)
        missing_box.setToolTip(tier_metric.value_text or "來源未提供原始級距內容。")
        tier_layout.addWidget(missing_box)
    group_layout.addWidget(tier_group)
    return group


def render_flows_tab(
    layout: QVBoxLayout,
    report: StockResearchReportDTO,
    *,
    section_heading: QWidget,
    parent: QWidget,
    scroll_area: QScrollArea | None,
    saved_snapshot_only: bool,
    saved_projection_snapshot: object | None,
    flows_reader: Callable[..., object] | None,
    add_event_table_fn: Callable[[QVBoxLayout, Sequence[StockEvidenceEventDTO]], None],
) -> FlowsTabRenderResult:
    """渲染籌碼資料與產業事件頁籤，回傳互動控制項供 View 銜接。"""
    layout.addWidget(section_heading)

    flows_cadence_banner = QFrame(parent)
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
        ("法人 · 日", report.institutional),
        ("信用 · 日", report.credit),
        ("分點 · 日", report.flows),
        ("集保 · 週", report.shareholding),
    )
    for index, (title, rows) in enumerate(groups):
        dates = flow_dates(rows)
        display = dates
        stamp = dates.partition("　可得 ")[2]
        if "T" in stamp:
            try:
                instant = datetime.fromisoformat(stamp)
            except ValueError:
                pass
            else:
                display = dates.replace(
                    "　可得 " + stamp,
                    "\n可得 " + instant.isoformat(" ", timespec="seconds"),
                )
        label = wrapped_label(f"{title}　{display}")
        label.setTextFormat(Qt.TextFormat.PlainText)
        label.setToolTip(f"{title}　{dates}")
        label.setAccessibleName(f"{title} {dates}")
        label.setStyleSheet(
            f"color: {MIDNIGHT_ANALYST.text_secondary}; font-size: 9pt; border: none;"
        )
        flows_cadence_layout.addWidget(label, index // 2, index % 2)
    layout.addWidget(flows_cadence_banner)
    layout.addWidget(
        wrapped_label(
            "本頁分開顯示分點、法人、信用、集保與產業／事件。"
            "各區資料日與品質以來源實際提供內容為準；缺資料不補零。"
        )
    )

    detail_panel = QWidget()
    detail_panel.setObjectName("stockResearchFlowDetails")
    detail_layout = QVBoxLayout(detail_panel)
    detail_layout.setContentsMargins(0, 0, 0, 0)
    detail_layout.addWidget(wrapped_label("詳細圖表與原表；日期、品質及來源沿用原 DTO。"))

    detail_visuals_host = QWidget(detail_panel)
    detail_visuals_layout = QVBoxLayout(detail_visuals_host)
    detail_visuals_layout.setContentsMargins(0, 0, 0, 0)
    detail_layout.addWidget(detail_visuals_host)

    detail_tabs = QTabWidget(detail_panel)
    detail_tabs.setObjectName("stockResearchFlowDetailTabs")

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
                render_metric_group(
                    "法人資料",
                    report.institutional,
                    missing_text="目前沒有法人資料；不補零。",
                )
            )
        elif tab_idx == 1:
            cred_tab_layout.addWidget(
                render_metric_group(
                    "信用資料",
                    report.credit,
                    missing_text="目前沒有信用資料；不補零。",
                )
            )
        elif tab_idx == 2:
            tdcc_tab_layout.addWidget(render_shareholding_group(report.shareholding))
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
                add_table(
                    branch_tab_layout,
                    ("日期", "分點", "買進股數", "賣出股數", "買賣超股數", "淨額千元", "類型", "品質"),
                    rows,
                    320,
                )
            else:
                branch_tab_layout.addWidget(
                    missing_panel("目前無可用分點籌碼資料；可至「資料與更新」檢查分點更新狀態。")
                )
        elif tab_idx == 4:
            events = QGroupBox("產業／事件證據")
            event_layout = QVBoxLayout(events)
            add_event_table_fn(event_layout, report.events)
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

            add_research_visuals(
                detail_visuals_layout,
                (*primary_groups, *secondary_groups),
                "目前沒有同日、同來源且已知單位的籌碼數值可繪圖；原表仍可查。",
            )
        _populate_flow_tab(detail_tabs.currentIndex())

    detail_tabs.currentChanged.connect(
        lambda idx: _populate_flow_tab(idx) if flow_detail_state["visuals_done"] else None
    )

    def open_details() -> None:
        details_toggle.setChecked(True)
        if isinstance(scroll_area, QScrollArea):
            scroll_area.ensureWidgetVisible(detail_panel)

    inst_history: tuple[dict[str, object], ...] = ()
    credit_history: tuple[dict[str, object], ...] = ()
    shareholding_history: tuple[dict[str, object], ...] = ()
    broker_summary: tuple[dict[str, object], ...] = ()
    if (
        not saved_snapshot_only
        and saved_projection_snapshot is None
        and callable(flows_reader)
        and getattr(report, "stock_code", "")
    ):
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
        dashboard: QWidget = FlowsDeepDashboardWidget(
            price_points=price_points,
            inst_history=inst_history,
            credit_history=credit_history,
            shareholding_history=shareholding_history,
            broker_summary=broker_summary,
            flows=report.flows,
            events=report.events,
            opener=open_details,
            parent=parent,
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
            parent=parent,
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
    layout.addWidget(details_toggle)
    detail_panel.hide()
    layout.addWidget(detail_panel)
    layout.addStretch()

    return FlowsTabRenderResult(
        detail_tabs=detail_tabs,
        flow_details_toggle=details_toggle,
        ensure_details_populated=_ensure_flow_details_populated,
    )
