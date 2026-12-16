import pytest

from scripts.research.build_credit_conflict_crosscheck import compare


def test_crosscheck_preserves_both_versions():
    row = {'today_raw': 10, 'next_previous_raw': 12}
    assert compare(row, 10000) == 'matches_today'
    assert compare(row, 12000) == 'matches_next_previous'
    assert compare(row, 11000) == 'matches_neither'
    assert compare(row, None) == 'third_source_missing'


def test_crosscheck_rejects_invalid_units_and_nonconflicts():
    row = {'today_raw': 10, 'next_previous_raw': 12}
    for value in (-1000, 10001, True):
        with pytest.raises(ValueError):
            compare(row, value)
    with pytest.raises(ValueError, match='not a conflict'):
        compare({'today_raw': 10, 'next_previous_raw': 10}, 10000)
