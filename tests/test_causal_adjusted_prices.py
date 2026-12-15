import pytest

from colab_distribution.causal_adjusted_prices import adjusted_closes


def test_dividend_and_future_action_do_not_change_past():
    days = ["2026-01-01", "2026-01-02", "2026-01-05"]
    assert adjusted_closes(days, [100, 90, 99], {"2026-01-02": 0.9}) == pytest.approx([100, 100, 110])
    assert adjusted_closes(days, [100, 90, 99], {"2026-01-02": 0.9, "2026-02-01": 0.5}) == pytest.approx([100, 100, 110])
    assert adjusted_closes(days, [100, 90, 99], {"2026-01-02": 0.9, "2026-02-01": 0}) == pytest.approx([100, 100, 110])


def test_action_between_observations_and_invalid_data():
    assert adjusted_closes(["2026-01-01", "2026-01-05"], [100, 90], {"2026-01-02": 0.9}) == pytest.approx([100, 100])
    with pytest.raises(ValueError):
        adjusted_closes(["2026-01-02", "2026-01-01"], [100, 90], {})
    with pytest.raises(ValueError):
        adjusted_closes(["2026-01-01"], [0], {})
