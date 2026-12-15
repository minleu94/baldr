"""隔離資料下以原生 Qt 工作區驗證市場研究往返。"""
from __future__ import annotations

import json
import time
from dataclasses import replace
from datetime import date

import pytest
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from app_module.application_bootstrap import _PORTABLE_KEYS
from app_module.realtime_market import MarketSnapshot, parse_quote
from tests.test_ui_qt_industry_theme_map_view import _snapshot as theme_snapshot
from tests.test_ui_qt_realtime_market import _Chart, _IndexRef, _Market
from tests.test_ui_qt_smart_money_flow_async import ManualWorker, _snapshot as broker_snapshot
from ui_qt.main import MainWindow


class _StoppedManualWorker(ManualWorker):
    def isRunning(self):
        return False


class _ManualFactory:
    def __init__(self):
        self.workers = []

    def __call__(self, task):
        worker = _StoppedManualWorker(task)
        self.workers.append(worker)
        return worker


class _IsolatedGroups:
    def list_watchlists(self):
        return [
            {"watchlist_id": "default", "name": "預設", "item_count": 0},
            {"watchlist_id": "growth", "name": "成長追蹤", "item_count": 2},
        ]

    def get_stocks(self, watchlist_id="default"):
        if watchlist_id != "growth":
            return []
        return [
            {"stock_code": "2330", "stock_name": "台積電", "source": "manual"},
            {"stock_code": "2317", "stock_name": "鴻海", "source": "manual"},
        ]


def _wait_for(app, predicate, timeout=10.0):
    end = time.monotonic() + timeout
    while not predicate() and time.monotonic() < end:
        app.processEvents()
        QTest.qWait(10)
    assert predicate(), "等待 Qt 背景讀取或頁面切換逾時"


@pytest.fixture
def native_window(tmp_path, monkeypatch):
    from ui_qt.views.realtime_market_view import RealtimeMarketView

    for name in _PORTABLE_KEYS:
        monkeypatch.delenv(name, raising=False)
    data = tmp_path / "data"
    output = tmp_path / "output"
    personal = tmp_path / "personal"
    source = tmp_path / "watchlist.json"
    source.write_text(json.dumps({
        "version": 1, "name": "isolated", "description": "",
        "created_at": "2026-10-16T00:00:00+08:00",
        "updated_at": "2026-10-16T00:00:00+08:00", "items": [],
    }), encoding="utf-8")
    for name, value in {
        "PROFILE": "test", "DATA_ROOT": str(data), "OUTPUT_ROOT": str(output),
        "PERSONAL_DATA_ROOT": str(personal), "PERSONAL_WATCHLIST_SOURCE": str(source),
        "PERSONAL_JOURNAL_ROOT": str(personal), "PERSONAL_JOURNAL_MODE": "personal",
        "PERSONAL_STORE_ROOT": str(personal), "PERSONAL_STORE_MODE": "personal",
        "BALDR_CONFIG": str(tmp_path / "settings.json"),
        "RUNTIME_STATE_ROOT": str(tmp_path / "runtime"),
        "RESEARCH_STATE_ROOT": str(tmp_path / "research"),
        "OFFICIAL_CALENDAR_CACHE_PATH": str(tmp_path / "calendar"),
    }.items():
        monkeypatch.setenv(name, value)
    meta = data / "_test" / "meta_data"
    meta.mkdir(parents=True)
    (meta / "companies.csv").write_text(
        "stock_id,stock_name,industry_category\n2330,台積電,半導體業\n2317,鴻海,電子代工\n",
        encoding="utf-8-sig",
    )
    (output / "_test" / "theme_research_snapshots").mkdir(parents=True)
    monkeypatch.setattr("ui_qt.views.realtime_market_view.RealtimeMarketService", _Market)
    monkeypatch.setattr("ui_qt.views.realtime_market_view.MarketIndexReferenceService", _IndexRef)
    monkeypatch.setattr("ui_qt.widgets.realtime_minute_chart.RealtimeMinuteChart", _Chart)
    monkeypatch.setattr("ui_qt.views.industry_theme_map_view.IndustryThemeMapView.load_latest_snapshot",
                        lambda self: False)
    app = QApplication.instance() or QApplication([])
    window = MainWindow()
    window.resize(1280, 760)
    window.show()
    app.processEvents()
    assert isinstance(window.realtime_market_view, RealtimeMarketView)
    # 報告 UI 與上下文仍走實際路由；此測試不執行資料庫報告服務。
    monkeypatch.setattr(window.stock_research_workspace.report_view, "_load_stock", lambda *_args, **_kw: None)
    factory = _ManualFactory()
    window.smart_money_flow._task_worker_factory = factory
    yield window, factory, app
    window.smart_money_flow._workers.clear()
    window.smart_money_flow._retired_workers.clear()
    window.close()
    app.processEvents()


def test_overview_theme_stock_branch_then_original_theme(native_window):
    window, factory, app = native_window
    shell = window.product_shell
    shell.activate_route("overview")
    assert window.workspace_stack.currentWidget() is window.workspace_widgets["workbench"]
    shell.activate_route("themes")
    theme = window.industry_theme_map_view
    snapshot = theme_snapshot()
    theme.set_snapshot(snapshot)
    theme.chain_filter.setCurrentIndex(theme.chain_filter.findData("科技鏈"))
    theme.theme_filter.setCurrentIndex(theme.theme_filter.findText("AI"))
    theme.quick_nav_members_button.click()
    theme.member_view_combo.setCurrentIndex(theme.member_view_combo.findData("table"))
    theme.member_table.setCurrentCell(0, 0)
    app.processEvents()
    assert theme.member_table.isVisible()
    original = theme.capture_selected_member_navigation()
    assert original is not None and original.origin_stock_code == "2330"
    assert original.source_data_date == "2026-10-16"
    theme.open_member_button.click()

    workspace = window.stock_research_workspace
    report = workspace.report_view
    assert window.workspace_stack.currentWidget() is workspace
    assert report.context.source_kind == "industry_theme_snapshot"
    assert report.context.source_snapshot_id == snapshot.identity_sha256
    assert report.context.stock_code == "2330"
    assert report.context.data_date == "2026-10-16"
    assert report.source_broker_button.isEnabled()
    assert report.source_broker_button.isVisible()
    verified_context = report.context
    report.context = replace(verified_context, data_date="")
    report._sync_source_broker(report.context)
    assert not report.source_broker_button.isEnabled()
    report.source_broker_button.click()
    assert window.workspace_stack.currentWidget() is workspace
    assert not factory.workers
    report.context = verified_context
    report._sync_source_broker(report.context)
    report.source_broker_button.click()

    flow = window.smart_money_flow
    assert window.workspace_stack.currentWidget() is window.workspace_widgets["market_explore"]
    assert window.market_tabs.currentWidget() is flow
    assert flow._requested_stock_code == "2330"
    assert flow._requested_as_of_date == date(2026, 10, 16)
    assert len(factory.workers) == 1
    factory.workers[-1].finished.emit(
        broker_snapshot("2330", as_of_date=date(2026, 10, 16))
    )
    assert flow._dashboard_as_of_date == date(2026, 10, 16)
    assert "2026-10-16" in flow.detail_status_label.text()
    flow.return_source_button.click()
    assert window.workspace_stack.currentWidget() is workspace
    assert report.context.source_snapshot_id == snapshot.identity_sha256
    assert report.context.stock_code == "2330"
    workspace.workspace_return_button.click()
    assert window.workspace_stack.currentWidget() is window.workspace_widgets["market_explore"]
    assert window.market_tabs.currentWidget() is theme
    assert original.matches(theme.capture_selected_member_navigation())
    assert theme.chain_filter.currentData() == "科技鏈"
    assert theme.theme_filter.currentText() == "AI"


def test_realtime_group_research_returns_same_selection_and_keeps_dates_separate(native_window):
    window, _factory, app = native_window
    view = window.realtime_market_view
    view.watchlist_service = _IsolatedGroups()
    quote = parse_quote({
        "symbol": "2317", "name": "鴻海", "date": "2026-10-16",
        "lastPrice": "150", "change": "1", "changePercent": "0.67",
        "total": {"tradeVolume": 1000},
    })
    assert quote is not None
    view.market_service.current = MarketSnapshot("connected", "已連線", {"2317": quote}, "", (), 0)
    window.product_shell.activate_route("realtime")
    from ui_qt.main_window_coordinator import PRIMARY_NAVIGATION, routes_for_group
    assert PRIMARY_NAVIGATION[1].key == "realtime"
    assert [route.route_id for route in routes_for_group("realtime")] == ["realtime"]
    _wait_for(app, lambda: view._worker is None)
    index = view.group_combo.findData("growth")
    assert index >= 0
    view.group_combo.setCurrentIndex(index)
    _wait_for(app, lambda: view._worker is None and len(view._entries) == 2)
    view.table.selectRow(1)
    view.row_filter.setCurrentIndex(4)
    assert view._focus == "2317" and view._group_id == "growth"
    assert view.market_service.current.quotes["2317"].market_date == "2026-10-16"
    view.open_button.click()
    workspace = window.stock_research_workspace
    assert window.workspace_stack.currentWidget() is workspace
    context = workspace.report_view.context
    assert context.stock_code == "2317"
    assert context.source_kind == "explicit_latest_stock_research"
    assert context.data_date == "" and context.decision_date == ""
    workspace.workspace_return_button.click()
    _wait_for(app, lambda: window.workspace_stack.currentWidget() is view)
    _wait_for(app, lambda: view._worker is None and len(view._entries) == 2)
    assert view._group_id == "growth"
    assert view._watch_focus == "2317"
    assert view.table.currentRow() == 1
    assert view.row_filter.currentIndex() == 4
    assert view.market_service.current.quotes["2317"].market_date == "2026-10-16"
    view.resize(900, 710)
    app.processEvents()
    from PySide6.QtWidgets import QBoxLayout
    assert view.body.direction() == QBoxLayout.Direction.TopToBottom
    assert view.body.itemAt(1).widget() is view.chart_host
    from datetime import datetime
    from decimal import Decimal
    from zoneinfo import ZoneInfo

    day = datetime.now(ZoneInfo("Asia/Taipei")).date().isoformat()
    before = replace(quote, market_date=day, source="stream", change_percent=Decimal("1.8"))
    view.market_service.current = replace(view.market_service.current, quotes={"2317": before})
    view._last_table_update = 0
    view._update()
    view.market_service.current = replace(
        view.market_service.current, quotes={"2317": replace(before, change_percent=Decimal("2.2"))}
    )
    view._last_table_update = 0
    view._update()
    assert "觸及 +2%" in view.event_buttons[0].text()
    view.table.selectRow(0)
    view.event_buttons[0].click()
    assert view._focus == "2317"
    assert view.row_filter.currentIndex() == 0
    view.quote_details.setCurrentIndex(2)
    view.detail_research_button.click()
    assert workspace.report_view.context.stock_code == "2317"
    workspace.workspace_return_button.click()
    _wait_for(app, lambda: window.workspace_stack.currentWidget() is view and view._worker is None)
    assert view._focus == "2317" and view.quote_details.currentIndex() == 2
    view.source_readers["我的持倉"] = lambda: (
        [{"stock_code": "2330", "stock_name": "台積電", "source": "manual"}], "持倉"
    )
    view.source_readers["每日推薦"] = lambda: (
        [{"stock_code": "2317", "stock_name": "鴻海", "source": "manual"}], "決策日 2026-10-16"
    )
    for index, symbol in ((1, "2330"), (2, "2317")):
        view.source_combo.setCurrentIndex(index)
        _wait_for(app, lambda: view._worker is None and view._watch_focus == symbol)
        assert view.market_service.calls[-1] == ([symbol], symbol)
        assert not view.remove_watch_button.isEnabled()
