from __future__ import annotations

from dataclasses import replace
import json
from pathlib import Path
from types import SimpleNamespace
import time

import pytest
from PySide6.QtCore import QPoint
from PySide6.QtWidgets import QApplication, QPushButton, QWidget
from PySide6.QtTest import QTest

from app_module.journal_service import JournalService
from app_module.personal_journal_paths import resolve_personal_journal_paths
from app_module.research_timeline_service import ResearchTimelineService
from app_module.stock_research_report_notes import StockResearchReportNoteService
from app_module.stock_research_report_snapshot_codec import create_stock_research_report_projection_snapshot
from decision_module.strategies.registry import StrategyRegistry
from tests.test_stock_research_report_snapshot_codec import _report
from ui_qt.main import MainWindow
from ui_qt.views.backtest_view import BacktestView
from ui_qt.views.stock_research_workspace import StockResearchWorkspace


def _app():
    return QApplication.instance() or QApplication([])


class _Combo:
    def __init__(self, strategy_id: str, label: str):
        self.strategy_id = strategy_id
        self.label = label
        self.index = 0

    def findData(self, value):
        return 0 if value == self.strategy_id else -1

    def setCurrentIndex(self, index):
        self.index = index

    def currentData(self):
        return self.strategy_id

    def currentText(self):
        return self.label


class _BacktestHost:
    can_select_registered_strategy = staticmethod(BacktestView.can_select_registered_strategy)
    select_registered_strategy = BacktestView.select_registered_strategy

    def __init__(self, strategy_id: str, label: str):
        self.strategy_combo = _Combo(strategy_id, label)
        self.strategy_desc = SimpleNamespace(text=lambda: "登記策略")
        self._library_strategy_pin = None
        self.changed = 0
        self.collapsed = True

    def _on_strategy_changed(self):
        self.changed += 1

    def _set_config_panel_collapsed(self, collapsed):
        self.collapsed = collapsed

    def _get_default_strategy_config(self):
        return {}

    def _get_strategy_params(self):
        return {}


class _Status:
    def __init__(self):
        self.messages = []

    def showMessage(self, message):
        self.messages.append(message)


class _Stack:
    def __init__(self, current):
        self.current = current

    def currentWidget(self):
        return self.current

    def setCurrentWidget(self, widget):
        self.current = widget


class _ProductShell:
    def __init__(self):
        self.routes = []
        self.origins = []
        self._detail_origin = ""

    def activate_route(self, route):
        self.routes.append(route)

    def set_detail_origin(self, origin):
        self._detail_origin = origin
        self.origins.append(origin)


def _report_route_context(tmp_path: Path):
    paths = resolve_personal_journal_paths(
        tmp_path / "data",
        personal_root=tmp_path / "personal",
    )
    journal = JournalService(
        SimpleNamespace(output_root=paths.personal_paths.legacy_output_root),
        journal_paths=paths,
    )
    note_service = StockResearchReportNoteService(journal)
    report, context = _report()
    snapshot = create_stock_research_report_projection_snapshot(report, context)
    saved = note_service.save(snapshot, "原始報告判斷\n保留全文", revision_id="route-report-1")
    timeline_service = ResearchTimelineService(
        journal,
        report_note_service=note_service,
    )
    entry = next(item for item in timeline_service.read().entries if item.kind == "report")
    return journal, note_service, timeline_service, saved, entry


def _timeline_host(app, workspace, timeline_service, entry):
    timeline_page = object()
    pending = []
    host = SimpleNamespace(
        _shutdown_close_requested=False,
        _timeline_detail_entry=None,
        _timeline_original_worker=None,
        _timeline_original_workers=set(),
        research_timeline_service=timeline_service,
        research_timeline_view=SimpleNamespace(
            _selected=entry,
            capture_view_state=lambda: (entry, 23),
            restore_view_state=lambda state: restored_state.append(state),
        ),
        stock_research_workspace=workspace,
        workspace_widgets={"research_timeline": timeline_page, "stock_research": workspace},
        workspace_stack=_Stack(timeline_page),
        product_shell=_ProductShell(),
        statusBar=lambda: _Status(),
    )
    restored_state = []
    host.restored_timeline_state = restored_state
    host.product_shell.activate_route = lambda route, *, preserve_view_state=False: (
        host.product_shell.routes.append(route),
        host.workspace_stack.setCurrentWidget(timeline_page) if route == "journal" else None,
    )
    host._verify_timeline_entry = lambda selected, completed: pending.append((selected, completed))
    host._select_main_workspace = lambda key: host.workspace_stack.setCurrentWidget(
        workspace if key == "stock_research" else timeline_page
    )
    return host, pending, timeline_page


def test_mainwindow_timeline_and_empty_comparison_routes(tmp_path, monkeypatch):
    """從可見子頁操作原視窗，不以替身路由或股票代號取代選取。"""
    from app_module.application_bootstrap import _PORTABLE_KEYS
    from app_module.market_index_reference import IndexReferenceSnapshot
    from app_module.realtime_market import MarketSnapshot

    class MarketStub:
        def __init__(self):
            self.calls = []

        def set_symbols(self, symbols, focus=""):
            self.calls.append((list(symbols), focus))

        def snapshot(self):
            return MarketSnapshot("connected", "測試行情", {}, "", (), 0)

        def retry(self):
            pass

        def close(self):
            pass

    class ChartStub(QWidget):
        def set_candles(self, _symbol, _candles, _message=""):
            pass

    class IndexStub:
        def start(self):
            pass

        def pause(self):
            pass

        def close(self):
            pass

        def refresh(self):
            pass

        def snapshot(self):
            return IndexReferenceSnapshot("idle", "測試大盤", ())

    monkeypatch.setattr("ui_qt.views.realtime_market_view.RealtimeMarketService", MarketStub)
    monkeypatch.setattr("ui_qt.views.realtime_market_view.MarketIndexReferenceService", IndexStub)
    monkeypatch.setattr("ui_qt.widgets.realtime_minute_chart.RealtimeMinuteChart", ChartStub)

    for name in _PORTABLE_KEYS:
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("PROFILE", "test")
    monkeypatch.setenv("DATA_ROOT", str(tmp_path / "data"))
    monkeypatch.setenv("OUTPUT_ROOT", str(tmp_path / "output"))
    personal_root = tmp_path / "personal"
    watchlist_source = tmp_path / "watchlist-source.json"
    watchlist_source.write_text(json.dumps({
        "version": 1, "name": "isolated", "description": "test",
        "created_at": "2026-10-11T00:00:00+08:00",
        "updated_at": "2026-10-11T00:00:00+08:00", "items": [],
    }), encoding="utf-8")
    monkeypatch.setenv("PERSONAL_DATA_ROOT", str(personal_root))
    monkeypatch.setenv("PERSONAL_WATCHLIST_SOURCE", str(watchlist_source))
    monkeypatch.setenv("PERSONAL_JOURNAL_ROOT", str(personal_root))
    monkeypatch.setenv("PERSONAL_JOURNAL_MODE", "personal")
    monkeypatch.setenv("PERSONAL_STORE_ROOT", str(personal_root))
    monkeypatch.setenv("PERSONAL_STORE_MODE", "personal")
    monkeypatch.setenv("BALDR_CONFIG", str(tmp_path / "baldr-config.json"))
    monkeypatch.setenv("RUNTIME_STATE_ROOT", str(tmp_path / "runtime"))
    monkeypatch.setenv("RESEARCH_STATE_ROOT", str(tmp_path / "registry"))
    monkeypatch.setenv("OFFICIAL_CALENDAR_CACHE_PATH", str(tmp_path / "calendar"))
    meta = tmp_path / "data" / "_test" / "meta_data"
    meta.mkdir(parents=True)
    (meta / "companies.csv").write_text(
        "stock_id,stock_name,industry_category\n2330,合成公司,半導體業\n", encoding="utf-8-sig"
    )
    app = _app()
    window = MainWindow()
    window.resize(1280, 760)
    window.show()
    app.processEvents()
    try:
        report, context = _report()
        snapshot = create_stock_research_report_projection_snapshot(report, context)
        StockResearchReportNoteService(window.journal_service).save(
            snapshot, "整合測試研究紀錄", revision_id="route-test-report"
        )
        timeline = window.research_timeline_view
        # 使啟動時較早的背景讀取失效，使用此隔離 Journal 的真實讀回結果。
        timeline._generation += 1
        timeline._receive(timeline._generation, window.research_timeline_service.read())
        entry = next(entry for entry in timeline._entries if entry.record_id == "route-test-report")
        shell = window.product_shell
        shell.activate_route("journal")
        assert timeline.select_entry(entry)
        for target, via_tab in (("journal", False), ("journal", True),
                                ("lifecycle", False), ("lifecycle", True)):
            timeline.entries_table.setFocus()
            app.processEvents()
            assert QApplication.focusWidget() is timeline.entries_table
            page = window.workspace_widgets["research_timeline"]
            button = page.findChild(QPushButton, f"timelineLegacyAction_{target}")
            assert button is not None and button.isVisible()
            button.click()
            app.processEvents()
            assert window.workspace_stack.currentWidget() is window.workspace_widgets["portfolio"]
            assert shell.route_id == "journal"
            if via_tab:
                shell.subnav._buttons["journal"].click()
            else:
                shell.return_button.click()
            app.processEvents()
            assert window.workspace_stack.currentWidget() is page
            assert timeline._selected is entry
            assert QApplication.focusWidget() is timeline.entries_table

        timeline.stock_filter.setText(entry.stock_code)
        timeline.open_original_button.click()
        deadline = time.monotonic() + 10
        while shell._detail_origin != "journal" and time.monotonic() < deadline:
            app.processEvents()
            QTest.qWait(10)
        detail = window.stock_research_workspace
        assert window.workspace_stack.currentWidget() is detail
        assert f"標的：{entry.stock_code}" in detail.context_identity_label.text()
        detail.workspace_return_button.click()
        deadline = time.monotonic() + 10
        while window.workspace_stack.currentWidget() is detail and time.monotonic() < deadline:
            app.processEvents()
            QTest.qWait(10)
        assert window.workspace_stack.currentWidget() is window.workspace_widgets["research_timeline"]
        assert timeline.selected_entry is entry
        assert timeline.stock_filter.text() == entry.stock_code

        shell.activate_route("performance")
        comparison = window.backtest_view.run_registry_compare_widget
        deadline = time.monotonic() + 10
        while comparison._run_list_loading and time.monotonic() < deadline:
            app.processEvents()
            QTest.qWait(10)
        assert comparison._run_list_snapshot_loaded and not comparison._run_list_error
        assert not comparison._all_runs
        assert comparison.open_backtest_button.isVisible()
        executions = []
        window.backtest_view.executionStarted.connect(lambda: executions.append(True))
        comparison.open_backtest_button.click()
        app.processEvents()
        assert shell.route_id == "backtests"
        assert window.workspace_stack.currentWidget() is window.workspace_widgets["backtest"]
        for collapsed in (True, False):
            window.backtest_view._set_config_panel_collapsed(collapsed)
            shell.activate_route("performance")
            assert window.backtest_view.config_pane.isHidden()
            shell.activate_route("backtests")
            app.processEvents()
            assert window.backtest_view._config_panel_collapsed is collapsed
            assert window.backtest_view.config_pane.isHidden() is collapsed
        assert executions == []

        portfolio = window.portfolio_view
        manual_reads = []
        original_read = portfolio._start_refresh_worker

        def count_manual_read():
            manual_reads.append(shell.route_id)
            original_read()

        monkeypatch.setattr(portfolio, "_start_refresh_worker", count_manual_read)
        shell.activate_route("paper")
        app.processEvents()
        assert portfolio._visible_secondary_tab == "paper"
        assert not manual_reads
        shell.activate_route("positions")
        app.processEvents()
        assert manual_reads == ["positions"]
        assert portfolio.manual_account_panel.isVisible()

        shell.set_detail_origin("journal")
        report_view = window.stock_research_workspace.report_view
        assert shell.return_button.isHidden()
        assert not shell.global_search_button.isHidden()
        assert report_view.search_panel.isHidden()
        assert report_view.return_button.isHidden()
        shell.activate_route("lookup")
        assert not report_view._suppress_shell_duplicate_nav
        landing = window.stock_lookup_landing
        assert landing.query_edit is None
        landing.set_watchlist_entries([("2317", "鴻海")])
        landing.record_recent_query("2382", "廣達")
        for code, container in (
            ("2317", landing._watchlist_buttons_host),
            ("2382", landing._recent_buttons_host),
            ("0050", landing),
        ):
            button = next(b for b in container.findChildren(QPushButton) if b.text().startswith(code))
            button.click()
            assert window.workspace_stack.currentWidget() is window.stock_research_workspace
            assert report_view.context.stock_code == code
            assert report_view.context.source_kind == "explicit_latest_stock_research"
            deadline = time.monotonic() + 10
            while (window.stock_research_workspace.is_busy() or report_view._loaded_report is None) and time.monotonic() < deadline:
                app.processEvents()
                QTest.qWait(10)
            assert not window.stock_research_workspace.is_busy()
            assert report_view._loaded_report is not None
            assert report_view._loaded_report.stock_code == code
            window.stock_research_workspace.workspace_return_button.click()
            assert window.workspace_stack.currentWidget() is landing

        live = window.realtime_market_view
        live.watchlist_service = SimpleNamespace(get_stocks=lambda: [
            {"stock_code": "2330", "stock_name": "合成公司", "source": "manual"},
        ])
        shell.activate_route("realtime")
        deadline = time.monotonic() + 10
        while live._worker is not None and time.monotonic() < deadline:
            app.processEvents()
            QTest.qWait(10)
        assert live._entries == [("2330", "合成公司")]
        assert live.market_service.calls[-1] == (["2330"], "2330")
        live.open_button.click()
        app.processEvents()
        assert window.workspace_stack.currentWidget() is window.stock_research_workspace
        assert report_view.context.stock_code == "2330"
        assert not window.realtime_quote_panel.isHidden()
        assert live.market_service.calls[-1] == (["2330"], "2330")
        window.stock_research_workspace.workspace_return_button.click()
        assert window.workspace_stack.currentWidget() is live
        assert shell.route_id == "realtime"

        window.resize(1000, 680)
        shell.activate_route("data")
        app.processEvents()
        update = window.update_view
        viewport = update.content_scroll.viewport()
        button = update.quick_update_all_btn
        assert viewport.rect().contains(button.rect().translated(button.mapTo(viewport, QPoint())))
    finally:
        from ui_qt.main import _drain_qt_deferred_deletes
        from tests.test_ui_qt_partial_data_startup import _wait_until_closed

        window.close()
        _wait_until_closed(window, app)
        _drain_qt_deferred_deletes(app, (window,))


def test_strategy_library_route_selects_only_current_registered_version_without_execution(monkeypatch):
    _app()
    import decision_module.strategies  # 載入正式登記策略，測試只讀 registry metadata。

    strategy_id = "baseline_score_threshold"
    current = StrategyRegistry.get_strategy_meta(strategy_id)
    assert current is not None
    current_version = current.get("version", current.get("strategy_version"))
    historical = StrategyRegistry.get_strategy_meta(strategy_id, version="1.0")
    assert historical is not None
    assert current_version != "1.0"
    assert BacktestView.can_select_registered_strategy(strategy_id, current_version)
    assert not BacktestView.can_select_registered_strategy(strategy_id, "1.0")

    backtest = _BacktestHost(strategy_id, current["name"])
    activated = []
    status = _Status()
    host = SimpleNamespace(
        _shutdown_close_requested=False,
        backtest_view=backtest,
        product_shell=SimpleNamespace(activate_route=activated.append),
        statusBar=lambda: status,
    )
    MainWindow._open_library_strategy(host, strategy_id, current_version)

    assert backtest._library_strategy_pin == (strategy_id, current_version)
    assert backtest.changed == 1 and backtest.collapsed is False
    assert activated == ["backtests"]
    assert not hasattr(backtest, "execute")

    original_reader = StrategyRegistry.get_strategy_meta

    def changed_registry(requested_id, *, version=None):
        metadata = original_reader(requested_id, version=version)
        if requested_id == strategy_id and version is None and metadata is not None:
            metadata = dict(metadata)
            metadata["version"] = "9.9.9"
        return metadata

    monkeypatch.setattr(StrategyRegistry, "get_strategy_meta", changed_registry)
    with pytest.raises(ValueError, match="版本已不再"):
        BacktestView._selected_strategy_spec(backtest)


def test_timeline_report_route_fresh_reads_saved_note_then_returns_to_timeline(tmp_path):
    app = _app()
    journal, note_service, timeline_service, saved, entry = _report_route_context(tmp_path)
    workspace = StockResearchWorkspace(
        SimpleNamespace(read_report=lambda *_args, **_kwargs: pytest.fail("不應載入最新報告")),
        report_note_service=note_service,
    )
    host, pending, timeline_page = _timeline_host(app, workspace, timeline_service, entry)
    try:
        MainWindow._open_timeline_original(host, entry)
        assert len(pending) == 1 and pending[0][0] is entry
        selected, completed = pending.pop()
        completed(timeline_service.read_original(selected))

        assert host.workspace_stack.currentWidget() is workspace
        assert workspace.saved_report_view is not None
        assert workspace.report_tabs.currentWidget() is workspace.saved_report_view
        assert workspace.saved_report_view._saved_projection_snapshot.canonical_json == saved.snapshot.canonical_json
        assert workspace.saved_report_view._saved_projection_snapshot.canonical_json == entry.reference.snapshot.canonical_json
        assert host._timeline_detail_entry is entry
        assert host.product_shell.origins == ["journal"]

        assert MainWindow._return_from_timeline_detail(host) is True
        assert len(pending) == 1
        selected, completed = pending.pop()
        completed(timeline_service.read_original(selected))
        assert host.product_shell.routes == ["journal"]
        assert host.restored_timeline_state == [(entry, 23)]
        assert host._timeline_detail_entry is None
        assert host.workspace_stack.currentWidget() is timeline_page
    finally:
        workspace.close()


def test_late_timeline_original_result_does_not_navigate_after_selection_changes(tmp_path):
    app = _app()
    _journal, note_service, timeline_service, _saved, entry = _report_route_context(tmp_path)
    report, context = _report()
    second_snapshot = create_stock_research_report_projection_snapshot(
        replace(report, shared_daily_features={**report.shared_daily_features, "variant": "second"}),
        context,
    )
    second = note_service.save(
        second_snapshot,
        "另一筆保存判斷",
        revision_id="route-report-2",
    )
    second_entry = next(
        item for item in timeline_service.read().entries
        if item.record_id == second.revision_id
    )
    workspace = StockResearchWorkspace(
        SimpleNamespace(read_report=lambda *_args, **_kwargs: pytest.fail("不應載入最新報告")),
        report_note_service=note_service,
    )
    host, pending, timeline_page = _timeline_host(app, workspace, timeline_service, entry)
    try:
        MainWindow._open_timeline_original(host, entry)
        selected, completed = pending.pop()
        host.research_timeline_view._selected = second_entry
        completed(timeline_service.read_original(selected))

        assert host.workspace_stack.currentWidget() is timeline_page
        assert host._timeline_detail_entry is None
        assert host.product_shell.origins == []
    finally:
        workspace.close()


def test_late_timeline_return_does_not_take_over_after_leaving_report_detail(tmp_path):
    app = _app()
    _journal, note_service, timeline_service, _saved, entry = _report_route_context(tmp_path)
    workspace = StockResearchWorkspace(
        SimpleNamespace(read_report=lambda *_args, **_kwargs: pytest.fail("不應載入最新報告")),
        report_note_service=note_service,
    )
    host, pending, _timeline_page = _timeline_host(app, workspace, timeline_service, entry)
    try:
        MainWindow._open_timeline_original(host, entry)
        selected, completed = pending.pop()
        completed(timeline_service.read_original(selected))
        assert host.workspace_stack.currentWidget() is workspace
        assert host.product_shell._detail_origin == "journal"

        assert MainWindow._return_from_timeline_detail(host) is True
        selected, completed = pending.pop()
        host.workspace_stack.setCurrentWidget(object())
        completed(timeline_service.read_original(selected))

        assert host.product_shell.routes == []
        assert host.workspace_stack.currentWidget() is not workspace
    finally:
        workspace.close()
