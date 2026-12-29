"""Formal daily input producer 嚴格欄位型別、Decimal 與日期驗證器。"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from datetime import date, datetime
from decimal import Decimal, InvalidOperation

from data_module.formal_daily_input.constants_and_types import (
    FormalDailyInputProducerError,
)
from data_module.formal_daily_input.io_and_hash_helpers import _payload_hash


def _mapping_sequence(value: object, field_name: str) -> tuple[Mapping[str, object], ...]:
    if not isinstance(value, (list, tuple)):
        raise FormalDailyInputProducerError(f"{field_name} must be an array")
    result: list[Mapping[str, object]] = []
    for item in value:
        if not isinstance(item, Mapping):
            raise FormalDailyInputProducerError(f"{field_name} row must be an object")
        result.append(item)
    return tuple(result)


def _record_value(
    record: Mapping[str, object],
    key: str,
    record_name: str,
) -> object:
    if key not in record:
        raise FormalDailyInputProducerError(
            f"{record_name} is missing required field: {key}"
        )
    return record[key]


def _record_text(
    record: Mapping[str, object],
    key: str,
    record_name: str,
) -> str:
    return _required_nonempty_text(
        _record_value(record, key, record_name),
        f"{record_name}.{key}",
    )


def _record_date(
    record: Mapping[str, object],
    key: str,
    record_name: str,
) -> date:
    return _required_date_object(
        _record_value(record, key, record_name),
        f"{record_name}.{key}",
    )


def _record_int(
    record: Mapping[str, object],
    key: str,
    record_name: str,
) -> int:
    return _required_nonnegative_int(
        _record_value(record, key, record_name),
        f"{record_name}.{key}",
    )


def _record_decimal(
    record: Mapping[str, object],
    key: str,
    record_name: str,
) -> Decimal:
    return _decimal_object(
        _record_value(record, key, record_name),
        f"{record_name}.{key}",
    )


def _record_sequence(
    record: Mapping[str, object],
    key: str,
    record_name: str,
) -> tuple[Mapping[str, object], ...]:
    return _mapping_sequence(
        _record_value(record, key, record_name),
        f"{record_name}.{key}",
    )


def _paper_rows_content_hash(
    rows: Sequence[Mapping[str, object]],
    *,
    schema_version: str,
) -> str:
    """Hash validated row identities from one SQLite read transaction.

    Each source row's ``content_hash`` is calculated only after its complete
    Decimal/domain/custody validation.  The aggregate therefore changes when
    any source payload changes, including a change that is only present in a
    WAL frame.  It intentionally does not claim that the SQLite main file is
    the complete source artifact.
    """

    normalized: list[dict[str, str]] = []
    for row in rows:
        if "snapshot_id" in row:
            normalized.append(
                {
                    "kind": "snapshot",
                    "id": _record_text(row, "snapshot_id", "paper snapshot"),
                    "date": _record_date(
                        row, "decision_date", "paper snapshot"
                    ).isoformat(),
                    "content_hash": _record_text(
                        row, "content_hash", "paper snapshot"
                    ),
                }
            )
        else:
            normalized.append(
                {
                    "kind": "fill",
                    "id": _record_text(row, "fill_id", "paper fill"),
                    "date": _record_date(row, "event_date", "paper fill").isoformat(),
                    "content_hash": _record_text(
                        row, "content_hash", "paper fill"
                    ),
                }
            )
    return _payload_hash(
        {
            "schema_version": schema_version,
            "row_count": len(normalized),
            "rows": normalized,
        }
    )


def _required_nonempty_text(value: object, field_name: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise FormalDailyInputProducerError(f"{field_name} must be non-empty text")
    return value.strip()


def _canonical_date_text(value: object, field_name: str) -> str:
    text = _required_nonempty_text(value, field_name)
    try:
        parsed = date.fromisoformat(text)
    except ValueError as error:
        raise FormalDailyInputProducerError(f"{field_name} must be YYYY-MM-DD") from error
    if parsed.isoformat() != text:
        raise FormalDailyInputProducerError(f"{field_name} must be YYYY-MM-DD")
    return text


def _required_date_object(value: object, field_name: str) -> date:
    if isinstance(value, date) and not isinstance(value, datetime):
        return value
    return date.fromisoformat(_canonical_date_text(value, field_name))


def _required_nonnegative_int(value: object, field_name: str) -> int:
    if isinstance(value, bool):
        raise FormalDailyInputProducerError(f"{field_name} must be a non-negative integer")
    if isinstance(value, int):
        parsed = value
    elif isinstance(value, str) and value.strip().isdigit():
        parsed = int(value.strip())
    else:
        raise FormalDailyInputProducerError(f"{field_name} must be a non-negative integer")
    if parsed < 0:
        raise FormalDailyInputProducerError(f"{field_name} must be a non-negative integer")
    return parsed


def _required_integer(value: object, field_name: str) -> int:
    if isinstance(value, bool):
        raise FormalDailyInputProducerError(f"{field_name} must be an integer")
    if isinstance(value, int):
        return value
    if isinstance(value, str):
        try:
            return int(value.strip())
        except ValueError as error:
            raise FormalDailyInputProducerError(f"{field_name} must be an integer") from error
    raise FormalDailyInputProducerError(f"{field_name} must be an integer")


def _strict_sqlite_bool(value: object, field_name: str) -> bool:
    parsed = _required_nonnegative_int(value, field_name)
    if parsed not in (0, 1):
        raise FormalDailyInputProducerError(f"{field_name} must be 0 or 1")
    return bool(parsed)


def _finite_decimal(value: object, field_name: str) -> Decimal:
    if isinstance(value, bool) or isinstance(value, float):
        raise FormalDailyInputProducerError(f"{field_name} must be an exact Decimal value")
    try:
        parsed = value if isinstance(value, Decimal) else Decimal(str(value))
    except (InvalidOperation, TypeError, ValueError) as error:
        raise FormalDailyInputProducerError(f"{field_name} must be an exact Decimal value") from error
    if not parsed.is_finite():
        raise FormalDailyInputProducerError(f"{field_name} must be finite")
    return parsed


def _decimal_object(value: object, field_name: str) -> Decimal:
    if not isinstance(value, Decimal):
        raise FormalDailyInputProducerError(f"{field_name} must be Decimal")
    return value
