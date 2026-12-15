from datetime import date

import pytest

from ml_module.research_dynamic_universe import UniverseCandidate, select_universe, diagnose_universe


def test_causal_ranking_and_historical_listing():
    d1, d2, future = date(2020, 1, 2), date(2020, 1, 3), date(2020, 1, 6)
    def candidate(symbol, data, end=None, evidence="receipt"):
        return UniverseCandidate(symbol, date(2010, 1, 1), end, evidence, tuple(data))
    old = candidate("A", [(d1, 10), (d2, 20), (future, 999999)], date(2020, 1, 4))
    other = candidate("B", [(d1, 20), (d2, 20)])
    unknown = candidate("C", [(d1, 99), (d2, 99)], evidence="")
    calendar = (d1, d2, future)
    assert select_universe([old, other, unknown], d2, trading_calendar=calendar, window=2) == []
    assert select_universe([old, other, unknown], d2, trading_calendar=calendar, window=2, require_verified_tradability=False) == ["B", "A"]
    suspended = UniverseCandidate("D", date(2010, 1, 1), None, "receipt", ((d1, 99), (d2, 99)), "suspended")
    assert select_universe([suspended], d2, trading_calendar=calendar, window=2, require_verified_tradability=False) == []
    assert select_universe([old, other], future, trading_calendar=calendar, window=2, require_verified_tradability=False) == []
    with pytest.raises(ValueError, match="duplicate symbol"):
        select_universe([old, old], d2, trading_calendar=calendar, window=2)


def test_diagnostics_preserve_candidates_and_future_does_not_change_result():
    d1, d2, d3 = date(2020, 1, 2), date(2020, 1, 3), date(2020, 1, 6)
    def candidate(symbol, amounts, state='tradable', evidence='proof'):
        return UniverseCandidate(symbol, date(2010, 1, 1), None, evidence, amounts, state)
    amounts = ((d1, 10), (d2, 20))
    candidates = [candidate('a', amounts), candidate('b', amounts), candidate('c', amounts, 'unknown'),
                  candidate('d', amounts, 'suspended'), candidate('e', amounts, evidence=''),
                  candidate('f', ((d1, 10), (d2, 0)))]
    args = dict(trading_calendar=(d1, d2, d3), window=2, limit=1)
    result = diagnose_universe(candidates, d2, **args)
    assert result['selected'] == ['a']
    assert result['excluded'] == {'b': 'outside_liquidity_limit', 'c': 'tradability_unknown',
                                  'd': 'suspended', 'e': 'identity_missing', 'f': 'invalid_amount'}
    changed = [candidate('a', amounts + ((d3, 999999),)), *candidates[1:]]
    assert diagnose_universe(changed, d2, **args) == result
    assert select_universe(candidates, d2, **args) == result['selected']
