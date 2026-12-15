from scripts.research.audit_2371_revenue_revision import classify


def test_compare_both_versions_without_imputing_missing():
    notice = {'before_value': 100, 'after_value': 90}
    assert classify(100, notice) == 'equals_announced_before'
    assert classify(90, notice) == 'equals_announced_after'
    assert classify('90', notice) == 'equals_announced_after'
    assert classify('90.0', notice) == 'noninteger_or_missing'
    assert classify(None, notice) == 'noninteger_or_missing'
    assert classify(95, notice) == 'different_value'
