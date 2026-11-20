"""驗證 ScoringEngine 的 latest_only=True 尾段最佳化與全歷史計算在最後一列等價。"""
from __future__ import annotations

import numpy as np
import pandas as pd

from decision_module.scoring_engine import ScoringEngine
from decision_module.strategy_configurator import StrategyConfigurator


def _make_sample_df(rows: int = 80) -> pd.DataFrame:
    dates = pd.date_range("2020-01-01", periods=rows, freq="B").strftime("%Y-%m-%d")
    base = 100.0 + np.sin(np.linspace(0, 6 * np.pi, rows)) * 5.0
    return pd.DataFrame(
        {
            "日期": dates,
            "證券代號": "2330",
            "開盤價": base * 0.99,
            "最高價": base * 1.02,
            "最低價": base * 0.98,
            "收盤價": base,
            "成交股數": np.linspace(1_000_000, 3_000_000, rows),
        }
    )


def _sample_config() -> dict:
    return {
        "weights": {"pattern": 3000, "technical": 5000, "volume": 2000},
        "patterns": {"selected": ["旗形", "三角形", "矩形", "V形反轉"]},
        "signals": {"technical_indicators": ["RSI"], "volume_conditions": ["increasing"]},
        "technical": {"RSI": {"period": 14}},
        "filters": {},
    }


def test_latest_only_matches_full_history_on_final_row() -> None:
    df = _make_sample_df(80)
    config = _sample_config()
    engine = ScoringEngine()

    full_pat = engine.calculate_pattern_score(df, config, latest_only=False)
    tail_pat = engine.calculate_pattern_score(df, config, latest_only=True)

    assert len(tail_pat) == len(full_pat)
    assert tail_pat.iloc[-1] == full_pat.iloc[-1]
    assert tail_pat.attrs["pattern_evidence"][-1] == full_pat.attrs["pattern_evidence"][-1]

    full_total = engine.calculate_total_score(df, config, latest_only=False)
    tail_total = engine.calculate_total_score(df, config, latest_only=True)

    for col in ("PatternScore", "IndicatorScore", "VolumeScore", "TotalScore", "FinalScore", "PatternNames", "Pattern_Signal", "PatternAgeDays"):
        if col in full_total.columns:
            assert tail_total[col].iloc[-1] == full_total[col].iloc[-1]


def test_strategy_configurator_supports_legacy_mock_without_latest_only(monkeypatch) -> None:
    df = _make_sample_df(30)
    config = _sample_config()
    configurator = StrategyConfigurator()
    orig = configurator.scoring_engine.calculate_total_score

    def legacy_mock(df_arg, config_arg, regime=None):
        return orig(df_arg, config_arg, regime=regime)

    monkeypatch.setattr(configurator.scoring_engine, "calculate_total_score", legacy_mock)
    result = configurator.generate_recommendations(df, config)
    assert len(result) == 1
