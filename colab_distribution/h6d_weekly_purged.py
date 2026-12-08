"""H6d 研究樣本的嚴格時間驗證與 Purged Walk-Forward 切分。"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, time, timedelta, timezone
from typing import Sequence


TAIPEI = timezone(timedelta(hours=8))


@dataclass(frozen=True)
class SampleWindow:
    sample_id: str
    signal_session: str
    decision_at: datetime
    feature_available_at: datetime
    entry_at: datetime
    label_end_at: datetime
    label_available_at: datetime


@dataclass(frozen=True)
class Fold:
    test_start_session: str
    test_end_session: str
    test_start_at: datetime
    train: tuple[SampleWindow, ...]
    test: tuple[SampleWindow, ...]


def _aware(value: datetime) -> bool:
    return value.tzinfo is not None and value.utcoffset() is not None


def purged_walk_forward(
    samples: Sequence[SampleWindow],
    sessions: Sequence[str],
    *,
    minimum_train_dates: int,
    test_sessions: int,
    purge_sessions: int = 20,
    embargo_sessions: int = 0,
) -> tuple[Fold, ...]:
    """按已核驗交易日切分；此函式不驗證日曆及來源時間戳的真實性。"""
    if minimum_train_dates < 1 or test_sessions < 1 or purge_sessions < 20 or embargo_sessions < 0:
        raise ValueError("invalid split settings; at least 20 purge sessions are required")
    calendar = [date.fromisoformat(value) for value in sessions]
    if calendar != sorted(set(calendar)):
        raise ValueError("sessions must be unique and increasing")
    index_by_day = {day: index for index, day in enumerate(calendar)}
    row_indices: list[tuple[int, SampleWindow]] = []
    seen: set[str] = set()
    for sample in samples:
        if not sample.sample_id or sample.sample_id in seen:
            raise ValueError("sample_id must be present and unique")
        seen.add(sample.sample_id)
        timestamps = (sample.decision_at, sample.feature_available_at, sample.entry_at,
                      sample.label_end_at, sample.label_available_at)
        if not all(_aware(value) for value in timestamps):
            raise ValueError("all sample timestamps must include a timezone")
        signal_day = date.fromisoformat(sample.signal_session)
        index = index_by_day.get(signal_day)
        if index is None or index + 21 >= len(calendar):
            raise ValueError("signal or T+21 session is absent from the calendar")
        market_close = datetime.combine(signal_day, time(13, 30), TAIPEI)
        entry = datetime.combine(calendar[index + 1], time(9), TAIPEI)
        exit_time = datetime.combine(calendar[index + 21], time(9), TAIPEI)
        if not (market_close <= sample.decision_at < entry and sample.feature_available_at <= sample.decision_at):
            raise ValueError("feature or decision is not available before entry")
        if sample.entry_at != entry or sample.label_end_at != exit_time:
            raise ValueError("entry and exit must match the T+1 and T+21 session opens")
        if sample.label_available_at < sample.label_end_at:
            raise ValueError("label cannot be available before its exit")
        row_indices.append((index, sample))

    row_indices.sort(key=lambda item: (item[0], item[1].sample_id))
    folds: list[Fold] = []
    embargoed: set[int] = set()
    start = minimum_train_dates + purge_sessions
    while start + test_sessions <= len(calendar):
        stop = start + test_sessions
        test = tuple(sample for index, sample in row_indices if start <= index < stop)
        if test:
            test_start_at = min(sample.decision_at for sample in test)
            train_entries = [
                (index, sample) for index, sample in row_indices
                if index < start - purge_sessions
                and index not in embargoed
                and sample.label_end_at < test_start_at
                and sample.label_available_at < test_start_at
            ]
            if len({index for index, _ in train_entries}) >= minimum_train_dates:
                folds.append(Fold(
                    test_start_session=calendar[start].isoformat(),
                    test_end_session=calendar[stop - 1].isoformat(),
                    test_start_at=test_start_at,
                    train=tuple(sample for _, sample in train_entries),
                    test=test,
                ))
                embargoed.update(range(stop, min(stop + embargo_sessions, len(calendar))))
        start += test_sessions + embargo_sessions
    return tuple(folds)
