"""PIT 資料集標籤的純數值計算；來源價格與可得性由呼叫端驗證。"""

from __future__ import annotations

from decimal import Decimal, ROUND_HALF_EVEN
import sqlite3
from typing import Sequence


def _return_bp(
    *,
    entry_int: int,
    entry_scale: int,
    exit_int: int,
    exit_scale: int,
) -> int:
    entry = Decimal(entry_int) / Decimal(entry_scale)
    exit_value = Decimal(exit_int) / Decimal(exit_scale)
    if entry <= 0:
        raise ValueError("entry price must be positive")
    return int(
        (((exit_value / entry) - Decimal(1)) * Decimal(10_000)).quantize(
            Decimal("1"), rounding=ROUND_HALF_EVEN
        )
    )


def _mae_loss_bp(
    entry: sqlite3.Row,
    path_rows: Sequence[sqlite3.Row],
) -> int:
    entry_price = Decimal(int(entry["open_int"])) / Decimal(
        int(entry["open_scale"])
    )
    path_values: list[Decimal] = []
    for row in path_rows:
        if _positive_price(row["low_int"], row["low_scale"]):
            path_values.append(
                Decimal(int(row["low_int"])) / Decimal(int(row["low_scale"]))
            )
        elif _positive_price(row["close_int"], row["close_scale"]):
            path_values.append(
                Decimal(int(row["close_int"]))
                / Decimal(int(row["close_scale"]))
            )
    if not path_values:
        return 10_000
    minimum_return_bp = int(
        (((min(path_values) / entry_price) - Decimal(1)) * Decimal(10_000)).quantize(
            Decimal("1"), rounding=ROUND_HALF_EVEN
        )
    )
    return max(0, -minimum_return_bp)


def _mfe_gain_bp(
    entry: sqlite3.Row,
    path_rows: Sequence[sqlite3.Row],
) -> int:
    entry_price = Decimal(int(entry["open_int"])) / Decimal(
        int(entry["open_scale"])
    )
    path_values: list[Decimal] = []
    for row in path_rows:
        if _positive_price(row["high_int"], row["high_scale"]):
            path_values.append(
                Decimal(int(row["high_int"]))
                / Decimal(int(row["high_scale"]))
            )
        elif _positive_price(row["close_int"], row["close_scale"]):
            path_values.append(
                Decimal(int(row["close_int"]))
                / Decimal(int(row["close_scale"]))
            )
    if not path_values:
        return 0
    maximum_return_bp = int(
        (
            ((max(path_values) / entry_price) - Decimal(1))
            * Decimal(10_000)
        ).quantize(Decimal("1"), rounding=ROUND_HALF_EVEN)
    )
    return min(10_000, max(0, maximum_return_bp))


def _close_returns_bp(path_rows: Sequence[sqlite3.Row]) -> tuple[int, ...]:
    closes = [
        Decimal(int(row["close_int"])) / Decimal(int(row["close_scale"]))
        for row in path_rows
        if _positive_price(row["close_int"], row["close_scale"])
    ]
    returns: list[int] = []
    for previous, current in zip(closes, closes[1:]):
        if previous <= 0:
            continue
        returns.append(
            int(
                (
                    ((current / previous) - Decimal(1))
                    * Decimal(10_000)
                ).quantize(
                    Decimal("1"),
                    rounding=ROUND_HALF_EVEN,
                )
            )
        )
    return tuple(returns)


def _realized_volatility_bp(
    path_rows: Sequence[sqlite3.Row],
) -> int:
    returns = _close_returns_bp(path_rows)
    if len(returns) < 2:
        return 0
    count = Decimal(len(returns))
    mean = sum((Decimal(value) for value in returns), Decimal(0)) / count
    variance = (
        sum(
            (
                (Decimal(value) - mean) * (Decimal(value) - mean)
                for value in returns
            ),
            Decimal(0),
        )
        / count
    )
    volatility = variance.sqrt()
    return min(
        10_000,
        max(
            0,
            int(
                volatility.quantize(
                    Decimal("1"),
                    rounding=ROUND_HALF_EVEN,
                )
            ),
        ),
    )


def _tail_loss_bp(path_rows: Sequence[sqlite3.Row]) -> int:
    returns = tuple(sorted(_close_returns_bp(path_rows)))
    if not returns:
        return 10_000
    tail_count = max(1, (len(returns) + 4) // 5)
    tail_mean = (
        sum(
            (Decimal(value) for value in returns[:tail_count]),
            Decimal(0),
        )
        / Decimal(tail_count)
    )
    loss = int(
        (-tail_mean).quantize(
            Decimal("1"),
            rounding=ROUND_HALF_EVEN,
        )
    )
    return min(10_000, max(0, loss))


def _t1_fill_feasible(entry: sqlite3.Row) -> bool:
    required = (
        ("open_int", "open_scale"),
        ("high_int", "high_scale"),
        ("low_int", "low_scale"),
        ("close_int", "close_scale"),
    )
    if any(
        not _positive_price(entry[value_field], entry[scale_field])
        for value_field, scale_field in required
    ):
        return False
    open_value = Decimal(int(entry["open_int"])) / Decimal(
        int(entry["open_scale"])
    )
    high_value = Decimal(int(entry["high_int"])) / Decimal(
        int(entry["high_scale"])
    )
    low_value = Decimal(int(entry["low_int"])) / Decimal(
        int(entry["low_scale"])
    )
    # 缺少逐筆成交與官方漲跌停狀態時，單一價位盤 fail closed。
    return high_value > low_value and low_value <= open_value <= high_value


def _max_drawdown_bp(path_rows: Sequence[sqlite3.Row]) -> int:
    closes = [
        Decimal(int(row["close_int"])) / Decimal(int(row["close_scale"]))
        for row in path_rows
        if _positive_price(row["close_int"], row["close_scale"])
    ]
    if not closes:
        return 10_000
    peak = closes[0]
    worst = 0
    for value in closes:
        peak = max(peak, value)
        if peak <= 0:
            continue
        drawdown = int(
            (((peak - value) / peak) * Decimal(10_000)).quantize(
                Decimal("1"), rounding=ROUND_HALF_EVEN
            )
        )
        worst = max(worst, drawdown)
    return min(10_000, worst)


def _positive_price(value: object, scale: object) -> bool:
    return (
        not isinstance(value, bool)
        and isinstance(value, int)
        and value > 0
        and not isinstance(scale, bool)
        and isinstance(scale, int)
        and scale > 0
    )


def _price_row_complete(row: sqlite3.Row) -> bool:
    return all(
        _positive_price(row[value_field], row[scale_field])
        for value_field, scale_field in (
            ("open_int", "open_scale"),
            ("high_int", "high_scale"),
            ("low_int", "low_scale"),
            ("close_int", "close_scale"),
        )
    )


