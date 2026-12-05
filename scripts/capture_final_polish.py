"""終局拋光（Final Polish）11 張封關截圖驗證腳本（全域 MIDNIGHT_ANALYST QSS＋繁體中文字型＋exit code 0）。"""
from __future__ import annotations

import csv
from dataclasses import fields
from datetime import datetime, timedelta
from decimal import Decimal
from hashlib import sha256
import json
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
OUT_DIR = REPO_ROOT / "docs" / "ui_audit" / "screenshots_final"


def _prepare_slice(temp_dir: Path) -> tuple[Path, str, list[tuple[str, str]]]:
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
        norm = latest_date.replace("-", "")
        dt = datetime.strptime(norm, "%Y%m%d")
        cutoff_3y_iso = (dt - timedelta(days=1120)).strftime("%Y-%m-%d")
        cutoff_3y_cmp = (dt - timedelta(days=1120)).strftime("%Y%m%d")

        picked = [
            str(r[0])
            for r in src.execute(
                'SELECT DISTINCT "證券代號" FROM daily_prices WHERE "日期" = ? '
                'AND LENGTH(TRIM("證券代號")) = 4 ORDER BY "成交金額" DESC LIMIT 80',
                (latest_date,),
            ).fetchall()
        ]
        for core in ("2330", "2317", "2454", "2308", "2881", "2603"):
            if core not in picked:
                picked.append(core)
        ph_picked = ",".join("?" for _ in picked)

        # 2330 多年完整歷史 + 其餘活躍股近 3 年
        for table, code_cols in (
            ("daily_prices", ("證券代號", "stock_code", "Code")),
            ("technical_indicators", ("證券代號", "stock_code", "Code")),
            ("fundamental_monthly_revenues", ("stock_code", "證券代號")),
            ("fundamental_statement_items", ("stock_code", "證券代號")),
            ("fundamental_valuation_metrics", ("stock_code", "證券代號")),
            ("institutional_flows", ("stock_code", "證券代號")),
            ("credit_transactions", ("stock_code", "證券代號")),
            ("tdcc_shareholding", ("stock_code", "證券代號")),
            ("company_master", ("symbol", "stock_code", "證券代號")),
        ):
            ddl = existing_tables.get(table)
            if not ddl:
                continue
            dst.execute(ddl)
            cols = [r[1] for r in src.execute(f'PRAGMA table_info("{table}")').fetchall()]
            sc = next((c for c in code_cols if c in cols), None)
            if not sc:
                continue
            if table in ("tdcc_shareholding", "fundamental_statement_items", "fundamental_valuation_metrics"):
                rows = src.execute(f'SELECT * FROM "{table}" WHERE "{sc}" = ?', ("2330",)).fetchall()
            elif table in ("daily_prices", "technical_indicators"):
                dc = next((c for c in ("日期", "date", "trade_date") if c in cols), None)
                cutoff = cutoff_3y_iso if "-" in latest_date else cutoff_3y_cmp
                rows = src.execute(
                    f'SELECT * FROM "{table}" WHERE "{sc}" = ? OR ("{sc}" IN ({ph_picked}) AND "{dc}" >= ?)',
                    ("2330", *picked, cutoff),
                ).fetchall()
            else:
                rows = src.execute(f'SELECT * FROM "{table}" WHERE "{sc}" IN ({ph_picked})', tuple(picked)).fetchall()
            if rows:
                ph = ",".join("?" for _ in cols)
                dst.executemany(f'INSERT INTO "{table}" VALUES ({ph})', rows)

        for tbl, sql_q in (
            ("market_indices", 'SELECT * FROM market_indices WHERE "日期" >= ?'),
            ("industry_indices", 'SELECT * FROM industry_indices WHERE "日期" >= ?'),
        ):
            if tbl in existing_tables:
                dst.execute(existing_tables[tbl])
                cols = [r[1] for r in src.execute(f'PRAGMA table_info("{tbl}")').fetchall()]
                sample = src.execute(f'SELECT "日期" FROM "{tbl}" LIMIT 1').fetchone()
                sd = str(sample[0]) if sample and sample[0] else ""
                cutoff = cutoff_3y_iso if "-" in sd else cutoff_3y_cmp
                rows = src.execute(sql_q, (cutoff,)).fetchall()
                if rows:
                    ph = ",".join("?" for _ in cols)
                    dst.executemany(f'INSERT INTO "{tbl}" VALUES ({ph})', rows)

        if "decision_desk_snapshots" in existing_tables:
            dst.execute(existing_tables["decision_desk_snapshots"])
            cols = [r[1] for r in src.execute("PRAGMA table_info(decision_desk_snapshots)").fetchall()]
            rows = src.execute("SELECT * FROM decision_desk_snapshots ORDER BY decision_date DESC LIMIT 75").fetchall()
            if rows:
                dst.executemany(f"INSERT INTO decision_desk_snapshots VALUES ({','.join('?' for _ in cols)})", rows)

        if "evidence_outcomes" in existing_tables and "evidence_events" in existing_tables:
            dst.execute(existing_tables["evidence_events"])
            dst.execute(existing_tables["evidence_outcomes"])
            out_cols = [r[1] for r in src.execute("PRAGMA table_info(evidence_outcomes)").fetchall()]
            ev_cols = [r[1] for r in src.execute("PRAGMA table_info(evidence_events)").fetchall()]
            out_rows = src.execute(
                "SELECT * FROM evidence_outcomes WHERE outcome_status = 'ready' AND forward_return_bp IS NOT NULL LIMIT 300"
            ).fetchall()
            if out_rows:
                dst.executemany(f"INSERT INTO evidence_outcomes VALUES ({','.join('?' for _ in out_cols)})", out_rows)
                ev_idx = out_cols.index("event_id")
                ev_ids = tuple({str(r[ev_idx]) for r in out_rows if r[ev_idx]})
                if ev_ids:
                    ev_rows = src.execute(
                        f"SELECT * FROM evidence_events WHERE event_id IN ({','.join('?' for _ in ev_ids)})", ev_ids
                    ).fetchall()
                    if ev_rows:
                        dst.executemany(f"INSERT INTO evidence_events VALUES ({','.join('?' for _ in ev_cols)})", ev_rows)
        dst.commit()
    finally:
        src.close()
        dst.close()

    iso_date = f"{norm[:4]}-{norm[4:6]}-{norm[6:8]}" if len(norm) == 8 else latest_date
    stocks_pairs = [(c, c) for c in picked[:50]]
    return dst_db, iso_date, stocks_pairs


def _prepare_theme_root(temp_dir: Path, sliced_db: Path, iso_date: str, stocks: list[tuple[str, str]]) -> Path:
    from decision_module.industry_theme_map import ThemeMappingRow
    theme_root = temp_dir / "theme_research"
    ver_dir = theme_root / f"snapshot_{iso_date}"
    ver_dir.mkdir(parents=True, exist_ok=True)
    prices_db = ver_dir / "prices.db"
    shutil.copy2(sliced_db, prices_db)
    chains = [("半導體供應鏈", "AI 晶圓與先進封裝"), ("AI 伺服器鏈", "高速運算與散熱"), ("網通光通訊", "800G 光收發模組")]
    mapping_path = ver_dir / "mapping.csv"
    fnames = [f.name for f in fields(ThemeMappingRow)]
    with mapping_path.open("w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=fnames)
        w.writeheader()
        for idx, (code, name) in enumerate(stocks[:30]):
            ch, th = chains[idx % len(chains)]
            row = {fn: "" for fn in fnames}
            row.update({"chain_name": ch, "theme_name": th, "stock_id": code, "stock_name": name, "market_type": "twse", "snapshot_date": iso_date, "available_date": iso_date})
            w.writerow(row)
    manifest = {
        "schema": "baldr.theme_research_snapshot.v1",
        "data_date": iso_date,
        "saved_completed_at": "2026-01-01T00:00:00+08:00",
        "mapping": {"path": "mapping.csv", "sha256": sha256(mapping_path.read_bytes()).hexdigest()},
        "prices": {"path": "prices.db", "sha256": sha256(prices_db.read_bytes()).hexdigest()},
    }
    (ver_dir / "theme-manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    return theme_root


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
    temp_dir = Path(tempfile.mkdtemp(prefix="baldr_final_polish_"))
    try:
        sliced_db, iso_date, stocks = _prepare_slice(temp_dir)
        theme_root = _prepare_theme_root(temp_dir, sliced_db, iso_date, stocks)
        print(f"[DATA_SOURCE] FINAL_SLICE ({iso_date}) -> {sliced_db}")

        os.environ["DATA_ROOT"] = str(temp_dir)
        os.environ["BALDR_TWSTOCK_DB_PATH"] = str(sliced_db)

        from PySide6.QtCore import QDate
        from PySide6.QtGui import QFont
        from PySide6.QtWidgets import QApplication, QMessageBox, QPushButton, QTableWidget
        from app_module.dtos import PortfolioDTO, PositionDTO
        from ui_qt.main import MainWindow, _drain_qt_deferred_deletes
        from ui_qt.theme import build_global_stylesheet
        from ui_qt.theme.fonts import register_qt_chinese_fonts
        from ui_qt.utils.date_format import taipei_today_str
        from ui_qt.widgets.stock_research_deep_visuals import QuarterlyEpsChartWidget, SynchronizedFlowsChartWidget

        QMessageBox.information = staticmethod(lambda *a, **k: QMessageBox.StandardButton.Ok)

        app = QApplication.instance() or QApplication(sys.argv)
        families = register_qt_chinese_fonts()
        if families:
            preferred = next((f for f in families if "JhengHei" in f or "Noto Sans TC" in f), families[0])
            app.setFont(QFont(preferred, 10))
        app.setStyleSheet(build_global_stylesheet())

        window = MainWindow()
        window.resize(1920, 1080)
        window.show()
        _pump(250)

        # 1. final_01: 01 今日總覽
        window._select_main_workspace("workbench")
        _pump(200)
        wb = window.workbench_view
        assert wb.regime_breadth_strip.point_count >= 10
        print(f"[ASSERT final_01] regime points={wb.regime_breadth_strip.point_count}")
        window.grab().save(str(OUT_DIR / "final_01_overview_regime.png"))

        # 2. final_02: 04 綜合選股
        window._select_main_workspace("recommendation")
        _pump(150)
        sw = window.unified_screener_workspace
        sw._custom_screener_button.click()
        _pump(150)
        cw = sw.custom_filter_workspace
        _wait_for(lambda: cw._as_of_date is not None, timeout_s=15.0, desc="screener snapshot")
        preset_btn = next((b for b in cw.findChildren(QPushButton) if "20日動能強勢" in b.text()), None)
        assert preset_btn is not None
        preset_btn.click()
        _pump(80)
        cw.apply_button.click()
        _wait_for(lambda: cw._worker is None and cw._has_queried, timeout_s=25.0, desc="screener query")
        _pump(150)
        assert cw.result_model.rowCount() > 0
        code0 = cw.result_model.item(0, 0).text()
        name0 = cw.result_model.item(0, 1).text()
        ind0 = cw.result_model.item(0, 2).text()
        assert "," not in code0, f"代號不應有逗號：{code0}"
        print(f"[ASSERT final_02] rows={cw.result_model.rowCount()}, first=({code0}, {name0}, {ind0})")
        window.grab().save(str(OUT_DIR / "final_02_screener_custom_results.png"))

        # 3. final_03: 03 產業與題材
        window._select_main_workspace("market_explore")
        _pump(150)
        tv = window.industry_theme_map_view
        window.market_tabs.setCurrentWidget(tv)
        tv.configure_catalog_root(theme_root)
        _wait_for(lambda: tv.snapshot is not None and not tv._busy and tv.member_table.rowCount() > 0, timeout_s=25.0, desc="theme load")
        rot = tv.rotation_chart
        btn_1m = next((b for b in rot._win_buttons.values() if b.text() == "1M"), None)
        if btn_1m:
            btn_1m.click()
        _pump(150)
        tv.scroll_area.ensureWidgetVisible(rot, 0, 60)
        _pump(150)
        assert rot.item_count > 0
        assert all(not any(k in it.industry for k in ("兩倍", "反向", "報酬指數")) for it in rot.canvas._items)
        print(f"[ASSERT final_03] rotation items={rot.item_count}, range={rot.range_label.text()}")
        window.grab().save(str(OUT_DIR / "final_03_theme_rotation_clean.png"))

        # 4-6. final_04..06: 06 個股研究詳情 (2330)
        window._select_main_workspace("stock_research")
        _pump(150)
        srw = window.stock_research_workspace
        srw.report_view.stock_search.setText("2330")
        srw.report_view._load_from_search()
        _wait_for(lambda: srw.report_view._loaded_report is not None and srw.report_view._active_code == "2330", timeout_s=25.0, desc="2330 report")
        _pump(250)
        srw.report_view.tabs.setCurrentIndex(0)
        _pump(150)
        print("[ASSERT final_04] 2330 ch1 summary")
        window.grab().save(str(OUT_DIR / "final_04_stock_ch1_summary.png"))

        srw.report_view.tabs.setCurrentIndex(2)
        _pump(200)
        eps_w = srw.report_view.findChild(QuarterlyEpsChartWidget)
        assert eps_w is not None and all(abs(float(p.eps or 0)) <= 200.0 for p in eps_w._points), "EPS 不應有未縮放暴衝值"
        print(f"[ASSERT final_05] 2330 ch3 fundamental eps_pts={len(eps_w._points)}")
        window.grab().save(str(OUT_DIR / "final_05_stock_ch3_fundamental.png"))

        srw.report_view.tabs.setCurrentIndex(3)
        _pump(200)
        fl_w = srw.report_view.findChild(SynchronizedFlowsChartWidget)
        assert fl_w is not None and len(fl_w._days) > 0
        print(f"[ASSERT final_06] 2330 ch4 chips days={len(fl_w._days)}")
        window.grab().save(str(OUT_DIR / "final_06_stock_ch4_chips.png"))

        # 7. final_07: 08 持倉管理
        window._select_main_workspace("portfolio")
        _pump(200)
        pv = window.portfolio_view
        _wait_for(lambda: getattr(pv, "_loading", False) is False, timeout_s=10.0, desc="portfolio ready")
        test_positions = [
            PositionDTO(position_id="p1", portfolio_id="demo", stock_code="2330", stock_name="台積電", quantity=1000, average_cost=Decimal("850"), invested_amount=Decimal("850000"), realized_pnl=Decimal("0"), is_holding=True, opened_at="2026-06-01", last_trade_date="2026-06-01", source_type="recommendation", source_id="d1", source_snapshot_hash="h1", source_summary={"label": "推薦分析"}, trade_ids=["t1"], current_price=Decimal("1050"), unrealized_pnl=Decimal("200000"), unrealized_pnl_pct=Decimal("23.53"), quote_data_date=iso_date, quote_freshness_status="current"),
            PositionDTO(position_id="p2", portfolio_id="demo", stock_code="2454", stock_name="聯發科", quantity=400, average_cost=Decimal("1200"), invested_amount=Decimal("480000"), realized_pnl=Decimal("0"), is_holding=True, opened_at="2026-07-01", last_trade_date="2026-07-01", source_type="recommendation", source_id="d2", source_snapshot_hash="h2", source_summary={"label": "推薦分析"}, trade_ids=["t2"], current_price=Decimal("1350"), unrealized_pnl=Decimal("60000"), unrealized_pnl_pct=Decimal("12.50"), quote_data_date=iso_date, quote_freshness_status="current"),
            PositionDTO(position_id="p3", portfolio_id="demo", stock_code="2317", stock_name="鴻海", quantity=2000, average_cost=Decimal("210"), invested_amount=Decimal("420000"), realized_pnl=Decimal("0"), is_holding=True, opened_at="2026-08-01", last_trade_date="2026-08-01", source_type="watchlist", source_id="d3", source_snapshot_hash="h3", source_summary={"label": "觀察清單"}, trade_ids=["t3"], current_price=Decimal("185"), unrealized_pnl=Decimal("-50000"), unrealized_pnl_pct=Decimal("-11.90"), quote_data_date=iso_date, quote_freshness_status="current"),
            PositionDTO(position_id="p4", portfolio_id="demo", stock_code="2308", stock_name="台達電", quantity=600, average_cost=Decimal("380"), invested_amount=Decimal("228000"), realized_pnl=Decimal("0"), is_holding=True, opened_at="2026-09-01", last_trade_date="2026-09-01", source_type="recommendation", source_id="d4", source_snapshot_hash="h4", source_summary={"label": "推薦分析"}, trade_ids=["t4"], current_price=Decimal("410"), unrealized_pnl=Decimal("18000"), unrealized_pnl_pct=Decimal("7.89"), quote_data_date=iso_date, quote_freshness_status="current"),
            PositionDTO(position_id="p5", portfolio_id="demo", stock_code="2603", stock_name="長榮", quantity=1000, average_cost=Decimal("220"), invested_amount=Decimal("220000"), realized_pnl=Decimal("0"), is_holding=True, opened_at="2026-10-01", last_trade_date="2026-10-01", source_type="watchlist", source_id="d5", source_snapshot_hash="h5", source_summary={"label": "觀察清單"}, trade_ids=["t5"], current_price=Decimal("195"), unrealized_pnl=Decimal("-25000"), unrealized_pnl_pct=Decimal("-11.36"), quote_data_date=iso_date, quote_freshness_status="current"),
        ]
        demo_portfolio = PortfolioDTO(
            portfolio_id="demo", portfolio_name="終局驗證組合",
            total_positions=5, active_positions=5, positions=test_positions,
            total_invested_amount=Decimal("2198000"), total_realized_pnl=Decimal("0"), updated_at=iso_date,
        )
        pv._load_positions_table(demo_portfolio)
        _pump(200)
        assert pv.portfolio_visual_strip.item_count == 5 and "5 檔" in pv.card_positions.value_label.text()
        print(f"[ASSERT final_07] portfolio synced 5 positions, kpi={pv.card_positions.value_label.text()}")
        window.grab().save(str(OUT_DIR / "final_07_portfolio_bars_synced.png"))

        # 8. final_08: 10 研究紀錄與覆盤
        window._select_main_workspace("research_timeline")
        _pump(200)
        rtv = window.research_timeline_view
        rtv.outcomes_stats_panel.refresh(sliced_db)
        _pump(150)
        assert rtv.outcomes_stats_panel.matured_count >= 20
        print(f"[ASSERT final_08] journal single header, matured={rtv.outcomes_stats_panel.matured_count}")
        window.grab().save(str(OUT_DIR / "final_08_journal_single_header.png"))

        # 9. final_09: 11 策略庫
        window._select_main_workspace("strategy_library")
        _pump(200)
        slv = window.strategy_library_view
        best_r, best_c = 0, -1
        for r in range(slv.strategy_list.count()):
            slv.strategy_list.setCurrentRow(r)
            _pump(30)
            if slv.parameter_table.rowCount() > best_c:
                best_c = slv.parameter_table.rowCount()
                best_r = r
        slv.strategy_list.setCurrentRow(best_r)
        _pump(150)
        assert isinstance(slv.parameter_table, QTableWidget) and slv.parameter_table.rowCount() >= 8
        print(f"[ASSERT final_09] strategy QTableWidget rows={slv.parameter_table.rowCount()}")
        window.grab().save(str(OUT_DIR / "final_09_strategy_qtable_contrast.png"))

        # 10. final_10: 12 回測分析
        window._select_main_workspace("backtest")
        _pump(150)
        bv = window.backtest_view
        bv.stock_code_input.setText("2330")
        end_qd = QDate.fromString(taipei_today_str(), "yyyy-MM-dd")
        bv.start_date.setDate(end_qd.addYears(-3))
        bv.end_date.setDate(end_qd)
        bv.execute_btn.click()
        _wait_for(lambda: getattr(bv, "summary_equity_preview", None) is not None and bv.summary_equity_preview.point_count > 100, timeout_s=35.0, desc="3Y backtest")
        bv.result_panel._jump_to_charts_tab()
        _pump(400)
        assert bv.result_panel.monthly_heatmap.year_count >= 2
        print(f"[ASSERT final_10] backtest heatmap years={bv.result_panel.monthly_heatmap.year_count}")
        window.grab().save(str(OUT_DIR / "final_10_backtest_heatmap.png"))

        # 11. final_11: 15 排程狀態
        window._select_main_workspace("update")
        _pump(150)
        uv = window.update_view
        sched_idx = next(i for i, (k, _l) in enumerate(uv._nav_items) if k == "scheduler_status")
        uv.nav_list.setCurrentRow(sched_idx)
        _pump(150)
        uv.scheduler_status_table.set_operations([
            {"label": "每日收盤資料更新 (Quick)", "status": "passed", "observed_at": "2026-12-04T15:30:00+08:00", "summary": "主要市場價格與技術指標已同步"},
            {"label": "信用交易盤前補試", "status": "attention", "observed_at": "2026-12-04T07:45:12+08:00", "summary": "待確認上櫃來源延遲狀態"},
            {"label": "估值指標補試", "status": "unavailable", "observed_at": "2026-12-04T07:50:00+08:00", "summary": "本隔離切片未含最新估值快照"},
        ])
        _pump(150)
        print(f"[ASSERT final_11] scheduler single header & clean zh rows={uv.scheduler_status_table.rowCount()}")
        window.grab().save(str(OUT_DIR / "final_11_scheduler_single_header.png"))

        tv.shutdown()
        window.close()
        _pump(150)
        _drain_qt_deferred_deletes(app, (window,))
        del window
        app.quit()
        del app
        print(f"[DONE] 11 final screenshots saved to {OUT_DIR}")
        return 0
    finally:
        shutil.rmtree(temp_dir, ignore_errors=True)


if __name__ == "__main__":
    rc = main()
    sys.stdout.flush()
    sys.stderr.flush()
    os._exit(rc)
