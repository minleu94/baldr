"""第 14 批回測基準共用與快照切片優化契約與等價性測試。

驗證：
1. score_weight 回測啟用 benchmark 時，等權重基準共用不可變市場切片與凍結快照，
   不重跑 replay_service.run_snapshot，且權益曲線、超額報酬與獨立等權重回測完全一致。
2. RecommendationReplayService.run_snapshot 改用 view 切片後，
   自訂 provider 就地修改傳入資料仍不會污染呼叫端 history，且 available_date PIT 過濾完全一致。
3. RecommendationDataFrameProvider 在單調遞增日期下先切出 lookback 視窗再正規化，
   與打散日期／字串日期 fallback 路徑產出的推薦排序與分數完全一致。
"""

from __future__ import annotations

from datetime import date, timedelta
from decimal import Decimal
import pandas as pd
import pytest

from app_module.recommendation_dataframe_provider import RecommendationDataFrameProvider
from app_module.recommendation_portfolio_backtest_service import (
    RecommendationPortfolioBacktestService,
)
from app_module.recommendation_replay_service import RecommendationReplayService


def _make_history(num_days: int = 120, num_stocks: int = 8) -> pd.DataFrame:
    base = date(2026, 1, 2)
    days = []
    cur = base
    while len(days) < num_days:
        if cur.weekday() < 5:
            days.append(cur)
        cur += timedelta(days=1)

    rows = []
    for day_idx, d in enumerate(days):
        for s_idx in range(num_stocks):
            code = f"{2300 + s_idx}"
            base_price = 50.0 + s_idx * 10.0 + day_idx * (0.15 + 0.03 * s_idx)
            rows.append(
                {
                    "日期": pd.Timestamp(d),
                    "證券代號": code,
                    "證券名稱": f"股{code}",
                    "開盤價": round(base_price, 2),
                    "最高價": round(base_price * 1.02, 2),
                    "最低價": round(base_price * 0.98, 2),
                    "收盤價": round(base_price * 1.005, 2),
                    "成交股數": 500_000 + s_idx * 50_000,
                }
            )
    return pd.DataFrame(rows)


@pytest.mark.parametrize("late_publication", [False, True])
def test_score_weight_benchmark_shares_prepared_context_and_matches_standalone_equal_weight(
    late_publication: bool,
) -> None:
    history = _make_history(num_days=60, num_stocks=6)
    if late_publication:
        history["available_date"] = history["日期"].where(
            history["日期"] == history["日期"].min(), history["日期"] + pd.Timedelta(days=1),
        ).dt.strftime("%Y%m%d")
    original_snapshot = history.copy(deep=True)
    provider_calls: list[str] = []

    def deterministic_provider(frame: pd.DataFrame, config: dict, top_n: int) -> list[dict]:
        as_of = frame["日期"].max().strftime("%Y-%m-%d")
        provider_calls.append(as_of)
        codes = sorted(frame["證券代號"].unique())[:top_n]
        return [
            {
                "stock_code": code,
                "stock_name": f"股{code}",
                "total_score": float(100 - idx * 15),
                "factor_scores": {"momentum": float(100 - idx * 15)},
            }
            for idx, code in enumerate(codes)
        ]

    service = RecommendationPortfolioBacktestService(deterministic_provider)
    start_date = history["日期"].min().strftime("%Y-%m-%d")
    end_date = history["日期"].max().strftime("%Y-%m-%d")

    score_result = service._run_next_open_portfolio(
        start_date=start_date,
        end_date=end_date,
        profile_id="batch14_test",
        config={"regime": "neutral"},
        history=history,
        initial_capital=Decimal("1000000"),
        rebalance_frequency="weekly",
        top_n=3,
        allocation_method="score_weight",
        holding_days=10,
        stop_loss_pct=Decimal("0.08"),
        take_profit_pct=Decimal("0.15"),
        max_participation_rate=Decimal("0.05"),
        fee_bps=Decimal("14.25"),
        slippage_bps=Decimal("5"),
        tax_bps=Decimal("30"),
        lot_size=1000,
        check_cancel=None,
        include_benchmark=True,
    )

    # 基準回測必須直接重用凍結快照，不再重複呼叫 provider
    assert len(provider_calls) == len(score_result.snapshots)
    pd.testing.assert_frame_equal(history, original_snapshot)

    # 與獨立執行的 equal_weight 基準逐點比對（權益、報酬基點、超額基點、曲線）
    frozen_map = {snap.as_of_date: snap.recommendations for snap in score_result.snapshots}
    standalone_eq_service = RecommendationPortfolioBacktestService(
        lambda frame, *_: frozen_map.get(frame["日期"].max().strftime("%Y-%m-%d"), [])
    )
    standalone_eq = standalone_eq_service._run_next_open_portfolio(
        start_date=start_date,
        end_date=end_date,
        profile_id="batch14_test",
        config={"regime": "neutral"},
        history=history,
        initial_capital=Decimal("1000000"),
        rebalance_frequency="weekly",
        top_n=3,
        allocation_method="equal_weight",
        holding_days=10,
        stop_loss_pct=Decimal("0.08"),
        take_profit_pct=Decimal("0.15"),
        max_participation_rate=Decimal("0.05"),
        fee_bps=Decimal("14.25"),
        slippage_bps=Decimal("5"),
        tax_bps=Decimal("30"),
        lot_size=1000,
        check_cancel=None,
        include_benchmark=False,
    )

    bench = score_result.details["benchmark_results"]
    assert bench["status"] == "comparable"
    assert bench["equity_curve"] == standalone_eq.equity_curve.to_dict("records")
    expected_baseline_equity = Decimal(str(standalone_eq.summary["ending_equity_cents"])) / Decimal("100")
    score_equity = Decimal(str(score_result.summary["ending_equity_cents"])) / Decimal("100")
    assert bench["benchmarks"]["benchmark"]["return_bp"] == int(
        ((expected_baseline_equity / Decimal("1000000") - Decimal("1")) * Decimal("10000")).quantize(
            Decimal("1")
        )
    )
    assert score_result.summary["benchmark_excess_return_bp"] == bench["benchmarks"]["benchmark"]["excess_return_bp"]
    assert score_equity != Decimal("0")


def test_replay_service_protects_caller_history_and_preserves_pit_available_date() -> None:
    history = _make_history(num_days=20, num_stocks=3)
    history["available_date"] = history["日期"]
    # 將某筆過往日期的列設成未來才可得，確認 PIT 過濾不會漏掉
    cutoff = history["日期"].unique()[10]
    history.loc[0, "available_date"] = pd.Timestamp(cutoff) + pd.Timedelta(days=5)
    before = history.copy(deep=True)

    observed_rows: list[int] = []

    def mutating_provider(frame: pd.DataFrame, config: dict, top_n: int) -> list[dict]:
        observed_rows.append(len(frame))
        # 故意就地竄改，驗證不污染外部 history
        frame["收盤價"] = -999.0
        return []

    replay = RecommendationReplayService(mutating_provider)
    snap = replay.run_snapshot(
        as_of_date=pd.Timestamp(cutoff).strftime("%Y-%m-%d"),
        profile_id="pit_test",
        config={},
        history=history,
        universe=None,
        top_n=3,
    )

    assert "unavailable_rows_excluded:1" in snap.diagnostics
    assert observed_rows == [11 * 3 - 1]
    pd.testing.assert_frame_equal(history, before)


def test_dataframe_provider_lookback_pretrim_matches_string_date_fallback() -> None:
    history = _make_history(num_days=140, num_stocks=6)
    str_dated = history.copy(deep=True)
    str_dated["日期"] = str_dated["日期"].dt.strftime("%Y-%m-%d")

    provider = RecommendationDataFrameProvider()
    cfg = {"_portfolio_lookback_days": 60, "_portfolio_max_stocks": 10}
    as_of = history["日期"].max().date()

    fast_res = provider.run_with_as_of_handoff(history, dict(cfg), 3, as_of)
    fallback_res = provider.run_with_as_of_handoff(str_dated, dict(cfg), 3, as_of)

    assert fast_res.project_v1_rows() == fallback_res.project_v1_rows()
