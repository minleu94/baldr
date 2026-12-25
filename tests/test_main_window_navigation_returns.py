"""驗證 NavigationReturnCoordinator 的來源返回、跨頁失效、過期回呼丟棄與舊入口相容性。"""

from __future__ import annotations

from datetime import date
import subprocess
import sys

from app_module.research_session import ResearchStockContextDTO


def test_navigation_returns_has_no_reverse_import_of_main() -> None:
    code = (
        "import sys; "
        "import ui_qt.main_window_navigation_returns as mod; "
        "assert 'ui_qt.main' not in sys.modules; "
        "assert hasattr(mod, 'NavigationReturnCoordinator')"
    )
    completed = subprocess.run(
        [sys.executable, "-c", code],
        capture_output=True,
        text=True,
        check=False,
    )
    assert completed.returncode == 0, completed.stderr or completed.stdout


def test_navigation_returns_old_and_new_dataclasses_identical() -> None:
    from ui_qt import main as main_mod
    from ui_qt import main_window_navigation_returns as nav_mod

    assert main_mod._HistoricalResearchReturn is nav_mod._HistoricalResearchReturn
    assert main_mod._BrokerOrigin is nav_mod._BrokerOrigin
    assert main_mod._PortfolioTimelineOrigin is nav_mod._PortfolioTimelineOrigin
    assert main_mod._BrokerReportReturn is nav_mod._BrokerReportReturn


def test_navigation_return_invalidation_and_broker_report_validation() -> None:
    from ui_qt.main_window_navigation_returns import (
        NavigationReturnCoordinator,
        _BrokerOrigin,
        _BrokerReportReturn,
        _PortfolioTimelineOrigin,
    )

    coord = NavigationReturnCoordinator()
    cleared = {"broker": 0, "timeline": 0}

    coord.broker_origin = _BrokerOrigin(route="positions", workspace_key="portfolio", portfolio_state={"account_kind": "paper"})
    assert coord.broker_origin.return_label("2330") == "Paper 模擬帳 · 2330"

    coord.portfolio_timeline_origin = _PortfolioTimelineOrigin(
        route="positions", stock_code="2330", portfolio_state={"account_kind": "manual"}
    )
    assert coord.portfolio_timeline_origin.return_label() == "手動登錄帳 · 2330"

    # Staying inside flow keeps broker_origin, leaving timeline clears timeline origin
    coord.invalidate_stale_origins_on_navigation(
        in_flow=True,
        in_timeline=False,
        on_broker_cleared=lambda: cleared.__setitem__("broker", cleared["broker"] + 1),
        on_timeline_cleared=lambda: cleared.__setitem__("timeline", cleared["timeline"] + 1),
    )
    assert coord.broker_origin is not None
    assert coord.portfolio_timeline_origin is None
    assert cleared == {"broker": 0, "timeline": 1}

    # Leaving flow clears broker_origin
    coord.invalidate_stale_origins_on_navigation(
        in_flow=False,
        in_timeline=False,
        on_broker_cleared=lambda: cleared.__setitem__("broker", cleared["broker"] + 1),
    )
    assert coord.broker_origin is None
    assert cleared["broker"] == 1

    # Broker report return validation & stale snapshot rejection
    snap = object()
    coord.broker_report_return = _BrokerReportReturn(
        stock_code="2330",
        data_date="2026-09-14",
        period="5d",
        scope="all",
        requested_date=None,
        snapshot=snap,
        selection=2,
        scroll_position=120,
    )
    ctx = ResearchStockContextDTO(stock_code="2330", data_date="2026-09-14", source_kind="broker_flow_dashboard")
    matched = coord.validate_broker_report_return(
        ctx,
        requested_stock_code="2330",
        dashboard_as_of_date=date(2026, 9, 14),
        dashboard_period="5d",
        dashboard_scope="all",
        requested_as_of_date=None,
        dashboard_snapshot=snap,
        current_selection_row=2,
    )
    assert matched is coord.broker_report_return

    # Selection changed -> rejected
    assert (
        coord.validate_broker_report_return(
            ctx,
            requested_stock_code="2330",
            dashboard_as_of_date=date(2026, 9, 14),
            dashboard_period="5d",
            dashboard_scope="all",
            requested_as_of_date=None,
            dashboard_snapshot=snap,
            current_selection_row=3,
        )
        is None
    )

    # Stale verification generation discarded
    g1 = coord.next_verification_generation()
    g2 = coord.next_verification_generation()
    assert not coord.is_current_verification(g1)
    assert coord.is_current_verification(g2)


def test_navigation_coordinator_portfolio_timeline_round_trip() -> None:
    from types import SimpleNamespace
    from ui_qt.main_window_navigation_returns import (
        NavigationReturnCoordinator,
        NavigationReturnHostPort,
    )

    coord = NavigationReturnCoordinator()
    routes: list[tuple[str, bool]] = []
    restored_states: list[dict[str, object]] = []
    return_badges: list[tuple[bool, str]] = []
    statuses: list[str] = []

    portfolio = SimpleNamespace(
        capture_origin_state=lambda: {"section": "paper", "account_kind": "paper", "row": 1},
        restore_origin_state=lambda state: (restored_states.append(state) or True),
    )
    timeline = SimpleNamespace(
        open_for_stock=lambda code: code == "2330",
        set_return_available=lambda available, label="": return_badges.append((available, label)),
    )
    shell = SimpleNamespace(
        route_id="paper",
        activate_route=lambda route, preserve_view_state=False: routes.append((route, preserve_view_state)),
    )

    host = NavigationReturnHostPort(
        get_workspace_stack=lambda: None,
        get_workspace_widgets=lambda: {},
        get_market_tabs=lambda: None,
        get_smart_money_flow=lambda: None,
        get_industry_theme_map_view=lambda: None,
        get_realtime_market_view=lambda: None,
        get_portfolio_view=lambda: portfolio,
        get_stock_research_workspace=lambda: None,
        get_research_timeline_view=lambda: timeline,
        get_workbench_view=lambda: None,
        get_daily_market_cohort_view=lambda: None,
        get_watchlist_view=lambda: None,
        get_recommendation_view=lambda: None,
        get_personal_h20_research_panel=lambda: None,
        get_unified_screener_workspace=lambda: None,
        get_product_shell=lambda: shell,
        get_timer_owner=lambda: None,
        is_shutdown_requested=lambda: False,
        show_status=lambda msg, _t=0: statuses.append(msg),
        broker_strength_selection=lambda: None,
        select_main_workspace=lambda *a, **kw: None,
        open_workbench_market_explore=lambda: None,
        verify_timeline_entry=lambda _e, _cb: None,
        start_original_verification=lambda _fn, _a, _cb: None,
        coerce_stock_research_context=lambda _v: None,
        return_to_revenue_stock_research=lambda _c: None,
        return_to_composite_price_stock_research=lambda _c: None,
        return_from_price_stock_research=lambda _s: None,
        current_theme_member_navigation=lambda _c: None,
        personal_h20_bookmark_origin_for_context=lambda _c: None,
        get_personal_h20_research_origin=lambda: None,
        return_to_verified_personal_h20_view=lambda _c: False,
        refresh_personal_h20_cohort=lambda _s: None,
        show_research_return_failure=lambda _c: None,
    )

    coord.open_portfolio_timeline_research(host, "2330")
    assert coord.portfolio_timeline_origin is not None
    assert routes == [("journal", False)]
    assert return_badges == [(True, "Paper 模擬帳 · 2330")]

    coord.return_from_portfolio_timeline(host)
    assert coord.portfolio_timeline_origin is None
    assert routes == [("journal", False), ("paper", True)]
    assert return_badges[-1] == (False, "")
    assert len(restored_states) == 2
    assert statuses == []
