"""真實 BacktestView + 隔離 SQLite 整合效能量測腳本（P1 Pilot 2 前後對照）。

設計原則：
1. 使用真實 BacktestView、ProductShell、MainWindow 路由與隔離暫存 SQLite
   （RecommendationPortfolioRunRepository），絕不碰觸正式 DATA_ROOT。
2. 測試 300 / 1,000 / 3,000 / 10,000 筆推薦回放歷史紀錄。
3. 明確區分：
   - first_paint_ms（首幀 Paint）
   - data_ready_ms（背景查詢完成並套用至 ComboBox）
   - final_paint_ms（資料套用後最終繪製完成）
   - max_gui_stall_ms（16 ms QTimer 心跳 + 同步阻塞峰值，捕捉二次 ComboBox 建置卡頓）
4. Worker 等待逾時明確拋錯失敗（不靜默通過）。
"""

from __future__ import annotations

import argparse
from datetime import datetime, timezone
import json
import math
import os
from pathlib import Path
import platform
import sqlite3
import sys
import tempfile
import time
from types import SimpleNamespace
from typing import Any

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

if "--platform" not in sys.argv:
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QCoreApplication, QEvent, QObject, QTimer, Qt
from PySide6.QtWidgets import QApplication, QMainWindow, QVBoxLayout, QWidget

from app_module.recommendation_portfolio_run_repository import (
    RecommendationPortfolioRunRepository,
)
from data_module.config import TWStockConfig
from ui_qt import perf_trace
from ui_qt.main import MainWindow
from ui_qt.main_window_coordinator import PRIMARY_NAVIGATION
from ui_qt.v2_shell import ProductShell
from ui_qt.views.backtest_view import BacktestView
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


def _seed_isolated_runs(repo: RecommendationPortfolioRunRepository, run_count: int) -> None:
    conn = sqlite3.connect(str(repo.db_path))
    try:
        cur = conn.cursor()
        rows = [
            (
                f"run_{idx:05d}",
                f"隔離回放_{idx:05d}",
                "advanced",
                "2025-01-01",
                "2026-06-30",
                0.05 + (idx % 30) * 0.01,
                -0.08,
                1.2,
                1.5,
                20,
                "v1" if idx % 10 == 0 else None,
                f"2026-12-{(idx % 28) + 1:02d}T{(idx % 24):02d}:{(idx % 60):02d}:00",
                "",
                "",
            )
            for idx in range(run_count)
        ]
        cur.executemany(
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


class _PaintProbe(QObject):
    def __init__(self, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self.first_paint_ns: int | None = None
        self.last_paint_ns: int | None = None

    def reset(self) -> None:
        self.first_paint_ns = None
        self.last_paint_ns = None

    def eventFilter(self, watched: QObject, event: QEvent) -> bool:  # noqa: N802
        if event.type() == QEvent.Type.Paint:
            now = time.perf_counter_ns()
            if self.first_paint_ns is None:
                self.first_paint_ns = now
            self.last_paint_ns = now
        return False


class _GuiHeartbeat:
    def __init__(self) -> None:
        self._timer = QTimer()
        self._timer.setTimerType(Qt.TimerType.PreciseTimer)
        self._timer.setInterval(16)
        self._last_ns: int | None = None
        self.max_gap_ms: float = 0.0
        self._timer.timeout.connect(self._on_tick)

    def start(self) -> None:
        self.max_gap_ms = 0.0
        self._last_ns = time.perf_counter_ns()
        self._timer.start()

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


class _BacktestIntegrationHost(QMainWindow):
    _prepare_shared_workspace_section = MainWindow._prepare_shared_workspace_section
    _select_main_workspace = MainWindow._select_main_workspace
    _on_workspace_selected = MainWindow._on_workspace_selected

    def __init__(self, run_count: int, temp_root: Path) -> None:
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

        isolated_config = TWStockConfig(
            data_root=temp_root / "data",
            output_root=temp_root / "output",
        )
        fake_backtest_service = SimpleNamespace(config=isolated_config)
        self.backtest_view = BacktestView(
            backtest_service=fake_backtest_service,
            config=isolated_config,
            parent=self.workspace_stack,
            defer_initial_history_load=True,
        )
        assert self.backtest_view.portfolio_run_repository is not None
        _seed_isolated_runs(self.backtest_view.portfolio_run_repository, run_count)

        self.workspace_widgets = {
            "workbench": self.workbench_view,
            "backtest": self.backtest_view,
        }
        for widget in self.workspace_widgets.values():
            self.workspace_stack.addWidget(widget)

        self.product_shell = ProductShell(self, stock_directory=temp_root / "missing_dir.json")
        root_layout.addWidget(self.product_shell)
        root_layout.addWidget(self.workspace_stack, 1)


def _wait_backtest_history_idle(
    app: QApplication,
    view: BacktestView,
    *,
    timeout_sec: float = 10.0,
) -> None:
    """等待背景歷史 worker 完成；逾時明確拋出 TimeoutError 判定失敗。"""
    deadline = time.perf_counter() + timeout_sec
    while time.perf_counter() < deadline:
        app.processEvents()
        worker = getattr(view, "_portfolio_history_worker", None)
        if worker is None or not worker.isRunning():
            app.processEvents()
            return
        time.sleep(0.005)
    raise TimeoutError(f"BacktestView 歷史載入背景工作超過 {timeout_sec} 秒未完成")


def _run_scale(app: QApplication, run_count: int, iterations: int, *, force_reload: bool = False) -> dict[str, Any]:
    with tempfile.TemporaryDirectory(
        prefix=f"baldr_bt_int_{run_count}_", ignore_cleanup_errors=True
    ) as tmp_dir:
        temp_root = Path(tmp_dir)
        host = _BacktestIntegrationHost(run_count, temp_root)
        paint_probe = _PaintProbe(host)
        host.backtest_view.installEventFilter(paint_probe)
        host.show()
        app.processEvents()

        # 暖機一次建置基本版面
        host.product_shell.activate_route("backtests")
        _wait_backtest_history_idle(app, host.backtest_view)
        host.product_shell.activate_route("overview")
        app.processEvents()

        first_paint_ms_list: list[float] = []
        data_ready_ms_list: list[float] = []
        final_paint_ms_list: list[float] = []
        switch_ms_list: list[float] = []
        max_gui_stall_ms = 0.0
        totals: dict[str, int] = {}
        combo_items_after = 0

        heartbeat = _GuiHeartbeat()

        for _ in range(iterations):
            host.product_shell.activate_route("overview")
            app.processEvents()
            if force_reload:
                host.backtest_view._portfolio_history_loaded = False
            elif not host.backtest_view._portfolio_history_loaded:
                raise RuntimeError("歷史紀錄未載入，不能列入暖切樣本")
            perf_trace.clear_records()
            paint_probe.reset()

            heartbeat.start()
            t0 = time.perf_counter_ns()
            host.product_shell.activate_route("backtests")
            t_after_activate = time.perf_counter_ns()
            app.processEvents()
            t_after_first_drain = time.perf_counter_ns()

            _wait_backtest_history_idle(app, host.backtest_view)
            t_data_ready = time.perf_counter_ns()
            host.backtest_view.repaint()
            app.processEvents()
            t_final = time.perf_counter_ns()
            hb_stall = heartbeat.stop()

            sync_call_ms = (t_after_activate - t0) / 1_000_000.0
            first_drain_ms = (t_after_first_drain - t0) / 1_000_000.0
            first_paint_ms = (
                (paint_probe.first_paint_ns - t0) / 1_000_000.0
                if paint_probe.first_paint_ns is not None
                else first_drain_ms
            )
            data_ready_ms = (t_data_ready - t0) / 1_000_000.0
            final_paint_ms = (t_final - t0) / 1_000_000.0
            stall_ms = max(sync_call_ms, hb_stall)

            switch_ms_list.append(first_drain_ms)
            first_paint_ms_list.append(first_paint_ms)
            data_ready_ms_list.append(data_ready_ms)
            final_paint_ms_list.append(final_paint_ms)
            if stall_ms > max_gui_stall_ms:
                max_gui_stall_ms = stall_ms
            combo_items_after = host.backtest_view.portfolio_history_combo.count()

            for rec in perf_trace.get_records():
                for key, val in rec.get("counters", {}).items():
                    totals[key] = totals.get(key, 0) + int(val)

        host.backtest_view.begin_shutdown()
        _wait_backtest_history_idle(app, host.backtest_view)
        host.close()
        host.deleteLater()
        app.processEvents()
        QCoreApplication.sendPostedEvents(host, QEvent.Type.DeferredDelete)
        app.processEvents()

    avg_counters = {k: round(v / max(iterations, 1), 3) for k, v in sorted(totals.items())}
    metric = "forced_reload" if force_reload else "warm_switch"
    return {
        "scenario": metric,
        "run_count": run_count,
        "iterations": iterations,
        "combo_items_populated": combo_items_after,
        f"{metric}_median_ms": round(_percentile(switch_ms_list, 50.0), 3),
        f"{metric}_p95_ms": round(_percentile(switch_ms_list, 95.0), 3),
        "first_paint_median_ms": round(_percentile(first_paint_ms_list, 50.0), 3),
        "first_paint_p95_ms": round(_percentile(first_paint_ms_list, 95.0), 3),
        "data_ready_median_ms": round(_percentile(data_ready_ms_list, 50.0), 3),
        "data_ready_p95_ms": round(_percentile(data_ready_ms_list, 95.0), 3),
        "final_paint_p95_ms": round(_percentile(final_paint_ms_list, 95.0), 3),
        "max_gui_stall_ms": round(max_gui_stall_ms, 3),
        "avg_counters": avg_counters,
        "total_counters": dict(sorted(totals.items())),
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="真實 BacktestView 整合壓測腳本（300/1000/3000/10000 筆）")
    parser.add_argument("--label", default="p1_pilot2_baseline", help="量測標籤")
    parser.add_argument("--scales", default="300,1000,3000,10000", help="逗號分隔歷史筆數規模")
    parser.add_argument("--iterations", type=int, default=10, help="每個規模重複次數")
    parser.add_argument("--platform", default="offscreen", help="QT_QPA_PLATFORM")
    parser.add_argument("--output", type=Path, default=None, help="輸出 JSON 路徑")
    args = parser.parse_args()

    os.environ["QT_QPA_PLATFORM"] = args.platform
    app = QApplication.instance() or QApplication([])
    perf_trace.enable_trace(clear=True)

    scales = [int(x.strip()) for x in args.scales.split(",") if x.strip()]
    results = [_run_scale(app, scale, args.iterations) for scale in scales]
    forced = [_run_scale(app, scale, args.iterations, force_reload=True) for scale in scales]

    perf_trace.disable_trace()
    perf_trace.clear_records()

    report = {
        "label": args.label,
        "timestamp_utc": datetime.now(timezone.utc).isoformat(),
        "environment": {
            "python": sys.version.split()[0],
            "platform": platform.platform(),
            "qt_qpa_platform": os.environ.get("QT_QPA_PLATFORM", "default"),
            "backtest_sync_history_fallback": os.environ.get("BALDR_BACKTEST_SYNC_HISTORY", "0"),
        },
        "engineering_targets_ms": {
            "warm_switch_p95_ms": 50.0,
            "max_gui_stall_ms": 32.0,
        },
        "scales": results,
        "forced_reload_scales": forced,
    }
    if args.output is not None:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
