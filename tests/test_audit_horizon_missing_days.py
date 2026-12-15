import pytest

from scripts.research.audit_horizon_missing_days import count_days


def test_joint_complete_counts_no_filling_or_dropping():
    days = [{'a': [10, 0, 5, 2], 'b': [10, 1, 9, 1]},
            {'a': [10, 0, 3, 1], 'b': [10, 0, 4, 1]}]
    report = count_days(days, ('a', 'b'))
    assert report == {'days': 2, 'complete_by_model': {'a': 2, 'b': 1}, 'joint_complete_days': 1}
    with pytest.raises(ValueError, match='slots'):
        count_days([{'a': [9, 0, 1, 1]}], ('a',))
