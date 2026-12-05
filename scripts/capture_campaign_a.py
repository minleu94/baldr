"""戰役 A 獨立截圖驗證腳本（唯讀切片 2330 多年真實資料，離屏 1920x1080 產出 7 張圖）。"""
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
OUT_DIR = REPO_ROOT / "docs" / "ui_audit" / "screenshots_campaign_a"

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


def _prepare_isolated_2330_root(temp_dir: Path) -> tuple[Path, str]:
    """以唯讀模式從正式 twstock.db 萃取 2330 多年歷史紀錄至隔離 DATA_ROOT/sqlite/twstock.db。"""
    if not REAL_DB_PATH.exists():
        raise FileNotFoundError(f"找不到正式資料庫：{REAL_DB_PATH}")
    sqlite_dir = temp_dir / "sqlite"
    sqlite_dir.mkdir(parents=True, exist_ok=True)
    dst_db = sqlite_dir / "twstock.db"

    companies_src = REAL_DATA_ROOT / "meta_data" / "companies.csv"
    if companies_src.exists():
        meta_dir = temp_dir / "meta_data"
        meta_dir.mkdir(parents=True, exist_ok=True)
        shutil.copy2(companies_src, meta_dir / "companies.csv")

    src_uri = f"file:{REAL_DB_PATH.as_posix()}?mode=ro"
    src = sqlite3.connect(src_uri, uri=True)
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
            if code_col is None:
                continue
            rows = src.execute(f'SELECT * FROM "{table}" WHERE "{code_col}" = ?', ("2330",)).fetchall()
            if rows:
                placeholders = ",".join("?" for _ in cols)
                dst.executemany(f'INSERT INTO "{table}" VALUES ({placeholders})', rows)
            print(f"[SLICE] {table}: {len(rows)} rows")
        dst.commit()
    finally:
        src.close()
        dst.close()
    return dst_db, "REAL_2330_READONLY_SLICE"


def _pump(ms: int = 80) -> None:
    from PySide6.QtCore import QCoreApplication
    deadline = time.monotonic() + ms / 1000.0
    while time.monotonic() < deadline:
        QCoreApplication.processEvents()
        time.sleep(0.01)


def _wait_for(predicate, timeout_s: float = 20.0, desc: str = "condition") -> None:
    from PySide6.QtCore import QCoreApplication
    deadline = time.monotonic() + timeout_s
    while time.monotonic() < deadline:
        QCoreApplication.processEvents()
        if predicate():
            return
        time.sleep(0.02)
    raise AssertionError(f"Timeout waiting for {desc}")


def main() -> int:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    temp_dir = Path(tempfile.mkdtemp(prefix="baldr_campaign_a_"))
    try:
        isolated_db, data_mode = _prepare_isolated_2330_root(temp_dir)
        print(f"[DATA_SOURCE] {data_mode} -> {isolated_db}")

        os.environ["DATA_ROOT"] = str(temp_dir)
        os.environ["BALDR_TWSTOCK_DB_PATH"] = str(isolated_db)

        from PySide6.QtGui import QFont
        from PySide6.QtWidgets import QApplication, QPushButton, QWidget
        from ui_qt.main import MainWindow, _drain_qt_deferred_deletes
        from ui_qt.theme import build_global_stylesheet
        from ui_qt.theme.fonts import register_qt_chinese_fonts
        from ui_qt.views.stock_research_workspace import StockResearchWorkspace
        from ui_qt.widgets.stock_research_deep_visuals import (
            MonthlyRevenueDualChartWidget,
            ProfitabilityChartWidget,
            QuarterlyEpsChartWidget,
            SynchronizedFlowsChartWidget,
        )

        app = QApplication.instance() or QApplication(sys.argv)
        families = register_qt_chinese_fonts()
        if families:
            preferred = next((f for f in families if "JhengHei" in f or "Noto Sans TC" in f), families[0])
            app.setFont(QFont(preferred, 10))
        app.setStyleSheet(build_global_stylesheet())
        window = MainWindow()
        window.resize(1920, 1080)
        window.show()
        _pump(200)

        shell = getattr(window, "product_shell", None)
        ws: StockResearchWorkspace = window.stock_research_workspace
        window._select_main_workspace("stock_research")
        if shell is not None and hasattr(shell, "set_detail_origin"):
            shell.set_detail_origin("overview")
        ws.report_view.stock_search.setText("2330")
        ws.report_view._load_from_search()

        _wait_for(
            lambda: ws.report_view._loaded_report is not None and ws.report_view._active_code == "2330",
            timeout_s=25.0,
            desc="2330 report load",
        )
        from app_module.research_session import ResearchStockContextDTO
        rep = ws.report_view._loaded_report
        window.research_session_store.set_stock_context(
            ResearchStockContextDTO(
                stock_code="2330",
                stock_name=getattr(rep, "stock_name", "") or "台積電",
                data_date=getattr(rep, "as_of", "") or "",
            ),
            source="stock_workspace",
        )
        _pump(300)

        def _assert_on_stock(expected_tab: int) -> None:
            assert window.workspace_stack.currentWidget() is ws, (
                f"Expected StockResearchWorkspace, got {type(window.workspace_stack.currentWidget()).__name__}"
            )
            assert ws.report_view._active_code == "2330", f"Expected 2330, got {ws.report_view._active_code}"
            assert ws.report_view.tabs.currentIndex() == expected_tab, (
                f"Expected tab {expected_tab}, got {ws.report_view.tabs.currentIndex()}"
            )

        # 1. ca_01: Chapter 1 摘要與五問 (6M)
        ws.report_view.tabs.setCurrentIndex(0)
        _pump(150)
        _assert_on_stock(0)
        ov_chart = ws.report_view.overview_chart
        assert ov_chart is not None and len(ov_chart._points) >= 100, (
            f"Overview chart points too few: {len(ov_chart._points) if ov_chart else 0}"
        )
        print(f"[ASSERT ca_01] overview_chart bars={len(ov_chart._points)}")
        window.grab().save(str(OUT_DIR / "ca_01_stock_ch1_summary_6m.png"))

        # 2. ca_02: Chapter 2 價格與技術 (1Y + MACD)
        _wait_for(lambda: ws.report_view._chart_history_worker is None, timeout_s=15.0, desc="chart history worker")
        ws.report_view.tabs.setCurrentIndex(1)
        _pump(150)
        _assert_on_stock(1)
        btn_1y = ws.report_view.findChildren(QPushButton, "stockResearchPriceWindow_1Y")[-1]
        btn_macd = ws.report_view.findChildren(QPushButton, "stockResearchSubchart_macd")[-1]
        assert btn_1y is not None and btn_macd is not None, "Missing 1Y or MACD button in Chapter 2"
        btn_1y.click()
        btn_macd.click()
        _pump(150)
        price_chart = ws.report_view._chart_widget
        print(
            f"[DEBUG ca_02] loaded_price_points={len(ws.report_view._loaded_report.price_points)}, "
            f"btn_1y_checked={btn_1y.isChecked()}, chart_points={len(price_chart._points) if price_chart else 0}"
        )
        assert price_chart is not None and len(price_chart._points) >= 180, (
            f"1Y price chart bars too few: {len(price_chart._points) if price_chart else 0}"
        )
        print(f"[ASSERT ca_02] 1Y+MACD bars={len(price_chart._points)}")
        window.grab().save(str(OUT_DIR / "ca_02_stock_ch2_price_1y_macd.png"))

        # 3. ca_03: Chapter 2 價格與技術 (ALL 多年週線)
        btn_all = ws.report_view.findChildren(QPushButton, "stockResearchPriceWindow_ALL")[-1]
        assert btn_all is not None, "Missing ALL button in Chapter 2"
        btn_all.click()
        _pump(150)
        _assert_on_stock(1)
        assert price_chart._weekly_aggregated is True and len(price_chart._points) >= 100, (
            f"ALL weekly aggregation failed: weekly={price_chart._weekly_aggregated}, bars={len(price_chart._points)}"
        )
        print(f"[ASSERT ca_03] ALL weekly bars={len(price_chart._points)}")
        window.grab().save(str(OUT_DIR / "ca_03_stock_ch2_price_all.png"))

        # 4. ca_04: Chapter 3 基本面與營收 (預設 3Y, 原表收合)
        ws.report_view.tabs.setCurrentIndex(2)
        _pump(200)
        _assert_on_stock(2)
        rev_chart = ws.report_view.findChild(MonthlyRevenueDualChartWidget)
        prof_chart = ws.report_view.findChild(ProfitabilityChartWidget)
        eps_chart = ws.report_view.findChild(QuarterlyEpsChartWidget)
        assert rev_chart is not None and len(rev_chart._points) >= 12, (
            f"Monthly revenue points < 12: {len(rev_chart._points) if rev_chart else 0}"
        )
        assert prof_chart is not None and len(prof_chart._points) >= 4, (
            f"Profitability points < 4: {len(prof_chart._points) if prof_chart else 0}"
        )
        assert eps_chart is not None and len(eps_chart._points) >= 4, (
            f"EPS points < 4: {len(eps_chart._points) if eps_chart else 0}"
        )
        print(
            f"[ASSERT ca_04] rev={len(rev_chart._points)}, prof={len(prof_chart._points)}, eps={len(eps_chart._points)}"
        )
        window.grab().save(str(OUT_DIR / "ca_04_stock_ch3_fundamental_3y.png"))

        # 5. ca_05: Chapter 3 展開原始明細表
        raw_panel = ws.report_view.findChild(QWidget, "fundamentalRawDetailsPanel")
        if raw_panel is not None and hasattr(raw_panel, "toggle_button"):
            raw_panel.toggle_button.setChecked(True)
            _pump(150)
        _assert_on_stock(2)
        print("[ASSERT ca_05] fundamental raw details expanded")
        window.grab().save(str(OUT_DIR / "ca_05_stock_ch3_fundamental_raw_open.png"))

        # 6. ca_06: Chapter 4 籌碼與事件 (6M)
        ws.report_view.tabs.setCurrentIndex(3)
        _pump(200)
        _assert_on_stock(3)
        flows_chart = ws.report_view.findChild(SynchronizedFlowsChartWidget)
        assert flows_chart is not None and len(flows_chart._days) >= 50, (
            f"Flows chart days < 50: {len(flows_chart._days) if flows_chart else 0}"
        )
        print(f"[ASSERT ca_06] flows_chart days={len(flows_chart._days)}")
        window.grab().save(str(OUT_DIR / "ca_06_stock_ch4_chips_6m.png"))

        # 7. ca_07: 切回 01 今日總覽驗證底部狀態列精簡
        if shell is not None:
            shell.activate_route("overview")
        else:
            window._select_main_workspace("workbench")
        _pump(200)
        assert window.workspace_stack.currentWidget() is not ws, "Failed to leave StockResearchWorkspace"
        strip_txt = window.session_context_strip._full_context_text
        assert "最近檢視：2330" in strip_txt and "未標示" not in strip_txt, (
            f"Unexpected status bar text: {strip_txt}"
        )
        print(f"[ASSERT ca_07] statusbar='{strip_txt}'")
        window.grab().save(str(OUT_DIR / "ca_07_non_stock_statusbar_compact.png"))

        window.industry_theme_map_view.shutdown()
        window.close()
        _pump(150)
        _drain_qt_deferred_deletes(app, (window,))
        del window
        app.quit()
        del app
        print("[SUCCESS] All 7 Campaign A screenshots captured & asserted.")
        return 0
    finally:
        shutil.rmtree(temp_dir, ignore_errors=True)


if __name__ == "__main__":
    rc = main()
    sys.stdout.flush()
    sys.stderr.flush()
    os._exit(rc)
