"""MainWindow 自選查詢欄、快速切換與即時看盤同步協調器（明確依賴注入，無 MainWindow 反向匯入）。"""

from __future__ import annotations

from dataclasses import replace as dataclass_replace
from typing import Any, Callable

from PySide6.QtCore import QTimer

from app_module.research_session import ResearchStockContextDTO

_REALTIME_ALLOWED_SOURCE_KINDS = frozenset(
    {"explicit_latest_stock_research", "watchlist_current_stock_research"}
)


def refresh_stock_lookup_watchlist(
    *,
    force: bool,
    landing: Any,
    dirty: bool,
    set_dirty: Callable[[bool], None],
    service: Any,
    product_shell: Any,
    sync_rail: Callable[[], None] | None,
) -> None:
    """更新個股搜尋入口的自選清單快照並補齊唯一已知中文名稱。"""
    if landing is None or not hasattr(landing, "set_watchlist_entries"):
        return
    if not force and not dirty:
        return
    if service is None or not callable(getattr(service, "get_stocks", None)):
        landing.set_watchlist_entries(())
        if callable(sync_rail):
            sync_rail()
        set_dirty(False)
        return
    try:
        entries = service.get_stocks()
    except Exception as exc:
        landing.set_watchlist_entries(
            (),
            error_message=str(exc).splitlines()[0] if str(exc) else type(exc).__name__,
        )
        set_dirty(True)
        if callable(sync_rail):
            sync_rail()
        return
    directory = getattr(product_shell, "_stock_directory_entries", ())
    known_names: dict[str, set[str]] = {}
    for entry in directory:
        code = str(getattr(entry, "code", "") or "").strip()
        name = str(getattr(entry, "name", "") or "").strip()
        if code and name and name != code:
            known_names.setdefault(code, set()).add(name)
    for code, name, _date in getattr(landing, "_recent_entries", ()):
        if code and name and name != code:
            known_names.setdefault(code, set()).add(name)
    projected = []
    for entry in entries or ():
        if not isinstance(entry, dict):
            projected.append(entry)
            continue
        code = str(entry.get("stock_code") or entry.get("code") or "").strip()
        name = str(entry.get("stock_name") or entry.get("name") or "").strip()
        candidates = known_names.get(code, set())
        if (not name or name == code or name.casefold() in {"none", "nan"}) and len(candidates) == 1:
            entry = {**entry, "stock_name": next(iter(candidates))}
        projected.append(entry)
    landing.set_watchlist_entries(projected)
    set_dirty(False)
    if callable(sync_rail):
        sync_rail()


def sync_stock_research_quick_switch(*, workspace: Any, landing: Any) -> None:
    """將最近查詢與自選股同步至個股研究快速切換列。"""
    if workspace is None or landing is None or not hasattr(workspace, "set_quick_switch_entries"):
        return
    workspace.set_quick_switch_entries(
        getattr(landing, "_recent_entries", ()),
        getattr(landing, "_watchlist_entries", ()),
    )


def on_realtime_watchlist_changed(
    group_id: str,
    *,
    watchlist_view: Any,
    mark_dirty_and_refresh: Callable[[], None],
) -> None:
    """即時看盤修改自選組別後同步回觀察清單與搜尋欄。"""
    if watchlist_view is not None and hasattr(watchlist_view, "refresh_from_external"):
        watchlist_view.refresh_from_external(group_id)
    mark_dirty_and_refresh()


def cancel_pending_realtime_stock_sync(
    *,
    timer: QTimer | None,
    clear_pending_code: Callable[[], None],
) -> None:
    """停止尚未觸發的即時個股延遲掛載計時器。"""
    if timer is not None and timer.isActive():
        timer.stop()
    clear_pending_code()


def flush_pending_realtime_stock_sync(
    *,
    pending_code: str,
    clear_pending_code: Callable[[], None],
    shutdown_requested: bool,
    realtime_view: Any,
    workspace_stack: Any,
    stock_workspace: Any,
) -> None:
    """在延遲計時器觸發時重新驗證目前頁面與上下文，再掛載即時個股行情。"""
    code = str(pending_code or "").strip()
    clear_pending_code()
    if not code or shutdown_requested:
        return
    if (
        realtime_view is None
        or workspace_stack is None
        or stock_workspace is None
        or workspace_stack.currentWidget() is not stock_workspace
    ):
        return
    context = stock_workspace.report_view.context
    if (
        stock_workspace.content_stack.currentWidget() is stock_workspace.general_report_page
        and stock_workspace.report_tabs.currentWidget() is stock_workspace.report_view
        and context is not None
        and context.source_kind in _REALTIME_ALLOWED_SOURCE_KINDS
        and context.stock_code == code
    ):
        realtime_view.show_stock(code)


def sync_realtime_market(
    *,
    realtime_view: Any,
    workspace_stack: Any,
    workspace_widgets: dict[str, Any],
    stock_workspace: Any,
    shutdown_requested: bool,
    debounce_in_qt: bool,
    cancel_pending: Callable[[], None],
    schedule_debounced_stock: Callable[[str], None],
) -> None:
    """依目前頁面共用單一行情服務；離頁暫停訂閱，實機切入個股採 80ms 延遲掛載。"""
    if realtime_view is None or workspace_stack is None:
        return
    if shutdown_requested:
        cancel_pending()
        realtime_view.pause()
        return
    current = workspace_stack.currentWidget()
    if current is workspace_widgets.get("realtime_market"):
        cancel_pending()
        realtime_view.show_watchlist()
        return
    if stock_workspace is not None and current is stock_workspace:
        context = stock_workspace.report_view.context
        if (
            stock_workspace.content_stack.currentWidget() is stock_workspace.general_report_page
            and stock_workspace.report_tabs.currentWidget() is stock_workspace.report_view
            and context is not None
            and context.source_kind in _REALTIME_ALLOWED_SOURCE_KINDS
            and context.stock_code
        ):
            if debounce_in_qt:
                realtime_view.prepare_stock(context.stock_code)
                schedule_debounced_stock(context.stock_code)
            else:
                realtime_view.show_stock(context.stock_code)
            return
    cancel_pending()
    realtime_view.pause()


def offer_personal_h20_product(
    report: object,
    *,
    workspace: Any,
    load_product: Callable[[object], None],
) -> None:
    """一般報告不自動複製大型保存來源；明選 H20 保存來源仍依原契約核驗。"""
    view = getattr(workspace, "report_view", None)
    context = getattr(view, "_loaded_request_context", None)
    if getattr(context, "source_kind", None) in {
        "personal_h20_research_bookmark",
        "personal_h20_saved_cohort",
    }:
        load_product(report)
    elif view is not None and getattr(view, "_loaded_report", None) is report:
        view.personal_h20_label.setText("個人 H20 模型：尚未核驗；可按下方按鈕讀取保存預測。")


def record_stock_lookup_recent_report(
    report: object,
    *,
    store: Any,
    landing: Any,
    workspace: Any,
    sync_quick_switch: Callable[[], None] | None,
) -> None:
    """更新研究會話與最近查詢紀錄，僅針對明確開啟的最新個股報告寫入最近列表。"""
    code = str(getattr(report, "stock_code", "") or "").strip()
    if not code:
        return
    name = str(getattr(report, "stock_name", "") or "").strip()
    points = getattr(report, "price_points", ()) or ()
    data_date = str(getattr(points[-1], "data_date", "") or "").strip() if points else ""
    if store is not None:
        getter = getattr(store, "get_snapshot", None)
        snap = getter() if callable(getter) else getattr(store, "_snapshot", None)
        current_context = getattr(snap, "stock_context", None)
        if snap is None or snap.active_symbol != code or current_context is None:
            store.set_stock_context(
                ResearchStockContextDTO(
                    stock_code=code,
                    stock_name=name,
                    data_date=data_date or str(getattr(report, "as_of", "") or ""),
                ),
                source="stock_workspace",
            )
        elif not current_context.stock_name and name:
            store.set_stock_context(
                dataclass_replace(current_context, stock_name=name),
                source="stock_workspace",
            )
    if landing is None or not hasattr(landing, "record_recent_query"):
        return
    context = workspace.report_view.loaded_request_context
    if context is None or context.source_kind != "explicit_latest_stock_research":
        return
    landing.record_recent_query(code, name, data_date=data_date)
    if callable(sync_quick_switch):
        sync_quick_switch()
