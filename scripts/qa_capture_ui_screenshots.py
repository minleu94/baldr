"""在隔離環境中擷取 baldr 桌面應用程式 Before/After UI 基線截圖與 manifest。

設計原則：
1. 嚴格隔離 DATA_ROOT、OUTPUT_ROOT、APPDATA、LOCALAPPDATA、TEMP 至暫存目錄，
   絕不讀取或寫入正式資料根目錄。
2. 每個 QT_SCALE_FACTOR 以獨立子程序執行（因 Qt 在 QApplication 初始化時讀取縮放倍數），
   並明確標註 QT_QPA_PLATFORM=offscreen 限制（不代表實體 Windows DWM 視窗框或實體螢幕 DPI）。
3. 使用去識別化台股合成資料（含 0050、2330、2382、正負值、長字串、missing/unknown 狀態、
   220+ 列觀察清單與表格資料），涵蓋：
   - 全部 17 個產品路由 + stock_research 詳情頁
   - 代表性子分頁與對話框（AddTradeDialog、InfoDialog、SqliteInspectorWidget、ResearchPaperSimulationDialog）
   - 關鍵狀態（loaded、empty、loading、error、long_text、high_volume）
   - 4 種邏輯視窗尺寸（1366x768, 1440x900, 1920x1080, 2560x1440）× 4 種 DPI 縮放（1.0, 1.25, 1.5, 2.0）
"""

from __future__ import annotations

import argparse
from contextlib import contextmanager
from datetime import datetime, timezone
from decimal import Decimal
import json
import math
import os
from pathlib import Path
import sqlite3
import subprocess
import sys
import tempfile
import time
from typing import Any, Iterator

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

ALL_PRODUCT_ROUTES: tuple[str, ...] = (
    "overview",
    "market",
    "themes",
    "realtime",
    "screener",
    "lookup",
    "lists",
    "positions",
    "paper",
    "journal",
    "strategies",
    "backtests",
    "performance",
    "ml",
    "data",
    "operations",
    "storage",
)

CORE_MATRIX_ROUTES: tuple[str, ...] = (
    "overview",
    "market",
    "screener",
    "lists",
    "positions",
    "backtests",
    "stock_research",
    "operations",
)

COMPACT_MATRIX_ROUTES: tuple[str, ...] = (
    "overview",
    "lists",
    "positions",
    "backtests",
    "stock_research",
)

WINDOW_SIZES: dict[str, tuple[int, int]] = {
    "1366x768": (1366, 768),
    "1440x900": (1440, 900),
    "1920x1080": (1920, 1080),
    "2560x1440": (2560, 1440),
}

DEFAULT_SCALES: tuple[str, ...] = ("1.0", "1.25", "1.5", "2.0")

SERVICE_ENV_MARKERS = (
    "PIT",
    "FORMAL",
    "PROJECTION",
    "ARTIFACT",
    "EVIDENCE",
    "READINESS",
    "AUDIT",
    "MANIFEST",
    "WEEKLY_",
    "MONTHLY_REVENUE",
    "BANKTAIWAN",
    "RECOMMENDATION_LEARNING",
    "PAPER_",
)

LONG_TEXT_SAMPLE = (
    "合成長文字壓力測試：此為隔離去識別化研究說明，用於驗證長標題、長註記與多欄位表格文字換行、"
    "省略符號（elide）及水平捲動可達性，不代表任何真實投資建議或正式行情資料來源（2330 / 0050 / 2382）。"
)


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="隔離 offscreen PySide6 MainWindow 全路由與多解析度截圖擷取工具"
    )
    parser.add_argument(
        "--output-dir",
        default=str(Path("output") / "tasks" / "ui_refactor_full" / "screenshots" / "before"),
        help="截圖與 manifest.json 輸出目錄",
    )
    parser.add_argument(
        "--scale",
        action="append",
        dest="scales",
        help="Qt scale factor；可重複指定，預設為 1.0, 1.25, 1.5, 2.0",
    )
    parser.add_argument(
        "--platform",
        default="offscreen",
        help="QT_QPA_PLATFORM（預設 offscreen）",
    )
    parser.add_argument("--_child", action="store_true", help=argparse.SUPPRESS)
    return parser.parse_args(argv)


def _validate_scale(value: str) -> float:
    numeric = float(value)
    if not math.isfinite(numeric) or numeric <= 0:
        raise ValueError(f"無效 scale factor：{value!r}")
    return numeric


def _scale_slug(scale: str) -> str:
    return f"scale_{scale.replace('.', '_')}"


def _build_isolated_env(base: dict[str, str], scale: str, isolated_root: Path, platform_name: str) -> dict[str, str]:
    env = dict(base)
    for name in tuple(env):
        upper = name.upper()
        if name.endswith("_PATH") or name.endswith("_ROOT") or any(
            marker in upper for marker in SERVICE_ENV_MARKERS
        ):
            env.pop(name, None)
    for folder in ("data", "output", "config", "local_app_data", "tmp"):
        (isolated_root / folder).mkdir(parents=True, exist_ok=True)
    env.update(
        {
            "QT_QPA_PLATFORM": platform_name,
            "QT_SCALE_FACTOR": scale,
            "PYTHONIOENCODING": "utf-8",
            "DATA_ROOT": str(isolated_root / "data"),
            "OUTPUT_ROOT": str(isolated_root / "output"),
            "PROFILE": "test",
            "FORMAL_DAILY_RUNTIME_ENVIRONMENT_FILE": str(
                (isolated_root / "config" / "formal_runtime_binding_does_not_exist.json").resolve()
            ),
            "APPDATA": str(isolated_root / "config"),
            "LOCALAPPDATA": str(isolated_root / "local_app_data"),
            "XDG_CONFIG_HOME": str(isolated_root / "config"),
            "TEMP": str(isolated_root / "tmp"),
            "TMP": str(isolated_root / "tmp"),
        }
    )
    return env


def _seed_isolated_fixtures(isolated_root: Path) -> Path:
    """建立去識別化台股合成資料（絕對隔離於暫存目錄）。"""
    data_root = isolated_root / "data"
    output_root = isolated_root / "output"
    meta_dir = data_root / "meta_data"
    sqlite_dir = data_root / "sqlite"
    universes_dir = data_root / "universes"
    meta_dir.mkdir(parents=True, exist_ok=True)
    sqlite_dir.mkdir(parents=True, exist_ok=True)
    universes_dir.mkdir(parents=True, exist_ok=True)
    output_root.mkdir(parents=True, exist_ok=True)

    # 1. 公司名錄（含 0050、2330、2382 與 220+ 合成標的；同時提供 data/ 與 data/_test/ 以相容 PROFILE=test）
    company_rows = [
        "stock_id,stock_name,market,industry",
        "0050,元大台灣50,TWSE,ETF",
        "2330,台積電,TWSE,半導體業",
        "2382,廣達,TWSE,電腦及週邊設備業",
    ]
    for idx in range(9001, 9225):
        market = "TWSE" if idx % 2 == 0 else "TPEX"
        industry = "合成電子" if idx % 3 == 0 else "合成金融"
        company_rows.append(f"{idx},合成標的{idx},{market},{industry}")
    companies_csv = "\n".join(company_rows) + "\n"
    for base_data in (data_root, data_root / "_test"):
        (base_data / "meta_data").mkdir(parents=True, exist_ok=True)
        (base_data / "sqlite").mkdir(parents=True, exist_ok=True)
        (base_data / "universes").mkdir(parents=True, exist_ok=True)
        (base_data / "meta_data" / "companies.csv").write_text(companies_csv, encoding="utf-8")

    # 2. 隔離 SQLite 資料庫（供 SqliteInspectorWidget 與本地檢視使用）
    def _write_sqlite(db_file: Path) -> None:
        conn = sqlite3.connect(str(db_file))
        try:
            cur = conn.cursor()
            cur.execute(
                """
                CREATE TABLE IF NOT EXISTS daily_prices (
                    stock_id TEXT NOT NULL,
                    日期 TEXT NOT NULL,
                    開盤價 REAL,
                    最高價 REAL,
                    最低價 REAL,
                    收盤價 REAL,
                    成交股數 INTEGER,
                    漲跌價差 REAL
                )
                """
            )
            cur.execute(
                """
                CREATE TABLE IF NOT EXISTS market_indices (
                    日期 TEXT NOT NULL,
                    指數名稱 TEXT NOT NULL,
                    收盤指數 REAL,
                    漲跌點數 REAL
                )
                """
            )
            cur.execute(
                """
                CREATE TABLE IF NOT EXISTS technical_indicators (
                    stock_id TEXT NOT NULL,
                    日期 TEXT NOT NULL,
                    RSI REAL,
                    MACD REAL
                )
                """
            )
            price_rows = []
            tech_rows = []
            base_stocks = [("0050", 185.0, 2.5), ("2330", 980.0, 15.0), ("2382", 285.0, -4.5)]
            for day_idx in range(1, 15):
                date_str = f"2026-09-{day_idx:02d}"
                for code, base_px, delta in base_stocks:
                    close_px = round(base_px + (day_idx - 7) * (delta / 3.0), 2)
                    chg = round(delta if day_idx % 2 == 0 else -abs(delta) * 0.6, 2)
                    price_rows.append(
                        (code, date_str, close_px - 1.5, close_px + 2.0, close_px - 2.5, close_px, 12_500_000 + day_idx * 1000, chg)
                    )
                    tech_rows.append((code, date_str, 45.0 + (day_idx % 20), 1.25 - (day_idx % 5) * 0.4))
                cur.execute(
                    "INSERT INTO market_indices VALUES (?, ?, ?, ?)",
                    (date_str, "發行量加權股價指數", 22450.0 + day_idx * 35.0, 85.0 if day_idx % 2 else -42.5),
                )
            cur.executemany("INSERT INTO daily_prices VALUES (?, ?, ?, ?, ?, ?, ?, ?)", price_rows)
            cur.executemany("INSERT INTO technical_indicators VALUES (?, ?, ?, ?)", tech_rows)
            conn.commit()
        finally:
            conn.close()

    db_path = sqlite_dir / "twstock.db"
    _write_sqlite(db_path)
    _write_sqlite(data_root / "_test" / "sqlite" / "twstock.db")

    # 3. 隔離選股清單（universes）
    for base_u in (universes_dir, data_root / "_test" / "universes"):
        for idx in range(1, 6):
            (base_u / f"qa_u_{idx:02d}.json").write_text(
                json.dumps(
                    {
                        "watchlist_id": f"qa_u_{idx:02d}",
                        "name": f"合成選股清單_{idx:02d}",
                        "codes": ["0050", "2330", "2382"] + [f"{9000 + j}" for j in range(1, 12)],
                    },
                    ensure_ascii=False,
                    indent=2,
                ),
                encoding="utf-8",
            )

    return db_path


def _build_watchlist_fixture_rows(count: int, *, include_long_text: bool = True) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = [
        {
            "stock_code": "0050",
            "stock_name": "元大台灣50",
            "source": "manual",
            "reason": "核心基準配置觀察（正向參考）",
            "added_at": "2026-09-25T09:15:00",
            "notes": LONG_TEXT_SAMPLE if include_long_text else "核心 ETF",
            "tags": ["核心"],
        },
        {
            "stock_code": "2330",
            "stock_name": "台積電",
            "source": "recommendation",
            "reason": "法說與量能追蹤（+2.45% / 觀察中）",
            "added_at": "2026-09-26T10:30:00",
            "notes": "晶圓代工基準標的；保留來源核對。",
            "tags": ["半導體"],
        },
        {
            "stock_code": "2382",
            "stock_name": "廣達",
            "source": "recommendation",
            "reason": "回檔測試（-3.15% / 風險控管觀察）",
            "added_at": "2026-09-27T11:45:00",
            "notes": "負向報酬與回撤邊界測試列；review_status=unknown。",
            "tags": ["AI伺服器"],
        },
    ]
    for idx in range(max(0, count - 3)):
        code = f"{9001 + idx:04d}"
        rows.append(
            {
                "stock_code": code,
                "stock_name": f"合成標的{code}",
                "source": "manual" if idx % 3 == 0 else "recommendation",
                "reason": (
                    f"負向邊界測試 -{1.0 + (idx % 9) * 0.35:.2f}%"
                    if idx % 4 == 0
                    else f"正向動能測試 +{0.8 + (idx % 7) * 0.45:.2f}%"
                ),
                "added_at": "2026-09-28T09:00:00",
                "notes": (LONG_TEXT_SAMPLE if (include_long_text and idx % 25 == 0) else f"合成備註 {idx:03d}"),
                "tags": ["合成"] if idx % 2 == 0 else [],
            }
        )
    return rows


def _synthetic_stock_research_report(*, long_text: bool = False, missing_fields: bool = False) -> Any:
    from dataclasses import dataclass
    from app_module.stock_research_report_dtos import (
        StockEvidenceEventDTO,
        StockFlowObservationDTO,
        StockFundamentalObservationDTO,
        StockMetricDTO,
        StockPositionSnapshotDTO,
        StockPricePointDTO,
        StockReportSourceDTO,
        StockResearchReportDTO,
        StockTechnicalSnapshotDTO,
    )

    @dataclass(frozen=True)
    class FixturePositionSnapshotDTO(StockPositionSnapshotDTO):
        stock_code: str = "2330"
        stock_name: str = "台積電"

    days = [f"2026-09-{day:02d}" for day in range(15, 29)]
    note_text = LONG_TEXT_SAMPLE if long_text else "合成測試來源說明（僅供截圖驗證）。"
    sources = tuple(
        StockReportSourceDTO(
            source_id=f"qa.fixture.{row}",
            source_label=f"合成研究來源 {row}" + (f"｜{LONG_TEXT_SAMPLE}" if long_text else ""),
            status="missing" if (missing_fields and row == 1) else "available",
            quality="unknown" if (missing_fields and row == 1) else "observed",
            data_as_of=days[-1],
            available_at=f"{days[-1]}T18:00:00",
            freshness="unknown" if (missing_fields and row == 1) else "fresh",
            version="qa-only",
            row_count=len(days),
            limitations=(note_text,),
            frequency="daily",
            expected_period=days[-1],
            freshness_reason=note_text,
        )
        for row in range(1, 5)
    )
    prices = tuple(
        StockPricePointDTO(
            data_date=day,
            open_price=Decimal("965") + Decimal(row * 2),
            high_price=Decimal("972") + Decimal(row * 2),
            low_price=Decimal("960") + Decimal(row * 2),
            close_price=Decimal("968") + Decimal(row * 2),
            volume=18_500_000 + row * 120_000,
            turnover=Decimal("18000000000"),
            change=Decimal("-4.50") if row % 3 == 0 else Decimal("6.50"),
            available_at=f"{day}T18:00:00",
            source_id="qa.fixture.price",
        )
        for row, day in enumerate(days)
    )
    metrics = tuple(
        StockMetricDTO(
            key=f"indicator_{row}",
            label=f"合成指標 {row}",
            value=None if (missing_fields and row == 1) else Decimal((-1 if row % 2 == 0 else 1) * (row * 10)),
            unit="pt",
            data_as_of=days[-1],
            available_at=f"{days[-1]}T18:00:00",
            source_id="qa.fixture.technical",
        )
        for row in range(1, 6)
    )
    fundamentals = tuple(
        StockFundamentalObservationDTO(
            kind="monthly_revenue",
            label=f"合成月營收 {row}",
            period=f"2026-{row:02d}",
            as_of_date=days[-1],
            announced_date=days[-1],
            available_at=f"{days[-1]}T19:00:00",
            value=Decimal(250_000 + row * 1200),
            unit="千元",
            source_id="qa.fixture.fundamental",
            source_version="qa-only",
        )
        for row in range(1, 7)
    )
    flows = tuple(
        StockFlowObservationDTO(
            data_date=days[row % len(days)],
            branch_name=f"合成分點 {row:02d}" + ("（超長分點名稱測試）" if long_text else ""),
            buy_shares=25_000 + row * 100,
            sell_shares=18_000 + row * 120,
            net_shares=7_000 if row % 2 else -3_200,
            net_amount_thousand=Decimal(650 + row) if row % 2 else Decimal(-310 - row),
            trade_type="qa-fixture",
            source_id="qa.fixture.flow",
        )
        for row in range(1, 7)
    )
    events = tuple(
        StockEvidenceEventDTO(
            event_id=f"qa-event-{row:02d}",
            event_date=days[row % len(days)],
            decision_date=days[row % len(days)],
            event_type="qa_screenshot_fixture",
            event_family="qa",
            source_type="synthetic_only",
            source_id="qa.fixture.event",
            data_quality="unknown" if missing_fields else "observed",
            reasons=(note_text,),
            warnings=(note_text,),
            score_bp=(-250 if row % 2 == 0 else 420),
        )
        for row in range(1, 6)
    )
    return StockResearchReportDTO(
        stock_code="2330",
        stock_name="台積電",
        market="TWSE",
        industry="半導體業",
        as_of=days[-1],
        generated_at=f"{days[-1]}T20:00:00",
        sources=sources,
        attention_reasons=(note_text,),
        key_risks=("正負報酬震盪測試（-4.50 / +6.50）", note_text),
        limitations=(note_text, "此畫面為隔離合成測試資料。"),
        price_points=prices,
        technical=StockTechnicalSnapshotDTO(
            data_date=days[-1], indicators=metrics, source_id="qa.fixture.technical"
        ),
        fundamentals=fundamentals,
        flows=flows,
        institutional=metrics,
        credit=metrics,
        shareholding=metrics,
        events=events,
        position=FixturePositionSnapshotDTO(
            is_holding=True,
            quantity=Decimal("2000"),
            average_cost=Decimal("950"),
            invested_amount=Decimal("1900000"),
            current_price=Decimal("994"),
            unrealized_pnl=Decimal("88000"),
            unrealized_pnl_pct=Decimal("0.0463"),
            exposure_bp=1250,
            source_type="qa_fixture",
            source_id="qa.fixture.position",
            health_label="合成持倉狀態測試",
            health_reasons=(note_text,),
            limitations=(note_text,),
            stock_code="2330",
            stock_name="台積電",
        ),
    )


@contextmanager
def _suppress_constructor_reads() -> Iterator[None]:
    from ui_qt.views.portfolio_view import PortfolioView
    from ui_qt.views.workbench_view import UnifiedDecisionWorkbenchView

    orig_wb = UnifiedDecisionWorkbenchView.refresh_dashboard
    orig_pf = PortfolioView.refresh_all
    UnifiedDecisionWorkbenchView.refresh_dashboard = lambda self: self._display_pending_dashboard()
    PortfolioView.refresh_all = lambda self: None
    try:
        yield
    finally:
        UnifiedDecisionWorkbenchView.refresh_dashboard = orig_wb
        PortfolioView.refresh_all = orig_pf


def _stop_timers_and_live_signals(window: Any) -> None:
    from PySide6.QtCore import QTimer

    for timer in window.findChildren(QTimer):
        name = timer.objectName().lower()
        if not timer.isSingleShot() and int(timer.interval()) > 0 and any(
            marker in name for marker in ("refresh", "runtime", "poll", "status")
        ):
            timer.stop()
    decision_desk = getattr(window, "decision_desk_view", None)
    if decision_desk is not None and hasattr(decision_desk, "_auto_refresh_pending"):
        decision_desk._auto_refresh_pending = False
    market_tabs = getattr(window, "market_tabs", None)
    market_cb = getattr(window, "_on_market_tab_changed", None)
    if market_tabs is not None and callable(market_cb):
        try:
            market_tabs.currentChanged.disconnect(market_cb)
        except (RuntimeError, TypeError):
            pass
    backtest = getattr(window, "backtest_view", None)
    result_tabs = getattr(backtest, "result_tabs", None)
    result_cb = getattr(backtest, "_on_result_tab_changed", None)
    if result_tabs is not None and callable(result_cb):
        try:
            result_tabs.currentChanged.disconnect(result_cb)
        except (RuntimeError, TypeError):
            pass


def _grab_and_record(
    *,
    widget: Any,
    app: Any,
    out_dir: Path,
    rel_path: str,
    capture_id: str,
    category: str,
    route_id: str | None,
    state: str,
    scale_requested: float,
    scale_observed: float,
    logical_size: tuple[int, int],
    subtab: str | None = None,
    dialog_name: str | None = None,
) -> dict[str, Any]:
    from PySide6.QtTest import QTest

    app.processEvents()
    QTest.qWait(8)
    app.processEvents()
    target_path = out_dir / rel_path
    target_path.parent.mkdir(parents=True, exist_ok=True)
    pixmap = widget.grab()
    if pixmap.isNull():
        raise RuntimeError(f"grab() 回傳空影像：{rel_path}")
    if not pixmap.save(str(target_path), "PNG"):
        raise RuntimeError(f"無法儲存 PNG：{target_path}")
    img = pixmap.toImage()
    # 採樣確認非純黑/純白空白畫布
    sample_colors: set[int] = set()
    w, h = img.width(), img.height()
    for sx in range(0, w, max(1, w // 64)):
        for sy in range(0, h, max(1, h // 64)):
            sample_colors.add(int(img.pixel(sx, sy)))
    return {
        "id": capture_id,
        "category": category,
        "route_id": route_id,
        "subtab": subtab,
        "dialog": dialog_name,
        "state": state,
        "logical_size": {"width": logical_size[0], "height": logical_size[1]},
        "widget_size_logical": {"width": int(widget.width()), "height": int(widget.height())},
        "pixel_size": {"width": int(pixmap.width()), "height": int(pixmap.height())},
        "scale_factor_requested": scale_requested,
        "scale_factor_observed": scale_observed,
        "device_pixel_ratio": float(widget.devicePixelRatioF()),
        "sampled_unique_pixels": len(sample_colors),
        "non_blank_verified": len(sample_colors) > 1,
        "file": rel_path.replace("\\", "/"),
        "file_size_bytes": int(target_path.stat().st_size),
    }


def _populate_fixture_views(window: Any, app: Any, *, high_volume_rows: int = 220) -> None:
    """為各主要頁面注入去識別化合成顯示模型（僅寫入記憶體模型，不觸碰真實服務）。"""
    import pandas as pd
    from app_module.dtos.portfolio_dtos import PortfolioDTO, PositionDTO
    from ui_qt.models.pandas_table_model import PandasTableModel

    # 1. Watchlist (lists)
    watchlist = getattr(window, "watchlist_view", None)
    if watchlist is not None and hasattr(watchlist, "_build_watchlist_dataframe"):
        if hasattr(watchlist, "cancel_refresh"):
            watchlist.cancel_refresh()
        rows = _build_watchlist_fixture_rows(high_volume_rows, include_long_text=True)
        names = {"0050": "元大台灣50", "2330": "台積電", "2382": "廣達"}
        df = watchlist._build_watchlist_dataframe(rows, names)
        model = PandasTableModel(df)
        model.setVisibleColumns(
            [c for c in watchlist._empty_frame().columns if c not in {"source", "research_bookmark"}]
        )
        watchlist.stocks_model = model
        watchlist.stocks_table.setModel(model)
        watchlist._watchlist_load_succeeded = True
        watchlist._loaded_watchlist_group_id = getattr(watchlist, "_active_watchlist_id", "default")
        watchlist.stats_label.setText(f"{len(df)} 筆候選列／{len(df)} 檔不同代號")
        watchlist._set_status_label(f"已更新：{len(df)} 筆（隔離合成測試）", level="success")
        watchlist._apply_candidate_search()
        if hasattr(window, "watchlist_product_layout"):
            window.watchlist_product_layout.select_section("candidates")
            window.watchlist_product_layout.sync_rows()

    # 2. Portfolio (positions / paper) — 含 0050, 2330, 2382 與正負損益及長名稱列
    portfolio_view = getattr(window, "portfolio_view", None)
    if portfolio_view is not None and hasattr(portfolio_view, "_load_positions_table"):
        if hasattr(portfolio_view, "cancel_refresh"):
            portfolio_view.cancel_refresh()
        positions = [
            PositionDTO(
                position_id="qa:0050",
                portfolio_id="qa",
                stock_code="0050",
                stock_name="元大台灣50",
                quantity=3000,
                average_cost=Decimal("180.50"),
                invested_amount=Decimal("541500"),
                current_price=Decimal("189.20"),
                unrealized_pnl=Decimal("26100"),
                unrealized_pnl_pct=Decimal("0.0482"),
                quote_data_date="2026-09-28",
                quote_freshness_status="observed",
            ),
            PositionDTO(
                position_id="qa:2330",
                portfolio_id="qa",
                stock_code="2330",
                stock_name="台積電",
                quantity=2000,
                average_cost=Decimal("950.00"),
                invested_amount=Decimal("1900000"),
                current_price=Decimal("994.00"),
                unrealized_pnl=Decimal("88000"),
                unrealized_pnl_pct=Decimal("0.0463"),
                quote_data_date="2026-09-28",
                quote_freshness_status="observed",
            ),
            PositionDTO(
                position_id="qa:2382",
                portfolio_id="qa",
                stock_code="2382",
                stock_name="廣達（負向損益邊界測試）",
                quantity=1000,
                average_cost=Decimal("298.00"),
                invested_amount=Decimal("298000"),
                current_price=Decimal("279.50"),
                unrealized_pnl=Decimal("-18500"),
                unrealized_pnl_pct=Decimal("-0.0621"),
                quote_data_date="2026-09-28",
                quote_freshness_status="observed",
            ),
        ]
        for idx in range(9001, 9025):
            positions.append(
                PositionDTO(
                    position_id=f"qa:{idx}",
                    portfolio_id="qa",
                    stock_code=str(idx),
                    stock_name=f"合成持倉_{idx}",
                    quantity=1000,
                    average_cost=Decimal("100.00"),
                    invested_amount=Decimal("100000"),
                    current_price=Decimal("104.00") if idx % 2 else Decimal("94.50"),
                    unrealized_pnl=Decimal("4000") if idx % 2 else Decimal("-5500"),
                    unrealized_pnl_pct=Decimal("0.04") if idx % 2 else Decimal("-0.055"),
                    quote_data_date="2026-09-28",
                    quote_freshness_status="observed",
                )
            )
        portfolio = PortfolioDTO(
            portfolio_id="qa",
            portfolio_name="隔離測試帳戶",
            total_positions=len(positions),
            active_positions=len(positions),
            positions=positions,
        )
        portfolio_view._current_snapshot_for_position = lambda _code, _pos=None: None
        if hasattr(portfolio_view, "_position_current_snapshots"):
            portfolio_view._position_current_snapshots.clear()
        portfolio_view._last_portfolio_dto = portfolio
        portfolio_view._load_positions_table(portfolio)

    # 3. Recommendation / Screener (220 rows, 正負分數)
    rec_view = getattr(window, "recommendation_view", None)
    if rec_view is not None and hasattr(rec_view, "_install_recommendation_results_model"):
        rec_rows = []
        for idx in range(high_volume_rows):
            code = ["0050", "2330", "2382"][idx] if idx < 3 else f"{9001 + idx:04d}"
            name = ["元大台灣50", "台積電", "廣達"][idx] if idx < 3 else f"合成股{code}"
            rec_rows.append(
                {
                    "證券代號": code,
                    "證券名稱": name,
                    "推薦分數": f"{85.5 - (idx % 30) * 1.3:.1f}",
                    "近5日漲跌": f"{-3.2 + (idx % 12) * 0.7:+.2f}%",
                    "資料日期": "2026-09-28",
                    "來源脈絡": LONG_TEXT_SAMPLE if idx == 0 else "隔離合成投影",
                }
            )
        rec_model = PandasTableModel(pd.DataFrame(rec_rows))
        rec_view._install_recommendation_results_model(rec_model)
        if hasattr(rec_view, "_reserve_recommendation_table_rows"):
            rec_view._reserve_recommendation_table_rows()

    # 4. Stock lookup chips
    lookup = getattr(window, "stock_lookup_landing", None)
    if lookup is not None and hasattr(lookup, "set_watchlist_entries"):
        lookup.set_watchlist_entries(
            [("0050", "元大台灣50"), ("2330", "台積電"), ("2382", "廣達")]
        )

    # 5. Stock research report
    sr_ws = getattr(window, "stock_research_workspace", None)
    if sr_ws is not None and hasattr(sr_ws, "report_view"):
        sr_ws.report_view._render_report(_synthetic_stock_research_report())

    app.processEvents()


def _resize_window(window: Any, app: Any, width: int, height: int) -> None:
    window.setMinimumSize(0, 0)
    window.setMaximumSize(16777215, 16777215)
    window.resize(width, height)
    window.setFixedSize(width, height)
    app.processEvents()


def _run_child(*, scale: str, output_dir: Path, platform_name: str) -> dict[str, Any]:
    requested_scale = _validate_scale(scale)
    with tempfile.TemporaryDirectory(
        prefix=f"baldr_ss_{_scale_slug(scale)}_", ignore_cleanup_errors=True
    ) as tmp_dir:
        isolated_root = Path(tmp_dir)
        clean_env = _build_isolated_env(os.environ, scale, isolated_root, platform_name)
        os.environ.update(clean_env)
        db_path = _seed_isolated_fixtures(isolated_root)

        from PySide6 import __version__ as pyside_version
        from PySide6.QtCore import Qt, qVersion
        from PySide6.QtGui import QGuiApplication
        from PySide6.QtWidgets import QApplication
        from app_module.dtos.portfolio_dtos import JournalEntryDTO
        from app_module.research_timeline_dtos import ResearchTimelineEntry
        from app_module.sqlite_inspector_service import SqliteInspectorService
        from ui_qt.main import MainWindow, apply_app_theme
        from ui_qt.views.portfolio_view import AddTradeDialog
        from ui_qt.widgets.info_button import InfoDialog
        from ui_qt.widgets.research_paper_simulation_dialog import ResearchPaperSimulationDialog
        from ui_qt.widgets.sqlite_inspector_widget import SqliteInspectorWidget

        app = QApplication.instance()
        if not isinstance(app, QApplication):
            app = QApplication(sys.argv)
        apply_app_theme(app)

        screen = QGuiApplication.primaryScreen()
        if screen is None:
            raise RuntimeError("offscreen Qt 沒有 primaryScreen")
        observed_scale = float(screen.devicePixelRatio())
        if not math.isclose(observed_scale, requested_scale, rel_tol=0.0, abs_tol=0.02):
            raise RuntimeError(
                f"QT_SCALE_FACTOR 未生效：requested={requested_scale}, observed={observed_scale}"
            )

        captures: list[dict[str, Any]] = []
        scale_dir_name = _scale_slug(scale)

        with _suppress_constructor_reads():
            window = MainWindow(
                policy_config_path=str(
                    (isolated_root / "config" / "personal_use_policy.json").resolve()
                )
            )
        _stop_timers_and_live_signals(window)
        from PySide6.QtWidgets import QLabel
        # Inspect registered workspaces before switching pages or creating transient charts.
        for key, page in window.workspace_widgets.items():
            if isinstance(page, QLabel) and "初始化失敗" in page.text():
                raise RuntimeError(f"{key} 顯示初始化錯誤：{page.text()}")
        window.show()
        _resize_window(window, app, 1440, 900)
        wl_init = getattr(window, "watchlist_view", None)
        if wl_init is not None:
            deadline = time.perf_counter() + 3.0
            while time.perf_counter() < deadline:
                app.processEvents()
                w_worker = getattr(wl_init, "_watchlist_load_worker", None)
                u_worker = getattr(wl_init, "_universe_load_worker", None)
                if (w_worker is None or not w_worker.isRunning()) and (u_worker is None or not u_worker.isRunning()):
                    break
                time.sleep(0.01)
        _populate_fixture_views(window, app, high_volume_rows=220)

        def capture_route(route_id: str, size_key: str, *, state: str = "loaded", subtab: str | None = None) -> None:
            w, h = WINDOW_SIZES[size_key]
            _resize_window(window, app, w, h)
            if route_id == "stock_research":
                window.workspace_stack.setCurrentWidget(window.workspace_widgets["stock_research"])
                window.product_shell.workspace_selected("stock_research")
            else:
                # 必須使用 preserve_view_state=False，確保共用工作區路由（themes、paper、ml、performance 等）
                # 確實切換至各自目標區段，而不是停留在前一個區段。
                window.product_shell.activate_route(route_id, preserve_view_state=False)
            app.processEvents()
            # 部分路由在切頁時可能觸發背景讀取（例如 watchlist / portfolio）；等待或取消背景讀取後保留合成高量資料
            wl = getattr(window, "watchlist_view", None)
            if route_id == "lists" and wl is not None:
                deadline = time.perf_counter() + 3.0
                while time.perf_counter() < deadline:
                    app.processEvents()
                    w_worker = getattr(wl, "_watchlist_load_worker", None)
                    u_worker = getattr(wl, "_universe_load_worker", None)
                    if (w_worker is None or not w_worker.isRunning()) and (u_worker is None or not u_worker.isRunning()):
                        break
                    time.sleep(0.01)
                _populate_fixture_views(window, app, high_volume_rows=220)
                window.product_shell.activate_route("lists", preserve_view_state=True)
            pv = getattr(window, "portfolio_view", None)
            if route_id in {"positions", "paper"} and pv is not None:
                cancel_refresh = getattr(pv, "cancel_refresh", None)
                if callable(cancel_refresh):
                    cancel_refresh()
                    app.processEvents()
                if route_id == "positions":
                    _populate_fixture_views(window, app, high_volume_rows=220)
                    if hasattr(pv, "_set_portfolio_detail_tab"):
                        pv._set_portfolio_detail_tab("holdings")
                app.processEvents()
            rel = f"{scale_dir_name}/{size_key}/route_{route_id}_{state}.png"
            captures.append(
                _grab_and_record(
                    widget=window,
                    app=app,
                    out_dir=output_dir,
                    rel_path=rel,
                    capture_id=f"{scale_dir_name}_{size_key}_route_{route_id}_{state}",
                    category="route",
                    route_id=route_id,
                    subtab=subtab,
                    state=state,
                    scale_requested=requested_scale,
                    scale_observed=observed_scale,
                    logical_size=(w, h),
                )
            )

        try:
            # 1. 全路由 vs 代表性矩陣
            if scale == "1.0":
                # 1440x900 @ 1.0：全 17 路由 + stock_research
                for route_id in (*ALL_PRODUCT_ROUTES, "stock_research"):
                    capture_route(route_id, "1440x900", state="loaded")
                # 其餘尺寸：8 個核心代表路由
                for size_key in ("1366x768", "1920x1080", "2560x1440"):
                    for route_id in CORE_MATRIX_ROUTES:
                        capture_route(route_id, size_key, state="loaded")
            elif scale == "1.5":
                # 1366x768 @ 1.5：全 17 路由 + stock_research
                for route_id in (*ALL_PRODUCT_ROUTES, "stock_research"):
                    capture_route(route_id, "1366x768", state="loaded")
                # 其餘尺寸：8 個核心代表路由
                for size_key in ("1440x900", "1920x1080", "2560x1440"):
                    for route_id in CORE_MATRIX_ROUTES:
                        capture_route(route_id, size_key, state="loaded")
            else:
                # 1.25 與 2.0：全部 4 個尺寸覆蓋代表性核心路由
                for size_key in WINDOW_SIZES:
                    for route_id in COMPACT_MATRIX_ROUTES:
                        capture_route(route_id, size_key, state="loaded")

            # 2. 代表性子分頁與對話框（於 1440x900 @ 1.0 執行）
            if scale == "1.0":
                _resize_window(window, app, 1440, 900)
                # 2a. Market subtabs
                market_tabs = getattr(window, "market_tabs", None)
                if market_tabs is not None:
                    window.product_shell.activate_route("market", preserve_view_state=False)
                    for idx in range(market_tabs.count()):
                        tab_label = market_tabs.tabText(idx)
                        if any(k in tab_label for k in ("強弱", "主力", "加權")):
                            market_tabs.setCurrentIndex(idx)
                            slug = f"market_tab_{idx}"
                            captures.append(
                                _grab_and_record(
                                    widget=window,
                                    app=app,
                                    out_dir=output_dir,
                                    rel_path=f"{scale_dir_name}/1440x900/subtab_{slug}.png",
                                    capture_id=f"{scale_dir_name}_1440x900_subtab_{slug}",
                                    category="subtab",
                                    route_id="market",
                                    subtab=tab_label,
                                    state="loaded",
                                    scale_requested=requested_scale,
                                    scale_observed=observed_scale,
                                    logical_size=(1440, 900),
                                )
                            )

                # 2b. WatchlistProductLayout sections
                wpl = getattr(window, "watchlist_product_layout", None)
                if wpl is not None:
                    window.product_shell.activate_route("lists", preserve_view_state=True)
                    for sec in ("pure_self", "candidates", "saved_codes", "research_bookmarks", "comparison"):
                        wpl.select_section(sec)
                        captures.append(
                            _grab_and_record(
                                widget=window,
                                app=app,
                                out_dir=output_dir,
                                rel_path=f"{scale_dir_name}/1440x900/subtab_lists_{sec}.png",
                                capture_id=f"{scale_dir_name}_1440x900_subtab_lists_{sec}",
                                category="subtab",
                                route_id="lists",
                                subtab=sec,
                                state="loaded",
                                scale_requested=requested_scale,
                                scale_observed=observed_scale,
                                logical_size=(1440, 900),
                            )
                        )
                    wpl.select_section("candidates")

                # 2c. Portfolio sub-tabs (holdings, transactions)
                pv = getattr(window, "portfolio_view", None)
                if pv is not None and hasattr(pv, "_set_portfolio_detail_tab"):
                    window.product_shell.activate_route("positions", preserve_view_state=False)
                    cancel_refresh = getattr(pv, "cancel_refresh", None)
                    if callable(cancel_refresh):
                        cancel_refresh()
                        app.processEvents()
                    _populate_fixture_views(window, app, high_volume_rows=220)
                    for tab_key in ("holdings", "transactions"):
                        pv._set_portfolio_detail_tab(tab_key)
                        captures.append(
                            _grab_and_record(
                                widget=window,
                                app=app,
                                out_dir=output_dir,
                                rel_path=f"{scale_dir_name}/1440x900/subtab_positions_{tab_key}.png",
                                capture_id=f"{scale_dir_name}_1440x900_subtab_positions_{tab_key}",
                                category="subtab",
                                route_id="positions",
                                subtab=tab_key,
                                state="loaded",
                                scale_requested=requested_scale,
                                scale_observed=observed_scale,
                                logical_size=(1440, 900),
                            )
                        )

                # 2d. Stock research report subtabs
                sr_ws = getattr(window, "stock_research_workspace", None)
                if sr_ws is not None and hasattr(sr_ws, "report_tabs"):
                    window.workspace_stack.setCurrentWidget(window.workspace_widgets["stock_research"])
                    tabs = sr_ws.report_tabs
                    for idx in range(min(3, tabs.count())):
                        tabs.setCurrentIndex(idx)
                        captures.append(
                            _grab_and_record(
                                widget=window,
                                app=app,
                                out_dir=output_dir,
                                rel_path=f"{scale_dir_name}/1440x900/subtab_stock_research_{idx}.png",
                                capture_id=f"{scale_dir_name}_1440x900_subtab_stock_research_{idx}",
                                category="subtab",
                                route_id="stock_research",
                                subtab=tabs.tabText(idx),
                                state="loaded",
                                scale_requested=requested_scale,
                                scale_observed=observed_scale,
                                logical_size=(1440, 900),
                            )
                        )

                # 2e. Dialogs: AddTradeDialog, InfoDialog, SqliteInspectorWidget, ResearchPaperSimulationDialog
                add_trade_dlg = AddTradeDialog(recommendation_service=None, parent=window)
                add_trade_dlg.code_input.setText("2330")
                add_trade_dlg.name_input.setText("台積電")
                add_trade_dlg.qty_input.setValue(2000)
                add_trade_dlg.price_input.setValue(994.0)
                add_trade_dlg.show()
                captures.append(
                    _grab_and_record(
                        widget=add_trade_dlg,
                        app=app,
                        out_dir=output_dir,
                        rel_path=f"{scale_dir_name}/dialogs/dialog_AddTradeDialog.png",
                        capture_id=f"{scale_dir_name}_dialog_AddTradeDialog",
                        category="dialog",
                        route_id="positions",
                        dialog_name="AddTradeDialog",
                        state="loaded",
                        scale_requested=requested_scale,
                        scale_observed=observed_scale,
                        logical_size=(int(add_trade_dlg.width()), int(add_trade_dlg.height())),
                    )
                )
                add_trade_dlg.close()

                info_dlg = InfoDialog("watchlist", parent=window)
                info_dlg.show()
                captures.append(
                    _grab_and_record(
                        widget=info_dlg,
                        app=app,
                        out_dir=output_dir,
                        rel_path=f"{scale_dir_name}/dialogs/dialog_InfoDialog.png",
                        capture_id=f"{scale_dir_name}_dialog_InfoDialog",
                        category="dialog",
                        route_id="lists",
                        dialog_name="InfoDialog",
                        state="loaded",
                        scale_requested=requested_scale,
                        scale_observed=observed_scale,
                        logical_size=(int(info_dlg.width()), int(info_dlg.height())),
                    )
                )
                info_dlg.close()

                sqlite_svc = SqliteInspectorService(window.config)
                sqlite_widget = SqliteInspectorWidget(sqlite_svc)
                sqlite_widget.resize(1100, 720)
                sqlite_widget.show()
                # 載入合成隔離表的預覽資料
                deadline = time.perf_counter() + 2.0
                while time.perf_counter() < deadline:
                    app.processEvents()
                    if sqlite_widget.table_selector.count() > 0:
                        break
                    time.sleep(0.01)
                if sqlite_widget.table_selector.count() > 0:
                    sqlite_widget._load_current_table_data()
                    deadline = time.perf_counter() + 2.0
                    while time.perf_counter() < deadline:
                        app.processEvents()
                        if sqlite_widget.worker is None or not sqlite_widget.worker.isRunning():
                            break
                        time.sleep(0.01)
                captures.append(
                    _grab_and_record(
                        widget=sqlite_widget,
                        app=app,
                        out_dir=output_dir,
                        rel_path=f"{scale_dir_name}/dialogs/widget_SqliteInspectorWidget.png",
                        capture_id=f"{scale_dir_name}_widget_SqliteInspectorWidget",
                        category="dialog",
                        route_id="data",
                        dialog_name="SqliteInspectorWidget",
                        state="loaded",
                        scale_requested=requested_scale,
                        scale_observed=observed_scale,
                        logical_size=(1100, 720),
                    )
                )
                sqlite_widget.close()

                sample_journal = JournalEntryDTO(
                    journal_id="qa-journal-2330",
                    portfolio_id="qa",
                    body="隔離去識別化研究紀錄條目，供 Paper 模擬對話框截圖驗證使用。",
                    title="2330 台積電｜合成模擬核驗預覽",
                    stock_code="2330",
                    created_at="2026-09-28T10:00:00",
                    updated_at="2026-09-28T10:00:00",
                )
                sample_entry = ResearchTimelineEntry(
                    kind="manual",
                    record_id="qa-timeline-2330",
                    recorded_at="2026-09-28T10:00:00",
                    text="2330 台積電｜合成模擬核驗預覽（隔離去識別化測試）",
                    reference=sample_journal,
                    stock_code="2330",
                    data_date="2026-09-28",
                )
                paper_dlg = ResearchPaperSimulationDialog(
                    entry=sample_entry,
                    provider=None,
                    producer_factory=None,
                    parent=window,
                )
                paper_dlg.show()
                captures.append(
                    _grab_and_record(
                        widget=paper_dlg,
                        app=app,
                        out_dir=output_dir,
                        rel_path=f"{scale_dir_name}/dialogs/dialog_ResearchPaperSimulationDialog.png",
                        capture_id=f"{scale_dir_name}_dialog_ResearchPaperSimulationDialog",
                        category="dialog",
                        route_id="journal",
                        dialog_name="ResearchPaperSimulationDialog",
                        state="loaded",
                        scale_requested=requested_scale,
                        scale_observed=observed_scale,
                        logical_size=(int(paper_dlg.width()), int(paper_dlg.height())),
                    )
                )
                paper_dlg.close()

            # 3. 關鍵狀態覆蓋：empty / loading / error / long_text / high_volume
            if scale in {"1.0", "1.5"}:
                state_size = "1440x900" if scale == "1.0" else "1366x768"
                w, h = WINDOW_SIZES[state_size]
                _resize_window(window, app, w, h)

                # 3a. empty state (lists + positions)
                import pandas as pd
                from ui_qt.models.pandas_table_model import PandasTableModel

                wl = getattr(window, "watchlist_view", None)
                if wl is not None:
                    window.product_shell.activate_route("lists", preserve_view_state=True)
                    empty_model = PandasTableModel(wl._empty_frame())
                    wl.stocks_model = empty_model
                    wl.stocks_table.setModel(empty_model)
                    wl._watchlist_load_succeeded = True
                    wl.stats_label.setText("0 筆候選列／0 檔不同代號（目前沒有候選）")
                    wl._set_status_label("已更新：0 筆；目前沒有候選", level="warning")
                    wl._apply_candidate_search()
                    captures.append(
                        _grab_and_record(
                            widget=window,
                            app=app,
                            out_dir=output_dir,
                            rel_path=f"{scale_dir_name}/{state_size}/state_lists_empty.png",
                            capture_id=f"{scale_dir_name}_{state_size}_state_lists_empty",
                            category="state",
                            route_id="lists",
                            state="empty",
                            scale_requested=requested_scale,
                            scale_observed=observed_scale,
                            logical_size=(w, h),
                        )
                    )

                    # 3b. loading state
                    wl._prepare_watchlist_load()
                    captures.append(
                        _grab_and_record(
                            widget=window,
                            app=app,
                            out_dir=output_dir,
                            rel_path=f"{scale_dir_name}/{state_size}/state_lists_loading.png",
                            capture_id=f"{scale_dir_name}_{state_size}_state_lists_loading",
                            category="state",
                            route_id="lists",
                            state="loading",
                            scale_requested=requested_scale,
                            scale_observed=observed_scale,
                            logical_size=(w, h),
                        )
                    )

                    # 3c. error state
                    wl._watchlist_load_succeeded = False
                    wl._set_review_distribution_message("查看狀態快照不可用；沒有沿用先前分布。")
                    wl.stats_label.setText("候選列／不同代號數未知（載入失敗）")
                    wl._set_status_label("載入失敗：隔離測試錯誤狀態模擬（資料來源不可讀）", level="error")
                    wl._apply_candidate_search()
                    captures.append(
                        _grab_and_record(
                            widget=window,
                            app=app,
                            out_dir=output_dir,
                            rel_path=f"{scale_dir_name}/{state_size}/state_lists_error.png",
                            capture_id=f"{scale_dir_name}_{state_size}_state_lists_error",
                            category="state",
                            route_id="lists",
                            state="error",
                            scale_requested=requested_scale,
                            scale_observed=observed_scale,
                            logical_size=(w, h),
                        )
                    )

                    # 3d. high_volume state (1,000 rows)
                    _populate_fixture_views(window, app, high_volume_rows=1000)
                    window.product_shell.activate_route("lists", preserve_view_state=True)
                    captures.append(
                        _grab_and_record(
                            widget=window,
                            app=app,
                            out_dir=output_dir,
                            rel_path=f"{scale_dir_name}/{state_size}/state_lists_high_volume_1000.png",
                            capture_id=f"{scale_dir_name}_{state_size}_state_lists_high_volume_1000",
                            category="state",
                            route_id="lists",
                            state="high_volume",
                            scale_requested=requested_scale,
                            scale_observed=observed_scale,
                            logical_size=(w, h),
                        )
                    )

                # 3e. long_text + missing/unknown state on stock_research
                sr_ws = getattr(window, "stock_research_workspace", None)
                if sr_ws is not None:
                    window.workspace_stack.setCurrentWidget(window.workspace_widgets["stock_research"])
                    sr_ws.report_view._render_report(
                        _synthetic_stock_research_report(long_text=True, missing_fields=True)
                    )
                    captures.append(
                        _grab_and_record(
                            widget=window,
                            app=app,
                            out_dir=output_dir,
                            rel_path=f"{scale_dir_name}/{state_size}/state_stock_research_long_text.png",
                            capture_id=f"{scale_dir_name}_{state_size}_state_stock_research_long_text",
                            category="state",
                            route_id="stock_research",
                            state="long_text",
                            scale_requested=requested_scale,
                            scale_observed=observed_scale,
                            logical_size=(w, h),
                        )
                    )

                # 3f. empty state on screener
                rec_view = getattr(window, "recommendation_view", None)
                if rec_view is not None and hasattr(rec_view, "_install_recommendation_results_model"):
                    window.product_shell.activate_route("screener", preserve_view_state=True)
                    rec_view._install_recommendation_results_model(
                        PandasTableModel(pd.DataFrame(columns=["證券代號", "證券名稱", "推薦分數", "資料日期"]))
                    )
                    captures.append(
                        _grab_and_record(
                            widget=window,
                            app=app,
                            out_dir=output_dir,
                            rel_path=f"{scale_dir_name}/{state_size}/state_screener_empty.png",
                            capture_id=f"{scale_dir_name}_{state_size}_state_screener_empty",
                            category="state",
                            route_id="screener",
                            state="empty",
                            scale_requested=requested_scale,
                            scale_observed=observed_scale,
                            logical_size=(w, h),
                        )
                    )

            return {
                "status": "passed",
                "scale": scale,
                "scale_requested": requested_scale,
                "scale_observed": observed_scale,
                "qt_version": str(qVersion()),
                "pyside_version": str(pyside_version),
                "qt_qpa_platform": platform_name,
                "theme_font": app.font().family(),
                "isolated_sqlite_seeded": str(db_path.name),
                "captures": captures,
            }
        finally:
            wl_end = getattr(window, "watchlist_view", None)
            if wl_end is not None and hasattr(wl_end, "begin_shutdown"):
                wl_end.begin_shutdown()
            window.close()
            app.processEvents()
            app.quit()
            import logging
            logging.shutdown()


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    output_dir = Path(args.output_dir).expanduser()
    if not output_dir.is_absolute():
        output_dir = (PROJECT_ROOT / output_dir).resolve()
    output_dir.mkdir(parents=True, exist_ok=True)

    scales = tuple(args.scales or DEFAULT_SCALES)

    if args._child:
        scale = os.environ.get("QT_SCALE_FACTOR", "1.0")
        receipt_path = output_dir / f"receipt_{_scale_slug(scale)}.json"
        result = _run_child(scale=scale, output_dir=output_dir, platform_name=args.platform)
        receipt_path.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
        return 0

    script_path = Path(__file__).resolve()
    scale_receipts: list[dict[str, Any]] = []
    all_captures: list[dict[str, Any]] = []

    for scale in scales:
        _validate_scale(scale)
        with tempfile.TemporaryDirectory(
            prefix=f"baldr_ss_env_{_scale_slug(scale)}_", ignore_cleanup_errors=True
        ) as tmp_env_dir:
            env = _build_isolated_env(os.environ, scale, Path(tmp_env_dir), args.platform)
            completed = subprocess.run(
                [
                    sys.executable,
                    str(script_path),
                    "--_child",
                    "--output-dir",
                    str(output_dir),
                    "--platform",
                    args.platform,
                ],
                cwd=str(PROJECT_ROOT),
                env=env,
                text=True,
                capture_output=True,
                encoding="utf-8",
                errors="backslashreplace",
                timeout=300,
                check=False,
            )
            receipt_path = output_dir / f"receipt_{_scale_slug(scale)}.json"
            if completed.returncode != 0 or not receipt_path.exists():
                raise RuntimeError(
                    f"截圖子程序失敗 scale={scale} rc={completed.returncode}\n"
                    f"stdout={completed.stdout[-1500:]}\nstderr={completed.stderr[-8000:]}"
                )
            receipt = json.loads(receipt_path.read_text(encoding="utf-8"))
            receipt_path.unlink(missing_ok=True)
            scale_receipts.append(
                {k: v for k, v in receipt.items() if k != "captures"}
            )
            all_captures.extend(receipt.get("captures", []))

    manifest = {
        "schema_version": "baldr-ui-screenshots-manifest.v1",
        "phase": output_dir.name,
        "captured_at_utc": datetime.now(timezone.utc).isoformat(),
        "output_dir": str(output_dir),
        "environment_limitations": {
            "qt_qpa_platform": args.platform,
            "offscreen_note": (
                "使用 QT_QPA_PLATFORM=offscreen 與 QWidget.grab() 擷取離屏緩衝區；"
                "已透過 QGuiApplication.primaryScreen().devicePixelRatio() 核對邏輯與實體像素縮放比例，"
                "但未量測 Windows DWM 原生視窗框、實體多螢幕跨 DPI 拖曳或真實螢幕閱讀器輸出。"
            ),
            "fixture_isolation": (
                "全程使用 tempfile 暫存 DATA_ROOT/OUTPUT_ROOT/APPDATA 與合成台股資料（含 0050、2330、2382），"
                "絕對未存取正式 DATA_ROOT。"
            ),
        },
        "matrix": {
            "window_sizes": {k: {"width": v[0], "height": v[1]} for k, v in WINDOW_SIZES.items()},
            "scales": list(scales),
            "full_17_routes_at": ["1440x900@1.0", "1366x768@1.5"],
            "all_routes": [*ALL_PRODUCT_ROUTES, "stock_research"],
        },
        "summary": {
            "total_screenshots": len(all_captures),
            "all_non_blank_verified": all(bool(c.get("non_blank_verified")) for c in all_captures),
            "by_category": {
                cat: sum(1 for c in all_captures if c.get("category") == cat)
                for cat in sorted({str(c.get("category")) for c in all_captures})
            },
            "by_scale": {
                s: sum(1 for c in all_captures if math.isclose(float(c.get("scale_factor_requested", 0)), float(s), abs_tol=0.01))
                for s in scales
            },
        },
        "scale_runs": scale_receipts,
        "captures": all_captures,
    }
    manifest_path = output_dir / "manifest.json"
    manifest_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    print(
        json.dumps(
            {
                "status": "passed" if manifest["summary"]["all_non_blank_verified"] else "failed",
                "manifest_path": str(manifest_path),
                "total_screenshots": manifest["summary"]["total_screenshots"],
                "all_non_blank_verified": manifest["summary"]["all_non_blank_verified"],
                "by_category": manifest["summary"]["by_category"],
                "by_scale": manifest["summary"]["by_scale"],
            },
            ensure_ascii=False,
            indent=2,
        )
    )
    return 0 if manifest["summary"]["all_non_blank_verified"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
