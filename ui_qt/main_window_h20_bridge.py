"""MainWindow 個人 H20 研究面板掛載、情境登錄與圖表標記背景讀取橋接（無 MainWindow 反向匯入）。"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
import time
from typing import Any, Callable

from PySide6.QtCore import QTimer
from PySide6.QtWidgets import (
    QHBoxLayout,
    QLabel,
    QPushButton,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from ui_qt.widgets.layout_helpers import set_scroll_content_constraints


@dataclass(frozen=True)
class MountedPersonalH20Widgets:
    """mount_personal_h20_research 建立的控制項參考。"""

    widget: Any
    panel: QWidget
    refresh_button: QPushButton
    loading_label: QLabel
    cancel_read_button: QPushButton
    loading_timer: QTimer


def mount_personal_h20_research(
    recommendation: Any,
    *,
    is_shutdown_requested: Callable[[], bool],
    get_read_started_at: Callable[[], float],
    get_read_phase: Callable[[], str],
    get_cancel_requested: Callable[[], bool],
    set_cancel_requested: Callable[[bool], None],
    get_cohort_worker: Callable[[], Any],
    bump_cohort_generation: Callable[[], None],
    on_refresh_cohort: Callable[[], None],
    on_request_research: Callable[[object], None],
    on_save_research: Callable[[object], None],
    ensure_loading_visible: Callable[[], None],
) -> MountedPersonalH20Widgets:
    """在既有推薦工作區掛入個人 H20 保存母體頁籤；選頁才唯讀載入。"""
    from ui_qt.widgets.personal_h20_research_widget import PersonalH20ResearchWidget

    panel = QWidget(recommendation)
    panel.setProperty("v2_screener_ml_route", True)
    panel.setProperty("v2_screener_source_key", "personal_h20")
    layout = QVBoxLayout(panel)
    layout.setContentsMargins(8, 6, 8, 6)
    layout.setSpacing(4)
    heading = QLabel("ML 研究", panel)
    heading.setStyleSheet("font-size: 18px; font-weight: 700;")
    refresh = QPushButton("重讀已保存名單", panel)
    refresh.setToolTip("依原 manifest 與保存 pins 重新核驗完整名單；讀取期間不會啟動第二次讀取。")
    loading_label = QLabel("尚未開始讀取保存的 H20 名單。", panel)
    loading_label.setWordWrap(True)
    loading_policy = loading_label.sizePolicy()
    loading_policy.setHorizontalPolicy(QSizePolicy.Policy.Ignored)
    loading_label.setSizePolicy(loading_policy)
    loading_label.setMinimumWidth(0)
    cancel_read = QPushButton("取消名單讀取", panel)
    cancel_read.setEnabled(False)
    cancel_read.hide()
    widget = PersonalH20ResearchWidget(panel)
    actions = QHBoxLayout()
    actions.addWidget(heading)
    actions.addStretch(1)
    actions.addWidget(refresh)
    actions.addWidget(cancel_read)
    layout.addLayout(actions)
    layout.addWidget(loading_label)
    layout.addWidget(widget, 1)
    set_scroll_content_constraints(panel)
    timer = QTimer(panel)
    timer.setInterval(1000)

    def show_waiting() -> None:
        if widget._closing or is_shutdown_requested():
            timer.stop()
            return
        elapsed = int(time.monotonic() - get_read_started_at())
        phase = get_read_phase()
        if get_cancel_requested():
            loading_label.setText(
                f"已送出取消，仍在安全收尾；已等待 {elapsed} 秒。\n"
                f"最後回報階段：{phase}。\n"
                "背景讀取結束前不套用部分結果，也不啟動第二次讀取。"
            )
        else:
            loading_label.setText(
                f"正在核驗原保存來源，已等待 {elapsed} 秒。\n"
                f"目前階段：{phase}。\n"
                "目前尚未完成；大型來源庫核驗可能耗時。完成後才顯示可下鑽的原名單。"
            )

    timer.timeout.connect(show_waiting)

    def cancel_loading() -> None:
        if widget._closing or is_shutdown_requested():
            return
        worker = get_cohort_worker()
        if worker is None:
            return
        bump_cohort_generation()
        set_cancel_requested(True)
        if worker.isRunning():
            worker.cancel(wait=False)
        cancel_read.setEnabled(False)
        refresh.setEnabled(False)
        widget.setEnabled(False)
        show_waiting()

    cancel_read.clicked.connect(cancel_loading)
    refresh.clicked.connect(on_refresh_cohort)
    widget.researchRequested.connect(on_request_research)
    widget.bookmarkRequested.connect(on_save_research)
    tabs = recommendation.result_source_tabs
    tabs.addTab(panel, "個人模型選股研究（H20毛報酬）")
    auto_read_requested = False

    def read_first_visit(_index: int) -> None:
        nonlocal auto_read_requested
        if tabs.currentWidget() is not panel:
            return
        if not auto_read_requested:
            auto_read_requested = True
            on_refresh_cohort()
        elif get_cohort_worker() is not None:
            ensure_loading_visible()

    tabs.currentChanged.connect(read_first_visit)
    return MountedPersonalH20Widgets(
        widget=widget,
        panel=panel,
        refresh_button=refresh,
        loading_label=loading_label,
        cancel_read_button=cancel_read,
        loading_timer=timer,
    )


def ensure_personal_h20_loading_visible(
    *,
    recommendation: Any,
    panel: Any,
    status_label: Any,
) -> None:
    """在 H20 頁籤為目前頁面時將載入狀態標籤捲動至可視範圍。"""
    tabs = getattr(recommendation, "result_source_tabs", None)
    reveal = getattr(recommendation, "ensure_result_widget_visible", None)
    if (
        tabs is not None
        and panel is not None
        and tabs.currentWidget() is panel
        and status_label is not None
        and callable(reveal)
    ):
        reveal(status_label)


def configure_portfolio_scenario_registry(
    backtest: Any,
    workspace: Any,
    on_open_registered: Callable[[object], None],
) -> None:
    """沿回測頁既有 Registry 與私人情境原件接線；建構不建表。"""
    from app_module.portfolio_research_registry import PortfolioScenarioRegistryService

    run_service = getattr(backtest, "research_run_service", None)
    registry_widget = getattr(backtest, "run_registry_compare_widget", None)
    if workspace is None or run_service is None or registry_widget is None:
        return
    workspace.registry = PortfolioScenarioRegistryService(run_service.repository, workspace.repository)
    registry_widget.configure_scenario_registry(workspace, on_open_registered)


def open_registered_portfolio_scenario(
    value: object,
    *,
    get_portfolio_view: Callable[[], Any],
    select_workspace: Callable[[str], Any],
    show_status: Callable[[str], None],
) -> None:
    """由配置研究 Registry 選取開啟對應的私人情境頁籤。"""
    from app_module.portfolio_research_registry import ScenarioRegistrySelection

    if not isinstance(value, ScenarioRegistrySelection):
        show_status("配置研究 Registry 選取型別不符；未開啟。")
        return
    portfolio_view = get_portfolio_view()
    panel = getattr(portfolio_view, "portfolio_research_scenario_widget", None)
    if panel is None:
        show_status("配置研究頁尚未就緒；原登錄與情境仍保留。")
        return
    select_workspace("portfolio")
    portfolio_view._toggle_advanced_portfolio(True)
    tabs = getattr(portfolio_view, "portfolio_detail_tabs", None)
    if tabs is not None:
        tabs.setCurrentWidget(panel)
    panel.open_registered(value)


def load_stock_chart_markers(
    report: object,
    *,
    clear_markers: Callable[[], None],
    get_generation: Callable[[], int],
    workspace: Any,
    portfolio_service: Any,
    journal_storage_selection: Any,
    journal_service: Any,
    is_shutdown_requested: Callable[[], bool],
    get_current_worker: Callable[[], Any],
    set_current_worker: Callable[[Any], None],
) -> None:
    """於背景 worker 讀取並套用個股報告圖表交易／確認標記。"""
    from app_module.stock_research_chart_marker_composition import (
        ChartMarkerSource,
        compose_saved_chart_markers,
    )
    from app_module.stock_research_chart_marker_reader import (
        StockChartMarkerReadResult,
        StockChartMarkerRecordSource,
    )
    from app_module.stock_research_report_dtos import StockResearchReportDTO
    from ui_qt.views.stock_research_report_view import _stock_chart_cutoff_date
    from ui_qt.workers.task_worker import TaskWorker

    clear_markers()
    if workspace is None or not isinstance(report, StockResearchReportDTO):
        return
    view = workspace.report_view
    context = view._loaded_request_context
    if context is None or view._loaded_report is not report or not context.source_id:
        return
    cutoff = _stock_chart_cutoff_date(report, context)
    if not cutoff or context.stock_code != report.stock_code:
        return
    generation = get_generation()
    store = portfolio_service.store
    route = getattr(store, "route", None)
    account_id = route.identity.key if route is not None else "default"
    journal_paths = journal_storage_selection.paths
    legacy_journal = journal_storage_selection.legacy_read_only

    def journal_guard(path: Path) -> Path:
        if journal_paths is not None:
            journal_paths.assert_selected(path, legacy_read_only=legacy_journal)
        return path

    sources = (
        ChartMarkerSource(
            store.trades_file,
            StockChartMarkerRecordSource.ACTUAL_TRADES,
            store._io_custody.guard,
        ),
        ChartMarkerSource(
            journal_service.store.journal_file,
            StockChartMarkerRecordSource.RECOMMENDATION_CONFIRMATIONS,
            journal_guard,
        ),
    )
    worker = TaskWorker(
        compose_saved_chart_markers,
        report,
        cutoff_date=cutoff,
        account_id=account_id,
        expected_source_id=context.source_id,
        sources=sources,
    )
    set_current_worker(worker)

    def apply(result: object) -> None:
        if (
            generation != get_generation()
            or view._closing
            or is_shutdown_requested()
            or view._loaded_report is not report
            or view._loaded_request_context != context
        ):
            return
        if isinstance(result, StockChartMarkerReadResult):
            view._chart_marker_diagnostics = result.diagnostics
            view.set_chart_marker_evidence(result.candidates, result.identities)

    worker.finished.connect(apply)
    worker.native_thread_finished.connect(
        lambda: set_current_worker(None) if get_current_worker() is worker else None
    )
    worker.native_thread_finished.connect(worker.deleteLater)
    worker.start()
