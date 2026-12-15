import hashlib
from pathlib import Path

import pytest

from scripts.research.v27_adjusted_source import EXPECTED, transform


def test_verified_source_is_transformed_without_mutating_original():
    path = Path("output/tasks/ml-arena-stage2-20261123/src/stage2_features.py")
    if not path.exists():
        pytest.skip("固定研究來源不在此工作區")
    raw = path.read_bytes()
    assert hashlib.sha256(raw).hexdigest() == EXPECTED
    revised = transform(raw)
    assert b"r20 = adj[i] / adj[i - 20]" in revised
    assert b"dates = sorted(day for day, row in date_map.items() if len(row) >= 6)" in revised
    assert b"intraday_range = [(highs[i] - lows[i]) / closes[i]" in revised
    compile(revised, "stage2_features_adjusted.py", "exec")
    assert path.read_bytes() == raw


def test_wrong_source_is_rejected():
    with pytest.raises(ValueError, match="unexpected"):
        transform(b"changed")
