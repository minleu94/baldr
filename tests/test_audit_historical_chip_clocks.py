from scripts.research.audit_historical_chip_clocks import classify


def test_observation_timezone_and_day_cutoff():
    assert classify('2026-01-02', '2026-01-02T13:20:00+00:00')[0] == 'same_day_by_2120'
    assert classify('2026-01-02', '2026-01-02T13:20:01+00:00')[0] == 'later'
    assert classify('2026-01-02', '2026-01-01T00:00:00+00:00')[0] == 'before_event'
    assert classify('2026-01-02', '2026-01-02T21:00:00')[0] == 'naive'
