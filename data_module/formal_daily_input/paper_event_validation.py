"""Paper 執行收據、事件擷取 payload 與帳本列驗證。"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from datetime import date, datetime, timezone
from decimal import Decimal, InvalidOperation
import json
from pathlib import Path
import sqlite3
from urllib.parse import urlparse

from data_module.formal_daily_input.constants_and_types import (
    FormalDailyInputProducerError,
    PAPER_EXECUTION_CAPTURE_WINDOW_MAX_SECONDS,
    PAPER_EXECUTION_EVENT_CAPTURE_MAX_BYTES,
    PAPER_EXECUTION_EVENT_CAPTURE_PARSER_VERSION,
    PAPER_EXECUTION_EVENT_CAPTURE_SCHEMA_VERSION,
    PAPER_EXECUTION_SOURCE_TIME_SEMANTICS,
    RULE_SESSION_CLOSE,
    RULE_SESSION_OPEN,
    TAIPEI,
    TWSE_MIS_STOCK_INFO_ENDPOINT,
)
from data_module.formal_daily_input.io_and_hash_helpers import (
    _aware_datetime,
    _is_sha256,
    _payload_hash,
    _sha256_bytes,
)
from data_module.formal_daily_input.twse_mis_and_calendar import (
    _PAPER_CAPTURE_MISSING,
    _capture_decimal,
    _paper_fill_contract_value,
    _parse_twse_mis_raw_rows,
    _twse_mis_request_url,
)


def _validate_paper_receipt_candidate_and_ledger_rows(
    *,
    payload: Mapping[str, object],
    result: Mapping[str, object],
    ledger: Mapping[str, object],
    expected_fill_ids: set[str],
    expected_portfolio_id: str,
    execution_date: str,
    fill_path: Path,
) -> str | None:
    """Bind receipt result/candidate rows to the committed SQLite rows.

    The queue receipt validator proves hashes and basic ledger identity, but a
    hash-bound receipt can still be made self-consistent while its ``fills``
    projection disagrees with the rows in SQLite.  This read-only check
    compares every persisted fill column that affects quantity, price, cash,
    fees, tax and source identity before Formal can consume it.
    """

    candidate_path_value = result.get("candidate_path")
    candidate_path = (
        Path(candidate_path_value).expanduser().resolve()
        if isinstance(candidate_path_value, str) and candidate_path_value.strip()
        else None
    )
    if candidate_path is None or not candidate_path.is_file():
        return "paper_candidate_path_missing"
    try:
        candidate_value = json.loads(candidate_path.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, json.JSONDecodeError):
        return "paper_candidate_unreadable"
    if not isinstance(candidate_value, Mapping):
        return "paper_candidate_not_object"
    candidate_fills = candidate_value.get("fills")
    result_fills = result.get("fills")
    if not isinstance(candidate_fills, list) or not isinstance(result_fills, list):
        return "paper_candidate_or_result_fills_missing"
    if candidate_fills != result_fills:
        return "paper_candidate_result_fills_mismatch"
    candidate_ledger = candidate_value.get("ledger")
    if not isinstance(candidate_ledger, Mapping) or dict(candidate_ledger) != dict(ledger):
        return "paper_candidate_result_ledger_mismatch"
    result_fill_map: dict[str, Mapping[str, object]] = {}
    for raw_fill in result_fills:
        if not isinstance(raw_fill, Mapping):
            return "paper_result_fill_row_invalid"
        fill_id = raw_fill.get("fill_id")
        if not isinstance(fill_id, str) or not fill_id.strip() or fill_id in result_fill_map:
            return "paper_result_fill_identity_invalid"
        result_fill_map[fill_id] = {
            str(key): value for key, value in raw_fill.items()
        }
    if set(result_fill_map) != expected_fill_ids:
        return "paper_result_fill_ids_mismatch"
    ledger_fill_ids = ledger.get("fill_ids")
    if (
        not isinstance(ledger_fill_ids, list)
        or any(not isinstance(value, str) or not value.strip() for value in ledger_fill_ids)
        or len(set(ledger_fill_ids)) != len(ledger_fill_ids)
        or set(ledger_fill_ids) != expected_fill_ids
    ):
        return "paper_result_ledger_fill_ids_mismatch"

    resolved_fill_path = fill_path.expanduser().resolve()
    if resolved_fill_path.is_symlink() or not resolved_fill_path.is_file():
        return "paper_fill_ledger_missing"
    connection: sqlite3.Connection | None = None
    try:
        uri = f"file:{resolved_fill_path.as_posix()}?mode=ro"
        connection = sqlite3.connect(uri, uri=True)
        connection.row_factory = sqlite3.Row
        connection.execute("PRAGMA query_only=ON")
        placeholders = ",".join("?" for _ in expected_fill_ids)
        rows = connection.execute(
            "SELECT schema_version, fill_id, order_id, portfolio_id, event_date, "
            "stock_code, side, requested_quantity, filled_quantity, "
            "reference_price, fill_price, commission, tax, slippage_cost, "
            "turnover_bp, execution_gap_bp, status, source_event_id, "
            "override_reason, source_type, research_only, "
            "broker_order_allowed, auto_rebalance_allowed "
            "FROM paper_trade_ledger WHERE fill_id IN ("
            + placeholders
            + ")",
            tuple(sorted(expected_fill_ids)),
        ).fetchall()
        if len(rows) != len(expected_fill_ids):
            return "paper_ledger_rows_missing"
        by_id = {str(row["fill_id"]): row for row in rows}
        if set(by_id) != expected_fill_ids:
            return "paper_ledger_fill_ids_mismatch"
        text_fields = (
            "schema_version",
            "fill_id",
            "order_id",
            "portfolio_id",
            "event_date",
            "stock_code",
            "side",
            "status",
            "source_event_id",
            "override_reason",
            "source_type",
        )
        decimal_fields = (
            "reference_price",
            "fill_price",
            "commission",
            "tax",
            "slippage_cost",
        )
        integer_fields = (
            "requested_quantity",
            "filled_quantity",
            "turnover_bp",
            "execution_gap_bp",
        )
        boolean_fields = (
            "research_only",
            "broker_order_allowed",
            "auto_rebalance_allowed",
        )
        for fill_id, expected in result_fill_map.items():
            row = by_id[fill_id]
            if str(expected.get("portfolio_id")) != expected_portfolio_id:
                return f"paper_result_portfolio_id_mismatch:{fill_id}"
            if str(expected.get("event_date")) != execution_date:
                return f"paper_result_event_date_mismatch:{fill_id}"
            for field in text_fields:
                expected_value = expected.get(field)
                actual_value = row[field]
                if expected_value is None or actual_value is None:
                    if expected_value is not None or actual_value is not None:
                        return f"paper_ledger_row_mismatch:{fill_id}:{field}"
                elif str(expected_value) != str(actual_value):
                    return f"paper_ledger_row_mismatch:{fill_id}:{field}"
            for field in decimal_fields:
                expected_value = expected.get(field)
                actual_value = row[field]
                if expected_value is None or actual_value is None:
                    if expected_value is not None or actual_value is not None:
                        return f"paper_ledger_row_mismatch:{fill_id}:{field}"
                    continue
                if isinstance(expected_value, (bool, float)):
                    return f"paper_ledger_row_invalid:{fill_id}:{field}"
                try:
                    if Decimal(str(expected_value)) != Decimal(str(actual_value)):
                        return f"paper_ledger_row_mismatch:{fill_id}:{field}"
                except (InvalidOperation, ValueError, TypeError):
                    return f"paper_ledger_row_invalid:{fill_id}:{field}"
            for field in integer_fields:
                expected_value = expected.get(field)
                actual_value = row[field]
                if expected_value is None or actual_value is None:
                    if expected_value is not None or actual_value is not None:
                        return f"paper_ledger_row_mismatch:{fill_id}:{field}"
                    continue
                if (
                    isinstance(expected_value, bool)
                    or not isinstance(expected_value, int)
                    or isinstance(actual_value, bool)
                    or not isinstance(actual_value, int)
                ):
                    return f"paper_ledger_row_invalid:{fill_id}:{field}"
                if expected_value != actual_value:
                    return f"paper_ledger_row_mismatch:{fill_id}:{field}"
            for field in boolean_fields:
                expected_value = expected.get(field)
                if not isinstance(expected_value, bool):
                    return f"paper_ledger_row_invalid:{fill_id}:{field}"
                actual_value = row[field]
                if isinstance(actual_value, bool) or not isinstance(actual_value, int):
                    return f"paper_ledger_row_invalid:{fill_id}:{field}"
                expected_bool = expected_value
                if actual_value not in (0, 1):
                    return f"paper_ledger_row_invalid:{fill_id}:{field}"
                actual_bool = actual_value == 1
                if expected_bool != actual_bool:
                    return f"paper_ledger_row_mismatch:{fill_id}:{field}"
    except (OSError, RuntimeError, sqlite3.Error, ValueError, TypeError):
        return "paper_ledger_readback_failed"
    finally:
        if connection is not None:
            connection.close()
    return None


def _paper_receipt_formal_eligibility(
    result: Mapping[str, object],
    *,
    fills: Sequence[Mapping[str, object]],
    execution_date: date,
    recorded_at: datetime,
    observed: datetime,
) -> tuple[bool, str | None]:
    """Prove event-time source availability before declaring Formal eligibility.

    The Paper receipt itself is only a custody assertion.  Formal eligibility
    additionally requires a producer-owned, structured exchange capture.  A
    source path and a hash are insufficient because an arbitrary self-authored
    JSON file could otherwise claim an event timestamp while omitting the
    symbols, prices and persisted fill rows that the receipt represents.
    """

    if result.get("execution_event_time_proven") is not True:
        return False, "execution_event_time_not_proven"
    if result.get("formal_consumer_compatible") is not True:
        return False, "paper_result_formal_consumer_incompatible"
    if result.get("execution_replay_mode") not in {
        "same_session_event_time_capture",
        "live_session_capture",
    }:
        return False, "paper_execution_replay_mode_not_event_time_eligible"
    source = result.get("market_source")
    if not isinstance(source, Mapping):
        return False, "paper_execution_market_source_missing"
    if source.get("execution_event_time_proven") is not True:
        return False, "market_source_execution_event_time_not_proven"
    if source.get("execution_source_capture_at_proven") is not True:
        return False, "market_source_capture_time_not_proven"
    if source.get("intraday_open_availability_proven") is not True:
        return False, "market_source_intraday_availability_not_proven"
    if source.get("execution_source_kind") not in {
        "official_intraday_execution_capture",
        "official_session_open_capture",
    }:
        return False, "market_source_kind_not_event_time_eligible"
    if source.get("execution_data_availability") == (
        "delayed_eod_replay_after_session_close"
    ):
        return False, "paper_execution_delayed_eod_not_formal_eligible"
    if source.get("execution_data_availability") not in {
        "same_session_intraday_capture",
        "official_intraday_execution_capture",
        "official_session_open_capture",
    }:
        return False, "market_source_intraday_availability_semantics_missing"
    if source.get("execution_source_time_semantics") == (
        "daily_prices_eod_row_has_no_intraday_capture_timestamp"
    ):
        return False, "market_source_has_no_intraday_capture_timestamp"
    if source.get("execution_source_time_semantics") != (
        PAPER_EXECUTION_SOURCE_TIME_SEMANTICS
    ):
        return False, "market_source_time_semantics_not_bound"
    capture_path_value = source.get("execution_source_capture_path")
    capture_hash = source.get("execution_source_capture_file_hash")
    if not isinstance(capture_path_value, str) or not capture_path_value.strip():
        return False, "market_source_capture_path_missing"
    if not _is_sha256(capture_hash):
        return False, "market_source_capture_file_hash_missing"
    capture_path = Path(capture_path_value).expanduser().resolve()
    if capture_path.is_symlink() or not capture_path.is_file():
        return False, "market_source_capture_file_missing"
    try:
        with capture_path.open("rb") as stream:
            capture_raw = stream.read(PAPER_EXECUTION_EVENT_CAPTURE_MAX_BYTES + 1)
    except OSError:
        return False, "market_source_capture_unreadable"
    if len(capture_raw) > PAPER_EXECUTION_EVENT_CAPTURE_MAX_BYTES:
        return False, "market_source_capture_too_large"
    if _sha256_bytes(capture_raw) != capture_hash:
        return False, "market_source_capture_file_hash_mismatch"
    try:
        event_at = _aware_datetime(
            source.get("execution_event_at"),
            "market_source.execution_event_at",
        ).astimezone(timezone.utc)
        capture_at = _aware_datetime(
            source.get("execution_source_capture_at"),
            "market_source.execution_source_capture_at",
        ).astimezone(timezone.utc)
    except (TypeError, ValueError, FormalDailyInputProducerError):
        return False, "market_source_event_or_capture_time_invalid"
    observed_utc = observed.astimezone(timezone.utc)
    recorded_utc = recorded_at.astimezone(timezone.utc)
    if event_at.astimezone(TAIPEI).date() != execution_date:
        return False, "market_source_event_date_mismatch"
    if event_at > observed_utc or event_at > recorded_utc:
        return False, "market_source_event_time_after_observed"
    if capture_at > observed_utc or capture_at > recorded_utc:
        return False, "market_source_capture_time_after_observed"
    if capture_at < event_at:
        return False, "market_source_capture_time_before_event"
    return _validate_paper_event_capture_payload(
        capture_path=capture_path,
        capture_raw=capture_raw,
        source=source,
        fills=fills,
        execution_date=execution_date,
        event_at=event_at,
        capture_at=capture_at,
        recorded_at=recorded_utc,
        observed=observed_utc,
    )


def _validate_paper_event_capture_payload(
    *,
    capture_path: Path,
    capture_raw: bytes,
    source: Mapping[str, object],
    fills: Sequence[Mapping[str, object]],
    execution_date: date,
    event_at: datetime,
    capture_at: datetime,
    recorded_at: datetime,
    observed: datetime,
) -> tuple[bool, str | None]:
    """Validate an immutable official HTTP capture and its Paper binding.

    The envelope is only metadata.  The source rows are rebuilt from the
    sibling ``raw_response.bin`` using the fixed TWSE MIS parser and endpoint
    contract; a self-authored ``raw_rows`` array is deliberately not accepted.
    Each persisted fill must then match one rebuilt quote by stock, reference
    price and event timestamp.  Its actual fill price is checked against the
    already validated Paper ledger row, so the source cannot silently replace
    the financial value with an unrelated quote.
    """

    try:
        payload_value = json.loads(capture_raw.decode("utf-8"))
    except (UnicodeError, json.JSONDecodeError):
        return False, "market_source_capture_payload_invalid"
    if not isinstance(payload_value, Mapping):
        return False, "market_source_capture_payload_not_object"
    payload = {str(key): value for key, value in payload_value.items()}

    if payload.get("schema_version") != PAPER_EXECUTION_EVENT_CAPTURE_SCHEMA_VERSION:
        return False, "market_source_capture_schema_invalid"
    declared_content_hash = payload.get("content_sha256")
    if not _is_sha256(declared_content_hash):
        return False, "market_source_capture_content_hash_missing"
    payload_without_hash = dict(payload)
    payload_without_hash.pop("content_sha256", None)
    if _payload_hash(payload_without_hash) != declared_content_hash:
        return False, "market_source_capture_content_hash_mismatch"

    authority = payload.get("source_authority")
    if authority != "twse":
        return False, "market_source_capture_authority_invalid"
    source_url = payload.get("source_url")
    if source_url != TWSE_MIS_STOCK_INFO_ENDPOINT:
        return False, "market_source_capture_endpoint_not_supported"
    try:
        parsed_url = urlparse(source_url)
        host = parsed_url.hostname
        parsed_port = parsed_url.port
    except ValueError:
        return False, "market_source_capture_url_invalid"
    if (
        parsed_url.scheme != "https"
        or parsed_url.username is not None
        or parsed_url.password is not None
        or parsed_port is not None
        or host != "mis.twse.com.tw"
        or parsed_url.path != "/stock/api/getStockInfo.jsp"
        or parsed_url.query
    ):
        return False, "market_source_capture_url_not_official"
    if source.get("execution_source_url") != source_url:
        return False, "market_source_capture_url_not_bound"
    if payload.get("source_kind") != "official_session_open_capture":
        return False, "market_source_capture_kind_invalid"
    if payload.get("parser") != PAPER_EXECUTION_EVENT_CAPTURE_PARSER_VERSION:
        return False, "market_source_capture_parser_invalid"
    if payload.get("source_time_semantics") != (
        PAPER_EXECUTION_SOURCE_TIME_SEMANTICS
    ):
        return False, "market_source_capture_time_semantics_invalid"

    execution_date_text = execution_date.isoformat()
    if payload.get("execution_date") != execution_date_text:
        return False, "market_source_capture_execution_date_mismatch"
    if source.get("execution_date") != execution_date_text:
        return False, "market_source_metadata_execution_date_mismatch"
    if source.get("execution_source_capture_schema_version") != (
        PAPER_EXECUTION_EVENT_CAPTURE_SCHEMA_VERSION
    ):
        return False, "market_source_capture_schema_not_bound"
    if source.get("execution_source_authority") != authority:
        return False, "market_source_capture_authority_not_bound"
    if source.get("execution_source_parser_version") != (
        PAPER_EXECUTION_EVENT_CAPTURE_PARSER_VERSION
    ):
        return False, "market_source_capture_parser_not_bound"
    if source.get("execution_source_time_semantics") != (
        PAPER_EXECUTION_SOURCE_TIME_SEMANTICS
    ):
        return False, "market_source_capture_time_semantics_not_bound"
    if source.get("execution_source_capture_content_hash") != declared_content_hash:
        return False, "market_source_capture_content_hash_not_bound"

    payload_event_value = payload.get("execution_event_at")
    payload_capture_value = payload.get("captured_at")
    try:
        payload_event_at = _aware_datetime(
            payload_event_value,
            "paper_capture.execution_event_at",
        ).astimezone(timezone.utc)
        payload_capture_at = _aware_datetime(
            payload_capture_value,
            "paper_capture.captured_at",
        ).astimezone(timezone.utc)
    except (TypeError, ValueError, FormalDailyInputProducerError):
        return False, "market_source_capture_timestamp_invalid"
    if payload_event_at != event_at:
        return False, "market_source_capture_event_time_not_bound"
    if payload_capture_at != capture_at:
        return False, "market_source_capture_capture_time_not_bound"
    if payload_capture_at.astimezone(TAIPEI).date() != execution_date:
        return False, "market_source_capture_not_same_trading_session"
    if payload_event_at.astimezone(TAIPEI).date() != execution_date:
        return False, "market_source_capture_event_date_mismatch"
    event_local_time = payload_event_at.astimezone(TAIPEI).time().replace(tzinfo=None)
    capture_local_time = payload_capture_at.astimezone(TAIPEI).time().replace(
        tzinfo=None
    )
    if not RULE_SESSION_OPEN <= event_local_time < RULE_SESSION_CLOSE:
        return False, "market_source_capture_event_outside_session"
    if not RULE_SESSION_OPEN <= capture_local_time < RULE_SESSION_CLOSE:
        return False, "market_source_capture_not_same_session"
    if payload_event_at > payload_capture_at:
        return False, "market_source_capture_event_after_capture"
    if (
        payload_capture_at - payload_event_at
    ).total_seconds() > PAPER_EXECUTION_CAPTURE_WINDOW_MAX_SECONDS:
        return False, "market_source_capture_window_too_wide"
    if payload_capture_at > recorded_at or payload_capture_at > observed:
        return False, "market_source_capture_time_after_receipt"

    capture_window = payload.get("capture_window")
    if not isinstance(capture_window, Mapping):
        return False, "market_source_capture_window_missing"
    try:
        window_start = _aware_datetime(
            capture_window.get("start_at"),
            "paper_capture.capture_window.start_at",
        ).astimezone(timezone.utc)
        window_end = _aware_datetime(
            capture_window.get("end_at"),
            "paper_capture.capture_window.end_at",
        ).astimezone(timezone.utc)
    except (TypeError, ValueError, FormalDailyInputProducerError):
        return False, "market_source_capture_window_invalid"
    if window_start != payload_event_at or window_end != payload_capture_at:
        return False, "market_source_capture_window_not_bound"
    if window_start > window_end:
        return False, "market_source_capture_window_order_invalid"

    source_event_at_value = source.get("execution_event_at")
    source_capture_at_value = source.get("execution_source_capture_at")
    try:
        source_event_at = _aware_datetime(
            source_event_at_value,
            "market_source.execution_event_at",
        ).astimezone(timezone.utc)
        source_capture_at = _aware_datetime(
            source_capture_at_value,
            "market_source.execution_source_capture_at",
        ).astimezone(timezone.utc)
    except (TypeError, ValueError, FormalDailyInputProducerError):
        return False, "market_source_event_or_capture_time_invalid"
    if source_event_at != payload_event_at or source_capture_at != payload_capture_at:
        return False, "market_source_capture_metadata_time_mismatch"

    raw_response_path_value = payload.get("raw_response_path")
    if not isinstance(raw_response_path_value, str) or not raw_response_path_value.strip():
        return False, "market_source_capture_raw_response_path_missing"
    raw_response_path = Path(raw_response_path_value)
    if raw_response_path.is_absolute():
        return False, "market_source_capture_raw_response_path_not_relative"
    capture_root = capture_path.parent.resolve()
    resolved_raw_response = (capture_root / raw_response_path).resolve()
    try:
        resolved_raw_response.relative_to(capture_root)
    except ValueError:
        return False, "market_source_capture_raw_response_path_escape"
    if resolved_raw_response.is_symlink() or not resolved_raw_response.is_file():
        return False, "market_source_capture_raw_response_missing"
    try:
        with resolved_raw_response.open("rb") as stream:
            raw_response = stream.read(PAPER_EXECUTION_EVENT_CAPTURE_MAX_BYTES + 1)
    except OSError:
        return False, "market_source_capture_raw_response_unreadable"
    if len(raw_response) > PAPER_EXECUTION_EVENT_CAPTURE_MAX_BYTES:
        return False, "market_source_capture_raw_response_too_large"
    raw_response_hash = _sha256_bytes(raw_response)
    if raw_response_hash != payload.get("raw_response_sha256"):
        return False, "market_source_capture_raw_response_hash_mismatch"
    raw_response_bytes = payload.get("raw_response_bytes")
    if (
        isinstance(raw_response_bytes, bool)
        or not isinstance(raw_response_bytes, int)
        or raw_response_bytes != len(raw_response)
        or raw_response_bytes <= 0
    ):
        return False, "market_source_capture_raw_response_size_invalid"
    if source.get("execution_source_raw_response_hash") != raw_response_hash:
        return False, "market_source_capture_raw_response_hash_not_bound"
    source_raw_path_value = source.get("execution_source_raw_response_path")
    if not isinstance(source_raw_path_value, str) or (
        Path(source_raw_path_value).expanduser().resolve() != resolved_raw_response
    ):
        return False, "market_source_capture_raw_response_path_not_bound"

    response_metadata = payload.get("response")
    if not isinstance(response_metadata, Mapping):
        return False, "market_source_capture_response_metadata_missing"
    if response_metadata.get("http_status") != 200:
        return False, "market_source_capture_response_status_invalid"
    final_url = response_metadata.get("final_url")
    request = payload.get("request")
    if not isinstance(request, Mapping):
        return False, "market_source_capture_request_missing"
    request_channels = request.get("ex_ch")
    if (
        request.get("json") != "1"
        or request.get("delay") != "0"
        or not isinstance(request_channels, str)
        or not request_channels.strip()
    ):
        return False, "market_source_capture_request_invalid"
    expected_request_url = _twse_mis_request_url(request_channels)
    if final_url != expected_request_url:
        return False, "market_source_capture_final_url_not_bound"
    if source.get("execution_source_request_url") != expected_request_url:
        return False, "market_source_capture_request_url_not_bound"
    if response_metadata.get("content_encoding") not in {None, "", "identity"}:
        return False, "market_source_capture_content_encoding_unsupported"

    parsed_rows, parse_reason = _parse_twse_mis_raw_rows(
        raw_response,
        request_channels=request_channels,
        execution_date=execution_date,
        captured_at=payload_capture_at,
    )
    if parse_reason is not None:
        return False, parse_reason
    raw_row_count = payload.get("raw_row_count")
    if (
        isinstance(raw_row_count, bool)
        or not isinstance(raw_row_count, int)
        or raw_row_count != len(parsed_rows)
        or raw_row_count <= 0
    ):
        return False, "market_source_capture_raw_row_count_invalid"
    if source.get("execution_source_capture_row_count") != raw_row_count:
        return False, "market_source_capture_raw_row_count_not_bound"
    if not parsed_rows:
        return False, "market_source_capture_raw_rows_missing"
    raw_rows_by_stock: dict[str, Mapping[str, object]] = {}
    for row in parsed_rows:
        stock_code = row.get("stock_code")
        if not isinstance(stock_code, str) or stock_code in raw_rows_by_stock:
            return False, "market_source_capture_raw_stock_ambiguous"
        raw_rows_by_stock[stock_code] = row

    expected_fills: dict[str, dict[str, object]] = {}
    for item in fills:
        raw_fill = item.get("fill")
        expected: dict[str, object] = {}
        for field in (
            "fill_id",
            "order_id",
            "source_event_id",
            "stock_code",
            "side",
            "event_date",
            "filled_quantity",
            "status",
            "reference_price",
            "fill_price",
        ):
            value = _paper_fill_contract_value(raw_fill, item, field)
            if value is _PAPER_CAPTURE_MISSING:
                return False, "paper_capture_expected_fill_fields_missing"
            expected[field] = value
        fill_id = expected["fill_id"]
        if (
            not isinstance(fill_id, str)
            or not fill_id.strip()
            or fill_id in expected_fills
        ):
            return False, "paper_capture_expected_fill_identity_invalid"
        for field in ("order_id", "source_event_id", "stock_code", "side", "status"):
            if not isinstance(expected[field], str) or not str(expected[field]).strip():
                return False, "paper_capture_expected_fill_fields_invalid"
        if expected["event_date"] != execution_date_text:
            return False, "paper_capture_expected_fill_date_mismatch"
        quantity = expected["filled_quantity"]
        if isinstance(quantity, bool) or not isinstance(quantity, int) or quantity < 0:
            return False, "paper_capture_expected_fill_quantity_invalid"
        try:
            reference_price = _capture_decimal(
                expected["reference_price"],
                allow_none=False,
            )
            fill_price = _capture_decimal(expected["fill_price"], allow_none=True)
        except (TypeError, ValueError, FormalDailyInputProducerError):
            return False, "paper_capture_expected_fill_price_invalid"
        if reference_price is None or reference_price <= 0:
            return False, "paper_capture_expected_fill_reference_price_invalid"
        if fill_price is not None and fill_price <= 0:
            return False, "paper_capture_expected_fill_price_invalid"
        expected["reference_price_decimal"] = reference_price
        expected["fill_price_decimal"] = fill_price
        expected_fills[fill_id] = expected

    if not expected_fills:
        return False, "paper_capture_expected_fill_rows_missing"
    seen_stocks: set[str] = set()
    for expected in expected_fills.values():
        stock_code = expected["stock_code"]
        if not isinstance(stock_code, str) or stock_code in seen_stocks:
            return False, "paper_capture_expected_fill_stock_ambiguous"
        seen_stocks.add(stock_code)
        raw_row = raw_rows_by_stock.get(stock_code)
        if raw_row is None:
            return False, "market_source_capture_fill_stock_not_captured"
        try:
            raw_price = _capture_decimal(raw_row.get("price"), allow_none=False)
        except (TypeError, ValueError, FormalDailyInputProducerError):
            return False, "market_source_capture_raw_row_price_invalid"
        if raw_price != expected["reference_price_decimal"]:
            return False, "market_source_capture_source_price_mismatch"
        raw_event_value = raw_row.get("observed_at")
        try:
            raw_observed_at = _aware_datetime(
                raw_event_value,
                "paper_capture.raw_rows.observed_at",
            ).astimezone(timezone.utc)
        except (TypeError, ValueError, FormalDailyInputProducerError):
            return False, "market_source_capture_raw_row_event_time_invalid"
        if not window_start <= raw_observed_at <= window_end:
            return False, "market_source_capture_raw_row_outside_capture_window"
        fill_price_value = expected.get("fill_price_decimal")
        quantity_value = expected.get("filled_quantity")
        if fill_price_value is not None and not isinstance(fill_price_value, Decimal):
            return False, "paper_capture_expected_fill_price_invalid"
        if (
            isinstance(quantity_value, bool)
            or not isinstance(quantity_value, int)
            or quantity_value < 0
        ):
            return False, "paper_capture_expected_fill_quantity_invalid"
        if quantity_value > 0 and fill_price_value is None:
            return False, "market_source_capture_fill_price_missing"
        if quantity_value == 0 and fill_price_value is not None:
            return False, "market_source_capture_zero_fill_price_invalid"
    return True, None
