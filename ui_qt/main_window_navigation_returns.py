"""MainWindow 跨頁導航來源、返回狀態與失效守衛協調器（無 ui_qt.main 反向依賴）。"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any

from app_module.research_session import ResearchStockContextDTO
from ui_qt.main_window_coordinator import PRODUCT_ROUTES

if TYPE_CHECKING:
    from app_module.research_timeline_service import ResearchTimelineEntry
    from app_module.theme_member_navigation import ThemeMemberNavigation
    from ui_qt.views.stock_research_workspace import HistoricalResearchViewToken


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
    """集中管理歷史／保存報告、券商、持倉時間線與跨頁失效的來源返回狀態。"""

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
