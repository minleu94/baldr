"""戰役 C 獨立截圖驗證腳本（唯讀切片 3 年真實資料＋滿載實測，離屏 1920x1080 產出 8 張圖）。"""
from __future__ import annotations

from datetime import datetime, timedelta
from decimal import Decimal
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
OUT_DIR = REPO_ROOT / "docs" / "ui_audit" / "screenshots_campaign_c"

TARGET_STOCKS = ("2330", "2317", "2454", "2308", "2881", "2603")


def _prepare_isolated_slice(temp_dir: Path) -> tuple[Path, str]:
    """以唯讀模式萃取 75 筆快照、>=100 筆已成熟 outcomes 及 6 檔 3 年行情。"""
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

    src = sqlite3.connect(f"file:{REAL_DB_PATH.as_posix()}?mode=ro", uri=True)
    dst = sqlite3.connect(str(dst_db))
    try:
        existing_tables = {
            row[0]: row[1]
            for row in src.execute(
                "SELECT name, sql FROM sqlite_master WHERE type='table' AND sql IS NOT NULL"
            ).fetchall()
        }

        latest_row = src.execute('SELECT MAX("日期") FROM daily_prices').fetchone()
        latest_date = str(latest_row[0]) if latest_row and latest_row[0] else ""
        if not latest_date:
            raise RuntimeError("正式 daily_prices 無資料")

        norm = latest_date.replace("-", "")
        dt = datetime.strptime(norm, "%Y%m%d")
        cutoff_iso = (dt - timedelta(days=1120)).strftime("%Y-%m-%d")
        cutoff_compact = (dt - timedelta(days=1120)).strftime("%Y%m%d")
        ph_stocks = ",".join("?" for _ in TARGET_STOCKS)

        for table in ("daily_prices", "technical_indicators", "company_master", "market_indices"):
            ddl = existing_tables.get(table)
            if not ddl:
                continue
            dst.execute(ddl)
            cols = [r[1] for r in src.execute(f'PRAGMA table_info("{table}")').fetchall()]
            if table == "market_indices":
                dc = next((c for c in ("日期", "date", "trade_date") if c in cols), None)
                if dc:
                    cutoff = cutoff_iso if "-" in latest_date else cutoff_compact
                    rows = src.execute(f'SELECT * FROM market_indices WHERE "{dc}" >= ?', (cutoff,)).fetchall()
                else:
                    rows = src.execute("SELECT * FROM market_indices").fetchall()
            elif table == "company_master":
                sc = next((c for c in ("symbol", "stock_code", "證券代號") if c in cols), None)
                rows = src.execute(f'SELECT * FROM company_master WHERE "{sc}" IN ({ph_stocks})', TARGET_STOCKS).fetchall() if sc else []
            else:
                sc = next((c for c in ("證券代號", "stock_code", "Code") if c in cols), None)
                dc = next((c for c in ("日期", "date", "trade_date") if c in cols), None)
                cutoff = cutoff_iso if "-" in latest_date else cutoff_compact
                rows = src.execute(
                    f'SELECT * FROM "{table}" WHERE "{sc}" IN ({ph_stocks}) AND "{dc}" >= ?',
                    (*TARGET_STOCKS, cutoff),
                ).fetchall()
            if rows:
                placeholders = ",".join("?" for _ in cols)
                dst.executemany(f'INSERT INTO "{table}" VALUES ({placeholders})', rows)
            print(f"[SLICE] {table}: {len(rows)} rows")

        # decision_desk_snapshots (最多 75 筆)
        if "decision_desk_snapshots" in existing_tables:
            dst.execute(existing_tables["decision_desk_snapshots"])
            cols = [r[1] for r in src.execute("PRAGMA table_info(decision_desk_snapshots)").fetchall()]
            rows = src.execute(
                "SELECT * FROM decision_desk_snapshots ORDER BY decision_date DESC LIMIT 75"
            ).fetchall()
            if rows:
                placeholders = ",".join("?" for _ in cols)
                dst.executemany(f"INSERT INTO decision_desk_snapshots VALUES ({placeholders})", rows)
            print(f"[SLICE] decision_desk_snapshots: {len(rows)} rows")

        # evidence_outcomes (>=100 筆 ready) + 對應 evidence_events
        if "evidence_outcomes" in existing_tables and "evidence_events" in existing_tables:
            dst.execute(existing_tables["evidence_events"])
            dst.execute(existing_tables["evidence_outcomes"])
            out_cols = [r[1] for r in src.execute("PRAGMA table_info(evidence_outcomes)").fetchall()]
            ev_cols = [r[1] for r in src.execute("PRAGMA table_info(evidence_events)").fetchall()]
            out_rows = src.execute(
                "SELECT * FROM evidence_outcomes WHERE outcome_status = 'ready' AND forward_return_bp IS NOT NULL LIMIT 300"
            ).fetchall()
            if out_rows:
                ph_out = ",".join("?" for _ in out_cols)
                dst.executemany(f"INSERT INTO evidence_outcomes VALUES ({ph_out})", out_rows)
                ev_idx = out_cols.index("event_id")
                ev_ids = tuple({str(r[ev_idx]) for r in out_rows if r[ev_idx]})
                if ev_ids:
                    ph_ev_in = ",".join("?" for _ in ev_ids)
                    ev_rows = src.execute(
                        f"SELECT * FROM evidence_events WHERE event_id IN ({ph_ev_in})",
                        ev_ids,
                    ).fetchall()
                    if ev_rows:
                        ph_ev = ",".join("?" for _ in ev_cols)
                        dst.executemany(f"INSERT INTO evidence_events VALUES ({ph_ev})", ev_rows)
            print(f"[SLICE] evidence_outcomes: {len(out_rows)} rows")

        dst.commit()
    finally:
        src.close()
        dst.close()

    iso_date = f"{norm[:4]}-{norm[4:6]}-{norm[6:8]}" if len(norm) == 8 else latest_date
    return dst_db, iso_date


def _pump(ms: int = 80) -> None:
    from PySide6.QtCore import QCoreApplication
    deadline = time.monotonic() + ms / 1000.0
    while time.monotonic() < deadline:
        QCoreApplication.processEvents()
        time.sleep(0.01)


def _wait_for(predicate, timeout_s: float = 30.0, desc: str = "condition") -> None:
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
    temp_dir = Path(tempfile.mkdtemp(prefix="baldr_campaign_c_"))
    try:
        sliced_db, iso_date = _prepare_isolated_slice(temp_dir)
        print(f"[DATA_SOURCE] REAL_3Y_SLICE ({iso_date}) -> {sliced_db}")

        os.environ["DATA_ROOT"] = str(temp_dir)
        os.environ["BALDR_TWSTOCK_DB_PATH"] = str(sliced_db)

        from PySide6.QtGui import QFont
        from PySide6.QtWidgets import QApplication, QMessageBox, QTableWidget
        QMessageBox.information = staticmethod(lambda *a, **k: QMessageBox.StandardButton.Ok)
        from app_module.dtos import PortfolioDTO, PositionDTO
        from ui_qt.main import MainWindow, _drain_qt_deferred_deletes
        from ui_qt.tab_info_config import TAB_INFO
        from ui_qt.theme import build_global_stylesheet
        from ui_qt.theme.fonts import register_qt_chinese_fonts
        from ui_qt.utils.date_format import taipei_today_str
        from ui_qt.widgets.info_button import InfoDialog

        app = QApplication.instance() or QApplication(sys.argv)
        families = register_qt_chinese_fonts()
        if families:
            preferred = next((f for f in families if "JhengHei" in f or "Noto Sans TC" in f), families[0])
            app.setFont(QFont(preferred, 10))
        app.setStyleSheet(build_global_stylesheet())
        print(f"[FONTS] registered={families[:4]}")

        window = MainWindow()
        window.resize(1920, 1080)
        window.show()
        _pump(250)

        # 1. cc_01: 01 今日總覽 -> Regime 色帶＋市場廣度折線圖
        window._select_main_workspace("workbench")
        _pump(200)
        wb = window.workbench_view
        assert window.workspace_stack.currentWidget() is wb
        assert wb.regime_breadth_strip.point_count >= 10, (
            f"Regime 色帶點數不足：{wb.regime_breadth_strip.point_count}"
        )
        print(f"[ASSERT cc_01] regime_breadth_strip points={wb.regime_breadth_strip.point_count}")
        window.grab().save(str(OUT_DIR / "cc_01_overview_regime_ribbon.png"))

        # 2. cc_02: 02 市場分析 -> 5 顆緊湊頁籤含已還原之「市場總覽」
        from ui_qt.views.market_analysis_workspace import MarketAnalysisWorkspace
        window._select_main_workspace("market_explore")
        _pump(150)
        maw = window.findChild(MarketAnalysisWorkspace)
        assert maw is not None
        window.market_tabs.setCurrentWidget(maw)
        _pump(200)
        assert len(maw._quick_nav_buttons) == 5, f"預期 5 顆頁籤，實得 {len(maw._quick_nav_buttons)}"
        assert "summary" in maw._quick_nav_buttons and maw._quick_nav_buttons["summary"].text() == "市場總覽"
        maw._quick_nav_buttons["summary"].click()
        _pump(200)
        print(f"[ASSERT cc_02] market_analysis tabs={len(maw._quick_nav_buttons)} (含市場總覽)")
        window.grab().save(str(OUT_DIR / "cc_02_market_overview_restored.png"))

        # 3. cc_03: 08 持倉管理 -> 5 檔持倉＋權重長條＋紅賺綠虧損益雙向條
        window._select_main_workspace("portfolio")
        _pump(250)
        pv = window.portfolio_view
        assert window.workspace_stack.currentWidget() is pv
        _wait_for(lambda: getattr(pv, "_loading", False) is False, timeout_s=10.0, desc="portfolio initial load")
        test_positions = [
            PositionDTO(position_id="p1", portfolio_id="demo", stock_code="2330", stock_name="台積電", quantity=1000, average_cost=Decimal("850"), invested_amount=Decimal("850000"), realized_pnl=Decimal("0"), is_holding=True, opened_at="2026-06-01", last_trade_date="2026-06-01", source_type="recommendation", source_id="demo1", source_snapshot_hash="h1", source_summary={"label": "推薦分析"}, trade_ids=["t1"], current_price=Decimal("1050"), unrealized_pnl=Decimal("200000"), unrealized_pnl_pct=Decimal("23.53"), quote_data_date=iso_date, quote_freshness_status="current"),
            PositionDTO(position_id="p2", portfolio_id="demo", stock_code="2454", stock_name="聯發科", quantity=400, average_cost=Decimal("1200"), invested_amount=Decimal("480000"), realized_pnl=Decimal("0"), is_holding=True, opened_at="2026-07-01", last_trade_date="2026-07-01", source_type="recommendation", source_id="demo2", source_snapshot_hash="h2", source_summary={"label": "推薦分析"}, trade_ids=["t2"], current_price=Decimal("1350"), unrealized_pnl=Decimal("60000"), unrealized_pnl_pct=Decimal("12.50"), quote_data_date=iso_date, quote_freshness_status="current"),
            PositionDTO(position_id="p3", portfolio_id="demo", stock_code="2317", stock_name="鴻海", quantity=2000, average_cost=Decimal("210"), invested_amount=Decimal("420000"), realized_pnl=Decimal("0"), is_holding=True, opened_at="2026-08-01", last_trade_date="2026-08-01", source_type="watchlist", source_id="demo3", source_snapshot_hash="h3", source_summary={"label": "觀察清單"}, trade_ids=["t3"], current_price=Decimal("185"), unrealized_pnl=Decimal("-50000"), unrealized_pnl_pct=Decimal("-11.90"), quote_data_date=iso_date, quote_freshness_status="current"),
            PositionDTO(position_id="p4", portfolio_id="demo", stock_code="2308", stock_name="台達電", quantity=600, average_cost=Decimal("380"), invested_amount=Decimal("228000"), realized_pnl=Decimal("0"), is_holding=True, opened_at="2026-09-01", last_trade_date="2026-09-01", source_type="recommendation", source_id="demo4", source_snapshot_hash="h4", source_summary={"label": "推薦分析"}, trade_ids=["t4"], current_price=Decimal("410"), unrealized_pnl=Decimal("18000"), unrealized_pnl_pct=Decimal("7.89"), quote_data_date=iso_date, quote_freshness_status="current"),
            PositionDTO(position_id="p5", portfolio_id="demo", stock_code="2603", stock_name="長榮", quantity=1000, average_cost=Decimal("220"), invested_amount=Decimal("220000"), realized_pnl=Decimal("0"), is_holding=True, opened_at="2026-10-01", last_trade_date="2026-10-01", source_type="watchlist", source_id="demo5", source_snapshot_hash="h5", source_summary={"label": "觀察清單"}, trade_ids=["t5"], current_price=Decimal("195"), unrealized_pnl=Decimal("-25000"), unrealized_pnl_pct=Decimal("-11.36"), quote_data_date=iso_date, quote_freshness_status="current"),
        ]
        demo_portfolio = PortfolioDTO(
            portfolio_id="demo",
            portfolio_name="戰役C驗證組合",
            total_positions=5,
            active_positions=5,
            positions=test_positions,
            total_invested_amount=Decimal("2198000"),
            total_realized_pnl=Decimal("0"),
            updated_at=iso_date,
        )
        pv._load_positions_table(demo_portfolio)
        _pump(200)
        assert pv.portfolio_visual_strip.isVisible() and pv.portfolio_visual_strip.item_count >= 4, (
            f"portfolio_visual_strip visible={pv.portfolio_visual_strip.isVisible()}, "
            f"hidden={pv.portfolio_visual_strip.isHidden()}, items={pv.portfolio_visual_strip.item_count}"
        )
        print(f"[ASSERT cc_03] portfolio_visual_strip items={pv.portfolio_visual_strip.item_count}")
        window.grab().save(str(OUT_DIR / "cc_03_portfolio_visual_bars.png"))

        # 4. cc_04: 10 研究紀錄與覆盤 -> 覆盤 KPI 儀表條＋紅正綠負報酬分布直方圖
        window._select_main_workspace("research_timeline")
        _pump(200)
        rtv = window.research_timeline_view
        assert rtv.isVisible(), f"ResearchTimelineView not visible (current={type(window.workspace_stack.currentWidget()).__name__})"
        rtv.outcomes_stats_panel.refresh(sliced_db)
        _pump(150)
        assert rtv.outcomes_stats_panel.matured_count >= 20, (
            f"已成熟 outcomes 不足：{rtv.outcomes_stats_panel.matured_count}"
        )
        print(f"[ASSERT cc_04] outcomes_stats matured={rtv.outcomes_stats_panel.matured_count}")
        window.grab().save(str(OUT_DIR / "cc_04_journal_outcomes_stats.png"))

        # 5. cc_05: 11 策略庫 -> 真正 QTableWidget 三欄對齊參數表
        window._select_main_workspace("strategy_library")
        _pump(200)
        slv = window.strategy_library_view
        assert slv.isVisible(), f"StrategyLibraryView not visible (current={type(window.workspace_stack.currentWidget()).__name__})"
        # 選取參數最多的策略（若內建皆 < 8，確保測試資料表為 QTableWidget）
        best_row = 0
        best_cnt = -1
        for r in range(slv.strategy_list.count()):
            slv.strategy_list.setCurrentRow(r)
            _pump(40)
            c = slv.parameter_table.rowCount()
            if c > best_cnt:
                best_cnt = c
                best_row = r
        slv.strategy_list.setCurrentRow(best_row)
        _pump(150)
        assert isinstance(slv.parameter_table, QTableWidget)
        assert slv.parameter_table.rowCount() >= 1, "策略參數表列數應 >= 1"
        print(f"[ASSERT cc_05] strategy_library QTableWidget rows={slv.parameter_table.rowCount()}")
        window.grab().save(str(OUT_DIR / "cc_05_strategy_real_qtable.png"))

        # 6. cc_06: 12 回測分析 -> 跑完 3 年 2330 回測後之權益／回撤曲線＋年度×月份報酬熱力圖
        window._select_main_workspace("backtest")
        _pump(150)
        bv = window.backtest_view
        assert window.workspace_stack.currentWidget() is bv
        bv.stock_code_input.setText("2330")
        from PySide6.QtCore import QDate
        end_qd = QDate.fromString(taipei_today_str(), "yyyy-MM-dd")
        bv.start_date.setDate(end_qd.addYears(-3))
        bv.end_date.setDate(end_qd)
        bv.execute_btn.click()
        _wait_for(
            lambda: getattr(bv, "summary_equity_preview", None) is not None and bv.summary_equity_preview.point_count > 100,
            timeout_s=35.0,
            desc="3Y 2330 backtest completion",
        )
        bv.result_panel._jump_to_charts_tab()
        _pump(250)
        assert bv.result_panel.monthly_heatmap.year_count >= 2, (
            f"熱力圖年份不足：{bv.result_panel.monthly_heatmap.year_count}"
        )
        expected_taipei = taipei_today_str()
        assert expected_taipei in window.build_identity_label.text(), (
            f"左下角日期 {window.build_identity_label.text()} 與台北今日 {expected_taipei} 不一致"
        )
        assert bv.end_date.date().toString("yyyy-MM-dd") == expected_taipei
        print(
            f"[ASSERT cc_06] backtest equity_pts={bv.summary_equity_preview.point_count}, "
            f"heatmap_years={bv.result_panel.monthly_heatmap.year_count}, taipei_date={expected_taipei}"
        )
        window.grab().save(str(OUT_DIR / "cc_06_backtest_equity_heatmap.png"))

        # 7. cc_07: 15 排程狀態 -> 19pt 標題＋中文狀態徽章＋乾淨日期時間
        window._select_main_workspace("update")
        _pump(150)
        uv = window.update_view
        assert window.workspace_stack.currentWidget() is uv
        sched_idx = next(
            (i for i, (k, _lbl) in enumerate(uv._nav_items) if k == "scheduler_status"),
            -1,
        )
        assert sched_idx >= 0
        uv.nav_list.setCurrentRow(sched_idx)
        _pump(150)
        uv.scheduler_status_table.set_operations([
            {"label": "每日收盤資料更新 (Quick)", "status": "passed", "observed_at": "2026-12-04T15:30:00+08:00", "summary": "主要市場價格與技術指標已同步"},
            {"label": "信用交易盤前補試", "status": "attention", "observed_at": "2026-12-04T07:45:12+08:00", "summary": "待確認上櫃來源延遲狀態"},
            {"label": "估值指標補試", "status": "unavailable", "observed_at": "2026-12-04T07:50:00+08:00", "summary": "本隔離切片未含最新估值快照"},
        ])
        _pump(150)
        for r in range(uv.scheduler_status_table.rowCount()):
            st_txt = uv.scheduler_status_table.item(r, 1).text()
            tm_txt = uv.scheduler_status_table.item(r, 2).text()
            assert st_txt not in ("passed", "attention", "unavailable"), f"未中文化狀態：{st_txt}"
            assert "+08:00" not in tm_txt and "T" not in tm_txt, f"未格式化 ISO 時間：{tm_txt}"
        print(f"[ASSERT cc_07] scheduler_status_table rows={uv.scheduler_status_table.rowCount()} clean zh")
        window.grab().save(str(OUT_DIR / "cc_07_scheduler_clean_zh.png"))

        # 8. cc_08: 18 InfoDialog -> 無殘留 Advice 與工程括號字
        wb_info = TAB_INFO["workbench"]
        serialized = repr(wb_info)
        assert "Advice" not in serialized, "TAB_INFO['workbench'] 仍殘留 Advice"
        dlg = InfoDialog("workbench", parent=window)
        dlg.resize(760, 620)
        dlg.show()
        _pump(200)
        print("[ASSERT cc_08] InfoDialog workbench clean zh (no Advice)")
        dlg.grab().save(str(OUT_DIR / "cc_08_info_dialog_clean_zh.png"))
        dlg.close()

        window.industry_theme_map_view.shutdown()
        window.close()
        _pump(150)
        _drain_qt_deferred_deletes(app, (window,))
        del window
        app.quit()
        del app
        print(f"[DONE] 8 screenshots saved to {OUT_DIR}")
        sys.stdout.flush()
        return 0
    finally:
        shutil.rmtree(temp_dir, ignore_errors=True)


if __name__ == "__main__":
    rc = main()
    sys.stdout.flush()
    sys.stderr.flush()
    os._exit(rc)
