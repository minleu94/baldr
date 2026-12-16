import pytest

from scripts.research.compare_tpex_20220120_window import window_state


def test_lag_excludes_correct_source_day_and_preserves_unknown():
    states = ['equal'] * 21
    states[-1] = 'different'
    assert window_state(states, 20, 1) == 'different'
    assert window_state(states, 20, 2) == 'all_equal'
    states[0] = 'source_unavailable'
    assert window_state(states, 20, 2) == 'missing_or_unverified'
    assert window_state(states, 5, 2) == 'all_equal'
    with pytest.raises(ValueError):
        window_state(states, 22, 1)
