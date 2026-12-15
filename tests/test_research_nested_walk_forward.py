from datetime import date, timedelta

import pytest

from ml_module.purged_walk_forward import MLTimeWindowRow
from ml_module.research_nested_walk_forward import nested_walk_forward


def _fixture():
    calendar = [(date(2024, 1, 1) + timedelta(days=i)).isoformat() for i in range(50)]
    rows = [MLTimeWindowRow(str(i), day, calendar[min(i + 3, 49)])
            for i, day in enumerate(calendar)]
    return calendar, rows


def _run(calendar, rows):
    return nested_walk_forward(calendar, rows, outer_minimum_train=24, outer_test_size=4,
                               inner_minimum_train=6, inner_test_size=3,
                               purge=2, embargo=2)


def test_nested_splits_use_calendar_and_never_overlap_labels():
    calendar, rows = _fixture()
    # 即使資料缺少交易日，仍以完整日曆計算間隔。
    rows = [row for row in rows if row.decision_date != calendar[25]]
    folds = _run(calendar, rows)
    assert folds[0].outer.test_start == calendar[26]
    assert folds[1].outer.test_start == calendar[32]
    for fold in folds:
        outer = fold.outer
        train_ids = {row.row_id for row in outer.train}
        assert all(row.label_end_date < outer.test_start for row in outer.train)
        for inner in fold.inner:
            assert {row.row_id for row in inner.train + inner.test} <= train_ids
            assert all(row.label_end_date < inner.test_start for row in inner.train)
            assert all(row.label_end_date < outer.test_start for row in inner.test)


def test_future_perturbation_cannot_change_prior_nested_fold():
    calendar, rows = _fixture()
    original = _run(calendar, rows)[0]
    changed = [r for r in rows if r.decision_date < original.outer.test_start]
    changed += [MLTimeWindowRow('future-' + r.row_id, r.decision_date, r.label_end_date)
                for r in rows if r.decision_date >= original.outer.test_start]
    updated = _run(calendar, changed)[0]
    assert original.outer.train == updated.outer.train
    assert original.inner == updated.inner


def test_rejects_invalid_time_and_insufficient_inner_folds():
    calendar, rows = _fixture()
    with pytest.raises(ValueError):
        _run(calendar, rows + [MLTimeWindowRow('bad', calendar[4], calendar[3])])
    with pytest.raises(ValueError):
        nested_walk_forward(calendar, rows, outer_minimum_train=8, outer_test_size=4,
                            inner_minimum_train=6, inner_test_size=3, purge=2, embargo=2)
    with pytest.raises(ValueError):
        _run(calendar[:-1], rows)
