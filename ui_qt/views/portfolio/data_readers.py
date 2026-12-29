"""PortfolioView 唯讀資料讀取與背景讀取 DTO。

由 ``ui_qt.views.portfolio_view`` 拆出；維持 SQLite read-only mode、
PIT decision_date/baseline_date cutoff、Decimal 精度與取消冪等性。
"""

from __future__ import annotations

import json
import sqlite3
from collections.abc import Callable
from contextlib import closing
from dataclasses import dataclass
from datetime import date
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Any

import pandas as pd

from app_module.paper_portfolio_readiness_service import (
    PaperPortfolioReadinessDTO,
    PaperPortfolioReadinessService,
)
from app_module.portfolio_service import PortfolioService
from app_module.sqlite_read_only import configure_read_only_connection


_TRADE_HISTORY_COLUMNS = [
    "交易日期",
    "證券代號",
    "證券名稱",
    "買賣",
    "交易股數",
    "單價",
    "手續費",
    "稅金",
    "策略來源",
    "備註",
    "_trade_id",
]


def _load_trade_history_frame(
    portfolio_service: PortfolioService,
    stock_code: str,
    cancel_callback=None,
) -> pd.DataFrame:
    """在背景讀取及投影交易歷史；不建立 Qt model 或操作 widget。"""

    if callable(cancel_callback) and cancel_callback():
        return pd.DataFrame(columns=_TRADE_HISTORY_COLUMNS)

    trades = portfolio_service.list_trades()
    if callable(cancel_callback) and cancel_callback():
        return pd.DataFrame(columns=_TRADE_HISTORY_COLUMNS)
    if stock_code:
        trades = [trade for trade in trades if trade.stock_code == stock_code]
    if not trades:
        return pd.DataFrame(columns=_TRADE_HISTORY_COLUMNS)

    rows = [
        {
            "交易日期": trade.trade_date,
            "證券代號": trade.stock_code,
            "證券名稱": trade.stock_name,
            "買賣": "買入" if trade.side.lower() == "buy" else "賣出",
            "交易股數": trade.quantity,
            "單價": trade.price,
            "手續費": trade.fees,
            "稅金": trade.taxes,
            "策略來源": trade.source_id or "手動",
            "備註": trade.notes,
            "_trade_id": trade.trade_id,
        }
        for trade in trades
    ]
    return pd.DataFrame(rows, columns=_TRADE_HISTORY_COLUMNS)


def _read_paper_nav_series(
    state_db_path: str | Path | None,
    portfolio_id: str | None = None,
    latest_date: str | None = None,
) -> list[tuple[str, Decimal]]:
    """只讀既有 Paper snapshot DB 的 decision_date 與 total_value 序列；不存在或缺表時回傳空串列。"""
    if not state_db_path or not portfolio_id or not latest_date:
        return []
    path = Path(state_db_path)
    if not path.is_file():
        return []
    try:
        conn = sqlite3.connect(f"file:{path.resolve().as_posix()}?mode=ro", uri=True)
    except sqlite3.Error:
        return []
    try:
        configure_read_only_connection(conn)
        table_row = conn.execute(
            "SELECT name FROM sqlite_master WHERE type='table' AND name='paper_portfolio_snapshots'"
        ).fetchone()
        if table_row is None:
            return []
        rows = conn.execute(
            "SELECT decision_date, total_value FROM paper_portfolio_snapshots "
            "WHERE portfolio_id = ? AND decision_date <= ? ORDER BY decision_date ASC, snapshot_id ASC",
            (portfolio_id, latest_date),
        ).fetchall()
        out: dict[str, Decimal] = {}
        for d_raw, v_raw in rows:
            if str(d_raw) in out:
                return []
            try:
                val = Decimal(str(v_raw))
            except (InvalidOperation, ValueError):
                continue
            if val.is_finite():
                out[str(d_raw)[:10]] = val
        return sorted(out.items(), key=lambda item: item[0])
    except sqlite3.Error:
        return []
    finally:
        conn.close()


def _read_benchmark_nav_series(
    benchmark_db_path: str | Path | None,
    benchmark_id: str | None = None,
    latest_date: str | None = None,
) -> list[tuple[str, Decimal]]:
    """只讀既有 Equal Weight benchmark DB 的 decision_date 與 total_value 序列；不建立檔案。"""
    if not benchmark_db_path or not benchmark_id or not latest_date:
        return []
    path = Path(benchmark_db_path)
    if not path.is_file():
        return []
    try:
        conn = sqlite3.connect(f"file:{path.resolve().as_posix()}?mode=ro", uri=True)
    except sqlite3.Error:
        return []
    try:
        configure_read_only_connection(conn)
        table_row = conn.execute(
            "SELECT name FROM sqlite_master WHERE type='table' AND name='paper_equal_weight_benchmark'"
        ).fetchone()
        if table_row is None:
            return []
        rows = conn.execute(
            "SELECT decision_date, total_value FROM paper_equal_weight_benchmark "
            "WHERE benchmark_id = ? AND decision_date <= ? ORDER BY decision_date ASC",
            (benchmark_id, latest_date),
        ).fetchall()
        out: dict[str, Decimal] = {}
        for d_raw, v_raw in rows:
            try:
                val = Decimal(str(v_raw))
            except (InvalidOperation, ValueError):
                continue
            if val.is_finite():
                out[str(d_raw)[:10]] = val
        return sorted(out.items(), key=lambda item: item[0])
    except sqlite3.Error:
        return []
    finally:
        conn.close()


def _read_baseline_target_weights_bp(
    baseline_path: str | Path | None,
    *,
    state_db_path: str | Path | None = None,
    portfolio_id: str | None = None,
    snapshot_id: str | None = None,
    snapshot_date: str | None = None,
) -> dict[str, int] | None:
    """只讀 baseline JSON 的 allocations 目標權重(bp)；無法核對或無設定時回傳 None。"""
    if not baseline_path or not state_db_path or not portfolio_id or not snapshot_id or not snapshot_date:
        return None
    path = Path(baseline_path)
    if not path.is_file():
        return None
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    if not isinstance(payload, dict):
        return None
    source_id = payload.get("source_result_id")
    baseline_date = payload.get("decision_date")
    if not isinstance(source_id, str) or not source_id or not isinstance(baseline_date, str):
        return None
    try:
        if date.fromisoformat(baseline_date).isoformat() != baseline_date or baseline_date > snapshot_date:
            return None
        db_path = Path(state_db_path)
        if not db_path.is_file():
            return None
        with closing(sqlite3.connect(f"file:{db_path.resolve().as_posix()}?mode=ro", uri=True)) as conn:
            configure_read_only_connection(conn)
            row = conn.execute(
                "SELECT source_result_id, decision_date FROM paper_portfolio_snapshots "
                "WHERE portfolio_id = ? AND snapshot_id = ?",
                (portfolio_id, snapshot_id),
            ).fetchone()
        if row is None or row[0] != source_id or row[1] != snapshot_date:
            return None
    except (ValueError, sqlite3.Error, OSError):
        return None
    allocations = payload.get("allocations")
    if not isinstance(allocations, list) or not allocations:
        return None
    weights: dict[str, int] = {}
    for row in allocations:
        if not isinstance(row, dict):
            continue
        code = str(row.get("stock_code") or "").strip()
        raw_bp = row.get("target_weight_bp", row.get("weight_bp"))
        if not code or code in weights or isinstance(raw_bp, bool) or not isinstance(raw_bp, int) or not 0 <= raw_bp <= 10000:
            return None
        weights[code] = raw_bp
    return weights or None


@dataclass(frozen=True)
class _PaperOverviewRead:
    readiness: PaperPortfolioReadinessDTO
    paper_nav: list[tuple[str, Decimal]]
    benchmark_nav: list[tuple[str, Decimal]]
    target_weights_bp: dict[str, int] | None


def _read_paper_overview(
    service: PaperPortfolioReadinessService,
    *,
    read_paper_nav_fn: Callable[[str | Path | None, str | None, str | None], list[tuple[str, Decimal]]] | None = None,
    read_benchmark_nav_fn: Callable[[str | Path | None, str | None, str | None], list[tuple[str, Decimal]]] | None = None,
    read_baseline_weights_fn: Callable[..., dict[str, int] | None] | None = None,
) -> _PaperOverviewRead:
    readiness = service.inspect()
    portfolio_id = getattr(service, "portfolio_id", None)
    if portfolio_id == "未知":
        portfolio_id = None
    nav_fn = read_paper_nav_fn or _read_paper_nav_series
    bench_fn = read_benchmark_nav_fn or _read_benchmark_nav_series
    weights_fn = read_baseline_weights_fn or _read_baseline_target_weights_bp
    return _PaperOverviewRead(
        readiness=readiness,
        paper_nav=nav_fn(
            readiness.state_db_path, portfolio_id, readiness.latest_snapshot_date,
        ),
        benchmark_nav=bench_fn(
            readiness.benchmark_db_path, readiness.benchmark_id, readiness.latest_snapshot_date,
        ),
        target_weights_bp=weights_fn(
            readiness.baseline_path,
            state_db_path=readiness.state_db_path,
            portfolio_id=portfolio_id,
            snapshot_id=readiness.latest_snapshot_id,
            snapshot_date=readiness.latest_snapshot_date,
        ),
    )




@dataclass(eq=False)
class _PortfolioSectionRead:
    read: Callable[[], object]
    render: Callable[[Any], None]
    show_error: Callable[[str], None]
