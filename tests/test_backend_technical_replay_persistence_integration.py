"""隔離技術指標發布、歷史 replay 與保存件同版串接。"""

import sqlite3
from uuid import UUID

import pandas as pd

from analysis_module.technical_analysis.technical_date_support import safe_convert_technical_dates
from app_module.recommendation.composition import build_recommendation_composition
import app_module.recommendation_dataframe_provider as provider_module
from app_module.recommendation_dataframe_provider import RecommendationDataFrameProvider
from app_module.recommendation_replay_service import RecommendationReplayService
from app_module.update_service import UpdateService
from tests.test_technical_indicator_incremental_recovery import _config_with_prices


def test_isolated_technical_publish_replay_and_canonical_save_reopen(tmp_path, monkeypatch):
    config = _config_with_prices(tmp_path)
    result = UpdateService(config).calculate_technical_indicators(technical_process_pool=False)
    assert result["success"] is True

    with sqlite3.connect(config.db_file) as connection:
        prices = pd.read_sql_query(
            'SELECT 日期, 證券代號, 開盤價, 最高價, 最低價, 收盤價, 成交股數 FROM daily_prices',
            connection,
        )
        indicators = pd.read_sql_query(
            'SELECT 日期, 證券代號, RSI FROM technical_indicators', connection,
        )
    for frame in (prices, indicators):
        frame["日期"] = safe_convert_technical_dates(frame["日期"])
        assert frame["日期"].notna().all()
    history = prices.merge(indicators, on=["日期", "證券代號"], validate="one_to_one")
    assert len(history) == 380
    history["available_date"] = history["日期"]
    history["證券名稱"] = history["證券代號"]
    monkeypatch.setattr(provider_module, "uuid4", lambda: UUID(int=1))
    as_of = sorted(history["日期"].unique())[-2]
    kwargs = dict(as_of_date=as_of, profile_id="b09-isolated",
                  config={"_portfolio_max_stocks": 2, "_portfolio_lookback_days": 200},
                  universe=None, top_n=2, parent_result_id="b09-isolated-parent")
    full = RecommendationReplayService(RecommendationDataFrameProvider()).run_snapshot(
        history=history, **kwargs,
    )
    truncated = RecommendationReplayService(RecommendationDataFrameProvider()).run_snapshot(
        history=history[history["日期"] <= as_of].copy(), **kwargs,
    )
    assert full.recommendations == truncated.recommendations
    assert full.canonical_execution is not None
    assert truncated.canonical_execution is not None
    assert full.canonical_execution.decision == truncated.canonical_execution.decision

    composition = build_recommendation_composition(config)
    receipt = composition.save_service.save_execution(full.canonical_execution)
    reopened = composition.queries.get(receipt.result_id)
    assert reopened is not None
    assert reopened.execution == full.canonical_execution
    assert reopened.payload_hash == receipt.payload_hash
