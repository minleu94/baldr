from datetime import date, timedelta
from decimal import Decimal as D

import pytest

from ml_module.research_causal_price_features import PriceBar, build_price_features


def bar(close):
    return PriceBar(close, close, close, D('100'), D('1000000'))


def test_long_gap_resets_warmup_and_pre_gap_history_cannot_leak():
    days = [(date(2024, 1, 1) + timedelta(days=i)).isoformat() for i in range(60)]
    bars = {day: bar(D(100 + i)) for i, day in enumerate(days) if not 22 <= i < 29}
    result = build_price_features(days, bars, {})
    assert result[days[29]]['observations_since_reset'] == 1
    assert 'return_5' not in result[days[33]]['features']
    assert 'return_5' in result[days[34]]['features']
    assert 'return_20' not in result[days[48]]['features']
    assert 'return_20' in result[days[49]]['features']
    altered = dict(bars)
    altered[days[0]] = bar(D(200))
    assert build_price_features(days, altered, {})[days[49]] == result[days[49]]


def test_corporate_action_and_future_perturbation():
    days = [(date(2024, 1, 1) + timedelta(days=i)).isoformat() for i in range(8)]
    bars = {day: bar(D(100) if i < 3 else D(90)) for i, day in enumerate(days)}
    result = build_price_features(days, bars, {days[3]: D('0.9')})
    assert result[days[5]]['features']['return_5'] == 0
    changed = dict(bars)
    changed[days[7]] = bar(D(120))
    assert build_price_features(days, changed, {days[3]: D('0.9'), days[7]: D('0.5')})[days[5]] == result[days[5]]


def test_gap_below_threshold_bridges_actions_and_invalid_data_fails():
    days = [(date(2024, 1, 1) + timedelta(days=i)).isoformat() for i in range(8)]
    bars = {day: bar(D(100) if i < 2 else D(90)) for i, day in enumerate(days) if i != 2}
    result = build_price_features(days, bars, {days[2]: D('0.9')})
    assert result[days[6]]['features']['return_5'] == 0
    with pytest.raises(ValueError):
        build_price_features(days, bars, {days[2]: D(0)})
    with pytest.raises(ValueError):
        build_price_features(days[:-1], bars, {})


def test_high_240_requires_full_window_and_ignores_future():
    days = [(date(2023, 1, 1) + timedelta(days=i)).isoformat() for i in range(241)]
    bars = {day: bar(D(100 + i)) for i, day in enumerate(days)}
    result = build_price_features(days, bars, {})
    assert 'distance_high_240' not in result[days[60]]['features']
    assert 'distance_high_240' not in result[days[238]]['features']
    assert result[days[239]]['features']['distance_high_240'] == 0
    altered = {**bars, days[240]: bar(D(1000))}
    assert build_price_features(days, altered, {})[days[239]] == result[days[239]]


def test_volume_rewarms_after_action_including_missing_price_day():
    days = [(date(2024, 1, 1) + timedelta(days=i)).isoformat() for i in range(45)]
    bars = {day: bar(D(100)) for i, day in enumerate(days) if i != 22}
    result = build_price_features(days, bars, {days[22]: D('0.5')})
    assert 'average_volume_20' in result[days[21]]['features']
    assert 'average_volume_20' not in result[days[41]]['features']
    assert result[days[42]]['features']['average_volume_20'] == D('100')
    assert 'dollar_volume_ratio_5_20' in result[days[23]]['features']
    changed = {**bars, days[44]: bar(D(500))}
    assert build_price_features(days, changed, {days[22]: D('0.5'), days[44]: D('0.9')})[days[42]] == result[days[42]]
