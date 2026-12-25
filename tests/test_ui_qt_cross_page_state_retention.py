"""R3 跨頁狀態保留與非同步競態驗收測試。

以黑盒觀察 UI 狀態與視窗路由為準，驗證多層跨頁來回導覽、
個股研究快取與手動重載、過期背景工作攔截、空狀態保護，
以及每次關閉流程皆能完整排空 Qt 事件與背景 TaskWorker。
"""

from __future__ import annotations

from datetime import date
from decimal import Decimal
import logging
import os
from pathlib import Path
import time
import types

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pandas as pd
from PySide6.QtWidgets import QApplication
import pytest

from app_module.application_bootstrap import _PORTABLE_KEYS
from app_module.broker_flow_dashboard_dtos import BrokerFlowDashboardSnapshot
from app_module.dtos import PortfolioDTO, PositionDTO
from app_module.research_session import ResearchStockContextDTO
from app_module.stock_research_report_dtos import StockResearchReportDTO
from app_module.user_declared_holding_research import (
    UserDeclaredHoldingRecord,
    UserDeclaredHoldingResearchRow,
)
from decision_module.flow_contracts import (
    FlowSignalDTO,
    SmartMoneySummaryDTO,
    StockFlowAggregation,
)
from tests.test_ui_qt_industry_theme_map_view import _snapshot as theme_snapshot
from tests.test_ui_qt_realtime_market import _Chart, _IndexRef, _Market
from ui_qt.main import MainWindow, _BrokerOrigin, _drain_qt_deferred_deletes
from ui_qt.models.pandas_table_model import PandasTableModel
import ui_qt.views.stock_research_report_view as report_view_module
from ui_qt.views.stock_research_report_view import StockResearchReportView
from ui_qt.workers.task_worker import running_task_workers


class _SignalStub:
    """供手動控制 worker 完成時序的輕量信號替身。"""

    def __init__(self) -> None:
        self._callbacks: list[object] = []

    def connect(self, callback) -> None:
        self._callbacks.append(callback)

    def emit(self, *args) -> None:
        for callback in list(self._callbacks):
            callback(*args)


class _ManualWorker:
    """不啟動背景執行緒，由測試手動決定何時回傳結果的 worker 替身。"""

    def __init__(self, fn, *args, **kwargs) -> None:
        self.fn = fn
        self.args = args
        self.kwargs = kwargs
        self.finished = _SignalStub()
        self.error = _SignalStub()
        self.cancelled = _SignalStub()
        self.started = _SignalStub()
        self.native_thread_finished = _SignalStub()
        self.was_started = False
        self.cancel_calls: list[tuple[bool, bool]] = []
        self._running = False

    def start(self) -> None:
        self.was_started = True
        self._running = True
        self.started.emit()

    def isRunning(self) -> bool:
        return self._running

    def cancel(self, *, cooperative: bool = True, wait: bool = False) -> None:
        self.cancel_calls.append((cooperative, wait))
        self._running = False

    def deleteLater(self) -> None:
        self._running = False

    def complete(self, result: object) -> None:
        self._running = False
        self.finished.emit(result)
        self.native_thread_finished.emit()


class _ManualWorkerFactory:
    def __init__(self) -> None:
        self.workers: list[_ManualWorker] = []

    def __call__(self, fn, *args, **kwargs) -> _ManualWorker:
        worker = _ManualWorker(fn, *args, **kwargs)
        self.workers.append(worker)
        return worker


def _app() -> QApplication:
    return QApplication.instance() or QApplication([])


def _wait_until(app: QApplication, predicate, *, timeout_s: float = 5.0) -> None:
    deadline = time.monotonic() + timeout_s
    while time.monotonic() < deadline:
        app.processEvents()
        if predicate():
            return
        time.sleep(0.01)
    assert predicate()


def _drain_events(app: QApplication, rounds: int = 8) -> None:
    for _ in range(rounds):
        app.processEvents()


def _close_fixture_file_handlers(root: Path) -> None:
    root_resolved = root.resolve()
    for logger in (logging.getLogger(), *logging.Logger.manager.loggerDict.values()):
        if not isinstance(logger, logging.Logger):
            continue
        for handler in list(logger.handlers):
            base = getattr(handler, "baseFilename", None)
            if not base:
                continue
            try:
                Path(base).resolve().relative_to(root_resolved)
            except ValueError:
                continue
            logger.removeHandler(handler)
            try:
                handler.close()
            except OSError:
                pass


def _close_main_window(app: QApplication, window: MainWindow, tmp_path: Path) -> None:
    try:
        window.close()
        deadline = time.monotonic() + 5.0
        while time.monotonic() < deadline:
            app.processEvents()
            if (
                getattr(window, "_shutdown_close_finalizing", False)
                and running_task_workers() == ()
            ):
                break
            time.sleep(0.01)
        _drain_qt_deferred_deletes(app, (window,))
        _drain_events(app, rounds=10)
    finally:
        _close_fixture_file_handlers(tmp_path)


def _setup_isolated_env(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    *,
    include_personal_watchlist: bool = True,
) -> None:
    import json

    for key in _PORTABLE_KEYS:
        monkeypatch.delenv(key, raising=False)

    data_root = tmp_path / "data"
    output_root = tmp_path / "output"
    personal_data = tmp_path / "personal"
    for directory in (
        data_root,
        output_root,
        personal_data,
        data_root / "sqlite",
        data_root / "meta_data",
        data_root / "_test" / "meta_data",
        output_root / "_test" / "theme_research_snapshots",
    ):
        directory.mkdir(parents=True, exist_ok=True)

    (data_root / "meta_data" / "companies.csv").write_text(
        "stock_id,stock_name,market\n2330,台積電,TWSE\n2317,鴻海,TWSE\n2454,聯發科,TWSE\n",
        encoding="utf-8",
    )
    (data_root / "_test" / "meta_data" / "companies.csv").write_text(
        "stock_id,stock_name,industry_category\n2330,台積電,半導體業\n2317,鴻海,電子代工\n2454,聯發科,半導體業\n",
        encoding="utf-8-sig",
    )
    watchlist_source = tmp_path / "watchlist.json"
    watchlist_source.write_text(
        json.dumps(
            {
                "version": 1,
                "name": "isolated",
                "description": "",
                "created_at": "2025-12-10T00:00:00+08:00",
                "updated_at": "2025-12-10T00:00:00+08:00",
                "items": [],
            }
        ),
        encoding="utf-8",
    )

    env_map = {
        "PROFILE": "test",
        "DATA_ROOT": str(data_root),
        "OUTPUT_ROOT": str(output_root),
        "PERSONAL_JOURNAL_ROOT": str(personal_data),
        "PERSONAL_JOURNAL_MODE": "personal",
        "PERSONAL_STORE_ROOT": str(personal_data),
        "PERSONAL_STORE_MODE": "personal",
        "BALDR_CONFIG": str(tmp_path / "settings.json"),
        "RUNTIME_STATE_ROOT": str(tmp_path / "runtime"),
        "RESEARCH_STATE_ROOT": str(tmp_path / "research"),
        "OFFICIAL_CALENDAR_CACHE_PATH": str(tmp_path / "calendar"),
    }
    if include_personal_watchlist:
        env_map["PERSONAL_DATA_ROOT"] = str(personal_data)
        env_map["PERSONAL_WATCHLIST_SOURCE"] = str(watchlist_source)
    for name, value in env_map.items():
        monkeypatch.setenv(name, value)


def _create_isolated_main_window(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    *,
    include_personal_watchlist: bool = True,
):
    _setup_isolated_env(
        monkeypatch,
        tmp_path,
        include_personal_watchlist=include_personal_watchlist,
    )

    import ui_qt.views.smart_money.smart_money_flow_view as flow_mod

    monkeypatch.setattr("ui_qt.views.realtime_market_view.RealtimeMarketService", _Market)
    monkeypatch.setattr("ui_qt.views.realtime_market_view.MarketIndexReferenceService", _IndexRef)
    monkeypatch.setattr("ui_qt.widgets.realtime_minute_chart.RealtimeMinuteChart", _Chart)
    monkeypatch.setattr(
        "ui_qt.views.industry_theme_map_view.IndustryThemeMapView.load_latest_snapshot",
        lambda self: False,
    )

    flow_worker_factory = _ManualWorkerFactory()
    monkeypatch.setattr(flow_mod, "TaskWorker", flow_worker_factory)

    app = _app()
    window = MainWindow()
    window.resize(1280, 820)
    window.show()
    _wait_until(app, lambda: running_task_workers() == (), timeout_s=6.0)
    monkeypatch.setattr(
        window.stock_research_workspace.report_view,
        "_load_stock",
        lambda *_args, **_kwargs: None,
    )
    _drain_events(app, rounds=6)
    return app, window, flow_worker_factory, tmp_path


@pytest.fixture
def isolated_main_window(monkeypatch: pytest.MonkeyPatch, tmp_path: Path):
    """建立完全隔離於正式磁碟路徑的 MainWindow，並在結束時斷言無殘留 worker。"""
    app, window, flow_worker_factory, root = _create_isolated_main_window(
        monkeypatch, tmp_path, include_personal_watchlist=True
    )
    try:
        yield app, window, flow_worker_factory, root
    finally:
        window.smart_money_flow._workers.clear()
        window.smart_money_flow._retired_workers.clear()
        _close_main_window(app, window, root)
        _drain_events(app, rounds=6)
        assert running_task_workers() == ()


@pytest.fixture
def isolated_main_window_writable_watchlist(monkeypatch: pytest.MonkeyPatch, tmp_path: Path):
    """在暫存 OUTPUT_ROOT 下建立可寫入自選清單的隔離 MainWindow。"""
    app, window, flow_worker_factory, root = _create_isolated_main_window(
        monkeypatch, tmp_path, include_personal_watchlist=False
    )
    try:
        yield app, window, flow_worker_factory, root
    finally:
        window.smart_money_flow._workers.clear()
        window.smart_money_flow._retired_workers.clear()
        _close_main_window(app, window, root)
        _drain_events(app, rounds=6)
        assert running_task_workers() == ()


def _sample_flow_snapshot(stock_code: str, as_of_day: date = date(2025, 12, 10)) -> BrokerFlowDashboardSnapshot:
    aggregation = StockFlowAggregation(
        stock_code=stock_code,
        stock_name="台積電" if stock_code == "2330" else stock_code,
        total_buy_qty=120,
        total_net_qty=80,
        lots_coverage_ratio=Decimal("1"),
    )
    signal = FlowSignalDTO(
        stock_code=stock_code,
        stock_name="台積電" if stock_code == "2330" else stock_code,
        aggregation=aggregation,
    )
    return BrokerFlowDashboardSnapshot(
        as_of_date=as_of_day,
        period="5d",
        top_signals=(signal,),
        bottom_signals=(),
        summary=SmartMoneySummaryDTO(),
        semantics_by_code={},
        tracked_branches=(("branch-a", "Branch A"),),
        quality="observed",
        selected_trading_dates=(as_of_day,),
        source_event_row_count=1,
        source_stock_count=1,
        source_branch_count=1,
    )


def _sample_report(stock_code: str, *, summary_note: str = "") -> StockResearchReportDTO:
    return StockResearchReportDTO(
        stock_code=stock_code,
        stock_name="台積電" if stock_code == "2330" else "鴻海",
        as_of="2025-12-10",
        attention_reasons=(summary_note or f"{stock_code} 研究摘要（2025-12-10）",),
    )


def _seed_portfolio_manual(window: MainWindow) -> PositionDTO:
    pv = window.portfolio_view
    window.product_shell.activate_route("positions", preserve_view_state=True)
    app = _app()
    _drain_events(app)
    _wait_until(app, lambda: running_task_workers() == ())
    _drain_events(app)
    pos_1 = PositionDTO(
        position_id="pos_manual_2317",
        portfolio_id="default",
        stock_code="2317",
        stock_name="鴻海",
        quantity=1000.0,
        average_cost=180.0,
        invested_amount=180000.0,
        opened_at="2025-11-05",
        last_trade_date="2025-11-05",
        current_price=190.0,
        unrealized_pnl=10000.0,
        unrealized_pnl_pct=0.0556,
        quote_data_date="2025-12-10",
        quote_freshness_status="current",
    )
    pos_target = PositionDTO(
        position_id="pos_manual_2330",
        portfolio_id="default",
        stock_code="2330",
        stock_name="台積電",
        quantity=500.0,
        average_cost=980.0,
        invested_amount=490000.0,
        opened_at="2025-11-12",
        last_trade_date="2025-11-12",
        current_price=1040.0,
        unrealized_pnl=30000.0,
        unrealized_pnl_pct=0.0612,
        quote_data_date="2025-12-10",
        quote_freshness_status="current",
    )
    extra_positions = [
        PositionDTO(
            position_id=f"pos_manual_extra_{idx}",
            portfolio_id="default",
            stock_code=f"28{idx:02d}",
            stock_name=f"金融{idx:02d}",
            quantity=1000.0,
            average_cost=30.0,
            invested_amount=30000.0,
            opened_at="2025-11-01",
            last_trade_date="2025-11-01",
            current_price=31.0,
            unrealized_pnl=1000.0,
            unrealized_pnl_pct=0.0333,
            quote_data_date="2025-12-10",
            quote_freshness_status="current",
        )
        for idx in range(18)
    ]
    all_positions = [pos_1, *extra_positions, pos_target]
    portfolio = PortfolioDTO(
        portfolio_id="default",
        portfolio_name="預設持倉",
        total_positions=len(all_positions),
        active_positions=len(all_positions),
        positions=all_positions,
        total_invested_amount=sum(p.invested_amount for p in all_positions),
    )
    pv._last_portfolio_dto = portfolio
    pv._load_positions_table(portfolio)
    pv._activate_v2_section("positions", account="manual", preferred_tab="holdings", defer_sync=True)
    frame = pv.positions_model.getDataFrame()
    target_row = next(i for i, pid in enumerate(frame["_position_id"]) if pid == pos_target.position_id)
    pv.positions_table.selectRow(target_row)
    pv._on_position_selected(pv.positions_model.index(target_row, 0))
    pv.positions_table.scrollTo(pv.positions_model.index(target_row, 0))
    return pos_target


def _seed_portfolio_user_declared(window: MainWindow) -> None:
    pv = window.portfolio_view
    ud = pv.user_declared_research_widget
    assert ud is not None
    records = []
    for idx in range(16):
        code = "2330" if idx == 12 else f"30{idx:02d}"
        hid = "ud_hold_2330" if idx == 12 else f"ud_hold_{idx:02d}"
        rev = 3 if idx == 12 else 1
        rec = UserDeclaredHoldingRecord(
            holding_id=hid,
            portfolio_id="default",
            stock_code=code,
            quantity=1000,
            declared_cost=Decimal("990.0"),
            declared_date=date(2025, 12, 1),
            notes="",
            thesis="",
            revision_id=f"rev_{hid}_{rev}",
            revision_number=rev,
            action="created" if rev == 1 else "revised",
            created_at="2025-12-01T09:00:00+08:00",
            updated_at="2025-12-01T09:00:00+08:00",
            archived=False,
            archived_at=None,
            archive_reason="",
        )
        records.append(
            UserDeclaredHoldingResearchRow(
                record=rec,
                evaluation_date=date(2025, 12, 10),
                evaluated_at="2025-12-10T15:00:00+08:00",
                research_status="ready",
                advice_action="HOLD",
                advice_reason="來源完整",
                reason_codes=(),
                market_price=Decimal("1040.0"),
                market_as_of_date=date(2025, 12, 10),
                condition_as_of_date=date(2025, 12, 10),
                declared_cost_total=Decimal("990000"),
                current_market_value=Decimal("1040000"),
                mark_to_declared_cost_delta=Decimal("50000"),
                mark_to_declared_cost_pct=Decimal("0.05"),
                realized_pnl=None,
                realized_pnl_status="unrealized",
                source_trace=(f"user_declared_holding:{hid}",),
            )
        )
    window.product_shell.activate_route("positions", preserve_view_state=True)
    ud.table_model.set_rows(records)
    pv._activate_v2_section("positions", account="user_declared", preferred_tab="declared", defer_sync=True)
    ud.holdings_table.selectRow(12)
    ud._on_row_selected(ud.table_model.index(12, 0))
    pv._sync_user_declared_research_actions()
    ud.holdings_table.scrollTo(ud.table_model.index(12, 0))


def _seed_portfolio_paper(window: MainWindow) -> None:
    pv = window.portfolio_view
    window.product_shell.activate_route("paper", preserve_view_state=True)
    app = _app()
    _drain_events(app)
    _wait_until(app, lambda: running_task_workers() == ())
    _drain_events(app)
    pv._paper_readiness = types.SimpleNamespace(
        status="ready",
        freshness_status="current",
        latest_snapshot_id="paper_snap_r3_01",
        latest_snapshot_date="2025-12-10",
        freshness_expected_date="2025-12-10",
        mark_data_freshness_status="current",
        mark_data_observed_date="2025-12-10",
        mark_price_reconciliation_status="matched",
        benchmark_observation_count=1,
        benchmark_first_date="2025-12-10",
        benchmark_latest_date="2025-12-10",
        cost_ledger_status="ready",
        cost_record_count=1,
        cost_ledger_first_date="2025-12-10",
        cost_ledger_latest_date="2025-12-10",
        weekly_report_status="ready",
        latest_positions=(),
        status_label="模擬帳已就緒",
    )
    rows = [
        {
            "證券代號": "2330" if idx == 14 else f"26{idx:02d}",
            "證券名稱": "台積電" if idx == 14 else f"模擬股{idx:02d}",
            "日期": "2025-12-10",
            "部位": 1000,
            "市值": 500000,
        }
        for idx in range(16)
    ]
    model = PandasTableModel(pd.DataFrame(rows))
    pv._set_paper_snapshot_model(model)
    pv._activate_v2_section("paper", account="paper", preferred_tab="paper", defer_sync=True)
    frame = model.getDataFrame()
    target_row = next(i for i, code in enumerate(frame["證券代號"]) if code == "2330")
    pv.paper_snapshot_table.selectRow(target_row)
    pv.paper_snapshot_table.setCurrentIndex(model.index(target_row, 0))
    pv._sync_paper_research_actions()
    pv.paper_snapshot_table.scrollTo(model.index(target_row, 0))


def test_themes_to_stock_research_to_flow_and_return_retains_version_selection_scroll_and_broker_origin(
    isolated_main_window,
) -> None:
    app, window, flow_workers, _tmp = isolated_main_window

    snapshot = theme_snapshot()
    theme_view = window.industry_theme_map_view
    window.product_shell.activate_route("themes")
    _drain_events(app)

    theme_view.set_snapshot(snapshot)
    theme_view.chain_filter.setCurrentIndex(theme_view.chain_filter.findData("科技鏈"))
    theme_view.theme_filter.setCurrentIndex(theme_view.theme_filter.findText("AI"))
    theme_view.quick_nav_members_button.click()
    theme_view.member_view_combo.setCurrentIndex(theme_view.member_view_combo.findData("table"))
    theme_view.member_table.setCurrentCell(0, 0)
    _drain_events(app)

    scroll_bar = theme_view.scroll_area.verticalScrollBar()
    if scroll_bar.maximum() > 0:
        scroll_bar.setValue(min(48, scroll_bar.maximum()))
    expected_scroll_value = scroll_bar.value()
    original_nav = theme_view.capture_selected_member_navigation()
    assert original_nav is not None
    assert original_nav.origin_stock_code == "2330"
    expected_date = original_nav.source_data_date

    # 1. themes -> stock_research
    theme_view.open_member_button.click()
    _drain_events(app)
    assert window.workspace_stack.currentWidget() is window.stock_research_workspace
    ctx = window.stock_research_workspace.report_view.context
    assert ctx is not None
    assert ctx.source_kind == "industry_theme_snapshot"
    assert ctx.source_snapshot_id == snapshot.identity_sha256
    assert ctx.stock_code == "2330"
    assert ctx.data_date == expected_date

    # 切到籌碼流向頁籤「分點明細」，作為返回後的詳細分頁基準
    window.stock_research_workspace.report_view.focus_section("flows", detail_tab="分點明細")
    _drain_events(app)
    assert window.stock_research_workspace.report_view.current_flow_detail_tab() == "分點明細"

    # 2. stock_research -> flow
    assert window.stock_research_workspace.report_view.source_broker_button.isEnabled()
    window.stock_research_workspace.report_view.source_broker_button.click()
    _drain_events(app)
    assert window.workspace_stack.currentWidget() is window.workspace_widgets["market_explore"]
    assert window.market_tabs.currentWidget() is window.smart_money_flow
    assert isinstance(window._broker_origin, _BrokerOrigin)
    assert window._broker_origin.workspace_key == "stock_research"
    assert window._broker_origin.research_origin == "themes"
    assert window._broker_origin.research_context == ctx
    assert window._broker_origin.research_detail_tab == "分點明細"

    if flow_workers.workers:
        flow_workers.workers[-1].complete(
            _sample_flow_snapshot("2330", as_of_day=date.fromisoformat(expected_date))
        )
        _drain_events(app)

    # 3. flow -> return (應回到 stock_research 且保留原題材版本與「分點明細」)
    assert window.smart_money_flow.return_source_button.isEnabled()
    window.smart_money_flow.return_source_button.click()
    _drain_events(app)
    assert window.workspace_stack.currentWidget() is window.stock_research_workspace
    assert window.stock_research_workspace.report_view.context == ctx
    assert window.stock_research_workspace.report_view.current_flow_detail_tab() == "分點明細"

    # 4. stock_research -> themes (應保留題材快照版本、篩選、2330 選列與捲軸位置)
    window.stock_research_workspace.workspace_return_button.click()
    _drain_events(app)
    assert window.workspace_stack.currentWidget() is window.workspace_widgets["market_explore"]
    assert window.market_tabs.currentWidget() is theme_view
    assert original_nav.matches(theme_view.capture_selected_member_navigation())
    assert theme_view.chain_filter.currentData() == "科技鏈"
    assert theme_view.theme_filter.currentText() == "AI"
    assert theme_view.scroll_area.verticalScrollBar().value() == expected_scroll_value


@pytest.mark.parametrize("account_kind", ["manual", "user_declared", "paper"])
def test_portfolio_to_flow_and_journal_round_trip_for_all_accounts(
    isolated_main_window,
    account_kind: str,
) -> None:
    app, window, flow_workers, _tmp = isolated_main_window
    pv = window.portfolio_view

    if account_kind == "manual":
        _seed_portfolio_manual(window)
        broker_btn = pv.inspector_broker_research_btn
        timeline_btn = pv.inspector_timeline_research_btn
        expected_route = "positions"
    elif account_kind == "user_declared":
        _seed_portfolio_user_declared(window)
        broker_btn = pv.user_declared_broker_research_btn
        timeline_btn = pv.user_declared_timeline_research_btn
        expected_route = "positions"
    else:
        _seed_portfolio_paper(window)
        broker_btn = pv.paper_broker_research_btn
        timeline_btn = pv.paper_timeline_research_btn
        expected_route = "paper"

    _drain_events(app)
    baseline_state = pv.capture_origin_state()
    assert baseline_state["account_kind"] == account_kind
    assert baseline_state["has_selection"] is True
    assert baseline_state["stock_code"] == "2330"

    # Journey A: portfolio -> flow -> return
    assert broker_btn.isEnabled()
    broker_btn.click()
    _drain_events(app)
    assert window.workspace_stack.currentWidget() is window.workspace_widgets["market_explore"]
    assert window.market_tabs.currentWidget() is window.smart_money_flow
    if flow_workers.workers:
        flow_workers.workers[-1].complete(_sample_flow_snapshot("2330"))
        _drain_events(app)

    assert window.smart_money_flow.return_source_button.isEnabled()
    window.smart_money_flow.return_source_button.click()
    _drain_events(app)
    assert window.workspace_stack.currentWidget() is pv
    assert window.product_shell.route_id == expected_route
    restored_after_flow = pv.capture_origin_state()
    assert restored_after_flow["account_kind"] == account_kind
    assert restored_after_flow["subtab"] == baseline_state["subtab"]
    assert restored_after_flow["stock_code"] == "2330"
    assert restored_after_flow["scroll"] == baseline_state["scroll"]

    # Journey B: portfolio -> journal (研究時間軸) -> return
    assert timeline_btn.isEnabled()
    timeline_btn.click()
    _drain_events(app)
    assert window.product_shell.route_id == "journal"
    assert window.research_timeline_view.stock_filter.text().strip() == "2330"
    assert window.research_timeline_view.return_button.isVisible()
    assert window.research_timeline_view.return_button.isEnabled()

    window.research_timeline_view.return_button.click()
    _drain_events(app)
    assert window.workspace_stack.currentWidget() is pv
    assert window.product_shell.route_id == expected_route
    restored_after_journal = pv.capture_origin_state()
    assert restored_after_journal["account_kind"] == account_kind
    assert restored_after_journal["subtab"] == baseline_state["subtab"]
    assert restored_after_journal["stock_code"] == "2330"
    assert restored_after_journal["scroll"] == baseline_state["scroll"]


def test_screener_to_stock_research_to_watchlist_and_return(
    isolated_main_window_writable_watchlist,
) -> None:
    app, window, _flow_workers, _tmp = isolated_main_window_writable_watchlist

    # 在隔離暫存 OUTPUT_ROOT 下建立觀察清單項目，驗證 lists 選取狀態在返回後不丟失
    window.watchlist_service.add_stocks(
        [{"stock_code": "2317", "stock_name": "鴻海"}, {"stock_code": "2330", "stock_name": "台積電"}],
        source="manual",
        watchlist_id="default",
    )
    window.watchlist_view.refresh_all_async()
    _wait_until(app, lambda: running_task_workers() == (), timeout_s=4.0)

    # 1. screener (推薦篩選) -> stock_research
    window.product_shell.activate_route("screener")
    _drain_events(app)

    screener_ctx = ResearchStockContextDTO(
        stock_code="2330",
        stock_name="台積電",
        decision_date="2025-12-10",
        data_date="2025-12-10",
        source_kind="explicit_latest_stock_research",
        source_label="推薦篩選研究",
        source_workspace="recommendation",
    )
    window.recommendation_view.stockResearchRequested.emit(screener_ctx)
    _drain_events(app)
    assert window.workspace_stack.currentWidget() is window.stock_research_workspace
    assert window.stock_research_workspace.report_view.context == screener_ctx

    # 從個股研究返回原推薦篩選頁
    window.stock_research_workspace.workspaceReturnRequested.emit()
    _drain_events(app)
    assert window.workspace_stack.currentWidget() is window.recommendation_view

    # 2. 切至 lists (watchlist) 選股 -> stock_research -> return lists
    window.product_shell.activate_route("lists")
    _drain_events(app)
    assert window.watchlist_view.select_stock("2330") is True

    wl_ctx = ResearchStockContextDTO(
        stock_code="2330",
        stock_name="台積電",
        source_kind="watchlist_current_stock_research",
        source_label="觀察清單現況研究",
        source_workspace="watchlist",
    )
    window.watchlist_view.stockResearchRequested.emit(wl_ctx)
    _drain_events(app)
    assert window.workspace_stack.currentWidget() is window.stock_research_workspace
    assert window.stock_research_workspace.report_view.context == wl_ctx

    window.stock_research_workspace.workspaceReturnRequested.emit()
    _drain_events(app)
    assert window.workspace_stack.currentWidget() is window.watchlist_view
    assert window.watchlist_view.stocks_table.currentIndex().isValid()


def test_strategies_to_backtests_to_performance_to_backtests_retains_draft_and_run_identity(
    isolated_main_window,
) -> None:
    app, window, _flow_workers, _tmp = isolated_main_window
    backtest_view = window.backtest_view
    layout = window.backtest_product_layout

    # 1. strategies -> backtests（從策略庫套用保存參數草稿）
    window.product_shell.activate_route("strategies")
    _drain_events(app)

    strategy_id = str(backtest_view.strategy_combo.itemData(0) or "momentum")
    idx = backtest_view.strategy_combo.findData(strategy_id)
    if idx >= 0:
        backtest_view.strategy_combo.setCurrentIndex(idx)
        backtest_view._on_strategy_changed()
    _desc, definitions = backtest_view._strategy_form_metadata(strategy_id)
    current_params = backtest_view._get_strategy_params()
    draft_params = {
        key: (
            current_params[key]
            if key in current_params
            else (
                desc.get("default", desc.get("choices", [None])[0])
                if isinstance(desc, dict)
                else desc
            )
        )
        for key, desc in definitions.items()
    }
    window.strategy_library_view.savedParametersSelected.emit(
        strategy_id,
        "v1",
        "saved_draft_r3_01",
        draft_params,
    )
    _drain_events(app)
    assert window.workspace_stack.currentWidget() is backtest_view
    assert window.product_shell.route_id == "backtests"

    # 修改參數草稿與設定已選回測 run_id，再切去績效頁後切回
    backtest_view.stock_code_input.setText("2330")
    backtest_view.capital_input.setValue(2500000)
    backtest_view.fee_bps_input.setValue(18.5)
    backtest_view.current_run_id = "run_r3_retained_001"
    saved_label_before = backtest_view.saved_parameter_source_label.text()

    # 2. backtests -> performance
    window._open_backtest_comparison_basket("run_r3_retained_001")
    _drain_events(app)
    assert window.product_shell.route_id == "performance"
    assert layout._workspace_section == "performance"

    # 3. performance -> backtests（必須保留參數草稿與 selected run identity）
    window.product_shell.activate_route("backtests")
    _drain_events(app)
    assert window.product_shell.route_id == "backtests"
    assert layout._workspace_section == "backtests"
    assert backtest_view.stock_code_input.text() == "2330"
    assert backtest_view.capital_input.value() == 2500000
    assert backtest_view.fee_bps_input.value() == pytest.approx(18.5)
    assert backtest_view.current_run_id == "run_r3_retained_001"
    assert backtest_view.saved_parameter_source_label.text() == saved_label_before


def test_stock_research_cache_manual_reload_stale_worker_rejection_and_empty_states(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    app = _app()
    worker_factory = _ManualWorkerFactory()
    monkeypatch.setattr("ui_qt.views.stock_research.report_loader.TaskWorker", worker_factory)

    class _DummyResearchService:
        def load_report(self, *_args, **_kwargs):
            raise AssertionError("應只由 ManualWorker 模擬回傳，不得同步呼叫")

    view = StockResearchReportView(_DummyResearchService())
    view.resize(960, 720)
    view.show()
    _drain_events(app)

    try:
        # 1. 空狀態驗證：未載入任何個股前不崩潰且不允許誤導性分點切換
        assert view.context is None
        assert view.source_broker_button.isEnabled() is False

        # 2. 載入 A (2330)
        ctx_a = ResearchStockContextDTO(
            stock_code="2330",
            stock_name="台積電",
            source_kind="explicit_latest_stock_research",
            source_label="一般個股研究",
            source_workspace="stock_research",
        )
        view.set_context(ctx_a)
        assert len(worker_factory.workers) == 1
        worker_a = worker_factory.workers[0]
        report_a_v1 = _sample_report("2330", summary_note="2330 第一版報告")
        worker_a.complete(report_a_v1)
        _drain_events(app)
        assert view._loaded_report is report_a_v1

        # 3. 切到 B (2317) 並啟動延遲舊 worker 測試：先開 B 再模擬 B 完成，不讓舊 worker 覆寫
        ctx_b = ResearchStockContextDTO(
            stock_code="2317",
            stock_name="鴻海",
            source_kind="explicit_latest_stock_research",
            source_label="一般個股研究",
            source_workspace="stock_research",
        )
        view.set_context(ctx_b)
        assert len(worker_factory.workers) == 2
        worker_b = worker_factory.workers[1]
        report_b = _sample_report("2317", summary_note="2317 報告")
        worker_b.complete(report_b)
        _drain_events(app)
        assert view._loaded_report is report_b

        # 4. A -> B -> A 快取命中：應直接使用快取，不再新增 worker
        view.set_context(ctx_a)
        _drain_events(app)
        assert len(worker_factory.workers) == 2
        assert view._loaded_report is report_a_v1

        # 5. 手動重載：必須略過快取，啟動新 worker 更新為新版報告
        view._reload()
        assert len(worker_factory.workers) == 3
        worker_a_reload = worker_factory.workers[2]

        # 模擬延遲舊 worker (例如中途切走至 2454 後舊請求才回來) 被拒收
        ctx_c = ResearchStockContextDTO(
            stock_code="2454",
            stock_name="聯發科",
            source_kind="explicit_latest_stock_research",
            source_label="一般個股研究",
            source_workspace="stock_research",
        )
        view.set_context(ctx_c)
        assert len(worker_factory.workers) == 4
        worker_c = worker_factory.workers[3]
        report_c = _sample_report("2454", summary_note="2454 新報告")
        worker_c.complete(report_c)
        _drain_events(app)
        assert view._loaded_report is report_c

        # 過期的 worker_a_reload 回傳必須被 generation/context 檢查完全忽略
        report_a_stale = _sample_report("2330", summary_note="2330 過期遲到結果")
        worker_a_reload.complete(report_a_stale)
        _drain_events(app)
        assert view.context is not None
        assert view.context.stock_code == "2454"
        assert view._loaded_report is report_c
    finally:
        view.close()
        _drain_qt_deferred_deletes(app, (view,))
        _drain_events(app, rounds=6)
        assert running_task_workers() == ()
