"""MainWindow 延遲工作區建構、按需載入與主工作區切換協調。"""

from __future__ import annotations

import os
from pathlib import Path
import sys
from typing import Any

from PySide6.QtCore import QSignalBlocker
from PySide6.QtWidgets import QApplication, QLabel, QWidget

from ui_qt.main_window_coordinator import resolve_workspace_key

LAZY_VIEW_BACKING_MAP: dict[str, str] = {
    "backtest_view": "_backtest_view_instance",
    "backtest_product_layout": "_backtest_product_layout_instance",
    "portfolio_view": "_portfolio_view_instance",
    "strategy_library_view": "_strategy_library_view_instance",
    "storage_overview_view": "_storage_overview_view_instance",
}


def get_existing_view_attr(window: Any, attribute: str) -> Any:
    """取得已建構的子頁參照；尚未按需建構的延遲工作區回傳 None，避免關閉時觸發建構。"""

    backing = LAZY_VIEW_BACKING_MAP.get(attribute)
    if backing is not None:
        return getattr(window, backing, None)
    return getattr(window, attribute, None)


def ensure_lazy_workspace(window: Any, key: str) -> QWidget | None:
    """在 GUI thread 按需建構延遲工作區，確保每個工作區只建構並接線一次。"""

    factories = getattr(window, "_lazy_workspace_factories", None)
    built = getattr(window, "_lazy_workspace_built", None)
    if not isinstance(factories, dict) or not isinstance(built, set):
        return getattr(window, "workspace_widgets", {}).get(key)
    if key in built or key not in factories:
        return getattr(window, "workspace_widgets", {}).get(key)
    was_active = window.isActiveWindow()
    factory = factories.pop(key)
    widget = factory()
    widget.hide()
    built.add(key)
    workspace_stack = getattr(window, "workspace_stack", None)
    workspace_widgets = getattr(window, "workspace_widgets", None)
    if workspace_stack is not None and isinstance(workspace_widgets, dict):
        old_placeholder = workspace_widgets.get(key)
        if old_placeholder is not None and old_placeholder is not widget:
            idx = workspace_stack.indexOf(old_placeholder)
            prev_current = workspace_stack.currentWidget()
            prev_focus = QApplication.focusWidget()
            with QSignalBlocker(workspace_stack):
                if idx >= 0:
                    was_current = workspace_stack.currentIndex() == idx
                    workspace_stack.insertWidget(idx, widget)
                    workspace_stack.removeWidget(old_placeholder)
                    if was_current:
                        workspace_stack.setCurrentWidget(widget)
                    elif prev_current is not None and workspace_stack.indexOf(prev_current) >= 0:
                        workspace_stack.setCurrentWidget(prev_current)
                else:
                    workspace_stack.addWidget(widget)
            old_placeholder.hide()
            old_placeholder.deleteLater()
            if was_active and not window.isActiveWindow():
                window.activateWindow()
            if prev_focus is not None and prev_focus.isVisible():
                prev_focus.setFocus()
        elif workspace_stack.indexOf(widget) < 0:
            workspace_stack.addWidget(widget)
        workspace_widgets[key] = widget
    return widget


def build_backtest_workspace(window: Any) -> QWidget:
    """按需建構策略回測工作區並接線。"""

    import ui_qt.main as main_mod

    print("[MainWindow] 創建策略回測視圖（按需建構）...")
    backtest = main_mod.BacktestView(
        backtest_service=window.backtest_service,
        config=window.config,
        watchlist_service=window.watchlist_service,
        strategy_version_service=window.strategy_version_service,
        paper_checkpoint_account_service=window.paper_checkpoint_account_service,
        paper_checkpoint_disabled_reason=window.paper_checkpoint_disabled_reason,
        calendar_daily_acceptances=window.calendar_daily_acceptances,
        calendar_daily_acceptance_error=window.calendar_daily_acceptance_error,
        defer_initial_history_load=True,
        parent=window,
    )
    window._backtest_view_instance = backtest
    window._backtest_product_layout_instance = main_mod.BacktestProductLayout(backtest)
    window._backtest_product_layout_instance.install()
    backtest.resultPresented.connect(window._backtest_product_layout_instance.refresh_assumptions)
    backtest.comparisonRunRequested.connect(window._open_backtest_comparison_basket)
    backtest.analysisResultRequested.connect(window._open_backtest_result_leaf)
    backtest.returnToComparisonRequested.connect(
        lambda: window.product_shell.activate_route("performance", preserve_view_state=True)
    )
    backtest.run_registry_compare_widget.openBacktestRequested.connect(
        lambda: window.product_shell.activate_route("backtests")
    )
    window._configure_portfolio_scenario_registry(backtest)
    main_mod.sanitize_button_texts(backtest)
    print("[MainWindow] 策略回測視圖創建成功")
    return backtest


def build_portfolio_workspace(window: Any) -> QWidget:
    """按需建構持倉管理工作區並接線。"""

    import ui_qt.main as main_mod

    try:
        print("[MainWindow] 創建持倉管理視圖（按需建構）...")
        from ui_qt.views.portfolio_view import PortfolioView

        portfolio_view = PortfolioView(
            portfolio_service=window.portfolio_service,
            journal_service=window.journal_service,
            recommendation_service=window.recommendation_service,
            broker_flow_service=window.broker_flow_service,
            async_refresh=True,
            product_navigation=True,
            parent=window,
            **window._personal_portfolio_view_kwargs,
        )
        window._portfolio_view_instance = portfolio_view
        scenario_panel = getattr(
            portfolio_view, "portfolio_research_scenario_widget", None
        )
        if scenario_panel is not None:
            scenario_panel.accountContextSelected.connect(
                window._on_workbench_paper_account_context_selected
            )
        if hasattr(portfolio_view, "stockResearchRequested"):
            portfolio_view.stockResearchRequested.connect(
                window._open_stock_research_context
            )
        if hasattr(portfolio_view, "brokerResearchRequested"):
            portfolio_view.brokerResearchRequested.connect(window.open_branch_research)
        if hasattr(portfolio_view, "timelineResearchRequested"):
            portfolio_view.timelineResearchRequested.connect(
                window._open_portfolio_timeline_research
            )
        portfolio_section_signal = getattr(portfolio_view, "v2SectionChanged", None)
        if portfolio_section_signal is not None and hasattr(window, "product_shell"):
            portfolio_section_signal.connect(window.product_shell.portfolio_section_changed)
        main_mod.sanitize_button_texts(portfolio_view)
        print("[MainWindow] 持倉管理視圖創建成功")
        return portfolio_view
    except Exception as pe:
        print(f"[MainWindow] 警告：無法創建持倉管理標籤: {pe}")
        fallback = QLabel(f"持倉管理初始化失敗，已降級顯示：{pe}")
        fallback.setWordWrap(True)
        window._portfolio_view_instance = fallback
        return fallback


def build_strategy_library_workspace(window: Any) -> QWidget:
    """按需建構策略庫工作區並接線。"""

    import ui_qt.main as main_mod

    view = main_mod.StrategyLibraryView(
        version_service=window.strategy_version_service,
        parent=window,
        can_apply=lambda *args, **kwargs: window.backtest_view.can_select_registered_strategy(*args, **kwargs),
    )
    view.strategySelected.connect(window._open_library_strategy)
    view.savedParametersSelected.connect(window._copy_library_strategy_draft)
    main_mod.sanitize_button_texts(view)
    window._strategy_library_view_instance = view
    return view


def build_storage_overview_workspace(window: Any, *, project_root: Path) -> QWidget:
    """按需建構儲存維護工作區。"""

    import ui_qt.main as main_mod

    view = main_mod.StorageOverviewView(
        {
            "市場資料": Path(window.config.data_root),
            "產品輸出": Path(window.config.output_root),
            "應用狀態": window.application_settings.runtime_state_root,
        },
        None if getattr(sys, "frozen", False) else (project_root / "dist").resolve(),
        package_root=Path(sys.executable).resolve().parent if getattr(sys, "frozen", False) else None,
        parent=window,
    )
    main_mod.sanitize_button_texts(view)
    window._storage_overview_view_instance = view
    return view


def prepare_shared_workspace_section(
    window: Any,
    key: str,
    target_route_id: str | None,
    *,
    preserve_view_state: bool = False,
) -> tuple[bool, bool]:
    """在共用工作區顯示前預先切好子頁，避免切換閃爍或重複載入。"""

    if not target_route_id:
        return False, False
    if key == "backtest" and target_route_id in {"backtests", "performance"}:
        layout = getattr(window, "backtest_product_layout", None)
        if layout is not None and getattr(layout, "_installed", False):
            layout.set_workspace_section(target_route_id)
            return True, False
    if key == "market_explore" and target_route_id in {"market", "themes"}:
        market_tabs = getattr(window, "market_tabs", None)
        target = (
            getattr(window, "industry_theme_map_view", None)
            if target_route_id == "themes"
            else getattr(window, "decision_desk_view", None)
        )
        if market_tabs is not None and target is not None:
            dispatched = False
            if market_tabs.currentWidget() is not target:
                # 刻意不阻斷 currentChanged，讓題材筆記、殼層同步與目標頁載入一次完成。
                market_tabs.setCurrentWidget(target)
                dispatched = True
            return True, dispatched
    elif key == "portfolio" and target_route_id in {"positions", "paper"}:
        portfolio_view = getattr(window, "portfolio_view", None)
        if (
            getattr(window, "_returning_from_broker", False)
            or getattr(window, "_returning_from_portfolio_timeline", False)
            or (
                preserve_view_state
                and getattr(portfolio_view, "_current_v2_section", None) == target_route_id
            )
        ):
            return True, False
        select = getattr(portfolio_view, "select_v2_section", None)
        if callable(select):
            defer_sync = not preserve_view_state
            if defer_sync:
                setattr(portfolio_view, "_defer_show_sync_until_refresh", True)
            try:
                select(target_route_id, defer_sync=defer_sync)
            except TypeError:
                setattr(portfolio_view, "_defer_show_sync_until_refresh", False)
                select(target_route_id)
            return True, False
    return False, False


def select_main_workspace(
    window: Any,
    key_or_label: str,
    *,
    preserve_view_state: bool = False,
    target_route_id: str | None = None,
) -> bool:
    """切換主工作區、確保延遲工作區已建構並同步導覽殼層。"""

    workspace_stack = getattr(window, "workspace_stack", None)
    workspace_widgets = getattr(window, "workspace_widgets", {})
    if workspace_stack is None:
        return False
    key = resolve_workspace_key(key_or_label)
    ensure_lazy = getattr(window, "_ensure_lazy_workspace", None)
    if callable(ensure_lazy):
        ensure_lazy(key)
    widget = workspace_widgets.get(key)
    if widget is None:
        return False
    recommendation_view = getattr(window, "recommendation_view", None)
    set_return_available = getattr(
        recommendation_view, "set_daily_decision_return_available", None
    )
    if callable(set_return_available):
        set_return_available(False)
    if not preserve_view_state:
        clear_origins = getattr(window, "_clear_stale_cross_page_origins", None)
        if callable(clear_origins):
            clear_origins()
    section_prepared, market_tab_dispatched = window._prepare_shared_workspace_section(
        key,
        target_route_id,
        preserve_view_state=preserve_view_state,
    )
    workspace_stack.setCurrentWidget(widget)
    left_navigation = getattr(window, "left_navigation", None)
    if left_navigation is not None:
        left_navigation.set_current_key(key)
    product_shell = getattr(window, "product_shell", None)
    if product_shell is not None:
        product_shell.workspace_selected(key)
    if preserve_view_state:
        window._on_workspace_selected(
            key,
            preserve_view_state=True,
            skip_market_tab_dispatch=market_tab_dispatched,
        )
    else:
        window._on_workspace_selected(
            key,
            skip_market_tab_dispatch=market_tab_dispatched,
        )
    return section_prepared


def on_workspace_selected(
    window: Any,
    key: str,
    *,
    preserve_view_state: bool = False,
    skip_market_tab_dispatch: bool = False,
) -> None:
    """處理主工作區切換後的頁面資料整理與延遲載入。"""

    # 詳情返回沿用離開前的 model、選列與捲動；一般導覽仍依原流程刷新。
    if preserve_view_state and key in {"watchlist", "portfolio"}:
        return
    if key == "market_explore":
        if skip_market_tab_dispatch:
            return
        market_tabs = getattr(window, "market_tabs", None)
        on_market_tab_changed = getattr(window, "_on_market_tab_changed", None)
        if market_tabs is not None and on_market_tab_changed is not None:
            from ui_qt import perf_trace

            perf_trace.count("market_workspace_tab_dispatch")
            on_market_tab_changed(market_tabs.currentIndex())
    elif key == "watchlist":
        watchlist = getattr(window, "watchlist_view", None)
        sync_fallback = str(
            os.environ.get("BALDR_WATCHLIST_SYNC_FALLBACK", "")
        ).strip().lower() in {"1", "true", "yes", "on"}
        if not sync_fallback and hasattr(watchlist, "refresh_all_async"):
            from ui_qt import perf_trace

            perf_trace.count("watchlist_refresh_all_async")
            watchlist.refresh_all_async()
        elif hasattr(watchlist, "refresh_all"):
            from ui_qt import perf_trace

            perf_trace.count("watchlist_refresh_all")
            watchlist.refresh_all()
            product_layout = getattr(window, "watchlist_product_layout", None)
            if product_layout is not None:
                perf_trace.count("watchlist_tail_sync_rows")
                product_layout.sync_rows()
    elif key == "portfolio":
        portfolio_view = getattr(window, "portfolio_view", None)
        if hasattr(portfolio_view, "refresh_all"):
            from ui_qt import perf_trace

            perf_trace.count("portfolio_refresh_all")
            refresh_visible = getattr(portfolio_view, "refresh_visible_account", None)
            if callable(refresh_visible):
                refresh_visible()
            else:
                portfolio_view.refresh_all()
