from datetime import datetime, timedelta
from decimal import Decimal
import pytest

from scripts.research.credit_proxy_features import reduction, reduction_over_sessions


def test_reduction_checks_time_identity_and_conflicts():
    cutoff = datetime.fromisoformat('2026-12-16T06:00:00+08:00')
    first = {'venue': 'twse', 'symbol': '2330', 'report_date': '20261118',
             'available_at': cutoff, 'source_hashes': ('a', 'b'),
             'values': {'margin': {'status': 'equal_raw_proxy', 'raw_value': 100}}}
    last = {**first, 'report_date': '20261214',
            'values': {'margin': {'status': 'equal_raw_proxy', 'raw_value': 75}}}
    assert reduction(first, last, field='margin', decision_at=cutoff)['value'] == Decimal('0.25')
    assert reduction(first, last, field='margin', decision_at=cutoff - timedelta(seconds=1))['tier'] == 'D'
    with pytest.raises(ValueError, match='mismatch'):
        reduction(first, {**last, 'symbol': '9999'}, field='margin', decision_at=cutoff)
    last['values']['margin']['status'] = 'source_conflict'
    assert reduction(first, last, field='margin', decision_at=cutoff)['value'] is None


def test_horizon_is_counted_from_calendar():
    from datetime import date
    cutoff = datetime.fromisoformat('2026-12-16T06:00:00+08:00')
    base = {'venue': 'twse', 'symbol': '2330', 'available_at': cutoff, 'source_hashes': ('a', 'b'),
            'values': {'margin': {'status': 'equal_raw_proxy', 'raw_value': 100}}}
    first, last = {**base, 'report_date': '20261201'}, {**base, 'report_date': '20261203'}
    calendar = [date(2026, 12, day) for day in (1, 2, 3)]
    assert reduction_over_sessions(first, last, field='margin', decision_at=cutoff, sessions=calendar, horizon=2)['horizon_sessions'] == 2
    with pytest.raises(ValueError, match='horizon mismatch'):
        reduction_over_sessions(first, last, field='margin', decision_at=cutoff, sessions=calendar, horizon=20)
