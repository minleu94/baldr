import numpy as np
import pytest

from colab_distribution.v27_horizon_coverage import HORIZONS, compare, describe


def dataset(days, symbols, values):
    return {'days': np.array(days), 'symbols': np.array(symbols), 'X': np.array(values, dtype=float),
            'Y': {h: np.array([1.0] + [np.nan] * (len(days) - 1)) for h in HORIZONS}}


def test_coverage_matches_stock_day_and_keeps_missing_separate():
    before = dataset(['2022-01-01', '2022-01-01', '2023-01-02'], ['a', 'b', 'c'],
                     [[1, np.nan], [2, 5], [4, 8]])
    after = dataset(['2022-01-01', '2022-01-01', '2023-01-02'], ['b', 'a', 'd'],
                    [[3, np.nan], [1, 7], [4, 8]])
    result = compare(before, after, ['x', 'y'])
    assert (result['common_rows'], result['before_only_rows'], result['after_only_rows']) == (2, 1, 1)
    assert result['changed_finite_ranks']['x'] == 1
    assert result['became_missing']['y'] == 1
    assert result['became_finite']['y'] == 1
    summary = describe(before, ['x', 'y'])
    assert summary['2022']['rows'] == 2 and summary['2022']['finite_labels']['20'] == 1
    with pytest.raises(ValueError, match='duplicate'):
        compare(dataset(['2022-01-01'] * 2, ['a'] * 2, [[1], [2]]), after, ['x'])
