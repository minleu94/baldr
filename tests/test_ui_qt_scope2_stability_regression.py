"""Scope 2 穩定性、QWidgetItem 生命週期與背景 Worker 排空回歸測試。"""

from __future__ import annotations

import os
import threading
import time
from datetime import date
from decimal import Decimal
from pathlib import Path
from types import SimpleNamespace

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QCoreApplication, QEvent, QObject, Qt, Slot
from PySide6.QtWidgets import QApplication, QLabel, QVBoxLayout, QWidget
from shiboken6 import isValid

from app_module.broker_flow_dashboard_dtos import BrokerFlowDashboardQuery
from app_module.broker_flow_dashboard_query_service import BrokerFlowDashboardQueryService
from app_module.research_session import ResearchStockContextDTO
from app_module.stock_research_report_dtos import StockResearchReportDTO
from app_module.watchlist_service import WatchlistService
from decision_module.flow_contracts import (
    FlowSignalDTO,
    SmartMoneySummaryDTO,
    StockFlowAggregation,
)
from tests.test_ui_qt_industry_theme_map_view import _snapshot as _sample_theme_snapshot
from ui_qt.main import MainWindow
from ui_qt.views.industry_theme_map_view import IndustryThemeMapView
from ui_qt.views.smart_money.smart_money_flow_view import SmartMoneyFlowView
from ui_qt.views.stock_research_report_view import StockResearchReportView
from ui_qt.views.watchlist_view import WatchlistView
from ui_qt.widgets.industry_rotation_chart import (
    IndustryRotationChartWidget,
    IndustryRotationItem,
)
from ui_qt.widgets.screener_drawer import ScreenerDrawer
from ui_qt.widgets.technical_universe_bookmark_controls import (
    DailyMarketTechnicalUniverseV4BookmarkControls,
)
from ui_qt.workers.task_worker import TaskWorker, running_task_workers


def _app() -> QApplication:
    return QApplication.instance() or QApplication([])


def _drain_events_and_workers(
    app: QApplication,
    extra_workers: list[TaskWorker] | None = None,
    *,
    timeout_seconds: float = 5.0,
) -> None:
    """排空 Qt 事件與所有受管 TaskWorker，避免測試結束殘留背景執行緒。"""
    deadline = time.monotonic() + timeout_seconds
    while time.monotonic() < deadline:
        app.processEvents()
        QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
        active_extra = [w for w in (extra_workers or ()) if _safe_is_running(w)]
        if not running_task_workers() and not active_extra:
            app.processEvents()
            QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
            return
        time.sleep(0.005)
    app.processEvents()
    assert running_task_workers() == ()


def _safe_is_running(worker: object) -> bool:
    try:
        return bool(worker.isRunning())  # type: ignore[attr-defined]
    except RuntimeError:
        return False


def _wait_view_idle(app: QApplication, view: StockResearchReportView) -> None:
    deadline = time.monotonic() + 3.0
    while view.is_busy() and time.monotonic() < deadline:
        app.processEvents()
        time.sleep(0.005)
    app.processEvents()
    assert not view.is_busy()


def test_stock_research_report_view_repeated_reload_compact_header_and_task_worker_stability(
    tmp_path: Path, monkeypatch
) -> None:
    """重複切換緊湊標頭、導航列、LRU 快取與重載並建立 TaskWorker 不應發生 C++ wrapper 崩潰。"""
    monkeypatch.setenv("DATA_ROOT", str(tmp_path / "data"))
    monkeypatch.setenv("OUTPUT_ROOT", str(tmp_path / "output"))
    app = _app()

    service = SimpleNamespace(
        config=SimpleNamespace(
            data_root=tmp_path / "data",
            output_root=tmp_path / "output",
            meta_data_dir=tmp_path / "meta",
        ),
        read_report=lambda code, **_kwargs: StockResearchReportDTO(
            stock_code=code,
            stock_name=f"測試股{code}",
        ),
    )
    view = StockResearchReportView(service)
    rt_stub = QWidget(view.identity_quote_row)
    rt_stub.setMinimumWidth(320)
    rt_stub.setFixedHeight(28)
    workers: list[TaskWorker] = []

    try:
        view.enable_product_layout()
        view.attach_realtime_quote_panel(rt_stub)
        rt_stub.show()
        view.resize(1280, 760)
        view.show()
        app.processEvents()

        ctx_2330 = ResearchStockContextDTO(
            stock_code="2330",
            source_kind="explicit_latest_stock_research",
            source_workspace="stock_lookup",
            ml_scope_mode="current_stock_research",
        )
        ctx_2382 = ResearchStockContextDTO(
            stock_code="2382",
            source_kind="explicit_latest_stock_research",
            source_workspace="stock_lookup",
            ml_scope_mode="current_stock_research",
        )

        for idx in range(36):
            view.set_shell_duplicate_nav_suppressed(idx % 2 == 0)
            view.resize(740 if idx % 2 == 0 else 1280, 740)
            view.set_context(ctx_2330 if idx % 2 == 0 else ctx_2382)
            app.processEvents()

            if idx % 3 == 0:
                view._reload()

            worker = TaskWorker(lambda n=idx: n)
            workers.append(worker)
            worker.start()
            _wait_view_idle(app, view)
            assert worker.wait(2000)
            app.processEvents()

        assert view._loaded_report is not None
        assert view._loaded_report.stock_code in {"2330", "2382"}
    finally:
        view.request_close()
        _drain_events_and_workers(app, workers)
        view.close()
        rt_stub.deleteLater()
        app.processEvents()
        assert running_task_workers() == ()


def test_screener_drawer_repeated_borrow_restore_and_task_worker_stability() -> None:
    """ScreenerDrawer 重複借用與歸還控制項後建立 TaskWorker 不應殘留懸空 QWidgetItem。"""
    app = _app()
    host = QWidget()
    host_layout = QVBoxLayout(host)
    control = QLabel("篩選條件控制項", host)
    sibling = QLabel("底部摘要", host)
    host_layout.addWidget(control, 0, Qt.AlignmentFlag.AlignLeft)
    host_layout.addWidget(sibling, 1)
    drawer = ScreenerDrawer(host)
    workers: list[TaskWorker] = []

    try:
        host.resize(1024, 720)
        host.show()
        app.processEvents()

        for idx in range(34):
            drawer.open_panel("conditions")
            assert drawer.borrow_control(control) is True
            assert control.parentWidget() is not host
            app.processEvents()

            if idx % 2 == 0:
                drawer.open_panel("source")
            else:
                drawer.close_panel()
            app.processEvents()
            assert control.parentWidget() is host
            assert host_layout.indexOf(control) == 0

            worker = TaskWorker(lambda n=idx: n * 2)
            workers.append(worker)
            worker.start()
            assert worker.wait(2000)
            app.processEvents()
    finally:
        drawer.close_panel()
        host.close()
        host.deleteLater()
        _drain_events_and_workers(app, workers)
        assert running_task_workers() == ()


def test_hidden_rotation_rejects_previous_version_before_next_show() -> None:
    app = _app()
    chart = IndustryRotationChartWidget()
    try:
        chart.refresh(as_of_date="2026-10-15")
        old = chart._generation
        chart.refresh(as_of_date="2026-10-16")
        prior_key = (chart._current_window, "2026-10-15", 1)
        chart._on_query_finished(old, prior_key, chart._current_window, (
            [IndustryRotationItem("舊版", Decimal("1.5"), 1, 0)], "2026-10-01", "2026-10-15",
        ))
        assert prior_key not in chart._cache
        assert not chart.series_button.isEnabled()
        assert chart._pending_refresh and chart._worker is None
    finally:
        chart.begin_shutdown()
        chart.deleteLater()
        _drain_events_and_workers(app)


def test_inspector_reselection_after_deferred_delete(tmp_path: Path, monkeypatch) -> None:
    """清空題材後確定舊成分列已銷毀，再次選取不得呼叫舊 wrapper。"""
    from shiboken6 import isValid

    monkeypatch.setenv("DATA_ROOT", str(tmp_path / "data"))
    monkeypatch.setenv("BALDR_TWSTOCK_DB_PATH", str(tmp_path / "twstock.db"))
    app = _app()
    view = IndustryThemeMapView()
    try:
        view.set_snapshot(_sample_theme_snapshot())
        view.chain_filter.setCurrentIndex(view.chain_filter.findData("科技鏈"))
        index = view.theme_filter.findText("AI")
        assert index > 0
        view.theme_filter.setCurrentIndex(index)
        view._render_exploration_context_guide()
        layout = view.inspector_members_layout
        assert layout.count() > 1
        old_row = layout.itemAt(1).widget()
        assert isValid(old_row)
        view.theme_filter.setCurrentIndex(0)
        view._render_exploration_context_guide()
        QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
        assert not isValid(old_row)
        assert layout.count() == 0
        view.theme_filter.setCurrentIndex(index)
        view._render_exploration_context_guide()
        assert layout.count() > 1
        assert isValid(layout.itemAt(1).widget())
    finally:
        view.shutdown()
        view.close()
        view.deleteLater()
        _drain_events_and_workers(app)


def test_industry_theme_map_and_rotation_chart_shutdown_drains_workers_and_main_freeze(
    tmp_path: Path, monkeypatch
) -> None:
    """IndustryThemeMapView 關閉／begin_shutdown 與 MainWindow 凍結來源應取消輪動圖表 worker 並排空。"""
    monkeypatch.setenv("DATA_ROOT", str(tmp_path / "data"))
    monkeypatch.setenv("BALDR_TWSTOCK_DB_PATH", str(tmp_path / "twstock.db"))
    app = _app()

    started = threading.Event()
    release = threading.Event()

    def _gated_rotation(*_args, **_kwargs):
        started.set()
        release.wait(2.0)
        return (
            [IndustryRotationItem("半導體", Decimal("1.5"), 1, 0)],
            "2026-10-01",
            "2026-10-16",
        )

    monkeypatch.setattr(
        "ui_qt.widgets.industry_rotation_chart.query_industry_rotation_windows",
        _gated_rotation,
    )

    view = IndustryThemeMapView()
    try:
        view.resize(1200, 760)
        view.show()
        view.set_snapshot(_sample_theme_snapshot())
        app.processEvents()

        assert started.wait(2.0)
        assert view.rotation_chart._worker is not None
        assert running_task_workers()

        # MainWindow._freeze_child_refresh_sources 應納管 industry_theme_map_view.begin_shutdown()
        fake_host = SimpleNamespace(
            industry_theme_map_view=view,
            shared_market_consumers=(),
        )
        MainWindow._freeze_child_refresh_sources(fake_host)
        assert view._closed is True
        assert view.rotation_chart._shutdown_started is True
        assert view.rotation_chart._worker.is_cancel_requested()

        # 重複呼叫 shutdown() / begin_shutdown() 必須冪等
        view.shutdown()
        view.begin_shutdown()
    finally:
        release.set()
        view.shutdown()
        view.close()
        _drain_events_and_workers(app)
        assert running_task_workers() == ()

    # IndustryRotationChartWidget.begin_shutdown() 面對已被 Qt 刪除的 C++ wrapper 應安全防護 RuntimeError
    chart = IndustryRotationChartWidget()
    try:
        class _DeletedWorker:
            def isRunning(self) -> bool:
                raise RuntimeError("Internal C++ object already deleted")

            def cancel(self, **_kwargs) -> None:
                raise RuntimeError("Internal C++ object already deleted")

        class _LiveStubWorker:
            def __init__(self) -> None:
                self.cancel_calls: list[dict[str, object]] = []

            def isRunning(self) -> bool:
                return True

            def cancel(self, **kwargs) -> None:
                self.cancel_calls.append(kwargs)

        live_main = _LiveStubWorker()
        live_series = _LiveStubWorker()
        chart._worker = _DeletedWorker()  # type: ignore[assignment]
        chart._workers = [_DeletedWorker(), live_main]  # type: ignore[list-item]
        chart._series_worker = _DeletedWorker()  # type: ignore[assignment]
        chart._series_workers = [_DeletedWorker(), live_series]  # type: ignore[list-item]

        chart.begin_shutdown()
        assert chart._shutdown_started is True
        assert live_main.cancel_calls == [{"cooperative": True, "wait": False}]
        assert live_series.cancel_calls == [{"cooperative": True, "wait": False}]
    finally:
        chart.begin_shutdown()
        chart.close()
        chart.deleteLater()
        app.processEvents()


def test_industry_theme_map_repeated_search_and_inspector_updates_with_task_workers(
    tmp_path: Path, monkeypatch
) -> None:
    """重複觸發萬用搜尋與右側抽屜成員更新並伴隨 TaskWorker 建立時不應遺留懸空 layout item。"""
    monkeypatch.setenv("DATA_ROOT", str(tmp_path / "data"))
    monkeypatch.setenv("BALDR_TWSTOCK_DB_PATH", str(tmp_path / "twstock.db"))
    app = _app()

    view = IndustryThemeMapView()
    workers: list[TaskWorker] = []
    try:
        view.enable_focus_tabs("radar")
        view.resize(1280, 820)
        view.show()
        view.set_snapshot(_sample_theme_snapshot())
        app.processEvents()

        queries = ("2330", "AI", "2881", "保險", "")
        themes = (("科技鏈", "AI"), ("金融鏈", "保險"))
        for idx in range(32):
            view._on_unified_search_changed(queries[idx % len(queries)])
            chain_name, theme_name = themes[idx % len(themes)]
            view.chain_filter.setCurrentIndex(view.chain_filter.findData(chain_name))
            view.theme_filter.setCurrentIndex(view.theme_filter.findText(theme_name))
            view._render_selected_theme()
            app.processEvents()

            worker = TaskWorker(lambda n=idx: n)
            workers.append(worker)
            worker.start()
            assert worker.wait(2000)
            app.processEvents()

        assert view.snapshot is not None
    finally:
        view.shutdown()
        view.close()
        _drain_events_and_workers(app, workers)
        assert running_task_workers() == ()


def _wait_watchlist_async_idle(app: QApplication, view: WatchlistView) -> None:
    """等待 WatchlistView 非同步載入與書籤背景 worker 完成。"""
    deadline = time.monotonic() + 5.0
    while time.monotonic() < deadline:
        app.processEvents()
        if (
            view._watchlist_load_worker is None
            and not view._watchlist_load_workers
            and view.technical_bookmark_controls._worker is None
            and view.price_bookmark_controls._worker is None
        ):
            app.processEvents()
            return
        time.sleep(0.005)
    app.processEvents()
    assert view._watchlist_load_worker is None
    assert not view._watchlist_load_workers
    assert view.technical_bookmark_controls._worker is None
    assert view.price_bookmark_controls._worker is None


def test_watchlist_async_load_refresh_bookmarks_interleaved_stability(
    tmp_path: Path, monkeypatch
) -> None:
    """WatchlistView 非同步載入觸發 refresh_bookmarks 與多視圖／TaskWorker 交替壓力後應安全排空。"""
    monkeypatch.setenv("DATA_ROOT", str(tmp_path / "data"))
    monkeypatch.setenv("OUTPUT_ROOT", str(tmp_path / "output"))
    monkeypatch.setenv("BALDR_TWSTOCK_DB_PATH", str(tmp_path / "twstock.db"))
    app = _app()

    watchlist_root = tmp_path / "watchlist-output"
    config = SimpleNamespace(
        output_root=watchlist_root,
        data_root=tmp_path / "data",
        meta_data_dir=tmp_path / "meta",
        resolve_output_path=lambda name: watchlist_root / name,
    )
    watchlist_service = WatchlistService(config)
    watchlist_service.query_stock_names = lambda codes: {code: f"測試 {code}" for code in codes}
    watchlist_service.add_stocks([{"stock_code": "2330", "stock_name": "台積電"}])
    second_group = watchlist_service.create_watchlist("第二組")
    watchlist_service.add_stocks(
        [{"stock_code": "2454", "stock_name": "聯發科"}],
        watchlist_id=second_group,
    )

    trace_counts = {
        "async_finished": 0,
        "load_watchlist": 0,
        "refresh_controls": 0,
        "refresh_bookmarks": 0,
        "task_worker_init": 0,
    }
    orig_async_finished = WatchlistView._on_watchlist_async_load_finished
    orig_load_watchlist = WatchlistView._load_watchlist
    orig_refresh_controls = WatchlistView._refresh_technical_bookmark_controls
    orig_refresh_bookmarks = DailyMarketTechnicalUniverseV4BookmarkControls.refresh_bookmarks
    orig_task_worker_init = TaskWorker.__init__

    def _spy_async_finished(self, result):
        trace_counts["async_finished"] += 1
        return orig_async_finished(self, result)

    def _spy_load_watchlist(self, *args, **kwargs):
        trace_counts["load_watchlist"] += 1
        return orig_load_watchlist(self, *args, **kwargs)

    def _spy_refresh_controls(self, *args, **kwargs):
        trace_counts["refresh_controls"] += 1
        return orig_refresh_controls(self, *args, **kwargs)

    def _spy_refresh_bookmarks(self, *args, **kwargs):
        trace_counts["refresh_bookmarks"] += 1
        return orig_refresh_bookmarks(self, *args, **kwargs)

    def _spy_task_worker_init(self, *args, **kwargs):
        trace_counts["task_worker_init"] += 1
        return orig_task_worker_init(self, *args, **kwargs)

    monkeypatch.setattr(WatchlistView, "_on_watchlist_async_load_finished", _spy_async_finished)
    monkeypatch.setattr(WatchlistView, "_load_watchlist", _spy_load_watchlist)
    monkeypatch.setattr(WatchlistView, "_refresh_technical_bookmark_controls", _spy_refresh_controls)
    monkeypatch.setattr(
        DailyMarketTechnicalUniverseV4BookmarkControls,
        "refresh_bookmarks",
        _spy_refresh_bookmarks,
    )
    monkeypatch.setattr(TaskWorker, "__init__", _spy_task_worker_init)

    report_service = SimpleNamespace(
        config=SimpleNamespace(
            data_root=tmp_path / "data",
            output_root=tmp_path / "output",
            meta_data_dir=tmp_path / "meta",
        ),
        read_report=lambda code, **_kwargs: StockResearchReportDTO(
            stock_code=code,
            stock_name=f"測試股{code}",
        ),
    )

    watchlist_view = WatchlistView(watchlist_service, config=config, async_initial_load=True)
    report_view = StockResearchReportView(report_service)
    theme_view = IndustryThemeMapView()
    workers: list[TaskWorker] = []

    try:
        watchlist_view.resize(1280, 760)
        watchlist_view.show()
        report_view.enable_product_layout()
        report_view.resize(1280, 760)
        report_view.show()
        theme_view.enable_focus_tabs("radar")
        theme_view.resize(1280, 760)
        theme_view.show()
        theme_view.set_snapshot(_sample_theme_snapshot())
        app.processEvents()

        # 先等待初始非同步載入完成並觸發 _on_watchlist_async_load_finished 路徑
        _wait_watchlist_async_idle(app, watchlist_view)
        watchlist_view._refresh_group_sidebar()
        assert watchlist_view.group_list_widget.count() >= 2

        ctx_2330 = ResearchStockContextDTO(
            stock_code="2330",
            source_kind="explicit_latest_stock_research",
            source_workspace="stock_lookup",
            ml_scope_mode="current_stock_research",
        )
        ctx_2454 = ResearchStockContextDTO(
            stock_code="2454",
            source_kind="explicit_latest_stock_research",
            source_workspace="stock_lookup",
            ml_scope_mode="current_stock_research",
        )
        themes = (("科技鏈", "AI"), ("金融鏈", "保險"))
        queries = ("2330", "AI", "2881", "")

        for idx in range(16):
            target_group = second_group if idx % 2 == 0 else "default"
            target_row = next(
                row_idx
                for row_idx in range(watchlist_view.group_list_widget.count())
                if watchlist_view.group_list_widget.item(row_idx).data(Qt.ItemDataRole.UserRole)
                == target_group
            )

            if idx % 2 == 0:
                watchlist_view.group_list_widget.setCurrentRow(target_row)
                watchlist_view._start_watchlist_async_load(warm_refresh=False)
                _wait_watchlist_async_idle(app, watchlist_view)
                watchlist_view.refresh_all_async()
                _wait_watchlist_async_idle(app, watchlist_view)
            else:
                # 快速連續觸發重疊非同步刷新、切組與收藏控制項重整，驗證取消與合併排隊
                watchlist_view.refresh_all_async()
                watchlist_view._start_watchlist_async_load(warm_refresh=False)
                watchlist_view.technical_bookmark_controls.refresh_bookmarks()
                watchlist_view.price_bookmark_controls.refresh_bookmarks()
                watchlist_view.refresh_from_external(target_group)

            report_view.set_context(ctx_2330 if idx % 2 == 0 else ctx_2454)
            if idx % 3 == 0:
                report_view._reload()

            theme_view._on_unified_search_changed(queries[idx % len(queries)])
            chain_name, theme_name = themes[idx % len(themes)]
            theme_view.chain_filter.setCurrentIndex(theme_view.chain_filter.findData(chain_name))
            theme_view.theme_filter.setCurrentIndex(theme_view.theme_filter.findText(theme_name))
            theme_view._render_selected_theme()

            worker = TaskWorker(lambda n=idx: n + 1)
            workers.append(worker)
            worker.start()
            app.processEvents()
            assert worker.wait(2000)

        _wait_watchlist_async_idle(app, watchlist_view)
        _wait_view_idle(app, report_view)
        assert trace_counts["async_finished"] >= 4
        assert trace_counts["load_watchlist"] >= 4
        assert trace_counts["refresh_controls"] >= 4
        assert trace_counts["refresh_bookmarks"] >= 4
        assert trace_counts["task_worker_init"] >= 10
    finally:
        watchlist_view.begin_shutdown()
        report_view.request_close()
        theme_view.shutdown()
        _drain_events_and_workers(app, workers)
        assert watchlist_view.begin_shutdown() is True
        watchlist_view.close()
        report_view.close()
        theme_view.close()
        watchlist_view.deleteLater()
        report_view.deleteLater()
        theme_view.deleteLater()
        app.processEvents()
        QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
        assert running_task_workers() == ()


def _flow_signal(code: str, net_qty: int = 500, score: float = 88.0) -> FlowSignalDTO:
    aggregation = StockFlowAggregation(
        stock_code=code,
        stock_name=f"測試{code}",
        total_buy_qty=max(net_qty, 0),
        total_sell_qty=abs(min(net_qty, 0)),
        total_net_qty=net_qty,
        lots_coverage_ratio=Decimal("1"),
    )
    return FlowSignalDTO(
        stock_code=code,
        stock_name=f"測試{code}",
        aggregation=aggregation,
        smart_money_score=score,
        branch_concentration=0.5,
    )


def test_smart_money_legacy_snapshot_and_empty_snapshot_boundaries() -> None:
    """驗證舊版 SimpleNamespace 缺欄快照回退與真正空快照不得誤將請求日當資料日。"""
    app = _app()
    service = SimpleNamespace(
        get_tracked_branches=lambda: (),
        load_dashboard_snapshot=lambda _query: None,
        load_stock_branch_detail=lambda *_args, **_kwargs: None,
        load_branch_tracker=lambda *_args, **_kwargs: None,
    )
    view = SmartMoneyFlowView(service)
    try:
        # 1. 缺漏 selected_trading_dates / source_fingerprint / tracked_branches /
        #    semantics_by_code / warnings / rows / source_*_count 的舊版 SimpleNamespace
        legacy_absent = SimpleNamespace(
            as_of_date=date(2026, 7, 3),
            top_signals=(_flow_signal("2330", 500),),
            summary=SmartMoneySummaryDTO(),
            quality="observed",
        )
        view._apply_dashboard_snapshot(legacy_absent, requested_as_of=date(2026, 7, 6))

        status_absent = view.load_status_label.text()
        tooltip_absent = view.load_status_label.toolTip()
        coverage_absent = view.coverage_details.toPlainText()
        assert "資料日 2026-07-03" in status_absent
        assert "交易日涵蓋 未提供/" in status_absent
        assert "2026-07-06" not in status_absent
        assert "來源列 未知／證券 未知／分點 未知" in tooltip_absent
        assert "未提供（資料日 2026-07-03）" in coverage_absent
        assert "未知 檔股票、未知 個分點、未知 筆紀錄" in coverage_absent
        assert view.scanner_model.rowCount() == 1
        assert view.scanner_model.get_signal_at(0).stock_code == "2330"

        # 2. 無 source_fingerprint 且 source_*_count 為 0 時，不得將預設 0 誤報為實際 0 筆來源
        legacy_zero_counts = SimpleNamespace(
            as_of_date=date(2026, 7, 4),
            period="week",
            top_signals=(_flow_signal("2317", 300),),
            summary=SmartMoneySummaryDTO(),
            quality="observed",
            source_event_row_count=0,
            source_stock_count=0,
            source_branch_count=0,
        )
        view._apply_dashboard_snapshot(legacy_zero_counts, requested_as_of=date(2026, 7, 6))

        status_zero = view.load_status_label.text()
        tooltip_zero = view.load_status_label.toolTip()
        coverage_zero = view.coverage_details.toPlainText()
        assert "資料日 2026-07-04" in status_zero
        assert "交易日涵蓋 未提供/5" in status_zero
        assert "來源列 未知／證券 未知／分點 未知" in tooltip_zero
        assert "來源列 0／證券 0／分點 0" not in tooltip_zero
        assert "未知 檔股票、未知 個分點、未知 筆紀錄" in coverage_zero

        # 3. 真正空快照（quality="missing" 或空訊號）必須顯示無可用資料日，不可把 requested_as_of_date 當成 data_date
        missing_snapshot = SimpleNamespace(
            as_of_date=date(2026, 7, 15),
            period="week",
            top_signals=(),
            bottom_signals=(),
            summary=SmartMoneySummaryDTO(),
            quality="missing",
        )
        view._apply_dashboard_snapshot(missing_snapshot, requested_as_of=date(2026, 7, 15))

        assert "資料日 無可用資料日" in view.load_status_label.text()
        assert "交易日涵蓋 0/5" in view.load_status_label.text()
        assert "2026-07-15" not in view.load_status_label.text()
        assert "2026-07-15" not in view.load_status_label.toolTip()
        assert "2026-07-15" not in view.coverage_details.toPlainText()
        assert "無可用資料日" in view._retained_dashboard_notice()

        empty_observed_snapshot = SimpleNamespace(
            as_of_date=date(2026, 7, 16),
            period="week",
            top_signals=(),
            bottom_signals=(),
            summary=SmartMoneySummaryDTO(),
            quality="observed",
            selected_trading_dates=(),
        )
        view._apply_dashboard_snapshot(empty_observed_snapshot, requested_as_of=date(2026, 7, 16))

        assert "資料日 無可用資料日" in view.load_status_label.text()
        assert "2026-07-16" not in view.load_status_label.text()
        assert "2026-07-16" not in view.load_status_label.toolTip()
        assert "2026-07-16" not in view.coverage_details.toPlainText()
    finally:
        view.close()
        view.deleteLater()
        _drain_events_and_workers(app)
        assert running_task_workers() == ()


def test_dashboard_query_service_reuse_rejects_legacy_snapshot_missing_attributes() -> None:
    """舊快照缺漏可選屬性時，load_stock_branch_detail_from_dashboard_snapshot 應回傳 None 而不拋錯。"""
    service = BrokerFlowDashboardQueryService(SimpleNamespace())
    query = BrokerFlowDashboardQuery(
        period="week",
        scope="all",
        requested_as_of_date=date(2026, 7, 3),
    )
    legacy_candidates = (
        SimpleNamespace(),
        SimpleNamespace(
            as_of_date=date(2026, 7, 3),
            top_signals=(_flow_signal("2330", 500),),
        ),
        SimpleNamespace(
            period="week",
            as_of_date=date(2026, 7, 3),
            quality="observed",
            top_signals=(_flow_signal("2330", 500),),
            bottom_signals=(),
        ),
        SimpleNamespace(
            period="week",
            as_of_date=date(2026, 7, 3),
            quality="observed",
            warnings=(),
            source_fingerprint="legacy-fp",
            selected_trading_dates=(date(2026, 7, 3),),
            top_signals=(SimpleNamespace(stock_code="2330"),),
            bottom_signals=(),
        ),
        SimpleNamespace(
            period="week",
            as_of_date=date(2026, 7, 3),
            quality="observed",
            warnings=(),
            source_fingerprint="legacy-fp",
            selected_trading_dates=(date(2026, 7, 3),),
            top_signals=(SimpleNamespace(stock_code="2330", aggregation=SimpleNamespace()),),
            bottom_signals=(),
        ),
    )

    for snapshot in legacy_candidates:
        assert (
            service.load_stock_branch_detail_from_dashboard_snapshot(
                "2330", query, snapshot  # type: ignore[arg-type]
            )
            is None
        )


def test_task_worker_rapid_restart_deferred_delete_and_sender_identity() -> None:
    """驗證 TaskWorker 快速重啟、執行中 deleteLater 延遲釋放、合作取消與 sender() 身分保留。"""
    app = _app()
    started_event = threading.Event()
    release_event = threading.Event()
    run_counter = {"count": 0}
    observed_senders: list[tuple[str, bool, type[object] | None]] = []

    def gated_task(cancel_callback=None):
        run_counter["count"] += 1
        started_event.set()
        release_event.wait(3.0)
        if cancel_callback is not None and cancel_callback():
            return {"cancelled": True, "completed_units": run_counter["count"]}
        return f"ok-{run_counter['count']}"

    class _SenderSpy(QObject):
        def __init__(self, target_worker: TaskWorker) -> None:
            super().__init__()
            self._target = target_worker

        @Slot(object)
        def on_finished(self, _value: object) -> None:
            sender = self.sender()
            observed_senders.append(("finished", sender is self._target, type(sender)))

        @Slot()
        def on_cancelled(self) -> None:
            sender = self.sender()
            observed_senders.append(("cancelled", sender is self._target, type(sender)))

        @Slot()
        def on_native_finished(self) -> None:
            sender = self.sender()
            observed_senders.append(
                ("native_thread_finished", sender is self._target, type(sender))
            )

    worker = TaskWorker(gated_task)
    spy = _SenderSpy(worker)
    worker.finished.connect(spy.on_finished)
    worker.cancelled.connect(spy.on_cancelled)
    worker.native_thread_finished.connect(spy.on_native_finished)

    try:
        # 1. 快速重啟循環，包含執行中重複 start() 防護與合作式取消
        for cycle in range(6):
            started_event.clear()
            release_event.clear()
            observed_senders.clear()
            worker._is_cancelled = False
            worker._cancel_event.clear()

            worker.start()
            assert started_event.wait(2.0)
            # 執行中再次呼叫 start() 必須安全忽略且不重複啟動
            worker.start()
            assert worker in running_task_workers()

            if cycle % 2 == 1:
                worker.cancel(cooperative=True, wait=False)
                assert worker.is_cancel_requested() is True

            release_event.set()
            assert worker.wait(3000) is True
            deadline = time.monotonic() + 2.0
            while time.monotonic() < deadline:
                app.processEvents()
                if (
                    ("finished", True, TaskWorker) in observed_senders
                    and ("native_thread_finished", True, TaskWorker) in observed_senders
                ):
                    break
                time.sleep(0.005)
            assert ("finished", True, TaskWorker) in observed_senders
            assert ("native_thread_finished", True, TaskWorker) in observed_senders
            assert not any(kind == "cancelled" for kind, _, _ in observed_senders)
            assert worker not in running_task_workers()

        # 2. 執行中呼叫 deleteLater()：在原生執行緒停止前不得銷毀 C++ wrapper，
        #    結束後應先送出 finished／native_thread_finished（sender() 為外層 TaskWorker）再釋放。
        started_event.clear()
        release_event.clear()
        observed_senders.clear()
        worker._is_cancelled = False
        worker._cancel_event.clear()

        worker.start()
        assert started_event.wait(2.0)
        assert worker in running_task_workers()

        worker.deleteLater()
        assert worker._delete_later_requested is True
        app.processEvents()
        QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
        assert isValid(worker) is True

        worker.cancel(cooperative=True, wait=False)
        release_event.set()
        assert worker.wait(3000) is True
        deadline = time.monotonic() + 2.0
        while time.monotonic() < deadline:
            app.processEvents()
            if (
                ("finished", True, TaskWorker) in observed_senders
                and ("native_thread_finished", True, TaskWorker) in observed_senders
            ):
                break
            time.sleep(0.005)
        assert ("finished", True, TaskWorker) in observed_senders
        assert ("native_thread_finished", True, TaskWorker) in observed_senders

        QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
        assert not isValid(worker)
        assert running_task_workers() == ()

        # 3. 合作式取消發出 cancelled 訊號時，執行中 deleteLater() 同樣延遲至執行緒結束並保留 sender()
        cancel_started = threading.Event()
        cancel_release = threading.Event()
        cancel_senders: list[tuple[str, bool, type[object] | None]] = []

        def legacy_cancellable_task():
            cancel_started.set()
            cancel_release.wait(3.0)
            return "legacy-result"

        cancel_worker = TaskWorker(legacy_cancellable_task)

        class _CancelSpy(QObject):
            @Slot()
            def on_cancelled(self) -> None:
                sender = self.sender()
                cancel_senders.append(("cancelled", sender is cancel_worker, type(sender)))

            @Slot()
            def on_native_finished(self) -> None:
                sender = self.sender()
                cancel_senders.append(
                    ("native_thread_finished", sender is cancel_worker, type(sender))
                )

        cancel_spy = _CancelSpy()
        cancel_worker.cancelled.connect(cancel_spy.on_cancelled)
        cancel_worker.native_thread_finished.connect(cancel_spy.on_native_finished)
        try:
            cancel_worker.start()
            assert cancel_started.wait(2.0)
            cancel_worker.deleteLater()
            app.processEvents()
            QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
            assert isValid(cancel_worker) is True

            cancel_worker.cancel(cooperative=True, wait=False)
            cancel_release.set()
            assert cancel_worker.wait(3000) is True
            deadline = time.monotonic() + 2.0
            while time.monotonic() < deadline:
                app.processEvents()
                if (
                    ("cancelled", True, TaskWorker) in cancel_senders
                    and ("native_thread_finished", True, TaskWorker) in cancel_senders
                ):
                    break
                time.sleep(0.005)
            assert ("cancelled", True, TaskWorker) in cancel_senders
            assert ("native_thread_finished", True, TaskWorker) in cancel_senders
            QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
            assert not isValid(cancel_worker)
        finally:
            cancel_release.set()
            _drain_events_and_workers(app, [cancel_worker])
            cancel_spy.deleteLater()
            app.processEvents()
            QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
    finally:
        release_event.set()
        _drain_events_and_workers(app, [worker])
        spy.deleteLater()
        app.processEvents()
        QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
        assert running_task_workers() == ()
