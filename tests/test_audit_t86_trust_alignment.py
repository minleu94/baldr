import pytest
from scripts.research.audit_t86_trust_alignment import compare, foreign_reference


def test_comparison_preserves_missing_zero_and_scale():
    assert compare(None, 0) == 'missing'
    assert compare(0, 0) == 'equal_raw'
    assert compare(-3, -3000) == 'candidate_times_1000'
    assert compare(3000, 3) == 'reference_times_1000'
    assert compare(3, 7) == 'other_conflict'
    with pytest.raises(ValueError):
        compare(1.0, 1)


def test_foreign_regime_is_explicit_and_missing_is_not_zero():
    legacy = {'source_regime': 'foreign_legacy', 'foreign_legacy_net_shares': '-12'}
    split = {'source_regime': 'foreign_split_ex_dealer', 'foreign_ex_dealer_net_shares': '8',
             'foreign_dealer_net_shares': '-3'}
    assert foreign_reference(legacy) == -12
    assert foreign_reference(split) == 5
    assert foreign_reference({**split, 'foreign_dealer_net_shares': ''}) is None
    with pytest.raises(ValueError):
        foreign_reference({'source_regime': 'unknown'})
