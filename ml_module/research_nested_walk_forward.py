"""隔離研究用、以明確交易日曆計數的巢狀 expanding walk-forward。

呼叫端須證明日曆完整、資料及標籤的來源和可得時間；此處只驗證切分時間。
內層不包含外層測試日，也不允許內層標籤跨過外層測試起點。
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from typing import Sequence

from ml_module.purged_walk_forward import MLTimeWindowRow


@dataclass(frozen=True)
class CalendarFold:
    train: tuple[MLTimeWindowRow, ...]
    test: tuple[MLTimeWindowRow, ...]
    test_start: str
    test_end: str


@dataclass(frozen=True)
class NestedFold:
    outer: CalendarFold
    inner: tuple[CalendarFold, ...]


def _validate(calendar: Sequence[str], rows: Sequence[MLTimeWindowRow]) -> None:
    if not calendar or len(set(calendar)) != len(calendar) or list(calendar) != sorted(calendar):
        raise ValueError("交易日曆必須非空、遞增且無重複")
    for value in calendar:
        if date.fromisoformat(value).isoformat() != value:
            raise ValueError("交易日曆必須使用 ISO 日期")
    days = set(calendar)
    ids: set[str] = set()
    for row in rows:
        if not row.row_id or row.row_id in ids:
            raise ValueError("列識別碼必須非空且唯一")
        ids.add(row.row_id)
        if (row.decision_date not in days or row.label_end_date not in days
                or row.label_end_date < row.decision_date):
            raise ValueError("決策與標籤結束日須位於日曆且時間順序正確")


def _split(calendar: Sequence[str], rows: Sequence[MLTimeWindowRow], *, minimum_train: int,
           test_size: int, purge: int, embargo: int) -> tuple[CalendarFold, ...]:
    result: list[CalendarFold] = []
    start = minimum_train + purge
    while start + test_size <= len(calendar):
        start_day, end_day = calendar[start], calendar[start + test_size - 1]
        train_days = set(calendar[:start - purge])
        test_days = set(calendar[start:start + test_size])
        train = tuple(row for row in rows if row.decision_date in train_days and row.label_end_date < start_day)
        test = tuple(row for row in rows if row.decision_date in test_days)
        if train and test:
            result.append(CalendarFold(train, test, start_day, end_day))
        start += test_size + embargo
    return tuple(result)


def nested_walk_forward(calendar: Sequence[str], rows: Sequence[MLTimeWindowRow], *,
                        outer_minimum_train: int, outer_test_size: int,
                        inner_minimum_train: int, inner_test_size: int,
                        purge: int, embargo: int, minimum_inner_folds: int = 2) -> tuple[NestedFold, ...]:
    """以完整日曆產生外折與只使用外折訓練樣本的內折；不合格即拒絕。

    purge 是測試前排除的交易日數；embargo 是相鄰測試區段之間跳過的
    交易日數。expanding train 可在標籤成熟後使用先前測試資料。
    """
    params = (outer_minimum_train, outer_test_size, inner_minimum_train, inner_test_size,
              purge, embargo, minimum_inner_folds)
    if any(type(n) is not int for n in params) or min(params[:4]) < 1 or min(params[4:6]) < 0 or minimum_inner_folds < 1:
        raise ValueError("切分參數無效")
    _validate(calendar, rows)
    outer = _split(calendar, rows, minimum_train=outer_minimum_train,
                   test_size=outer_test_size, purge=purge, embargo=embargo)
    if not outer:
        raise ValueError("無可用外層切分")
    result = []
    for fold in outer:
        # 不以有資料的日期代替完整日曆；最接近外測試的 purge 日也不進內折。
        outer_start = calendar.index(fold.test_start)
        inner_calendar = calendar[:outer_start - purge]
        inner = _split(inner_calendar, fold.train, minimum_train=inner_minimum_train,
                       test_size=inner_test_size, purge=purge, embargo=embargo)
        if len(inner) < minimum_inner_folds:
            raise ValueError(f"外層 {fold.test_start} 的有效內折不足")
        result.append(NestedFold(fold, inner))
    return tuple(result)
