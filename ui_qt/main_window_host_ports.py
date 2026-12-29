"""MainWindow Host Port 建構、導覽狀態清理、題材目錄設定與跨頁輔助函式（無 ui_qt.main 反向匯入）。"""

from __future__ import annotations

from pathlib import Path
from typing import Any, Callable

from ui_qt.main_window_navigation_returns import NavigationReturnHostPort
from ui_qt.personal_h20_controller import PersonalH20HostPort


def build_h20_host_port(window: Any, *, dialog_cls: Any) -> PersonalH20HostPort:
    """組裝 PersonalH20Controller 所需的最小介面 port。"""
    return PersonalH20HostPort(
        get_workspace=lambda: getattr(window, "stock_research_workspace", None),
        get_research_widget=lambda: getattr(window, "personal_h20_research_widget", None),
        get_watchlist_service=lambda: getattr(window, "watchlist_service", None),
        get_watchlist_view=lambda: getattr(window, "watchlist_view", None),
        get_report_service=lambda: getattr(window, "stock_research_report_service", None),
        get_parent_widget=lambda: window,
        is_shutdown_requested=lambda: bool(getattr(window, "_shutdown_close_requested", False)),
        get_configuration=window._personal_h20_configuration,
        get_sqlite_read_root=window._personal_h20_sqlite_read_root,
        show_status=lambda message: window.statusBar().showMessage(message),
        open_stock_research_context=window._open_stock_research_context,
        ensure_loading_visible=window._ensure_personal_h20_loading_visible,
        get_refresh_button=lambda: getattr(window, "_personal_h20_refresh_button", None),
        get_loading_label=lambda: getattr(window, "_personal_h20_loading_label", None),
        get_cancel_read_button=lambda: getattr(window, "_personal_h20_cancel_read_button", None),
        get_loading_timer=lambda: getattr(window, "_personal_h20_loading_timer", None),
        get_read_started_at=lambda: float(getattr(window, "_personal_h20_read_started_at", 0.0)),
        set_read_started_at=lambda value: setattr(window, "_personal_h20_read_started_at", value),
        get_read_phase=lambda: str(getattr(window, "_personal_h20_read_phase", "準備原保存名單")),
        set_read_phase=lambda value: setattr(window, "_personal_h20_read_phase", value),
        dialog_cls=dialog_cls,
    )


def build_nav_returns_host_port(window: Any) -> NavigationReturnHostPort:
    """組裝 NavigationReturnCoordinator 所需的最小介面 port。"""
    def _show_status(message: str, timeout: int = 0) -> None:
        status_bar = getattr(window, "statusBar", None)
        if callable(status_bar):
            bar = status_bar()
            if timeout:
                bar.showMessage(message, timeout)
            else:
                bar.showMessage(message)

    return NavigationReturnHostPort(
        get_workspace_stack=lambda: getattr(window, "workspace_stack", None),
        get_workspace_widgets=lambda: getattr(window, "workspace_widgets", {}),
        get_market_tabs=lambda: getattr(window, "market_tabs", None),
        get_smart_money_flow=lambda: getattr(window, "smart_money_flow", None),
        get_industry_theme_map_view=lambda: getattr(window, "industry_theme_map_view", None),
        get_realtime_market_view=lambda: getattr(window, "realtime_market_view", None),
        get_portfolio_view=lambda: getattr(window, "portfolio_view", None),
        get_stock_research_workspace=lambda: getattr(window, "stock_research_workspace", None),
        get_research_timeline_view=lambda: getattr(window, "research_timeline_view", None),
        get_workbench_view=lambda: getattr(window, "workbench_view", None),
        get_daily_market_cohort_view=lambda: getattr(window, "daily_market_cohort_view", None),
        get_watchlist_view=lambda: getattr(window, "watchlist_view", None),
        get_recommendation_view=lambda: getattr(window, "recommendation_view", None),
        get_personal_h20_research_panel=lambda: getattr(window, "personal_h20_research_panel", None),
        get_unified_screener_workspace=lambda: getattr(window, "unified_screener_workspace", None),
        get_product_shell=lambda: getattr(window, "product_shell", None),
        get_timer_owner=lambda: window,
        is_shutdown_requested=lambda: bool(getattr(window, "_shutdown_close_requested", False)),
        show_status=_show_status,
        broker_strength_selection=lambda: window._broker_strength_selection(),
        select_main_workspace=lambda *a, **kw: window._select_main_workspace(*a, **kw),
        open_workbench_market_explore=lambda: window._open_workbench_market_explore(),
        verify_timeline_entry=lambda entry, cb: window._verify_timeline_entry(entry, cb),
        start_original_verification=lambda fn, args, cb: window._start_original_verification(fn, args, cb),
        coerce_stock_research_context=lambda val: window._coerce_stock_research_context(val),
        return_to_revenue_stock_research=lambda ctx: window._return_to_revenue_stock_research(ctx),
        return_to_composite_price_stock_research=lambda ctx: window._return_to_composite_price_stock_research(ctx),
        return_from_price_stock_research=lambda sel: window._return_from_price_stock_research(sel),
        current_theme_member_navigation=lambda ctx: window._current_theme_member_navigation(ctx),
        personal_h20_bookmark_origin_for_context=lambda ctx: window._personal_h20_bookmark_origin_for_context(ctx),
        get_personal_h20_research_origin=lambda: getattr(window, "_personal_h20_research_origin", None),
        return_to_verified_personal_h20_view=lambda ctx: window._return_to_verified_personal_h20_view(ctx),
        refresh_personal_h20_cohort=lambda sel: window._refresh_personal_h20_cohort(sel),
        show_research_return_failure=lambda ctx: window._show_research_return_failure(ctx),
    )


def broker_strength_selection(workspace_widgets: dict[str, Any]) -> object:
    """擷取強弱勢排行榜目前選取狀態，供分點返回還原。"""
    board = workspace_widgets["market_explore"]._widgets.get("strength_board")
    if board is None:
        return None
    key = board._active_board
    row = board._selected_raw_row()
    representative = board.shared_rep_combo.currentData()
    code = (
        str((row or {}).get("證券代號") or "").strip()
        if key in {"strong_stocks", "weak_stocks"}
        else str(representative[0]).strip()
        if isinstance(representative, (tuple, list)) and representative
        else ""
    )
    dto = board._current_dtos.get(key)
    return (
        key,
        board._period,
        board.search_input.text(),
        board.level_selector.currentData(),
        code,
        getattr(dto, "effective_date", None),
    )


def clear_stale_cross_page_origins(window: Any, nav_returns: Any) -> None:
    """清除已過期的跨頁返回脈絡並停用對應返回按鈕。"""
    flow = getattr(window, "smart_money_flow", None)
    timeline = getattr(window, "research_timeline_view", None)
    nav_returns.clear_stale_cross_page_origins(
        on_broker_cleared=(
            (lambda: flow.set_return_available(False))
            if flow is not None and hasattr(flow, "set_return_available")
            else None
        ),
        on_timeline_cleared=(
            (lambda: timeline.set_return_available(False))
            if timeline is not None and hasattr(timeline, "set_return_available")
            else None
        ),
    )


def invalidate_stale_origins_on_navigation(window: Any, nav_returns: Any) -> None:
    """依目前所在頁籤判定並失效過期的跨頁返回狀態。"""
    workspace_stack = getattr(window, "workspace_stack", None)
    workspace_widgets = getattr(window, "workspace_widgets", {})
    market_tabs = getattr(window, "market_tabs", None)
    if workspace_stack is None:
        return
    flow = getattr(window, "smart_money_flow", None)
    timeline = getattr(window, "research_timeline_view", None)
    in_flow = (
        workspace_stack.currentWidget() is workspace_widgets.get("market_explore")
        and (market_tabs is None or market_tabs.currentWidget() is flow)
    )
    in_timeline = workspace_stack.currentWidget() is workspace_widgets.get("research_timeline")
    nav_returns.invalidate_stale_origins_on_navigation(
        in_flow=in_flow,
        in_timeline=in_timeline,
        on_broker_cleared=(
            (lambda: flow.set_return_available(False))
            if flow is not None and hasattr(flow, "set_return_available")
            else None
        ),
        on_timeline_cleared=(
            (lambda: timeline.set_return_available(False))
            if timeline is not None and hasattr(timeline, "set_return_available")
            else None
        ),
    )


def configure_product_theme_catalog(
    *,
    view: Any,
    application_settings: Any,
    config: Any,
    default_catalog_root_fn: Callable[[Path], Path],
    on_catalog_selected: Callable[[object], None],
) -> None:
    """只定位 Owner 配置或先前明選的版本目錄，不掃其他任務或正式根。"""
    from app_module.product_preferences import read_theme_catalog_root

    explicit = application_settings.environment.get("THEME_RESEARCH_CATALOG_ROOT")
    selected: Path | None = Path(explicit).resolve() if explicit else None
    error = ""
    if selected is None:
        try:
            selected = read_theme_catalog_root(application_settings.runtime_state_root)
        except (OSError, ValueError) as exc:
            error = f"題材目錄偏好無法讀取；請重新明選目錄：{exc}"
    if selected is None:
        selected = default_catalog_root_fn(Path(config.output_root)).resolve()
    view.configure_catalog_root(selected.resolve() if selected is not None else None)
    view.catalogRootSelected.connect(on_catalog_selected)
    if error:
        view.status_label.setText(error)


def save_product_theme_catalog(
    value: object,
    *,
    runtime_state_root: Path,
    show_status: Callable[[str, int], None],
) -> None:
    """儲存使用者明選的題材研究版本目錄偏好。"""
    from app_module.product_preferences import save_theme_catalog_root

    if not isinstance(value, Path):
        return
    try:
        save_theme_catalog_root(runtime_state_root, value)
    except (OSError, ValueError) as exc:
        show_status(f"本次仍可讀取題材；版本目錄偏好未保存：{exc}", 10000)


def open_theme_note_snapshot(
    parent: Any,
    identity_sha256: str,
    *,
    view: Any,
    shutdown_requested: bool,
    select_workspace: Callable[[str], Any],
    market_tabs: Any,
) -> None:
    """回訪筆記須明選原 manifest 並核保存身份，不接受同名新版本。"""
    from PySide6.QtWidgets import QFileDialog

    if view is None or view.is_busy() or shutdown_requested:
        return
    path, _ = QFileDialog.getOpenFileName(parent, "核對筆記的原題材版本", "", "題材版本 (*.json)")
    if path:
        view.load_snapshot(Path(path), expected_identity_sha256=identity_sha256)
        select_workspace("market_explore")
        market_tabs.setCurrentWidget(view)


def show_research_return_failure(window: Any, context: Any) -> None:
    """呈現 Portfolio exact identity 失配，避免使用者誤以為已返回。"""
    message = (
        f"持倉研究返回未精確定位：{context.stock_code} 的目前持倉來源不是 "
        f"{context.result_id}。為避免同股替代選取，這次未變更持倉列；"
        "請回推薦分析重新開啟正確結果。"
    )
    try:
        window.statusBar().showMessage(message)
    except (AttributeError, RuntimeError):
        return
