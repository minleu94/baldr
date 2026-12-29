from __future__ import annotations

from decimal import Decimal
from datetime import datetime
from types import SimpleNamespace
from zoneinfo import ZoneInfo

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication, QWidget

from app_module.market_index_reference import (
    IndexReferenceQuote, IndexReferenceSnapshot,
)
from app_module.realtime_market import MarketSnapshot, parse_quote
from app_module.research_session import ResearchSessionStore, ResearchStockContextDTO
from app_module.stock_research_report_dtos import StockResearchReportDTO
from app_module.stock_research_report_snapshot_codec import create_stock_research_report_projection_snapshot
from ui_qt.main import MainWindow
from ui_qt.views.realtime_market_view import (
    InlineRealtimeQuoteWidget, RealtimeMarketView, RealtimeQuotePanel,
)
from ui_qt.views.stock_research_workspace import StockResearchWorkspace


class _Market:
    def __init__(self) -> None:
        self.calls: list[tuple[list[str], str]] = []
        self.current = MarketSnapshot("connected", "已連線", {}, "", (), 0)
        self.closed = False

    def set_symbols(self, symbols, focus="") -> None:
        self.calls.append((list(symbols), focus))

    def snapshot(self) -> MarketSnapshot:
        return self.current

    def close(self) -> None:
        self.closed = True

    def retry(self) -> None:
        pass


class _IndexRef:
    def __init__(self) -> None:
        self.events: list[str] = []
        self.current = IndexReferenceSnapshot(
            "ready",
            "Yahoo 大盤參考｜更新 09:00:00｜6/6 指數有效（非交易依據）",
            (
                IndexReferenceQuote("^TWII", "台股加權", "TW", Decimal("38976.81"), Decimal("39032.41"), Decimal("-55.60"), Decimal("-0.14"), status="ok"),
                IndexReferenceQuote("^GSPC", "S&P 500", "US", Decimal("7222.54"), Decimal("7297.07"), Decimal("-74.53"), Decimal("-1.02"), status="ok"),
                IndexReferenceQuote("^IXIC", "Nasdaq", "US", Decimal("23826.04"), Decimal("24192.29"), Decimal("-366.25"), Decimal("-1.51"), status="ok"),
                IndexReferenceQuote("^SOX", "費城半導體", "US", Decimal("8991.85"), Decimal("9361.04"), Decimal("-369.19"), Decimal("-3.94"), status="ok"),
                IndexReferenceQuote("^DJI", "道瓊工業", "US", Decimal("50420.61"), Decimal("50766.17"), Decimal("-345.56"), Decimal("-0.68"), status="ok"),
                IndexReferenceQuote("NQ=F", "那指期貨", "US", Decimal("26655.00"), Decimal("26662.75"), Decimal("-7.75"), Decimal("-0.03"), status="ok"),
            ),
        )

    def start(self) -> None:
        self.events.append("start")

    def pause(self) -> None:
        self.events.append("pause")

    def refresh(self) -> None:
        self.events.append("refresh")

    def close(self) -> None:
        self.events.append("close")

    def snapshot(self) -> IndexReferenceSnapshot:
        return self.current


class _Chart(QWidget):
    def set_candles(self, symbol, candles, message="") -> None:
        self.symbol = symbol
        self.candles = candles


def _wait_for_group_load(app, view) -> None:
    import time
    deadline = time.monotonic() + 5
    while view._group_worker is not None and time.monotonic() < deadline:
        app.processEvents()
        time.sleep(.01)
    assert view._group_worker is None


def test_watchlist_header_controls_follow_available_width(monkeypatch) -> None:
    from PySide6.QtWidgets import QBoxLayout

    app = QApplication.instance() or QApplication([])
    monkeypatch.setattr("ui_qt.widgets.realtime_minute_chart.RealtimeMinuteChart", _Chart)
    view = RealtimeMarketView(None, market_service=_Market(), index_service=_IndexRef())
    view.resize(1200, 800)
    view.show()
    app.processEvents()
    assert view._header_layout.direction() == QBoxLayout.Direction.LeftToRight
    assert view.symbol_edit.geometry().top() < view._page_header.geometry().bottom()
    assert view.symbol_edit.geometry().right() < view.open_button.geometry().left()
    view.resize(900, 800)
    app.processEvents()
    assert view._header_layout.direction() == QBoxLayout.Direction.TopToBottom
    assert view.symbol_edit.geometry().top() >= view._page_header.geometry().bottom()
    view.close()


def test_watchlist_detail_buttons_expand_switch_and_collapse(monkeypatch) -> None:
    app = QApplication.instance() or QApplication([])
    monkeypatch.setattr("ui_qt.widgets.realtime_minute_chart.RealtimeMinuteChart", _Chart)
    view = RealtimeMarketView(None, market_service=_Market(), index_service=_IndexRef())
    view.resize(1200, 800)
    view.show()
    app.processEvents()
    assert view.detail_side.isHidden()
    initial_width = view.table.width()
    for index, button in enumerate(view.detail_buttons):
        button.click()
        app.processEvents()
        assert not view.detail_side.isHidden()
        assert view.quote_details.currentIndex() == index
        assert button.isChecked()
    view.detail_buttons[2].click()
    app.processEvents()
    assert view.detail_side.isHidden()
    assert not any(button.isChecked() for button in view.detail_buttons)
    assert view.table.width() >= initial_width
    view.close()


def test_watchlist_focus_and_stock_view_share_one_service(monkeypatch) -> None:
    app = QApplication.instance() or QApplication([])
    monkeypatch.setattr("ui_qt.widgets.realtime_minute_chart.RealtimeMinuteChart", _Chart)
    market = _Market()
    index_ref = _IndexRef()
    view = RealtimeMarketView(None, market_service=market, index_service=index_ref)
    panel = RealtimeQuotePanel()
    view.attach_stock_panel(panel)
    view.show_watchlist()
    assert index_ref.events[-1] == "start"
    assert set(view.index_panel._cards) == {"^TWII", "^GSPC", "^IXIC", "^SOX", "^DJI", "NQ=F"}
    assert "38,976.81" in view.index_panel._cards["^TWII"][2].text()
    view._receive_watchlist([
        {"stock_code": "2330", "stock_name": "台積電", "source": "manual"},
        {"stock_code": "2317", "stock_name": "鴻海", "source": "manual"},
        {"stock_code": "2454", "source": "recommendation"},
    ])
    assert market.calls[-1] == (["2330", "2317"], "2330")
    view.symbol_edit.setText("2603")
    view._select_entered()
    assert market.calls[-1] == (["2330", "2317", "2603"], "2603")
    view.show_stock("2317")
    assert market.calls[-1] == (["2317"], "2317")
    assert index_ref.events[-1] == "pause"
    view.index_panel.refreshRequested.emit()
    assert index_ref.events[-1] == "pause"
    view._receive_watchlist([{"stock_code": "2330", "stock_name": "台積電", "source": "manual"}])
    assert view._focus == "2317" and view._watch_focus == "2603"
    view.pause()
    assert market.calls[-1] == ([], "")
    assert index_ref.events[-1] == "pause"
    view.shutdown()
    assert market.closed
    assert index_ref.events[-1] == "close"
    view.close()
    panel.close()
    app.processEvents()


def test_trial_label_and_snapshot_timestamp_are_visible() -> None:
    app = QApplication.instance() or QApplication([])
    panel = RealtimeQuotePanel()
    today = datetime.now(ZoneInfo("Asia/Taipei")).date().isoformat()
    quote = parse_quote({
        "symbol": "2330", "date": today, "lastPrice": 101,
        "lastTrade": {"price": 100}, "isTrial": True,
        "bids": [{"price": 100, "size": 5}],
    }, received_at=datetime(2026, 12, 8, 9, 0, tzinfo=ZoneInfo("Asia/Taipei")), source="snapshot")
    snapshot = MarketSnapshot("connected", "已連線", {"2330": quote}, "2330", (), 0)
    panel.update_quote(snapshot, quote)
    assert "試撮價" in panel.price_label.text()
    assert "最後成交 100.00" in panel.price_label.text()
    assert "快照" in panel.status_label.text()
    assert "09:00:00" in panel.status_label.text()
    assert panel.table.item(0, 0).text() == "5"
    panel.close()
    app.processEvents()


def test_inline_realtime_quote_widget_displays_compact_price_and_book_popup() -> None:
    app = QApplication.instance() or QApplication([])
    inline = InlineRealtimeQuoteWidget()
    quote = parse_quote({
        "symbol": "2330", "date": "2026-12-08", "lastPrice": "2130.00",
        "change": "-10.00", "changePercent": "-0.47",
        "total": {"tradeVolume": 36494},
    }, received_at=datetime(2026, 12, 8, 16, 38, 48, tzinfo=ZoneInfo("Asia/Taipei")), source="snapshot")
    snapshot = MarketSnapshot("connected", "已連線", {"2330": quote}, "2330", (), 0)
    inline.update_quote(snapshot, quote)
    assert inline.price_label.text() == "2,130.00"
    assert "-10.00 (-0.47%)" in inline.change_label.text()
    assert "36,494" in inline.status_label.text()
    assert not hasattr(inline, "table")
    assert inline.book_panel.table.rowCount() == 5
    assert inline.book_menu.isHidden()
    inline.close()
    app.processEvents()


def test_chart_period_and_type_controls_send_aggregated_series(monkeypatch) -> None:
    import json
    from types import SimpleNamespace
    from app_module.realtime_market import parse_candle
    from ui_qt.widgets import realtime_minute_chart as chart_module

    app = QApplication.instance() or QApplication([])
    monkeypatch.setattr(chart_module, "HAS_QTWEBENGINE", False)
    chart = chart_module.RealtimeMinuteChart()
    calls = []
    from unittest.mock import Mock
    chart.web_view = Mock()
    chart.web_view.page.return_value = SimpleNamespace(runJavaScript=calls.append)
    chart._ready, chart._failed = True, False
    rows = tuple(
        parse_candle({"date": f"2026-12-08T09:{minute:02d}:00+08:00", "open": 10,
                      "high": 12, "low": 9, "close": 11, "volume": 2})
        for minute in range(20)
    )
    assert all(row is not None for row in rows)
    chart.set_candles("2330", rows)
    assert not calls
    chart.show()
    app.processEvents()
    assert calls and chart._placeholder.isHidden()
    from dataclasses import replace
    before = len(calls)
    chart.set_candles("2330", rows)
    assert len(calls) == before
    chart.set_candles("2330", (*rows[:-1], replace(rows[-1], close=Decimal("11.5"))))
    assert calls[-1].startswith("window.baldrMinuteTail(")
    assert calls[-1].count('"time"') == 1
    chart.set_candles("2330", (replace(rows[0], close=Decimal("10")), *rows[1:]))
    assert calls[-1].startswith("window.baldrMinuteData(")
    chart.set_candles("2330", rows)

    def sent_payload():
        prefix = "window.baldrMinuteData("
        assert calls[-1].startswith(prefix) and calls[-1].endswith(")")
        return json.loads("[" + calls[-1][len(prefix):-1] + "]")

    for interval, expected in ((5, 4), (15, 2), (30, 1), (60, 1), (1, 20)):
        chart._interval_buttons[interval].click()
        payload, reset, kind = sent_payload()
        assert len(payload) == expected and reset and kind == "candlestick"
        assert chart._interval_buttons[interval].isChecked()
    chart.area_type_button.click()
    assert sent_payload()[2] == "area" and chart.area_type_button.isChecked()
    chart.candle_type_button.click()
    assert sent_payload()[2] == "candlestick" and chart.candle_type_button.isChecked()
    chart.set_interval(5)
    for invalid in (True, 1.0, 7):
        chart.set_interval(invalid)
        assert chart._interval == 5
    chart.set_candles("2330", ())
    assert chart._placeholder.isVisible()
    chart.web_view.hide.assert_called()
    chart.close()
    app.processEvents()


def test_quick_group_switch_discards_old_worker_and_reloads_once(monkeypatch) -> None:
    app = QApplication.instance() or QApplication([])
    monkeypatch.setattr("ui_qt.widgets.realtime_minute_chart.RealtimeMinuteChart", _Chart)

    class Signal:
        def __init__(self):
            self.callbacks = []
        def connect(self, callback):
            self.callbacks.append(callback)
        def emit(self, value=None):
            for callback in tuple(self.callbacks):
                callback() if value is None else callback(value)

    workers = []
    class Worker:
        def __init__(self, task):
            self.task = task
            self.finished, self.error, self.native_thread_finished = Signal(), Signal(), Signal()
            workers.append(self)
        def start(self):
            pass
        def deleteLater(self):
            pass
        def isRunning(self):
            return False

    class Service:
        def list_watchlists(self):
            return [{"watchlist_id": "default", "name": "預設"}, {"watchlist_id": "other", "name": "其他"}]
        def get_stocks(self, watchlist_id="default"):
            code = "2330" if watchlist_id == "default" else "2454"
            return [{"stock_code": code, "source": "manual"}]

    monkeypatch.setattr("ui_qt.views.realtime_market_view.TaskWorker", Worker)
    market = _Market()
    view = RealtimeMarketView(Service(), market_service=market, index_service=_IndexRef())
    try:
        view.show_watchlist()
        assert len(workers) == 2
        group_worker, first = workers
        group_worker.finished.emit(group_worker.task())
        group_worker.native_thread_finished.emit()
        view.group_combo.setCurrentIndex(view.group_combo.findData("other"))
        assert market.calls[-1] == ([], "")
        assert len(workers) == 2
        first.finished.emit(first.task())
        assert view._entries == []
        first.native_thread_finished.emit()
        assert len(workers) == 3
        second = workers[2]
        second.finished.emit(second.task())
        second.native_thread_finished.emit()
        assert view._entries == [("2454", "")]
        assert market.calls[-1] == (["2454"], "2454")
    finally:
        view.shutdown()
        view.close()
        app.processEvents()


def test_remove_manual_watchlist_row_never_deletes_same_stock_other_sources() -> None:
    app = QApplication.instance() or QApplication([])
    rows = [
        {"stock_code": "2330", "stock_name": "台積電", "source": "manual"},
        {"stock_code": "2330", "source": "research_bookmark", "research_bookmark": {"id": "saved"}},
    ]
    removed = []
    service = SimpleNamespace(get_stocks=lambda: rows, remove_stocks=lambda codes: removed.extend(codes))
    view = RealtimeMarketView(service, market_service=_Market(), index_service=_IndexRef())
    try:
        view._receive_watchlist(rows)
        view.table.selectRow(0)
        view._remove_selected_from_watchlist()
        assert removed == []
        assert "未移除" in view.status.text()
    finally:
        view.shutdown()
        view.close()
        app.processEvents()


def test_add_checks_actual_group_capacity_even_before_async_list_arrives() -> None:
    app = QApplication.instance() or QApplication([])
    rows = [{"stock_code": str(2000+i), "source": "manual"} for i in range(50)]
    added = []
    service = SimpleNamespace(get_stocks=lambda: rows,
                              add_stocks=lambda *_args, **_kwargs: added.append(True))
    view = RealtimeMarketView(service, market_service=_Market(), index_service=_IndexRef())
    try:
        view.symbol_edit.setText("9999")
        view._add_to_watchlist()
        assert added == []
        assert "50 檔上限" in view.status.text()
    finally:
        view.shutdown()
        view.close()
        app.processEvents()


def test_group_selection_sync_is_bidirectional_without_echo(monkeypatch, tmp_path) -> None:
    import time
    from tests.test_ui_qt_watchlist_groups import _close, _service
    from ui_qt.views.watchlist_view import WatchlistView

    app = QApplication.instance() or QApplication([])
    monkeypatch.setattr("ui_qt.widgets.realtime_minute_chart.RealtimeMinuteChart", _Chart)
    service = _service(tmp_path)
    service.add_stocks([{"stock_code": "2330", "stock_name": "預設"}])
    group = service.create_watchlist("另一組")
    service.add_stocks([{"stock_code": "2454", "stock_name": "另一組"}], watchlist_id=group)
    watch = WatchlistView(service)
    live = RealtimeMarketView(service, market_service=_Market(), index_service=_IndexRef())
    events = []
    watch.watchlistGroupChanged.connect(lambda value: events.append(("watch", value)))
    live.watchlistGroupChanged.connect(lambda value: events.append(("live", value)))
    watch.watchlistGroupChanged.connect(live.refresh_from_external)
    live.watchlistGroupChanged.connect(watch.refresh_from_external)
    try:
        watch._refresh_group_sidebar()
        live.show_watchlist()
        _wait_for_group_load(app, live)
        deadline = time.monotonic() + 5
        while live._worker is not None and time.monotonic() < deadline:
            app.processEvents()
            time.sleep(.01)
        target = next(i for i in range(watch.group_list_widget.count())
                      if watch.group_list_widget.item(i).data(Qt.ItemDataRole.UserRole) == group)
        watch.group_list_widget.setCurrentRow(target)
        assert live._group_id == group
        _wait_for_group_load(app, live)
        live.group_combo.setCurrentIndex(live.group_combo.findData("default"))
        assert watch._active_watchlist_id == "default"
        assert events == [("watch", group), ("live", "default")]
    finally:
        live.shutdown()
        deadline = time.monotonic() + 5
        while live._worker is not None and time.monotonic() < deadline:
            app.processEvents()
            time.sleep(.01)
        assert live._worker is None
        _wait_for_group_load(app, live)
        live.close()
        _close(app, watch)


def test_realtime_view_can_add_remove_and_switch_watchlist_groups(monkeypatch) -> None:
    app = QApplication.instance() or QApplication([])
    monkeypatch.setattr("ui_qt.widgets.realtime_minute_chart.RealtimeMinuteChart", _Chart)

    class _SyncWatchlistService:
        def __init__(self) -> None:
            self.groups = {"default": "預設觀察清單", "g2": "半導體"}
            self.items: dict[str, list[dict[str, str]]] = {
                "default": [{"stock_code": "2330", "stock_name": "台積電", "source": "manual"}],
                "g2": [{"stock_code": "2454", "stock_name": "聯發科", "source": "manual"}],
            }

        def list_watchlists(self):
            return [
                {"watchlist_id": gid, "name": name, "item_count": len(self.items[gid])}
                for gid, name in self.groups.items()
            ]

        def get_stocks(self, watchlist_id: str = "default"):
            return list(self.items.get(watchlist_id, []))

        def add_stocks(self, stocks, source: str = "manual", watchlist_id: str = "default") -> int:
            bucket = self.items.setdefault(watchlist_id, [])
            added = 0
            for row in stocks:
                code = row["stock_code"]
                if not any(item["stock_code"] == code for item in bucket):
                    bucket.append({"stock_code": code, "stock_name": row["stock_name"], "source": source})
                    added += 1
            return added

        def remove_stocks(self, codes, watchlist_id: str = "default") -> int:
            bucket = self.items.get(watchlist_id, [])
            before = len(bucket)
            self.items[watchlist_id] = [item for item in bucket if item["stock_code"] not in set(codes)]
            return before - len(self.items[watchlist_id])

        def query_stock_names(self, codes):
            return {code: f"名稱{code}" for code in codes}

    service = _SyncWatchlistService()
    market = _Market()
    view = RealtimeMarketView(service, market_service=market, index_service=_IndexRef())
    changed_events: list[str] = []
    view.watchlistChanged.connect(changed_events.append)
    view.show_watchlist()
    _wait_for_group_load(app, view)
    view._receive_watchlist(service.get_stocks("default"))
    assert view.group_combo.count() == 2

    view.symbol_edit.setText("2317")
    view._add_to_watchlist()
    assert any(item["stock_code"] == "2317" for item in service.get_stocks("default"))
    assert changed_events[-1] == "default"
    _wait_for_group_load(app, view)

    idx = view.group_combo.findData("g2")
    assert idx >= 0
    view.group_combo.setCurrentIndex(idx)
    view._receive_watchlist(service.get_stocks("g2"))
    assert [entry[0] for entry in view._entries] == ["2454"]

    view.table.selectRow(0)
    view._remove_selected_from_watchlist()
    assert service.get_stocks("g2") == []
    assert changed_events[-1] == "g2"

    view.shutdown()
    _wait_for_group_load(app, view)
    view.close()
    app.processEvents()


def test_realtime_view_updates_code_only_stock_name_from_live_quote(monkeypatch) -> None:
    app = QApplication.instance() or QApplication([])
    monkeypatch.setattr("ui_qt.widgets.realtime_minute_chart.RealtimeMinuteChart", _Chart)
    market = _Market()
    view = RealtimeMarketView(None, market_service=market, index_service=_IndexRef())
    view.show_watchlist()
    view._receive_watchlist([
        {"stock_code": "2330", "stock_name": "2330", "source": "manual"},
    ])
    assert view.table.item(0, 1).text() == "2330"
    market.current = MarketSnapshot(
        "connected",
        "已連線",
        {"2330": parse_quote({"symbol": "2330", "name": "台積電", "date": "2026-12-08", "lastPrice": 2130})},
        "2330",
        (),
        0,
    )
    view._last_table_update = 0.0
    view._update()
    assert view.table.item(0, 1).text() == "台積電"
    view.shutdown()
    view.close()
    app.processEvents()


def test_leader_buttons_follow_current_group_and_select_quote(monkeypatch) -> None:
    from dataclasses import replace
    app = QApplication.instance() or QApplication([])
    monkeypatch.setattr("ui_qt.widgets.realtime_minute_chart.RealtimeMinuteChart", _Chart)
    market = _Market()
    view = RealtimeMarketView(None, market_service=market, index_service=_IndexRef())
    day = datetime.now(ZoneInfo("Asia/Taipei")).date().isoformat()
    quotes = {code: parse_quote({"symbol": code, "date": day, "changePercent": pct})
              for code, pct in (("2330", 1), ("2303", -2), ("2317", 3), ("1101", 9), ("1102", -9))}
    quotes["1101"] = replace(quotes["1101"], is_trial=True)
    quotes["1102"] = replace(quotes["1102"], market_date="2000-01-01")
    market.current = replace(market.current, quotes=quotes)
    view.show_watchlist()
    view._receive_watchlist([{"stock_code": code, "source": "manual"} for code in quotes])
    up, down = view.leaders
    assert "2317" in up.text() and "2303" in down.text()
    down.click()
    assert view._focus == "2303" and view.table.currentRow() == 1
    up.click()
    assert view._focus == "2317" and view.table.currentRow() == 2
    view._receive_watchlist([{"stock_code": "2330", "source": "manual"}])
    assert "2330" in up.text() and down.isHidden()
    market.current = replace(market.current, status="disconnected")
    view._last_table_update = 0.0
    view._update()
    assert up.isHidden() and down.isHidden()
    view.shutdown()
    view.close()
    app.processEvents()


def test_live_filter_and_delta_update_do_not_change_subscriptions(monkeypatch) -> None:
    from dataclasses import replace
    from unittest.mock import Mock
    app = QApplication.instance() or QApplication([])
    monkeypatch.setattr("ui_qt.widgets.realtime_minute_chart.RealtimeMinuteChart", _Chart)
    market = _Market()
    view = RealtimeMarketView(None, market_service=market, index_service=_IndexRef())
    day = datetime.now(ZoneInfo("Asia/Taipei")).date().isoformat()
    quotes = {code: parse_quote({"symbol": code, "date": day, "changePercent": pct})
              for code, pct in (("2330", 1), ("2303", -2), ("2317", 0))}
    market.current = replace(market.current, quotes=quotes)
    view.show_watchlist()
    view._receive_watchlist([{"stock_code": code, "source": "manual"} for code in quotes])
    calls = list(market.calls)
    assert view.timer.interval() == 125
    view.row_filter.setCurrentIndex(2)
    assert [view.table.isRowHidden(i) for i in range(3)] == [True, False, True]
    assert "顯示 1／3 檔；統計為整組" in view.row_hint.text()
    assert view.filter_scope_label.isHidden()
    view.row_filter.setCurrentIndex(4)
    assert "顯示 0／3 檔；統計為整組" in view.row_hint.text()
    assert not view.filter_scope_label.isHidden()
    assert "試撮" in view.filter_scope_label.text()
    assert "統計仍涵蓋整組" in view.filter_scope_label.text()
    view.row_filter.setCurrentIndex(2)
    assert view.filter_scope_label.isHidden()
    assert not view.remove_watch_button.isEnabled()
    assert market.calls == calls
    probe = Mock(wraps=view.book.update_quote)
    monkeypatch.setattr(view.book, "update_quote", probe)
    updated = []
    view.table.itemChanged.connect(lambda item: updated.append(item.row()))
    view._last_table_update = 0
    view._update()
    assert not updated
    quotes["2303"] = replace(quotes["2303"], change_percent=Decimal("4.2"))
    view._last_table_update = 0
    view._update()
    assert set(updated) == {1} and view.table.isRowHidden(1)
    assert not probe.called
    view.leaders[0].click()
    assert view.row_filter.currentIndex() == 0 and view._focus == "2303"
    view.shutdown()
    view.close()
    app.processEvents()


def test_watchlist_shows_quote_change_amount_without_inventing_missing_values(monkeypatch) -> None:
    from dataclasses import replace

    app = QApplication.instance() or QApplication([])
    monkeypatch.setattr("ui_qt.widgets.realtime_minute_chart.RealtimeMinuteChart", _Chart)
    market = _Market()
    view = RealtimeMarketView(None, market_service=market, index_service=_IndexRef())
    day = datetime.now(ZoneInfo("Asia/Taipei")).date().isoformat()
    quotes = {
        code: parse_quote({"symbol": code, "date": day, "change": change, "changePercent": pct})
        for code, change, pct in (("2382", 3, 1.05), ("2330", -80, -3.73), ("2317", 0, 0), ("2454", None, 1))
    }
    try:
        market.current = replace(market.current, quotes=quotes)
        view.show_watchlist()
        view._receive_watchlist([{"stock_code": code, "source": "manual"} for code in quotes])
        view.resize(1200, 800)
        view.show()
        app.processEvents()
        assert view.table.horizontalHeaderItem(3).text() == "漲跌（元）"
        assert not view.table.isColumnHidden(3)
        assert [view.table.item(row, 3).text() for row in range(4)] == ["+3.00", "-80.00", "0.00", "—"]
        assert view.table.item(3, 4).text() == "+1.00%"
        assert view.table.horizontalHeader().length() <= view.table.viewport().width()
    finally:
        view.shutdown()
        view.close()


def test_main_routes_only_general_current_stock_to_live_panel() -> None:
    app = QApplication.instance() or QApplication([])
    market = _Market()
    view = RealtimeMarketView(None, market_service=market, index_service=_IndexRef())
    current = object()
    report = SimpleNamespace(context=SimpleNamespace(stock_code="2330", source_kind="explicit_latest_stock_research"))
    workspace = SimpleNamespace(
        report_view=report, general_report_page=current,
        content_stack=SimpleNamespace(currentWidget=lambda: current),
        report_tabs=SimpleNamespace(currentWidget=lambda: report),
    )
    host = SimpleNamespace(
        realtime_market_view=view, workspace_stack=SimpleNamespace(currentWidget=lambda: workspace),
        workspace_widgets={"stock_research": workspace}, stock_research_workspace=workspace,
        _shutdown_close_requested=False,
    )
    MainWindow._sync_realtime_market(host)
    assert market.calls[-1] == (["2330"], "2330")
    report.context.source_kind = "watchlist_current_stock_research"
    MainWindow._sync_realtime_market(host)
    assert market.calls[-1] == (["2330"], "2330")
    report.context.source_kind = "technical_price_saved_source"
    MainWindow._sync_realtime_market(host)
    assert market.calls[-1] == ([], "")
    view.shutdown()
    view.close()
    app.processEvents()


def test_saved_report_without_context_can_request_current_quote() -> None:
    app = QApplication.instance() or QApplication([])
    workspace = StockResearchWorkspace(SimpleNamespace(read_report=lambda *_args, **_kwargs: None))
    report = StockResearchReportDTO(stock_code="2330", stock_name="台積電", as_of="2026-10-16")
    snapshot = create_stock_research_report_projection_snapshot(report)
    requested = []
    workspace.currentQuoteRequested.connect(requested.append)
    workspace.show_saved_report_snapshot(snapshot)
    assert not workspace.current_quote_button.isHidden()
    workspace.current_quote_button.click()
    assert len(requested) == 1
    assert requested[0].stock_code == "2330"
    assert workspace.saved_report_view.get_loaded_report_snapshot().canonical_json == snapshot.canonical_json
    workspace.request_close()
    workspace.close()
    app.processEvents()


def test_current_quote_action_opens_independent_current_source() -> None:
    original = ResearchStockContextDTO(stock_code="2330", source_kind="daily_market_research_snapshot",
                                       source_snapshot_id="pinned")
    received = []
    host = SimpleNamespace(_coerce_stock_research_context=lambda value: value,
                           _open_latest_bookmark_research=received.append)
    MainWindow._open_current_stock_quote(host, original)
    assert len(received) == 1
    assert received[0].source_kind == "explicit_latest_stock_research"
    assert original.source_kind == "daily_market_research_snapshot"


def test_recent_report_populates_name_without_losing_research_identity() -> None:
    store = ResearchSessionStore()
    context = ResearchStockContextDTO(stock_code="2330", source_kind="explicit_latest_stock_research",
                                      source_snapshot_id="source-pin")
    store.set_stock_context(context)
    recorded = []
    host = SimpleNamespace(
        research_session_store=store,
        stock_lookup_landing=SimpleNamespace(record_recent_query=lambda *args, **kwargs: recorded.append((args, kwargs))),
        stock_research_workspace=SimpleNamespace(report_view=SimpleNamespace(loaded_request_context=context)),
    )
    MainWindow._record_stock_lookup_recent_report(host, SimpleNamespace(
        stock_code="2330", stock_name="台積電", price_points=(), as_of="2026-12-08",
    ))
    updated = store.get_snapshot().stock_context
    assert updated is not None and updated.stock_name == "台積電"
    assert updated.source_snapshot_id == "source-pin"
    assert recorded[0][0] == ("2330", "台積電")


def test_order_book_stylesheet_targets_realtime_order_book_and_fits_five_rows() -> None:
    from ui_qt.views.realtime_market_view import RealtimeQuotePanel

    app = QApplication.instance() or QApplication([])
    panel = RealtimeQuotePanel(collapsed_by_default=False)
    try:
        panel.resize(360, 260)
        panel.show()
        app.processEvents()
        sheet = panel.table.styleSheet()
        assert panel.table.objectName() == "realtimeOrderBook"
        assert "QTableWidget#realtimeOrderBook::item" in sheet
        assert "QTableWidget#realtimeOrderBook QHeaderView::section" in sheet
        assert "QTableWidget#realtimeWatchlist" not in sheet
        header_h = panel.table.horizontalHeader().height()
        rows_h = sum(panel.table.rowHeight(r) for r in range(5))
        assert header_h + rows_h <= panel.table.height(), (
            f"五檔表表頭({header_h}) + 五列({rows_h}) 超過固定高度({panel.table.height()})"
        )
    finally:
        panel.close()
        app.processEvents()


def test_realtime_view_timer_adapts_for_intraday_after_hours_offline_and_minimize() -> None:
    from datetime import datetime
    from decimal import Decimal
    import time as _time
    from zoneinfo import ZoneInfo
    from app_module.realtime_market import LiveQuote, MarketSnapshot
    from ui_qt.views.realtime_market_view import RealtimeMarketView

    app = QApplication.instance() or QApplication([])
    today = datetime.now(ZoneInfo("Asia/Taipei")).date().isoformat()
    now_dt = datetime.now(ZoneInfo("Asia/Taipei"))

    class _FakeService:
        def __init__(self) -> None:
            self._snap = MarketSnapshot(
                status="disconnected",
                message="offline",
                quotes={},
                focus="",
                candles=(),
                candle_revision=0,
            )

        def snapshot(self) -> MarketSnapshot:
            return self._snap

        def set_symbols(self, symbols, focus="") -> None:
            pass

        def retry(self) -> None:
            pass

        def close(self) -> None:
            pass

    class _FakeIndexService:
        def start(self) -> None:
            pass

        def pause(self) -> None:
            pass

        def refresh(self) -> None:
            pass

        def close(self) -> None:
            pass

        def snapshot(self):
            from app_module.market_index_reference import IndexReferenceSnapshot
            return IndexReferenceSnapshot(status="idle", message="", quotes=())

    svc = _FakeService()
    view = RealtimeMarketView(None, market_service=svc, index_service=_FakeIndexService())
    try:
        view.show()
        view.show_watchlist()
        app.processEvents()

        # 1) 離線狀態 -> 降頻至 1000ms
        view._update()
        assert view.timer.interval() == 1000

        # 2) 盤中即時串流 -> 切回 125ms
        svc._snap = MarketSnapshot(
            status="connected",
            message="ok",
            quotes={
                "2330": LiveQuote(
                    symbol="2330",
                    name="台積電",
                    last_price=Decimal("1000"),
                    change=Decimal("15"),
                    change_percent=Decimal("1.5"),
                    volume=10000,
                    bids=(),
                    asks=(),
                    last_trade=None,
                    market_date=today,
                    source_timestamp=None,
                    received_at=now_dt,
                    received_monotonic=_time.monotonic(),
                    source="stream",
                    is_close=False,
                    is_trial=False,
                )
            },
            focus="2330",
            candles=(),
            candle_revision=0,
        )
        view._update()
        assert view.timer.interval() == 125

        # 3) 盤後已收盤 -> 降頻至 1000ms
        svc._snap = MarketSnapshot(
            status="connected",
            message="closed",
            quotes={
                "2330": LiveQuote(
                    symbol="2330",
                    name="台積電",
                    last_price=Decimal("1000"),
                    change=Decimal("15"),
                    change_percent=Decimal("1.5"),
                    volume=10000,
                    bids=(),
                    asks=(),
                    last_trade=None,
                    market_date=today,
                    source_timestamp=None,
                    received_at=now_dt,
                    received_monotonic=_time.monotonic(),
                    source="stream",
                    is_close=True,
                    is_trial=False,
                )
            },
            focus="2330",
            candles=(),
            candle_revision=0,
        )
        view._update()
        assert view.timer.interval() == 1000

        # 4) 最小化 -> 停止 timer；恢復 -> 重啟 timer
        assert view.timer.isActive()
        view._handle_minimize_state(True)
        assert not view.timer.isActive()
        view._handle_minimize_state(False)
        assert view.timer.isActive()
    finally:
        view.shutdown()
        view.close()
        view.deleteLater()
        app.processEvents()
