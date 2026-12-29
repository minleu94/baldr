"""P1 Pilot 2 + P1-C1（回測歷史非同步分頁、真實重試操作、深頁保留、確定性排序、統一入口與回退）回歸測試。"""

from __future__ import annotations

import os
from pathlib import Path
import sqlite3
import time
import threading
from types import SimpleNamespace
from typing import Any

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QSignalBlocker, QTimer, Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from data_module.config import TWStockConfig
from ui_qt import perf_trace
from ui_qt.views.backtest_view import BacktestView


@pytest.fixture
def qapp() -> QApplication:
    return QApplication.instance() or QApplication([])


def _seed_runs(db_path: Path, count: int, *, same_timestamp: bool = False) -> None:
    conn = sqlite3.connect(str(db_path))
    try:
        rows = [
            (
                f"run_{idx:04d}",
                f"測試回放_{idx:04d}",
                "advanced",
                "2025-01-01",
                "2026-06-30",
                0.10,
                -0.05,
                1.2,
                1.4,
                10,
                None,
                "2026-12-10T10:00:00" if same_timestamp else f"2026-12-{(idx % 28) + 1:02d}T10:{(idx % 60):02d}:00",
                "",
                str(db_path.parent / f"run_{idx:04d}.json"),
            )
            for idx in range(count)
        ]
        conn.executemany(
            """
            INSERT INTO runs (
                run_id, run_name, profile_id, start_date, end_date,
                total_return, max_drawdown, sharpe_ratio, sortino_ratio, total_trades,
                promoted_version_id, created_at, notes, data_path
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            rows,
        )
        conn.commit()
    finally:
        conn.close()


def _wait_history_idle(app: QApplication, view: BacktestView, timeout_sec: float = 5.0) -> None:
    deadline = time.perf_counter() + timeout_sec
    while time.perf_counter() < deadline:
        app.processEvents()
        worker = getattr(view, "_portfolio_history_worker", None)
        if worker is None or not worker.isRunning():
            app.processEvents()
            return
        time.sleep(0.01)
    raise TimeoutError("BacktestView 歷史載入背景工作逾時未完成")


def _make_view(tmp_path: Path, run_count: int, *, same_timestamp: bool = False) -> BacktestView:
    config = TWStockConfig(
        data_root=tmp_path / "data",
        output_root=tmp_path / "output",
    )
    view = BacktestView(
        backtest_service=SimpleNamespace(config=config),
        config=config,
        defer_initial_history_load=True,
    )
    assert view.portfolio_run_repository is not None
    if run_count > 0:
        _seed_runs(view.portfolio_run_repository.db_path, run_count, same_timestamp=same_timestamp)
    return view


def test_pilot2_async_paginated_load_and_load_more_via_activated(
    qapp: QApplication, tmp_path: Path
) -> None:
    view = _make_view(tmp_path, 250)
    perf_trace.enable_trace(clear=True)
    try:
        intent = perf_trace.begin_intent("overview", "backtests")
        view.show()
        qapp.processEvents()
        rec = perf_trace.end_intent(intent)
        assert rec is not None
        assert rec.counters.get("backtest_sync_history_sql", 0) == 0

        _wait_history_idle(qapp, view)
        combo = view.portfolio_history_combo
        assert combo.count() == 102
        assert combo.itemData(combo.count() - 1) == view._PORTFOLIO_HISTORY_LOAD_MORE_SENTINEL

        # 透過 QComboBox.activated 訊號觸發「載入更多」（真實使用者選取行為）
        combo.activated.emit(combo.count() - 1)
        _wait_history_idle(qapp, view)
        assert combo.count() == 202

        combo.activated.emit(combo.count() - 1)
        _wait_history_idle(qapp, view)
        assert combo.count() == 251
        assert combo.itemData(combo.count() - 1) != view._PORTFOLIO_HISTORY_LOAD_MORE_SENTINEL
    finally:
        perf_trace.disable_trace()
        perf_trace.clear_records()
        view.begin_shutdown()
        _wait_history_idle(qapp, view)
        view.close()


def test_p1c1_deep_page_selected_run_preserved_on_full_refresh(
    qapp: QApplication, tmp_path: Path
) -> None:
    """第二頁以後的 run_id 在完整刷新後仍須釘選保留於 ComboBox，且不誤觸發重讀。"""
    view = _make_view(tmp_path, 160, same_timestamp=True)
    view.show()
    _wait_history_idle(qapp, view)

    combo = view.portfolio_history_combo
    # 載入第二頁
    combo.activated.emit(combo.count() - 1)
    _wait_history_idle(qapp, view)
    assert combo.count() == 161

    # 選取第 130 筆（確定不在第一頁前 100 筆內）
    deep_run_id = combo.itemData(130)
    assert isinstance(deep_run_id, str)
    combo.blockSignals(True)
    combo.setCurrentIndex(130)
    combo.blockSignals(False)
    view.current_portfolio_run_id = deep_run_id

    signal_hits: list[int] = []
    combo.currentIndexChanged.connect(signal_hits.append)

    # 透過 _refresh_research_registry() 觸發完整刷新（應走非同步分頁且保留深頁 run_id）
    perf_trace.enable_trace(clear=True)
    try:
        intent = perf_trace.begin_intent("backtests", "backtests")
        view._refresh_research_registry()
        rec = perf_trace.end_intent(intent)
        assert rec is not None
        assert rec.counters.get("backtest_sync_history_sql", 0) == 0
        _wait_history_idle(qapp, view)
    finally:
        perf_trace.disable_trace()
        perf_trace.clear_records()

    assert combo.currentData() == deep_run_id
    assert combo.findData(deep_run_id) >= 1
    assert signal_hits == []

    view.begin_shutdown()
    _wait_history_idle(qapp, view)
    view.close()


def test_p1c1_deterministic_secondary_sort_same_timestamp(tmp_path: Path) -> None:
    """相同 created_at 時間戳時，分頁須依 run_id DESC 確定性排序，無重複與漏項。"""
    view = _make_view(tmp_path, 25, same_timestamp=True)
    repo = view.portfolio_run_repository
    assert repo is not None
    page1, total1 = repo.list_runs_page(limit=10, offset=0)
    page2, total2 = repo.list_runs_page(limit=10, offset=10)
    page3, total3 = repo.list_runs_page(limit=10, offset=20)
    assert total1 == total2 == total3 == 25
    ids = [r["run_id"] for r in page1 + page2 + page3]
    assert len(ids) == 25
    assert len(set(ids)) == 25
    assert ids == sorted(ids, reverse=True)
    view.begin_shutdown()
    view.close()


def test_p1c1_query_failure_retry_via_real_button_click_and_activated(
    qapp: QApplication, tmp_path: Path
) -> None:
    """查詢失敗時，獨立重試按鈕（QTest.mouseClick）與 ComboBox activated(0) 皆能真實觸發重試。"""
    view = _make_view(tmp_path, 5)
    real_repo = view.portfolio_run_repository

    class _FailingRepo:
        def list_runs_page(self, **_kwargs: Any) -> tuple[list[dict[str, Any]], int]:
            raise RuntimeError("sqlite busy")

    view.portfolio_run_repository = _FailingRepo()  # type: ignore[assignment]
    # 展開並勾選推薦回放設定群組，使重試按鈕處於真實啟用與可點擊狀態
    if hasattr(view, "recommendation_portfolio_group"):
        view.recommendation_portfolio_group.setVisible(True)
        view.recommendation_portfolio_group.setChecked(True)
    view.show()
    _wait_history_idle(qapp, view)

    combo = view.portfolio_history_combo
    retry_btn = view.retry_portfolio_history_btn
    assert view._portfolio_history_loaded is False
    assert combo.signalsBlocked() is False
    assert combo.itemData(0) == view._PORTFOLIO_HISTORY_RETRY_SENTINEL
    assert retry_btn is not None and not retry_btn.isHidden() and retry_btn.isEnabled()

    # 1) 透過真實 QTest.mouseClick 點擊獨立重試按鈕
    view.portfolio_run_repository = real_repo
    QTest.mouseClick(retry_btn, Qt.MouseButton.LeftButton)
    _wait_history_idle(qapp, view)
    assert view._portfolio_history_loaded is True
    assert combo.count() == 6
    assert retry_btn.isHidden()

    # 2) 再次注入失敗，驗證 index 0 時透過 activated(0) 亦可重試成功
    view.portfolio_run_repository = _FailingRepo()  # type: ignore[assignment]
    view._portfolio_history_loaded_items.clear()
    view._refresh_portfolio_history_combo_async(append=False)
    _wait_history_idle(qapp, view)
    assert combo.currentIndex() == 0
    assert combo.itemData(0) == view._PORTFOLIO_HISTORY_RETRY_SENTINEL

    view.portfolio_run_repository = real_repo
    combo.activated.emit(0)
    _wait_history_idle(qapp, view)
    assert view._portfolio_history_loaded is True
    assert combo.count() == 6

    view.begin_shutdown()
    _wait_history_idle(qapp, view)
    view.close()


def test_p1c1_qsignalblocker_preserves_preexisting_blocked_state(
    qapp: QApplication, tmp_path: Path
) -> None:
    view = _make_view(tmp_path, 3)
    combo = view.portfolio_history_combo
    combo.blockSignals(True)
    try:
        view._refresh_portfolio_history_combo()
        # QSignalBlocker 須還原原本的 True，不可誤改為 False
        assert combo.signalsBlocked() is True
    finally:
        combo.blockSignals(False)
    view.begin_shutdown()
    view.close()


def test_pilot2_stale_generation_and_empty_and_rollback(
    qapp: QApplication, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # 空資料驗證
    empty_view = _make_view(tmp_path / "empty", 0)
    empty_view.show()
    _wait_history_idle(qapp, empty_view)
    assert empty_view.portfolio_history_combo.count() == 1
    assert "尚無歷史" in empty_view.portfolio_history_combo.itemText(0)
    # 過期世代丟棄
    gen = empty_view._portfolio_history_generation
    empty_view._on_portfolio_history_async_finished(
        (gen - 1, True, ([("過期項目", "stale_run")], 1, None), False, None)
    )
    assert empty_view.portfolio_history_combo.findData("stale_run") == -1
    empty_view.begin_shutdown()
    _wait_history_idle(qapp, empty_view)
    empty_view.close()

    # 回退開關驗證
    monkeypatch.setenv("BALDR_BACKTEST_SYNC_HISTORY", "1")
    sync_view = _make_view(tmp_path / "sync", 8)
    perf_trace.enable_trace(clear=True)
    try:
        intent = perf_trace.begin_intent("overview", "backtests")
        sync_view.show()
        qapp.processEvents()
        rec = perf_trace.end_intent(intent)
        assert rec is not None
        assert rec.counters.get("backtest_sync_history_sql", 0) == 1
        assert sync_view.portfolio_history_combo.count() == 9
    finally:
        perf_trace.disable_trace()
        perf_trace.clear_records()
        sync_view.begin_shutdown()
        _wait_history_idle(qapp, sync_view)
        sync_view.close()


def test_r1_bt01_delete_selected_run_clears_combo_and_never_resurrects(
    qapp: QApplication, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from PySide6.QtWidgets import QMessageBox

    view = _make_view(tmp_path / "delete_no_resurrect", 5, same_timestamp=True)
    view.show()
    _wait_history_idle(qapp, view)

    combo = view.portfolio_history_combo
    target_run_id = combo.itemData(1)
    assert isinstance(target_run_id, str)
    view.current_portfolio_run_id = target_run_id
    # The fixture contains summaries only. Seed the selection without opening a missing detail file.
    with QSignalBlocker(combo):
        combo.setCurrentIndex(1)

    monkeypatch.setattr(QMessageBox, "question", lambda *args, **kwargs: QMessageBox.StandardButton.Yes)
    monkeypatch.setattr(QMessageBox, "information", lambda *args, **kwargs: QMessageBox.StandardButton.Ok)

    view._delete_recommendation_portfolio_result()
    _wait_history_idle(qapp, view)

    assert view.current_portfolio_run_id is None
    assert combo.currentIndex() == 0
    assert combo.findData(target_run_id) == -1
    assert all(rid != target_run_id for _, rid in view._portfolio_history_loaded_items)

    # 強制觸發另一次刷新，確認不會透過 preserved_fallback_entry 復活已刪除紀錄
    view._refresh_portfolio_history_combo_async(append=False)
    _wait_history_idle(qapp, view)
    assert combo.findData(target_run_id) == -1
    assert combo.currentIndex() == 0

    view.begin_shutdown()
    _wait_history_idle(qapp, view)
    view.close()


def test_r1_bt02_keyset_cursor_pagination_handles_add_and_delete_without_dups_or_omissions(
    qapp: QApplication, tmp_path: Path
) -> None:
    view = _make_view(tmp_path / "keyset", 150, same_timestamp=True)
    repo = view.portfolio_run_repository
    assert repo is not None

    # 驗證 repository list_runs_page 支援 keyset cursor 且無重複/遺漏
    page1, total = repo.list_runs_page(limit=60)
    assert total == 150
    assert len(page1) == 60
    cursor1 = (page1[-1]["created_at"], page1[-1]["run_id"])
    page2, _ = repo.list_runs_page(limit=60, cursor=cursor1)
    cursor2 = (page2[-1]["created_at"], page2[-1]["run_id"])
    page3, _ = repo.list_runs_page(limit=60, cursor=cursor2)
    combined_ids = [r["run_id"] for r in (*page1, *page2, *page3)]
    assert len(combined_ids) == 150
    assert len(set(combined_ids)) == 150

    # UI 分頁期間於最前面新增一筆較新紀錄，並刪除一筆已載入紀錄，載入更多不應重複或遺漏第 101 筆
    view.show()
    _wait_history_idle(qapp, view)
    combo = view.portfolio_history_combo
    loaded_page1_ids = [rid for _, rid in view._portfolio_history_loaded_items]
    assert len(loaded_page1_ids) == 100

    conn = sqlite3.connect(str(repo.db_path))
    try:
        conn.execute(
            """
            INSERT INTO runs (
                run_id, run_name, profile_id, start_date, end_date,
                total_return, max_drawdown, sharpe_ratio, sortino_ratio, total_trades,
                promoted_version_id, created_at, notes, data_path
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                "run_newest_9999",
                "新增最新回測",
                "advanced",
                "2025-01-01",
                "2026-06-30",
                0.20,
                -0.03,
                1.5,
                1.7,
                12,
                None,
                "2026-12-15T10:00:00",
                "",
                "",
            ),
        )
        conn.execute("DELETE FROM runs WHERE run_id = ?", (loaded_page1_ids[5],))
        conn.commit()
    finally:
        conn.close()

    combo.activated.emit(combo.count() - 1)
    _wait_history_idle(qapp, view)

    loaded_after = [rid for _, rid in view._portfolio_history_loaded_items]
    assert len(loaded_after) == len(set(loaded_after))
    assert len(loaded_after) == 150  # 100 from page 1 + remaining 50 older runs (no omission at boundary!)

    view.begin_shutdown()
    _wait_history_idle(qapp, view)
    view.close()


def test_r1_bt02_fast_switch_cancel_close_and_locked_error_retry(
    qapp: QApplication, tmp_path: Path
) -> None:
    view = _make_view(tmp_path / "fast_cancel", 20, same_timestamp=True)
    orig_repo = view.portfolio_run_repository
    attempts = {"count": 0}

    class _LockOnceRepo:
        db_path = orig_repo.db_path

        def list_runs_page(self, **kwargs: Any) -> tuple[list[dict[str, Any]], int]:
            attempts["count"] += 1
            if attempts["count"] == 1:
                raise sqlite3.OperationalError("database is locked")
            return orig_repo.list_runs_page(**kwargs)

        def get_run_summary(self, run_id: str) -> dict[str, Any] | None:
            return orig_repo.get_run_summary(run_id)

    view.portfolio_run_repository = _LockOnceRepo()  # type: ignore[assignment]
    view.recommendation_portfolio_group.setVisible(True)
    view.recommendation_portfolio_group.setChecked(True)
    view.show()
    _wait_history_idle(qapp, view)
    assert view.retry_portfolio_history_btn.isVisible()
    assert view.portfolio_history_combo.itemData(0) == view._PORTFOLIO_HISTORY_RETRY_SENTINEL

    view.retry_portfolio_history_btn.click()
    _wait_history_idle(qapp, view)
    assert not view.retry_portfolio_history_btn.isVisible()
    assert view.portfolio_history_combo.count() == 21

    # 連續快速重刷並立即 begin_shutdown / close
    for _ in range(3):
        view._refresh_portfolio_history_combo_async(append=False)
    view.begin_shutdown()
    _wait_history_idle(qapp, view)
    view.close()


def test_portfolio_history_slow_query_keeps_ui_timer_responsive(
    qapp: QApplication, tmp_path: Path, monkeypatch
) -> None:
    """資料庫查詢阻塞時，主執行緒仍可處理事件，關閉前排空 worker。"""
    view = _make_view(tmp_path, 1)
    entered = threading.Event()
    release = threading.Event()
    original = view.portfolio_run_repository.list_runs_page

    def slow_query(*args, **kwargs):
        entered.set()
        if not release.wait(5):
            raise TimeoutError("test did not release query")
        return original(*args, **kwargs)

    monkeypatch.setattr(view.portfolio_run_repository, "list_runs_page", slow_query)
    ticks = []
    timer = QTimer(view)
    timer.setInterval(25)
    timer.timeout.connect(lambda: ticks.append(time.monotonic()))
    timer.start()
    try:
        view._refresh_portfolio_history_combo_async()
        deadline = time.monotonic() + 3
        while not entered.is_set() and time.monotonic() < deadline:
            QTest.qWait(10)
        assert entered.is_set(), "background query did not start"
        ticks.clear()
        QTest.qWait(200)
        assert len(ticks) >= 3, "UI event loop did not progress while the query waited"
        assert not release.is_set()
    finally:
        release.set()
        view.begin_shutdown()
        _wait_history_idle(qapp, view)
        timer.stop()
        view.close()


def _registry_metadata(run_id):
    return SimpleNamespace(
        run_id=run_id, run_type="recommendation_portfolio",
        normalized_params={}, original_input={},
    )


def _wait_registry_workers(qapp, view, timeout_sec=5):
    deadline = time.monotonic() + timeout_sec
    while time.monotonic() < deadline:
        qapp.processEvents()
        if not any(worker.isRunning() for worker in view._registry_portfolio_workers):
            qapp.processEvents()
            return
        QTest.qWait(10)
    raise TimeoutError("registry workers did not stop")


def test_slow_registry_read_keeps_ui_responsive_and_discards_old_result(
    qapp, tmp_path, monkeypatch
):
    import pandas as pd
    from app_module.recommendation_portfolio_dtos import RecommendationPortfolioBacktestResultDTO
    from ui_qt.views import backtest_view as module

    view = _make_view(tmp_path, 0)
    result = RecommendationPortfolioBacktestResultDTO({}, pd.DataFrame(), pd.DataFrame(), [], [], [])
    entered, release = threading.Event(), threading.Event()
    shown = []

    def fake_read(_config, _service, metadata, *, cancel_callback=None):
        if metadata.run_id == "old":
            entered.set()
            if not release.wait(5):
                raise TimeoutError("test did not release old read")
        return result

    monkeypatch.setattr(module, "read_exact_portfolio_result", fake_read)
    monkeypatch.setattr(view, "_show_recommendation_portfolio_result",
                        lambda result, **kwargs: shown.append((view.current_recommendation_registry_run_id, result)))
    ticks = []
    timer = QTimer(view)
    timer.setInterval(25)
    timer.timeout.connect(lambda: ticks.append(time.monotonic()))
    timer.start()
    try:
        view._open_recommendation_registry_run(_registry_metadata("old"))
        deadline = time.monotonic() + 3
        while not entered.is_set() and time.monotonic() < deadline:
            QTest.qWait(10)
        assert entered.is_set()
        assert "正在讀取已保存推薦回放" in view.product_run_status.text()
        ticks.clear()
        QTest.qWait(200)
        assert len(ticks) >= 3
        view._open_recommendation_registry_run(_registry_metadata("new"))
        deadline = time.monotonic() + 3
        while not shown and time.monotonic() < deadline:
            QTest.qWait(10)
        assert shown == [("new", result)]
        assert "來源完整性已核對" in view.product_run_status.text()
        release.set()
        _wait_registry_workers(qapp, view)
        assert shown == [("new", result)]
    finally:
        release.set()
        view.begin_shutdown()
        _wait_registry_workers(qapp, view)
        timer.stop()
        view.close()


def test_registry_read_shutdown_waits_and_does_not_apply_queued_result(
    qapp, tmp_path, monkeypatch
):
    from ui_qt.views import backtest_view as module

    view = _make_view(tmp_path, 0)
    entered, release = threading.Event(), threading.Event()
    shown = []

    def fake_read(*args, **kwargs):
        entered.set()
        if not release.wait(5):
            raise TimeoutError("test did not release read")
        return object()

    monkeypatch.setattr(module, "read_exact_portfolio_result", fake_read)
    monkeypatch.setattr(module.QMessageBox, "critical", lambda *args: shown.append(args))
    try:
        view.show()
        qapp.processEvents()
        view._open_recommendation_registry_run(_registry_metadata("pending"))
        deadline = time.monotonic() + 3
        while not entered.is_set() and time.monotonic() < deadline:
            QTest.qWait(10)
        assert entered.is_set()
        assert view.close() is False
        assert view.isVisible()
        release.set()
        _wait_registry_workers(qapp, view)
        assert view.request_cooperative_shutdown() is True
        assert view.close() is True
        assert not shown
    finally:
        release.set()
        view.begin_shutdown()
        _wait_registry_workers(qapp, view)
        view.close()


@pytest.mark.parametrize("known_error", [True, False])
def test_registry_read_error_keeps_existing_result_and_shows_safe_message(
    qapp, tmp_path, monkeypatch, known_error
):
    from app_module.recommendation.portfolio_result_reader import RecommendationPortfolioResultReadbackError
    from ui_qt.views import backtest_view as module

    view = _make_view(tmp_path, 0)
    view.current_recommendation_registry_run_id = "previous"
    messages = []
    error = RecommendationPortfolioResultReadbackError("來源驗證失敗") if known_error else RuntimeError("internal detail")

    def fail_read(*args, **kwargs):
        raise error

    monkeypatch.setattr(module, "read_exact_portfolio_result", fail_read)
    monkeypatch.setattr(module.QMessageBox, "critical", lambda *args: messages.append(args))
    try:
        view._open_recommendation_registry_run(_registry_metadata("new"))
        _wait_registry_workers(qapp, view)
        assert view.current_recommendation_registry_run_id == "previous"
        assert len(messages) == 1
        assert ("來源驗證失敗" if known_error else "沒有套用部分結果") in messages[0][2]
        assert "internal detail" not in messages[0][2]
    finally:
        view.begin_shutdown()
        _wait_registry_workers(qapp, view)
        view.close()


def test_registry_read_cannot_overwrite_newly_selected_legacy_result(
    qapp, tmp_path, monkeypatch
):
    import pandas as pd
    from app_module.recommendation_portfolio_dtos import RecommendationPortfolioBacktestResultDTO
    from ui_qt.views import backtest_view as module

    view = _make_view(tmp_path, 0)
    entered, release = threading.Event(), threading.Event()
    result = RecommendationPortfolioBacktestResultDTO({}, pd.DataFrame(), pd.DataFrame(), [], [], [])
    shown = []

    def slow_read(*args, **kwargs):
        entered.set()
        if not release.wait(5):
            raise TimeoutError("test did not release read")
        return result

    monkeypatch.setattr(module, "read_exact_portfolio_result", slow_read)
    monkeypatch.setattr(view, "_show_recommendation_portfolio_result",
                        lambda result, **kwargs: shown.append(kwargs["result_source"]))
    view.portfolio_run_repository = SimpleNamespace(
        load_run=lambda run_id: {"result_dto": result, "notes": ""}
    )
    with QSignalBlocker(view.portfolio_history_combo):
        view.portfolio_history_combo.clear()
        view.portfolio_history_combo.addItem("legacy", "legacy-id")
    try:
        view._open_recommendation_registry_run(_registry_metadata("old"))
        deadline = time.monotonic() + 3
        while not entered.is_set() and time.monotonic() < deadline:
            QTest.qWait(10)
        assert entered.is_set()
        view._on_portfolio_history_changed(0)
        assert shown == ["legacy_history"]
        assert "不再套用先前讀回" in view.product_run_status.text()
        release.set()
        _wait_registry_workers(qapp, view)
        assert shown == ["legacy_history"]
        assert view.current_portfolio_run_id == "legacy-id"
        assert view.current_recommendation_registry_run_id is None
    finally:
        release.set()
        view.begin_shutdown()
        _wait_registry_workers(qapp, view)
        view.close()
