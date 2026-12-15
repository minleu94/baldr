import pytest

from scripts.research.audit_2371_f22_correction_effect import ratio


def test_mom_uses_explicit_denominator_and_does_not_zero_fill():
    assert ratio(110, 100) == '0.100000000000'
    assert ratio(110, 110) == '0E-12'
    with pytest.raises(ValueError):
        ratio(110, 0)
