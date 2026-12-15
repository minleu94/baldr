import pytest

from scripts.research.audit_credit_boundary_sample import sample_even


def test_even_sampling_is_deterministic_and_keeps_endpoints():
    assert sample_even([str(i).zfill(2) for i in range(10)], 4) == ['00', '03', '06', '09']
    with pytest.raises(ValueError):
        sample_even(['a', 'a'], 2)
