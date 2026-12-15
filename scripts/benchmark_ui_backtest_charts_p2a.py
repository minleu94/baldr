"""P2-A 真實 BacktestView + BacktestResultPanel 圖表生命週期與按需渲染基準腳本。

量測維度：
1. 首次進入圖表頁（含待繪 500 點合成權益／回撤／報酬／持有天數資料）：
   - 建立圖表數（charts_created_on_first_open）、實際繪製次數（plots_executed_on_first_open）
   - 首幀繪製（first_paint_ms）、最終繪製（final_paint_ms）、Max GUI Stall
2. 同資料版本暖切與重複更新（same_version_update）：
   - 是否跳過重複 plot 計算與重繪（redundant_plots_on_same_version）
3. 隱藏狀態更新（hidden_update）：
   - 停留在摘要頁或單一子圖時更新資料，隱藏圖表不應立刻繪製（hidden_plots_executed）
4. 子圖切換（equity -> drawdown -> return_hist -> holding_hist -> equity）與推薦回放雙圖首開。
5. 快速連續切換與實例數不膨脹檢查。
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
from types import SimpleNamespace
from typing import Any

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

if "--platform" not in sys.argv:
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pandas as pd
from PySide6.QtCore import QCoreApplication, QEvent, QObject, QTimer
from PySide6.QtWidgets import QApplication

from data_module.config import TWStockConfig
from ui_qt.views.backtest_view import BacktestView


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


class _PaintProbe(QObject):
    def __init__(self, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self.first_paint_ns: int | None = None

    def reset(self) -> None:
        self.first_paint_ns = None

    def eventFilter(self, watched: QObject, event: QEvent) -> bool:  # noqa: N802
        if self.first_paint_ns is None and event.type() == QEvent.Type.Paint:
            self.first_paint_ns = time.perf_counter_ns()
        return False


def _synthetic_chart_payloads(points: int = 500) -> dict[str, tuple[tuple[Any, ...], dict[str, Any]]]:
    dates = pd.date_range("2024-01-02", periods=points, freq="B")
    equity = pd.Series([1_000_000.0 + idx * 1200.0 + ((idx % 17) - 8) * 3500.0 for idx in range(points)], index=dates)
    peak = equity.cummax()
    drawdown = (equity - peak) / peak
    returns = [(idx % 21 - 9) * 0.008 for idx in range(min(points, 200))]
    holding_days = [5 + (idx % 35) for idx in range(min(points, 200))]
    return {
        "equity_chart": ((equity,), {}),
        "drawdown_chart": ((drawdown,), {}),
        "return_hist": ((returns,), {}),
        "holding_hist": ((holding_days,), {}),
    }


def _wrap_plot_counters(panel: Any, counter: dict[str, int]) -> None:
    for chart_dict in (panel._chart_widgets, panel._portfolio_chart_widgets):
        for name, widget in chart_dict.items():
            if getattr(widget, "_p2a_plot_wrapped", False):
                continue
            orig_plot = widget.plot

            def _wrapped(*args: Any, _orig=orig_plot, _name=name, **kwargs: Any) -> Any:
                counter[_name] = counter.get(_name, 0) + 1
                return _orig(*args, **kwargs)

            widget.plot = _wrapped
            widget._p2a_plot_wrapped = True


def _run_once(app: QApplication, points: int) -> dict[str, Any]:
    with tempfile.TemporaryDirectory(prefix="baldr_p2a_charts_", ignore_cleanup_errors=True) as tmp_dir:
        temp_root = Path(tmp_dir)
        config = TWStockConfig(data_root=temp_root / "data", output_root=temp_root / "output")
        view = BacktestView(
            backtest_service=SimpleNamespace(config=config),
            config=config,
            defer_initial_history_load=True,
        )
        view.resize(1280, 800)
        panel = view.result_panel
        paint_probe = _PaintProbe(view)
        panel.installEventFilter(paint_probe)
        view.show()
        app.processEvents()

        # 記錄建立前的初始狀態
        assert len(panel._chart_widgets) == 0

        payloads = _synthetic_chart_payloads(points)
        equity_series = payloads["equity_chart"][0][0]
        for name, (args, kwargs) in payloads.items():
            panel.queue_chart_plot(name, *args, **kwargs)
        panel.update_summary_equity_preview(equity_series)
        panel.update_monthly_heatmap(equity_series)

        # 1) 首次開啟圖表頁
        paint_probe.reset()
        t0 = time.perf_counter_ns()
        panel.focus_result_tab("charts")
        t_after_focus = time.perf_counter_ns()
        app.processEvents()
        t_first_drain = time.perf_counter_ns()
        panel.repaint()
        app.processEvents()
        t_final = time.perf_counter_ns()

        charts_created_first_open = len(panel._chart_widgets)
        first_open_ms = (t_first_drain - t0) / 1_000_000.0
        first_open_sync_ms = (t_after_focus - t0) / 1_000_000.0
        first_paint_ms = (
            (paint_probe.first_paint_ns - t0) / 1_000_000.0
            if paint_probe.first_paint_ns is not None
            else first_open_ms
        )
        final_paint_ms = (t_final - t0) / 1_000_000.0

        # 掛上 plot 計數器量測後續重繪次數
        plot_counts: dict[str, int] = {}
        _wrap_plot_counters(panel, plot_counts)

        # 2) 同資料版本重複更新（應 0 次重繪）
        t_same0 = time.perf_counter_ns()
        for name, (args, kwargs) in payloads.items():
            panel.queue_chart_plot(name, *args, **kwargs)
        app.processEvents()
        same_version_update_ms = (time.perf_counter_ns() - t_same0) / 1_000_000.0
        redundant_plots_same_version = sum(plot_counts.values())

        # 3) 切回摘要頁（隱藏全部圖表）並送入新版資料
        plot_counts.clear()
        panel.focus_result_tab("summary")
        app.processEvents()
        payloads_v2 = _synthetic_chart_payloads(points + 5)
        equity_v2 = payloads_v2["equity_chart"][0][0]
        t_hid0 = time.perf_counter_ns()
        for name, (args, kwargs) in payloads_v2.items():
            panel.queue_chart_plot(name, *args, **kwargs)
        panel.update_monthly_heatmap(equity_v2)
        app.processEvents()
        hidden_update_ms = (time.perf_counter_ns() - t_hid0) / 1_000_000.0
        hidden_plots_executed = sum(plot_counts.values())

        # 4) 切回圖表頁（應只繪製當前可見的 1 張圖，而非 4 張）
        plot_counts.clear()
        t_reenter0 = time.perf_counter_ns()
        panel.focus_result_tab("charts")
        app.processEvents()
        reenter_with_new_data_ms = (time.perf_counter_ns() - t_reenter0) / 1_000_000.0
        _wrap_plot_counters(panel, plot_counts)
        plots_on_reenter = sum(plot_counts.values())

        # 5) 暖切（無新資料來回 10 次）
        warm_times: list[float] = []
        plot_counts.clear()
        for _ in range(10):
            panel.focus_result_tab("summary")
            app.processEvents()
            tw0 = time.perf_counter_ns()
            panel.focus_result_tab("charts")
            app.processEvents()
            warm_times.append((time.perf_counter_ns() - tw0) / 1_000_000.0)
        warm_reentry_plots = sum(plot_counts.values())

        # 6) 推薦回放雙圖首次開啟
        panel.focus_result_tab("recommendation")
        app.processEvents()
        portfolio_charts_created_first_open = len(panel._portfolio_chart_widgets)

        # 清理
        view.begin_shutdown()
        view.close()
        view.deleteLater()
        app.processEvents()
        QCoreApplication.sendPostedEvents(view, QEvent.Type.DeferredDelete)
        app.processEvents()

    return {
        "charts_created_on_first_open": charts_created_first_open,
        "portfolio_charts_created_on_first_open": portfolio_charts_created_first_open,
        "first_open_ms": round(first_open_ms, 3),
        "first_open_sync_ms": round(first_open_sync_ms, 3),
        "first_paint_ms": round(first_paint_ms, 3),
        "final_paint_ms": round(final_paint_ms, 3),
        "same_version_update_ms": round(same_version_update_ms, 3),
        "redundant_plots_on_same_version": redundant_plots_same_version,
        "hidden_update_ms": round(hidden_update_ms, 3),
        "hidden_plots_executed": hidden_plots_executed,
        "reenter_with_new_data_ms": round(reenter_with_new_data_ms, 3),
        "plots_on_reenter": plots_on_reenter,
        "warm_reentry_p95_ms": round(_percentile(warm_times, 95.0), 3),
        "warm_reentry_plots": warm_reentry_plots,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="P2-A 回測圖表生命週期與按需渲染基準腳本")
    parser.add_argument("--label", default="p2a_baseline", help="量測標籤")
    parser.add_argument("--runs", type=int, default=5, help="重複次數")
    parser.add_argument("--points", type=int, default=500, help="合成權益曲線點數")
    parser.add_argument("--platform", default="offscreen", help="QT_QPA_PLATFORM")
    parser.add_argument("--output", type=Path, default=None, help="輸出 JSON 路徑")
    args = parser.parse_args()

    os.environ["QT_QPA_PLATFORM"] = args.platform
    app = QApplication.instance() or QApplication([])

    samples = [_run_once(app, args.points) for _ in range(args.runs)]

    def _med(key: str) -> float:
        return round(_percentile([float(s[key]) for s in samples], 50.0), 3)

    def _p95(key: str) -> float:
        return round(_percentile([float(s[key]) for s in samples], 95.0), 3)

    report = {
        "label": args.label,
        "timestamp_utc": datetime.now(timezone.utc).isoformat(),
        "environment": {
            "python": sys.version.split()[0],
            "platform": platform.platform(),
            "qt_qpa_platform": os.environ.get("QT_QPA_PLATFORM", "default"),
            "eager_charts_flag": os.environ.get("BALDR_BACKTEST_EAGER_CHARTS", "0"),
        },
        "runs": args.runs,
        "points": args.points,
        "summary": {
            "charts_created_on_first_open": samples[-1]["charts_created_on_first_open"],
            "portfolio_charts_created_on_first_open": samples[-1]["portfolio_charts_created_on_first_open"],
            "first_open_median_ms": _med("first_open_ms"),
            "first_open_p95_ms": _p95("first_open_ms"),
            "first_paint_p95_ms": _p95("first_paint_ms"),
            "final_paint_p95_ms": _p95("final_paint_ms"),
            "same_version_update_p95_ms": _p95("same_version_update_ms"),
            "redundant_plots_on_same_version": samples[-1]["redundant_plots_on_same_version"],
            "hidden_update_p95_ms": _p95("hidden_update_ms"),
            "hidden_plots_executed": samples[-1]["hidden_plots_executed"],
            "warm_reentry_p95_ms": _p95("warm_reentry_p95_ms"),
            "warm_reentry_plots": samples[-1]["warm_reentry_plots"],
        },
        "samples": samples,
    }
    if args.output is not None:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
