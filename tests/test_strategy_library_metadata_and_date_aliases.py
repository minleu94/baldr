"""回歸測試：三支策略執行器的全空日期別名欄處理與九支策略 metadata 完整性。"""

from __future__ import annotations

import pandas as pd
from pandas.testing import assert_frame_equal
import pytest

import decision_module.strategies  # noqa: F401 - 觸發策略註冊
from app_module.registered_strategy_spec import registered_strategy_spec
from decision_module.strategies.registry import StrategyRegistry


def _sample_ohlcv(rows: int = 85) -> pd.DataFrame:
    dates = pd.bdate_range("2025-01-02", periods=rows)
    base = [100.0 + i * 0.5 for i in range(rows)]
    return pd.DataFrame(
        {
            "開盤價": [p - 0.5 for p in base],
            "最高價": [p + 1.0 for p in base],
            "最低價": [p - 1.0 for p in base],
            "收盤價": base,
            "成交股數": [100000 + i * 500 for i in range(rows)],
        },
        index=dates,
    )


@pytest.mark.parametrize(
    "strategy_id",
    [
        "baldr_bollinger_basic_v1",
        "baldr_bollinger_squeeze_v1",
        "baldr_trend_pullback_h6d_v1",
    ],
)
def test_all_null_legacy_date_aliases_do_not_override_verified_date_index(strategy_id: str) -> None:
    """SQLite 舊 schema 全空日期別名欄不應干擾已核驗的日期索引。"""
    source = _sample_ohlcv()
    spec = registered_strategy_spec(strategy_id, config={})
    executor = StrategyRegistry.get_executor(spec)

    expected = executor.generate_signals(source, spec)
    with_empty_aliases = source.assign(Date=None, date=None, trade_date=None, trading_date=None)
    original = with_empty_aliases.copy(deep=True)

    actual = executor.generate_signals(with_empty_aliases, spec)

    assert_frame_equal(actual, expected)
    assert_frame_equal(with_empty_aliases, original)


@pytest.mark.parametrize(
    "strategy_id",
    [
        "baldr_bollinger_basic_v1",
        "baldr_bollinger_squeeze_v1",
        "baldr_trend_pullback_h6d_v1",
    ],
)
def test_partially_invalid_date_alias_is_not_discarded(strategy_id: str) -> None:
    """部分缺值的日期別名欄不得被默默丟棄，仍須由因果指標驗證擋下。"""
    source = _sample_ohlcv().assign(Date=None)
    source.loc[source.index[0], "Date"] = "2025-01-02"
    spec = registered_strategy_spec(strategy_id, config={})
    executor = StrategyRegistry.get_executor(spec)

    with pytest.raises(ValueError, match="含無效日期"):
        executor.generate_signals(source, spec)


def test_all_registered_strategies_expose_complete_library_metadata() -> None:
    """策略庫九支已登記策略皆應提供完整的說明、規則與資料／成本假設欄位。"""
    strategies = StrategyRegistry.list_strategies()
    assert len(strategies) >= 9
    required_fields = (
        "family",
        "description",
        "entry",
        "exit",
        "regime",
        "risk_description",
        "required_features",
        "data_assumptions",
    )
    for strategy_id, meta in strategies.items():
        for field_name in required_fields:
            value = meta.get(field_name)
            assert value not in (None, "", []), f"{strategy_id} 缺少 metadata 欄位: {field_name}"
        # 來源資格與交易成本由外部審核／回測設定決定，不應由策略自身 metadata 自宣
        assert "qualification" not in meta
        assert "cost" not in meta

    for score_id in ("momentum_aggressive_v1", "stable_conservative_v1"):
        meta = strategies[score_id]
        params = meta.get("params")
        default_params = meta.get("default_params")
        assert isinstance(params, dict) and isinstance(default_params, dict)
        assert set(params.keys()) == set(default_params.keys())
        for key, default_val in default_params.items():
            assert params[key]["default"] == default_val
            assert params[key].get("description")
