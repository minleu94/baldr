"""Regression tests for Batch 9 Qt startup de-blocking and stock report chart dedup."""

from __future__ import annotations

from decimal import Decimal
import os
from pathlib import Path
from threading import Event, get_ident
from time import monotonic
from types import SimpleNamespace
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QTimer
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QWidget

from app_module.stock_research_report_dtos import StockPricePointDTO, StockResearchReportDTO
from ui_qt.runtime_composition import build_runtime_ui_composition
from ui_qt.views.backtest_view import BacktestView
from ui_qt.views.recommendation_view import RecommendationView
from ui_qt.views.stock_research_report_view import (
    StockResearchReportView,
    _company_registry_search_matches,
)


def _ensure_app() -> QApplication:
    inst = QApplication.instance()
    return inst if isinstance(inst, QApplication) else QApplication([])


def test_first_recommendation_show_loads_regime_in_background_before_execute() -> None:
    app = _ensure_app()
    active = Event()
    release = Event()
    worker_threads = []
    gui_thread = get_ident()

    class RegimeService:
        def detect_regime(self):
            worker_threads.append(get_ident())
            active.set()
            if not release.wait(5):
                raise RuntimeError("regime test worker was not released")
            return SimpleNamespace(regime="Trend", confidence=0.75)

        def get_strategy_config(self, regime):
            return {"regime": regime}

    view = RecommendationView(
        SimpleNamespace(), RegimeService(),
        auto_load_daily=False, defer_initial_regime_load=True,
    )
    try:
        assert not active.is_set()
        view.show()
        deadline = monotonic() + 4
        while not active.is_set() and monotonic() < deadline:
            QTest.qWait(10)
        assert active.is_set()
        assert worker_threads != [gui_thread]
        view._execute_recommendation()
        assert view.result_status_label.text() == view._REGIME_WAIT_STATUS
        release.set()
        deadline = monotonic() + 4
        while view._regime_worker is not None and monotonic() < deadline:
            QTest.qWait(10)
        assert view._regime_worker is None
        assert view.current_regime == "Trend"
        assert view.result_status_label.text() != view._REGIME_WAIT_STATUS
    finally:
        release.set()
        if view._regime_worker is not None:
            view._regime_worker.wait(5000)
            app.processEvents()
        view.close()


def test_backtest_history_reads_on_first_show(test_config) -> None:
    app = _ensure_app()
    row = {"run_id": "run-saved", "run_name": "已保存"}
    with patch(
        "ui_qt.views.backtest_view.RecommendationPortfolioRunRepository.list_runs",
        return_value=[row],
    ) as list_runs:
        view = BacktestView(
            SimpleNamespace(), config=test_config, defer_initial_history_load=True
        )
        try:
            list_runs.assert_not_called()
            view.show()
            app.processEvents()
            list_runs.assert_called_once()
            assert view.portfolio_history_combo.findData("run-saved") >= 0

            view.hide()
            view.show()
            app.processEvents()
            list_runs.assert_called_once()
        finally:
            view.close()


def test_runtime_composition_defer_until_visible_starts_and_stops_timer(tmp_path: Path) -> None:
    app = _ensure_app()

    class _Controller:
        def __init__(self, runtime_dir, **_kwargs):
            self.event_bus = object()
            self.poll_count = 0

        def poll_updates(self) -> None:
            self.poll_count += 1

    class _Bridge:
        def __init__(self, event_bus, parent):
            self.state_updated = SimpleNamespace(connect=lambda _fn: None)
            self.health_updated = SimpleNamespace(connect=lambda _fn: None)
            self.event_received = SimpleNamespace(connect=lambda _fn: None)
            self.scheduled_operations_updated = SimpleNamespace(connect=lambda _fn: None)
            self.environment_readiness_updated = SimpleNamespace(connect=lambda _fn: None)

    class _View(QWidget):
        def on_state_updated(self): pass
        def on_health_updated(self): pass
        def on_event_received(self): pass
        def on_scheduled_operations_updated(self): pass
        def on_environment_readiness_updated(self): pass

    comp = build_runtime_ui_composition(
        project_root=tmp_path,
        parent=None,
        dependencies={
            "RuntimeController": _Controller,
            "QtRuntimeBridge": _Bridge,
            "RuntimeView": _View,
            "QTimer": QTimer,
        },
        defer_until_visible=True,
    )
    try:
        assert comp.controller.poll_count == 0
        assert not comp.timer.isActive()

        comp.view.show()
        app.processEvents()
        assert comp.controller.poll_count == 1
        assert comp.timer.isActive()

        comp.view.hide()
        app.processEvents()
        assert not comp.timer.isActive()
    finally:
        comp.timer.stop()
        comp.view.close()


def test_stock_report_marker_injection_skips_price_rebuild_until_price_tab_opened() -> None:
    app = _ensure_app()
    view = StockResearchReportView(SimpleNamespace())
    render_price_calls = 0
    orig_render_price = view._render_price

    def counting_render_price(report):
        nonlocal render_price_calls
        render_price_calls += 1
        return orig_render_price(report)

    view._render_price = counting_render_price
    report = StockResearchReportDTO(
        "2330",
        stock_name="台積電",
        as_of="2026-10-08",
        price_points=(
            StockPricePointDTO(
                "2026-10-07",
                open_price=Decimal("100"),
                high_price=Decimal("102"),
                low_price=Decimal("99"),
                close_price=Decimal("101"),
                volume=10000,
            ),
            StockPricePointDTO(
                "2026-10-08",
                open_price=Decimal("101"),
                high_price=Decimal("103"),
                low_price=Decimal("100"),
                close_price=Decimal("102"),
                volume=12000,
            ),
        ),
    )
    try:
        view._render_report(report)
        view.set_chart_marker_reader(None, None)
        view.set_chart_marker_evidence((), ())
        assert render_price_calls == 0

        # Switching to Price tab renders once
        view.tabs.setCurrentIndex(1)
        app.processEvents()
        assert render_price_calls == 1

        # Redundant no-op clear on already empty markers does not rebuild Price tab
        view.set_chart_marker_reader(None, None)
        assert render_price_calls == 1
    finally:
        view.close()


def test_company_registry_search_cache_hits_and_invalidates_on_file_change(tmp_path: Path) -> None:
    csv_path = tmp_path / "companies.csv"
    csv_path.write_text("stock_id,stock_name\n2330,台積電\n2317,鴻海\n", encoding="utf-8-sig")

    read_calls = 0
    orig_read_text = Path.read_text

    def counting_read_text(self_path, *args, **kwargs):
        nonlocal read_calls
        if self_path.name == "companies.csv":
            read_calls += 1
        return orig_read_text(self_path, *args, **kwargs)

    with patch.object(Path, "read_text", counting_read_text):
        r1 = _company_registry_search_matches(tmp_path, "台積")
        r2 = _company_registry_search_matches(tmp_path, "鴻海")
        assert r1 == ((("2330", "台積電"),), False)
        assert r2 == ((("2317", "鴻海"),), False)
        assert read_calls == 1

        # Modify file -> cache must invalidate immediately
        csv_path.write_text(
            "stock_id,stock_name\n2330,台積電\n2317,鴻海\n2454,聯發科\n",
            encoding="utf-8-sig",
        )
        r3 = _company_registry_search_matches(tmp_path, "聯發")
        assert r3 == ((("2454", "聯發科"),), False)
        assert read_calls == 2
