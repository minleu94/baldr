"""戰役 B 獨立截圖驗證腳本（唯讀切片 100 檔台股真實資料，離屏 1920x1080 產出 6 張圖）。"""
from __future__ import annotations

import csv
from dataclasses import fields
from datetime import datetime, timedelta, timezone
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
OUT_DIR = REPO_ROOT / "docs" / "ui_audit" / "screenshots_campaign_b"

STOCK_TABLES: tuple[tuple[str, tuple[str, ...]], ...] = (
    ("daily_prices", ("證券代號", "stock_code", "Code")),
    ("technical_indicators", ("證券代號", "stock_code", "Code")),
    ("fundamental_monthly_revenues", ("stock_code", "證券代號")),
    ("fundamental_statement_items", ("stock_code", "證券代號")),
    ("fundamental_valuation_metrics", ("stock_code", "證券代號")),
    ("institutional_flows", ("stock_code", "證券代號")),
    ("credit_transactions", ("stock_code", "證券代號")),
    ("company_master", ("stock_code", "證券代號")),
)


def _prepare_isolated_slice(temp_dir: Path) -> tuple[Path, str, list[tuple[str, str]]]:
    """以唯讀模式從正式 twstock.db 萃取 100 檔活躍台股近 1 年資料與產業指數。"""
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
        # 選取最新日期有成交的 100 檔股票（含 2330, 2317, 2454 等）
        latest_row = src.execute('SELECT MAX("日期") FROM daily_prices').fetchone()
        latest_date = str(latest_row[0]) if latest_row and latest_row[0] else ""
        if not latest_date:
            raise RuntimeError("正式 daily_prices 無資料")

        picked = [
            str(r[0])
            for r in src.execute(
                'SELECT DISTINCT "證券代號" FROM daily_prices WHERE "日期" = ? '
                'AND LENGTH(TRIM("證券代號")) = 4 ORDER BY "成交金額" DESC LIMIT 100',
                (latest_date,),
            ).fetchall()
        ]
        if len(picked) < 50:
            raise RuntimeError(f"活躍股票不足 50 檔：{len(picked)}")

        # 計算約 1 年前日期（字串比較）
        norm = latest_date.replace("-", "")
        dt = datetime.strptime(norm, "%Y%m%d")
        cutoff_iso = (dt - timedelta(days=400)).strftime("%Y-%m-%d")
        cutoff_compact = (dt - timedelta(days=400)).strftime("%Y%m%d")

        ph_stocks = ",".join("?" for _ in picked)
        for table, code_cols in STOCK_TABLES:
            ddl = existing_tables.get(table)
            if not ddl:
                continue
            dst.execute(ddl)
            cols = [r[1] for r in src.execute(f'PRAGMA table_info("{table}")').fetchall()]
            code_col = next((c for c in code_cols if c in cols), None)
            if code_col is None:
                continue
            date_col = next((c for c in ("日期", "date", "trade_date", "year_month") if c in cols), None)
            if date_col and table in ("daily_prices", "technical_indicators", "institutional_flows", "credit_transactions"):
                cutoff = cutoff_iso if "-" in latest_date else cutoff_compact
                sql = f'SELECT * FROM "{table}" WHERE "{code_col}" IN ({ph_stocks}) AND "{date_col}" >= ?'
                rows = src.execute(sql, (*picked, cutoff)).fetchall()
            else:
                sql = f'SELECT * FROM "{table}" WHERE "{code_col}" IN ({ph_stocks})'
                rows = src.execute(sql, tuple(picked)).fetchall()
            if rows:
                placeholders = ",".join("?" for _ in cols)
                dst.executemany(f'INSERT INTO "{table}" VALUES ({placeholders})', rows)
            print(f"[SLICE] {table}: {len(rows)} rows")

        # 複製近 1.5 年 industry_indices 供產業輪動多期間圖表使用
        if "industry_indices" in existing_tables:
            dst.execute(existing_tables["industry_indices"])
            ind_cols = [r[1] for r in src.execute('PRAGMA table_info("industry_indices")').fetchall()]
            d_col = next((c for c in ("日期", "date", "trade_date") if c in ind_cols), None)
            if d_col:
                ind_cutoff = (dt - timedelta(days=560)).strftime("%Y-%m-%d")
                ind_rows = src.execute(
                    f'SELECT * FROM industry_indices WHERE "{d_col}" >= ?',
                    (ind_cutoff,),
                ).fetchall()
            else:
                ind_rows = src.execute("SELECT * FROM industry_indices").fetchall()
            if ind_rows:
                placeholders = ",".join("?" for _ in ind_cols)
                dst.executemany(f'INSERT INTO industry_indices VALUES ({placeholders})', ind_rows)
            print(f"[SLICE] industry_indices: {len(ind_rows)} rows")

        # 取得代號與名稱
        stock_names: list[tuple[str, str]] = []
        if "company_master" in existing_tables:
            cm_cols = [r[1] for r in dst.execute('PRAGMA table_info("company_master")').fetchall()]
            sc = "stock_code" if "stock_code" in cm_cols else "證券代號"
            nc = next((c for c in ("stock_name", "公司簡稱", "證券名稱", "name") if c in cm_cols), None)
            if nc:
                name_map = {
                    str(r[0]): str(r[1] or r[0])
                    for r in dst.execute(f'SELECT "{sc}", "{nc}" FROM company_master').fetchall()
                }
                stock_names = [(code, name_map.get(code, code)) for code in picked]
        if not stock_names:
            stock_names = [(code, code) for code in picked]
        dst.commit()
    finally:
        src.close()
        dst.close()

    iso_date = f"{norm[:4]}-{norm[4:6]}-{norm[6:8]}" if len(norm) == 8 else latest_date
    return dst_db, iso_date, stock_names


def _prepare_theme_snapshot_root(temp_dir: Path, sliced_db: Path, iso_date: str, stocks: list[tuple[str, str]]) -> Path:
    """用真實切片的 daily_prices 建構合法的 baldr.theme_research_snapshot.v1 版本庫。"""
    from decision_module.industry_theme_map import ThemeMappingRow

    theme_root = temp_dir / "theme_research"
    ver_dir = theme_root / f"snapshot_{iso_date}"
    ver_dir.mkdir(parents=True, exist_ok=True)

    prices_db = ver_dir / "prices.db"
    shutil.copy2(sliced_db, prices_db)

    chains = [
        ("半導體供應鏈", "AI 晶圓與先進封裝"),
        ("AI 伺服器鏈", "高速運算與散熱"),
        ("網通光通訊", "800G 光收發模組"),
        ("金融權值", "大型金控與銀行"),
        ("電動車與綠能", "電源管理與儲能"),
    ]
    mapping_path = ver_dir / "mapping.csv"
    field_names = [f.name for f in fields(ThemeMappingRow)]
    with mapping_path.open("w", encoding="utf-8-sig", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=field_names)
        writer.writeheader()
        for idx, (code, name) in enumerate(stocks[:50]):
            chain_name, theme_name = chains[idx % len(chains)]
            row = {fn: "" for fn in field_names}
            row.update({
                "chain_name": chain_name,
                "theme_name": theme_name,
                "stock_id": code,
                "stock_name": name,
                "market_type": "twse",
                "snapshot_date": iso_date,
                "available_date": iso_date,
            })
            writer.writerow(row)

    manifest = {
        "schema": "baldr.theme_research_snapshot.v1",
        "data_date": iso_date,
        "saved_completed_at": "2026-01-01T00:00:00+08:00",
        "mapping": {
            "path": "mapping.csv",
            "sha256": sha256(mapping_path.read_bytes()).hexdigest(),
        },
        "prices": {
            "path": "prices.db",
            "sha256": sha256(prices_db.read_bytes()).hexdigest(),
        },
    }
    (ver_dir / "theme-manifest.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    return theme_root


def _pump(ms: int = 80) -> None:
    from PySide6.QtCore import QCoreApplication
    deadline = time.monotonic() + ms / 1000.0
    while time.monotonic() < deadline:
        QCoreApplication.processEvents()
        time.sleep(0.01)


def _wait_for(predicate, timeout_s: float = 25.0, desc: str = "condition") -> None:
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
    temp_dir = Path(tempfile.mkdtemp(prefix="baldr_campaign_b_"))
    try:
        sliced_db, iso_date, stocks = _prepare_isolated_slice(temp_dir)
        theme_root = _prepare_theme_snapshot_root(temp_dir, sliced_db, iso_date, stocks)
        print(f"[DATA_SOURCE] REAL_100_STOCKS_SLICE ({iso_date}) -> {sliced_db}")

        os.environ["DATA_ROOT"] = str(temp_dir)
        os.environ["BALDR_TWSTOCK_DB_PATH"] = str(sliced_db)

        from PySide6.QtGui import QFont
        from PySide6.QtWidgets import QApplication, QPushButton
        from ui_qt.main import MainWindow, _drain_qt_deferred_deletes
        from ui_qt.theme import build_global_stylesheet
        from ui_qt.theme.fonts import register_qt_chinese_fonts
        from ui_qt.views.industry_theme_map_view import IndustryThemeMapView
        from ui_qt.views.unified_screener_workspace import UnifiedScreenerWorkspace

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

        # 1. cb_01: 04 綜合選股 -> 每日推薦
        window._select_main_workspace("recommendation")
        _pump(200)
        screener_ws = window.unified_screener_workspace
        assert isinstance(screener_ws, UnifiedScreenerWorkspace) and screener_ws.result_pages.isVisible(), (
            f"Expected visible UnifiedScreenerWorkspace, got {type(screener_ws).__name__}"
        )
        screener_ws._daily_list_button.click()
        _pump(200)
        assert screener_ws.result_pages.currentWidget() is screener_ws.daily_list
        print("[ASSERT cb_01] 04 綜合選股 -> 每日推薦 OK")
        window.grab().save(str(OUT_DIR / "cb_01_screener_daily.png"))

        # 2. cb_02: 04 綜合選股 -> 自訂篩選（四維條件積木 + 一鍵範本 + 雙層漏斗 + 結果表）
        screener_ws._custom_screener_button.click()
        _pump(200)
        custom_ws = screener_ws.custom_filter_workspace
        assert screener_ws.result_pages.currentWidget() is custom_ws
        _wait_for(lambda: custom_ws._as_of_date is not None, timeout_s=15.0, desc="auto snapshot date")
        # 點擊「20日動能強勢」或「營收成長＋法人買超」範本
        preset_btn = next(
            (b for b in custom_ws.findChildren(QPushButton) if "20日動能強勢" in b.text()),
            None,
        )
        assert preset_btn is not None, "找不到 20日動能強勢 範本按鈕"
        preset_btn.click()
        _pump(80)
        assert custom_ws._is_dirty, "套用範本後應進入草稿態，不可自動查詢"
        custom_ws.apply_button.click()
        _wait_for(
            lambda: custom_ws._worker is None and custom_ws._has_queried and not custom_ws.loading_bar.isVisible(),
            timeout_s=25.0,
            desc="custom screener preset query",
        )
        _pump(150)
        assert custom_ws.result_model.rowCount() > 0, "cb_02 結果表列數應 > 0"
        assert len(custom_ws.funnel_widget._steps) > 0, "cb_02 漏斗階段數應 > 0"
        print(
            f"[ASSERT cb_02] snapshot={custom_ws._as_of_date}, rows={custom_ws.result_model.rowCount()}, "
            f"funnel_steps={len(custom_ws.funnel_widget._steps)}"
        )
        window.grab().save(str(OUT_DIR / "cb_02_screener_custom_4dim.png"))

        # 3. cb_03: 04 綜合選股 -> 草稿態提示（修改條件但不重算）
        pe_row = custom_ws._criteria_rows.get("pe")
        assert pe_row is not None, "找不到 pe 條件列"
        pe_row.checkbox.setChecked(True)
        _pump(120)
        assert custom_ws._is_dirty is True
        assert "尚未重算" in custom_ws.apply_button.text()
        assert custom_ws.dirty_banner.isVisible() is True
        assert custom_ws.result_model.rowCount() > 0, "草稿態應保留上次查詢結果"
        print("[ASSERT cb_03] dirty_banner visible & apply_button warning OK")
        window.grab().save(str(OUT_DIR / "cb_03_screener_dirty_draft.png"))

        # 4. cb_04: 04 綜合選股 -> 條件歸零與瓶頸條件高亮
        rsi_row = custom_ws._criteria_rows.get("rsi14")
        assert rsi_row is not None, "找不到 rsi14 條件列"
        rsi_row.checkbox.setChecked(True)
        assert rsi_row.val_spin is not None and rsi_row.max_spin is not None
        rsi_row.val_spin.setValue(99.0)
        rsi_row.max_spin.setValue(100.0)
        _pump(80)
        custom_ws.apply_button.click()
        _wait_for(
            lambda: custom_ws._worker is None and not custom_ws._is_dirty and not custom_ws.loading_bar.isVisible(),
            timeout_s=25.0,
            desc="zero-bottleneck query",
        )
        _pump(150)
        assert custom_ws.result_model.rowCount() == 0, "cb_04 應為 0 檔"
        assert len(custom_ws.funnel_widget._steps) > 0
        assert any(s.surviving_count == 0 and s.is_bottleneck for s in custom_ws.funnel_widget._steps), "應有篩除至 0 檔的瓶頸條件"
        print("[ASSERT cb_04] 0 檔瓶頸高亮 OK")
        window.grab().save(str(OUT_DIR / "cb_04_screener_zero_bottleneck.png"))

        # 5. cb_05: 03 產業與題材 -> 零摩擦自動載入與 2A/2B 展開
        window._select_main_workspace("market_explore")
        _pump(150)
        theme_view = window.industry_theme_map_view
        window.market_tabs.setCurrentWidget(theme_view)
        _pump(200)
        assert isinstance(theme_view, IndustryThemeMapView) and theme_view.isVisible(), (
            f"Expected visible IndustryThemeMapView, got {type(theme_view).__name__}"
        )
        theme_view.configure_catalog_root(theme_root)
        _wait_for(
            lambda: theme_view.snapshot is not None and not theme_view._busy and theme_view.member_table.rowCount() > 0,
            timeout_s=25.0,
            desc="theme snapshot auto-load",
        )
        _pump(200)
        assert theme_view.theme_filter.currentIndex() > 0, "應自動選中首選題材"
        assert not theme_view.observations_group.isHidden(), "2A/2B 應已展開"
        assert not theme_view.ranking_group.isHidden()
        assert theme_view.member_table.rowCount() > 0, "2B 成分股表應有資料"
        print(
            f"[ASSERT cb_05] theme={theme_view.theme_filter.currentText()}, "
            f"members={theme_view.member_table.rowCount()}"
        )
        window.grab().save(str(OUT_DIR / "cb_05_theme_map_autoload_2a2b.png"))

        # 6. cb_06: 03 產業與題材 -> 1M 產業輪動長條圖與強弱對比
        rot = theme_view.rotation_chart
        btn_1m = next((b for b in rot._win_buttons.values() if b.text() == "1M"), None)
        assert btn_1m is not None
        btn_1m.click()
        _pump(150)
        theme_view.scroll_area.ensureWidgetVisible(rot, 0, 60)
        _pump(150)
        assert rot.item_count > 0, "產業輪動圖表資料應 > 0"
        print(f"[ASSERT cb_06] rotation_chart 1M rows={rot.item_count}")
        window.grab().save(str(OUT_DIR / "cb_06_theme_map_rotation_1m.png"))

        theme_view.shutdown()
        window.close()
        _pump(150)
        _drain_qt_deferred_deletes(app, (window,))
        del window
        app.quit()
        del app
        print(f"[DONE] 6 screenshots saved to {OUT_DIR}")
        sys.stdout.flush()
        return 0
    finally:
        shutil.rmtree(temp_dir, ignore_errors=True)


if __name__ == "__main__":
    rc = main()
    sys.stdout.flush()
    sys.stderr.flush()
    os._exit(rc)
