import pytest

from scripts.research.audit_v27_warmup_result import top_overlap


def test_overlap_ignores_order_but_rejects_duplicates():
    one = [str(i) for i in range(10)]
    assert top_overlap(one, list(reversed(one))) == 10
    assert top_overlap(one, [str(i) for i in range(5, 15)]) == 5
    with pytest.raises(ValueError):
        top_overlap(one, ['1'] * 10)
