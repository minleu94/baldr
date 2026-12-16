from datetime import date, timedelta
from decimal import Decimal

import pytest

from scripts.research.build_h20_exploratory_price_features import feature_row


def test_only_previous_sessions_and_missing_values_are_preserved():
    days = [(date(2021, 1, 1) + timedelta(days=i)).isoformat() for i in range(21)]
    series = {day: ['100', '110', '90', '100', '1000', '100000'] for day in days}
    original = feature_row('2330', days[20], days[:20], {'2330': series})
    assert original['status'] == 'candidate'
    assert Decimal(original['features']['amount_ratio_5_20']) == 1
    assert Decimal(original['features']['mean_intraday_range_20']) == Decimal('0.2')
    series[days[20]] = ['1', '999', '1', '2', '999999', '999999']
    assert feature_row('2330', days[20], days[:20], {'2330': series}) == original
    del series[days[0]]
    assert feature_row('2330', days[20], days[:20], {'2330': series})['status'] == 'missing_bar'
    with pytest.raises(ValueError, match='window'):
        feature_row('2330', days[20], days[1:], {'2330': series})
