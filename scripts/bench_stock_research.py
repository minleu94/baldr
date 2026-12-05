"""Benchmark script for Stock Research (2330) performance before & after optimization."""
from __future__ import annotations

import os
from pathlib import Path
import shutil
import sqlite3
import sys
import tempfile
import time

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

REAL_DATA_ROOT = Path(r"F:\Min\Python\Project\FA_Data")
REAL_DB_PATH = REAL_DATA_ROOT / "sqlite" / "twstock.db"

TARGET_TABLES: tuple[tuple[str, tuple[str, ...]], ...] = (
    ("daily_prices", ("證券代號", "stock_code", "Code")),
    ("technical_indicators", ("證券代號", "stock_code", "Code")),
    ("fundamental_monthly_revenues", ("stock_code", "證券代號")),
    ("fundamental_statement_items", ("stock_code", "證券代號")),
    ("fundamental_valuation_metrics", ("stock_code", "證券代號")),
    ("institutional_flows", ("stock_code", "證券代號")),
    ("credit_transactions", ("stock_code", "證券代號")),
    ("tdcc_shareholding", ("stock_code", "證券代號")),
    ("company_master", ("stock_code", "證券代號")),
)


def _prepare_isolated_2330_root(temp_dir: Path) -> Path:
    sqlite_dir = temp_dir / "sqlite"
    sqlite_dir.mkdir(parents=True, exist_ok=True)
    dst_db = sqlite_dir / "twstock.db"
    companies_src = REAL_DATA_ROOT / "meta_data" / "companies.csv"
    if companies_src.exists():
        meta_dir = temp_dir / "meta_data"
        meta_dir.mkdir(parents=True, exist_ok=True)
        shutil.copy2(companies_src, meta_dir / "companies.csv")

    src = sqlite3.connect(f"file:{REAL_DB_PATH.as_posix()}?mode=ro", uri=True)
    dst = sqlite3.connect(str(dst_db))
    try:
        existing_tables = {
            row[0]: row[1]
            for row in src.execute(
                "SELECT name, sql FROM sqlite_master WHERE type='table' AND sql IS NOT NULL"
            ).fetchall()
        }
        for table, code_cols in TARGET_TABLES:
            ddl = existing_tables.get(table)
            if not ddl:
                continue
            dst.execute(ddl)
            cols = [r[1] for r in src.execute(f'PRAGMA table_info("{table}")').fetchall()]
            code_col = next((c for c in code_cols if c in cols), None)
            if code_col:
                rows = src.execute(f'SELECT * FROM "{table}" WHERE "{code_col}" = ?', ("2330",)).fetchall()
            else:
                rows = src.execute(f'SELECT * FROM "{table}"').fetchall()
            if rows:
                placeholders = ", ".join("?" for _ in cols)
                dst.executemany(f'INSERT INTO "{table}" VALUES ({placeholders})', rows)
        dst.commit()
    finally:
        src.close()
        dst.close()
    return temp_dir


def main() -> int:
    from PySide6.QtCore import QPointF, Qt
    from PySide6.QtGui import QMouseEvent
    from PySide6.QtWidgets import QApplication
    from app_module.stock_research_report_service import StockResearchReportReadService
    from data_module.config import TWStockConfig
    from ui_qt.views.stock_research_report_view import StockResearchReportView

    with tempfile.TemporaryDirectory(prefix="baldr_bench_") as tmp:
        data_root = _prepare_isolated_2330_root(Path(tmp))
        os.environ["DATA_ROOT"] = str(data_root)
        cfg = TWStockConfig(data_root=data_root)
        service = StockResearchReportReadService(config=cfg)

        # 1. Benchmark service.read_report("2330") (initial 6M+60 UI load path)
        t0 = time.perf_counter()
        report = service.read_report(
            "2330",
            include_saved_source_options=False,
            price_limit=190,
            include_current_ownership=False,
        )
        t_read_ms = (time.perf_counter() - t0) * 1000.0
        print(
            f"[BENCH 1] service.read_report('2330'): {t_read_ms:.2f} ms "
            f"(price_points={len(report.price_points)})"
        )

        app = QApplication.instance() or QApplication(sys.argv)
        view = StockResearchReportView(service=service)
        view.resize(1600, 960)
        view.show()
        app.processEvents()

        # 2. Benchmark initial render (Chapter 1 summary)
        t1 = time.perf_counter()
        view._render_report(report)
        app.processEvents()
        t_render_ch1_ms = (time.perf_counter() - t1) * 1000.0
        print(f"[BENCH 2] initial_render_ch1: {t_render_ch1_ms:.2f} ms")

        # 3. Benchmark switching to Chapter 3 (Fundamental) & Chapter 4 (Chips)
        t2 = time.perf_counter()
        view.tabs.setCurrentIndex(2)
        app.processEvents()
        t_ch3_ms = (time.perf_counter() - t2) * 1000.0

        t3 = time.perf_counter()
        view.tabs.setCurrentIndex(3)
        app.processEvents()
        t_ch4_ms = (time.perf_counter() - t3) * 1000.0
        print(f"[BENCH 3] switch_ch3={t_ch3_ms:.2f} ms | switch_ch4={t_ch4_ms:.2f} ms")

        # 4. Benchmark 50 mouse move + repaint events on price chart & flows chart
        view.tabs.setCurrentIndex(1)
        app.processEvents()
        price_chart = view._chart_widget
        assert price_chart is not None
        price_chart.resize(1200, 520)
        price_chart.repaint()

        t_moves_price: list[float] = []
        w_p = max(100, price_chart.width())
        h_p = max(100, price_chart.height())
        for i in range(50):
            x = 80.0 + (w_p - 160.0) * (i / 49.0)
            y = h_p * 0.4
            ev = QMouseEvent(
                QMouseEvent.Type.MouseMove,
                QPointF(x, y),
                QPointF(x, y),
                Qt.MouseButton.NoButton,
                Qt.MouseButton.NoButton,
                Qt.KeyboardModifier.NoModifier,
            )
            ts = time.perf_counter()
            price_chart.mouseMoveEvent(ev)
            price_chart.repaint()
            t_moves_price.append((time.perf_counter() - ts) * 1000.0)
        avg_price_ms = sum(t_moves_price) / len(t_moves_price)

        view.tabs.setCurrentIndex(3)
        app.processEvents()
        from ui_qt.widgets.stock_research_deep_visuals import SynchronizedFlowsChartWidget
        flows_charts = view.findChildren(SynchronizedFlowsChartWidget)
        avg_flows_ms = 0.0
        if flows_charts:
            fc = flows_charts[0]
            fc.resize(1200, 520)
            fc.repaint()
            t_moves_flows: list[float] = []
            w_f = max(100, fc.width())
            h_f = max(100, fc.height())
            for i in range(50):
                x = 80.0 + (w_f - 160.0) * (i / 49.0)
                y = h_f * 0.4
                ev = QMouseEvent(
                    QMouseEvent.Type.MouseMove,
                    QPointF(x, y),
                    QPointF(x, y),
                    Qt.MouseButton.NoButton,
                    Qt.MouseButton.NoButton,
                    Qt.KeyboardModifier.NoModifier,
                )
                ts = time.perf_counter()
                fc.mouseMoveEvent(ev)
                fc.repaint()
                t_moves_flows.append((time.perf_counter() - ts) * 1000.0)
            avg_flows_ms = sum(t_moves_flows) / len(t_moves_flows)

        print(
            f"[BENCH 4] mouseMove+paintEvent avg (50x): "
            f"price_chart={avg_price_ms:.2f} ms | flows_chart={avg_flows_ms:.2f} ms"
        )
        view.close()
        app.processEvents()
    return 0


if __name__ == "__main__":
    rc = main()
    sys.stdout.flush()
    sys.stderr.flush()
    os._exit(rc)
