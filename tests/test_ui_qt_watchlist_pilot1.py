"""P1 Pilot 1（自選頁非同步刷新、去重投影、狀態保留與回退開關）回歸測試。"""

from __future__ import annotations

import os
import threading
import time
from types import SimpleNamespace
from typing import Any

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication, QMessageBox

from ui_qt import perf_trace
from ui_qt.main import MainWindow
from ui_qt.views.watchlist_product_layout import WatchlistProductLayout
from ui_qt.views.watchlist_view import WatchlistView


@pytest.fixture
def qapp() -> QApplication:
    return QApplication.instance() or QApplication([])


@pytest.fixture(autouse=True)
def fail_on_watchlist_error(monkeypatch: pytest.MonkeyPatch) -> None:
    # Surface initialization errors instead of blocking offscreen CI in a modal dialog.
    monkeypatch.setattr(QMessageBox, "critical", lambda parent, title, message: pytest.fail(str(message)))


def test_search_tracks_stock_after_sort(qapp: QApplication) -> None:
    view = WatchlistView(watchlist_service=_MutableWatchlistService(_sample_rows(10)), config=None)
    layout = WatchlistProductLayout(view)
    layout.install()
    try:
        view.candidate_search_input.setText("2300")
        model = view.stocks_model
        col = model._visible_columns.index("證券代號")
        for order in (Qt.AscendingOrder, Qt.DescendingOrder):
            model.sort(col, order)
            visible = [code for row, code in enumerate(model.column_values("證券代號"))
                       if not view.stocks_table.isRowHidden(row)]
            assert visible == ["2300"]
    finally:
        view.begin_shutdown()
        view.close()


class _MutableWatchlistService:
    def __init__(self, rows: list[dict[str, Any]], *, delay_sec: float = 0.0) -> None:
        self.rows = [dict(r) for r in rows]
        self.delay_sec = delay_sec
        self.calls = 0

    def get_stocks(self, **_kwargs: Any) -> list[dict[str, Any]]:
        self.calls += 1
        if self.delay_sec > 0:
            time.sleep(self.delay_sec)
        return [dict(r) for r in self.rows]

    def get_stock_codes(self, **_kwargs: Any) -> list[str]:
        return [str(r["stock_code"]) for r in self.rows]

    def list_groups(self) -> list[dict[str, Any]]:
        return [{"watchlist_id": "default", "name": "預設自選"}]


def _sample_rows(count: int = 30) -> list[dict[str, Any]]:
    return [
        {
            "stock_code": f"{2300 + idx:04d}",
            "stock_name": f"範例股{idx:02d}",
            "source": "manual" if idx % 2 == 0 else "recommendation",
            "added_at": "2026-12-10T09:00:00",
            "notes": "",
        }
        for idx in range(count)
    ]


def _wait_workers(app: QApplication, view: WatchlistView, timeout_sec: float = 5.0) -> None:
    deadline = time.perf_counter() + timeout_sec
    while time.perf_counter() < deadline:
        app.processEvents()
        w_busy = view._watchlist_load_worker is not None and view._watchlist_load_worker.isRunning()
        u_busy = view._universe_load_worker is not None and view._universe_load_worker.isRunning()
        if not w_busy and not u_busy:
            app.processEvents()
            return
        time.sleep(0.01)


def test_pilot1_dedup_search_and_sync_rows_on_data_change(qapp: QApplication) -> None:
    service = _MutableWatchlistService(_sample_rows(20))
    view = WatchlistView(watchlist_service=service, config=None)
    layout = WatchlistProductLayout(view)
    layout.install()
    qapp.processEvents()

    # 變更資料並執行一次完整 _load_watchlist（透過 refresh_all_async）
    service.rows.append(
        {
            "stock_code": "9999",
            "stock_name": "新增股",
            "source": "manual",
            "added_at": "2026-12-11T10:00:00",
            "notes": "",
        }
    )
    perf_trace.enable_trace(clear=True)
    try:
        intent = perf_trace.begin_intent("overview", "lists")
        view.refresh_all_async()
        _wait_workers(qapp, view)
        rec = perf_trace.end_intent(intent)
        assert rec is not None
        assert rec.counters.get("watchlist_sync_read", 0) == 0
        assert rec.counters.get("sync_rows_calls", 0) <= 1
        assert rec.counters.get("candidate_search_calls", 0) <= 1
        assert rec.counters.get("resize_columns_calls", 0) == 0
        assert view.stocks_model is not None
        assert len(view.stocks_model.getDataFrame()) == 21
    finally:
        perf_trace.disable_trace()
        perf_trace.clear_records()
        view.begin_shutdown()
        _wait_workers(qapp, view)
        view.close()


def test_pilot1_stale_generation_dropped_and_preserves_latest(qapp: QApplication) -> None:
    service = _MutableWatchlistService(_sample_rows(10))
    view = WatchlistView(watchlist_service=service, config=None)
    qapp.processEvents()

    current_gen = view._watchlist_load_generation
    stale_payload = {
        "snapshot_method_available": False,
        "review_snapshot": None,
        "stocks": [{"stock_code": "0000", "stock_name": "過期股", "source": "manual", "added_at": "2026-01-01"}],
        "display_names": {},
        "watchlist_id": "default",
    }
    # 投遞較舊 generation 的回覆，必須被丟棄
    view._on_watchlist_async_load_finished((current_gen - 1, True, stale_payload, True))
    qapp.processEvents()
    assert view.stocks_model is not None
    codes = view.stocks_model.getDataFrame()["證券代號"].astype(str).tolist()
    assert "0000" not in codes
    assert len(codes) == 10

    view.begin_shutdown()
    _wait_workers(qapp, view)
    view.close()


def test_pilot1_preserves_search_sort_selection_and_scroll_on_refresh(qapp: QApplication) -> None:
    service = _MutableWatchlistService(_sample_rows(40))
    view = WatchlistView(watchlist_service=service, config=None)
    layout = WatchlistProductLayout(view)
    layout.install()
    layout.select_section("candidates")
    view.resize(1000, 600)
    view.show()
    qapp.processEvents()

    # 設定搜尋、排序、選取與捲動
    view.candidate_search_input.setText("231")
    qapp.processEvents()
    view.stocks_table.setSortingEnabled(True)
    view.stocks_table.sortByColumn(0, Qt.DescendingOrder)
    qapp.processEvents()

    # 選取目前可見的第一列
    df_before = view.stocks_model.getDataFrame()
    visible_row = next(
        idx for idx in range(len(df_before)) if not view.stocks_table.isRowHidden(idx)
    )
    expected_code = str(df_before.iloc[visible_row]["證券代號"]).strip()
    view.stocks_table.selectRow(visible_row)
    qapp.processEvents()

    # 資料變動後觸發非同步刷新，應保留搜尋字串、排序與選取標的
    service.rows.append(
        {
            "stock_code": "2319",
            "stock_name": "新加入2319",
            "source": "recommendation",
            "added_at": "2026-12-12T09:00:00",
            "notes": "",
        }
    )
    view.refresh_all_async()
    _wait_workers(qapp, view)

    assert view.candidate_search_input.text() == "231"
    header = view.stocks_table.horizontalHeader()
    assert header.sortIndicatorSection() == 0
    assert header.sortIndicatorOrder() == Qt.DescendingOrder
    selected = view.stocks_table.selectionModel().selectedRows()
    assert len(selected) == 1
    df_after = view.stocks_model.getDataFrame()
    assert str(df_after.iloc[selected[0].row()]["證券代號"]).strip() == expected_code

    view.begin_shutdown()
    _wait_workers(qapp, view)
    view.close()


def test_pilot1_rapid_consecutive_async_refreshes_settle_cleanly(qapp: QApplication) -> None:
    gate = threading.Event()
    calls = {"count": 0}

    class _SlowService(_MutableWatchlistService):
        def get_stocks(self, **_kwargs: Any) -> list[dict[str, Any]]:
            calls["count"] += 1
            if calls["count"] == 2:
                gate.wait(0.2)
            return super().get_stocks(**_kwargs)

    service = _SlowService(_sample_rows(15))
    view = WatchlistView(watchlist_service=service, config=None)
    qapp.processEvents()

    # 連續觸發 3 次快速刷新
    view.refresh_all_async()
    view.refresh_all_async()
    service.rows.append(
        {
            "stock_code": "8888",
            "stock_name": "最終股",
            "source": "manual",
            "added_at": "2026-12-12T10:00:00",
            "notes": "",
        }
    )
    view.refresh_all_async()
    gate.set()
    _wait_workers(qapp, view)

    assert view.stocks_model is not None
    codes = view.stocks_model.getDataFrame()["證券代號"].astype(str).tolist()
    assert "8888" in codes

    view.begin_shutdown()
    _wait_workers(qapp, view)
    view.close()


def test_pilot1_sync_fallback_env_restores_legacy_path(monkeypatch: pytest.MonkeyPatch) -> None:
    called: list[str] = []
    host = SimpleNamespace(
        watchlist_view=SimpleNamespace(
            refresh_all=lambda: called.append("sync_refresh_all"),
            refresh_all_async=lambda: called.append("async_refresh_all"),
        ),
        watchlist_product_layout=SimpleNamespace(
            sync_rows=lambda: called.append("tail_sync_rows"),
        ),
    )

    monkeypatch.delenv("BALDR_WATCHLIST_SYNC_FALLBACK", raising=False)
    MainWindow._on_workspace_selected(host, "watchlist")
    assert called == ["async_refresh_all"]

    called.clear()
    monkeypatch.setenv("BALDR_WATCHLIST_SYNC_FALLBACK", "1")
    MainWindow._on_workspace_selected(host, "watchlist")
    assert called == ["sync_refresh_all", "tail_sync_rows"]


def test_r1_wl01_warm_refresh_fallback_reuses_model_without_rebuild(qapp: QApplication) -> None:
    service = _MutableWatchlistService(_sample_rows(25))
    view = WatchlistView(watchlist_service=service, config=None)
    qapp.processEvents()
    initial_model = view.stocks_model
    assert initial_model is not None

    set_model_calls = {"count": 0}
    orig_set_model = view.stocks_table.setModel

    def _counting_set_model(m: Any) -> None:
        set_model_calls["count"] += 1
        orig_set_model(m)

    view.stocks_table.setModel = _counting_set_model  # type: ignore[method-assign]
    view.refresh_all_async()
    _wait_workers(qapp, view)

    assert view.stocks_model is initial_model
    assert set_model_calls["count"] == 0

    view.begin_shutdown()
    _wait_workers(qapp, view)
    view.close()


def test_r1_wl02_pandas_model_cache_and_zero_resize_columns_to_contents(
    qapp: QApplication, monkeypatch: pytest.MonkeyPatch
) -> None:
    import pandas as pd
    from ui_qt.models.pandas_table_model import PandasTableModel

    df = pd.DataFrame(
        {
            "證券代號": ["2330", "2317", "2454"],
            "漲跌幅": [1.5, -2.0, 0.0],
            "備註": ["A", None, "C"],
        }
    )
    model = PandasTableModel(df)
    assert model.data(model.index(0, 0), Qt.DisplayRole) == "2330"
    assert model.data(model.index(1, 2), Qt.DisplayRole) == ""
    model.sort(1, Qt.DescendingOrder)
    assert model.data(model.index(0, 0), Qt.DisplayRole) == "2330"
    assert model.data(model.index(2, 0), Qt.DisplayRole) == "2317"

    perf_trace.enable_trace(clear=True)
    try:
        service = _MutableWatchlistService(_sample_rows(15))
        view = WatchlistView(watchlist_service=service, config=None)
        qapp.processEvents()
        records = perf_trace.get_records()
        assert sum(r.get("counters", {}).get("resize_columns_calls", 0) for r in records) == 0
    finally:
        perf_trace.disable_trace()
        perf_trace.clear_records()
    view.begin_shutdown()
    _wait_workers(qapp, view)
    view.close()


def test_r1_wl03_search_and_section_switch_avoid_gui_to_dict_and_copy(
    qapp: QApplication, monkeypatch: pytest.MonkeyPatch
) -> None:
    import pandas as pd
    from ui_qt.views.watchlist_product_layout import WatchlistProductLayout

    service = _MutableWatchlistService(_sample_rows(30))
    view = WatchlistView(watchlist_service=service, config=None)
    layout = WatchlistProductLayout(view)
    layout.install()
    qapp.processEvents()

    def _forbid_to_dict(*_args: Any, **_kwargs: Any) -> Any:
        raise AssertionError("GUI 搜尋/切換不應呼叫 DataFrame.to_dict")

    monkeypatch.setattr(pd.DataFrame, "to_dict", _forbid_to_dict)

    # 2305 是 recommendation，預設純自選分頁只收 manual。
    assert layout.select_section("candidates")
    view.candidate_search_input.setText("2305")
    qapp.processEvents()
    visible_codes = [
        view.stocks_model.column_values("證券代號")[i]
        for i in range(view.stocks_model.rowCount())
        if not view.stocks_table.isRowHidden(i)
    ]
    assert visible_codes == ["2305"]

    view.candidate_search_input.setText("")
    layout.select_section("pure_self")
    qapp.processEvents()
    assert "純自選" in layout.structure_summary.text()
    layout.select_section("candidates")
    qapp.processEvents()
    assert "候選池" in layout.structure_summary.text()

    view.begin_shutdown()
    _wait_workers(qapp, view)
    view.close()


def test_r1_wl04_visual_strip_offloads_sqlite_and_honors_shutdown(
    qapp: QApplication, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from ui_qt.widgets.portfolio_visual_strip import WatchlistVisualStrip

    calls = {"count": 0}
    gate = threading.Event()

    def _fake_query(codes: list[str], db_path: Any = None) -> tuple[dict[str, str], dict[str, float]]:
        calls["count"] += 1
        gate.wait(0.2)
        return ({c: "半導體" for c in codes}, {c: 1.5 for c in codes})

    monkeypatch.setattr("ui_qt.widgets.portfolio_visual_strip._query_stock_industries_and_changes", _fake_query)
    strip = WatchlistVisualStrip(db_path=tmp_path / "missing.db")
    strip.update_from_stocks(["2330", "2317"])
    # 非同步查詢尚未完成前應維持隱藏且不阻塞建構
    assert calls["count"] <= 1
    gate.set()
    deadline = time.monotonic() + 2.0
    while strip._worker is not None and time.monotonic() < deadline:
        qapp.processEvents()
        time.sleep(0.005)
    qapp.processEvents()
    assert "半導體" in strip.industry_label.text()

    # 第二次相同清單應命中快取，不再重查 SQLite
    strip.update_from_stocks(["2330", "2317"])
    assert calls["count"] == 1

    strip.begin_shutdown()
    strip.close()


def test_reload_preserves_only_exact_same_stock_source(qapp):
    row = _sample_rows(1)[0]
    service = _MutableWatchlistService([dict(row, source_id=key) for key in ("a", "b")])
    view = WatchlistView(watchlist_service=service, config=None)
    try:
        assert view.select_stock(row["stock_code"], "b")
        service.rows.append(dict(row, source_id="c"))
        view.refresh_all_async()
        _wait_workers(qapp, view)
        selected = view.stocks_table.selectionModel().selectedRows()
        assert len(selected) == 1
        assert view.stocks_model.getDataFrame().iloc[selected[0].row()]["source_id"] == "b"
        service.rows = [value for value in service.rows if value["source_id"] != "b"]
        view.refresh_all_async()
        _wait_workers(qapp, view)
        assert not view.stocks_table.selectionModel().selectedRows()
        assert view._preview_current_row is None
    finally:
        view.begin_shutdown()
        view.close()


def test_pilot1_async_load_with_real_review_snapshot_service(
    qapp: QApplication, tmp_path: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    """正式 WatchlistService 提供 get_review_snapshot() 時，背景非同步載入須正常轉換快照列。"""
    from app_module.watchlist_service import WatchlistService
    from data_module.config import TWStockConfig

    config = TWStockConfig(
        data_root=tmp_path / "data",
        output_root=tmp_path / "output",
    )
    service = WatchlistService(config)
    service.add_stocks(
        [{"stock_code": "2330", "stock_name": "台積電", "notes": "核心標的", "source": "manual"}]
    )

    view = WatchlistView(
        watchlist_service=service,
        config=None,
        async_initial_load=True,
    )
    layout = WatchlistProductLayout(view)
    layout.install()
    _wait_workers(qapp, view)

    assert view._watchlist_load_succeeded is True
    assert view.stocks_model is not None
    codes = view.stocks_model.getDataFrame()["證券代號"].astype(str).tolist()
    assert codes == ["2330"]
    assert "載入失敗" not in view.status_label.text()

    # 暖切 refresh_all_async 也須正常通過（命中未變指紋）
    from app_module.watchlist_review_state import WatchlistReviewSnapshotRow
    original = WatchlistReviewSnapshotRow.to_stock_mapping
    projected = []

    def count_projection(row):
        projected.append(row.stock_code)
        return original(row)

    monkeypatch.setattr(WatchlistReviewSnapshotRow, "to_stock_mapping", count_projection)
    prior = view.stocks_model
    view.refresh_all_async()
    _wait_workers(qapp, view)
    assert view._watchlist_load_succeeded is True
    assert view.stocks_model.getDataFrame()["證券代號"].astype(str).tolist() == ["2330"]
    assert view.stocks_model is prior and not projected
    assert view._review_source_cache is not None
    path = service.default_watchlist_file
    updated = path.read_bytes() + b"\n"
    path.write_bytes(updated)
    view.refresh_all_async()
    _wait_workers(qapp, view)
    assert view.stocks_model is prior and not projected
    assert view._review_source_cache[1] == updated
    received = []
    for control in (view.technical_bookmark_controls, view.price_bookmark_controls):
        refresh = control.refresh_bookmarks

        def record(*, snapshot_rows=None, original=refresh):
            received.append(snapshot_rows)
            original(snapshot_rows=snapshot_rows)

        monkeypatch.setattr(control, "refresh_bookmarks", record)
    service.add_stocks([{"stock_code": "2317", "stock_name": "鴻海"}])
    view.refresh_all_async()
    _wait_workers(qapp, view)
    assert sorted(projected) == ["2317", "2330"]
    assert len(received) == 2 and received[0] is received[1]
    assert sorted(row["stock_code"] for row in received[0]) == ["2317", "2330"]
    assert sorted(view.stocks_model.column_values("證券代號")) == ["2317", "2330"]

    view.begin_shutdown()
    _wait_workers(qapp, view)
    view.close()
