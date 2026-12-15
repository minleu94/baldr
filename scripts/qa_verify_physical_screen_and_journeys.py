"""實體 Windows DPI 顯示驗證、17 條路由幾何檢查、跨頁旅程與切頁效能腳本。

硬性規範：
1. 強制使用 `QT_QPA_PLATFORM=windows`（不可使用 `offscreen`）。
2. 嚴禁設定 `QT_SCALE_FACTOR`，並於啟動後斷言環境變數不存在。
3. 使用隔離暫存目錄（PROFILE=test）與只讀模式（mode=ro + PRAGMA query_only=ON）
   抽取正式資料庫之 6 檔代表股子集；若預設資料庫不存在，標記並建立隔離合成樣本。
4. 超出實體螢幕 geometry / availableGeometry 的目標視窗尺寸，必須誠實記錄為
   `status: "os_hardware_constrained"`，不得靜默略過或偽造模擬成功。
"""

from __future__ import annotations

import argparse
from contextlib import closing
import ctypes
from datetime import date, datetime, timezone
from decimal import Decimal
import html
import json
import logging
import math
import os
from pathlib import Path
import shutil
import sqlite3
import sys
import tempfile
import time
import types
from typing import Any

# 必須在匯入 PySide6 之前鎖定原生 Windows 平台外掛且禁用假縮放因子
if os.environ.get("QT_SCALE_FACTOR"):
    raise RuntimeError("嚴禁於執行本實體螢幕驗證腳本前設定 QT_SCALE_FACTOR")
os.environ["QT_QPA_PLATFORM"] = "windows"
assert os.environ.get("QT_QPA_PLATFORM") == "windows"
assert not os.getenv("QT_SCALE_FACTOR"), "QT_SCALE_FACTOR 必須為未設定狀態"

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

import pandas as pd
from PySide6.QtCore import QEvent, QObject, QPoint, QRect
from PySide6.QtWidgets import QAbstractButton, QApplication, QLabel, QWidget

from app_module.application_bootstrap import _PORTABLE_KEYS
from app_module.dtos import PortfolioDTO, PositionDTO
from app_module.theme_daily_service import (
    ThemeDailyReport,
    ThemeDailyRow,
    ThemeMetricCoverage,
)
from app_module.theme_research_snapshot import ThemeResearchSnapshot
from decision_module.industry_theme_map import ThemeMappingRow
from ui_qt.main import MainWindow, _drain_qt_deferred_deletes
from ui_qt.main_window_coordinator import PRODUCT_ROUTES
from ui_qt.workers.task_worker import running_task_workers


DEFAULT_SOURCE_DB = Path("F:/Min/Python/Project/FA_Data/sqlite/twstock.db")
SAMPLE_STOCK_CODES = ("2330", "2317", "2454", "2881", "0050", "2603")
DEFAULT_SIZES = "960x680,1024x710,1280x720,1366x768,1440x900,1920x1080"


class _PaintProbe(QObject):
    """統計單次切頁期間視窗實際收到的 Paint 事件次數與首次繪製延遲。"""

    def __init__(self, target: QWidget) -> None:
        super().__init__(target)
        self._target = target
        self.paint_count = 0
        self.first_paint_ms: float | None = None
        self._armed_at: float | None = None

    def arm(self) -> None:
        self.paint_count = 0
        self.first_paint_ms = None
        self._armed_at = time.perf_counter()

    def eventFilter(self, watched: QObject, event: QEvent) -> bool:
        if event.type() == QEvent.Type.Paint and self._armed_at is not None:
            self.paint_count += 1
            if self.first_paint_ms is None:
                self.first_paint_ms = (time.perf_counter() - self._armed_at) * 1000.0
        return False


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
    weight = rank - low
    return ordered[low] * (1.0 - weight) + ordered[high] * weight


def _get_dpi_for_window(hwnd: int) -> int | None:
    if not sys.platform.startswith("win"):
        return None
    try:
        user32 = getattr(ctypes, "windll", None)
        if user32 is None:
            return None
        return int(user32.user32.GetDpiForWindow(int(hwnd)))
    except Exception:
        return None


def _build_readonly_subset_db(source_db: Path, dest_db: Path) -> dict[str, Any]:
    """以唯讀 URI 與 query_only=ON 從正式庫抽取 6 檔股票至隔離 SQLite。"""
    dest_db.parent.mkdir(parents=True, exist_ok=True)
    if source_db.exists():
        uri = source_db.resolve().as_uri() + "?mode=ro"
        with closing(sqlite3.connect(uri, uri=True, timeout=5.0)) as src_conn, closing(
            sqlite3.connect(dest_db)
        ) as dst_conn:
            src_conn.execute("PRAGMA query_only=ON")
            tables = [
                row
                for row in src_conn.execute(
                    "SELECT name, sql FROM sqlite_master WHERE type='table' AND sql IS NOT NULL"
                ).fetchall()
                if not str(row[0]).startswith("sqlite_")
            ]
            placeholders = ",".join("?" for _ in SAMPLE_STOCK_CODES)
            copied_counts: dict[str, int] = {}
            for table_name, create_sql in tables:
                dst_conn.execute(create_sql)
                cols = [
                    str(col[1])
                    for col in src_conn.execute(f'PRAGMA table_info("{table_name}")').fetchall()
                ]
                stock_col = next(
                    (c for c in ("stock_code", "證券代號", "stock_id", "symbol") if c in cols),
                    None,
                )
                if stock_col is not None:
                    query = (
                        f'SELECT * FROM "{table_name}" '
                        f'WHERE "{stock_col}" IN ({placeholders})'
                    )
                    rows = src_conn.execute(query, SAMPLE_STOCK_CODES).fetchall()
                else:
                    query = f'SELECT * FROM "{table_name}" LIMIT 120'
                    rows = src_conn.execute(query).fetchall()
                if rows:
                    q_marks = ",".join("?" for _ in cols)
                    dst_conn.executemany(
                        f'INSERT INTO "{table_name}" VALUES ({q_marks})',
                        rows,
                    )
                copied_counts[table_name] = len(rows)
            dst_conn.commit()
        return {
            "mode": "readonly_subset_copy",
            "source_db": str(source_db),
            "sample_stocks": list(SAMPLE_STOCK_CODES),
            "table_row_counts": copied_counts,
        }

    # 若未掛載正式資料庫，建立隔離合成 6 檔 SQLite 讓畫面驗證仍可運行並誠實標註
    with closing(sqlite3.connect(dest_db)) as conn:
        conn.execute(
            """
            CREATE TABLE daily_prices (
                證券代號 TEXT,
                證券名稱 TEXT,
                日期 TEXT,
                開盤價 REAL,
                最高價 REAL,
                最低價 REAL,
                收盤價 REAL,
                成交股數 REAL,
                本益比 REAL
            )
            """
        )
        conn.execute(
            """
            CREATE TABLE institutional_flows (
                stock_code TEXT,
                decision_date TEXT,
                foreign_investor_net REAL,
                investment_trust_net REAL,
                dealer_net REAL,
                quality TEXT,
                available_date TEXT
            )
            """
        )
        names = {
            "2330": "台積電",
            "2317": "鴻海",
            "2454": "聯發科",
            "2881": "富邦金",
            "0050": "元大台灣50",
            "2603": "長榮",
        }
        for idx, code in enumerate(SAMPLE_STOCK_CODES):
            base = 100.0 + idx * 150.0
            conn.execute(
                "INSERT INTO daily_prices VALUES (?,?,?,?,?,?,?,?,?)",
                (code, names[code], "20251210", base, base + 5, base - 3, base + 2, 18000000, 18.5),
            )
            conn.execute(
                "INSERT INTO institutional_flows VALUES (?,?,?,?,?,?,?)",
                (code, "2025-12-10", 3500000, 800000, -120000, "complete", "2025-12-10"),
            )
        conn.commit()
    return {
        "mode": "synthetic_fallback",
        "source_db": str(source_db),
        "sample_stocks": list(SAMPLE_STOCK_CODES),
    }


def _configure_isolated_env(temp_root: Path, source_db: Path) -> tuple[dict[str, str | None], dict[str, Any]]:
    backup: dict[str, str | None] = {key: os.environ.get(key) for key in _PORTABLE_KEYS}
    for key in _PORTABLE_KEYS:
        os.environ.pop(key, None)

    data_root = temp_root / "data"
    output_root = temp_root / "output"
    personal = temp_root / "personal"
    for d in (
        data_root,
        output_root,
        personal,
        data_root / "_test" / "meta_data",
        data_root / "_test" / "sqlite",
        data_root / "meta_data",
        data_root / "sqlite",
        output_root / "_test" / "theme_research_snapshots",
    ):
        d.mkdir(parents=True, exist_ok=True)

    dest_db = data_root / "_test" / "sqlite" / "twstock.db"
    db_info = _build_readonly_subset_db(source_db, dest_db)
    shutil.copy2(dest_db, data_root / "sqlite" / "twstock.db")

    companies_csv = (
        "stock_id,stock_name,industry_category\n"
        "2330,台積電,半導體業\n"
        "2317,鴻海,電子代工\n"
        "2454,聯發科,半導體業\n"
        "2881,富邦金,金融保險\n"
        "0050,元大台灣50,ETF\n"
        "2603,長榮,航運業\n"
    )
    (data_root / "_test" / "meta_data" / "companies.csv").write_text(companies_csv, encoding="utf-8-sig")
    (data_root / "meta_data" / "companies.csv").write_text(companies_csv, encoding="utf-8-sig")

    watchlist_src = temp_root / "watchlist.json"
    watchlist_src.write_text(
        json.dumps(
            {
                "version": 1,
                "name": "isolated_qa",
                "description": "",
                "created_at": "2025-12-10T00:00:00+08:00",
                "updated_at": "2025-12-10T00:00:00+08:00",
                "items": [],
            }
        ),
        encoding="utf-8",
    )

    env_updates = {
        "PROFILE": "test",
        "DATA_ROOT": str(data_root),
        "OUTPUT_ROOT": str(output_root),
        "PERSONAL_DATA_ROOT": str(personal),
        "PERSONAL_WATCHLIST_SOURCE": str(watchlist_src),
        "PERSONAL_JOURNAL_ROOT": str(personal),
        "PERSONAL_JOURNAL_MODE": "personal",
        "PERSONAL_STORE_ROOT": str(personal),
        "PERSONAL_STORE_MODE": "personal",
        "BALDR_CONFIG": str(temp_root / "settings.json"),
        "RUNTIME_STATE_ROOT": str(temp_root / "runtime"),
        "RESEARCH_STATE_ROOT": str(temp_root / "research"),
        "OFFICIAL_CALENDAR_CACHE_PATH": str(temp_root / "calendar"),
        "TWSTOCK_DB_PATH": str(dest_db),
    }
    for k, v in env_updates.items():
        os.environ[k] = v
    return backup, db_info


def _restore_env(backup: dict[str, str | None], temp_root: Path) -> None:
    for k in _PORTABLE_KEYS:
        os.environ.pop(k, None)
    for k, v in backup.items():
        if v is not None:
            os.environ[k] = v
    root_resolved = temp_root.resolve()
    for logger in (logging.getLogger(), *logging.Logger.manager.loggerDict.values()):
        if not isinstance(logger, logging.Logger):
            continue
        for handler in list(logger.handlers):
            base = getattr(handler, "baseFilename", None)
            if not base:
                continue
            try:
                Path(base).resolve().relative_to(root_resolved)
            except ValueError:
                continue
            logger.removeHandler(handler)
            try:
                handler.close()
            except OSError:
                pass


def _drain(app: QApplication, rounds: int = 8, wait_ms: int = 15) -> None:
    for _ in range(rounds):
        app.processEvents()
        time.sleep(wait_ms / 1000.0)
        app.processEvents()


def _wait_workers_idle(app: QApplication, timeout_s: float = 8.0) -> None:
    deadline = time.monotonic() + timeout_s
    while time.monotonic() < deadline:
        app.processEvents()
        if running_task_workers() == ():
            return
        time.sleep(0.02)


def _check_geometry(window: MainWindow, screen) -> dict[str, Any]:
    """檢查目前視窗與所有可見元件無負尺寸、無按鈕/標題重疊，且框架落於螢幕內。"""
    screen_rect = screen.geometry()
    avail_rect = screen.availableGeometry()
    frame_rect = window.frameGeometry()

    negative_widgets: list[dict[str, Any]] = []
    controls: list[tuple[QWidget, QRect, str]] = []

    for widget in window.findChildren(QWidget):
        if not widget.isVisible():
            continue
        rect = widget.rect()
        if rect.width() < 0 or rect.height() < 0:
            negative_widgets.append(
                {
                    "name": widget.objectName() or type(widget).__name__,
                    "width": rect.width(),
                    "height": rect.height(),
                }
            )
            continue
        if rect.width() <= 0 or rect.height() <= 0:
            continue
        is_primary_btn = isinstance(widget, QAbstractButton) and bool(widget.text().strip())
        is_header_label = (
            isinstance(widget, QLabel)
            and bool(widget.text().strip())
            and (
                "Header" in (widget.objectName() or "")
                or "Title" in (widget.objectName() or "")
                or widget.font().bold()
            )
        )
        if is_primary_btn or is_header_label:
            top_left = widget.mapTo(window, QPoint(0, 0))
            win_rect = QRect(top_left.x(), top_left.y(), rect.width(), rect.height())
            controls.append((widget, win_rect, widget.objectName() or type(widget).__name__))

    overlaps: list[dict[str, Any]] = []
    for idx, (w_a, rect_a, name_a) in enumerate(controls):
        for w_b, rect_b, name_b in controls[idx + 1 :]:
            if w_a.isAncestorOf(w_b) or w_b.isAncestorOf(w_a):
                continue
            inter = rect_a.intersected(rect_b)
            if inter.isValid() and inter.width() > 2 and inter.height() > 2:
                overlaps.append(
                    {
                        "a": name_a,
                        "b": name_b,
                        "intersection": [inter.x(), inter.y(), inter.width(), inter.height()],
                    }
                )

    inside_screen = (
        frame_rect.left() >= screen_rect.left() - 8
        and frame_rect.top() >= screen_rect.top() - 8
        and frame_rect.right() <= screen_rect.right() + 8
        and frame_rect.bottom() <= screen_rect.bottom() + 8
    )

    return {
        "negative_widgets": negative_widgets[:10],
        "overlapping_controls": overlaps[:10],
        "inside_screen": inside_screen,
        "frame_geometry": [frame_rect.x(), frame_rect.y(), frame_rect.width(), frame_rect.height()],
        "screen_geometry": [screen_rect.x(), screen_rect.y(), screen_rect.width(), screen_rect.height()],
        "available_geometry": [avail_rect.x(), avail_rect.y(), avail_rect.width(), avail_rect.height()],
        "passed": (len(negative_widgets) == 0 and len(overlaps) == 0 and inside_screen),
    }


def _capture_window_png(window: MainWindow, screen, out_path: Path) -> dict[str, Any]:
    out_path.parent.mkdir(parents=True, exist_ok=True)
    window.repaint()
    QApplication.processEvents()
    dpr = float(screen.devicePixelRatio())
    pixmap = screen.grabWindow(int(window.winId()))
    saved = pixmap.save(str(out_path), "PNG")
    expected_w = round(window.width() * dpr)
    expected_h = round(window.height() * dpr)
    actual_w = pixmap.width()
    actual_h = pixmap.height()
    dpr_match = abs(actual_w - expected_w) <= 4 and abs(actual_h - expected_h) <= 4
    return {
        "path": str(out_path),
        "saved": bool(saved),
        "window_logical_size": [window.width(), window.height()],
        "dpr": dpr,
        "expected_pixels": [expected_w, expected_h],
        "actual_pixels": [actual_w, actual_h],
        "dpr_match": dpr_match,
    }


def _seed_sample_theme_snapshot(window: MainWindow) -> None:
    row = ThemeDailyRow(
        theme_id="theme_ai",
        theme_name="AI",
        supply_chain="科技鏈",
        stock_count=1,
        median_return_pct=Decimal("2.5"),
        mean_return_pct=Decimal("2.5"),
        positive_ratio=Decimal("1.0"),
        total_turnover_ntd=Decimal("5000000000"),
        mean_turnover_ratio=Decimal("1.5"),
        top_contributors=("2330",),
        coverage=ThemeMetricCoverage(1, 1, 1, 1),
    )
    report = ThemeDailyReport(
        data_date=date(2025, 12, 10),
        period="1d",
        lookback_days=20,
        mapping_snapshot_date="2025-12-10",
        rows=(row,),
        member_total_count=1,
        mapped_stock_count=1,
        unmapped_stock_count=0,
    )
    mapping = (
        ThemeMappingRow(
            stock_id="2330",
            stock_name="台積電",
            theme_id="theme_ai",
            theme_name="AI",
            supply_chain="科技鏈",
            sub_theme="先進製程",
            snapshot_date="2025-12-10",
        ),
    )
    snap = ThemeResearchSnapshot(
        schema="baldr.theme_research_snapshot.v1",
        identity_sha256="qa_phys_theme_snap_sha256_001",
        data_date=date(2025, 12, 10),
        period="1d",
        lookback_days=20,
        saved_completed_at=datetime(2025, 12, 10, 8, 30, tzinfo=timezone.utc),
        source_manifest_path=Path("qa-theme-manifest.json"),
        report=report,
        mapping=mapping,
        member_prices={"2330": []},
    )
    window.industry_theme_map_view.set_snapshot(snap)


def _seed_sample_portfolio_for_journey(window: MainWindow) -> None:
    pv = window.portfolio_view
    window.product_shell.activate_route("positions", preserve_view_state=True)
    pos = PositionDTO(
        position_id="qa_phys_pos_2330",
        portfolio_id="default",
        stock_code="2330",
        stock_name="台積電",
        quantity=500.0,
        average_cost=980.0,
        invested_amount=490000.0,
        opened_at="2025-11-12",
        last_trade_date="2025-11-12",
        current_price=1040.0,
        unrealized_pnl=30000.0,
        unrealized_pnl_pct=0.0612,
        quote_data_date="2025-12-10",
        quote_freshness_status="current",
    )
    portfolio = PortfolioDTO(
        portfolio_id="default",
        portfolio_name="預設持倉",
        total_positions=1,
        active_positions=1,
        positions=[pos],
        total_invested_amount=pos.invested_amount,
    )
    pv._last_portfolio_dto = portfolio
    pv._load_positions_table(portfolio)
    pv._activate_v2_section("positions", account="manual", preferred_tab="holdings", defer_sync=True)
    pv.positions_table.selectRow(0)
    pv._on_position_selected(pv.positions_model.index(0, 0))


def _run_cross_page_journeys(
    app: QApplication,
    window: MainWindow,
    screen,
    journey_dir: Path,
) -> list[dict[str, Any]]:
    results: list[dict[str, Any]] = []

    # 1. themes -> stock_research -> flow -> return
    _seed_sample_theme_snapshot(window)
    window.product_shell.activate_route("themes")
    _drain(app)
    theme = window.industry_theme_map_view
    theme.chain_filter.setCurrentIndex(theme.chain_filter.findData("科技鏈"))
    theme.theme_filter.setCurrentIndex(theme.theme_filter.findText("AI"))
    theme.quick_nav_members_button.click()
    theme.member_view_combo.setCurrentIndex(theme.member_view_combo.findData("table"))
    theme.member_table.setCurrentCell(0, 0)
    _drain(app)
    theme.open_member_button.click()
    _drain(app)
    step_research = _capture_window_png(window, screen, journey_dir / "j1_themes_to_research.png")

    report = window.stock_research_workspace.report_view
    if report.source_broker_button.isEnabled():
        report.source_broker_button.click()
        _drain(app)
    step_flow = _capture_window_png(window, screen, journey_dir / "j1_research_to_flow.png")
    if window.smart_money_flow.return_source_button.isEnabled():
        window.smart_money_flow.return_source_button.click()
        _drain(app)
    window.stock_research_workspace.workspace_return_button.click()
    _drain(app)
    step_return = _capture_window_png(window, screen, journey_dir / "j1_return_themes.png")
    results.append(
        {
            "journey": "themes -> research -> flow -> return",
            "returned_to_themes": window.market_tabs.currentWidget() is theme,
            "captures": [step_research, step_flow, step_return],
        }
    )

    # 2. portfolio -> flow -> return
    _seed_sample_portfolio_for_journey(window)
    window.product_shell.activate_route("positions", preserve_view_state=True)
    _drain(app)
    pv = window.portfolio_view
    if pv.inspector_broker_research_btn.isEnabled():
        pv.inspector_broker_research_btn.click()
        _drain(app)
    step_p_flow = _capture_window_png(window, screen, journey_dir / "j2_portfolio_to_flow.png")
    if window.smart_money_flow.return_source_button.isEnabled():
        window.smart_money_flow.return_source_button.click()
        _drain(app)
    step_p_ret = _capture_window_png(window, screen, journey_dir / "j2_return_portfolio.png")
    results.append(
        {
            "journey": "portfolio -> flow -> return",
            "returned_to_portfolio": window.workspace_stack.currentWidget() is pv,
            "captures": [step_p_flow, step_p_ret],
        }
    )

    # 3. strategies -> backtests -> performance
    window.product_shell.activate_route("strategies")
    _drain(app)
    step_strat = _capture_window_png(window, screen, journey_dir / "j3_strategies.png")
    window.product_shell.activate_route("backtests")
    _drain(app)
    step_bt = _capture_window_png(window, screen, journey_dir / "j3_backtests.png")
    window.product_shell.activate_route("performance")
    _drain(app)
    step_perf = _capture_window_png(window, screen, journey_dir / "j3_performance.png")
    results.append(
        {
            "journey": "strategies -> backtests -> performance",
            "ended_in_performance": window.product_shell.route_id == "performance",
            "captures": [step_strat, step_bt, step_perf],
        }
    )
    return results


def _run_perf_switches(
    app: QApplication,
    window: MainWindow,
    *,
    rounds: int,
) -> dict[str, Any]:
    """跨全 17 條 PRODUCT_ROUTES 執行正向與反向各 rounds 輪切頁量測。"""
    probe = _PaintProbe(window)
    app.installEventFilter(probe)
    route_ids = [route.route_id for route in PRODUCT_ROUTES]
    for rid in route_ids:
        window.product_shell.activate_route(rid)
        _drain(app, rounds=2, wait_ms=5)

    widget_count_start = len(window.findChildren(QWidget))
    first_paint_samples: list[float] = []
    stall_samples: list[float] = []
    missing_paint = 0

    try:
        for _ in range(rounds):
            for sequence in (route_ids, list(reversed(route_ids))):
                for rid in sequence:
                    probe.arm()
                    t0 = time.perf_counter()
                    window.product_shell.activate_route(rid)
                    window.repaint()
                    stall_ms = (time.perf_counter() - t0) * 1000.0
                    stall_samples.append(stall_ms)
                    app.processEvents()
                    if probe.paint_count == 0:
                        window.update()
                        app.processEvents()
                    if probe.paint_count == 0 or probe.first_paint_ms is None:
                        missing_paint += 1
                    else:
                        first_paint_samples.append(probe.first_paint_ms)
    finally:
        app.removeEventFilter(probe)

    widget_count_end = len(window.findChildren(QWidget))
    p95_first_paint_ms = _percentile(first_paint_samples, 95.0)
    max_event_stall_ms = max(stall_samples) if stall_samples else 0.0
    widget_delta = widget_count_end - widget_count_start
    return {
        "rounds_forward": rounds,
        "rounds_reverse": rounds,
        "total_switches": len(stall_samples),
        "first_paint_p95_ms": round(p95_first_paint_ms, 3),
        "max_event_stall_ms": round(max_event_stall_ms, 3),
        "missing_paint": missing_paint,
        "widget_count_start": widget_count_start,
        "widget_count_end": widget_count_end,
        "widget_count_delta": widget_delta,
        "thresholds": {
            "first_paint_p95_ms_max": 50.0,
            "max_event_stall_ms_max": 32.0,
            "missing_paint_max": 0,
        },
        "passed": (
            p95_first_paint_ms <= 50.0
            and max_event_stall_ms <= 32.0
            and missing_paint == 0
        ),
    }


def _render_html_index(report: dict[str, Any], out_dir: Path) -> Path:
    html_path = out_dir / "screens_index.html"
    parts = [
        "<!DOCTYPE html>",
        "<html lang='zh-Hant'><head><meta charset='utf-8'>",
        "<title>baldr 實體 Windows DPI 與跨頁視覺驗證索引</title>",
        "<style>"
        "body{font-family:'Microsoft JhengHei',sans-serif;background:#10151d;color:#e6edf3;padding:24px;}"
        "h1,h2,h3{color:#f0f6fc;} .card{background:#161b22;border:1px solid #30363d;border-radius:10px;padding:16px;margin-bottom:20px;}"
        ".grid{display:grid;grid-template-columns:repeat(auto-fill,minmax(320px,1fr));gap:14px;}"
        ".shot{background:#0d1117;border:1px solid #21262d;border-radius:8px;padding:10px;}"
        "img{max-width:100%;height:auto;border-radius:4px;border:1px solid #30363d;}"
        ".ok{color:#3fb950;font-weight:bold;} .warn{color:#d29922;font-weight:bold;} .fail{color:#f85149;font-weight:bold;}"
        "</style></head><body>",
        "<h1>baldr 原生 Windows DPI 實體螢幕與跨頁旅程驗證</h1>",
        "<div class='card'>",
        f"<p>平台：{html.escape(str(report.get('qt_platform')))}｜"
        f"螢幕：{html.escape(str(report['screen']['name']))}｜"
        f"DPR：{html.escape(str(report['screen']['device_pixel_ratio']))}｜"
        f"GetDpiForWindow：{html.escape(str(report['screen']['window_dpi']))}</p>",
        f"<p>SQLite 隔離模式：{html.escape(str(report['database']['mode']))}</p>",
        "</div>",
    ]
    for size_label, info in report.get("sizes", {}).items():
        status = str(info.get("status"))
        css_cls = "ok" if status == "passed" else ("warn" if status == "os_hardware_constrained" else "fail")
        parts.append(f"<div class='card'><h2>尺寸 {html.escape(size_label)} — <span class='{css_cls}'>{html.escape(status)}</span></h2>")
        if status == "os_hardware_constrained":
            parts.append(f"<p class='warn'>{html.escape(str(info.get('reason', '')))}</p></div>")
            continue
        parts.append("<div class='grid'>")
        for route_id, r_info in info.get("routes", {}).items():
            cap = r_info.get("capture", {})
            geom = r_info.get("geometry", {})
            rel = os.path.relpath(cap["path"], out_dir).replace("\\", "/") if cap.get("path") else ""
            g_ok = "幾何通過" if geom.get("passed") else "幾何異常"
            parts.append(
                f"<div class='shot'><div><strong>{html.escape(route_id)}</strong> · {g_ok}</div>"
                f"<div>實測像素：{cap.get('actual_pixels')} / 預期：{cap.get('expected_pixels')}</div>"
                + (f"<a href='{html.escape(rel)}'><img src='{html.escape(rel)}' loading='lazy'></a>" if rel else "")
                + "</div>"
            )
        for j_info in info.get("journeys", []):
            for cap in j_info.get("captures", []):
                rel = os.path.relpath(cap["path"], out_dir).replace("\\", "/")
                parts.append(
                    f"<div class='shot'><div><strong>{html.escape(j_info['journey'])}</strong></div>"
                    f"<a href='{html.escape(rel)}'><img src='{html.escape(rel)}' loading='lazy'></a></div>"
                )
        parts.append("</div></div>")
    parts.append("</body></html>")
    html_path.write_text("\n".join(parts), encoding="utf-8")
    return html_path


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="baldr 原生 Windows DPI 實體螢幕與跨頁旅程驗證")
    parser.add_argument(
        "--output-dir",
        type=Path,
        default=PROJECT_ROOT / "output" / "qa_physical_screen",
        help="報告、截圖與 HTML 索引輸出目錄",
    )
    parser.add_argument(
        "--sizes",
        default=DEFAULT_SIZES,
        help="逗號分隔之視窗邏輯尺寸清單，如 1280x720,1366x768,1440x900,1920x1080",
    )
    parser.add_argument(
        "--capture-journeys",
        action=argparse.BooleanOptionalAction,
        default=True,
        help="是否於各支援尺寸擷取跨頁旅程截圖",
    )
    parser.add_argument(
        "--perf-switches",
        action="store_true",
        default=False,
        help="是否執行全 17 條路由正反雙向切頁效能測試",
    )
    parser.add_argument(
        "--perf-rounds",
        type=int,
        default=30,
        help="雙向切頁效能測試的正向與反向各自輪數（預設 30）",
    )
    parser.add_argument(
        "--source-db",
        type=Path,
        default=DEFAULT_SOURCE_DB,
        help="供抽取唯讀 6 檔樣本之正式 SQLite 資料庫路徑",
    )
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    assert os.environ.get("QT_QPA_PLATFORM") == "windows"
    assert not os.getenv("QT_SCALE_FACTOR"), "嚴禁設定 QT_SCALE_FACTOR"

    args = parse_args(argv)
    out_dir = args.output_dir.resolve()
    out_dir.mkdir(parents=True, exist_ok=True)

    temp_root = Path(tempfile.mkdtemp(prefix="baldr_physical_qa_"))
    env_backup, db_info = _configure_isolated_env(temp_root, args.source_db)
    window: MainWindow | None = None

    try:
        app = QApplication.instance() or QApplication([])
        window = MainWindow()
        window.show()
        _wait_workers_idle(app, timeout_s=10.0)
        _drain(app, rounds=6, wait_ms=20)

        screen = window.screen() or app.primaryScreen()
        assert screen is not None, "找不到實體螢幕資訊"
        phys_geom = screen.geometry()
        avail_geom = screen.availableGeometry()
        dpr = float(screen.devicePixelRatio())
        logical_dpi = float(screen.logicalDotsPerInch())
        win_dpi = _get_dpi_for_window(int(window.winId()))

        print(
            f"[PhysicalDPI] screen={screen.name()} geom={phys_geom.width()}x{phys_geom.height()} "
            f"avail={avail_geom.width()}x{avail_geom.height()} dpr={dpr} "
            f"logicalDPI={logical_dpi} GetDpiForWindow={win_dpi}"
        )

        report: dict[str, Any] = {
            "generated_at": datetime.now(timezone.utc).isoformat(),
            "qt_platform": app.platformName(),
            "qt_scale_factor_env": os.getenv("QT_SCALE_FACTOR"),
            "database": db_info,
            "screen": {
                "name": screen.name(),
                "geometry": [phys_geom.x(), phys_geom.y(), phys_geom.width(), phys_geom.height()],
                "available_geometry": [avail_geom.x(), avail_geom.y(), avail_geom.width(), avail_geom.height()],
                "device_pixel_ratio": dpr,
                "logical_dots_per_inch": logical_dpi,
                "window_dpi": win_dpi,
            },
            "sizes": {},
            "perf_switches": None,
        }

        requested_sizes = [item.strip() for item in str(args.sizes).split(",") if item.strip()]
        overall_failed = False

        for size_label in requested_sizes:
            w_str, h_str = size_label.lower().split("x", 1)
            req_w, req_h = int(w_str), int(h_str)

            exceeds_phys = req_w > phys_geom.width() or req_h > phys_geom.height()
            exceeds_avail = req_w > avail_geom.width() or req_h > avail_geom.height()
            if exceeds_phys or exceeds_avail:
                report["sizes"][size_label] = {
                    "status": "os_hardware_constrained",
                    "requested": {"width": req_w, "height": req_h},
                    "screen_geometry": [phys_geom.width(), phys_geom.height()],
                    "available_geometry": [avail_geom.width(), avail_geom.height()],
                    "dpr": dpr,
                    "reason": (
                        f"請求邏輯尺寸 {req_w}x{req_h} 超出目前實體螢幕可用邏輯空間 "
                        f"{avail_geom.width()}x{avail_geom.height()}（實體 {phys_geom.width()}x{phys_geom.height()}，DPR={dpr}），"
                        "依硬性規範誠實標註為 os_hardware_constrained，未降階模擬或靜默跳過。"
                    ),
                }
                continue

            window.move(avail_geom.left(), avail_geom.top())
            window.resize(req_w, req_h)
            _drain(app, rounds=6, wait_ms=20)

            size_dir = out_dir / size_label
            route_results: dict[str, Any] = {}
            size_ok = True

            for route in PRODUCT_ROUTES:
                window.product_shell.activate_route(route.route_id)
                _drain(app, rounds=4, wait_ms=15)
                geom = _check_geometry(window, screen)
                cap = _capture_window_png(window, screen, size_dir / "routes" / f"{route.route_id}.png")
                route_ok = bool(geom["passed"] and cap["saved"] and cap["dpr_match"])
                if not route_ok:
                    size_ok = False
                route_results[route.route_id] = {
                    "geometry": geom,
                    "capture": cap,
                    "passed": route_ok,
                }

            # 另測一般個股研究（2330）完整工作區截圖與幾何檢查
            window.product_shell._open_general_stock("2330")
            _drain(app, rounds=6, wait_ms=20)
            stock_geom = _check_geometry(window, screen)
            stock_cap = _capture_window_png(window, screen, size_dir / "routes" / "stock_research_2330.png")
            stock_ok = bool(stock_geom["passed"] and stock_cap["saved"] and stock_cap["dpr_match"])
            if not stock_ok:
                size_ok = False
            route_results["stock_research_2330"] = {
                "geometry": stock_geom,
                "capture": stock_cap,
                "passed": stock_ok,
            }

            journey_results: list[dict[str, Any]] = []
            if args.capture_journeys:
                journey_results = _run_cross_page_journeys(
                    app, window, screen, size_dir / "journeys"
                )

            if not size_ok:
                overall_failed = True
            report["sizes"][size_label] = {
                "status": "passed" if size_ok else "geometry_or_capture_failed",
                "actual_window_size": [window.width(), window.height()],
                "routes": route_results,
                "journeys": journey_results,
            }

        if args.perf_switches:
            perf_res = _run_perf_switches(app, window, rounds=max(1, int(args.perf_rounds)))
            report["perf_switches"] = perf_res
            if not perf_res["passed"]:
                overall_failed = True

        # 關閉主視窗並驗證無殘留背景 TaskWorker
        window.close()
        deadline = time.monotonic() + 8.0
        while time.monotonic() < deadline:
            app.processEvents()
            if getattr(window, "_shutdown_close_finalizing", False) and running_task_workers() == ():
                break
            time.sleep(0.02)
        _drain_qt_deferred_deletes(app, (window,))
        _drain(app, rounds=6, wait_ms=10)
        remaining_workers = [str(w) for w in running_task_workers()]
        report["running_task_workers_after_close"] = remaining_workers
        if remaining_workers:
            overall_failed = True

        report["overall_passed"] = not overall_failed
        report_path = out_dir / "physical_report.json"
        report_path.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
        index_path = _render_html_index(report, out_dir)
        print(f"[PhysicalQA] 報告已輸出：{report_path}")
        print(f"[PhysicalQA] 視覺索引：{index_path}")
        return 0 if not overall_failed else 1
    finally:
        if window is not None:
            try:
                if not getattr(window, "_shutdown_close_finalizing", False):
                    window.close()
            except Exception:
                pass
        _restore_env(env_backup, temp_root)
        shutil.rmtree(temp_root, ignore_errors=True)


if __name__ == "__main__":
    raise SystemExit(main())
