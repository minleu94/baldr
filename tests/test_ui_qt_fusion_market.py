from datetime import date, datetime, timezone
from dataclasses import replace
from decimal import Decimal
import sqlite3
from types import SimpleNamespace

from PySide6.QtWidgets import QApplication, QWidget

from app_module.broker_flow_dashboard_dtos import BrokerFlowStockDetailSnapshot
from app_module.realtime_market import LiveQuote, MarketSnapshot
from decision_module.flow_contracts import BranchFlowAggregation
from tests.test_ui_qt_smart_money_flow_async import (
    AsyncService, WorkerFactory, _snapshot,
)
from tests.test_ui_qt_industry_theme_map_view import _snapshot as theme_snapshot
from tests.test_ui_qt_market_strength_board_view import _sample_snapshot
from ui_qt.views.industry_theme_map_view import IndustryThemeMapView
from ui_qt.views.market_strength_board_view import MarketStrengthBoardView
from ui_qt.views.market_analysis_workspace import MarketIndexPage
from ui_qt.views.realtime_market_view import _watch_quote_summary
from ui_qt.views.smart_money.smart_money_flow_view import SmartMoneyFlowView
from ui_qt.widgets.industry_rotation_chart import (
    _IndustrySeriesCanvas, query_industry_rotation_series,
)
from ui_qt.main import MainWindow, _BrokerOrigin


def test_historical_stock_context_discards_outdated_and_future_results():
    app = QApplication.instance() or QApplication([])
    factory = WorkerFactory()
    view = SmartMoneyFlowView(AsyncService(), task_worker_factory=factory)
    assert not view.open_stock_context("2330", "20261214")
    assert not view.open_stock_context("2330", "2026-13-01")
    assert not factory.workers
    assert view.open_stock_context("2330", "2026-07-10")
    first = factory.workers[-1]
    assert view.open_stock_context("2317", date(2026, 7, 9))
    second = factory.workers[-1]
    assert first.cancel_calls == [(True, False)]
    first.finished.emit(_snapshot("2330", as_of_date=date(2026, 7, 10)))
    assert view._dashboard_as_of_date is None
    second.finished.emit(_snapshot("2317", as_of_date=date(2026, 7, 10)))
    assert view._dashboard_as_of_date is None
    assert "超過選定日期" in view.load_status_label.toolTip()
    assert app


def test_historical_context_uses_selected_cutoff_then_actual_source_day():
    app = QApplication.instance() or QApplication([])
    factory = WorkerFactory()
    queries = []

    class Service(AsyncService):
        def load_dashboard_snapshot(self, query):
            queries.append(query)
            return _snapshot("2330", as_of_date=date(2026, 7, 9))

    view = SmartMoneyFlowView(Service(), task_worker_factory=factory)
    assert view.open_stock_context("2330", "2026-07-10")
    worker = factory.workers[-1]
    snapshot = worker.task()
    assert queries[-1].requested_as_of_date == date(2026, 7, 10)
    worker.finished.emit(snapshot)
    assert view._dashboard_as_of_date == date(2026, 7, 9)
    assert view._requested_stock_code == "2330"
    assert "2026-07-09" in view.detail_status_label.text()
    received = []
    view.stockResearchRequested.connect(received.append)
    view._request_stock_research()
    assert received[0].stock_code == "2330"
    assert received[0].data_date == "2026-07-09"
    assert received[0].decision_date == "2026-07-09"
    assert "非已保存決策" in received[0].source_label
    assert app


def test_untracked_branch_can_be_explored_without_mutating_tracking_list():
    app = QApplication.instance() or QApplication([])
    factory = WorkerFactory()
    view = SmartMoneyFlowView(AsyncService(), task_worker_factory=factory)
    view._apply_dashboard_snapshot(_snapshot("2330"))
    row = BranchFlowAggregation(
        branch_system_key="untracked", branch_display_name="測試分點",
        stock_code="2330", stock_name="台積電", total_buy_qty=12,
        total_net_qty=12, usable_event_count=1,
        sparkline_details=[(date(2026, 7, 8), 20), (date(2026, 7, 10), -8)],
    )
    view._apply_stock_detail(BrokerFlowStockDetailSnapshot(
        as_of_date=date(2026, 7, 10), period="week",
        stock_code="2330", rows=(row,), quality="observed",
    ))
    assert "測試分點 +12 張" in view.branch_leaders_text.text()
    view._on_branch_detail_selected(view._detail_model.index(0, 0), view._detail_model.index(-1, -1))
    assert "2026-07-08 +20 張" in view.branch_timeline.accessibleDescription()
    assert "2026-07-10 -8 張" in view.branch_timeline.accessibleDescription()
    assert "2026-07-09" not in view.branch_timeline.accessibleDescription()
    view._drill_down_branch_from_detail(view._detail_model.index(0, 0))
    assert view.tab_widget.currentIndex() == 1
    assert view.branch_combo.currentData() == "untracked"
    assert "本次查看" in view.branch_combo.currentText()
    assert view._dashboard_snapshot.tracked_branches == (("branch-a", "Branch A"),)
    view._set_branch_model((row,))
    view._open_branch_stock(view.branch_table.model().index(0, 0))
    assert view.tab_widget.currentIndex() == 0
    assert view._requested_stock_code == "2330"
    assert app


def test_industry_selected_member_passes_verified_snapshot_date():
    app = QApplication.instance() or QApplication([])
    view = IndustryThemeMapView()
    try:
        view.set_snapshot(theme_snapshot())
        view.chain_filter.setCurrentIndex(view.chain_filter.findData("科技鏈"))
        view.theme_filter.setCurrentIndex(view.theme_filter.findText("AI"))
        view.member_table.setCurrentCell(1, 1)
        received = []
        view.brokerResearchRequested.connect(lambda code, day: received.append((code, day)))
        view.open_member_broker_button.click()
        assert received == [("2317", "2026-10-16")]
        view._busy = True
        view._update_controls()
        view.open_member_broker_button.click()
        assert len(received) == 1
        assert app
    finally:
        view.shutdown()
        view.close()
        app.processEvents()


def test_realtime_summary_excludes_trial_previous_day_and_unknown():
    received = datetime(2026, 12, 14, 1, tzinfo=timezone.utc)
    base = LiveQuote(
        symbol="2330", name="台積電", market_date="2026-12-14",
        last_price=Decimal("100"), change=Decimal("1"), change_percent=Decimal("1"),
        volume=100, bids=(), asks=(), is_trial=False, is_close=False,
        last_trade=None, source_timestamp=None, received_at=received,
        received_monotonic=1.0, source="stream",
    )
    quotes = {
        "2330": base,
        "2317": replace(base, symbol="2317", change_percent=Decimal("-1")),
        "1101": replace(base, symbol="1101", is_trial=True),
        "1102": replace(base, symbol="1102", market_date="2026-12-11"),
        "1103": replace(base, symbol="1103", change_percent=None),
    }
    entries = [(code, code) for code in (*quotes, "2454")]
    snapshot = MarketSnapshot("connected", "已連線", quotes, "", (), 0)
    text = _watch_quote_summary(snapshot, entries, "2026-12-14")
    assert "上漲 1、下跌 1、平盤 0" in text
    assert "試撮 1、前次行情 1、待報價 2" in text
    assert "暫不統計漲跌" in _watch_quote_summary(
        replace(snapshot, status="disconnected"), entries, "2026-12-14"
    )


def test_strength_board_exposes_each_data_day_and_selected_stock():
    app = QApplication.instance() or QApplication([])
    snapshot = _sample_snapshot()
    view = MarketStrengthBoardView(SimpleNamespace(industry_strength_service=object()))
    view._apply_snapshot(snapshot)
    assert "四榜資料日 2026-11-23" in view.comparison_note.text()
    received = []
    view.brokerResearchRequested.connect(lambda code, day: received.append((code, day)))
    view.shared_table.selectRow(0)
    view.shared_broker_btn.click()
    assert received == [("2330", "2026-11-23")]
    view._apply_snapshot(replace(
        snapshot,
        strong_industries=replace(snapshot.strong_industries, effective_date=date(2026, 11, 19)),
    ))
    assert "資料日不同" in view.comparison_note.text()
    view.set_active_board("strong_industries")
    view.shared_broker_btn.click()
    assert received[-1] == ("1235", "2026-11-19")
    assert app


def test_selecting_historical_index_bar_marks_latest_regime_as_different_date():
    app = QApplication.instance() or QApplication([])
    view = MarketIndexPage(QWidget(), QWidget())
    view._history_date_changed("2026-12-14")
    view._regime_date_changed("2026-12-14")
    assert view.date_note.isHidden()
    view._chart_selection_changed("2026-11-01")
    assert "圖表選取日 2026-11-01" in view.date_note.text()
    assert "狀態檢測資料日 2026-12-14" in view.date_note.text()
    assert "不是所選歷史日" in view.date_note.text()
    view._chart_selection_changed("")
    assert view.date_note.isHidden()
    assert app


def test_industry_series_keeps_missing_and_duplicate_dates_unknown(tmp_path):
    app = QApplication.instance() or QApplication([])
    db_path = tmp_path / "industry.db"
    with sqlite3.connect(db_path) as db:
        db.execute("CREATE TABLE industry_indices (日期 TEXT, 指數名稱 TEXT, 收盤指數 REAL)")
        db.executemany("INSERT INTO industry_indices VALUES (?,?,?)", [
            ("20261210", "半導體類指數", 100),
            ("20261211", "食品類指數", 200),
            ("20261214", "半導體類指數", 104),
            ("20261215", "半導體類指數", 106),
            ("20261215", "半導體類指數", 107),
            ("20261216", "半導體類指數", 999),
        ])
    points = query_industry_rotation_series(db_path, "半導體類指數", "2026-12-10", "2026-12-15")
    assert points == (
        ("2026-12-10", Decimal("100.0")), ("2026-12-11", None),
        ("2026-12-14", Decimal("104.0")), ("2026-12-15", None),
    )
    canvas = _IndustrySeriesCanvas()
    canvas.set_points("半導體類指數", points)
    assert "2 筆有效、2 筆缺值" in canvas.accessibleDescription()
    assert app


def test_branch_open_validates_and_starts_before_workspace_dispatch():
    from ui_qt.main import _BrokerOrigin
    events = []
    flow = SimpleNamespace(
        open_stock_context=lambda code, day: events.append(("load", code, day)) or True,
        set_return_available=lambda flag, source: events.append(("return", flag, source)),
    )
    shell = SimpleNamespace(activate_route=lambda route, **kw: events.append(("route", route)))
    market = SimpleNamespace(select_view=lambda route: events.append(("section", route)))
    host = SimpleNamespace(
        _capture_broker_origin=lambda code: _BrokerOrigin("overview", "workbench"), smart_money_flow=flow,
        product_shell=shell, workspace_widgets={"market_explore": market},
    )
    MainWindow.open_branch_research(host, "2330", "2026-07-10")
    assert events == [("load", "2330", "2026-07-10"), ("return", True, "今日總覽 · 2330"),
                      ("route", "market"), ("section", "flow")]
    events.clear()
    flow.open_stock_context = lambda *_: False
    host.statusBar = lambda: SimpleNamespace(showMessage=lambda *_: events.append(("invalid",)))
    MainWindow.open_branch_research(host, "2330", "bad")
    assert events == [("invalid",)]


def test_theme_branch_back_rejects_changed_origin_and_restores_matching_source(monkeypatch):
    monkeypatch.setattr("ui_qt.main.QTimer", SimpleNamespace(singleShot=lambda *_: None))
    events = []
    selection = SimpleNamespace(matches=lambda current: current == "same")
    theme = SimpleNamespace(
        capture_selected_member_navigation=lambda: "changed",
        scroll_area=SimpleNamespace(verticalScrollBar=lambda: SimpleNamespace(
            setValue=lambda value: events.append(("scroll", value)))),
    )
    origin = _BrokerOrigin("themes", "market_explore", market_page="theme-page",
                           theme_selection=selection, scroll_position=42)
    host = SimpleNamespace(
        _broker_origin=origin, industry_theme_map_view=theme,
        statusBar=lambda: SimpleNamespace(showMessage=lambda *_: events.append(("blocked",))),
        product_shell=SimpleNamespace(activate_route=lambda route, **kw: events.append(("route", route))),
        market_tabs=SimpleNamespace(setCurrentWidget=lambda page: events.append(("page", page))),
        smart_money_flow=SimpleNamespace(set_return_available=lambda flag: events.append(("return", flag))),
    )
    MainWindow._return_from_broker_research(host)
    assert events == [("blocked",)]
    events.clear()
    theme.capture_selected_member_navigation = lambda: "same"
    host.stock_research_workspace = SimpleNamespace()
    MainWindow._return_from_broker_research(host)
    assert events == [("route", "themes"), ("page", "theme-page"), ("scroll", 42), ("return", False)]
    assert host._broker_origin is None


def test_branch_report_return_rejects_changed_snapshot(monkeypatch):
    monkeypatch.setattr("ui_qt.main.QTimer", SimpleNamespace(singleShot=lambda *_: None))
    events = []
    snapshot = object()
    scroll = SimpleNamespace(value=lambda: 55, setValue=lambda x: events.append(("scroll", x)))
    flow = SimpleNamespace(
        _dashboard_snapshot=snapshot, _dashboard_as_of_date=date(2026, 7, 10),
        _requested_stock_code="2330", _dashboard_period="week", _dashboard_scope="all",
        _requested_as_of_date=date(2026, 7, 10),
        scanner_table=SimpleNamespace(currentIndex=lambda: SimpleNamespace(row=lambda: 1)),
        page_scroll_area=SimpleNamespace(verticalScrollBar=lambda: scroll),
    )
    context = SimpleNamespace()
    from app_module.research_session import ResearchStockContextDTO
    context = ResearchStockContextDTO(
        stock_code="2330", data_date="2026-07-10", source_kind="broker_flow_dashboard"
    )
    host = SimpleNamespace(
        smart_money_flow=flow,
        _open_stock_research_context=lambda value: events.append(("research", value.stock_code)),
        _coerce_stock_research_context=lambda value: value,
        statusBar=lambda: SimpleNamespace(showMessage=lambda *_: events.append(("blocked",))),
        product_shell=SimpleNamespace(activate_route=lambda route, **kw: events.append(("route", route))),
        workspace_widgets={"market_explore": SimpleNamespace(
            select_view=lambda value: events.append(("section", value)))},
    )
    MainWindow._open_broker_stock_research(host, context)
    assert events == [("research", "2330")]
    flow._dashboard_snapshot = object()
    MainWindow._return_to_research_source(host, context)
    assert events[-1] == ("blocked",)
    flow._dashboard_snapshot = snapshot
    MainWindow._return_to_research_source(host, context)
    assert events[-3:] == [("route", "market"), ("section", "flow"), ("scroll", 55)]
    assert host._broker_report_return is None
