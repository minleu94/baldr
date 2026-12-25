"""MainWindow 跨頁導航來源、返回狀態與失效守衛完整協調器（無 ui_qt.main 反向依賴）。

集中擁有以下跨頁返回完整執行路徑：
- 券商分點來源擷取（capture_broker_origin）、開啟與返回原頁／原捲動位置
- 持倉工作區開啟研究時間軸與返回原持倉帳本／選取列
- 研究時間軸詳情返回（return_from_timeline_detail）與過期回呼丟棄
- 最新研究頁返回明確保存的歷史頁（return_from_latest_historical_research）
- Status strip 返回原研究來源（return_to_research_source：分點、營收、價量、首頁、題材、盤勢、H20 書籤／母體、排名、Paper 帳、配置情境、一般持倉）
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import dataclass, replace as dataclass_replace
from typing import TYPE_CHECKING, Any

from PySide6.QtCore import QSignalBlocker, QTimer
from PySide6.QtWidgets import QTabWidget

from app_module.research_session import (
    ResearchSessionSnapshotDTO,
    ResearchStockContextDTO,
)
from ui_qt.main_window_coordinator import PRODUCT_ROUTES

if TYPE_CHECKING:
    from app_module.research_timeline_service import ResearchTimelineEntry
    from app_module.theme_member_navigation import ThemeMemberNavigation
    from ui_qt.views.stock_research_workspace import HistoricalResearchViewToken


@dataclass(frozen=True)
class NavigationReturnHostPort:
    """MainWindow 提供給 NavigationReturnCoordinator 的明確介面，不傳入整個視窗。"""

    get_workspace_stack: Callable[[], Any]
    get_workspace_widgets: Callable[[], Mapping[str, Any]]
    get_market_tabs: Callable[[], Any]
    get_smart_money_flow: Callable[[], Any]
    get_industry_theme_map_view: Callable[[], Any]
    get_realtime_market_view: Callable[[], Any]
    get_portfolio_view: Callable[[], Any]
    get_stock_research_workspace: Callable[[], Any]
    get_research_timeline_view: Callable[[], Any]
    get_workbench_view: Callable[[], Any]
    get_daily_market_cohort_view: Callable[[], Any]
    get_watchlist_view: Callable[[], Any]
    get_recommendation_view: Callable[[], Any]
    get_personal_h20_research_panel: Callable[[], Any]
    get_unified_screener_workspace: Callable[[], Any]
    get_product_shell: Callable[[], Any]
    get_timer_owner: Callable[[], Any]
    is_shutdown_requested: Callable[[], bool]
    show_status: Callable[..., None]
    broker_strength_selection: Callable[[], Any]
    select_main_workspace: Callable[..., None]
    open_workbench_market_explore: Callable[[], None]
    verify_timeline_entry: Callable[[Any, Callable[[object], None]], None]
    start_original_verification: Callable[[Callable[..., object], tuple[Any, ...], Callable[[object], None]], None]
    coerce_stock_research_context: Callable[[object], ResearchStockContextDTO | None]
    return_to_revenue_stock_research: Callable[[ResearchStockContextDTO], None]
    return_to_composite_price_stock_research: Callable[[ResearchStockContextDTO], None]
    return_from_price_stock_research: Callable[[object], None]
    current_theme_member_navigation: Callable[[ResearchStockContextDTO], Any]
    personal_h20_bookmark_origin_for_context: Callable[[ResearchStockContextDTO], tuple[Any, ...] | None]
    get_personal_h20_research_origin: Callable[[], Any]
    return_to_verified_personal_h20_view: Callable[[ResearchStockContextDTO], bool]
    refresh_personal_h20_cohort: Callable[[object], None]
    show_research_return_failure: Callable[[ResearchStockContextDTO], None]


@dataclass(frozen=True)
class _HistoricalResearchReturn:
    token: HistoricalResearchViewToken
    origin_route: str
    timeline_entry: ResearchTimelineEntry | None
    latest_context: ResearchStockContextDTO


@dataclass(frozen=True)
class _BrokerOrigin:
    route: str
    workspace_key: str
    market_page: Any = None
    theme_selection: ThemeMemberNavigation | None = None
    strength_selection: Any = None
    realtime_selection: Any = None
    research_context: Any = None
    research_page: Any = None
    research_tab: Any = None
    research_origin: str | None = None
    research_detail_tab: str | None = None
    research_section_index: int | None = None
    portfolio_state: dict[str, Any] | None = None
    historical_return: Any = None
    timeline_pending: Any = None
    timeline_detail: Any = None
    scroll_position: int | None = None

    def return_label(self, code: str) -> str:
        if self.theme_selection is not None:
            selection = self.theme_selection
            return (
                f"題材「{selection.theme_key[1]}」 · "
                f"{selection.origin_stock_code} · {selection.source_data_date}"
            )
        if self.workspace_key == "stock_research":
            label = "個股研究"
        elif self.workspace_key == "portfolio":
            acct = (
                self.portfolio_state.get("account_kind")
                if isinstance(self.portfolio_state, Mapping)
                else None
            )
            label = {
                "manual": "手動登錄帳",
                "user_declared": "聲明持倉",
                "paper": "Paper 模擬帳",
            }.get(str(acct or ""), "持倉")
        elif self.strength_selection is not None:
            label = "強弱勢排行"
        else:
            label = next(
                (r.label for r in PRODUCT_ROUTES if r.route_id == self.route), "來源"
            )
        return f"{label} · {code}"


@dataclass(frozen=True)
class _PortfolioTimelineOrigin:
    route: str
    stock_code: str
    portfolio_state: dict[str, Any]

    def return_label(self) -> str:
        acct = self.portfolio_state.get("account_kind")
        label = {
            "manual": "手動登錄帳",
            "user_declared": "聲明持倉",
            "paper": "Paper 模擬帳",
        }.get(str(acct or ""), "持倉")
        return f"{label} · {self.stock_code}"


@dataclass(frozen=True)
class _BrokerReportReturn:
    stock_code: str
    data_date: str
    period: object
    scope: object
    requested_date: object
    snapshot: object
    selection: object
    scroll_position: int


class NavigationReturnCoordinator:
    """集中管理歷史／保存報告、券商、持倉時間線與跨頁失效的來源返回狀態與完整路由。"""

    def __init__(self) -> None:
        self.historical_research_return: _HistoricalResearchReturn | None = None
        self.broker_origin: _BrokerOrigin | None = None
        self.broker_report_return: _BrokerReportReturn | None = None
        self.portfolio_timeline_origin: _PortfolioTimelineOrigin | None = None
        self.timeline_detail_entry: Any = None
        self.timeline_detail_view_state: Any = None
        self.timeline_pending_price_entry: Any = None
        self.daily_market_cohort_origin: Any = None
        self.paper_stock_research_origin: Any = None
        self.opening_broker_origin: bool = False
        self.returning_from_broker: bool = False
        self.opening_portfolio_timeline: bool = False
        self.returning_from_portfolio_timeline: bool = False
        self._verification_generation: int = 0

    def next_verification_generation(self) -> int:
        """建立新的非同步重核世代，使舊回呼自然失效。"""

        self._verification_generation += 1
        return self._verification_generation

    def is_current_verification(self, generation: int) -> bool:
        return generation == self._verification_generation

    def clear_stale_cross_page_origins(
        self,
        *,
        on_broker_cleared: Callable[[], None] | None = None,
        on_timeline_cleared: Callable[[], None] | None = None,
    ) -> None:
        """清除未處於開啟過渡中的跨頁返回來源。"""

        if not self.opening_broker_origin and self.broker_origin is not None:
            self.broker_origin = None
            if on_broker_cleared is not None:
                on_broker_cleared()
        if not self.opening_portfolio_timeline and self.portfolio_timeline_origin is not None:
            self.portfolio_timeline_origin = None
            if on_timeline_cleared is not None:
                on_timeline_cleared()

    def invalidate_stale_origins_on_navigation(
        self,
        *,
        in_flow: bool,
        in_timeline: bool,
        on_broker_cleared: Callable[[], None] | None = None,
        on_timeline_cleared: Callable[[], None] | None = None,
    ) -> None:
        """切換工作區或子頁時，若已離開對應目標頁則作廢舊返回來源。"""

        if (
            not self.opening_broker_origin
            and not self.returning_from_broker
            and self.broker_origin is not None
            and not in_flow
        ):
            self.broker_origin = None
            if on_broker_cleared is not None:
                on_broker_cleared()
        if (
            not self.opening_portfolio_timeline
            and not self.returning_from_portfolio_timeline
            and self.portfolio_timeline_origin is not None
            and not in_timeline
        ):
            self.portfolio_timeline_origin = None
            if on_timeline_cleared is not None:
                on_timeline_cleared()

    def validate_broker_report_return(
        self,
        context: ResearchStockContextDTO,
        *,
        requested_stock_code: object,
        dashboard_as_of_date: Any,
        dashboard_period: object,
        dashboard_scope: object,
        requested_as_of_date: object,
        dashboard_snapshot: object,
        current_selection_row: int,
    ) -> _BrokerReportReturn | None:
        """核對分點報告返回原分點頁時的快照、日期與選取列是否完全一致。"""

        frame = self.broker_report_return
        if (
            not isinstance(frame, _BrokerReportReturn)
            or context.stock_code != frame.stock_code
            or context.data_date != frame.data_date
            or requested_stock_code != frame.stock_code
            or dashboard_as_of_date is None
            or dashboard_as_of_date.isoformat() != frame.data_date
            or dashboard_period != frame.period
            or dashboard_scope != frame.scope
            or requested_as_of_date != frame.requested_date
            or dashboard_snapshot is not frame.snapshot
            or current_selection_row != frame.selection
        ):
            return None
        return frame

    def consume_broker_report_return(self) -> None:
        self.broker_report_return = None

    def validate_paper_stock_origin(
        self, context: ResearchStockContextDTO
    ) -> dict[str, Any] | None:
        """核對 Paper 模擬帳個股研究返回來源，符合時回傳原持倉狀態副本。"""

        origin = self.paper_stock_research_origin
        if (
            not isinstance(origin, tuple)
            or len(origin) != 2
            or origin[0] != context
            or not isinstance(origin[1], Mapping)
        ):
            return None
        return dict(origin[1])

    def consume_paper_stock_origin(self) -> None:
        self.paper_stock_research_origin = None

    def validate_historical_return(
        self,
        *,
        is_current: Callable[[_HistoricalResearchReturn], bool],
    ) -> _HistoricalResearchReturn | None:
        """核對歷史保存頁返回框架；失效時自動清除並回傳 None。"""

        frame = self.historical_research_return
        if not isinstance(frame, _HistoricalResearchReturn):
            return None
        if not is_current(frame):
            self.historical_research_return = None
            return None
        return frame

    def complete_historical_return(self, frame: _HistoricalResearchReturn) -> None:
        self.historical_research_return = None
        self.timeline_detail_entry = frame.timeline_entry

    def capture_broker_origin(
        self, host: NavigationReturnHostPort, code: str
    ) -> _BrokerOrigin | None:
        """擷取目前工作區與子頁狀態，供券商分點頁返回原位置與原選取。"""

        workspace_stack = host.get_workspace_stack()
        workspace_widgets = host.get_workspace_widgets()
        if workspace_stack is None or not isinstance(workspace_widgets, Mapping):
            return None
        active = workspace_stack.currentWidget()
        key = next(
            (name for name, widget in workspace_widgets.items() if widget is active), ""
        )
        if not key:
            return None
        market_tabs = host.get_market_tabs()
        market_page = (
            market_tabs.currentWidget()
            if key == "market_explore" and market_tabs is not None
            else None
        )
        theme_selection = None
        strength_selection = None
        realtime_selection = None
        scroll_position = None
        if market_page is host.get_smart_money_flow():
            return None
        theme_view = host.get_industry_theme_map_view()
        if theme_view is not None and market_page is theme_view:
            theme_selection = theme_view.capture_selected_member_navigation(code)
            if theme_selection is None:
                return None
            scroll_position = theme_view.scroll_area.verticalScrollBar().value()
        market_explore_widget = workspace_widgets.get("market_explore")
        board = getattr(market_explore_widget, "_widgets", {}).get("strength_board")
        if board is not None and market_page is board:
            strength_selection = host.broker_strength_selection()
        realtime_view = host.get_realtime_market_view()
        if key == "realtime_market" and realtime_view is not None:
            realtime_selection = (realtime_view._group_id, realtime_view._focus)
            scroll_position = realtime_view.scroll_area.verticalScrollBar().value()
        portfolio_state = None
        product_shell = host.get_product_shell()
        route = str(getattr(product_shell, "route_id", "") or "")
        if key == "portfolio":
            portfolio_view = host.get_portfolio_view()
            capture_state = getattr(portfolio_view, "capture_origin_state", None)
            if callable(capture_state):
                portfolio_state = capture_state()
                if isinstance(portfolio_state, Mapping) and portfolio_state.get(
                    "section"
                ) in {"positions", "paper"}:
                    route = str(portfolio_state["section"])
        research = host.get_stock_research_workspace()
        report_view = (
            getattr(research, "report_view", None) if research is not None else None
        )
        research_section_index = None
        research_detail_tab = None
        if key == "stock_research" and report_view is not None:
            tabs = getattr(report_view, "tabs", None)
            if tabs is not None:
                research_section_index = tabs.currentIndex()
            current_detail_getter = getattr(report_view, "current_flow_detail_tab", None)
            if callable(current_detail_getter):
                research_detail_tab = current_detail_getter()
            else:
                detail_tabs = getattr(report_view, "detail_tabs", None)
                if detail_tabs is None and hasattr(report_view, "findChild"):
                    detail_tabs = report_view.findChild(
                        QTabWidget, "stockResearchFlowDetailTabs"
                    )
                if detail_tabs is not None and detail_tabs.currentIndex() >= 0:
                    research_detail_tab = detail_tabs.tabText(detail_tabs.currentIndex())
        return _BrokerOrigin(
            route=route,
            workspace_key=key,
            market_page=market_page,
            theme_selection=theme_selection,
            strength_selection=strength_selection,
            realtime_selection=realtime_selection,
            research_context=(
                getattr(report_view, "context", None)
                if key == "stock_research" and report_view is not None
                else None
            ),
            research_page=(
                research.content_stack.currentWidget()
                if key == "stock_research" and research is not None
                else None
            ),
            research_tab=(
                research.report_tabs.currentWidget()
                if key == "stock_research" and research is not None
                else None
            ),
            research_origin=(
                getattr(product_shell, "_detail_origin", None)
                if key == "stock_research"
                else None
            ),
            research_detail_tab=research_detail_tab,
            research_section_index=research_section_index,
            portfolio_state=portfolio_state,
            historical_return=self.historical_research_return,
            timeline_pending=self.timeline_pending_price_entry,
            timeline_detail=self.timeline_detail_entry,
            scroll_position=scroll_position,
        )

    def open_branch_research(
        self,
        host: NavigationReturnHostPort,
        code: str,
        as_of_date: Any = None,
        *,
        capture_origin_fn: Callable[[str], _BrokerOrigin | None] | None = None,
    ) -> bool:
        """從來源頁開啟分點籌碼研究並記錄精確返回來源。"""

        if isinstance(as_of_date, str):
            stripped_date = as_of_date.strip()
            as_of_date = stripped_date if stripped_date else None
        origin = (
            capture_origin_fn(code)
            if callable(capture_origin_fn)
            else self.capture_broker_origin(host, code)
        )
        flow = host.get_smart_money_flow()
        open_context = getattr(flow, "open_stock_context", None)
        if not callable(open_context) or not open_context(code, as_of_date):
            host.show_status("無法核對分點代號或截止日，請重新選取。", 6000)
            return False
        self.broker_origin = origin
        set_return_available = getattr(flow, "set_return_available", None)
        if callable(set_return_available):
            set_return_available(
                origin is not None,
                origin.return_label(code) if origin is not None else "",
            )
        self.opening_broker_origin = True
        try:
            shell = host.get_product_shell()
            activate_route = getattr(shell, "activate_route", None)
            if callable(activate_route):
                activate_route("market", preserve_view_state=True)
            market_explore = host.get_workspace_widgets().get("market_explore")
            select_view = getattr(market_explore, "select_view", None)
            if callable(select_view):
                select_view("flow")
        finally:
            self.opening_broker_origin = False
        return True

    def return_from_broker_research(self, host: NavigationReturnHostPort) -> None:
        """核對原來源未變動後返回，還原原選取、頁籤與捲動位置。"""

        origin = self.broker_origin
        if not isinstance(origin, _BrokerOrigin):
            host.show_status("原來源已不可用，請重新選取。", 6000)
            return
        theme_view = host.get_industry_theme_map_view()
        if origin.theme_selection is not None:
            current = (
                theme_view.capture_selected_member_navigation()
                if theme_view is not None
                else None
            )
            if current is None or not origin.theme_selection.matches(current):
                host.show_status("原題材版本或選取已改變，未返回其他來源。", 6000)
                return
        if (
            origin.strength_selection is not None
            and host.broker_strength_selection() != origin.strength_selection
        ):
            host.show_status("原排行或選取已改變，未返回其他結果。", 6000)
            return
        realtime_view = host.get_realtime_market_view()
        if origin.realtime_selection is not None and (
            realtime_view is None
            or (realtime_view._group_id, realtime_view._focus) != origin.realtime_selection
        ):
            host.show_status("原即時看盤組別或股票已改變，未改選其他來源。", 6000)
            return
        product_shell = host.get_product_shell()
        flow = host.get_smart_money_flow()
        if origin.workspace_key == "portfolio":
            portfolio_view = host.get_portfolio_view()
            restore_state = getattr(portfolio_view, "restore_origin_state", None)
            if (
                not isinstance(origin.portfolio_state, Mapping)
                or not callable(restore_state)
                or not restore_state(dict(origin.portfolio_state))
            ):
                host.show_status("原持倉項目或帳本狀態已改變，未返回其他列。", 6000)
                return
            self.returning_from_broker = True
            try:
                product_shell.activate_route(origin.route, preserve_view_state=True)
                restore_state(dict(origin.portfolio_state))
                self.broker_origin = None
                flow.set_return_available(False)
            finally:
                self.returning_from_broker = False
            return
        research = host.get_stock_research_workspace()
        if origin.workspace_key == "stock_research" and (
            research is None
            or research.report_view.context != origin.research_context
            or research.content_stack.currentWidget() is not origin.research_page
            or research.report_tabs.currentWidget() is not origin.research_tab
        ):
            host.show_status("原個股研究內容已改變，未返回其他報告。", 6000)
            return
        self.returning_from_broker = True
        try:
            product_shell.activate_route(origin.route, preserve_view_state=True)
            if origin.workspace_key == "stock_research" and research is not None:
                host.select_main_workspace("stock_research", preserve_view_state=True)
                if origin.research_origin:
                    product_shell.set_detail_origin(origin.research_origin)
                self.historical_research_return = origin.historical_return
                self.timeline_pending_price_entry = origin.timeline_pending
                self.timeline_detail_entry = origin.timeline_detail
                if origin.research_section_index is not None:
                    tabs = getattr(research.report_view, "tabs", None)
                    if tabs is not None and 0 <= origin.research_section_index < tabs.count():
                        tabs.setCurrentIndex(origin.research_section_index)
                if origin.research_detail_tab:
                    restored_tab = False
                    if origin.research_section_index == 3:
                        try:
                            restored_tab = bool(
                                research.report_view.focus_section(
                                    "flows", detail_tab=origin.research_detail_tab
                                )
                            )
                        except TypeError:
                            restored_tab = False
                    if not restored_tab:
                        detail_tabs = getattr(research.report_view, "detail_tabs", None)
                        if detail_tabs is None and hasattr(research.report_view, "findChild"):
                            detail_tabs = research.report_view.findChild(
                                QTabWidget, "stockResearchFlowDetailTabs"
                            )
                        if detail_tabs is not None:
                            for idx in range(detail_tabs.count()):
                                if detail_tabs.tabText(idx) == origin.research_detail_tab:
                                    detail_tabs.setCurrentIndex(idx)
                                    break
            elif origin.market_page is not None:
                host.get_market_tabs().setCurrentWidget(origin.market_page)
            if origin.scroll_position is not None:
                position = origin.scroll_position
                source = (
                    theme_view
                    if origin.theme_selection is not None
                    else realtime_view
                    if origin.realtime_selection is not None
                    else None
                )
                if source is not None:
                    source.scroll_area.verticalScrollBar().setValue(position)

                    def restore_source_scroll() -> None:
                        workspace_stack = host.get_workspace_stack()
                        workspace_widgets = host.get_workspace_widgets()
                        market_tabs = host.get_market_tabs()
                        if (
                            workspace_stack.currentWidget()
                            is workspace_widgets.get(origin.workspace_key)
                            and (
                                origin.market_page is None
                                or market_tabs.currentWidget() is origin.market_page
                            )
                        ):
                            source.scroll_area.verticalScrollBar().setValue(position)

                    QTimer.singleShot(0, host.get_timer_owner(), restore_source_scroll)
            self.broker_origin = None
            flow.set_return_available(False)
        finally:
            self.returning_from_broker = False

    def open_portfolio_timeline_research(
        self, host: NavigationReturnHostPort, stock_code: str
    ) -> None:
        """從持倉工作區開啟研究時間軸並保存精確來源狀態，供返回還原。"""

        code = str(stock_code or "").strip().upper()
        portfolio = host.get_portfolio_view()
        timeline = host.get_research_timeline_view()
        if (
            not code
            or portfolio is None
            or timeline is None
            or host.is_shutdown_requested()
        ):
            return
        capture_state = getattr(portfolio, "capture_origin_state", None)
        portfolio_state = capture_state() if callable(capture_state) else {}
        if not isinstance(portfolio_state, dict):
            return
        product_shell = host.get_product_shell()
        route = (
            str(portfolio_state["section"])
            if portfolio_state.get("section") in {"positions", "paper"}
            else product_shell.route_id
        )
        origin = _PortfolioTimelineOrigin(
            route=route,
            stock_code=code,
            portfolio_state=portfolio_state,
        )
        self.opening_portfolio_timeline = True
        try:
            product_shell.activate_route("journal")
            opened = timeline.open_for_stock(code)
            if not opened:
                self.portfolio_timeline_origin = None
                timeline.set_return_available(False)
                return
            self.portfolio_timeline_origin = origin
            timeline.set_return_available(True, label=origin.return_label())
        finally:
            self.opening_portfolio_timeline = False

    def return_from_portfolio_timeline(self, host: NavigationReturnHostPort) -> None:
        """核對原持倉項目與帳本未改變後返回持倉頁。"""

        origin = self.portfolio_timeline_origin
        if not isinstance(origin, _PortfolioTimelineOrigin):
            host.show_status("原持倉來源已不可用，請重新選取。", 6000)
            return
        portfolio = host.get_portfolio_view()
        restore_state = getattr(portfolio, "restore_origin_state", None)
        if not callable(restore_state) or not restore_state(dict(origin.portfolio_state)):
            host.show_status("原持倉項目或帳本狀態已改變，未返回其他列。", 6000)
            return
        self.returning_from_portfolio_timeline = True
        try:
            self.portfolio_timeline_origin = None
            timeline = host.get_research_timeline_view()
            if timeline is not None and hasattr(timeline, "set_return_available"):
                timeline.set_return_available(False)
            host.get_product_shell().activate_route(origin.route, preserve_view_state=True)
            restore_state(dict(origin.portfolio_state))
        finally:
            self.returning_from_portfolio_timeline = False

    def return_from_timeline_detail(self, host: NavigationReturnHostPort) -> bool:
        """保存詳情返回前核原筆記；不以同股其他版本替代選取。"""

        entry = self.timeline_detail_entry
        if entry is None:
            return False
        workspace = host.get_stock_research_workspace()
        if entry.kind == "report":
            saved = workspace.saved_report_view
            snapshot = getattr(saved, "_saved_projection_snapshot", None)
            active = (
                workspace.content_stack.currentWidget() is workspace.general_report_page
                and workspace.report_tabs.currentWidget() is saved
                and snapshot is not None
                and snapshot.canonical_json == entry.reference.snapshot.canonical_json
            )
        else:
            detail = workspace.price_research_view
            selection = getattr(detail, "_origin_selection", None)
            from app_module.daily_market_technical_universe_price_bookmark_v1 import (
                DailyMarketTechnicalUniversePriceBookmarkV1,
            )

            bookmark = DailyMarketTechnicalUniversePriceBookmarkV1.from_json(
                entry.reference.source.bookmark_json
            )
            active = (
                workspace._is_price_research_active()
                and selection is not None
                and selection.to_dict() == bookmark.selected.to_dict()
            )
        if not active:
            self.timeline_detail_entry = None
            return False
        visible_page = workspace.content_stack.currentWidget()
        report_page = workspace.report_tabs.currentWidget()
        price_page = workspace.price_research_view
        product_shell = host.get_product_shell()
        origin_route = product_shell._detail_origin
        if origin_route not in {"journal", "overview"}:
            return False

        def apply(_result: object) -> None:
            workspace_stack = host.get_workspace_stack()
            workspace_widgets = host.get_workspace_widgets()
            if (
                self.timeline_detail_entry is entry
                and workspace_stack.currentWidget() is workspace_widgets["stock_research"]
                and product_shell._detail_origin == origin_route
                and workspace.content_stack.currentWidget() is visible_page
                and workspace.report_tabs.currentWidget() is report_page
                and workspace.price_research_view is price_page
                and (
                    entry.kind != "report"
                    or getattr(
                        getattr(
                            workspace.saved_report_view,
                            "_saved_projection_snapshot",
                            None,
                        ),
                        "canonical_json",
                        None,
                    )
                    == entry.reference.snapshot.canonical_json
                )
            ):
                view_state = self.timeline_detail_view_state
                product_shell.activate_route(origin_route, preserve_view_state=True)
                if (
                    origin_route == "journal"
                    and view_state is not None
                    and view_state[0] is entry
                ):
                    host.get_research_timeline_view().restore_view_state(view_state)
                self.timeline_detail_view_state = None
                self.timeline_detail_entry = None

        host.verify_timeline_entry(entry, apply)
        return True

    def return_from_latest_historical_research(
        self, host: NavigationReturnHostPort
    ) -> bool:
        """返回明確保存的歷史頁，重核原來源；晚到回傳不得覆蓋新查詢。"""

        frame = self.historical_research_return
        if not isinstance(frame, _HistoricalResearchReturn):
            return False
        workspace = host.get_stock_research_workspace()
        product_shell = host.get_product_shell()

        def current() -> bool:
            workspace_stack = host.get_workspace_stack()
            workspace_widgets = host.get_workspace_widgets()
            return (
                not host.is_shutdown_requested()
                and self.historical_research_return is frame
                and workspace_stack.currentWidget() is workspace_widgets["stock_research"]
                and workspace.content_stack.currentWidget() is workspace.general_report_page
                and workspace.report_tabs.currentWidget() is workspace.report_view
                and workspace.report_view.context == frame.latest_context
                and product_shell._detail_origin == frame.origin_route
            )

        if not current():
            self.historical_research_return = None
            return False

        def apply(_result: object) -> None:
            if current() and workspace.restore_historical_view(frame.token):
                self.complete_historical_return(frame)
                product_shell.set_detail_origin(frame.origin_route)

        if frame.timeline_entry is not None:
            host.verify_timeline_entry(frame.timeline_entry, apply)
        else:

            def read_origin(cancel_callback=None) -> object:
                snapshot = getattr(frame.token, "saved_snapshot", None)
                if snapshot is not None:
                    from app_module.stock_research_report_snapshot_codec import (
                        read_stock_research_report_projection_snapshot,
                    )

                    return read_stock_research_report_projection_snapshot(
                        snapshot.canonical_json,
                        expected_identity_sha256=snapshot.identity_sha256,
                    )
                selection = getattr(frame.token, "price_selection", None)
                if selection is None:
                    raise ValueError("歷史回訪缺少精確來源")
                from app_module.daily_market_technical_universe_price_comparison_v1 import (
                    read_daily_market_technical_universe_price_selections_v1,
                )

                return read_daily_market_technical_universe_price_selections_v1(
                    (selection,), cancel_callback=cancel_callback
                )

            host.start_original_verification(read_origin, (), apply)
        return True

    def return_to_research_source(
        self, host: NavigationReturnHostPort, value: object
    ) -> None:
        """由 status strip 返回建立目前上下文的頁面並定位原股票。"""

        context: ResearchStockContextDTO | None = None
        if isinstance(value, ResearchSessionSnapshotDTO):
            context = value.stock_context
        else:
            context = host.coerce_stock_research_context(value)
        if context is not None and context.source_kind == "broker_flow_dashboard":
            flow = host.get_smart_money_flow()
            frame = self.validate_broker_report_return(
                context,
                requested_stock_code=flow._requested_stock_code,
                dashboard_as_of_date=flow._dashboard_as_of_date,
                dashboard_period=flow._dashboard_period,
                dashboard_scope=flow._dashboard_scope,
                requested_as_of_date=flow._requested_as_of_date,
                dashboard_snapshot=flow._dashboard_snapshot,
                current_selection_row=flow.scanner_table.currentIndex().row(),
            )
            if frame is None:
                host.show_status("原分點資料或選取已改變，未改用其他來源。", 6000)
                return
            host.get_product_shell().activate_route("market", preserve_view_state=True)
            host.get_workspace_widgets()["market_explore"].select_view("flow")
            flow.page_scroll_area.verticalScrollBar().setValue(frame.scroll_position)

            def restore_flow_scroll() -> None:
                workspace_stack = host.get_workspace_stack()
                workspace_widgets = host.get_workspace_widgets()
                market_tabs = host.get_market_tabs()
                if (
                    workspace_stack.currentWidget()
                    is workspace_widgets.get("market_explore")
                    and market_tabs.currentWidget() is flow
                    and flow._dashboard_snapshot is frame.snapshot
                ):
                    flow.page_scroll_area.verticalScrollBar().setValue(
                        frame.scroll_position
                    )

            QTimer.singleShot(0, host.get_timer_owner(), restore_flow_scroll)
            self.consume_broker_report_return()
            return
        if context is None or not context.source_workspace:
            return
        if context.source_kind == "official_revenue_saved_selection":
            host.return_to_revenue_stock_research(context)
            return
        if context.source_kind == "official_price_saved_selection":
            host.return_to_composite_price_stock_research(context)
            return
        if (
            context.source_kind == "scheduled_recommendation"
            and context.source_workspace == "workbench"
        ):
            workbench = host.get_workbench_view()
            daily = getattr(workbench, "_daily_investment_evidence", None)
            selector = getattr(workbench, "daily_candidate_selector", None)
            openable = getattr(workbench, "_daily_candidate_selection_is_openable", None)
            if (
                daily is None
                or not callable(openable)
                or not openable()
                or selector is None
                or selector.currentData() != context.stock_code
                or daily.candidate_result_id != context.result_id
                or (daily.candidate_source_id or daily.candidate_result_id or "")
                != context.source_id
                or (daily.candidate_source_snapshot_id or "")
                != context.source_snapshot_id
                or daily.decision_date != context.decision_date
                or not (daily.candidate_data_date or "").strip()
                or (daily.candidate_data_date or "") != context.data_date
            ):
                host.show_status(
                    "首頁原候選已改變或不可讀；未改選其他結果，請回首頁重新明選。", 10000
                )
                return
            host.select_main_workspace("workbench")
            return
        if context.source_kind == "industry_theme_snapshot":
            view = host.get_industry_theme_map_view()
            if host.current_theme_member_navigation(context) is None:
                host.show_status("原題材版本已變動或不可用；未以新版本替代原研究。")
                return
            host.select_main_workspace("market_explore")
            host.get_market_tabs().setCurrentWidget(view)
            restore_scroll = getattr(view, "restore_saved_scroll_position", None)
            if callable(restore_scroll):
                restore_scroll()
            return
        if (
            context.source_kind == "daily_market_research_snapshot"
            and context.source_workspace == "market_explore"
        ):
            view = host.get_daily_market_cohort_view()
            tabs = host.get_market_tabs()
            restore = getattr(view, "restore_member_selection", None)
            original = self.daily_market_cohort_origin
            restore_context = context
            # 報告讀取會先清除資料日，再由同一 pinned artifact 回填；
            # 空白時只可用開啟當下的原 context 重核盤勢列，不猜新日期。
            if (
                not context.data_date
                and type(original) is ResearchStockContextDTO
                and dataclass_replace(context, data_date=original.data_date) == original
            ):
                restore_context = original
            if (
                view is None
                or tabs is None
                or tabs.indexOf(view) < 0
                or not callable(restore)
                or not restore(restore_context)
            ):
                host.show_status(
                    "原研究母體快照、股票或日期已變動；未切換到其他清單或同股結果。"
                )
                return
            host.select_main_workspace("market_explore")
            tabs.setCurrentWidget(view)
            return
        if context.source_kind == "technical_price_saved_source":
            workspace = host.get_stock_research_workspace()
            detail = getattr(workspace, "price_research_view", None)
            if (
                detail is not None
                and workspace.price_research_context == context
                and detail._origin_selection is not None
            ):
                host.return_from_price_stock_research(detail._origin_selection)
            else:
                host.show_status(
                    "原價格來源身份不可用；請重新核驗原收藏，未改用其他股票來源。"
                )
            return
        if context.source_kind == "personal_h20_research_bookmark":
            origin = host.personal_h20_bookmark_origin_for_context(context)
            controls = getattr(
                host.get_watchlist_view(), "personal_h20_bookmark_controls", None
            )
            if origin is None or controls is None:
                host.show_status("原 H20 收藏身份無法定位；未選取同股其他收藏。")
                return
            host.select_main_workspace("watchlist")
            if controls._worker is None:
                controls.refresh_bookmarks()
            restored = controls.restore_selection(origin[1].bookmark.bookmark_id)
            if restored == "queued":
                host.show_status("正在重新整理收藏，完成後核對原 H20 收藏選取。")
            elif restored != "selected":
                host.show_status("原 H20 收藏已缺漏或衝突；未用同股其他來源替代。")
            return
        if context.source_kind == "personal_h20_saved_cohort":
            origin = host.get_personal_h20_research_origin()
            if origin is None or origin[0] != context:
                host.show_status("原模型選取身份不可用；不以股票字串返回其他名單。")
                return
            # 返回已帶精確選取，避免 tab 自動刷新先排另一個完整來源重讀。
            shell = host.get_product_shell()
            if shell is not None:
                shell.activate_route("ml", preserve_view_state=True)
            else:
                host.select_main_workspace("recommendation")
            tabs = host.get_recommendation_view().result_source_tabs
            with QSignalBlocker(tabs):
                tabs.setCurrentWidget(host.get_personal_h20_research_panel())
                adapter = host.get_unified_screener_workspace()
                if adapter is not None:
                    adapter.set_ml_mode(True)
            if not host.return_to_verified_personal_h20_view(context):
                host.refresh_personal_h20_cohort(origin[1])
            return
        host.select_main_workspace(context.source_workspace)
        if context.source_workspace == "recommendation":
            view = host.get_recommendation_view()
        elif context.source_workspace == "watchlist":
            view = host.get_watchlist_view()
        elif context.source_workspace == "portfolio":
            view = host.get_portfolio_view()
        elif context.source_workspace == "market_explore":
            host.open_workbench_market_explore()
            view = None
        else:
            view = None
        if context.rank_context is not None and context.source_workspace == "watchlist":
            restore = getattr(view, "restore_research_bookmark_stock", None)
            selected = bool(restore(context)) if callable(restore) else False
            if not selected:
                host.show_status(
                    "原排名收藏來源 ID 或 hash 無法精確返回；未用同股其他收藏替代。"
                )
            return
        if (
            context.rank_context is not None
            and context.source_workspace == "recommendation"
        ):
            restore = getattr(view, "restore_research_snapshot_stock", None)
            selected = (
                bool(
                    restore(
                        context.stock_code,
                        manifest_sha256=context.rank_context.parent_snapshot_hash,
                    )
                )
                if callable(restore)
                else False
            )
            if not selected:
                host.show_status(
                    "原排名父快照已變動或目前來源無法定位；未切換到其他模式或最新結果。"
                )
            return
        if context.source_kind == "daily_market_research_snapshot":
            if context.source_workspace == "watchlist":
                restore = getattr(view, "restore_research_bookmark_stock", None)
                selected = bool(restore(context)) if callable(restore) else False
            else:
                restore = getattr(view, "restore_research_snapshot_stock", None)
                selected = (
                    bool(
                        restore(
                            context.stock_code,
                            manifest_sha256=context.source_snapshot_hash,
                        )
                    )
                    if callable(restore)
                    else False
                )
            if not selected:
                host.show_status(
                    "原每日研究快照已變動或股票不在目前清單；請核對來源，不能用同股替代原結果。"
                )
            return
        if (
            context.source_kind == "paper_portfolio_snapshot"
            and context.source_workspace == "portfolio"
        ):
            paper_state = self.validate_paper_stock_origin(context)
            restore_state = getattr(
                host.get_portfolio_view(), "restore_origin_state", None
            )
            if (
                paper_state is None
                or not callable(restore_state)
                or not restore_state(paper_state)
            ):
                host.show_status(
                    "原 Paper 模擬帳選取或快照已改變，未改選真實帳本或他列。", 6000
                )
                return
            self.consume_paper_stock_origin()
            host.get_product_shell().activate_route("paper", preserve_view_state=True)
            return
        if context.source_kind == "portfolio_research_scenario":
            panel = getattr(view, "portfolio_research_scenario_widget", None)
            restore = getattr(panel, "restore_artifact", None)
            if not callable(restore) or not restore(
                context.source_snapshot_id, context.stock_code
            ):
                host.show_status("原配置研究封存已更換或無法定位；未以其他帳本同股替代。")
            return
        selector = getattr(view, "select_stock", None)
        if callable(selector):
            selected = bool(selector(context.stock_code, context.result_id or None))
            if (
                not selected
                and context.source_workspace == "portfolio"
                and context.result_id
            ):
                host.show_research_return_failure(context)


class _StubBackedNavigationReturnCoordinator(NavigationReturnCoordinator):
    """供以 SimpleNamespace 等測試 stub 直接呼叫 MainWindow unbound 方法時雙向同步屬性。"""

    _ATTR_MAP: dict[str, str] = {
        "historical_research_return": "_historical_research_return",
        "broker_origin": "_broker_origin",
        "broker_report_return": "_broker_report_return",
        "portfolio_timeline_origin": "_portfolio_timeline_origin",
        "timeline_detail_entry": "_timeline_detail_entry",
        "timeline_detail_view_state": "_timeline_detail_view_state",
        "timeline_pending_price_entry": "_timeline_pending_price_entry",
        "daily_market_cohort_origin": "_daily_market_cohort_origin",
        "paper_stock_research_origin": "_paper_stock_research_origin",
        "opening_broker_origin": "_opening_broker_origin",
        "returning_from_broker": "_returning_from_broker",
        "opening_portfolio_timeline": "_opening_portfolio_timeline",
        "returning_from_portfolio_timeline": "_returning_from_portfolio_timeline",
    }

    def __init__(self, stub: Any) -> None:
        object.__setattr__(self, "_stub", stub)
        object.__setattr__(self, "_verification_generation", 0)

    def __getattribute__(self, name: str) -> Any:
        attr_map = _StubBackedNavigationReturnCoordinator._ATTR_MAP
        if name in attr_map:
            stub = object.__getattribute__(self, "_stub")
            default: Any = False if name.startswith(("opening_", "returning_")) else None
            return getattr(stub, attr_map[name], default)
        return object.__getattribute__(self, name)

    def __setattr__(self, name: str, value: Any) -> None:
        attr_map = _StubBackedNavigationReturnCoordinator._ATTR_MAP
        if name in attr_map:
            stub = object.__getattribute__(self, "_stub")
            setattr(stub, attr_map[name], value)
            return
        object.__setattr__(self, name, value)
