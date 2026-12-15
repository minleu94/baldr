"""隔離資料下的投資研究跨頁旅程。

本檔測量 Qt 路由與所選身份，不使用券商行情或正式使用者資料。
"""
from __future__ import annotations

import json
import time
from pathlib import Path
from types import SimpleNamespace

import pytest
from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QWidget

from app_module.application_bootstrap import _PORTABLE_KEYS
from app_module.market_index_reference import IndexReferenceSnapshot
from app_module.realtime_market import MarketSnapshot
from ui_qt.main import MainWindow
from ui_qt.views.stock_research_workspace import StockResearchWorkspace


def _wait_for(app, predicate, seconds=12):
    deadline = time.monotonic() + seconds
    while not predicate() and time.monotonic() < deadline:
        app.processEvents()
        QTest.qWait(10)
    assert predicate(), "等待畫面或 worker 完成逾時"


class _Watchlists:
    """隔離的手動項目，保留分組和來源以核對頁面寫回。"""
    def __init__(self):
        self.rows = {
            "default": [{"stock_code": "2330", "stock_name": "合成公司", "source": "manual"}],
            "g2": [{"stock_code": "2317", "stock_name": "另一公司", "source": "manual"}],
        }

    def get_stocks(self, watchlist_id="default", **_kwargs):
        return [dict(row) for row in self.rows[watchlist_id]]

    def get_stock_codes(self, watchlist_id="default", **_kwargs):
        return [r["stock_code"] for r in self.rows[watchlist_id]]

    def list_watchlists(self):
        return [{"watchlist_id": k, "name": k, "item_count": len(v)} for k, v in self.rows.items()]

    def add_stocks(self, stocks, source="manual", watchlist_id="default", **_kwargs):
        existing = self.get_stock_codes(watchlist_id)
        added = 0
        for stock in stocks:
            if stock["stock_code"] not in existing:
                self.rows[watchlist_id].append(dict(stock, source=source))
                added += 1
        return added


@pytest.fixture
def desktop(tmp_path, monkeypatch):
    class MarketStub:
        def set_symbols(self, *_args, **_kwargs): pass
        def snapshot(self): return MarketSnapshot("connected", "隔離行情", {}, "", (), 0)
        def retry(self): pass
        def close(self): pass
    class IndexStub:
        def start(self): pass
        def pause(self): pass
        def close(self): pass
        def refresh(self): pass
        def snapshot(self): return IndexReferenceSnapshot("idle", "隔離大盤", ())
    class ChartStub(QWidget):
        def set_candles(self, *_args): pass

    monkeypatch.setattr("ui_qt.views.realtime_market_view.RealtimeMarketService", MarketStub)
    monkeypatch.setattr("ui_qt.views.realtime_market_view.MarketIndexReferenceService", IndexStub)
    monkeypatch.setattr("ui_qt.widgets.realtime_minute_chart.RealtimeMinuteChart", ChartStub)
    for key in _PORTABLE_KEYS:
        monkeypatch.delenv(key, raising=False)
    for key, value in {
        "PROFILE": "test", "DATA_ROOT": tmp_path / "data",
        "OUTPUT_ROOT": tmp_path / "output", "PERSONAL_DATA_ROOT": tmp_path / "personal",
        "PERSONAL_JOURNAL_ROOT": tmp_path / "personal", "PERSONAL_JOURNAL_MODE": "personal",
        "PERSONAL_STORE_ROOT": tmp_path / "personal", "PERSONAL_STORE_MODE": "personal",
        "BALDR_CONFIG": tmp_path / "baldr-config.json", "RUNTIME_STATE_ROOT": tmp_path / "runtime",
        "RESEARCH_STATE_ROOT": tmp_path / "registry", "OFFICIAL_CALENDAR_CACHE_PATH": tmp_path / "calendar",
    }.items():
        monkeypatch.setenv(key, str(value))
    source = tmp_path / "source.json"
    source.write_text(json.dumps({"version": 1, "name": "隔離", "description": "",
                                  "created_at": "", "updated_at": "", "items": []}), encoding="utf-8")
    monkeypatch.setenv("PERSONAL_WATCHLIST_SOURCE", str(source))
    meta = tmp_path / "data" / "_test" / "meta_data"
    meta.mkdir(parents=True)
    (meta / "companies.csv").write_text(
        "stock_id,stock_name,industry_category\n2330,合成公司,半導體業\n2317,另一公司,電子業\n",
        encoding="utf-8-sig",
    )
    app = QApplication.instance() or QApplication([])
    window = MainWindow()
    lists = _Watchlists()
    window.watchlist_service = lists
    window.watchlist_view.watchlist_service = lists
    window.realtime_market_view.watchlist_service = lists
    window.resize(1280, 760)
    window.show()
    app.processEvents()
    yield app, window, lists
    window.close()
    _wait_for(app, lambda: not window.isVisible())


def test_daily_list_to_current_research_favorite_and_return(desktop):
    """目前行情路徑可回到每日篩選；保存推薦本身另由原入口回訪。"""
    app, window, lists = desktop
    shell = window.product_shell
    shell.activate_route("screener")
    daily = window.unified_screener_workspace.daily_list
    _wait_for(app, lambda: daily._worker is None)
    daily._result_id = "isolated-result"
    daily._short_rows = [
        {"證券代號": "2454", "證券名稱": "隔離股", "收盤價": 100,
         "總分": 2, "推薦理由": "隔離資料"},
    ]
    daily._filter_input.setText("2454")
    daily._render_active_card_table()
    daily.table.setCurrentIndex(daily.table.model().index(0, 0))
    app.processEvents()
    assert daily._preview_code == "2454"
    daily.stock_preview.researchRequested.emit("2454")
    detail = window.stock_research_workspace
    assert window.workspace_stack.currentWidget() is detail
    assert detail.report_view.context.stock_code == "2454"
    assert detail.report_view.context.source_kind == "explicit_latest_stock_research"
    _wait_for(app, lambda: detail._active_detail_context() is not None)
    detail.favorite_action.click()
    _wait_for(app, lambda: getattr(window, "_detail_favorite_worker", None) is None)
    assert "2454" in lists.get_stock_codes()
    assert lists.rows["default"][-1]["source"] == "manual"
    detail.workspace_return_button.click()
    assert shell.route_id == "screener"
    assert daily._filter_input.text() == "2454"


def test_watchlist_groups_preview_and_same_group_return(desktop):
    """手動來源往返；typed 收藏與原件驗證須由另一具名 fixture 驗收。"""
    app, window, _lists = desktop
    window.product_shell.activate_route("lists")
    view = window.watchlist_view
    _wait_for(app, lambda: view._watchlist_load_worker is None)
    view._refresh_group_sidebar()
    view._on_group_sidebar_changed(1)
    view.candidate_search_input.setText("2317")
    view.stocks_table.selectRow(0)
    app.processEvents()
    assert view._active_watchlist_id == "g2"
    assert view._preview_current_row is not None
    assert str(view._preview_current_row.get("證券代號")) == "2317"
    view._open_stock_analysis()
    detail = window.stock_research_workspace
    assert window.workspace_stack.currentWidget() is detail
    assert detail.report_view.context.stock_code == "2317"
    assert detail.report_view.context.source_workspace == "watchlist"
    detail.workspace_return_button.click()
    _wait_for(app, lambda: window.workspace_stack.currentWidget() is view)
    assert view._active_watchlist_id == "g2"
    assert view.candidate_search_input.text() == "2317"


def test_portfolio_research_journal_and_return_preserves_account_and_position(desktop, tmp_path):
    """以隔離 PositionDTO 驗證原有頁面路由；不呼叫任何記帳寫入。"""
    from tests.test_ui_qt_portfolio_view import FakeConfig, FakePortfolioService

    app, window, _lists = desktop
    shell = window.product_shell
    shell.activate_route("positions")
    portfolio = window.portfolio_view
    _wait_for(app, lambda: portfolio._refresh_worker is None)
    account = portfolio.portfolio_account_selector.currentData()
    sample = FakePortfolioService(FakeConfig(tmp_path)).get_portfolio()
    portfolio._last_portfolio_dto = sample
    portfolio._load_positions_table(sample)
    frame = portfolio.positions_model.getDataFrame()
    row = next(i for i in range(len(frame)) if str(frame.iloc[i]["證券代號"]) == "2330")
    portfolio.positions_table.selectRow(row)
    portfolio._on_position_selected(portfolio.positions_model.index(row, 0))
    assert portfolio._selected_position_for_current_row().position_id == "default:2330"
    portfolio._open_selected_stock_research()
    detail = window.stock_research_workspace
    assert window.workspace_stack.currentWidget() is detail
    assert detail.report_view.context.stock_code == "2330"
    assert detail.report_view.context.source_workspace == "portfolio"
    shell.activate_route("journal")
    assert window.workspace_stack.currentWidget() is window.workspace_widgets["research_timeline"]
    shell.activate_route("positions", preserve_view_state=True)
    assert portfolio.portfolio_account_selector.currentData() == account
    assert portfolio._selected_position_for_current_row().position_id == "default:2330"


def test_historical_original_roundtrip_and_missing_result(tmp_path):
    """真實隔離 Journal 重讀原快照；缺失結果不得導向最新資料。"""
    from tests.test_ui_qt_v2_integrated_routes import _report_route_context, _timeline_host

    app = QApplication.instance() or QApplication([])
    _journal, note_service, timeline_service, saved, entry = _report_route_context(tmp_path)
    workspace = StockResearchWorkspace(
        SimpleNamespace(read_report=lambda *_a, **_k: pytest.fail("不得讀取最新報告")),
        report_note_service=note_service,
    )
    host, pending, source_page = _timeline_host(app, workspace, timeline_service, entry)
    try:
        MainWindow._open_timeline_original(host, entry)
        selected, callback = pending.pop()
        callback(None)
        assert host.workspace_stack.currentWidget() is source_page
        assert host._timeline_detail_entry is None
        MainWindow._open_timeline_original(host, entry)
        selected, callback = pending.pop()
        callback(timeline_service.read_original(selected))
        assert workspace.saved_report_view._saved_projection_snapshot.canonical_json == saved.snapshot.canonical_json
        assert MainWindow._return_from_timeline_detail(host)
        selected, callback = pending.pop()
        callback(timeline_service.read_original(selected))
        assert host.workspace_stack.currentWidget() is source_page
        assert host.restored_timeline_state == [(entry, 23)]
    finally:
        workspace.close()
