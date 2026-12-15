"""真實 WatchlistView + WatchlistProductLayout 隔離資料整合效能量測腳本（P1 Pilot 1 前後對照）。

特點：
1. 區分 Probe Benchmark，本腳本使用真實 WatchlistView、WatchlistProductLayout、
   PandasTableModel、ProductShell 與 MainWindow 路由方法，並搭配隔離暫存檔案資料。
2. 支援 200 / 1000 / 3000 列壓力規模。
3. 同時量測：
   - 切頁互動耗時（first_paint_ms：透過 Paint EventFilter 捕捉首幀繪製）
   - GUI 單段阻塞（max_gui_stall_ms：結合 16ms QTimer 心跳與同步呼叫耗時）
   - 資料完成渲染時間（data_ready_ms：直到 watchlistLoaded 完成並套用表格）
   - 關鍵計數器（watchlist_sync_read、sync_rows_calls、candidate_search_calls、resize_columns_calls）
"""

from __future__ import annotations

import argparse
from datetime import datetime, timezone
import json
import math
import os
from pathlib import Path
import platform
import sys
import tempfile
import time
from typing import Any

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

if "--platform" not in sys.argv:
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QCoreApplication, QEvent, QEventLoop, QObject, QTimer, Qt
from PySide6.QtWidgets import QApplication, QMainWindow, QVBoxLayout, QWidget

from ui_qt import perf_trace
from ui_qt.main import MainWindow
from ui_qt.main_window_coordinator import PRIMARY_NAVIGATION
from ui_qt.v2_shell import ProductShell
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


class _IsolatedDiskWatchlistService:
    """以暫存 JSON 檔模擬真實磁碟讀取的自選服務（絕不碰觸正式 DATA_ROOT）。"""

    def __init__(self, root: Path, row_count: int) -> None:
        self._path = root / f"watchlist_{row_count}.json"
        stocks = [
            {
                "stock_code": f"{1000 + (idx % 8999):04d}",
                "stock_name": f"壓測股{idx:04d}",
                "source": "manual" if idx % 3 == 0 else "recommendation",
                "reason": f"隔離壓測理由 {idx}",
                "added_at": "2026-12-10T09:30:00",
                "notes": f"備註 {idx}" if idx % 5 == 0 else "",
                "tags": ["核心"] if idx % 2 == 0 else [],
            }
            for idx in range(row_count)
        ]
        self._path.write_text(json.dumps(stocks, ensure_ascii=False), encoding="utf-8")

    def get_stocks(self, **_kwargs: Any) -> list[dict[str, Any]]:
        return json.loads(self._path.read_text(encoding="utf-8"))

    def get_stock_codes(self, **_kwargs: Any) -> list[str]:
        return [item["stock_code"] for item in self.get_stocks()]

    def list_groups(self) -> list[dict[str, Any]]:
        return [{"watchlist_id": "default", "name": "預設自選"}]


class _IsolatedDiskUniverseService:
    """以暫存目錄模擬多份 JSON 選股清單讀取。"""

    def __init__(self, root: Path, file_count: int = 16) -> None:
        self._root = root
        self._root.mkdir(parents=True, exist_ok=True)
        self.last_list_errors: tuple[str, ...] = ()
        for idx in range(file_count):
            payload = {
                "watchlist_id": f"u_{idx:02d}",
                "name": f"壓測清單_{idx:02d}",
                "codes": [f"{2300 + j:04d}" for j in range(20)],
            }
            (self._root / f"u_{idx:02d}.json").write_text(
                json.dumps(payload, ensure_ascii=False), encoding="utf-8"
            )

    def list_watchlists(self) -> list[dict[str, Any]]:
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
        return items


class _PaintProbeFilter(QObject):
    """捕捉目標元件首次 Paint 事件時間戳（單調時鐘）。"""

    def __init__(self, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self.first_paint_ns: int | None = None

    def reset(self) -> None:
        self.first_paint_ns = None

    def eventFilter(self, watched: QObject, event: QEvent) -> bool:  # noqa: N802
        if self.first_paint_ns is None and event.type() == QEvent.Type.Paint:
            self.first_paint_ns = time.perf_counter_ns()
        return False


class _GuiHeartbeat:
    """16 ms PreciseTimer 心跳探針，區分輪詢等待與實際 GUI 事件阻塞。"""

    def __init__(self) -> None:
        self._timer = QTimer()
        self._timer.setTimerType(Qt.TimerType.PreciseTimer)
        self._timer.setInterval(16)
        self._last_ns: int | None = None
        self.max_gap_ms: float = 0.0
        self.max_process_events_ms: float = 0.0
        self._timer.timeout.connect(self._on_tick)

    def start(self) -> None:
        self.max_gap_ms = 0.0
        self.max_process_events_ms = 0.0
        self._last_ns = time.perf_counter_ns()
        self._timer.start()

    def record_process_events(self, elapsed_ms: float) -> None:
        if elapsed_ms > self.max_process_events_ms:
            self.max_process_events_ms = elapsed_ms

    def _on_tick(self) -> None:
        now = time.perf_counter_ns()
        if self._last_ns is not None:
            gap_ms = (now - self._last_ns) / 1_000_000.0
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

    def __init__(self, row_count: int, temp_root: Path, *, review_json: bool = False,
                 review_sqlite: bool = False) -> None:
        super().__init__()
        self.resize(1280, 760)
        central = QWidget(self)
        root_layout = QVBoxLayout(central)
        self.setCentralWidget(central)

        self.left_navigation = LeftNavigationWidget(
            tuple(NavigationItem(item.key, item.label, item.icon) for item in PRIMARY_NAVIGATION),
            parent=central,
        )
        self.workspace_stack = AdaptiveWorkspaceStack(central)
        self.workbench_view = QWidget(self.workspace_stack)

        fixture = _IsolatedDiskWatchlistService(temp_root, row_count)
        self.watchlist_service: Any = fixture
        self.fixture_path = fixture._path
        if review_json or review_sqlite:
            from types import SimpleNamespace
            from app_module.watchlist_service import WatchlistService

            config = SimpleNamespace(output_root=temp_root, db_file=temp_root / "test.db",
                                     resolve_output_path=lambda name: temp_root / name)
            repository = None
            if review_sqlite:
                from data_module.watchlist_repository import WatchlistRepository
                repository = WatchlistRepository(temp_root / "review.sqlite", initialize=True)
                self.revision = repository.save(
                    "default", {"name": "test", "items": fixture.get_stocks()}, expected_revision=None
                )
            service = WatchlistService(config, repository=repository)
            self.fixture_path = service.default_watchlist_file
            if not self.fixture_path.resolve().is_relative_to(temp_root.resolve()):
                raise RuntimeError("壓測清單必須位於隔離目錄內")
            if review_json:
                self.fixture_path.write_text(
                    json.dumps({"name": "test", "items": fixture.get_stocks()}, ensure_ascii=False),
                    encoding="utf-8",
                )
            if len(service.get_review_snapshot().rows) != row_count:
                raise RuntimeError("壓測快照筆數不符")
            self.watchlist_service = service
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


def _wait_watchlist_idle(
    app: QApplication,
    view: WatchlistView,
    timeout_ms: int = 8000,
    heartbeat: _GuiHeartbeat | None = None,
) -> None:
    """等待背景載入完成；逾時明確拋出 TimeoutError 判定失敗。"""
    deadline = time.perf_counter() + (timeout_ms / 1000.0)
    while time.perf_counter() < deadline:
        t_pe0 = time.perf_counter_ns()
        app.processEvents()
        if heartbeat is not None:
            heartbeat.record_process_events((time.perf_counter_ns() - t_pe0) / 1_000_000.0)
        w_worker = getattr(view, "_watchlist_load_worker", None)
        u_worker = getattr(view, "_universe_load_worker", None)
        strip = getattr(view, "watchlist_visual_strip", None)
        s_worker = getattr(strip, "_worker", None) if strip is not None else None
        w_busy = w_worker is not None and w_worker.isRunning()
        u_busy = u_worker is not None and u_worker.isRunning()
        s_busy = s_worker is not None and s_worker.isRunning()
        if not w_busy and not u_busy and not s_busy:
            t_pe1 = time.perf_counter_ns()
            app.processEvents()
            if heartbeat is not None:
                heartbeat.record_process_events((time.perf_counter_ns() - t_pe1) / 1_000_000.0)
            return
        time.sleep(0.005)
    raise TimeoutError(f"WatchlistView 背景工作超過 {timeout_ms} ms 未完成")


def _run_scale(app: QApplication, row_count: int, iterations: int, *, review_json: bool = False,
               review_sqlite: bool = False) -> dict[str, Any]:
    with tempfile.TemporaryDirectory(prefix=f"baldr_wl_int_{row_count}_") as tmp_dir:
        temp_root = Path(tmp_dir)
        host = _WatchlistIntegrationHost(row_count, temp_root, review_json=review_json, review_sqlite=review_sqlite)
        paint_filter = _PaintProbeFilter(host)
        host.watchlist_view.installEventFilter(paint_filter)
        host.watchlist_view.stocks_table.viewport().installEventFilter(paint_filter)

        host.show()
        app.processEvents()

        # 暖機 1 次確保初始元件建置完成
        host.product_shell.activate_route("lists")
        _wait_watchlist_idle(app, host.watchlist_view)
        host.product_shell.activate_route("overview")
        app.processEvents()

        switch_ms_list: list[float] = []
        sync_activate_ms_list: list[float] = []
        first_paint_ms_list: list[float] = []
        data_ready_ms_list: list[float] = []
        final_paint_ms_list: list[float] = []
        hb_stall_ms_list: list[float] = []
        true_gui_stall_ms_list: list[float] = []
        max_gui_stall_ms = 0.0
        max_polling_hb_gap_ms = 0.0
        totals: dict[str, int] = {}

        loaded_ts: list[int] = []

        def _on_loaded() -> None:
            loaded_ts.append(time.perf_counter_ns())

        host.watchlist_view.watchlistLoaded.connect(_on_loaded)

        heartbeat = _GuiHeartbeat()

        for _ in range(iterations):
            host.product_shell.activate_route("overview")
            app.processEvents()
            perf_trace.clear_records()
            paint_filter.reset()
            loaded_ts.clear()

            heartbeat.start()
            t0 = time.perf_counter_ns()
            host.product_shell.activate_route("lists")
            t_after_activate = time.perf_counter_ns()
            # 排空當前事件佇列以捕捉首幀 paintEvent
            t_pe0 = time.perf_counter_ns()
            app.processEvents()
            heartbeat.record_process_events((time.perf_counter_ns() - t_pe0) / 1_000_000.0)
            t_after_first_drain = time.perf_counter_ns()

            # 若為非同步載入，等待背景 worker 完成並渲染至表格（逾時明確失敗）
            _wait_watchlist_idle(app, host.watchlist_view, heartbeat=heartbeat)
            t_data_done = loaded_ts[-1] if loaded_ts else time.perf_counter_ns()
            t_rep0 = time.perf_counter_ns()
            host.watchlist_view.repaint()
            app.processEvents()
            heartbeat.record_process_events((time.perf_counter_ns() - t_rep0) / 1_000_000.0)
            t_final_paint = time.perf_counter_ns()
            hb_stall = heartbeat.stop()

            sync_call_ms = (t_after_activate - t0) / 1_000_000.0
            first_drain_ms = (t_after_first_drain - t0) / 1_000_000.0
            first_paint_ms = (
                (paint_filter.first_paint_ns - t0) / 1_000_000.0
                if paint_filter.first_paint_ns is not None
                else first_drain_ms
            )
            data_ready_ms = (t_data_done - t0) / 1_000_000.0
            final_paint_ms = (t_final_paint - t0) / 1_000_000.0
            true_stall_ms = max(sync_call_ms, heartbeat.max_process_events_ms)
            stall_ms = true_stall_ms

            switch_ms_list.append(first_drain_ms)
            sync_activate_ms_list.append(sync_call_ms)
            first_paint_ms_list.append(first_paint_ms)
            data_ready_ms_list.append(data_ready_ms)
            final_paint_ms_list.append(final_paint_ms)
            hb_stall_ms_list.append(hb_stall)
            true_gui_stall_ms_list.append(true_stall_ms)
            if stall_ms > max_gui_stall_ms:
                max_gui_stall_ms = stall_ms
            if hb_stall > max_polling_hb_gap_ms:
                max_polling_hb_gap_ms = hb_stall

            for rec in perf_trace.get_records():
                for key, val in rec.get("counters", {}).items():
                    totals[key] = totals.get(key, 0) + int(val)

        # 資料變動情境（新增 1 列並觸發一次完整非同步重載）
        if review_sqlite:
            repository = host.watchlist_service.repository
            payload, revision = repository.load("default")
            assert revision == host.revision
        else:
            payload = json.loads(host.fixture_path.read_text(encoding="utf-8"))
        mutated_stocks = payload["items"] if review_json or review_sqlite else payload
        mutated_stocks.append({
            "stock_code": "9999",
            "stock_name": "異動壓測股",
            "source": "manual",
            "reason": "異動測試",
            "added_at": "2026-12-12T10:00:00",
            "notes": "",
            "tags": [],
        })
        if review_sqlite:
            host.revision = repository.save("default", payload, expected_revision=revision)
        else:
            host.fixture_path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
        host.product_shell.activate_route("overview")
        app.processEvents()
        loaded_ts.clear()
        heartbeat.start()
        t_mut0 = time.perf_counter_ns()
        host.product_shell.activate_route("lists")
        t_mut_act = time.perf_counter_ns()
        app.processEvents()
        _wait_watchlist_idle(app, host.watchlist_view)
        t_mut_done = loaded_ts[-1] if loaded_ts else time.perf_counter_ns()
        mut_hb_stall = heartbeat.stop()
        if host.watchlist_view.stocks_model.rowCount() != row_count + 1:
            raise RuntimeError("未套用異動後的清單，不能計入成功樣本")
        if review_sqlite and host.watchlist_view._review_snapshot.revision != host.revision:
            raise RuntimeError("SQLite 清單版本未同步")
        mutation_metrics = {
            "activate_ms": round((t_mut_act - t_mut0) / 1_000_000.0, 3),
            "data_ready_ms": round((t_mut_done - t_mut0) / 1_000_000.0, 3),
            "max_gui_stall_ms": round(max((t_mut_act - t_mut0) / 1_000_000.0, mut_hb_stall), 3),
        }

        # 快速連續切頁情境（背景工作尚未完成即離頁再回頁）
        t_rapid0 = time.perf_counter_ns()
        for _ in range(5):
            host.product_shell.activate_route("overview")
            host.product_shell.activate_route("lists")
        _wait_watchlist_idle(app, host.watchlist_view)
        rapid_switch_total_ms = round((time.perf_counter_ns() - t_rapid0) / 1_000_000.0, 3)

        # 切頁後實際輸入延遲探針（搜尋打字、表格捲動、單列選取、分區切換）
        search_typing_samples: list[float] = []
        for q in ("23", "233", ""):
            ts0 = time.perf_counter_ns()
            host.watchlist_view.candidate_search_input.setText(q)
            app.processEvents()
            search_typing_samples.append((time.perf_counter_ns() - ts0) / 1_000_000.0)

        scroll_samples: list[float] = []
        vbar = host.watchlist_view.stocks_table.verticalScrollBar()
        for frac in (0.5, 0.9, 0.0):
            ts0 = time.perf_counter_ns()
            vbar.setValue(int(vbar.maximum() * frac))
            host.watchlist_view.stocks_table.viewport().repaint()
            app.processEvents()
            scroll_samples.append((time.perf_counter_ns() - ts0) / 1_000_000.0)

        row_select_samples: list[float] = []
        for r_idx in (0, min(5, max(0, row_count - 1))):
            ts0 = time.perf_counter_ns()
            host.watchlist_view.stocks_table.selectRow(r_idx)
            app.processEvents()
            row_select_samples.append((time.perf_counter_ns() - ts0) / 1_000_000.0)

        section_switch_samples: list[float] = []
        for sec in ("candidates", "pure_self"):
            ts0 = time.perf_counter_ns()
            host.watchlist_product_layout.select_section(sec)
            app.processEvents()
            section_switch_samples.append((time.perf_counter_ns() - ts0) / 1_000_000.0)

        post_switch_input_latency_ms = {
            "search_typing_p95_ms": round(_percentile(search_typing_samples, 95.0), 3),
            "search_typing_max_ms": round(max(search_typing_samples), 3),
            "scroll_p95_ms": round(_percentile(scroll_samples, 95.0), 3),
            "scroll_max_ms": round(max(scroll_samples), 3),
            "row_select_p95_ms": round(_percentile(row_select_samples, 95.0), 3),
            "row_select_max_ms": round(max(row_select_samples), 3),
            "section_switch_p95_ms": round(_percentile(section_switch_samples, 95.0), 3),
            "section_switch_max_ms": round(max(section_switch_samples), 3),
        }

        # 關閉並等待所有背景執行緒自然排空
        host.watchlist_view.begin_shutdown()
        _wait_watchlist_idle(app, host.watchlist_view)
        host.close()
        host.deleteLater()
        app.processEvents()
        QCoreApplication.sendPostedEvents(host, QEvent.Type.DeferredDelete)
        app.processEvents()

    avg_counters = {k: round(v / max(iterations, 1), 3) for k, v in sorted(totals.items())}
    return {
        "row_count": row_count,
        "iterations": iterations,
        "warm_switch_median_ms": round(_percentile(switch_ms_list, 50.0), 3),
        "warm_switch_p95_ms": round(_percentile(switch_ms_list, 95.0), 3),
        "warm_switch_max_ms": round(max(switch_ms_list), 3),
        "sync_activate_p95_ms": round(_percentile(sync_activate_ms_list, 95.0), 3),
        "first_paint_median_ms": round(_percentile(first_paint_ms_list, 50.0), 3),
        "first_paint_p95_ms": round(_percentile(first_paint_ms_list, 95.0), 3),
        "data_ready_median_ms": round(_percentile(data_ready_ms_list, 50.0), 3),
        "data_ready_p95_ms": round(_percentile(data_ready_ms_list, 95.0), 3),
        "final_paint_p95_ms": round(_percentile(final_paint_ms_list, 95.0), 3),
        "heartbeat_stall_p95_ms": round(_percentile(hb_stall_ms_list, 95.0), 3),
        "true_gui_stall_p95_ms": round(_percentile(true_gui_stall_ms_list, 95.0), 3),
        "max_polling_heartbeat_gap_ms": round(max_polling_hb_gap_ms, 3),
        "max_gui_stall_ms": round(max_gui_stall_ms, 3),
        "post_switch_input_latency_ms": post_switch_input_latency_ms,
        "data_mutation": mutation_metrics,
        "rapid_5x_switch_settle_ms": rapid_switch_total_ms,
        "avg_counters": avg_counters,
        "total_counters": dict(sorted(totals.items())),
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="真實 WatchlistView 整合壓測腳本（200/1000/3000 列）")
    parser.add_argument("--label", default="p1_pilot1_baseline", help="量測標籤")
    backend = parser.add_mutually_exclusive_group()
    backend.add_argument("--review-json", action="store_true", help="使用正式 WatchlistService 讀取隔離 JSON 快照")
    backend.add_argument("--review-sqlite", action="store_true", help="使用正式 WatchlistService 讀取隔離 SQLite 快照")
    parser.add_argument("--scales", help="逗號分隔列數規模，SQLite v3 預設 200,1000,1300，其他 200,1000,3000")
    parser.add_argument("--iterations", type=int, default=15, help="每個規模的暖切次數")
    parser.add_argument("--platform", default="offscreen", help="QT_QPA_PLATFORM")
    parser.add_argument("--output", type=Path, default=None, help="輸出 JSON 路徑")
    args = parser.parse_args()

    os.environ["QT_QPA_PLATFORM"] = args.platform
    app = QApplication.instance() or QApplication([])
    perf_trace.enable_trace(clear=True)

    # v3 stores separate objects, references and revision events under a 4096-row cap.
    requested = args.scales or ("200,1000,1300" if args.review_sqlite else "200,1000,3000")
    scales = [int(x.strip()) for x in requested.split(",") if x.strip()]
    results = [_run_scale(app, scale, args.iterations, review_json=args.review_json,
                          review_sqlite=args.review_sqlite) for scale in scales]

    perf_trace.disable_trace()
    perf_trace.clear_records()

    report = {
        "label": args.label,
        "review_json": args.review_json,
        "review_sqlite": args.review_sqlite,
        "timestamp_utc": datetime.now(timezone.utc).isoformat(),
        "environment": {
            "python": sys.version.split()[0],
            "platform": platform.platform(),
            "qt_qpa_platform": os.environ.get("QT_QPA_PLATFORM", "default"),
            "watchlist_sync_fallback": os.environ.get("BALDR_WATCHLIST_SYNC_FALLBACK", "0"),
        },
        "engineering_targets_ms": {
            "warm_switch_p95_ms": 50.0,
            "max_gui_stall_ms": 32.0,
        },
        "scales": results,
    }
    if args.output is not None:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
