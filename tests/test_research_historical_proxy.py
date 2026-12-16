from datetime import date, datetime
from decimal import Decimal
import pytest

from ml_module.research_historical_proxy import FIELDS, historical_proxy_features


def example():
    tables = {}
    for table, names in FIELDS.items():
        source = {'source_version': table, 'observed_at': '2026-12-16T04:00:00+00:00',
                  'available_date': None, 'values': {name: 10 for name in names}}
        tables[table] = {'sources': {'historical': source},
                         'fields': {name: {'status': 'single_source', 'value': 10} for name in names}}
    return {'decision_day': '2017-01-06', 'symbol': '2330',
            'lags': {'1': {'source_day': '2017-01-05', 'tables': tables}}}


def run(row):
    return historical_proxy_features(
        row, decision_at=datetime.fromisoformat('2017-01-06T21:20:00+08:00'), lag=1,
        sessions=(date(2017, 1, 4), date(2017, 1, 5), date(2017, 1, 6)),
        allowed_versions={table: frozenset([table]) for table in FIELDS})


def test_retrospective_clock_is_preserved_and_never_promoted():
    result = run(example())
    assert result['values']['margin_balance'] == Decimal(10)
    assert result['source_evidence']['margin_balance'][0]['observed_after_decision']
    assert result['source_evidence']['margin_balance'][0]['observed_at'] == '2026-12-16T04:00:00+00:00'
    assert result['tier'] == 'C_proxy_only' and result['formal_pit'] is False


def test_conflicts_late_declared_dates_and_mismatch_are_excluded():
    row = example()
    flow = row['lags']['1']['tables']['institutional_flows']
    flow['fields']['dealer_net']['status'] = 'conflict'
    flow['sources']['historical']['values']['foreign_investor_net'] = 99
    credit = row['lags']['1']['tables']['credit_transactions']
    credit['sources']['historical']['available_date'] = '2017-01-06'
    result = run(row)
    assert result['excluded']['dealer_net'] == 'conflict'
    assert result['excluded']['foreign_investor_net'] == 'source_value_mismatch'
    assert result['excluded']['margin_balance'] == 'declared_availability_after_decision'


def test_source_day_must_match_market_calendar_lag():
    row = example()
    row['lags']['1']['source_day'] = '2017-01-04'
    with pytest.raises(ValueError):
        run(row)


def test_observation_before_source_day_is_excluded():
    row = example()
    row['lags']['1']['tables']['credit_transactions']['sources']['historical']['observed_at'] = '2017-01-04T23:00:00+08:00'
    result = run(row)
    assert result['excluded']['margin_balance'] == 'invalid_source_clock'
    assert result['excluded']['short_balance'] == 'invalid_source_clock'
