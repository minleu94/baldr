"""M3/R2 深化跨頁連結驗收測試。

以黑盒驗證為主，涵蓋：
1. PortfolioView（manual / user_declared / paper）分點與研究時間軸訊號、
   空白資料日安全正規化、畸形日期字串 fail-closed 拒收，以及來源異動時拒絕還原。
2. StockResearchWorkspace / StockResearchReportView <-> SmartMoneyFlowView 雙向連動、
   broker_flow_dashboard 自動聚焦「flows」與「分點明細」，及無日期歷史快照鎖定。
3. studio_snapshot.detail() 與 StockPreview 對 institutional_flows.available_date
   有值與為 None 時的明確 PIT 揭露（「未提供 available_date，不宣稱歷史 PIT 可用」）。
4. MainWindow.show_smart_money_flow_for_stock 於 DecisionDesk 帶入驗證快照日與返回接線。
"""

from __future__ import annotations

from datetime import date
from decimal import Decimal
import logging
import os
from pathlib import Path
import sqlite3
import time
import types

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pandas as pd
from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QApplication, QDialog, QListWidget
import pytest

from app_module.application_bootstrap import _PORTABLE_KEYS
from app_module.broker_flow_dashboard_dtos import BrokerFlowDashboardSnapshot
from app_module.dtos import PortfolioDTO, PositionDTO
from app_module.research_session import ResearchStockContextDTO
from app_module.studio_snapshot import detail as studio_detail
from app_module.user_declared_holding_research import (
    UserDeclaredHoldingRecord,
    UserDeclaredHoldingResearchReadModel,
    UserDeclaredHoldingResearchRow,
)
from decision_module.flow_contracts import (
    FlowSignalDTO,
    SmartMoneySummaryDTO,
    StockFlowAggregation,
)
from tests.test_ui_qt_realtime_market import _Chart, _IndexRef, _Market
from ui_qt.main import MainWindow, _drain_qt_deferred_deletes
from ui_qt.models.pandas_table_model import PandasTableModel
from ui_qt.widgets.research_digest import StockPreview
from ui_qt.workers.task_worker import running_task_workers


class _SignalStub:
    def __init__(self) -> None:
        self._callbacks: list[object] = []

    def connect(self, callback) -> None:
        self._callbacks.append(callback)

    def disconnect(self, callback=None) -> None:
        if callback is None:
            self._callbacks.clear()
        elif callback in self._callbacks:
            self._callbacks.remove(callback)

    def emit(self, *args) -> None:
        for callback in list(self._callbacks):
            callback(*args)


class _StoppedManualWorker:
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

    def start(self) -> None:
        self.was_started = True
        self.started.emit()

    def isRunning(self) -> bool:
        return False

    def cancel(self, *, cooperative: bool = True, wait: bool = False) -> None:
        return

    def deleteLater(self) -> None:
        return

    def complete(self, result: object) -> None:
        self.finished.emit(result)
        self.native_thread_finished.emit()


class _ManualWorkerFactory:
    def __init__(self) -> None:
        self.workers: list[_StoppedManualWorker] = []

    def __call__(self, fn, *args, **kwargs) -> _StoppedManualWorker:
        worker = _StoppedManualWorker(fn, *args, **kwargs)
        self.workers.append(worker)
        return worker


def _app() -> QApplication:
    return QApplication.instance() or QApplication([])


def _drain_events(app: QApplication, rounds: int = 8) -> None:
    for _ in range(rounds):
        app.processEvents()


def _wait_until(app: QApplication, predicate, *, timeout_s: float = 5.0) -> None:
    deadline = time.monotonic() + timeout_s
    while time.monotonic() < deadline:
        app.processEvents()
        if predicate():
            return
        time.sleep(0.01)
    assert predicate()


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


def _setup_isolated_env(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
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

    csv_content = "stock_id,stock_name,industry_category\n2330,台積電,半導體業\n2317,鴻海,電子代工\n"
    (data_root / "meta_data" / "companies.csv").write_text(csv_content, encoding="utf-8-sig")
    (data_root / "_test" / "meta_data" / "companies.csv").write_text(csv_content, encoding="utf-8-sig")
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

    for name, value in {
        "PROFILE": "test",
        "DATA_ROOT": str(data_root),
        "OUTPUT_ROOT": str(output_root),
        "PERSONAL_DATA_ROOT": str(personal_data),
        "PERSONAL_WATCHLIST_SOURCE": str(watchlist_source),
        "PERSONAL_JOURNAL_ROOT": str(personal_data),
        "PERSONAL_JOURNAL_MODE": "personal",
        "PERSONAL_STORE_ROOT": str(personal_data),
        "PERSONAL_STORE_MODE": "personal",
        "BALDR_CONFIG": str(tmp_path / "settings.json"),
        "RUNTIME_STATE_ROOT": str(tmp_path / "runtime"),
        "RESEARCH_STATE_ROOT": str(tmp_path / "research"),
        "OFFICIAL_CALENDAR_CACHE_PATH": str(tmp_path / "calendar"),
    }.items():
        monkeypatch.setenv(name, value)


@pytest.fixture
def isolated_main_window(monkeypatch: pytest.MonkeyPatch, tmp_path: Path):
    _setup_isolated_env(monkeypatch, tmp_path)

    import ui_qt.views.smart_money.smart_money_flow_view as flow_mod

    monkeypatch.setattr("ui_qt.views.realtime_market_view.RealtimeMarketService", _Market)
    monkeypatch.setattr("ui_qt.views.realtime_market_view.MarketIndexReferenceService", _IndexRef)
    monkeypatch.setattr("ui_qt.widgets.realtime_minute_chart.RealtimeMinuteChart", _Chart)
    monkeypatch.setattr(
        "ui_qt.views.industry_theme_map_view.IndustryThemeMapView.load_latest_snapshot",
        lambda self: False,
    )

    flow_workers = _ManualWorkerFactory()
    monkeypatch.setattr(flow_mod, "TaskWorker", flow_workers)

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

    try:
        yield app, window, flow_workers, tmp_path
    finally:
        try:
            window.smart_money_flow._workers.clear()
            window.smart_money_flow._retired_workers.clear()
            window.close()
            _wait_until(
                app,
                lambda: getattr(window, "_shutdown_close_finalizing", False)
                and running_task_workers() == (),
                timeout_s=5.0,
            )
            _drain_qt_deferred_deletes(app, (window,))
            _drain_events(app, rounds=8)
            assert running_task_workers() == ()
        finally:
            _close_fixture_file_handlers(tmp_path)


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


def _seed_portfolio_manual(window: MainWindow, *, with_2330: bool = True, activate_route: bool = True) -> None:
    pv = window.portfolio_view
    if activate_route:
        window.product_shell.activate_route("positions", preserve_view_state=True)
    positions = [
        PositionDTO(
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
        ),
    ]
    if with_2330:
        positions.append(
            PositionDTO(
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
        )
    portfolio = PortfolioDTO(
        portfolio_id="default",
        portfolio_name="預設持倉",
        total_positions=len(positions),
        active_positions=len(positions),
        positions=positions,
        total_invested_amount=sum(p.invested_amount for p in positions),
    )
    pv._last_portfolio_dto = portfolio
    pv._load_positions_table(portfolio)
    if activate_route:
        pv._activate_v2_section("positions", account="manual", preferred_tab="holdings", defer_sync=True)
    if with_2330:
        target_row = len(positions) - 1
        pv.positions_table.selectRow(target_row)
        pv._on_position_selected(pv.positions_model.index(target_row, 0))


def _make_user_declared_row(holding_id: str, stock_code: str, rev: int) -> UserDeclaredHoldingResearchRow:
    rec = UserDeclaredHoldingRecord(
        holding_id=holding_id,
        portfolio_id="default",
        stock_code=stock_code,
        quantity=500 if stock_code == "2330" else 1000,
        declared_cost=Decimal("990.0") if stock_code == "2330" else Decimal("185.0"),
        declared_date=date(2025, 12, 1),
        notes="",
        thesis="",
        revision_id=f"rev_{holding_id}_{rev}",
        revision_number=rev,
        action="created" if rev == 1 else "revised",
        created_at="2025-12-01T09:00:00+08:00",
        updated_at="2025-12-02T09:00:00+08:00",
        archived=False,
        archived_at=None,
        archive_reason="",
    )
    return UserDeclaredHoldingResearchRow(
        record=rec,
        evaluation_date=date(2025, 12, 10),
        evaluated_at="2025-12-10T15:00:00+08:00",
        research_status="ready",
        advice_action="HOLD",
        advice_reason="來源完整",
        reason_codes=(),
        market_price=Decimal("1040.0") if stock_code == "2330" else Decimal("190.0"),
        market_as_of_date=date(2025, 12, 10),
        condition_as_of_date=date(2025, 12, 10),
        declared_cost_total=rec.declared_cost * Decimal(rec.quantity),
        current_market_value=Decimal("520000") if stock_code == "2330" else Decimal("190000"),
        mark_to_declared_cost_delta=Decimal("25000"),
        mark_to_declared_cost_pct=Decimal("0.05"),
        realized_pnl=None,
        realized_pnl_status="unrealized",
        source_trace=(f"user_declared_holding:{holding_id}",),
    )


def _seed_portfolio_user_declared(window: MainWindow, *, with_2330: bool = True, activate_route: bool = True) -> None:
    pv = window.portfolio_view
    ud = pv.user_declared_research_widget
    assert ud is not None
    records = [_make_user_declared_row("ud_2317", "2317", 1)]
    if with_2330:
        records.append(_make_user_declared_row("ud_2330", "2330", 2))
    # 背景刷新和表格需讀取同一份隔離持倉，避免空白測試帳本覆寫選取。
    def read_fixture(*, evaluation_date, evaluated_at, **_kwargs):
        return UserDeclaredHoldingResearchReadModel(
            evaluation_date, evaluated_at.isoformat(), "ready", tuple(records)
        )

    ud.service = types.SimpleNamespace(read_research=read_fixture)
    if activate_route:
        window.product_shell.activate_route("positions", preserve_view_state=True)
    ud.table_model.set_rows(records)
    if activate_route:
        pv._activate_v2_section("positions", account="user_declared", preferred_tab="declared", defer_sync=True)
    if with_2330:
        ud.holdings_table.selectRow(1)
        ud._on_row_selected(ud.table_model.index(1, 0))
    pv._sync_user_declared_research_actions()


def _seed_portfolio_paper(window: MainWindow, *, with_2330: bool = True, activate_route: bool = True) -> None:
    pv = window.portfolio_view
    if activate_route:
        window.product_shell.activate_route("paper", preserve_view_state=True)
    pv._paper_readiness = types.SimpleNamespace(
        status="ready",
        freshness_status="current",
        latest_snapshot_id="paper_snap_r2_01",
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
    rows = [{"證券代號": "2317", "證券名稱": "鴻海", "日期": "2025-12-10", "部位": 1000, "市值": 190000}]
    if with_2330:
        rows.append({"證券代號": "2330", "證券名稱": "台積電", "日期": "2025-12-10", "部位": 500, "市值": 520000})
    model = PandasTableModel(pd.DataFrame(rows))
    pv._set_paper_snapshot_model(model)
    if activate_route:
        pv._activate_v2_section("paper", account="paper", preferred_tab="paper", defer_sync=True)
    if with_2330:
        pv.paper_snapshot_table.selectRow(1)
        pv.paper_snapshot_table.setCurrentIndex(model.index(1, 0))
    pv._sync_paper_research_actions()


@pytest.mark.parametrize("account_kind", ["manual", "user_declared", "paper"])
def test_portfolio_broker_and_timeline_signals_with_date_normalization_and_fail_closed_return(
    isolated_main_window,
    account_kind: str,
) -> None:
    app, window, flow_workers, _tmp = isolated_main_window
    pv = window.portfolio_view

    broker_events: list[tuple[str, str]] = []
    timeline_events: list[str] = []
    pv.brokerResearchRequested.connect(lambda code, dt: broker_events.append((code, dt)))
    pv.timelineResearchRequested.connect(lambda code: timeline_events.append(code))

    if account_kind == "manual":
        _seed_portfolio_manual(window, with_2330=True)
        broker_btn = pv.inspector_broker_research_btn
        timeline_btn = pv.inspector_timeline_research_btn
    elif account_kind == "user_declared":
        _seed_portfolio_user_declared(window, with_2330=True)
        broker_btn = pv.user_declared_broker_research_btn
        timeline_btn = pv.user_declared_timeline_research_btn
    else:
        _seed_portfolio_paper(window, with_2330=True)
        broker_btn = pv.paper_broker_research_btn
        timeline_btn = pv.paper_timeline_research_btn

    _drain_events(app)

    # 1. 點擊分點研究按鈕並返回原持倉頁（保持完整 _broker_origin）
    broker_btn.click()
    _drain_events(app)
    assert len(broker_events) == 1
    assert broker_events[0][0] == "2330"
    assert window.workspace_stack.currentWidget() is window.workspace_widgets["market_explore"]
    assert window.market_tabs.currentWidget() is window.smart_money_flow

    if flow_workers.workers:
        flow_workers.workers[-1].complete(_sample_flow_snapshot("2330"))
        _drain_events(app)
    assert window.smart_money_flow.return_source_button.isEnabled()
    window.smart_money_flow.return_source_button.click()
    _drain_events(app)
    assert window.workspace_stack.currentWidget() is pv

    # 1b. 於非分點頁驗證 as_of_date="" / 空白正規化為 None，且畸形日期仍 fail closed
    assert window.open_branch_research("2330", "") is True
    assert window.smart_money_flow._requested_as_of_date is None
    if flow_workers.workers:
        flow_workers.workers[-1].complete(_sample_flow_snapshot("2330"))
        _drain_events(app)
    window.smart_money_flow.return_source_button.click()
    _drain_events(app)
    assert window.workspace_stack.currentWidget() is pv

    assert window.open_branch_research("2330", "   ") is True
    assert window.smart_money_flow._requested_as_of_date is None
    assert window.open_branch_research("2317", "2025/12/10") is False
    assert window.open_branch_research("2317", "not-a-date") is False
    assert window.smart_money_flow._requested_stock_code == "2330"

    if flow_workers.workers:
        flow_workers.workers[-1].complete(_sample_flow_snapshot("2330"))
        _drain_events(app)
    window.smart_money_flow.return_source_button.click()
    _drain_events(app)
    assert window.workspace_stack.currentWidget() is pv

    # 2. 點擊研究時間軸按鈕：驗證 ResearchTimelineView.open_for_stock 過濾與原狀態返回
    timeline_btn.click()
    _drain_events(app)
    assert timeline_events == ["2330"]
    assert window.product_shell.route_id == "journal"
    assert window.research_timeline_view.stock_filter.text().strip() == "2330"
    assert window.research_timeline_view.return_button.isEnabled()

    window.research_timeline_view.return_button.click()
    _drain_events(app)
    assert window.workspace_stack.currentWidget() is pv
    assert pv.capture_origin_state()["account_kind"] == account_kind
    assert pv.capture_origin_state()["stock_code"] == "2330"

    # 3. Fail-closed 驗證：若原持倉在返回前已被移除，restore_origin_state 必回 False 且不誤切回持倉
    timeline_btn.click()
    _drain_events(app)
    if account_kind == "manual":
        _seed_portfolio_manual(window, with_2330=False, activate_route=False)
    elif account_kind == "user_declared":
        _seed_portfolio_user_declared(window, with_2330=False, activate_route=False)
    else:
        _seed_portfolio_paper(window, with_2330=False, activate_route=False)
    _drain_events(app)

    origin = window._portfolio_timeline_origin
    assert origin is not None
    assert pv.restore_origin_state(dict(origin.portfolio_state)) is False
    window.research_timeline_view.returnRequested.emit()
    _drain_events(app)
    assert window.workspace_stack.currentWidget() is not pv


def test_stock_research_and_smart_money_flow_bidirectional_linkage_and_locked_undated_guard(
    isolated_main_window,
) -> None:
    app, window, flow_workers, _tmp = isolated_main_window
    workspace = window.stock_research_workspace
    report_view = workspace.report_view
    flow = window.smart_money_flow

    # 1. broker_flow_dashboard 來源開啟 stock_research 時，自動聚焦 flows 與「分點明細」
    flow._apply_dashboard_snapshot(_sample_flow_snapshot("2330"))
    flow._requested_stock_code = "2330"
    flow._data_loaded = True
    _drain_events(app)
    window._open_broker_stock_research(
        ResearchStockContextDTO(
            stock_code="2330",
            stock_name="台積電",
            data_date="2025-12-10",
            source_kind="broker_flow_dashboard",
            source_label="市場資金流向總覽",
            source_workspace="market_explore",
        )
    )
    _drain_events(app)
    assert window.workspace_stack.currentWidget() is workspace
    assert report_view.context is not None
    assert report_view.context.source_kind == "broker_flow_dashboard"
    assert report_view.current_flow_detail_tab() == "分點明細"

    # 2. 合法授權來源開啟分點研究並精確保留 detail_tab 返回
    eligible_cases = [
        ("explicit_latest_stock_research", "stock_research", ""),
        ("portfolio", "portfolio", "2025-12-10"),
        ("watchlist", "watchlist", ""),
        ("daily_market_research_snapshot", "recommendation", "2025-12-10"),
    ]
    for source_kind, source_ws, data_date in eligible_cases:
        ctx = ResearchStockContextDTO(
            stock_code="2330",
            stock_name="台積電",
            data_date=data_date,
            source_kind=source_kind,
            source_label=f"測試來源-{source_kind}",
            source_workspace=source_ws,
        )
        workspace.set_context(ctx)
        window._select_main_workspace("stock_research")
        report_view.focus_section("flows", detail_tab="分點明細")
        _drain_events(app)

        assert report_view.source_broker_button.isEnabled() is True
        assert report_view.source_broker_button.isVisible() is True
        report_view.source_broker_button.click()
        _drain_events(app)

        assert window.workspace_stack.currentWidget() is window.workspace_widgets["market_explore"]
        assert window.market_tabs.currentWidget() is flow
        assert flow._requested_stock_code == "2330"
        if flow_workers.workers:
            flow_workers.workers[-1].complete(_sample_flow_snapshot("2330"))
            _drain_events(app)

        assert flow.return_source_button.isEnabled()
        flow.return_source_button.click()
        _drain_events(app)
        assert window.workspace_stack.currentWidget() is workspace
        assert report_view.context == ctx
        assert report_view.current_flow_detail_tab() == "分點明細"

    # 3. 鎖定且無日期的歷史快照必須保持停用並 fail closed 拒開分點
    locked_undated = ResearchStockContextDTO(
        stock_code="2330",
        stock_name="台積電",
        result_id="hist_locked_no_date",
        data_date="",
        source_kind="recommendation_result",
        source_label="鎖定無日期歷史推薦",
        source_workspace="recommendation",
    )
    workspace.set_context(locked_undated)
    window._select_main_workspace("stock_research")
    _drain_events(app)
    assert report_view.source_broker_button.isEnabled() is False
    window._open_report_source_broker(locked_undated)
    _drain_events(app)
    assert window.workspace_stack.currentWidget() is workspace


def test_studio_snapshot_and_stock_preview_disclose_available_date_and_missing_pit(
    tmp_path: Path,
) -> None:
    db_path = tmp_path / "studio_pit_test.db"
    with sqlite3.connect(db_path) as conn:
        conn.execute(
            """
            CREATE TABLE daily_prices (
                證券代號 TEXT,
                證券名稱 TEXT,
                日期 TEXT,
                開盤價 REAL,
                最高價 REAL,
                最低價 REAL,
                收盤價 REAL,
                成交股數 REAL,
                本益比 REAL
            )
            """
        )
        conn.execute(
            """
            CREATE TABLE institutional_flows (
                stock_code TEXT,
                decision_date TEXT,
                foreign_investor_net REAL,
                investment_trust_net REAL,
                dealer_net REAL,
                quality TEXT,
                available_date TEXT
            )
            """
        )
        conn.execute(
            "INSERT INTO daily_prices VALUES ('2330','台積電','20251210',1000,1010,995,1005,25000000,22.5)"
        )
        conn.execute(
            "INSERT INTO institutional_flows VALUES ('2330','2025-12-10',5000000,1200000,-300000,'complete','2025-12-10')"
        )
        conn.execute(
            "INSERT INTO institutional_flows VALUES ('2317','2025-12-10',2000000,500000,100000,'partial',NULL)"
        )
        conn.commit()

    with sqlite3.connect(db_path) as conn:
        tables = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        detail_with_date = studio_detail(conn, "2330", "20251210", tables)
        detail_without_date = studio_detail(conn, "2317", "20251210", tables)

    assert detail_with_date["flowAvailableDate"] == "2025-12-10"
    assert detail_with_date["flowAvailableDates"] == ["2025-12-10"]
    assert detail_without_date["flowAvailableDate"] is None
    assert detail_without_date["flowAvailableDates"] == [None]

    app = _app()

    class _DataStub:
        def __init__(self, cache: dict[str, dict]) -> None:
            self.window = types.SimpleNamespace(open_branch_research=lambda *_a: True)
            self.market = {
                "day": "20251210",
                "sectors": [("半導體業", 1.2), ("電子代工", 0.5)],
                "watch": [],
                "watch_error": "",
            }
            self.stocks = {
                "2330": {"name": "台積電", "p": 1005.0, "ch": 1.5, "sector": "半導體業", "v": 25000, "w": 2.0, "ratio": 1.1},
                "2317": {"name": "鴻海", "p": 190.0, "ch": 0.5, "sector": "電子代工", "v": 15000, "w": 0.8, "ratio": 0.9},
            }
            self.cache = {
                **cache,
                "branch:2330": {"day": "2025-12-10", "quality": "complete", "rows": [], "warnings": []},
                "branch:2317": {"day": "2025-12-10", "quality": "partial", "rows": [], "warnings": []},
            }
            self.settings = types.SimpleNamespace(value=lambda *_a: "")
            self.changed = _SignalStub()

        def request(self, _code: str) -> None:
            return

        def branches(self, _code: str) -> None:
            return

    stub = _DataStub({"2330": detail_with_date, "2317": detail_without_date})
    preview = StockPreview(full=True, sector_data=stub)
    preview.resize(800, 600)
    preview.show()

    def _inspect_and_accept_dialog(expected_text: str) -> None:
        dlg = app.activeModalWidget()
        assert isinstance(dlg, QDialog)
        list_widgets = dlg.findChildren(QListWidget)
        all_lines = "\n".join(
            lw.item(idx).text()
            for lw in list_widgets
            for idx in range(lw.count())
        )
        assert expected_text in all_lines
        dlg.accept()

    try:
        preview.set_stock("2330")
        _drain_events(app)
        assert "可得日 2025-12-10" in preview.flow.text()
        QTimer.singleShot(0, lambda: _inspect_and_accept_dialog("可得日 2025-12-10"))
        preview.show_history()

        preview.set_stock("2317")
        _drain_events(app)
        assert "未提供 available_date，不宣稱歷史 PIT 可用" in preview.flow.text()
        QTimer.singleShot(0, lambda: _inspect_and_accept_dialog("未提供 available_date，不宣稱歷史 PIT 可用"))
        preview.show_history()
    finally:
        preview.begin_shutdown()
        preview.close()
        _drain_qt_deferred_deletes(app, (preview,))
        _drain_events(app, rounds=6)
        assert running_task_workers() == ()


def test_show_smart_money_flow_for_stock_carries_decision_desk_snapshot_date_and_wires_return(
    isolated_main_window,
) -> None:
    app, window, flow_workers, _tmp = isolated_main_window

    window.product_shell.activate_route("market")
    _wait_until(
        app,
        lambda: running_task_workers() == ()
        and getattr(window.decision_desk_view, "_refresh_worker", None) is None,
        timeout_s=6.0,
    )
    window.market_tabs.setCurrentWidget(window.decision_desk_view)
    window.decision_desk_view._last_snapshot = types.SimpleNamespace(
        as_of_date=date(2025, 12, 9),
    )
    _drain_events(app)

    window.show_smart_money_flow_for_stock("2330")
    _drain_events(app)

    assert window.workspace_stack.currentWidget() is window.workspace_widgets["market_explore"]
    assert window.market_tabs.currentWidget() is window.smart_money_flow
    assert window.smart_money_flow._requested_stock_code == "2330"
    assert window.smart_money_flow._requested_as_of_date == date(2025, 12, 9)
    assert window._broker_origin is not None

    if flow_workers.workers:
        flow_workers.workers[-1].complete(_sample_flow_snapshot("2330", as_of_day=date(2025, 12, 9)))
        _drain_events(app)

    assert window.smart_money_flow.return_source_button.isEnabled()
    window.smart_money_flow.return_source_button.click()
    _drain_events(app)
    assert window.workspace_stack.currentWidget() is window.workspace_widgets["market_explore"]
    assert window.market_tabs.currentWidget() is window.decision_desk_view
