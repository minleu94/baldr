import numpy as np
import pytest
from colab_distribution.v27_horizons import select, evaluate, charges, train_mask, summarize
from scripts.research.read_v27_horizons import pool_days


def test_missing_winner_keeps_slot_and_pool():
    syms = np.array(list("abcdefghijk"))
    p = select(syms, np.arange(11.))
    y = np.arange(11.)
    y[10] = np.nan
    assert p[0] == 10 and 0 not in p
    assert evaluate(y[p], np.zeros(10)) == [10, 1, None, None]
    assert evaluate(y, np.zeros(11)) == [11, 1, None, None]
    summary = summarize([evaluate(np.zeros(10), np.zeros(10)), evaluate(y[p], np.zeros(10))])
    assert summary['slots'] == 20 and summary['unknown'] == 1
    assert summary['complete'] == 1 and summary['gross_bp'] is None and summary['fee_bp'] is None
    for old_or_new in ([10, 1, 4.5, 39.8], [10, 1, None, None]):
        pooled = pool_days([[10, 0, 10., 39.8], old_or_new], name='hgb')
        assert pooled['missing'] == 1 and pooled['gross'] is None and pooled['stress'] is None
    assert select(syms[::-1], np.ones(11))[0] == 10


def test_fee_and_boundary():
    assert charges(100000) == 49 and charges(100000, True) == 349
    assert charges(1000) == 20
    assert evaluate(np.zeros(3), np.zeros(3))[3] == 39.8
    with pytest.raises(ValueError):
        evaluate(np.zeros(1), np.array([-1.01]))
    assert train_mask(np.arange(3), 5, 8, np.array([1, np.nan, 2])).tolist() == [True, False, False]
