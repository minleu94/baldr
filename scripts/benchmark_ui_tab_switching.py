"""隔離資料下的 baldr UI Tab 切換效能量測腳本（P0-A 基線與各階段前後對照用）。

設計原則：
1. 全程使用 tempfile 隔離目錄與合成資料，絕不碰觸正式 DATA_ROOT 或正式 SQLite。
2. 沿用真實 ProductShell.activate_route、MainWindow._select_main_workspace、
   MainWindow._on_workspace_selected、WatchlistView + WatchlistProductLayout、
   RecommendationPortfolioRunRepository(temp SQLite) 與共用工作區切換鏈。
3. 輸出單調時鐘統計（Median / P95 / Max）、GUI 最長單段阻塞（max_gui_stall_ms）
   與關鍵重複觸發計數器，對照進階工程目標：
   - 暖切 P95 <= 50 ms
   - 已載入頁面續看 <= 30 ms
   - GUI 單段阻塞 <= 32 ms
"""

from __future__ import annotations

import argparse
from dataclasses import dataclass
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

# 預設允許以 --platform windows 或 offscreen 切換
if "--platform" not in sys.argv:
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QCoreApplication, QEvent, QTimer, Signal
from PySide6.QtWidgets import (
    QApplication,
    QComboBox,
    QMainWindow,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from app_module.recommendation_portfolio_run_repository import (
    RecommendationPortfolioRunRepository,
)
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


class _FakeWatchlistService:
    """隔離記憶體自選服務，模擬 N 筆候選資料與目錄讀取。"""

    def __init__(self, row_count: int) -> None:
        self._stocks = [
            {
                "stock_code": f"{1000 + idx:04d}",
                "stock_name": f"測試股{idx:03d}",
                "source": "manual" if idx % 3 == 0 else "recommendation",
                "reason": f"觀察理由 {idx}",
                "added_at": "2026-12-10T09:00:00",
                "tags": ["核心"] if idx % 2 == 0 else [],
            }
            for idx in range(row_count)
        ]

    def get_stocks(self, **_kwargs: Any) -> list[dict[str, Any]]:
        return [dict(item) for item in self._stocks]

    def get_stock_codes(self, **_kwargs: Any) -> list[str]:
        return [item["stock_code"] for item in self._stocks]

    def list_groups(self) -> list[dict[str, Any]]:
        return [{"watchlist_id": "default", "name": "預設自選"}]


class _FakeUniverseService:
    """隔離暫存 JSON 選股清單服務。"""

    def __init__(self, root: Path, file_count: int = 12) -> None:
        self._root = root
        self._root.mkdir(parents=True, exist_ok=True)
        self.last_list_errors: tuple[str, ...] = ()
        for idx in range(file_count):
            payload = {
                "watchlist_id": f"u_{idx:02d}",
                "name": f"隔離清單_{idx:02d}",
                "codes": [f"{2300 + j:04d}" for j in range(15)],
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


class _ProbeMarketTab(QWidget):
    """記錄 load_data_if_needed() 呼叫次數的隔離市場子頁。"""

    def __init__(self, tab_name: str, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.tab_name = tab_name
        self.load_calls = 0
        self.snapshot = None

    def load_data_if_needed(self) -> None:
        self.load_calls += 1
        perf_trace.count(f"market_tab_load:{self.tab_name}")


class _ProbePortfolioView(QWidget):
    """重現 PortfolioView 共用區段（positions / paper）生命週期的隔離工作區。"""

    v2SectionChanged = Signal(str)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._current_v2_section = "positions"
        self._visible_secondary_tab: str | None = None
        self._v2_section_transition = False
        self.section_tab_map = {"positions": "transactions", "paper": "paper"}
        self.refresh_calls = 0
        self.sync_secondary_calls: list[str] = []
        self.cancelled_old_section = 0

    def _current_secondary_tab(self) -> str:
        return self.section_tab_map[self._current_v2_section]

    def showEvent(self, event: QEvent) -> None:  # noqa: N802 - Qt override
        super().showEvent(event)
        if getattr(self, "_defer_show_sync_until_refresh", False):
            self._defer_show_sync_until_refresh = False
            return
        self._sync_secondary_tab()

    def _sync_secondary_tab(self) -> None:
        if self._v2_section_transition:
            return
        tab = self._current_secondary_tab()
        if tab == self._visible_secondary_tab:
            return
        if self._visible_secondary_tab is not None:
            self.cancelled_old_section += 1
            perf_trace.count("portfolio_cancelled_old_secondary")
        self._visible_secondary_tab = tab
        self.sync_secondary_calls.append(tab)
        perf_trace.count("portfolio_sync_secondary_tab")
        perf_trace.count(f"portfolio_secondary_tab:{tab}")

    def refresh_all(self) -> None:
        self._defer_show_sync_until_refresh = False
        self.refresh_calls += 1
        self._visible_secondary_tab = None
        self._sync_secondary_tab()

    def select_v2_section(self, section: str, *, defer_sync: bool = False) -> bool:
        if section not in self.section_tab_map:
            return False
        self._v2_section_transition = True
        try:
            self._current_v2_section = section
            self.v2SectionChanged.emit(section)
            return True
        finally:
            self._v2_section_transition = False
            if not defer_sync:
                self._sync_secondary_tab()


class _ProbeBacktestView(QWidget):
    """重現 BacktestView.showEvent 同步查詢 SQLite 推薦回放歷史的隔離工作區。"""

    def __init__(self, repo: RecommendationPortfolioRunRepository, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.portfolio_run_repository = repo
        self._defer_initial_history_load = True
        self._portfolio_history_loaded = False
        self.portfolio_history_combo = QComboBox(self)
        layout = QVBoxLayout(self)
        layout.addWidget(self.portfolio_history_combo)

    def showEvent(self, event: QEvent) -> None:  # noqa: N802 - Qt override
        super().showEvent(event)
        if self._defer_initial_history_load and not self._portfolio_history_loaded:
            self._portfolio_history_loaded = True
            self._refresh_portfolio_history_combo()

    def _refresh_portfolio_history_combo(self) -> None:
        self.portfolio_history_combo.blockSignals(True)
        try:
            self.portfolio_history_combo.clear()
            self.portfolio_history_combo.addItem("-- 選擇歷史推薦回測 --", None)
            perf_trace.count("backtest_sync_history_sql")
            runs = self.portfolio_run_repository.list_runs()
            for run in runs:
                self.portfolio_history_combo.addItem(
                    f"{run['run_name']} ({run['total_return'] * 100:+.1f}%)",
                    run["run_id"],
                )
        finally:
            self.portfolio_history_combo.blockSignals(False)


def _seed_temp_portfolio_runs_db(temp_root: Path, run_count: int) -> RecommendationPortfolioRunRepository:
    isolated_config = SimpleNamespace(resolve_output_path=lambda sub: temp_root / sub)
    repo = RecommendationPortfolioRunRepository(isolated_config)
    conn = sqlite3.connect(str(repo.db_path))
    try:
        cur = conn.cursor()
        rows = [
            (
                f"run_{idx:04d}",
                f"合成回放_{idx:04d}",
                "advanced",
                "2025-01-01",
                "2026-06-30",
                0.12 + (idx % 20) * 0.01,
                -0.08,
                1.2,
                1.5,
                24,
                None,
                f"2026-12-{(idx % 28) + 1:02d}T10:00:00",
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
    return repo


class _BenchmarkHost(QMainWindow):
    """組合真實 ProductShell 與 MainWindow 路由方法的隔離宿主。"""

    _prepare_shared_workspace_section = MainWindow._prepare_shared_workspace_section
    _select_main_workspace = MainWindow._select_main_workspace
    _on_workspace_selected = MainWindow._on_workspace_selected

    def __init__(
        self,
        *,
        watchlist_rows: int,
        backtest_runs: int,
        temp_root: Path,
    ) -> None:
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
        self.market_tabs = QTabWidget(self.workspace_stack)
        self.decision_desk_view = _ProbeMarketTab("decision_desk", self.market_tabs)
        self.strength_board_view = _ProbeMarketTab("strength_board", self.market_tabs)
        self.industry_theme_map_view = _ProbeMarketTab("themes", self.market_tabs)
        self.market_tabs.addTab(self.decision_desk_view, "市場總覽")
        self.market_tabs.addTab(self.strength_board_view, "強弱排行")
        self.market_tabs.addTab(self.industry_theme_map_view, "產業與題材")

        def _on_market_tab_changed(index: int) -> None:
            widget = self.market_tabs.widget(index)
            if isinstance(widget, _ProbeMarketTab):
                widget.load_data_if_needed()

        self.market_tabs.currentChanged.connect(_on_market_tab_changed)
        self._on_market_tab_changed = _on_market_tab_changed

        # 真實 WatchlistView + WatchlistProductLayout（使用隔離服務）
        self.watchlist_service = _FakeWatchlistService(watchlist_rows)
        self.universe_service = _FakeUniverseService(temp_root / "universes")
        self.watchlist_view = WatchlistView(
            watchlist_service=self.watchlist_service,
            config=None,
            parent=self.workspace_stack,
        )
        self.watchlist_view.universe_service = self.universe_service
        self.watchlist_product_layout = WatchlistProductLayout(self.watchlist_view)
        self.watchlist_product_layout.install()

        # 隔離 PortfolioView 與 BacktestView
        self.portfolio_view = _ProbePortfolioView(self.workspace_stack)
        repo = _seed_temp_portfolio_runs_db(temp_root, backtest_runs)
        self.backtest_view = _ProbeBacktestView(repo, self.workspace_stack)

        # 隔離個股查詢與已載入個股研究頁（用於量測「已載入頁面續看」）
        self.stock_lookup_landing = SimpleNamespace(
            preferred_default_stock_code=lambda: "2330",
        )
        fake_report_view = SimpleNamespace(
            _loaded_report=object(),
            _active_worker=None,
            context=SimpleNamespace(source_kind="explicit_latest_stock_research"),
        )
        self.stock_research_workspace = SimpleNamespace(
            report_view=fake_report_view,
            _product_content_report=fake_report_view,
            _is_price_research_active=lambda: False,
            general_lookup_blocked=lambda: False,
            is_busy=lambda: False,
        )
        self.stock_lookup_widget = QWidget(self.workspace_stack)
        self.stock_research_widget = QWidget(self.workspace_stack)
        self._open_stock_research_context = lambda *_a, **_kw: None

        self.workspace_widgets: dict[str, QWidget] = {
            "workbench": self.workbench_view,
            "market_explore": self.market_tabs,
            "watchlist": self.watchlist_view,
            "portfolio": self.portfolio_view,
            "backtest": self.backtest_view,
            "stock_lookup": self.stock_lookup_widget,
            "stock_research": self.stock_research_widget,
        }
        for widget in self.workspace_widgets.values():
            self.workspace_stack.addWidget(widget)

        self.product_shell = ProductShell(self, stock_directory=temp_root / "missing_dir.json")
        root_layout.addWidget(self.product_shell)
        root_layout.addWidget(self.workspace_stack, 1)


@dataclass
class _ScenarioSummary:
    scenario: str
    iterations: int
    median_ms: float
    p95_ms: float
    max_ms: float
    max_gui_stall_ms: float
    avg_counters: dict[str, float]
    total_counters: dict[str, int]


def _measure_scenario(
    app: QApplication,
    name: str,
    iterations: int,
    step_fn,
    *,
    setup_each=None,
) -> _ScenarioSummary:
    durations: list[float] = []
    max_stall = 0.0
    totals: dict[str, int] = {}

    for _ in range(iterations):
        if callable(setup_each):
            setup_each()
            app.processEvents()
        perf_trace.clear_records()

        # 記錄單次切換包含首繪排空之總耗時與 GUI 阻塞上界
        t0 = time.perf_counter_ns()
        step_fn()
        t_after_call = time.perf_counter_ns()
        app.processEvents()
        t_after_paint = time.perf_counter_ns()

        total_ms = (t_after_paint - t0) / 1_000_000.0
        call_stall_ms = (t_after_call - t0) / 1_000_000.0
        durations.append(total_ms)
        if call_stall_ms > max_stall:
            max_stall = call_stall_ms

        for rec in perf_trace.get_records():
            for key, val in rec.get("counters", {}).items():
                totals[key] = totals.get(key, 0) + int(val)

    avg_counters = {k: round(v / max(iterations, 1), 3) for k, v in sorted(totals.items())}
    return _ScenarioSummary(
        scenario=name,
        iterations=iterations,
        median_ms=round(_percentile(durations, 50.0), 3),
        p95_ms=round(_percentile(durations, 95.0), 3),
        max_ms=round(max(durations) if durations else 0.0, 3),
        max_gui_stall_ms=round(max_stall, 3),
        avg_counters=avg_counters,
        total_counters=dict(sorted(totals.items())),
    )


def run_benchmark(
    *,
    watchlist_rows: int = 200,
    backtest_runs: int = 300,
    warm_iterations: int = 30,
    label: str = "baseline",
    output_path: Path | None = None,
) -> dict[str, Any]:
    app = QApplication.instance() or QApplication([])
    perf_trace.enable_trace(clear=True)
    summaries: list[_ScenarioSummary] = []

    with tempfile.TemporaryDirectory(prefix="baldr_ui_bench_") as tmp_dir:
        temp_root = Path(tmp_dir)
        host = _BenchmarkHost(
            watchlist_rows=watchlist_rows,
            backtest_runs=backtest_runs,
            temp_root=temp_root,
        )
        host.show()
        app.processEvents()

        # 1. 共用工作區：market（停在強弱排行）→ themes
        def _setup_market_strength() -> None:
            host.product_shell.activate_route("overview")
            host.market_tabs.setCurrentWidget(host.strength_board_view)

        summaries.append(
            _measure_scenario(
                app,
                "shared_market_strength_to_themes",
                warm_iterations,
                lambda: host.product_shell.activate_route("themes"),
                setup_each=_setup_market_strength,
            )
        )

        # 2. 共用工作區：positions（停在交易歷史）→ paper
        def _setup_positions() -> None:
            host.product_shell.activate_route("overview")
            host.portfolio_view._current_v2_section = "positions"
            host.portfolio_view._visible_secondary_tab = None

        summaries.append(
            _measure_scenario(
                app,
                "shared_positions_to_paper",
                warm_iterations,
                lambda: host.product_shell.activate_route("paper"),
                setup_each=_setup_positions,
            )
        )

        # 3. 自選頁：overview → lists（暖切 30 次）
        summaries.append(
            _measure_scenario(
                app,
                f"watchlist_overview_to_lists_{watchlist_rows}rows",
                warm_iterations,
                lambda: host.product_shell.activate_route("lists"),
                setup_each=lambda: host.product_shell.activate_route("overview"),
            )
        )

        # 4. 回測頁首次進入（冷啟 SQLite 查詢，重複 5 次重置旗標模擬首次 showEvent）
        def _setup_backtest_cold() -> None:
            host.product_shell.activate_route("overview")
            host.backtest_view._portfolio_history_loaded = False

        summaries.append(
            _measure_scenario(
                app,
                f"backtest_first_show_{backtest_runs}runs",
                5,
                lambda: host.product_shell.activate_route("backtests"),
                setup_each=_setup_backtest_cold,
            )
        )

        # 5. 已載入個股研究頁續看（子導覽點擊 lookup）
        summaries.append(
            _measure_scenario(
                app,
                "lookup_resume_loaded_report",
                warm_iterations,
                lambda: host.product_shell._on_subnav_route_selected("lookup"),
                setup_each=lambda: host.product_shell.activate_route("overview"),
            )
        )

        host.close()
        host.deleteLater()
        app.processEvents()
        QCoreApplication.sendPostedEvents(host, QEvent.Type.DeferredDelete)
        app.processEvents()

    perf_trace.disable_trace()
    perf_trace.clear_records()

    report = {
        "label": label,
        "timestamp_utc": datetime.now(timezone.utc).isoformat(),
        "environment": {
            "python": sys.version.split()[0],
            "platform": platform.platform(),
            "qt_qpa_platform": os.environ.get("QT_QPA_PLATFORM", "default"),
            "legacy_dispatch_flag": os.environ.get("BALDR_SHELL_LEGACY_DISPATCH", "0"),
        },
        "fixture": {
            "watchlist_rows": watchlist_rows,
            "backtest_runs": backtest_runs,
            "warm_iterations": warm_iterations,
        },
        "engineering_targets_ms": {
            "warm_switch_p95_ms": 50.0,
            "loaded_resume_p95_ms": 30.0,
            "max_gui_stall_ms": 32.0,
        },
        "scenarios": [
            {
                "scenario": s.scenario,
                "iterations": s.iterations,
                "median_ms": s.median_ms,
                "p95_ms": s.p95_ms,
                "max_ms": s.max_ms,
                "max_gui_stall_ms": s.max_gui_stall_ms,
                "avg_counters": s.avg_counters,
                "total_counters": s.total_counters,
            }
            for s in summaries
        ],
    }

    if output_path is not None:
        output_path.parent.mkdir(parents=True, exist_ok=True)
        output_path.write_text(
            json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8"
        )
    return report


def main() -> int:
    parser = argparse.ArgumentParser(description="baldr UI Tab 切換效能量測腳本（隔離資料）")
    parser.add_argument("--label", default="p0a_baseline", help="量測批次標籤")
    parser.add_argument("--watchlist-rows", type=int, default=200, help="合成自選列數")
    parser.add_argument("--backtest-runs", type=int, default=300, help="合成回測歷史筆數")
    parser.add_argument("--iterations", type=int, default=30, help="暖切重複次數")
    parser.add_argument("--platform", default="offscreen", help="QT_QPA_PLATFORM（offscreen 或 windows）")
    parser.add_argument("--output", type=Path, default=None, help="輸出 JSON 路徑")
    args = parser.parse_args()

    os.environ["QT_QPA_PLATFORM"] = args.platform
    report = run_benchmark(
        watchlist_rows=args.watchlist_rows,
        backtest_runs=args.backtest_runs,
        warm_iterations=args.iterations,
        label=args.label,
        output_path=args.output,
    )
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
