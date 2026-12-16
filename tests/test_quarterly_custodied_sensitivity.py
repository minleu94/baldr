from datetime import date, datetime, timezone

import pytest

from scripts.research.build_quarterly_custodied_sensitivity import eligible_date, evaluate


def test_index_clock_requires_next_taipei_day():
    known = datetime.fromisoformat('2026-11-15T00:03:10+00:00')
    assert not eligible_date(known, date(2026, 11, 15))
    assert eligible_date(known, date(2026, 11, 16))


def test_clock_rejects_naive_or_datetime_decision():
    with pytest.raises(ValueError):
        eligible_date(datetime(2026, 11, 15), date(2026, 11, 16))
    with pytest.raises(ValueError):
        eligible_date(datetime.now(timezone.utc), datetime.now(timezone.utc))


def test_before_custody_has_no_proxy():
    custody = {'index_known_at': '2026-11-15T00:03:10+00:00',
               'symbols': [{'symbol': str(n)} for n in range(117)]}
    result = evaluate(custody, date(2026, 10, 5))
    assert result['rows'] == []
    assert result['counts'] == {'not_yet_available': 117, 'proxy_complete_rows': 0,
                                'main_rows': 0, 'formal_rows': 0}


def test_duplicate_symbols_fail_closed():
    custody = {'index_known_at': '2026-11-15T00:03:10+00:00',
               'symbols': [{'symbol': 'same'} for _ in range(117)]}
    with pytest.raises(ValueError):
        evaluate(custody, date(2026, 10, 5))
