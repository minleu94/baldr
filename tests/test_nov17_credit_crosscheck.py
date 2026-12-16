from scripts.research.build_nov17_credit_crosscheck import compare


def test_raw_comparison_never_fills_official_conflicts():
    assert compare(10, {'status': 'equal_raw_proxy', 'raw_value': 10}) == 'raw_equal'
    assert compare(10000, {'status': 'equal_raw_proxy', 'raw_value': 10}) == 'database_equals_official_times_1000'
    assert compare(11, {'status': 'equal_raw_proxy', 'raw_value': 10}) == 'raw_different'
    assert compare(10, {'status': 'source_conflict', 'raw_value': None}) == 'official_conflict_or_missing'
