"""H6d 趨勢回檔低接策略與每日選股服務單元測試。"""
from __future__ import annotations

from datetime import date, timedelta
from decimal import Decimal
import sqlite3
from pathlib import Path

import pandas as pd
import pytest

from app_module.h6d_daily_screener_service import H6dDailyScreenerService, H6dScreenerConfig
from decision_module.strategies import StrategyRegistry
from decision_module.strategies.baldr_trend_pullback_contract import STRATEGY_ID, STRATEGY_VERSION
from decision_module.strategies.baldr_trend_pullback_executor import BaldrTrendPullbackExecutor
from decision_module.strategies.contracts import StrategySpec


def _synthetic_stock_df(days: int = 95) -> pd.DataFrame:
    dates = pd.bdate_range("2025-01-02", periods=days)
    # 穩定多頭上漲至第 70 天，第 71 天小幅拉回（Close < MA5 但守住 MA20*0.97）
    closes: list[float] = []
    price = 100.0
    for i in range(days):
        if i < 70:
            price = 100.0 + i * 0.6
        elif i == 70:
            price = closes[-1] * 0.985  # 拉回 -1.5%
        else:
            price = closes[-1] + 0.4
        closes.append(round(price, 2))
    return pd.DataFrame(
        {
            "開盤價": [round(c * 0.995, 2) for c in closes],
            "最高價": [round(c * 1.02, 2) for c in closes],
            "最低價": [round(c * 0.98, 2) for c in closes],
            "收盤價": closes,
            "成交股數": [1_000_000] * days,
        },
        index=dates,
    )


def test_h6d_strategy_is_registered_and_generates_pullback_entry_and_20d_exit() -> None:
    assert STRATEGY_ID in StrategyRegistry.list_strategies()
    meta = StrategyRegistry.get_strategy_meta(STRATEGY_ID)
    assert meta["strategy_id"] == STRATEGY_ID
    assert meta["strategy_version"] == STRATEGY_VERSION

    spec = StrategySpec(
        strategy_id=STRATEGY_ID,
        strategy_version=STRATEGY_VERSION,
        config={"params": {"hold_sessions": 20}},
    )
    executor = BaldrTrendPullbackExecutor(spec)
    df = _synthetic_stock_df(95)
    out = executor.generate_signals(df, spec)

    entries = out.index[out["signal"] == 1].tolist()
    exits = out.index[out["signal"] == -1].tolist()
    assert len(entries) >= 1
    assert len(exits) >= 1
    # 進場後滿 20 交易日發出出場意圖
    first_entry_pos = out.index.get_loc(entries[0])
    first_exit_pos = out.index.get_loc(exits[0])
    assert first_exit_pos - first_entry_pos == 20
    # quality_momentum_score 為 Decimal
    q_val = out.loc[entries[0], "quality_momentum_score"]
    assert isinstance(q_val, Decimal) and q_val > Decimal("0")


def test_h6d_executor_rejects_unknown_params() -> None:
    spec = StrategySpec(
        strategy_id=STRATEGY_ID,
        strategy_version=STRATEGY_VERSION,
        config={"params": {"bad_param": 1}},
    )
    with pytest.raises(ValueError, match="不支援參數"):
        BaldrTrendPullbackExecutor(spec)


def _build_synthetic_screener_db(db_path: Path, *, bear_market: bool = False) -> str:
    con = sqlite3.connect(db_path)
    con.executescript(
        """
        CREATE TABLE market_indices (
            日期 TEXT, 指數名稱 TEXT, 收盤指數 REAL, 開盤價 REAL
        );
        CREATE TABLE daily_prices (
            日期 TEXT, 證券代號 TEXT, 證券名稱 TEXT, 成交金額 REAL, 成交股數 REAL, 收盤價 REAL
        );
        CREATE TABLE technical_indicators (
            日期 TEXT, 證券代號 TEXT, MA5 REAL, MA20 REAL, MA60 REAL, ATR REAL
        );
        CREATE TABLE fundamental_monthly_revenues (
            stock_code TEXT, period TEXT, announced_date TEXT, available_date TEXT, revenue REAL, quality TEXT
        );
        """
    )
    start = date(2026, 1, 2)
    dates: list[str] = []
    cur = start
    while len(dates) < 65:
        if cur.weekday() < 5:
            dates.append(cur.strftime("%Y%m%d"))
        cur += timedelta(days=1)
    decision_key = dates[-1]
    decision_iso = f"{decision_key[:4]}-{decision_key[4:6]}-{decision_key[6:8]}"

    for i, dt_k in enumerate(dates):
        mkt_c = 20000.0 - i * 30.0 if bear_market else 20000.0 + i * 30.0
        con.execute("INSERT INTO market_indices VALUES (?, ?, ?, ?)", (dt_k, "發行量加權股價指數", mkt_c, mkt_c))

    # 3 檔測試標的：
    # 0050 (ETF, 應排除)
    # 2330 (符合 H6d + 正營收 YoY)
    # 2317 (符合 H6d 但營收 YoY 為負, 應排除)
    # 2454 (符合 H6d + 正營收 YoY 但只有未來 available_date 與未來 announced_date, 應因無因果營收被排除)
    for sym, name, amt in [("0050", "台灣50", 9e9), ("2330", "台積電", 8e9), ("2317", "鴻海", 7e9), ("2454", "聯發科", 6e9)]:
        for i, dt_k in enumerate(dates):
            c = 100.0 + i * 0.5 if i < 64 else (100.0 + 63 * 0.5) * 0.985
            con.execute("INSERT INTO daily_prices VALUES (?, ?, ?, ?, ?, ?)", (dt_k, sym, name, amt, 1000000.0, c))
        # 最後一日技術指標（符合 Close < MA5, Close > MA20*0.97, Close > MA60, MA20 > MA60）
        last_c = (100.0 + 63 * 0.5) * 0.985
        con.execute(
            "INSERT INTO technical_indicators VALUES (?, ?, ?, ?, ?, ?)",
            (decision_key, sym, last_c * 1.01, last_c * 0.99, last_c * 0.90, last_c * 0.02),
        )

    # 因果月營收
    con.execute("INSERT INTO fundamental_monthly_revenues VALUES ('2330', '2025-02', '2025-03-10', '2025-03-11', 1000, 'observed')")
    con.execute("INSERT INTO fundamental_monthly_revenues VALUES ('2330', '2026-02', '2026-03-10', '2026-03-11', 1200, 'observed')")
    con.execute("INSERT INTO fundamental_monthly_revenues VALUES ('2317', '2025-02', '2025-03-10', '2025-03-11', 1000, 'observed')")
    con.execute("INSERT INTO fundamental_monthly_revenues VALUES ('2317', '2026-02', '2026-03-10', '2026-03-11', 900, 'observed')")
    # 2454 未來可得（不可偷看）
    con.execute("INSERT INTO fundamental_monthly_revenues VALUES ('2454', '2025-02', '2025-03-10', '2025-03-11', 1000, 'observed')")
    con.execute("INSERT INTO fundamental_monthly_revenues VALUES ('2454', '2026-02', '2099-01-01', '2099-01-02', 2000, 'observed')")
    con.commit()
    con.close()
    return decision_iso


def test_h6d_daily_screener_excludes_etf_and_enforces_causal_revenue_and_regime(tmp_path: Path) -> None:
    bull_db = tmp_path / "bull.sqlite"
    decision_iso = _build_synthetic_screener_db(bull_db, bear_market=False)
    report = H6dDailyScreenerService(bull_db, H6dScreenerConfig(liquidity_top_n=200, top_k=3)).screen(decision_iso)

    assert report["regime"]["regime"] == "BULL"
    assert report["regime"]["recommended_max_slots"] == 10
    assert report["universe_evaluated_count"] == 3  # 0050 ETF 被排除
    assert [c["stock_code"] for c in report["candidates"]] == ["2330"]
    assert report["candidates"][0]["revenue_yoy_pct"] == "20.00"
    assert report["exclusion_counts"]["revenue_yoy_missing_or_non_positive"] == 2  # 2317(負成長) 與 2454(未來可得)

    bear_db = tmp_path / "bear.sqlite"
    decision_iso_b = _build_synthetic_screener_db(bear_db, bear_market=True)
    bear_report = H6dDailyScreenerService(bear_db, H6dScreenerConfig(liquidity_top_n=200, top_k=3)).screen(decision_iso_b)
    assert bear_report["regime"]["regime"] == "BEAR"
    assert bear_report["regime"]["recommended_max_slots"] == 3
    assert bear_report["regime"]["exposure_ratio_pct"] == 30
