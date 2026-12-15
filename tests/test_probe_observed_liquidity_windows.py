from datetime import date, timedelta

from ml_module.research_dynamic_universe import UniverseCandidate
from scripts.research.probe_observed_liquidity_windows import compare_windows


def test_missing_day_never_fills_zero_or_rescues_candidate():
    days = tuple(date(2026, 1, 1) + timedelta(days=i) for i in range(6))
    complete = UniverseCandidate('1111', date(2020, 1, 1), None, 'source', tuple((day, 10) for day in days))
    incomplete = UniverseCandidate('2222', date(2020, 1, 1), None, 'source', tuple((day, 10) for day in days if day != days[-2]))
    result = compare_windows([complete, incomplete], days[-1], days, set(days), windows=(5,))['5']
    assert result['eligible_before_limit'] == 1 and result['selected_count'] == 1
    assert result['strict_tradability_selected'] == 0
