import pytest
from scripts.research.integrate_historical_credit_gap_coverage import combine


def fixture():
    base = {'price_candidates': 3, 'price_symbols_sha256': 'a' * 64, 'flow_mapping_sha256': 'b' * 64}
    official = dict(base)
    for lag in ('1', '2'):
        for field in ('margin_balance', 'short_balance'):
            base[f'{lag}:{field}:missing'] = 3
        for field in ('foreign_investor_net', 'investment_trust_net', 'dealer_net'):
            base[f'{lag}:{field}:single_source'] = 2
            official[f'lag{lag}:{field}:single_source'] = 2
        official[f'lag{lag}:credit_and_flow_candidates'] = 2
    return {'2026-11-20': base}, {'2026-11-20': official}


def test_counts_preserve_denominator():
    base, official = fixture()
    row = combine(base, official)['2026-11-20']
    assert row['lags']['1'] == {'before': 0, 'official_proxy_candidate_added': 2,
                                'after_candidate': 2, 'remaining': 1}


def test_overlap_and_denominator_mismatch_fail():
    base, official = fixture()
    base['2026-11-20']['1:margin_balance:missing'] = 2
    with pytest.raises(ValueError):
        combine(base, official)


def test_equal_aggregate_counts_do_not_prove_same_stock_pool_or_flow():
    for field in ('price_symbols_sha256', 'flow_mapping_sha256'):
        base, official = fixture()
        del official['2026-11-20'][field]
        with pytest.raises(ValueError, match='per-stock'):
            combine(base, official)
        base, official = fixture()
        official['2026-11-20'][field] = 'c' * 64
        with pytest.raises(ValueError, match='per-stock'):
            combine(base, official)
    base, official = fixture()
    official['2026-11-20']['price_candidates'] = 2
    with pytest.raises(ValueError):
        combine(base, official)
