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
