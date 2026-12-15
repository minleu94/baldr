from datetime import date, datetime
from dataclasses import replace
from decimal import Decimal
import sqlite3
from types import SimpleNamespace

from ml_module.pit_interval_qualification import append_intervals, create_research_ledger
from ml_module.research_feature_matrix_qualification import qualify_matrix
from ml_module.research_monthly_revenue import RevenueObservation
from ml_module.research_revenue_proxy_matrix import revenue_proxy_rows


def test_freshness_and_clock_reach_matrix_without_main_promotion():
    cutoff = datetime.fromisoformat('2024-12-02T21:00:00+08:00')
    def obs(period, value, stamp):
        return RevenueObservation(period, Decimal(value), date(2024, 11, 29),
                                  datetime.fromisoformat(stamp), 'unverified-source')
    old = [obs('2024-01', '100', '2024-11-30T12:00:00+08:00'),
           obs('2024-02', '110', '2024-11-30T12:00:00+08:00')]
    same_day = [*old, obs('2024-03', '120', '2024-12-02T10:00:00+08:00')]
    rows, intervals = revenue_proxy_rows({'a': old, 'b': same_day, 'c': []},
                                         decision_at=cutoff, max_age_months=10)
    feature = 'revenue_proxy.revenue_mom'
    definition = SimpleNamespace(feature_id=feature, formal_training_eligible=False, is_numeric_feature=True)
    with sqlite3.connect(':memory:') as db:
        create_research_ledger(db)
        append_intervals(db, intervals)
        result = qualify_matrix(db, rows, [definition])
    assert result['main_rows'].tolist() == [False, False, False]
    assert result['proxy_rows'].tolist() == [True, False, False]
    assert rows[1].values[feature] is None
    stale, _ = revenue_proxy_rows({'a': old}, decision_at=cutoff, max_age_months=9)
    assert stale[0].values[feature] is None
    future = obs('2024-03', '999', '2024-12-03T10:00:00+08:00')
    changed, _ = revenue_proxy_rows({'a': old + [future]}, decision_at=cutoff, max_age_months=10)
    assert changed[0] == rows[0]


def test_invalid_symbol_is_isolated_and_future_bad_value_cannot_change_past():
    cutoff = datetime.fromisoformat('2024-12-02T21:00:00+08:00')
    source = [RevenueObservation('2024-01', Decimal(100), date(2024, 11, 29),
                                 datetime.fromisoformat('2024-11-30T12:00:00+08:00'), 'source'),
              RevenueObservation('2024-02', Decimal(110), date(2024, 11, 29),
                                 datetime.fromisoformat('2024-11-30T12:00:00+08:00'), 'source')]
    bad = replace(source[1], value=Decimal('NaN'))
    future_bad = replace(bad, available_at=datetime.fromisoformat('2024-12-03T12:00:00+08:00'))
    rows, intervals = revenue_proxy_rows({'good': source + [future_bad], 'bad': [source[0], bad]},
                                         decision_at=cutoff, max_age_months=10)
    feature = 'revenue_proxy.revenue_mom'
    assert rows[0].values[feature] == Decimal('0.1')
    assert rows[1].values[feature] is None
    assert {i.reason for i in intervals if i.symbol == 'bad'} == {'invalid_revenue_observation'}
    assert {i.tier for i in intervals if i.symbol == 'bad'} == {'D'}
    assert revenue_proxy_rows({'good': source}, decision_at=cutoff, max_age_months=10)[0][0] == rows[0]
