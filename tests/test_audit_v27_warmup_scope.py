from datetime import date, timedelta

import pytest

from scripts.research.audit_v27_warmup_scope import measure


def test_gap_is_measured_in_calendar_sessions_and_counts_candidate_rows():
    days = [(date(2024, 1, 1) + timedelta(days=i)).isoformat() for i in range(60)]
    prices = {'a': {day: [1] * 6 for i, day in enumerate(days) if not 22 <= i < 29}}
    members = {day: ['a'] for day in days}
    result = measure(days, prices, members)
    assert result['counts']['reset_events'] == 1
    assert result['counts']['return20_warmup_rows'] == 20
    assert result['affected_return20_symbols'] == 1
    assert result['counts']['legacy_candidate_rows'] == 33


def test_price_dates_outside_calendar_rejected():
    with pytest.raises(ValueError, match='outside calendar'):
        measure(['2024-01-01'], {'a': {'2024-01-02': [1] * 6}}, {})
