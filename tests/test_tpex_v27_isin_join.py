import pytest

from scripts.research.build_tpex_v27_isin_join import join


def test_preserves_unmatched_and_etf_in_denominator():
    features = [{'symbol': '0050', 'features': {}}, {'symbol': '9999', 'features': {}}]
    rows = join(features, [{'symbol': '0050', 'isin': 'TW0000050004', 'security_category': 'ETF'}])
    assert [r['category_observed_20261021'] for r in rows] == ['ETF', 'unknown']
    assert all(r['qualification'] == 'D' for r in rows)


def test_ambiguous_symbol_rejected():
    with pytest.raises(ValueError, match='ambiguous'):
        join([], [{'symbol': '1'}, {'symbol': '1'}])
