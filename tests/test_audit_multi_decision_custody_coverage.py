from datetime import date, timedelta

from scripts.research.audit_multi_decision_custody_coverage import summarize_windows


def test_windows_retain_exact_missing_days():
    days = [date(2026, 1, 1) + timedelta(days=i) for i in range(60)]
    result = summarize_windows(days, set(days) - {days[-3]})
    assert result['5']['both_market_candidate_days'] == 4
    assert result['20']['missing_days'] == [days[-3].isoformat()]
    assert result['60']['both_market_candidate_days'] == 59
