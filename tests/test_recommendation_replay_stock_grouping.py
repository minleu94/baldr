"""歷史推薦逐股資料切分的時間、安全與順序契約。"""

from __future__ import annotations

import pandas as pd

from app_module.recommendation_dataframe_provider import RecommendationDataFrameProvider
from app_module.recommendation_replay_service import RecommendationReplayService


class _RecordingScorer:
    def __init__(self) -> None:
        self.inputs: list[pd.DataFrame] = []

    def generate_recommendations(self, stock_data: pd.DataFrame, config: dict) -> pd.DataFrame:
        self.inputs.append(stock_data.copy(deep=True))
        result = stock_data.copy(deep=True)
        result["FinalScore"] = 80 if result["證券代號"].iloc[0] == "0050" else 70
        return result


class _ReasonEngine:
    def generate_reasons(self, latest_row: pd.Series, config: dict) -> list[str]:
        return ["隔離測試"]

    def format_reason_text(self, reasons: list[str], max_reasons: int = 3) -> str:
        return "、".join(reasons[:max_reasons])


def _history() -> pd.DataFrame:
    rows = []
    for index, day in enumerate(pd.date_range("2026-08-01", periods=26, freq="D")):
        for code in (2330 if index % 2 else "2330", "0050", "0001"):
            date_key = int(day.strftime("%Y%m%d"))
            rows.append({
                "日期": date_key,
                "available_date": 20260901 if code in (2330, "2330") and date_key == 20260825 else date_key,
                "證券代號": code,
                "收盤價": 100 + index,
                "成交股數": 1000 + index,
            })
    result = pd.DataFrame(rows)
    result.index = [index // 2 for index in range(len(result))]
    result.attrs["source_pin"] = "synthetic-fixed-source"
    return result


def test_replay_preserves_stock_order_limit_dates_and_duplicate_indexes() -> None:
    history = _history()
    original = history.copy(deep=True)
    provider = RecommendationDataFrameProvider()
    scorer = _RecordingScorer()
    provider.strategy_configurator = scorer
    provider.reason_engine = _ReasonEngine()

    snapshot = RecommendationReplayService(provider).run_snapshot(
        as_of_date="2026-08-25",
        profile_id="isolated-grouping",
        config={"_portfolio_max_stocks": 2, "_portfolio_lookback_days": 120},
        history=history,
        universe=None,
        top_n=2,
        parent_result_id="isolated-parent",
    )

    assert [frame["證券代號"].iloc[0] for frame in scorer.inputs] == ["2330", "0050"]
    assert [len(frame) for frame in scorer.inputs] == [24, 25]
    assert all(frame["日期"].is_monotonic_increasing for frame in scorer.inputs)
    assert all(frame["日期"].max() <= pd.Timestamp("2026-08-25") for frame in scorer.inputs)
    assert all(frame["available_date"].max() <= 20260825 for frame in scorer.inputs)
    assert all(frame.attrs["source_pin"] == "synthetic-fixed-source" for frame in scorer.inputs)
    assert [item["stock_code"] for item in snapshot.recommendations] == ["0050", "2330"]
    assert "unavailable_rows_excluded:1" in snapshot.diagnostics
    pd.testing.assert_frame_equal(history, original)
    assert history.attrs == original.attrs


def test_replay_zero_candidate_limit_does_not_invoke_scorer() -> None:
    provider = RecommendationDataFrameProvider()
    scorer = _RecordingScorer()
    provider.strategy_configurator = scorer
    provider.reason_engine = _ReasonEngine()

    snapshot = RecommendationReplayService(provider).run_snapshot(
        as_of_date="2026-08-25",
        profile_id="isolated-zero",
        config={"_portfolio_max_stocks": 0},
        history=_history(),
        universe=None,
        top_n=2,
        parent_result_id="isolated-parent",
    )

    assert snapshot.recommendations == []
    assert scorer.inputs == []
