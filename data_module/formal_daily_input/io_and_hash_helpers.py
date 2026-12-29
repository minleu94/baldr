"""Formal daily input producer 的雜湊、JSON、時區與安全邊界輔助函式。"""

from __future__ import annotations

from collections.abc import Mapping
from datetime import datetime, time
import hashlib
import json
import os
from pathlib import Path
import tempfile
from typing import Any

from data_module.formal_daily_input.constants_and_types import (
    FormalDailyInputProducerError,
)
from data_module.prospective_formal_clock import (
    ProspectiveFormalClock,
    file_sha256,
)
from data_module.prospective_rule_champion_publisher import (
    ProspectiveRuleSnapshotRequest,
)


def _sha256_bytes(raw: bytes) -> str:
    return "sha256:" + hashlib.sha256(raw).hexdigest()


def _require_temp_path(path: Path, field_name: str) -> None:
    try:
        path.relative_to(Path(tempfile.gettempdir()).resolve())
    except ValueError as error:
        raise FormalDailyInputProducerError(
            f"{field_name} must be under operating-system TEMP"
        ) from error


def _clock_is_current(
    clock: ProspectiveFormalClock | None,
    now_taipei: datetime,
) -> bool:
    return clock is not None and clock.activation_trading_day == now_taipei.date()


def _clock_decision_time(clock: ProspectiveFormalClock) -> time | None:
    value = clock.payload.get("decision_time")
    if not isinstance(value, str):
        return None
    try:
        parsed = time.fromisoformat(value)
    except ValueError:
        return None
    return parsed.replace(tzinfo=None) if parsed.tzinfo is None else None


def _read_rule_requests(path: Path) -> tuple[ProspectiveRuleSnapshotRequest, ...]:
    payload = _read_json_value(path)
    if not isinstance(payload, list) or not payload:
        raise FormalDailyInputProducerError("Rule requests are invalid")
    requests: list[ProspectiveRuleSnapshotRequest] = []
    for item in payload:
        if not isinstance(item, Mapping):
            raise FormalDailyInputProducerError("Rule request row is invalid")
        decision_date = item.get("decision_date")
        ids = item.get("decision_snapshot_ids")
        if not isinstance(decision_date, str) or not isinstance(ids, list):
            raise FormalDailyInputProducerError("Rule request fields are invalid")
        if any(not isinstance(value, str) or not value.strip() for value in ids):
            raise FormalDailyInputProducerError("Rule request snapshot ids are invalid")
        requests.append(
            ProspectiveRuleSnapshotRequest(
                decision_date=decision_date,
                decision_snapshot_ids=tuple(ids),
            )
        )
    return tuple(requests)


def _read_symbols(path: Path) -> tuple[str, ...]:
    value = _read_json_value(path)
    if not isinstance(value, list) or not value:
        raise FormalDailyInputProducerError("universe symbols must be a non-empty array")
    symbols = tuple(item.strip() for item in value if isinstance(item, str))
    if len(symbols) != len(value) or any(not item for item in symbols):
        raise FormalDailyInputProducerError("universe symbols must be non-empty text")
    if symbols != tuple(sorted(set(symbols))):
        raise FormalDailyInputProducerError("universe symbols must be sorted and unique")
    return symbols


def _read_json_object(path: Path) -> dict[str, object]:
    value = _read_json_value(path)
    if not isinstance(value, dict):
        raise FormalDailyInputProducerError("JSON object expected")
    return {str(key): value_item for key, value_item in value.items()}


def _read_json_value(path: Path) -> Any:
    try:
        return json.loads(path.expanduser().resolve().read_text(encoding="utf-8"))
    except (OSError, UnicodeError, json.JSONDecodeError) as error:
        raise FormalDailyInputProducerError(f"JSON unreadable: {path}") from error


def _write_immutable_json(path: Path, payload: Mapping[str, object]) -> None:
    encoded = (_canonical_json(payload) + "\n").encode("utf-8")
    path.parent.mkdir(parents=True, exist_ok=True)
    try:
        with path.open("xb") as stream:
            stream.write(encoded)
            stream.flush()
            os.fsync(stream.fileno())
    except FileExistsError as error:
        raise FormalDailyInputProducerError("daily producer receipt already exists") from error


def _canonical_json(value: object) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def _payload_hash(value: object) -> str:
    return "sha256:" + hashlib.sha256(_canonical_json(value).encode("utf-8")).hexdigest()


def _file_hash_or_none(path: Path) -> str | None:
    try:
        return file_sha256(path) if path.is_file() else None
    except OSError:
        return None


def _env_configured(name: str) -> bool:
    value = os.environ.get(name)
    return isinstance(value, str) and bool(value.strip())


def _aware_datetime(value: object, field_name: str) -> datetime:
    if isinstance(value, datetime):
        parsed = value
    elif isinstance(value, str):
        try:
            parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
        except ValueError as error:
            raise FormalDailyInputProducerError(f"{field_name} must be ISO datetime") from error
    else:
        raise FormalDailyInputProducerError(f"{field_name} must be timezone-aware datetime")
    if parsed.tzinfo is None or parsed.utcoffset() is None:
        raise FormalDailyInputProducerError(f"{field_name} must include timezone")
    return parsed


def _mapping(value: object, field_name: str) -> dict[str, object]:
    if not isinstance(value, Mapping):
        raise FormalDailyInputProducerError(f"{field_name} must be an object")
    return {str(key): item for key, item in value.items()}


def _text_list(value: object) -> list[str]:
    if value is None:
        return []
    if not isinstance(value, (list, tuple)):
        raise FormalDailyInputProducerError("blockers must be an array")
    return [str(item) for item in value]


def _is_sha256(value: object) -> bool:
    return (
        isinstance(value, str)
        and len(value) == 71
        and value.startswith("sha256:")
        and all(char in "0123456789abcdef" for char in value[7:])
    )


def _input_slug(input_name: str) -> str:
    return {
        "causal_non_cash_portfolio_ledger": "ledger",
        "formal_rule_champion_snapshot_history": "rule_history",
        "pit_sector_membership": "sector",
    }[input_name]


def _safe_error(error: Exception) -> str:
    detail = str(error).splitlines()[0].strip() or type(error).__name__
    if len(detail) > 220:
        detail = detail[:217] + "..."
    # Error text from dependencies should never become a secret sink.
    return detail.replace("\x00", "?")
