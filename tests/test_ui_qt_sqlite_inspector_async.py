"""P1-C3（SqliteInspectorWidget.refresh_tables 非同步化、選取保留、錯誤復原、關窗與回退）回歸測試。"""

from __future__ import annotations

import os
import threading
import time
from types import SimpleNamespace

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication

from ui_qt.widgets.sqlite_inspector_widget import SqliteInspectorWidget


@pytest.fixture
def qapp() -> QApplication:
    return QApplication.instance() or QApplication([])


class _FakeInspectorService:
    def __init__(self, tables: list[str], *, fail: bool = False, delay_sec: float = 0.0) -> None:
        self._tables = list(tables)
        self.fail = fail
        self.delay_sec = delay_sec
        self.last_error: str | None = None
        self.db_manager = SimpleNamespace(last_read_mode="normal")
        self.calls = 0

    def is_enabled(self) -> bool:
        return True

    def get_tables(self) -> list[str]:
        self.calls += 1
        if self.delay_sec > 0:
            time.sleep(self.delay_sec)
        if self.fail:
            raise RuntimeError("database locked")
        return list(self._tables)

    def get_broker_branches(self, _table_name: str) -> list[str]:
        return []


def _wait_tables_idle(app: QApplication, widget: SqliteInspectorWidget, timeout_sec: float = 5.0) -> None:
    deadline = time.perf_counter() + timeout_sec
    while time.perf_counter() < deadline:
        app.processEvents()
        worker = getattr(widget, "_tables_worker", None)
        if worker is None or not worker.isRunning():
            app.processEvents()
            return
        time.sleep(0.01)
    raise TimeoutError("SqliteInspectorWidget 表單非同步讀取逾時未完成")


def test_sqlite_inspector_refresh_tables_async_preserves_selection(qapp: QApplication) -> None:
    service = _FakeInspectorService(["daily_prices", "market_indices", "monthly_revenue"])
    widget = SqliteInspectorWidget(service)  # type: ignore[arg-type]

    widget.refresh_tables()
    _wait_tables_idle(qapp, widget)
    assert widget.table_selector.count() == 3
    assert widget.current_table == "daily_prices"
    assert widget.load_btn.isEnabled()

    # 切換至第二張表並推進分頁，再重新 refresh_tables() 須保留選取與分頁狀態
    widget.table_selector.setCurrentText("market_indices")
    qapp.processEvents()
    widget.current_page = 3

    widget.refresh_tables()
    _wait_tables_idle(qapp, widget)
    assert widget.table_selector.currentText() == "market_indices"
    assert widget.current_table == "market_indices"
    assert widget.current_page == 3

    widget.begin_shutdown()
    _wait_tables_idle(qapp, widget)
    widget.close()


def test_sqlite_inspector_stale_generation_and_error_recovery(qapp: QApplication) -> None:
    service = _FakeInspectorService(["daily_prices"], fail=True)
    widget = SqliteInspectorWidget(service)  # type: ignore[arg-type]

    widget.refresh_tables()
    _wait_tables_idle(qapp, widget)
    assert "不可用" in widget.summary_label.text()
    assert not widget.load_btn.isEnabled()

    # 恢復後重試成功
    service.fail = False
    widget.refresh_tables()
    _wait_tables_idle(qapp, widget)
    assert widget.table_selector.count() == 1
    assert widget.load_btn.isEnabled()

    # 過期世代回覆須被丟棄
    gen = widget._tables_generation
    widget._on_tables_async_finished((gen - 1, True, (["stale_table"], None, "normal"), ""))
    assert widget.table_selector.findText("stale_table") == -1

    widget.begin_shutdown()
    _wait_tables_idle(qapp, widget)
    widget.close()


def test_sqlite_inspector_shutdown_drops_late_callback_and_sync_rollback(
    qapp: QApplication, monkeypatch: pytest.MonkeyPatch
) -> None:
    gate = threading.Event()

    class _SlowService(_FakeInspectorService):
        def get_tables(self) -> list[str]:
            gate.wait(0.2)
            return super().get_tables()

    service = _SlowService(["daily_prices"])
    widget = SqliteInspectorWidget(service)  # type: ignore[arg-type]
    widget.refresh_tables()
    widget.begin_shutdown()
    gate.set()
    _wait_tables_idle(qapp, widget)
    assert widget.table_selector.count() == 0
    widget.close()

    # 回退開關驗證
    monkeypatch.setenv("BALDR_SQLITE_INSPECTOR_SYNC_TABLES", "1")
    sync_service = _FakeInspectorService(["daily_prices", "technical_indicators"])
    sync_widget = SqliteInspectorWidget(sync_service)  # type: ignore[arg-type]
    sync_widget.refresh_tables()
    assert sync_widget.table_selector.count() == 2
    sync_widget.close()


def test_sqlite_inspector_broker_branches_async_and_dark_theme_and_no_1100px_clip(
    qapp: QApplication, tmp_path: Path
) -> None:
    import sqlite3

    db_path = tmp_path / "ro_official_sim.db"
    conn = sqlite3.connect(str(db_path))
    try:
        conn.execute("CREATE TABLE broker_flows (stock_code TEXT, 分點名稱 TEXT)")
        conn.execute("INSERT INTO broker_flows VALUES ('2330', '凱基台北')")
        conn.execute("INSERT INTO broker_flows VALUES ('2330', '元大台北')")
        conn.commit()
    finally:
        conn.close()
    mtime_before = db_path.stat().st_mtime_ns

    branch_gate = threading.Event()
    branch_calls = {"count": 0}

    class _BranchService(_FakeInspectorService):
        def get_distinct_column_values(self, table: str, column: str, limit: int = 1000) -> list[str]:
            branch_calls["count"] += 1
            branch_gate.wait(0.2)
            ro_conn = sqlite3.connect(f"file:{db_path.as_posix()}?mode=ro", uri=True)
            try:
                return [str(r[0]) for r in ro_conn.execute(f'SELECT DISTINCT "{column}" FROM "{table}" LIMIT ?', (limit,)).fetchall()]
            finally:
                ro_conn.close()

    widget = SqliteInspectorWidget(_BranchService(["daily_prices", "broker_flows"]))  # type: ignore[arg-type]
    widget.resize(1100, 720)
    widget.show()
    widget.refresh_tables()
    _wait_tables_idle(qapp, widget)
    assert widget.table_selector.findText("broker_flows") >= 0

    # 切換至 broker_flows 應非同步查詢分點清單，不阻塞 GUI
    widget.table_selector.setCurrentText("broker_flows")
    qapp.processEvents()
    branch_gate.set()
    deadline = time.monotonic() + 2.0
    while getattr(widget, "_branch_worker", None) is not None and time.monotonic() < deadline:
        qapp.processEvents()
        time.sleep(0.005)
    qapp.processEvents()
    assert branch_calls["count"] == 1
    assert widget.broker_branch_combo.findText("凱基台北") >= 0

    # 1100px 寬度下「區間」結束日應落於可視範圍，且不使用亮白色按鈕
    assert widget.end_date_input.isVisible()
    assert widget.end_date_input.mapTo(widget, widget.end_date_input.rect().bottomRight()).x() <= 1100
    assert "#f8fafc" not in widget._compact_filter_button_stylesheet().lower()
    assert "#2563eb" not in widget._calendar_popup_stylesheet().lower()

    # 唯讀查詢不可修改資料庫檔案
    assert db_path.stat().st_mtime_ns == mtime_before

    # 過期分點回呼不可覆蓋目前非 broker_flows 表
    stale_gen = widget._branch_options_generation
    widget.table_selector.setCurrentText("daily_prices")
    qapp.processEvents()
    widget._on_branch_options_async_finished((stale_gen, True, ["過期分點"], "broker_flows"))
    assert widget.broker_branch_combo.findText("過期分點") == -1

    widget.begin_shutdown()
    _wait_tables_idle(qapp, widget)
    widget.close()


def test_sqlite_inspector_locked_recovery_and_preserves_filter_on_table_refresh(
    qapp: QApplication,
) -> None:
    attempts = {"count": 0}

    class _LockOnceService(_FakeInspectorService):
        def get_tables(self) -> list[str]:
            attempts["count"] += 1
            if attempts["count"] == 1:
                self.last_error = "database is locked"
                return []
            self.last_error = None
            return super().get_tables()

    widget = SqliteInspectorWidget(_LockOnceService(["daily_prices", "broker_flows"]))  # type: ignore[arg-type]
    widget.refresh_tables()
    _wait_tables_idle(qapp, widget)
    assert "不可用" in widget.summary_label.text()

    widget.refresh_tables()
    _wait_tables_idle(qapp, widget)
    widget.stock_code_input.setText("2330")
    widget.table_selector.setCurrentText("daily_prices")
    widget.current_page = 2
    widget.refresh_tables()
    _wait_tables_idle(qapp, widget)
    assert widget.stock_code_input.text() == "2330"
    assert widget.current_table == "daily_prices"
    assert widget.current_page == 2

    widget.begin_shutdown()
    _wait_tables_idle(qapp, widget)
    widget.close()
