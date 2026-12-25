"""驗證 StockReportLoadController 的請求世代、LRU 快取、取消與無 View 依賴。"""

from __future__ import annotations

import subprocess
import sys
import threading
import time

import pytest
from PySide6.QtWidgets import QApplication

from app_module.stock_research_report_dtos import StockResearchReportDTO


def _app() -> QApplication:
    instance = QApplication.instance()
    if instance is None:
        instance = QApplication([])
    assert isinstance(instance, QApplication)
    return instance


def test_report_loader_has_no_reverse_view_import() -> None:
    code = (
        "import sys; "
        "import ui_qt.views.stock_research.report_loader as mod; "
        "assert 'ui_qt.views.stock_research_report_view' not in sys.modules; "
        "assert hasattr(mod, 'StockReportLoadController')"
    )
    completed = subprocess.run(
        [sys.executable, "-c", code],
        capture_output=True,
        text=True,
        check=False,
    )
    assert completed.returncode == 0, completed.stderr or completed.stdout


def test_report_loader_request_id_and_lru_cache_ttl() -> None:
    _app()
    from ui_qt.views.stock_research.report_loader import StockReportLoadController

    loader = StockReportLoadController(cache_max_entries=2, cache_ttl_seconds=60.0)
    r1 = loader.begin_request("2330")
    assert loader.is_current(r1, "2330")
    r2 = loader.begin_request("2317")
    assert not loader.is_current(r1, "2330")
    assert loader.is_current(r2, "2317")

    rep1 = StockResearchReportDTO(stock_code="2330")
    rep2 = StockResearchReportDTO(stock_code="2317")
    rep3 = StockResearchReportDTO(stock_code="2454")
    loader.store_general_cache(("2330", ("k1",)), rep1, now_monotonic=100.0)
    loader.store_general_cache(("2317", ("k2",)), rep2, now_monotonic=101.0)
    # Hit rep1 to make it MRU
    assert loader.lookup_general_cache(("2330", ("k1",)), "2330", now_monotonic=110.0) is rep1
    # Store rep3 -> evicts rep2 (LRU)
    loader.store_general_cache(("2454", ("k3",)), rep3, now_monotonic=111.0)
    assert loader.lookup_general_cache(("2317", ("k2",)), "2317", now_monotonic=112.0) is None
    assert loader.lookup_general_cache(("2330", ("k1",)), "2330", now_monotonic=112.0) is rep1
    # Expired after TTL
    assert loader.lookup_general_cache(("2330", ("k1",)), "2330", now_monotonic=200.0) is None
    # Force refresh evicts
    loader.store_general_cache(("2454", ("k3",)), rep3, now_monotonic=200.0)
    assert loader.lookup_general_cache(("2454", ("k3",)), "2454", force_refresh=True, now_monotonic=201.0) is None


def test_report_loader_async_load_and_cooperative_close() -> None:
    app = _app()
    from ui_qt.views.stock_research.report_loader import StockReportLoadController

    loader = StockReportLoadController()
    started = threading.Event()
    release = threading.Event()
    ready_emitted: list[bool] = []
    business_events: list[object] = []
    loader.reportLoaded.connect(lambda *args: business_events.append(args))
    loader.loadCancelled.connect(lambda *args: business_events.append(args))
    loader.readyToClose.connect(lambda: ready_emitted.append(True))

    rid = loader.begin_request("2330")

    def _slow_task(cancel_callback=None) -> StockResearchReportDTO:
        started.set()
        while not release.is_set():
            if callable(cancel_callback) and cancel_callback():
                return StockResearchReportDTO(stock_code="2330")
            time.sleep(0.01)
        return StockResearchReportDTO(stock_code="2330")

    loader.start_load(rid, "2330", None, _slow_task)
    assert started.wait(timeout=2.0)
    assert loader.is_busy()
    assert loader.request_close() is False
    release.set()

    deadline = time.monotonic() + 3.0
    while (loader.is_busy() or not ready_emitted) and time.monotonic() < deadline:
        app.processEvents()
        time.sleep(0.01)
    assert not loader.is_busy()
    assert ready_emitted == [True]
    assert business_events == []


@pytest.mark.parametrize("outcome", ["finished", "error", "cancelled"])
def test_report_loader_late_worker_callbacks_after_qt_deletion(monkeypatch, outcome) -> None:
    from PySide6.QtCore import QCoreApplication, QEvent
    from shiboken6 import isValid
    from ui_qt.views.stock_research.report_loader import StockReportLoadController

    app = _app()
    loader = StockReportLoadController()
    started = threading.Event()
    release = threading.Event()
    native_finished = []
    exceptions = []
    monkeypatch.setattr(sys, "excepthook", lambda *args: exceptions.append(args))
    monkeypatch.setattr(threading, "excepthook", lambda *args: exceptions.append(args))

    def task():
        started.set()
        assert release.wait(3.0)
        if outcome == "error":
            raise RuntimeError("fixture error")
        return StockResearchReportDTO(stock_code="2330")

    worker = loader.start_load(loader.begin_request("2330"), "2330", None, task)
    worker.native_thread_finished.connect(lambda: native_finished.append(True))
    try:
        assert started.wait(2.0)
        loader.deleteLater()
        QCoreApplication.sendPostedEvents(loader, QEvent.DeferredDelete)
        assert not isValid(loader)
        if outcome == "cancelled":
            worker.cancel(wait=False)
    finally:
        release.set()
        deadline = time.monotonic() + 3.0
        while not native_finished and time.monotonic() < deadline:
            app.processEvents()
            time.sleep(0.01)
        QCoreApplication.sendPostedEvents(None, QEvent.DeferredDelete)
    assert native_finished == [True]
    assert not loader.workers
    assert loader.active_worker is None
    assert exceptions == []
