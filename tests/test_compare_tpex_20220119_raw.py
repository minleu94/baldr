from scripts.research.compare_tpex_20220119_raw import classify


def test_comparison_never_treats_missing_as_zero():
    assert classify(0, 0) == 'equal'
    assert classify(None, 0) == 'candidate_missing'
    assert classify(0, None) == 'official_missing'
    assert classify(None, None) == 'both_missing'
    assert classify(1, 2) == 'different'
    assert classify(True, 1) == 'invalid'
