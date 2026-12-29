"""MainWindow 工作台、每日決策與回測導覽動作協調器（明確 callback 注入，無 MainWindow 反向匯入）。"""

from __future__ import annotations

from collections.abc import Mapping
import traceback
from typing import Any, Callable

from PySide6.QtWidgets import QMessageBox

from app_module.decision_presentation import PositionHealthReadModel
from ui_qt.views.advice_contract_backtest_context import AdviceContractBacktestNavigation


def open_workbench_advice_research_history(
    result_id: str,
    *,
    timeline: Any,
    shell: Any,
) -> bool:
    """從 Advice 卡片開啟研究時間軸並定位精確 result_id。"""
    query = str(result_id or "").strip()
    search = getattr(timeline, "search_result_id", None)
    if not query or timeline is None or shell is None or not callable(search):
        return False
    shell.activate_route("journal")
    if not search(query):
        return False
    timeline.stock_filter.setFocus()
    return True


def open_workbench_market_explore(
    *,
    select_workspace: Callable[[str], Any],
    market_tabs: Any,
    decision_desk_view: Any,
) -> None:
    """切換至市場探索工作區並顯示每日決策頁籤。"""
    select_workspace("market_explore")
    if market_tabs is not None and decision_desk_view is not None:
        market_tabs.setCurrentWidget(decision_desk_view)


def open_named_detail_tab(
    *,
    workspace_key: str,
    view: Any,
    tabs_attr: str,
    tab_text: str,
    select_workspace: Callable[[str], Any],
) -> None:
    """切換工作區後選取具名子頁籤。"""
    select_workspace(workspace_key)
    tabs = getattr(view, tabs_attr, None)
    if tabs is None:
        return
    for index in range(tabs.count()):
        if tabs.tabText(index) == tab_text:
            tabs.setCurrentIndex(index)
            return


def on_workbench_paper_account_context_selected(
    comparison: object,
    *,
    source_service: Any,
    workbench_view: Any,
    get_portfolio_view: Callable[[], Any],
    select_workspace: Callable[[str], Any],
) -> None:
    """從投資組合頁將選定的 Paper 帳戶背景傳回工作台。"""
    select_context = getattr(source_service, "select_paper_account_context", None)
    if not callable(select_context) or workbench_view is None:
        return
    try:
        select_context(comparison)
    except (TypeError, ValueError) as exc:
        panel = getattr(get_portfolio_view(), "portfolio_research_scenario_widget", None)
        status = getattr(panel, "initial_sources_status_label", None)
        if status is not None:
            status.setText(f"帳戶背景未傳送：{exc}")
        return
    select_workspace("workbench")
    workbench_view.refresh_dashboard()


def open_workbench_saved_recommendation(
    result_id: str,
    *,
    recommendation_view: Any,
    unified_screener_workspace: Any,
    select_workspace: Callable[[str], Any],
    show_status: Callable[[str, int], None],
    set_last_error: Callable[[str], None],
) -> bool:
    """由一般工作台明選原保存結果；不建立每日決策返回脈絡。"""
    open_saved = getattr(recommendation_view, "open_saved_recommendation_result", None)
    error_detail = ""
    try:
        accepted = callable(open_saved) and open_saved(result_id) is True
    except Exception as exc:  # noqa: BLE001 - 讀取準備失敗不切頁
        accepted = False
        error_detail = f"{type(exc).__name__}: {exc}"
    if not accepted:
        if not error_detail:
            status_label = getattr(recommendation_view, "result_status_label", None)
            error_detail = str(getattr(status_label, "text", lambda: "")())
        message = error_detail or "原保存推薦尚未能讀取；未改選其他結果。"
        set_last_error(message)
        show_status(message[:300], 10000)
        return False
    set_last_error("")
    show_saved_research = getattr(unified_screener_workspace, "show_saved_research", None)
    if callable(show_saved_research):
        show_saved_research()
    select_workspace("recommendation")
    return True


def open_backtest_for_workbench_advice_contract(
    context: AdviceContractBacktestNavigation,
    *,
    get_backtest_view: Callable[[], Any],
    select_workspace: Callable[[str], Any],
    show_status: Callable[[str, int], None],
) -> bool:
    """將精確 Advice 身分帶至回測頁供核對，不套用設定或執行。"""
    backtest_view = get_backtest_view()
    set_context = getattr(backtest_view, "set_advice_contract_navigation_context", None)
    if not isinstance(context, AdviceContractBacktestNavigation) or not callable(set_context):
        return False
    try:
        set_context(context)
    except (TypeError, ValueError):
        return False
    select_workspace("backtest")
    show_status(
        f"已帶入 {context.stock_code} 的 Advice 導覽身分供核對；未載入回測設定、執行或升版。",
        8000,
    )
    return True


def open_manual_saved_research_in_workbench(
    result_id: str,
    *,
    workbench_view: Any,
    source_service: Any,
    select_workspace: Callable[[str], Any],
    show_status: Callable[[str, int], None],
) -> bool:
    """重讀明選 canonical 保存結果，放入獨立、記憶體內研究區。"""
    setter = getattr(workbench_view, "set_manual_saved_research_lane", None)
    if not callable(setter) or source_service is None:
        show_status("Workbench 研究區尚未建立；沒有套用保存結果。", 8000)
        return False
    try:
        lane = source_service.load_manual_saved_research(result_id)
    except Exception as exc:  # noqa: BLE001 - 明選來源讀回失敗須清除舊 lane
        setter(None, error=f"保存結果無法核驗；研究區已清除。原因：{type(exc).__name__}: {exc}")
        select_workspace("workbench")
        return False
    setter(lane)
    select_workspace("workbench")
    return True


def save_workbench_advice_research_decision(
    action: str,
    identity_payload: Mapping[str, str],
    *,
    controller: Any,
    note: str = "",
    next_review_at: str = "",
) -> object:
    """保存明選 Advice 的人工研究狀態；不建立交易。"""
    from app_module.dtos.decision_continuity_dtos import DecisionIdentity

    identity = DecisionIdentity.from_mapping(identity_payload)
    if not identity.is_linked or not identity.decision_date or not identity.source_snapshot_id:
        raise ValueError("需有 exact result、股票、決策日及來源 snapshot ID 才能保存")
    if controller is None:
        raise RuntimeError("研究決定 writer 未就緒")
    if action == "readback":
        return controller.read_state(identity)
    kwargs = {"source_id": "workbench_advice"}
    if action == "accepted":
        return controller.accept(identity, **kwargs)
    if action == "skipped":
        return controller.skip(identity, **kwargs)
    if action == "note":
        if not note.strip():
            raise ValueError("研究註記不可為空")
        return controller.note(identity, note=note.strip(), **kwargs)
    if action == "review_scheduled":
        if not next_review_at.strip():
            raise ValueError("下次檢視時間不可為空")
        return controller.schedule_review(
            identity,
            next_review_at=next_review_at.strip(),
            **kwargs,
        )
    raise ValueError(f"不支援的研究決定動作：{action}")


def open_decision_desk_saved_recommendation(
    result_id: str,
    *,
    decision_desk: Any,
    recommendation_view: Any,
    open_saved_recommendation: Callable[[str], bool],
    get_last_error: Callable[[], str],
) -> bool:
    """每日決策來源專用入口；失敗留在原摘要，成功才允許返回。"""
    clear_error = getattr(decision_desk, "clear_saved_recommendation_open_error", None)
    if callable(clear_error):
        clear_error()
    accepted = open_saved_recommendation(result_id)
    if not accepted:
        message = get_last_error()
        if not message:
            status_label = getattr(recommendation_view, "result_status_label", None)
            message = str(getattr(status_label, "text", lambda: "")())
        show_error = getattr(decision_desk, "show_saved_recommendation_open_error", None)
        if callable(show_error):
            show_error(message or "原保存推薦尚未能讀取；未改選其他結果。")
        return False
    set_return_available = getattr(
        recommendation_view, "set_daily_decision_return_available", None
    )
    if callable(set_return_available):
        set_return_available(True)
    return True


def open_workbench_position_health(
    source: PositionHealthReadModel,
    position_id: str,
    *,
    get_portfolio_view: Callable[[], Any],
    select_workspace: Callable[[str], Any],
    show_status: Callable[[str, int], None],
) -> bool:
    """先綁定來源，再由持倉頁既有刷新流程核對與定位。"""
    portfolio = get_portfolio_view()
    request_focus = getattr(portfolio, "request_position_health_focus", None)
    try:
        accepted = callable(request_focus) and request_focus(source, position_id) is True
    except Exception:  # noqa: BLE001 - 導覽準備失敗時保留原工作區
        show_status("持倉定位未能準備；原帳本未改選。", 10000)
        return False
    if not accepted:
        show_status("無法定位明選 Paper 部位；原帳本未改選。", 10000)
        return False
    select_workspace("portfolio")
    return True


def handle_send_to_backtest(
    parent_widget: Any,
    backtest_view: Any,
    config: dict[str, Any],
    *,
    select_workspace: Callable[[str], Any],
) -> None:
    """處理一鍵送回測請求。"""
    try:
        select_workspace("backtest")
        if hasattr(backtest_view, "load_from_recommendation"):
            backtest_view.load_from_recommendation(config)
        else:
            QMessageBox.information(
                parent_widget,
                "提示",
                "已切換到策略回測標籤\n\n"
                f"股票清單：{len(config.get('stock_list', []))} 檔\n"
                "請手動配置回測參數。",
            )
    except Exception as exc:
        QMessageBox.critical(
            parent_widget,
            "錯誤",
            f"一鍵送回測失敗：\n{exc}\n\n{traceback.format_exc()}",
        )
