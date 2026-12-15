from datetime import date

from scripts.research.audit_chip_next_session_clock import classify


def test_next_session_clock_and_conservative_date_only():
    base = {'recorded_observed_at': '2026-08-26T21:20:00+08:00',
            'recorded_available_date': None}
    day = date(2026, 8, 26)
    assert classify(base, day) == 'recorded_clock_pass'
    assert classify({**base, 'recorded_observed_at': '2026-08-26T21:20:01+08:00'}, day) == 'recorded_after_next_decision'
    assert classify({**base, 'recorded_available_date': '2026-08-26'}, day) == 'date_only_not_prior_to_decision'
