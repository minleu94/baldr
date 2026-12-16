import pytest
from scripts.research.compare_v27_flow_candidate_window import FEATURES, compare


def test_same_denominator_and_available_date():
    feature = FEATURES[0]
    rows = [{'symbol': 'a', 'lags': {'1': {'values': {feature: '1'}}, '2': {'values': {feature: '2'}}}},
            {'symbol': 'b', 'lags': {'1': {'values': {}}, '2': {'values': {feature: '3'}}}}]
    original = {'a': {'values': {feature: '1'}, 'available_dates': {feature: '2022-01-20'}},
                'b': {'values': {feature: '3'}, 'available_dates': {feature: '2022-01-21'}}}
    counts = compare(rows, original, '2022-01-20')
    assert counts['1'][feature] == {'equal': 1, 'both_missing': 1}
    assert counts['2'][feature] == {'changed': 1, 'added_candidate': 1}
    with pytest.raises(ValueError):
        compare(rows + rows[:1], original, '2022-01-20')
