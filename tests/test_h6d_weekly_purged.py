"""以合成交易日核對時間窗口、purge 及標籤成熟界線。"""
from __future__ import annotations

from dataclasses import replace
from datetime import date, datetime, time, timedelta

import pytest

from colab_distribution.h6d_weekly_purged import TAIPEI, SampleWindow, purged_walk_forward


def _inputs() -> tuple[list[str], list[SampleWindow]]:
    first = date(2026, 1, 1)
    days = [first + timedelta(days=index) for index in range(100)]
    sessions = [day.isoformat() for day in days]
    samples = []
    for index in range(70):
        decision = datetime.combine(days[index], time(18), TAIPEI)
        exit_at = datetime.combine(days[index + 21], time(9), TAIPEI)
        samples.append(SampleWindow(
            sample_id=str(index), signal_session=sessions[index],
            decision_at=decision, feature_available_at=decision - timedelta(minutes=1),
            entry_at=datetime.combine(days[index + 1], time(9), TAIPEI),
            label_end_at=exit_at, label_available_at=exit_at + timedelta(hours=1),
        ))
    return sessions, samples


def test_folds_purge_twenty_sessions_and_only_use_mature_labels() -> None:
    sessions, samples = _inputs()
    folds = purged_walk_forward(samples, sessions, minimum_train_dates=5, test_sessions=5, embargo_sessions=1)

    assert folds
    positions = {value: index for index, value in enumerate(sessions)}
    for fold in folds:
        boundary = positions[fold.test_start_session] - 20
        assert all(positions[row.signal_session] < boundary for row in fold.train)
        assert all(row.label_available_at < fold.test_start_at for row in fold.train)
        assert not {row.sample_id for row in fold.train} & {row.sample_id for row in fold.test}


def test_delayed_label_is_excluded_from_training() -> None:
    sessions, samples = _inputs()
    samples[0] = replace(samples[0], label_available_at=samples[0].label_end_at + timedelta(days=90))
    folds = purged_walk_forward(samples, sessions, minimum_train_dates=5, test_sessions=5)
    assert folds
    assert all("0" not in {row.sample_id for row in fold.train} for fold in folds)


def test_future_feature_and_naive_clock_fail_closed() -> None:
    sessions, samples = _inputs()
    samples[0] = replace(samples[0], feature_available_at=samples[0].decision_at + timedelta(seconds=1))
    with pytest.raises(ValueError, match="feature or decision"):
        purged_walk_forward(samples, sessions, minimum_train_dates=5, test_sessions=5)
    samples[0] = replace(samples[0], feature_available_at=samples[0].decision_at.replace(tzinfo=None))
    with pytest.raises(ValueError, match="timezone"):
        purged_walk_forward(samples, sessions, minimum_train_dates=5, test_sessions=5)


def test_short_purge_or_wrong_label_end_fail_closed() -> None:
    sessions, samples = _inputs()
    with pytest.raises(ValueError, match="20 purge"):
        purged_walk_forward(samples, sessions, minimum_train_dates=5, test_sessions=5, purge_sessions=19)
    samples[0] = replace(samples[0], label_end_at=samples[0].label_end_at - timedelta(days=1))
    with pytest.raises(ValueError, match=r"T\+1 and T\+21"):
        purged_walk_forward(samples, sessions, minimum_train_dates=5, test_sessions=5)


def test_sparse_history_does_not_meet_minimum_training_dates() -> None:
    sessions, samples = _inputs()
    folds = purged_walk_forward(samples[:2], sessions, minimum_train_dates=5, test_sessions=5)
    assert folds == ()


def test_embargoed_sessions_are_excluded_from_later_training() -> None:
    sessions, samples = _inputs()
    folds = purged_walk_forward(samples, sessions, minimum_train_dates=5, test_sessions=5, embargo_sessions=3)
    positions = {value: index for index, value in enumerate(sessions)}
    embargoed: set[int] = set()
    assert len(folds) > 2
    for fold in folds:
        assert all(positions[row.signal_session] not in embargoed for row in fold.train)
        after = positions[fold.test_end_session] + 1
        embargoed.update(range(after, after + 3))
