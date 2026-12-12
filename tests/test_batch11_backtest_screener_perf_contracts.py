"""Batch 11 回歸契約測試：組合回測逐日索引／微結構預檢、Replay PIT、單股停損停利與綜合選股索引。"""

from __future__ import annotations

from contextlib import closing
from datetime import date, timedelta
from decimal import Decimal
from pathlib import Path
import sqlite3
from typing import Any

import pandas as pd
import pytest

from app_module.recommendation_portfolio_backtest_service import (
    RecommendationPortfolioBacktestService,
    _row_observes_limit_lock,
)
from app_module.recommendation_replay_service import RecommendationReplayService
import app_module.screener_custom_engine as sce
from backtest_module.broker_simulator import BrokerConfig, BrokerSimulator
from data_module.db_manager import DBManager
from data_module.fundamental_schema import apply_fundamental_schema
from types import SimpleNamespace


def test_next_open_portfolio_backtest_limit_lock_and_microstructure_preflight() -> None:
    dates = [pd.Timestamp("2026-09-01") + pd.Timedelta(days=i) for i in range(6)]
    rows: list[dict[str, Any]] = []
    for i, ts in enumerate(dates):
        rows.append(
            {
                "日期": ts,
                "證券代號": "2330",
                "證券名稱": "台積電",
                "開盤價": 110.0 if i == 1 else 100.0 + i,
                "收盤價": 100.0 + i,
                "成交股數": 500_000,
                # 次日開盤剛好漲停鎖死，驗證 _SessionRow 與 _row_observes_limit_lock 相容
                "limit_lock": (i == 1),
                "disposition_flag": (i == 0),
            }
        )
    history = pd.DataFrame(rows)

    def provider(frame: pd.DataFrame, _cfg: dict[str, Any], _top_n: int) -> list[dict[str, Any]]:
        return [{"stock_code": "2330", "stock_name": "台積電", "total_score": 90.0, "factor_scores": {"m": 90.0}}]

    svc = RecommendationPortfolioBacktestService(provider)
    res = svc.run_portfolio_backtest(
        start_date="2026-09-01",
        end_date="2026-09-06",
        profile_id="p1",
        recommendation_config={},
        history=history,
        initial_capital=1_000_000.0,
        rebalance_frequency="once",
        top_n=1,
        allocation_method="equal_weight",
        holding_days=3,
        fee_bps=14.25,
        slippage_bps=0.0,
        tax_bps=30.0,
        lot_size=1000,
    )
    # 9/1 訊號 -> 9/2 開盤價 110 (+10% 漲停) 且 limit_lock=True，必須拒單
    assert any(
        o.get("stock_code") == "2330" and o.get("reason") == "open_at_price_limit"
        for o in res.details["unfilled_orders"]
    )
    # 微結構預檢必須觀測到 9/1 的 disposition_flag 風險
    micro = res.details["microstructure_preflight"]
    assert micro["status"] == "risk_observed"
    assert micro["risk_count"] == 1
    assert micro["risks"][0]["stock_code"] == "2330"
    assert micro["risks"][0]["source_column"] == "disposition_flag"

    # 無微結構欄位時仍保留 missing_optional_sources 與完整欄位契約
    res_plain = svc.run_portfolio_backtest(
        start_date="2026-09-01",
        end_date="2026-09-06",
        profile_id="p1",
        recommendation_config={},
        history=history.drop(columns=["limit_lock", "disposition_flag"]),
        initial_capital=1_000_000.0,
        rebalance_frequency="once",
        top_n=1,
        allocation_method="equal_weight",
        holding_days=3,
        fee_bps=14.25,
        slippage_bps=0.0,
        tax_bps=30.0,
        lot_size=1000,
    )
    assert res_plain.details["microstructure_preflight"]["status"] == "missing_optional_sources"
    assert res_plain.details["microstructure_preflight"]["risk_count"] == 0
    assert _row_observes_limit_lock({"limit_lock": True}) is True
    assert _row_observes_limit_lock({"limit_lock": False}) is False


def test_replay_service_fast_path_preserves_pit_for_sorted_unsorted_and_string_dates() -> None:
    seen_lengths: list[int] = []

    def provider(frame: pd.DataFrame, _cfg: dict[str, Any], _top_n: int) -> list[dict[str, Any]]:
        seen_lengths.append(len(frame))
        return []

    svc = RecommendationReplayService(provider)
    base = pd.DataFrame(
        {
            "日期": pd.to_datetime(["2026-09-01", "2026-09-02", "2026-09-03"]),
            "available_date": pd.to_datetime(["2026-09-01", "2026-09-05", "2026-09-03"]),
            "證券代號": ["2330", "2330", "2330"],
            "收盤價": [100.0, 101.0, 102.0],
        }
    )
    # 1. 已排序 datetime64（searchsorted 快路徑）+ available_date 晚於 as_of 須剔除
    snap_sorted = svc.run_snapshot("2026-09-02", "p", {}, base, None, 5)
    assert seen_lengths[-1] == 1
    assert "unavailable_rows_excluded:1" in snap_sorted.diagnostics

    # 2. 未排序 + 含 NaT 的 datetime64（mask 路徑）
    unsorted = pd.concat(
        [
            base.iloc[[2, 0, 1]],
            pd.DataFrame(
                {"日期": [pd.NaT], "available_date": [pd.NaT], "證券代號": ["2330"], "收盤價": [99.0]}
            ),
        ],
        ignore_index=True,
    )
    snap_unsorted = svc.run_snapshot("2026-09-02", "p", {}, unsorted, None, 5)
    assert seen_lengths[-1] == 1
    assert "unavailable_rows_excluded:1" in snap_unsorted.diagnostics

    # 3. 字串日期（parse_stock_dates 路徑）
    as_str = base.copy()
    as_str["日期"] = ["20260901", "20260902", "20260903"]
    as_str["available_date"] = ["20260901", "20260905", "20260903"]
    snap_str = svc.run_snapshot("2026-09-02", "p", {}, as_str, None, 5)
    assert seen_lengths[-1] == 1
    assert "unavailable_rows_excluded:1" in snap_str.diagnostics


def test_broker_simulator_next_open_hoisted_stop_loss_and_take_profit() -> None:
    idx = pd.to_datetime(["2026-09-01", "2026-09-02", "2026-09-03", "2026-09-04"])
    df = pd.DataFrame(
        {
            "Open": [100.0, 100.0, 90.0, 88.0],
            "Close": [100.0, 91.0, 89.0, 88.0],
            "Volume": [100_000, 100_000, 100_000, 100_000],
            "signal": [1, 0, 0, 0],
        },
        index=idx,
    )
    sim = BrokerSimulator(
        BrokerConfig(
            stop_loss_pct=-0.05,  # 負號輸入仍須取 abs
            take_profit_pct=0.10,
            execution_price="next_open",
        )
    )
    trades, _curve = sim.run(df, initial_capital=500_000.0, price_col="Close")
    assert len(trades) == 2
    assert trades[0].type == "buy"
    assert trades[1].type == "sell"
    assert trades[1].reason_tags == "停損收盤確認"


def test_custom_screener_single_connection_mixed_dates_and_csv_cache_invalidation(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    db_dir = tmp_path / "sqlite"
    meta_dir = tmp_path / "meta_data"
    db_dir.mkdir(parents=True, exist_ok=True)
    meta_dir.mkdir(parents=True, exist_ok=True)
    (tmp_path / "logs").mkdir(parents=True, exist_ok=True)
    db_path = db_dir / "twstock.db"

    db_mgr = DBManager(SimpleNamespace(db_file=db_path, log_dir=tmp_path / "logs"))  # type: ignore[arg-type]
    db_mgr.ensure_phase3c_candidate_tables()
    for handler in list(db_mgr.logger.handlers):
        handler.close()
        db_mgr.logger.removeHandler(handler)

    csv_path = meta_dir / "companies.csv"
    csv_path.write_text("stock_id,stock_name,industry_category\n2330,初版台積電,半導體業\n", encoding="utf-8-sig")

    cutoff = "2026-10-01"
    with closing(sqlite3.connect(db_path)) as conn, conn:
        apply_fundamental_schema(conn)
        conn.execute("ALTER TABLE technical_indicators ADD COLUMN MA5 REAL")
        conn.execute("ALTER TABLE technical_indicators ADD COLUMN MA20 REAL")
        conn.execute("ALTER TABLE technical_indicators ADD COLUMN MA60 REAL")
        conn.execute("ALTER TABLE technical_indicators ADD COLUMN RSI_14 REAL")
        # 混用 YYYY-MM-DD、YYYYMMDD 與前後空白，測試鬆散索引掃描與 IN 查詢完全保留混合格式相容
        conn.execute(
            "INSERT INTO daily_prices (日期, 證券代號, 證券名稱, 成交股數, 收盤價) VALUES (?, '2330', '台積電', 5000000, 100.0)",
            ("20260930",),
        )
        conn.execute(
            "INSERT INTO daily_prices (日期, 證券代號, 證券名稱, 成交股數, 收盤價) VALUES (?, '2330', '台積電', 6000000, 105.0)",
            (cutoff,),
        )
        conn.execute(
            "INSERT INTO technical_indicators (日期, 證券代號, MA5, MA20, MA60, RSI_14) VALUES (?, '2330', 102.0, 99.0, 95.0, 61.5)",
            (" 20261001 ",),
        )
        conn.execute(
            "INSERT INTO institutional_flows VALUES ('2330', '20260930', '20260930', 'v1', 'observed', 10000, 0, 10000, 0, 0, 0, 0, 0, 0)"
        )
        conn.execute(
            "INSERT INTO institutional_flows VALUES ('2330', '2026-10-01', '2026-10-01', 'v1', 'observed', 20000, 0, 20000, 0, 0, 0, 0, 0, 0)"
        )
        # SQLite TRIM 只去除一般空格。尾端 tab 的舊列仍需排除於精確日及截止日查詢。
        conn.execute(
            "INSERT INTO technical_indicators (日期, 證券代號, RSI_14) VALUES (?, '2330', 99.0)",
            (cutoff + "\t",),
        )
        conn.execute(
            "INSERT INTO institutional_flows VALUES ('2330', ?, ?, 'v1', 'observed', 90000, 0, 90000, 0, 0, 0, 0, 0, 0)",
            (cutoff + "\t", cutoff + "\t"),
        )

    orig_connect = sqlite3.connect
    connect_calls = 0

    def spy_connect(*args: Any, **kwargs: Any) -> sqlite3.Connection:
        nonlocal connect_calls
        connect_calls += 1
        return orig_connect(*args, **kwargs)

    monkeypatch.setattr(sqlite3, "connect", spy_connect)

    # 1. as_of_date=None 只開 1 條唯讀連線，且成功讀到混合格式的技術指標與三大法人
    res1 = sce.run_custom_screener_query(db_path, (), as_of_date=None)
    assert connect_calls == 1
    assert res1.as_of_date == cutoff
    assert len(res1.rows) == 1
    row = res1.rows[0]
    assert row.stock_name == "初版台積電"
    assert row.rsi14 == Decimal("61.5")
    assert row.inst_5d_net_lots == Decimal("30")

    # 2. as_of_date="" 與 None 行為一致
    res_empty = sce.run_custom_screener_query(db_path, (), as_of_date="")
    assert res_empty == res1

    # 3. 更新 companies.csv 後快取必須自動失效並反映新名稱
    csv_path.write_text("stock_id,stock_name,industry_category\n2330,更新版台積電,晶圓代工\n", encoding="utf-8-sig")
    res2 = sce.run_custom_screener_query(db_path, (), as_of_date=cutoff)
    assert res2.rows[0].stock_name == "更新版台積電"
    assert res2.rows[0].industry == "晶圓代工"
