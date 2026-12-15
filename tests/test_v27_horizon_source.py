from pathlib import Path
from bisect import bisect_right
import math
import textwrap

import numpy as np

import pytest

from scripts.research.v27_horizon_source import NEW, OLD, PIN, transform


def test_fixed_historical_source_is_transformed_without_mutating_it():
    path = Path('output/tasks/horizon-h180-h360-study-20261207/src/horizon_study_worker.py')
    raw = path.read_bytes()
    updated = transform(raw)
    assert OLD in raw and OLD not in updated and updated.count(NEW) == 1
    namespace = {}
    exec('def accepted(sr):\n    ' + NEW.decode() + '\n        return True\n    return False', namespace)
    assert namespace['accepted'](-0.995)
    assert not namespace['accepted'](-1.01)
    assert not namespace['accepted'](10.0)
    assert path.read_bytes() == raw
    with pytest.raises(ValueError):
        transform(raw + b'\n')


def test_horizon_warmup_resets_only_after_seven_missing_sessions():
    raw = Path('output/tasks/horizon-h180-h360-study-20261207/src/horizon_study_worker.py').read_bytes()
    source = transform(raw, warmup=True).decode('utf-8')
    compile(source, '<horizon-warmup>', 'exec')
    start = source.index('        segment_start = np.zeros(k, dtype=np.int64)')
    end = source.index('        tech_by_sym[sym] = fmap', start)
    body = textwrap.dedent(source[start:end])

    def calculate(gap, prefix, future=1.0):
        valid = list(range(270)) + list(range(270 + gap, 270 + gap + 270))
        k = len(valid)
        closes = np.concatenate((np.full(270, prefix), np.linspace(100, 150, 270)))
        closes[-1] *= future
        env = dict(np=np, math=math, bisect_right=bisect_right, k=k,
                   valid_cal_idx=valid, valid_dates=list(map(str, valid)),
                   closes=closes, highs=closes * 1.01, lows=closes * 0.99,
                   amounts=np.full(k, 1e8), cum_arr=np.ones(valid[-1] + 1),
                   events=[], needed_days_by_sym={'s': set(map(str, valid))}, sym='s')
        exec(body, env)
        return env['fmap'], valid

    seven, days = calculate(7, 50)
    changed, _ = calculate(7, 80, future=2)
    assert str(days[270 + 19]) not in seven
    assert str(days[270 + 20]) in seven
    assert math.isnan(seven[str(days[270 + 100])][10])  # 240-day high
    assert math.isfinite(seven[str(days[270 + 239])][10])
    np.testing.assert_allclose(seven[str(days[270 + 100])], changed[str(days[270 + 100])], equal_nan=True)
    six, days6 = calculate(6, 50)
    assert str(days6[270]) in six
