import pytest

from scripts.research.build_tpex_v27_start_evidence import compare


def test_crossformat_preserves_zero_and_distinguishes_missing_and_mismatch():
    assert compare(0, 0) == 'equal_raw_lots_candidate'
    assert compare(None, 0) == 'missing'
    assert compare(1, 2) == 'different_raw'
    with pytest.raises(ValueError):
        compare(True, 1)
