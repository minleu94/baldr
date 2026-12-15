"""Watchlist 切頁與交互延遲深度剖析腳本（200 / 1000 / 3000 列，隔離資料）。

量測項目（不修改任何 ui_qt/ 或 app_module/ 產品程式碼）：
1. JSON 解碼（_IsolatedDiskWatchlistService.get_stocks 與 _IsolatedDiskUniverseService.list_watchlists）
2. GIL 競爭（背景 Thread CPU 時間 vs Wall 時間、GUI/Worker 重疊時間、離線單讀 vs 併發讀差值）
3. 指紋比對（_watchlist_content_fingerprint）
4. DataFrame 建置（_build_watchlist_dataframe）
5. Worker → GUI slot 派送延遲（背景回傳時間至 _on_watchlist_async_load_finished 入口）
6. PandasTableModel 建置、setModel、sort、visual_strip 更新
7. _apply_candidate_search 搜尋過濾、setRowHidden 迴圈與 WatchlistProductLayout.sync_rows
8. resizeColumnsToContents / clamp_table_column_widths / layout / paint / repaint
9. Benchmark 迴圈與 QTimer 心跳量測誤差校準（QEventLoop 基準 vs processEvents+sleep 輪詢誤差）
10. 切頁後互動延遲：搜尋逐字輸入、捲動步進、選列更新、標的／分頁切換，以及 cProfile 熱點排行
"""

from __future__ import annotations

import argparse
import cProfile
from datetime import datetime, timezone
import functools
import json
import math
import os
from pathlib import Path
import platform
import pstats
import sys
import tempfile
import time
from typing import Any, Callable

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

if "--platform" not in sys.argv:
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

# 在匯入任何 ui_qt 或 data_module 前，將 DATA_ROOT / OUTPUT_ROOT 強制隔離至暫存目錄
_ISOLATED_BOOT_DIR = tempfile.TemporaryDirectory(
    prefix="baldr_wl_prof_boot_", ignore_cleanup_errors=True
)
_BOOT_ROOT = Path(_ISOLATED_BOOT_DIR.name)
for _sub in ("data", "output", "config", "local_app_data", "tmp"):
    (_BOOT_ROOT / _sub).mkdir(parents=True, exist_ok=True)
os.environ["DATA_ROOT"] = str(_BOOT_ROOT / "data")
os.environ["OUTPUT_ROOT"] = str(_BOOT_ROOT / "output")
os.environ["PROFILE"] = "test"
os.environ["APPDATA"] = str(_BOOT_ROOT / "config")
os.environ["LOCALAPPDATA"] = str(_BOOT_ROOT / "local_app_data")
os.environ["XDG_CONFIG_HOME"] = str(_BOOT_ROOT / "config")
os.environ["TEMP"] = str(_BOOT_ROOT / "tmp")
os.environ["TMP"] = str(_BOOT_ROOT / "tmp")
os.environ["FORMAL_DAILY_RUNTIME_ENVIRONMENT_FILE"] = str(
    (_BOOT_ROOT / "config" / "formal_runtime_binding_does_not_exist.json").resolve()
)

from PySide6.QtCore import QCoreApplication, QEvent, QEventLoop, QObject, Qt, QTimer
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QMainWindow, QVBoxLayout, QWidget

from ui_qt import perf_trace
from ui_qt.main import MainWindow
from ui_qt.main_window_coordinator import PRIMARY_NAVIGATION
from ui_qt.models.pandas_table_model import PandasTableModel
from ui_qt.v2_shell import ProductShell
from ui_qt.views import watchlist_view as wl_mod
from ui_qt.views.watchlist_product_layout import WatchlistProductLayout
from ui_qt.views.watchlist_view import WatchlistView
from ui_qt.widgets.adaptive_workspace_stack import AdaptiveWorkspaceStack
from ui_qt.widgets.left_navigation import LeftNavigationWidget, NavigationItem


def _percentile(values: list[float], pct: float) -> float:
    if not values:
        return 0.0
    ordered = sorted(values)
    if len(ordered) == 1:
        return ordered[0]
    rank = (len(ordered) - 1) * (pct / 100.0)
    low = math.floor(rank)
    high = math.ceil(rank)
    if low == high:
        return ordered[low]
    return ordered[low] + (ordered[high] - ordered[low]) * (rank - low)


def _stats(values: list[float]) -> dict[str, float]:
    if not values:
        return {"count": 0, "median_ms": 0.0, "p95_ms": 0.0, "max_ms": 0.0, "sum_ms": 0.0}
    return {
        "count": len(values),
        "median_ms": round(_percentile(values, 50.0), 4),
        "p95_ms": round(_percentile(values, 95.0), 4),
        "max_ms": round(max(values), 4),
        "sum_ms": round(sum(values), 4),
    }


class _IsolatedDiskWatchlistService:
    """暫存 JSON 觀察清單服務（包含 0050、2330、2382 與壓測列，絕不碰正式 DATA_ROOT）。"""

    def __init__(self, root: Path, row_count: int) -> None:
        self._path = root / f"watchlist_{row_count}.json"
        self.decode_durations_ms: list[float] = []
        stocks: list[dict[str, Any]] = []
        seed_special = [
            ("0050", "元大台灣50", "manual"),
            ("2330", "台積電", "recommendation"),
            ("2382", "廣達", "recommendation"),
        ]
        for idx in range(row_count):
            if idx < len(seed_special):
                code, name, src = seed_special[idx]
            else:
                code = f"{1000 + (idx % 8999):04d}"
                name = f"壓測股{idx:04d}"
                src = "manual" if idx % 3 == 0 else "recommendation"
            stocks.append(
                {
                    "stock_code": code,
                    "stock_name": name,
                    "source": src,
                    "reason": f"隔離壓測理由 {idx}",
                    "added_at": "2026-12-10T09:30:00",
                    "notes": f"備註 {idx}" if idx % 5 == 0 else "",
                    "tags": ["核心"] if idx % 2 == 0 else [],
                }
            )
        self._stocks_cache = stocks
        self._path.write_text(json.dumps(stocks, ensure_ascii=False), encoding="utf-8")

    def mutate_one(self, tag: int) -> None:
        stocks = list(self._stocks_cache)
        stocks[0] = {
            **stocks[0],
            "notes": f"異動壓測標記_{tag}",
        }
        self._stocks_cache = stocks
        self._path.write_text(json.dumps(stocks, ensure_ascii=False), encoding="utf-8")

    def get_stocks(self, **_kwargs: Any) -> list[dict[str, Any]]:
        t0 = time.perf_counter_ns()
        data = json.loads(self._path.read_text(encoding="utf-8"))
        self.decode_durations_ms.append((time.perf_counter_ns() - t0) / 1_000_000.0)
        return data

    def get_stock_codes(self, **_kwargs: Any) -> list[str]:
        return [item["stock_code"] for item in self.get_stocks()]

    def list_groups(self) -> list[dict[str, Any]]:
        return [{"watchlist_id": "default", "name": "預設自選"}]


class _IsolatedDiskUniverseService:
    """暫存目錄模擬多份 JSON 選股清單讀取。"""

    def __init__(self, root: Path, file_count: int = 16) -> None:
        self._root = root
        self._root.mkdir(parents=True, exist_ok=True)
        self.last_list_errors: tuple[str, ...] = ()
        self.decode_durations_ms: list[float] = []
        for idx in range(file_count):
            payload = {
                "watchlist_id": f"u_{idx:02d}",
                "name": f"壓測清單_{idx:02d}",
                "codes": ["0050", "2330", "2382"] + [f"{2300 + j:04d}" for j in range(17)],
            }
            (self._root / f"u_{idx:02d}.json").write_text(
                json.dumps(payload, ensure_ascii=False), encoding="utf-8"
            )

    def list_watchlists(self) -> list[dict[str, Any]]:
        t0 = time.perf_counter_ns()
        items: list[dict[str, Any]] = []
        for path in sorted(self._root.glob("*.json")):
            data = json.loads(path.read_text(encoding="utf-8"))
            items.append(
                {
                    "watchlist_id": data["watchlist_id"],
                    "name": data["name"],
                    "count": len(data.get("codes", [])),
                }
            )
        self.decode_durations_ms.append((time.perf_counter_ns() - t0) / 1_000_000.0)
        return items


class _PaintProbeFilter(QObject):
    def __init__(self, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self.first_paint_ns: int | None = None
        self.paint_count: int = 0
        self.paint_durations_ms: list[float] = []

    def reset(self) -> None:
        self.first_paint_ns = None
        self.paint_count = 0
        self.paint_durations_ms.clear()

    def eventFilter(self, watched: QObject, event: QEvent) -> bool:  # noqa: N802
        if event.type() == QEvent.Type.Paint:
            now = time.perf_counter_ns()
            if self.first_paint_ns is None:
                self.first_paint_ns = now
            self.paint_count += 1
        return False


class _GuiHeartbeat:
    """16 ms QTimer 心跳探針，同時記錄每次 tick 間隔以分析計時器誤差。"""

    def __init__(self, interval_ms: int = 16) -> None:
        self._timer = QTimer()
        self._timer.setInterval(interval_ms)
        self._last_ns: int | None = None
        self.max_gap_ms: float = 0.0
        self.gaps_ms: list[float] = []
        self._timer.timeout.connect(self._on_tick)

    def start(self) -> None:
        self.max_gap_ms = 0.0
        self.gaps_ms.clear()
        self._last_ns = time.perf_counter_ns()
        self._timer.start()

    def _on_tick(self) -> None:
        now = time.perf_counter_ns()
        if self._last_ns is not None:
            gap_ms = (now - self._last_ns) / 1_000_000.0
            self.gaps_ms.append(gap_ms)
            if gap_ms > self.max_gap_ms:
                self.max_gap_ms = gap_ms
        self._last_ns = now

    def stop(self) -> float:
        self._timer.stop()
        return self.max_gap_ms


class _WatchlistIntegrationHost(QMainWindow):
    _prepare_shared_workspace_section = MainWindow._prepare_shared_workspace_section
    _select_main_workspace = MainWindow._select_main_workspace
    _on_workspace_selected = MainWindow._on_workspace_selected

    def __init__(self, row_count: int, temp_root: Path) -> None:
        super().__init__()
        self.resize(1366, 820)
        central = QWidget(self)
        root_layout = QVBoxLayout(central)
        self.setCentralWidget(central)

        self.left_navigation = LeftNavigationWidget(
            tuple(NavigationItem(item.key, item.label, item.icon) for item in PRIMARY_NAVIGATION),
            parent=central,
        )
        self.workspace_stack = AdaptiveWorkspaceStack(central)
        self.workbench_view = QWidget(self.workspace_stack)

        self.watchlist_service = _IsolatedDiskWatchlistService(temp_root, row_count)
        self.universe_service = _IsolatedDiskUniverseService(temp_root / f"universes_{row_count}")
        self.watchlist_view = WatchlistView(
            watchlist_service=self.watchlist_service,
            config=None,
            parent=self.workspace_stack,
        )
        self.watchlist_view.universe_service = self.universe_service
        self.watchlist_product_layout = WatchlistProductLayout(self.watchlist_view)
        self.watchlist_product_layout.install()

        self.workspace_widgets = {
            "workbench": self.workbench_view,
            "watchlist": self.watchlist_view,
        }
        for widget in self.workspace_widgets.values():
            self.workspace_stack.addWidget(widget)

        self.product_shell = ProductShell(self, stock_directory=temp_root / "missing_dir.json")
        root_layout.addWidget(self.product_shell)
        root_layout.addWidget(self.workspace_stack, 1)


def _measure_heartbeat_artifacts(app: QApplication) -> dict[str, Any]:
    """量測純 QEventLoop 與 processEvents+sleep(5ms) 輪詢對 QTimer(16ms) 的量測誤差。"""
    hb = _GuiHeartbeat(16)

    # 1. 純 QEventLoop（無 sleep 干擾，量測 Windows coarse timer 原生解析度）
    loop = QEventLoop()
    QTimer.singleShot(450, loop.quit)
    hb.start()
    loop.exec()
    hb.stop()
    eventloop_gaps = list(hb.gaps_ms)

    # 2. 模擬 benchmark_ui_watchlist_integration._wait_watchlist_idle 的輪詢迴圈
    hb.start()
    deadline = time.perf_counter() + 0.45
    while time.perf_counter() < deadline:
        app.processEvents()
        time.sleep(0.005)
    hb.stop()
    polling_gaps = list(hb.gaps_ms)

    # 3. 精確 timer（Qt.PreciseTimer）對照
    precise_timer = QTimer()
    precise_timer.setTimerType(Qt.TimerType.PreciseTimer)
    precise_timer.setInterval(16)
    precise_gaps: list[float] = []
    last_ns = [time.perf_counter_ns()]

    def _on_precise() -> None:
        now = time.perf_counter_ns()
        precise_gaps.append((now - last_ns[0]) / 1_000_000.0)
        last_ns[0] = now

    precise_timer.timeout.connect(_on_precise)
    loop2 = QEventLoop()
    QTimer.singleShot(450, loop2.quit)
    last_ns[0] = time.perf_counter_ns()
    precise_timer.start()
    loop2.exec()
    precise_timer.stop()

    return {
        "sys_switch_interval_ms": round(sys.getswitchinterval() * 1000.0, 3),
        "coarse_timer_eventloop_gaps_ms": _stats(eventloop_gaps),
        "coarse_timer_polling_sleep5ms_gaps_ms": _stats(polling_gaps),
        "precise_timer_eventloop_gaps_ms": _stats(precise_gaps),
        "note": (
            "Windows 預設 Qt.CoarseTimer 受約 15.6ms 系統時鐘節拍限制，且 _wait_watchlist_idle 中的 "
            "time.sleep(0.005) 與 processEvents() 排空週期會額外放大單次 tick 間隔（約 16~32ms）。"
        ),
    }


def _wait_watchlist_idle(app: QApplication, view: WatchlistView, timeout_ms: int = 12000) -> None:
    deadline = time.perf_counter() + (timeout_ms / 1000.0)
    while time.perf_counter() < deadline:
        app.processEvents()
        w_worker = getattr(view, "_watchlist_load_worker", None)
        u_worker = getattr(view, "_universe_load_worker", None)
        w_busy = w_worker is not None and w_worker.isRunning()
        u_busy = u_worker is not None and u_worker.isRunning()
        if not w_busy and not u_busy:
            app.processEvents()
            return
        time.sleep(0.002)
    raise TimeoutError(f"WatchlistView 背景工作超過 {timeout_ms} ms 未完成")


class _PhaseInstrumentation:
    """以非侵入式方法包裝量測 Watchlist 載入與渲染各階段耗時。"""

    def __init__(self, view: WatchlistView, layout_adapter: WatchlistProductLayout) -> None:
        self.view = view
        self.layout_adapter = layout_adapter
        self._restorers: list[Callable[[], None]] = []
        self.reset()

    def reset(self) -> None:
        self.phases_ms: dict[str, list[float]] = {
            "worker_read_watchlist_source_wall_ms": [],
            "worker_read_watchlist_source_cpu_ms": [],
            "worker_read_watchlist_source_gil_wait_ms": [],
            "worker_fingerprint_ms": [],
            "worker_build_dataframe_ms": [],
            "worker_total_wall_ms": [],
            "worker_total_cpu_ms": [],
            "worker_to_gui_slot_dispatch_ms": [],
            "gui_load_watchlist_total_ms": [],
            "gui_pandas_table_model_init_ms": [],
            "gui_table_set_model_ms": [],
            "gui_model_sort_ms": [],
            "gui_visual_strip_update_ms": [],
            "gui_apply_candidate_search_ms": [],
            "gui_set_row_hidden_ms": [],
            "gui_resize_columns_ms": [],
            "gui_clamp_column_widths_ms": [],
            "gui_sync_rows_ms": [],
            "gui_universe_apply_ms": [],
        }
        self.counts: dict[str, int] = {
            "set_row_hidden_calls": 0,
            "apply_candidate_search_calls": 0,
            "sync_rows_calls": 0,
            "resize_columns_calls": 0,
        }
        self.worker_windows_ns: list[tuple[int, int]] = []
        self.gui_active_windows_ns: list[tuple[int, int]] = []
        self.last_worker_return_ns: int | None = None

    def install(self) -> None:
        view = self.view
        adapter = self.layout_adapter

        def wrap_method(obj: Any, attr: str, wrapper_factory: Callable[[Callable[..., Any]], Callable[..., Any]]) -> None:
            orig = getattr(obj, attr)
            wrapped = wrapper_factory(orig)
            setattr(obj, attr, wrapped)
            self._restorers.append(lambda: setattr(obj, attr, orig))

        # 1. _read_watchlist_source (worker thread)
        wrap_method(
            view,
            "_read_watchlist_source",
            lambda orig: self._make_thread_timed(
                orig, "worker_read_watchlist_source_wall_ms", "worker_read_watchlist_source_cpu_ms", "worker_read_watchlist_source_gil_wait_ms"
            ),
        )
        # 2. _watchlist_content_fingerprint (worker or GUI)
        wrap_method(view, "_watchlist_content_fingerprint", lambda orig: self._make_wall_timed(orig, "worker_fingerprint_ms"))
        # 3. _build_watchlist_dataframe
        wrap_method(view, "_build_watchlist_dataframe", lambda orig: self._make_wall_timed(orig, "worker_build_dataframe_ms"))
        # 4. _on_watchlist_async_load_finished (slot dispatch + GUI load)
        def wrap_async_finished(orig: Callable[..., Any]) -> Callable[..., Any]:
            @functools.wraps(orig)
            def _wrapped(result: Any) -> Any:
                now = time.perf_counter_ns()
                if self.last_worker_return_ns is not None:
                    self.phases_ms["worker_to_gui_slot_dispatch_ms"].append(
                        max(0.0, (now - self.last_worker_return_ns) / 1_000_000.0)
                    )
                    self.last_worker_return_ns = None
                return orig(result)
            return _wrapped
        wrap_method(view, "_on_watchlist_async_load_finished", wrap_async_finished)

        # 5. _start_watchlist_async_load (追蹤 TaskWorker 執行期間與 GIL wait)
        orig_start = view._start_watchlist_async_load
        def wrapped_start_async(*args: Any, **kwargs: Any) -> Any:
            ret = orig_start(*args, **kwargs)
            worker = getattr(view, "_watchlist_load_worker", None)
            if worker is not None and hasattr(worker, "task_function"):
                orig_fn = worker.task_function
                def timed_worker_fn() -> Any:
                    w0 = time.perf_counter_ns()
                    c0 = time.thread_time_ns()
                    res = orig_fn()
                    c1 = time.thread_time_ns()
                    w1 = time.perf_counter_ns()
                    wall_ms = (w1 - w0) / 1_000_000.0
                    cpu_ms = (c1 - c0) / 1_000_000.0
                    self.phases_ms["worker_total_wall_ms"].append(wall_ms)
                    self.phases_ms["worker_total_cpu_ms"].append(cpu_ms)
                    self.worker_windows_ns.append((w0, w1))
                    self.last_worker_return_ns = w1
                    return res
                worker.task_function = timed_worker_fn
            return ret
        view._start_watchlist_async_load = wrapped_start_async  # type: ignore[method-assign]
        self._restorers.append(lambda: setattr(view, "_start_watchlist_async_load", orig_start))

        # 6. _load_watchlist
        wrap_method(view, "_load_watchlist", lambda orig: self._make_wall_timed(orig, "gui_load_watchlist_total_ms"))
        # 7. _apply_candidate_search
        def wrap_search(orig: Callable[..., Any]) -> Callable[..., Any]:
            @functools.wraps(orig)
            def _wrapped(*a: Any, **kw: Any) -> Any:
                self.counts["apply_candidate_search_calls"] += 1
                t0 = time.perf_counter_ns()
                try:
                    return orig(*a, **kw)
                finally:
                    self.phases_ms["gui_apply_candidate_search_ms"].append((time.perf_counter_ns() - t0) / 1_000_000.0)
            return _wrapped
        wrap_method(view, "_apply_candidate_search", wrap_search)

        # 8. stocks_table.setModel / setRowHidden / resizeColumnsToContents
        table = view.stocks_table
        wrap_method(table, "setModel", lambda orig: self._make_wall_timed(orig, "gui_table_set_model_ms"))
        def wrap_set_row_hidden(orig: Callable[..., Any]) -> Callable[..., Any]:
            @functools.wraps(orig)
            def _wrapped(row: int, hide: bool) -> Any:
                self.counts["set_row_hidden_calls"] += 1
                t0 = time.perf_counter_ns()
                try:
                    return orig(row, hide)
                finally:
                    self.phases_ms["gui_set_row_hidden_ms"].append((time.perf_counter_ns() - t0) / 1_000_000.0)
            return _wrapped
        wrap_method(table, "setRowHidden", wrap_set_row_hidden)

        def wrap_resize_cols(orig: Callable[..., Any]) -> Callable[..., Any]:
            @functools.wraps(orig)
            def _wrapped(*a: Any, **kw: Any) -> Any:
                self.counts["resize_columns_calls"] += 1
                t0 = time.perf_counter_ns()
                try:
                    return orig(*a, **kw)
                finally:
                    self.phases_ms["gui_resize_columns_ms"].append((time.perf_counter_ns() - t0) / 1_000_000.0)
            return _wrapped
        wrap_method(table, "resizeColumnsToContents", wrap_resize_cols)

        # 9. visual_strip.update_from_stocks & _apply_universe_list_result
        if hasattr(view, "watchlist_visual_strip"):
            wrap_method(view.watchlist_visual_strip, "update_from_stocks", lambda orig: self._make_wall_timed(orig, "gui_visual_strip_update_ms"))
        if hasattr(view, "_apply_universe_list_result"):
            wrap_method(view, "_apply_universe_list_result", lambda orig: self._make_wall_timed(orig, "gui_universe_apply_ms"))

        # 10. WatchlistProductLayout.sync_rows
        def wrap_sync_rows(orig: Callable[..., Any]) -> Callable[..., Any]:
            @functools.wraps(orig)
            def _wrapped(*a: Any, **kw: Any) -> Any:
                self.counts["sync_rows_calls"] += 1
                t0 = time.perf_counter_ns()
                try:
                    return orig(*a, **kw)
                finally:
                    self.phases_ms["gui_sync_rows_ms"].append((time.perf_counter_ns() - t0) / 1_000_000.0)
            return _wrapped
        wrap_method(adapter, "sync_rows", wrap_sync_rows)

        # 11. module-level PandasTableModel & clamp_table_column_widths inside wl_mod
        orig_ptm_init = PandasTableModel.__init__
        def wrapped_ptm_init(self_m: Any, *a: Any, **kw: Any) -> None:
            t0 = time.perf_counter_ns()
            try:
                orig_ptm_init(self_m, *a, **kw)
            finally:
                self.phases_ms["gui_pandas_table_model_init_ms"].append((time.perf_counter_ns() - t0) / 1_000_000.0)
        PandasTableModel.__init__ = wrapped_ptm_init  # type: ignore[method-assign]
        self._restorers.append(lambda: setattr(PandasTableModel, "__init__", orig_ptm_init))

        orig_ptm_sort = PandasTableModel.sort
        def wrapped_ptm_sort(self_m: Any, *a: Any, **kw: Any) -> None:
            t0 = time.perf_counter_ns()
            try:
                orig_ptm_sort(self_m, *a, **kw)
            finally:
                self.phases_ms["gui_model_sort_ms"].append((time.perf_counter_ns() - t0) / 1_000_000.0)
        PandasTableModel.sort = wrapped_ptm_sort  # type: ignore[method-assign]
        self._restorers.append(lambda: setattr(PandasTableModel, "sort", orig_ptm_sort))

        orig_clamp = wl_mod.clamp_table_column_widths
        def wrapped_clamp(*a: Any, **kw: Any) -> Any:
            t0 = time.perf_counter_ns()
            try:
                return orig_clamp(*a, **kw)
            finally:
                self.phases_ms["gui_clamp_column_widths_ms"].append((time.perf_counter_ns() - t0) / 1_000_000.0)
        wl_mod.clamp_table_column_widths = wrapped_clamp
        self._restorers.append(lambda: setattr(wl_mod, "clamp_table_column_widths", orig_clamp))

    def uninstall(self) -> None:
        for restore in reversed(self._restorers):
            restore()
        self._restorers.clear()

    def _make_wall_timed(self, orig: Callable[..., Any], key: str) -> Callable[..., Any]:
        @functools.wraps(orig)
        def _wrapped(*args: Any, **kwargs: Any) -> Any:
            t0 = time.perf_counter_ns()
            try:
                return orig(*args, **kwargs)
            finally:
                self.phases_ms[key].append((time.perf_counter_ns() - t0) / 1_000_000.0)
        return _wrapped

    def _make_thread_timed(
        self, orig: Callable[..., Any], wall_key: str, cpu_key: str, wait_key: str
    ) -> Callable[..., Any]:
        @functools.wraps(orig)
        def _wrapped(*args: Any, **kwargs: Any) -> Any:
            w0 = time.perf_counter_ns()
            c0 = time.thread_time_ns()
            try:
                return orig(*args, **kwargs)
            finally:
                c1 = time.thread_time_ns()
                w1 = time.perf_counter_ns()
                wall_ms = (w1 - w0) / 1_000_000.0
                cpu_ms = (c1 - c0) / 1_000_000.0
                self.phases_ms[wall_key].append(wall_ms)
                self.phases_ms[cpu_key].append(cpu_ms)
                self.phases_ms[wait_key].append(max(0.0, wall_ms - cpu_ms))
        return _wrapped

    def compute_overlap_ms(self) -> float:
        total_ns = 0
        for g0, g1 in self.gui_active_windows_ns:
            for w0, w1 in self.worker_windows_ns:
                lo = max(g0, w0)
                hi = min(g1, w1)
                if hi > lo:
                    total_ns += hi - lo
        return round(total_ns / 1_000_000.0, 4)

    def summary(self) -> dict[str, Any]:
        return {
            "phases": {k: _stats(v) for k, v in self.phases_ms.items()},
            "counts": dict(self.counts),
            "gui_worker_overlap_total_ms": self.compute_overlap_ms(),
        }


def _run_cprofile_top(prof: cProfile.Profile, limit: int = 18) -> list[dict[str, Any]]:
    ps = pstats.Stats(prof)
    entries: list[tuple[float, float, int, str]] = []
    for func, (_cc, nc, tt, ct, _callers) in ps.stats.items():
        filename, line, func_name = func
        short_file = filename
        for marker in ("technical_analysis\\", "technical_analysis/", "site-packages\\", "site-packages/"):
            if marker in filename:
                short_file = filename.split(marker, 1)[1]
                break
        entries.append((ct, tt, nc, f"{short_file}:{line}:{func_name}"))
    entries.sort(key=lambda x: x[0], reverse=True)
    return [
        {
            "rank": idx + 1,
            "function": name,
            "calls": nc,
            "cumtime_ms": round(ct * 1000.0, 3),
            "tottime_ms": round(tt * 1000.0, 3),
        }
        for idx, (ct, tt, nc, name) in enumerate(entries[:limit])
    ]


def _profile_post_switch_interactions(app: QApplication, host: _WatchlistIntegrationHost) -> dict[str, Any]:
    view = host.watchlist_view
    table = view.stocks_table
    search_input = view.candidate_search_input
    wpl = host.watchlist_product_layout

    # 確保位於 candidates 分頁且有資料
    wpl.select_section("candidates")
    search_input.clear()
    app.processEvents()

    # 1. 搜尋輸入延遲（模擬逐字輸入 "2330" 後清空）
    search_step_ms: list[float] = []
    for query in ("2", "23", "233", "2330", ""):
        t0 = time.perf_counter_ns()
        search_input.setText(query)
        app.processEvents()
        search_step_ms.append((time.perf_counter_ns() - t0) / 1_000_000.0)

    # 2. 捲動步進延遲（PageDown x 6 + repaint）
    scroll_step_ms: list[float] = []
    table.setFocus(Qt.FocusReason.OtherFocusReason)
    app.processEvents()
    for _ in range(6):
        t0 = time.perf_counter_ns()
        QTest.keyClick(table, Qt.Key.Key_PageDown)
        app.processEvents()
        table.viewport().repaint()
        scroll_step_ms.append((time.perf_counter_ns() - t0) / 1_000_000.0)
    table.verticalScrollBar().setValue(0)
    app.processEvents()

    # 3. 選列延遲（連續選取不同股票列，觸發 selectionChanged / _load_selected_analysis / preview card）
    row_select_ms: list[float] = []
    row_count = view.stocks_model.rowCount() if view.stocks_model else 0
    for target_row in [0, min(1, row_count - 1), min(2, row_count - 1), min(10, row_count - 1), min(50, row_count - 1)]:
        if target_row < 0:
            continue
        t0 = time.perf_counter_ns()
        table.selectRow(target_row)
        app.processEvents()
        row_select_ms.append((time.perf_counter_ns() - t0) / 1_000_000.0)

    # 4. 子分頁／標的分區切換延遲（pure_self <-> candidates <-> research_bookmarks <-> saved_codes）
    section_switch_ms: list[float] = []
    for sec in ("pure_self", "candidates", "research_bookmarks", "saved_codes", "candidates"):
        t0 = time.perf_counter_ns()
        wpl.select_section(sec)
        app.processEvents()
        section_switch_ms.append((time.perf_counter_ns() - t0) / 1_000_000.0)

    return {
        "search_typing_step_ms": _stats(search_step_ms),
        "scroll_pagedown_step_ms": _stats(scroll_step_ms),
        "row_selection_ms": _stats(row_select_ms),
        "section_symbol_switch_ms": _stats(section_switch_ms),
    }


def _profile_scale(app: QApplication, row_count: int, iterations: int) -> dict[str, Any]:
    with tempfile.TemporaryDirectory(
        prefix=f"baldr_wl_prof_{row_count}_", ignore_cleanup_errors=True
    ) as tmp_dir:
        temp_root = Path(tmp_dir)
        host = _WatchlistIntegrationHost(row_count, temp_root)
        paint_filter = _PaintProbeFilter(host)
        host.watchlist_view.installEventFilter(paint_filter)
        host.watchlist_view.stocks_table.viewport().installEventFilter(paint_filter)
        instr = _PhaseInstrumentation(host.watchlist_view, host.watchlist_product_layout)
        instr.install()

        host.show()
        app.processEvents()

        # 單獨量測無併發時的靜態背景讀取耗時（對照 GIL 競爭用）
        standalone_read_ms: list[float] = []
        for _ in range(5):
            t0 = time.perf_counter_ns()
            host.watchlist_view._read_watchlist_source("default")
            standalone_read_ms.append((time.perf_counter_ns() - t0) / 1_000_000.0)

        # 暖機 1 次
        host.product_shell.activate_route("lists")
        _wait_watchlist_idle(app, host.watchlist_view)
        host.product_shell.activate_route("overview")
        app.processEvents()

        heartbeat = _GuiHeartbeat(16)

        # Mode A: Warm Unchanged Switch（與 benchmark_ui_watchlist_integration.py 相同）
        instr.reset()
        host.watchlist_service.decode_durations_ms.clear()
        host.universe_service.decode_durations_ms.clear()
        warm_activate_ms: list[float] = []
        warm_first_drain_ms: list[float] = []
        warm_first_paint_ms: list[float] = []
        warm_data_ready_ms: list[float] = []
        warm_final_paint_ms: list[float] = []
        warm_hb_stall_ms: list[float] = []
        loaded_ts: list[int] = []
        host.watchlist_view.watchlistLoaded.connect(lambda: loaded_ts.append(time.perf_counter_ns()))

        for _ in range(iterations):
            host.product_shell.activate_route("overview")
            app.processEvents()
            paint_filter.reset()
            loaded_ts.clear()

            heartbeat.start()
            t0 = time.perf_counter_ns()
            host.product_shell.activate_route("lists")
            t_act = time.perf_counter_ns()
            app.processEvents()
            t_drain = time.perf_counter_ns()
            instr.gui_active_windows_ns.append((t0, t_drain))

            _wait_watchlist_idle(app, host.watchlist_view)
            t_done = loaded_ts[-1] if loaded_ts else time.perf_counter_ns()
            host.watchlist_view.repaint()
            app.processEvents()
            t_final = time.perf_counter_ns()
            hb_stall = heartbeat.stop()

            warm_activate_ms.append((t_act - t0) / 1_000_000.0)
            warm_first_drain_ms.append((t_drain - t0) / 1_000_000.0)
            warm_first_paint_ms.append(
                ((paint_filter.first_paint_ns - t0) / 1_000_000.0)
                if paint_filter.first_paint_ns is not None
                else (t_drain - t0) / 1_000_000.0
            )
            warm_data_ready_ms.append((t_done - t0) / 1_000_000.0)
            warm_final_paint_ms.append((t_final - t0) / 1_000_000.0)
            warm_hb_stall_ms.append(hb_stall)

        warm_summary = instr.summary()
        warm_json_decode = {
            "watchlist_json_decode_ms": _stats(list(host.watchlist_service.decode_durations_ms)),
            "universe_json_decode_ms": _stats(list(host.universe_service.decode_durations_ms)),
        }

        # Mode B: Mutated / Full Rebuild Switch + cProfile（每次變更資料迫使完整重建 DataFrame + Model + Search + Layout）
        instr.reset()
        host.watchlist_service.decode_durations_ms.clear()
        host.universe_service.decode_durations_ms.clear()
        full_activate_ms: list[float] = []
        full_data_ready_ms: list[float] = []
        full_final_paint_ms: list[float] = []
        full_hb_stall_ms: list[float] = []

        profiler = cProfile.Profile()
        full_iters = min(5, max(3, iterations // 3))
        profiler.enable()
        for idx in range(full_iters):
            host.watchlist_service.mutate_one(idx + 1)
            # 重置 _columns_fitted_for_schema 以捕捉冷首載列寬計算與 clamp_table_column_widths
            host.watchlist_view._columns_fitted_for_schema = None
            # 切換至 pure_self 分頁以量測真實 setRowHidden 迴圈開銷
            host.watchlist_product_layout.select_section("pure_self" if idx % 2 == 0 else "candidates")
            host.product_shell.activate_route("overview")
            app.processEvents()
            paint_filter.reset()
            loaded_ts.clear()

            heartbeat.start()
            t0 = time.perf_counter_ns()
            host.product_shell.activate_route("lists")
            t_act = time.perf_counter_ns()
            app.processEvents()
            t_drain = time.perf_counter_ns()
            instr.gui_active_windows_ns.append((t0, t_drain))

            _wait_watchlist_idle(app, host.watchlist_view)
            t_done = loaded_ts[-1] if loaded_ts else time.perf_counter_ns()
            host.watchlist_view.repaint()
            app.processEvents()
            t_final = time.perf_counter_ns()
            hb_stall = heartbeat.stop()

            full_activate_ms.append((t_act - t0) / 1_000_000.0)
            full_data_ready_ms.append((t_done - t0) / 1_000_000.0)
            full_final_paint_ms.append((t_final - t0) / 1_000_000.0)
            full_hb_stall_ms.append(hb_stall)
        profiler.disable()

        full_summary = instr.summary()
        full_json_decode = {
            "watchlist_json_decode_ms": _stats(list(host.watchlist_service.decode_durations_ms)),
            "universe_json_decode_ms": _stats(list(host.universe_service.decode_durations_ms)),
        }
        top_cprofile = _run_cprofile_top(profiler, limit=18)

        # Post-switch input latency（於已載入該規模列數後量測互動延遲）
        instr.reset()
        interactions = _profile_post_switch_interactions(app, host)
        interactions["search_and_section_breakdown"] = instr.summary()

        # 關閉並回收
        instr.uninstall()
        host.watchlist_view.begin_shutdown()
        _wait_watchlist_idle(app, host.watchlist_view)
        host.close()
        host.deleteLater()
        app.processEvents()
        QCoreApplication.sendPostedEvents(host, QEvent.Type.DeferredDelete)
        app.processEvents()

    return {
        "row_count": row_count,
        "standalone_read_ms": _stats(standalone_read_ms),
        "warm_unchanged_switch": {
            "iterations": iterations,
            "sync_activate_ms": _stats(warm_activate_ms),
            "first_drain_ms": _stats(warm_first_drain_ms),
            "first_paint_ms": _stats(warm_first_paint_ms),
            "data_ready_ms": _stats(warm_data_ready_ms),
            "final_paint_ms": _stats(warm_final_paint_ms),
            "heartbeat_stall_ms": _stats(warm_hb_stall_ms),
            "json_decode": warm_json_decode,
            "breakdown": warm_summary,
        },
        "mutated_full_rebuild_switch": {
            "iterations": full_iters,
            "sync_activate_ms": _stats(full_activate_ms),
            "data_ready_ms": _stats(full_data_ready_ms),
            "final_paint_ms": _stats(full_final_paint_ms),
            "heartbeat_stall_ms": _stats(full_hb_stall_ms),
            "json_decode": full_json_decode,
            "breakdown": full_summary,
            "top_cprofile_gui_thread": top_cprofile,
        },
        "post_switch_input_latency": interactions,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Watchlist 切頁卡頓與互動延遲深度剖析（隔離資料）")
    parser.add_argument("--scales", default="200,1000,3000", help="逗號分隔列數規模")
    parser.add_argument("--iterations", type=int, default=12, help="暖切重複次數")
    parser.add_argument("--platform", default="offscreen", help="QT_QPA_PLATFORM")
    parser.add_argument(
        "--output",
        type=Path,
        default=Path("output") / "tasks" / "ui_refactor_full" / "watchlist_profile_report.json",
        help="剖析報告 JSON 輸出路徑",
    )
    args = parser.parse_args(argv)

    os.environ["QT_QPA_PLATFORM"] = args.platform
    app = QApplication.instance() or QApplication([])
    perf_trace.disable_trace()

    heartbeat_calibration = _measure_heartbeat_artifacts(app)
    scales = [int(x.strip()) for x in args.scales.split(",") if x.strip()]
    scale_reports = [_profile_scale(app, scale, args.iterations) for scale in scales]

    report = {
        "schema_version": "baldr-watchlist-stall-profile.v1",
        "timestamp_utc": datetime.now(timezone.utc).isoformat(),
        "environment": {
            "python": sys.version.split()[0],
            "platform": platform.platform(),
            "qt_qpa_platform": os.environ.get("QT_QPA_PLATFORM", "default"),
            "isolated_fixture_only": True,
        },
        "heartbeat_and_loop_artifacts": heartbeat_calibration,
        "scales": scale_reports,
    }
    output_path = args.output
    if not output_path.is_absolute():
        output_path = (PROJECT_ROOT / output_path).resolve()
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps({"status": "passed", "report_path": str(output_path)}, ensure_ascii=False, indent=2))
    import logging
    logging.shutdown()
    _ISOLATED_BOOT_DIR.cleanup()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
