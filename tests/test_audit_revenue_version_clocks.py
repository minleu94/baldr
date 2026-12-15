from scripts.research.audit_revenue_version_clocks import classify


def test_missing_and_version_dates_stay_distinct():
    assert classify(None, '2020-01-01') == 'announcement_missing'
    assert classify('2020-01-10', None) == 'version_available_date_missing'
    assert classify('2020-01-10', '2020-01-09') == 'version_before_announcement_invalid'
    assert classify('2020-01-10', '2020-01-10') == 'version_recorded_on_announcement_day'
    assert classify('2020-01-10', '2026-01-10') == 'version_recorded_after_announcement_day'
