"""驗證技術指標的行情前處理與 causal kernel 使用相同千分位語義。"""

from __future__ import annotations

import logging
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from analysis_module.technical_analysis.technical_indicators import (
    CAUSAL_INDICATOR_COLUMNS,
    TechnicalIndicatorCalculator,
    calculate_causal_indicators,
)
from app_module.technical_indicator_job import TechnicalIndicatorJob, TechnicalIndicatorJobPorts
from data_module.config import TWStockConfig


def _prices() -> tuple[pd.DataFrame, pd.DataFrame]:
    closes = 1005.0 + np.arange(100) * 0.25
    numeric = pd.DataFrame({
        '日期': pd.bdate_range('2024-01-01', periods=100).strftime('%Y%m%d'),
        '證券代號': '2330',
        '開盤價': closes - 1,
        '最高價': closes + 2,
        '最低價': closes - 2,
        '收盤價': closes,
        '成交股數': 1000,
    })
    grouped = numeric.copy()
    for col in ('開盤價', '最高價', '最低價', '收盤價'):
        grouped[col] = numeric[col].map(lambda value: f'{value:,.2f}')
    grouped.loc[70, '收盤價'] = '1,00.00'
    grouped.loc[80, '收盤價'] = None
    numeric.loc[[70, 80], '收盤價'] = np.nan
    return grouped, numeric


def test_calculator_input_preserves_valid_grouping_and_true_gaps() -> None:
    grouped, numeric = _prices()
    calculator = TechnicalIndicatorCalculator(logging.getLogger('test.technical-input'))
    result = calculator.calculate_all_indicators(grouped, '2330')
    expected = calculate_causal_indicators(numeric)
    assert result is not None
    assert result.loc[0, '收盤價'] == 1005.0
    assert pd.isna(result.loc[70, '收盤價']) and pd.isna(result.loc[80, '收盤價'])
    assert pd.notna(result.loc[69, 'MA60'])
    assert pd.isna(result.loc[70, 'MA20']) and pd.isna(result.loc[80, 'MA20'])
    for column in CAUSAL_INDICATOR_COLUMNS:
        np.testing.assert_allclose(result[column], expected[column], equal_nan=True)

    prefix = calculator.calculate_all_indicators(grouped.iloc[:70], '2330')
    assert prefix is not None
    for column in CAUSAL_INDICATOR_COLUMNS:
        np.testing.assert_allclose(prefix[column], result[column].iloc[:70], equal_nan=True)

    cleaned = calculator.process_price_data(grouped)
    assert cleaned is not None
    assert cleaned.loc[0, '收盤價'] == 1005.0
    assert pd.isna(cleaned.loc[70, '收盤價']) and pd.isna(cleaned.loc[80, '收盤價'])


def test_job_passes_normalized_ohlc_to_indicator_path_without_filling_gaps(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    import data_module.db_manager as db_manager_module
    import app_module.technical_indicator_job as job_module

    grouped, numeric = _prices()
    config = TWStockConfig(data_root=tmp_path / 'data', output_root=tmp_path / 'output', profile='test')
    config.use_sqlite = True
    config.db_file.parent.mkdir(parents=True, exist_ok=True)
    config.db_file.touch()

    class FakeDBManager:
        def __init__(self, _: object) -> None:
            pass

        def execute_query(self, sql: str, params: tuple[object, ...] = ()) -> pd.DataFrame:
            if sql.startswith('PRAGMA table_info'):
                return pd.DataFrame({'name': list(grouped.columns)})
            assert params == ('2330',)
            return grouped.copy(deep=True)

    captured: list[pd.DataFrame] = []
    monkeypatch.setattr(db_manager_module, 'DBManager', FakeDBManager)
    monkeypatch.setattr(job_module, 'validate_excluded_price_frame', lambda _, frame: captured.append(frame.copy(deep=True)))
    checks = iter((False, True))
    job = TechnicalIndicatorJob(TechnicalIndicatorJobPorts(
        config=config, get_indicator_latest_date=lambda _: None, run_process_pool=lambda **_: {},
    ))
    outcome = job.run(target_stock='2330', force_all=True, cancel_callback=lambda: next(checks))
    assert outcome['cancelled'] is True
    assert len(captured) == 1
    values = captured[0]
    assert values.loc[0, '收盤價'] == 1005.0
    assert pd.isna(values.loc[70, '收盤價']) and pd.isna(values.loc[80, '收盤價'])
    for col in ('開盤價', '最高價', '最低價', '收盤價'):
        np.testing.assert_allclose(values[col], numeric[col], equal_nan=True)

    actual = TechnicalIndicatorCalculator(logging.getLogger('test.technical-job')).calculate_all_indicators(values, '2330')
    expected = calculate_causal_indicators(numeric)
    assert actual is not None
    for column in CAUSAL_INDICATOR_COLUMNS:
        np.testing.assert_allclose(actual[column], expected[column], equal_nan=True)
