"""Fail-closed structural validator for real-data ML arena bundles.

This module does not build features, create labels, or authorize model training.
It validates an immutable JSON bundle against an explicit v2 contract and
reports source/qualification claims separately from structural consistency.
"""

from __future__ import annotations

from collections import Counter
from datetime import date, datetime, time, timedelta
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP, localcontext
import hashlib
import json
from pathlib import Path
import re
from typing import Any
from zoneinfo import ZoneInfo


SCHEMA_VERSION = "baldr.real_bundle_validation.v2"
TAIPEI = ZoneInfo("Asia/Taipei")
DECISION_TIME = time(17, 30, 0)
LABEL_MATURITY_TIME = time(9, 5, 0)
LABEL_OPEN_EARLIEST_TIME = time(9, 0, 0)
MIN_MATURE_DECISION_DATES = 60
ROW_HASH_POLICY = "canonical_json_excluding_row_sha256_v1"

FEATURE_IDS = frozenset(
    {
        "momentum20_adjusted_close_bp",
        "volatility20_adjusted_close_bp",
        "volume_change20_shares_bp",
    }
)
FEATURE_UNIT = "bp"

EQUITY_PRICE_BASIS = "corporate_action_adjusted_total_return"
BENCHMARK_ID = "TAIEX_TOTAL_RETURN_IR0001"
FORMULA_ARITHMETIC = "arithmetic_excess_return_bp_v1"
FORMULA_RELATIVE = "relative_excess_return_bp_v1"
FORMULA_IDS = frozenset({FORMULA_ARITHMETIC, FORMULA_RELATIVE})
ROUNDING_POLICY = "round_half_up_to_integer_bp"
QUALITY_STATUSES = frozenset({"observed", "degraded", "missing"})
SOURCE_KINDS = frozenset(
    {
        "equity_daily_ohlcv_direct",
        "equity_adjusted_total_return_ohlcv_direct",
        "equity_adjusted_total_return_ohlcv_derived",
        "equity_adjusted_total_return_open_direct",
        "equity_adjusted_total_return_open_derived",
        "benchmark_taiex_tri_open_direct",
        "benchmark_taiex_tri_open_derived",
        "benchmark_taiex_tri_close_direct",
        "benchmark_taiex_price_index_open_direct",
        "corporate_action_ledger_direct",
        "trading_calendar_direct",
    }
)
DERIVED_SOURCE_KINDS = frozenset(
    {
        "equity_adjusted_total_return_ohlcv_derived",
        "equity_adjusted_total_return_open_derived",
        "benchmark_taiex_tri_open_derived",
    }
)
PRICE_FEATURE_SOURCE_KINDS = frozenset(
    {
        "equity_adjusted_total_return_ohlcv_direct",
        "equity_adjusted_total_return_ohlcv_derived",
    }
)
FEATURE_DEPENDENCIES = {
    "momentum20_adjusted_close_bp": PRICE_FEATURE_SOURCE_KINDS,
    "volatility20_adjusted_close_bp": PRICE_FEATURE_SOURCE_KINDS,
    "volume_change20_shares_bp": frozenset(
        {
            "equity_daily_ohlcv_direct",
            "equity_adjusted_total_return_ohlcv_direct",
            "equity_adjusted_total_return_ohlcv_derived",
        }
    ),
}
ACTION_EVENT_TYPES = frozenset(
    {
        "cash_dividend",
        "stock_dividend",
        "capital_reduction",
        "split",
        "rights_issue",
        "merger_or_reorganization",
    }
)
DERIVED_SOURCE_INPUT_KINDS = {
    "equity_adjusted_total_return_ohlcv_derived": frozenset(
        {"equity_daily_ohlcv_direct", "corporate_action_ledger_direct"}
    ),
    "equity_adjusted_total_return_open_derived": frozenset(
        {"equity_daily_ohlcv_direct", "corporate_action_ledger_direct"}
    ),
    "benchmark_taiex_tri_open_derived": frozenset(
        {"benchmark_taiex_price_index_open_direct", "benchmark_taiex_tri_close_direct"}
    ),
}
GATE_IDS = frozenset(
    {
        "source_authority",
        "license_and_cloud_use",
        "action_ledger_coverage",
        "benchmark_authority",
        "pit_clock",
        "sample_universe_completeness",
    }
)
SHA256_RE = re.compile(r"\A(?:sha256:)?[0-9a-fA-F]{64}\Z")
TICKER_RE = re.compile(r"\A[0-9]{4,6}\Z")
DATE_RE = re.compile(r"\A[0-9]{4}-[0-9]{2}-[0-9]{2}\Z")
TIMESTAMP_RE = re.compile(
    r"\A[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}"
    r"(?:\.[0-9]+)?(?:Z|[+-][0-9]{2}:[0-9]{2})\Z"
)


class _DuplicateJSONKey(ValueError):
    """Raised when a JSON object repeats a key."""


def _unique_object(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    result: dict[str, Any] = {}
    for key, value in pairs:
        if key in result:
            raise _DuplicateJSONKey(f"duplicate JSON key: {key}")
        result[key] = value
    return result


def _reject_non_json_constant(value: str) -> None:
    raise ValueError(f"non-standard JSON numeric constant: {value}")


def _read_json_object(path: Path) -> dict[str, Any]:
    with path.open("r", encoding="utf-8") as stream:
        value = json.load(
            stream,
            parse_float=Decimal,
            parse_constant=_reject_non_json_constant,
            object_pairs_hook=_unique_object,
        )
    if not isinstance(value, dict):
        raise ValueError("JSON root must be an object")
    return value


def _file_sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _canonical_hash_value(value: Any) -> Any:
    """Normalize parsed JSON values for the declared per-sample hash policy."""
    if isinstance(value, Decimal):
        return format(value, "f")
    if isinstance(value, dict):
        return {key: _canonical_hash_value(item) for key, item in value.items()}
    if isinstance(value, list):
        return [_canonical_hash_value(item) for item in value]
    return value


def _sample_row_sha256(sample: dict[str, Any]) -> str | None:
    payload = {key: value for key, value in sample.items() if key != "row_sha256"}
    try:
        canonical = json.dumps(
            _canonical_hash_value(payload),
            ensure_ascii=False,
            sort_keys=True,
            separators=(",", ":"),
        ).encode("utf-8")
    except (TypeError, ValueError):
        return None
    return hashlib.sha256(canonical).hexdigest()


def _nonempty_string(value: Any) -> bool:
    return isinstance(value, str) and bool(value.strip())


def _exact_int(value: Any) -> bool:
    return type(value) is int


def _parse_date(value: Any) -> date | None:
    if not isinstance(value, str) or not DATE_RE.fullmatch(value):
        return None
    try:
        return date.fromisoformat(value)
    except ValueError:
        return None


def _parse_timestamp(value: Any) -> datetime | None:
    if not isinstance(value, str) or not TIMESTAMP_RE.fullmatch(value):
        return None
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None
    if parsed.tzinfo is None or parsed.utcoffset() is None:
        return None
    return parsed


def _to_taipei(parsed: datetime | None) -> datetime | None:
    if parsed is None:
        return None
    try:
        return parsed.astimezone(TAIPEI)
    except (OverflowError, ValueError):
        return None


def _decimal_positive(value: Any) -> Decimal | None:
    if type(value) is int:
        parsed = Decimal(value)
    elif isinstance(value, Decimal):
        parsed = value
    elif isinstance(value, str):
        try:
            parsed = Decimal(value)
        except InvalidOperation:
            return None
    else:
        # JSON floats are parsed as Decimal; bool and binary floats are rejected.
        return None
    if not parsed.is_finite() or parsed <= 0:
        return None
    return parsed


def _hash_text(value: Any) -> str | None:
    if not isinstance(value, str) or not SHA256_RE.fullmatch(value):
        return None
    return value.removeprefix("sha256:").lower()


def _add_issue(
    issues: Counter[str],
    fatal: Counter[str],
    code: str,
    *,
    is_fatal: bool = True,
) -> None:
    issues[code] += 1
    if is_fatal:
        fatal[code] += 1


def _source_registry(
    bundle: dict[str, Any],
    issues: Counter[str],
    fatal: Counter[str],
) -> tuple[dict[str, dict[str, Any]], dict[str, datetime]]:
    raw_sources = bundle.get("sources")
    if not isinstance(raw_sources, list):
        _add_issue(issues, fatal, "sources_not_list")
        return {}, {}

    sources: dict[str, dict[str, Any]] = {}
    receipt_times: dict[str, datetime] = {}
    for source in raw_sources:
        if not isinstance(source, dict):
            _add_issue(issues, fatal, "source_record_malformed")
            continue
        source_id = source.get("source_id")
        if not _nonempty_string(source_id):
            _add_issue(issues, fatal, "source_id_missing")
            continue
        if source_id in sources:
            _add_issue(issues, fatal, "source_id_duplicated")
            continue
        sources[source_id] = source

        source_status = source.get("quality_status")
        if not isinstance(source_status, str) or source_status not in QUALITY_STATUSES:
            _add_issue(issues, fatal, "source_quality_status_invalid")
            source_status = "missing"
        source_kind = source.get("source_kind")
        if not isinstance(source_kind, str) or source_kind not in SOURCE_KINDS:
            _add_issue(issues, fatal, "source_kind_invalid")
        for field, reason_field in (
            ("dataset_id", "dataset_id_reason"),
            ("source_version", "source_version_reason"),
            ("license_id", "license_id_reason"),
        ):
            if not _nonempty_string(source.get(field)) and not _nonempty_string(
                source.get(reason_field)
            ):
                _add_issue(issues, fatal, f"source_{field}_missing")
        if source_status == "observed" and not _nonempty_string(source.get("source_version")):
            _add_issue(issues, fatal, "observed_source_version_missing")

        response_hash = source.get("response_sha256")
        if _hash_text(response_hash) is None:
            if source_status == "observed":
                _add_issue(issues, fatal, "observed_source_response_hash_invalid")
            elif response_hash is not None:
                _add_issue(issues, fatal, "source_response_hash_invalid")
            else:
                _add_issue(issues, fatal, "source_response_hash_unavailable", is_fatal=False)

        received_at = _parse_timestamp(source.get("received_at"))
        if received_at is None:
            if source_status == "observed":
                _add_issue(issues, fatal, "observed_source_receipt_missing_or_timezone_naive")
            elif source.get("received_at") is not None:
                _add_issue(issues, fatal, "source_receipt_invalid")
            else:
                _add_issue(issues, fatal, "source_receipt_unavailable", is_fatal=False)
        else:
            receipt_times[source_id] = received_at

        published_raw = source.get("source_available_at")
        if published_raw is None:
            if not _nonempty_string(source.get("source_available_at_reason")):
                _add_issue(issues, fatal, "unknown_source_publication_time_unexplained")
        else:
            published_at = _parse_timestamp(published_raw)
            if published_at is None:
                _add_issue(issues, fatal, "source_publication_time_invalid")
            elif received_at is not None and published_at > received_at:
                _add_issue(issues, fatal, "source_receipt_precedes_publication")

    upstream_by_id: dict[str, set[str]] = {}
    for source_id, source in sources.items():
        source_kind = source.get("source_kind")
        source_status = source.get("quality_status")
        if isinstance(source_kind, str) and source_kind in DERIVED_SOURCE_KINDS:
            required_lineage = source_status == "observed"
            for field in ("transformation_id", "transformation_version"):
                if not _nonempty_string(source.get(field)):
                    _add_issue(
                        issues,
                        fatal,
                        f"derived_source_{field}_missing",
                        is_fatal=required_lineage,
                    )
            if _hash_text(source.get("transformation_sha256")) is None:
                _add_issue(
                    issues,
                    fatal,
                    "derived_source_transformation_hash_invalid",
                    is_fatal=required_lineage,
                )
            raw_upstream = source.get("upstream_source_refs")
            upstream, _ = _validate_reference_list(
                raw_upstream if raw_upstream is not None or required_lineage else [],
                sources,
                issues,
                fatal,
                required=required_lineage,
            )
            upstream_ids = {upstream_id for upstream_id, _, _ in upstream}
            upstream_by_id[source_id] = upstream_ids
            expected_kinds = DERIVED_SOURCE_INPUT_KINDS.get(source_kind, frozenset())
            found_kinds = {
                parent.get("source_kind")
                for _, parent, _ in upstream
                if isinstance(parent.get("source_kind"), str)
            }
            if not expected_kinds.issubset(found_kinds):
                _add_issue(
                    issues,
                    fatal,
                    "derived_source_required_upstream_kind_missing",
                    is_fatal=required_lineage,
                )
        elif source.get("upstream_source_refs") not in (None, []):
            _add_issue(issues, fatal, "direct_source_has_derived_lineage_fields")

    # Reject cycles so a derived source cannot appear to provide its own lineage.
    visited: set[str] = set()
    active: set[str] = set()

    def visit(source_id: str) -> None:
        if source_id in active:
            _add_issue(issues, fatal, "derived_source_lineage_cycle")
            return
        if source_id in visited:
            return
        active.add(source_id)
        for parent_id in upstream_by_id.get(source_id, set()):
            if parent_id in upstream_by_id:
                visit(parent_id)
        active.remove(source_id)
        visited.add(source_id)

    for source_id in upstream_by_id:
        visit(source_id)

    if not raw_sources:
        _add_issue(issues, fatal, "source_registry_empty")
    return sources, receipt_times


def _validate_source_ref(
    reference: Any,
    sources: dict[str, dict[str, Any]],
    issues: Counter[str],
    fatal: Counter[str],
    *,
    required: bool,
) -> tuple[str | None, dict[str, Any] | None, datetime | None]:
    if not isinstance(reference, dict):
        _add_issue(issues, fatal, "source_reference_malformed", is_fatal=required)
        return None, None, None
    source_id = reference.get("source_id")
    if not _nonempty_string(source_id):
        _add_issue(issues, fatal, "source_reference_id_missing", is_fatal=required)
        return None, None, None
    source = sources.get(source_id)
    if source is None:
        _add_issue(issues, fatal, "source_reference_unknown", is_fatal=required)
        return source_id, None, None

    if reference.get("source_version") != source.get("source_version"):
        _add_issue(issues, fatal, "source_reference_version_mismatch", is_fatal=required)
    if not _nonempty_string(reference.get("source_version")):
        _add_issue(issues, fatal, "source_reference_version_missing", is_fatal=required)
    ref_hash = _hash_text(reference.get("response_sha256"))
    source_hash = _hash_text(source.get("response_sha256"))
    if ref_hash is None or source_hash is None or ref_hash != source_hash:
        _add_issue(issues, fatal, "source_reference_hash_mismatch", is_fatal=required)
    received_at = _parse_timestamp(source.get("received_at"))
    return source_id, source, received_at


def _validate_reference_list(
    raw_refs: Any,
    sources: dict[str, dict[str, Any]],
    issues: Counter[str],
    fatal: Counter[str],
    *,
    required: bool,
) -> tuple[list[tuple[str, dict[str, Any], datetime | None]], list[datetime]]:
    if not isinstance(raw_refs, list):
        _add_issue(issues, fatal, "source_references_not_list", is_fatal=required)
        return [], []
    if required and not raw_refs:
        _add_issue(issues, fatal, "required_source_references_empty")
    validated: list[tuple[str, dict[str, Any], datetime | None]] = []
    receipts: list[datetime] = []
    seen: set[str] = set()
    for reference in raw_refs:
        source_id, source, received_at = _validate_source_ref(
            reference, sources, issues, fatal, required=required
        )
        if source_id is None or source is None:
            continue
        if required and source.get("quality_status") != "observed":
            _add_issue(issues, fatal, "required_source_reference_not_observed")
        if source_id in seen:
            _add_issue(issues, fatal, "source_reference_duplicated", is_fatal=required)
            continue
        seen.add(source_id)
        validated.append((source_id, source, received_at))
        if received_at is None:
            _add_issue(issues, fatal, "referenced_source_receipt_missing", is_fatal=required)
        else:
            receipts.append(received_at)
    return validated, receipts


def _validate_calendar(
    bundle: dict[str, Any],
    sources: dict[str, dict[str, Any]],
    issues: Counter[str],
    fatal: Counter[str],
) -> tuple[list[date], str | None]:
    calendar = bundle.get("session_calendar")
    if not isinstance(calendar, dict):
        _add_issue(issues, fatal, "session_calendar_missing")
        return [], None
    if calendar.get("timezone") != "Asia/Taipei":
        _add_issue(issues, fatal, "session_calendar_timezone_invalid")
    version = calendar.get("version")
    if not _nonempty_string(version):
        _add_issue(issues, fatal, "session_calendar_version_missing")
        version = None
    raw_sessions = calendar.get("session_dates")
    if not isinstance(raw_sessions, list):
        _add_issue(issues, fatal, "session_calendar_dates_not_list")
        raw_sessions = []
    parsed = [_parse_date(item) for item in raw_sessions]
    if any(item is None for item in parsed):
        _add_issue(issues, fatal, "session_calendar_date_invalid")
    sessions = [item for item in parsed if item is not None]
    if len(sessions) != len(set(sessions)):
        _add_issue(issues, fatal, "session_calendar_duplicate_date")
    if sessions != sorted(sessions):
        _add_issue(issues, fatal, "session_calendar_dates_not_sorted")
    if not sessions:
        _add_issue(issues, fatal, "session_calendar_empty")
    dates_bytes = json.dumps(
        [item.isoformat() for item in sessions],
        ensure_ascii=False,
        separators=(",", ":"),
    ).encode("utf-8")
    declared_dates_hash = _hash_text(calendar.get("session_dates_sha256"))
    actual_dates_hash = hashlib.sha256(dates_bytes).hexdigest()
    if declared_dates_hash is None or declared_dates_hash != actual_dates_hash:
        _add_issue(issues, fatal, "session_calendar_date_hash_mismatch")

    reference = calendar.get("source_ref")
    _, source, _ = _validate_source_ref(reference, sources, issues, fatal, required=True)
    if source is not None and source.get("source_kind") != "trading_calendar_direct":
        _add_issue(issues, fatal, "session_calendar_source_kind_mismatch")
    return sessions, version


def _expected_cutoff(decision_date: date) -> datetime:
    return datetime.combine(decision_date, DECISION_TIME, tzinfo=TAIPEI)


def _validate_decision_time(
    sample: dict[str, Any],
    issues: Counter[str],
    fatal: Counter[str],
) -> tuple[date | None, datetime | None]:
    decision_date = _parse_date(sample.get("decision_date"))
    if decision_date is None:
        _add_issue(issues, fatal, "decision_date_invalid")
    decision_at = _parse_timestamp(sample.get("decision_at"))
    if decision_at is None:
        _add_issue(issues, fatal, "decision_at_missing_or_timezone_naive")
        return decision_date, None
    local = _to_taipei(decision_at)
    if local is None:
        _add_issue(issues, fatal, "decision_at_timezone_conversion_failed")
        return decision_date, None
    if local.utcoffset() != timedelta(hours=8):
        _add_issue(issues, fatal, "decision_at_not_taipei_offset")
    if decision_date is not None:
        if local.date() != decision_date:
            _add_issue(issues, fatal, "decision_date_timestamp_mismatch")
        if local != _expected_cutoff(decision_date):
            _add_issue(issues, fatal, "decision_at_not_fixed_1730_cutoff")
    return decision_date, decision_at


def _validate_feature(
    feature_id: str,
    feature: Any,
    decision_at: datetime | None,
    sources: dict[str, dict[str, Any]],
    issues: Counter[str],
    fatal: Counter[str],
    statuses: Counter[str],
) -> None:
    if not isinstance(feature, dict):
        _add_issue(issues, fatal, "feature_record_malformed")
        return
    if feature.get("feature_id") != feature_id:
        _add_issue(issues, fatal, "feature_id_key_mismatch")
    status = feature.get("quality_status")
    if not isinstance(status, str) or status not in QUALITY_STATUSES:
        _add_issue(issues, fatal, "feature_quality_status_invalid")
        return
    statuses[status] += 1

    value = feature.get("qualified_value")
    refs, receipts = _validate_reference_list(
        feature.get("source_refs")
        if feature.get("source_refs") is not None or status == "observed"
        else [],
        sources,
        issues,
        fatal,
        required=(status == "observed"),
    )
    reasons = feature.get("reasons")
    if not isinstance(reasons, list):
        _add_issue(issues, fatal, "feature_reasons_not_list")
        reasons = []
    if status in {"missing", "degraded"} and not any(
        _nonempty_string(reason) for reason in reasons
    ):
        _add_issue(issues, fatal, "non_observed_feature_reason_missing")

    if status == "observed":
        if not _exact_int(value):
            _add_issue(issues, fatal, "observed_feature_value_not_exact_integer")
        if feature.get("unit") != FEATURE_UNIT:
            _add_issue(issues, fatal, "feature_unit_invalid")
        if feature.get("candidate_value") is not None:
            _add_issue(issues, fatal, "candidate_value_cannot_replace_formal_value")
        allowed_kinds = FEATURE_DEPENDENCIES.get(feature_id, frozenset())
        if not refs:
            _add_issue(issues, fatal, "observed_feature_source_refs_missing")
        for _, source, received_at in refs:
            source_kind = source.get("source_kind")
            if not isinstance(source_kind, str) or source_kind not in allowed_kinds:
                _add_issue(issues, fatal, "feature_source_dependency_kind_invalid")
            if received_at is not None and decision_at is not None and received_at > decision_at:
                _add_issue(issues, fatal, "feature_source_received_after_decision")
    else:
        if value is not None:
            _add_issue(issues, fatal, "non_observed_feature_has_formal_value")
        if feature.get("unit") is not None and feature.get("unit") != FEATURE_UNIT:
            _add_issue(issues, fatal, "non_observed_feature_unit_invalid")

    computed_at = _parse_timestamp(feature.get("computed_at"))
    available_at = _parse_timestamp(feature.get("available_at"))
    if status == "observed":
        if computed_at is None or available_at is None:
            _add_issue(issues, fatal, "observed_feature_clock_missing_or_timezone_naive")
        else:
            if receipts and computed_at < max(receipts):
                _add_issue(issues, fatal, "feature_computed_before_source_receipt")
            if available_at < computed_at:
                _add_issue(issues, fatal, "feature_available_before_computation")
            if decision_at is not None and (computed_at > decision_at or available_at > decision_at):
                _add_issue(issues, fatal, "feature_computed_or_available_after_decision")
            if receipts and available_at < max(receipts):
                _add_issue(issues, fatal, "feature_available_before_source_receipt")
    else:
        for field, parsed in (("computed_at", computed_at), ("available_at", available_at)):
            raw = feature.get(field)
            if raw is not None and parsed is None:
                _add_issue(issues, fatal, "non_observed_feature_clock_invalid")
        if computed_at is not None and decision_at is not None and computed_at > decision_at:
            _add_issue(issues, fatal, "non_observed_feature_computed_after_decision")
        if available_at is not None and decision_at is not None and available_at > decision_at:
            _add_issue(issues, fatal, "non_observed_feature_available_after_decision")


def _label_formula_bp(
    equity_entry: Decimal,
    equity_exit: Decimal,
    benchmark_entry: Decimal,
    benchmark_exit: Decimal,
    formula_id: str,
) -> int | None:
    if formula_id not in FORMULA_IDS:
        return None
    try:
        with localcontext() as context:
            context.prec = 50
            stock_gross = equity_exit / equity_entry
            benchmark_gross = benchmark_exit / benchmark_entry
            if formula_id == FORMULA_ARITHMETIC:
                raw_bp = (stock_gross - benchmark_gross) * Decimal(10_000)
            else:
                raw_bp = (stock_gross / benchmark_gross - Decimal(1)) * Decimal(10_000)
            return int(raw_bp.quantize(Decimal("1"), rounding=ROUND_HALF_UP))
    except (InvalidOperation, ArithmeticError):
        return None


def _validate_endpoint(
    endpoint: Any,
    *,
    required: bool,
    expected_date: date | None,
    expected_kind: str,
    expected_basis: str | None,
    sources: dict[str, dict[str, Any]],
    issues: Counter[str],
    fatal: Counter[str],
) -> tuple[Decimal | None, datetime | None, datetime | None]:
    if endpoint is None and not required:
        return None, None, None
    if not isinstance(endpoint, dict):
        _add_issue(issues, fatal, "label_endpoint_malformed", is_fatal=required)
        return None, None, None
    endpoint_date = _parse_date(endpoint.get("session_date"))
    if endpoint_date is None or expected_date is None or endpoint_date != expected_date:
        _add_issue(issues, fatal, "label_endpoint_session_date_mismatch", is_fatal=required)
    if endpoint.get("observation_kind") != expected_kind:
        _add_issue(issues, fatal, "label_endpoint_observation_kind_invalid", is_fatal=required)
    if expected_basis is not None and endpoint.get("price_basis") != expected_basis:
        _add_issue(issues, fatal, "equity_endpoint_price_basis_invalid", is_fatal=required)
    if expected_basis is None and endpoint.get("benchmark_id") != BENCHMARK_ID:
        _add_issue(issues, fatal, "benchmark_endpoint_identity_invalid", is_fatal=required)

    observed_at = _parse_timestamp(endpoint.get("observed_at"))
    if observed_at is None:
        _add_issue(issues, fatal, "label_endpoint_observation_time_missing_or_naive", is_fatal=required)
    elif expected_date is not None:
        observed_local = _to_taipei(observed_at)
        if observed_local is None or observed_local.date() != expected_date:
            _add_issue(issues, fatal, "label_endpoint_observation_date_mismatch", is_fatal=required)
        elif not LABEL_OPEN_EARLIEST_TIME <= observed_local.time() <= LABEL_MATURITY_TIME:
            _add_issue(issues, fatal, "label_endpoint_observation_outside_open_window", is_fatal=required)

    value = _decimal_positive(endpoint.get("value"))
    if value is None:
        _add_issue(issues, fatal, "label_endpoint_value_invalid", is_fatal=required)

    refs, receipts = _validate_reference_list(
        [endpoint.get("source_ref")], sources, issues, fatal, required=required
    )
    source_receipt = receipts[0] if receipts else None
    if refs:
        expected_source_kinds = (
            {"equity_adjusted_total_return_open_direct", "equity_adjusted_total_return_open_derived"}
            if expected_basis is not None
            else {"benchmark_taiex_tri_open_direct", "benchmark_taiex_tri_open_derived"}
        )
        actual_source_kind = refs[0][1].get("source_kind")
        if not isinstance(actual_source_kind, str) or actual_source_kind not in expected_source_kinds:
            _add_issue(issues, fatal, "label_endpoint_source_kind_invalid", is_fatal=required)
    return value, observed_at, source_receipt


def _validate_action_coverage(
    evidence: Any,
    *,
    start_date: date | None,
    end_date: date | None,
    sources: dict[str, dict[str, Any]],
    issues: Counter[str],
    fatal: Counter[str],
    required: bool,
) -> list[datetime]:
    if evidence is None and not required:
        return []
    if not isinstance(evidence, dict):
        _add_issue(issues, fatal, "action_coverage_evidence_missing", is_fatal=required)
        return []
    if evidence.get("status") != "verified":
        _add_issue(issues, fatal, "action_coverage_not_verified", is_fatal=required)
    coverage_start = _parse_date(evidence.get("coverage_start_date"))
    coverage_end = _parse_date(evidence.get("coverage_end_date"))
    if (
        coverage_start is None
        or coverage_end is None
        or start_date is None
        or end_date is None
        or coverage_start > start_date
        or coverage_end < end_date
    ):
        _add_issue(issues, fatal, "action_coverage_window_incomplete", is_fatal=required)
    event_types = evidence.get("covered_event_types")
    if (
        not isinstance(event_types, list)
        or any(not isinstance(item, str) for item in event_types)
        or set(event_types) != ACTION_EVENT_TYPES
    ):
        _add_issue(issues, fatal, "action_coverage_event_types_incomplete", is_fatal=required)
    refs, receipts = _validate_reference_list(
        evidence.get("ledger_source_refs")
        if evidence.get("ledger_source_refs") is not None or required
        else [],
        sources,
        issues,
        fatal,
        required=required,
    )
    if any(source.get("source_kind") != "corporate_action_ledger_direct" for _, source, _ in refs):
        _add_issue(issues, fatal, "action_coverage_source_kind_invalid", is_fatal=required)
    evidence_hash = _hash_text(evidence.get("evidence_sha256"))
    if evidence_hash is None:
        _add_issue(issues, fatal, "action_coverage_evidence_hash_invalid", is_fatal=required)
    return receipts


def _validate_benchmark_authority(
    evidence: Any,
    sources: dict[str, dict[str, Any]],
    issues: Counter[str],
    fatal: Counter[str],
    required: bool,
) -> list[datetime]:
    if evidence is None and not required:
        return []
    if not isinstance(evidence, dict):
        _add_issue(issues, fatal, "benchmark_authority_evidence_missing", is_fatal=required)
        return []
    if evidence.get("status") != "verified":
        _add_issue(issues, fatal, "benchmark_authority_not_verified", is_fatal=required)
    if evidence.get("benchmark_id") != BENCHMARK_ID:
        _add_issue(issues, fatal, "benchmark_authority_identity_invalid", is_fatal=required)
    refs, receipts = _validate_reference_list(
        evidence.get("source_refs") if evidence.get("source_refs") is not None or required else [],
        sources,
        issues,
        fatal,
        required=required,
    )
    if any(
        not isinstance(source.get("source_kind"), str)
        or source.get("source_kind")
        not in {"benchmark_taiex_tri_open_direct", "benchmark_taiex_tri_open_derived"}
        for _, source, _ in refs
    ):
        _add_issue(issues, fatal, "benchmark_authority_source_kind_invalid", is_fatal=required)
    if _hash_text(evidence.get("evidence_sha256")) is None:
        _add_issue(issues, fatal, "benchmark_authority_evidence_hash_invalid", is_fatal=required)
    return receipts


def _validate_label(
    label: Any,
    *,
    bundle_contract: dict[str, Any],
    decision_date: date | None,
    decision_at: datetime | None,
    calendar_version: str | None,
    sessions: list[date],
    sources: dict[str, dict[str, Any]],
    bundle_created_at: datetime | None,
    issues: Counter[str],
    fatal: Counter[str],
    statuses: Counter[str],
) -> tuple[datetime | None, bool]:
    initial_fatal_count = sum(fatal.values())
    if not isinstance(label, dict):
        _add_issue(issues, fatal, "label_record_malformed")
        return None, False
    if label.get("calendar_version") != calendar_version:
        _add_issue(issues, fatal, "label_calendar_version_mismatch")
    status = label.get("quality_status")
    if not isinstance(status, str) or status not in QUALITY_STATUSES:
        _add_issue(issues, fatal, "label_quality_status_invalid")
        return None, False
    statuses[status] += 1
    value = label.get("forward_excess_return_bp")
    if status == "observed":
        if not _exact_int(value):
            _add_issue(issues, fatal, "observed_label_not_exact_integer")
        if not _nonempty_string(label.get("formula_id")):
            _add_issue(issues, fatal, "label_formula_id_missing")
    elif value is not None:
        _add_issue(issues, fatal, "non_observed_label_has_formal_value")
    if status in {"missing", "degraded"}:
        reasons = label.get("reasons")
        if not isinstance(reasons, list) or not any(_nonempty_string(x) for x in reasons):
            _add_issue(issues, fatal, "non_observed_label_reason_missing")

    contract = label.get("contract")
    if not isinstance(contract, dict):
        _add_issue(issues, fatal, "label_contract_missing")
        contract = {}
    formula_id = contract.get("formula_id")
    if not isinstance(formula_id, str) or formula_id not in FORMULA_IDS:
        _add_issue(issues, fatal, "label_formula_unsupported")
    if formula_id != bundle_contract.get("formula_id"):
        _add_issue(issues, fatal, "sample_label_formula_differs_from_bundle")
    if label.get("formula_id") != formula_id:
        _add_issue(issues, fatal, "label_formula_field_mismatch")
    if contract.get("rounding_policy") != ROUNDING_POLICY:
        _add_issue(issues, fatal, "label_rounding_policy_invalid")
    if contract.get("rounding_policy") != bundle_contract.get("rounding_policy"):
        _add_issue(issues, fatal, "sample_label_rounding_differs_from_bundle")
    if contract.get("equity_price_basis") != EQUITY_PRICE_BASIS:
        _add_issue(issues, fatal, "label_equity_price_basis_invalid")
    if contract.get("equity_price_basis") != bundle_contract.get("equity_price_basis"):
        _add_issue(issues, fatal, "sample_label_equity_basis_differs_from_bundle")
    if contract.get("benchmark_id") != BENCHMARK_ID:
        _add_issue(issues, fatal, "label_benchmark_identity_invalid")
    if contract.get("benchmark_id") != bundle_contract.get("benchmark_id"):
        _add_issue(issues, fatal, "sample_label_benchmark_differs_from_bundle")
    if not _exact_int(contract.get("entry_offset_sessions")) or contract.get(
        "entry_offset_sessions"
    ) != 1 or contract.get("entry_offset_sessions") != bundle_contract.get(
        "entry_offset_sessions"
    ):
        _add_issue(issues, fatal, "label_entry_offset_invalid")
    if not _exact_int(contract.get("exit_offset_sessions")) or contract.get(
        "exit_offset_sessions"
    ) != 21 or contract.get("exit_offset_sessions") != bundle_contract.get(
        "exit_offset_sessions"
    ):
        _add_issue(issues, fatal, "label_horizon_offsets_invalid")
    if (
        not _exact_int(contract.get("holding_intervals"))
        or contract.get("holding_intervals") != 20
        or contract.get("holding_intervals") != bundle_contract.get("holding_intervals")
    ):
        _add_issue(issues, fatal, "label_holding_interval_count_invalid")
    if (
        contract.get("maturity_local_time") != "09:05:00+08:00"
        or contract.get("maturity_local_time") != bundle_contract.get("maturity_local_time")
    ):
        _add_issue(issues, fatal, "label_maturity_policy_invalid")

    entry_date: date | None = None
    exit_date: date | None = None
    if decision_date is None:
        _add_issue(issues, fatal, "label_cannot_map_without_decision_date")
    elif decision_date not in sessions:
        _add_issue(issues, fatal, "decision_date_not_in_session_calendar")
    else:
        index = sessions.index(decision_date)
        if index + 21 >= len(sessions):
            _add_issue(issues, fatal, "label_forward_window_not_in_calendar")
        else:
            entry_date = sessions[index + 1]
            exit_date = sessions[index + 21]

    equity_entry, _, equity_entry_receipt = _validate_endpoint(
        label.get("equity_entry"),
        required=(status == "observed"),
        expected_date=entry_date,
        expected_kind="equity_open_total_return",
        expected_basis=EQUITY_PRICE_BASIS,
        sources=sources,
        issues=issues,
        fatal=fatal,
    )
    equity_exit, _, equity_exit_receipt = _validate_endpoint(
        label.get("equity_exit"),
        required=(status == "observed"),
        expected_date=exit_date,
        expected_kind="equity_open_total_return",
        expected_basis=EQUITY_PRICE_BASIS,
        sources=sources,
        issues=issues,
        fatal=fatal,
    )
    benchmark_entry, _, benchmark_entry_receipt = _validate_endpoint(
        label.get("benchmark_entry"),
        required=(status == "observed"),
        expected_date=entry_date,
        expected_kind="benchmark_taiex_tri_open",
        expected_basis=None,
        sources=sources,
        issues=issues,
        fatal=fatal,
    )
    benchmark_exit, _, benchmark_exit_receipt = _validate_endpoint(
        label.get("benchmark_exit"),
        required=(status == "observed"),
        expected_date=exit_date,
        expected_kind="benchmark_taiex_tri_open",
        expected_basis=None,
        sources=sources,
        issues=issues,
        fatal=fatal,
    )

    maturity = _parse_timestamp(label.get("label_available_at"))
    if maturity is None:
        _add_issue(issues, fatal, "label_maturity_missing_or_timezone_naive")
    elif exit_date is None or _to_taipei(maturity) != datetime.combine(
        exit_date, LABEL_MATURITY_TIME, tzinfo=TAIPEI
    ):
        _add_issue(issues, fatal, "label_maturity_not_t21_0905")
    if decision_at is not None and maturity is not None and maturity <= decision_at:
        _add_issue(issues, fatal, "label_maturity_not_after_decision")

    computed_at = _parse_timestamp(label.get("computed_at"))
    effective_at = _parse_timestamp(label.get("effective_label_usable_at"))
    if status == "observed" and computed_at is None:
        _add_issue(issues, fatal, "observed_label_computation_time_missing")
    if status == "observed" and effective_at is None:
        _add_issue(issues, fatal, "observed_label_effective_time_missing")
    if label.get("computed_at") is not None and computed_at is None:
        _add_issue(issues, fatal, "label_computation_time_invalid")
    if label.get("effective_label_usable_at") is not None and effective_at is None:
        _add_issue(issues, fatal, "label_effective_time_invalid")
    raw_label_refs = label.get("source_refs")
    label_refs, label_receipts = _validate_reference_list(
        raw_label_refs if raw_label_refs is not None or status == "observed" else [],
        sources,
        issues,
        fatal,
        required=(status == "observed"),
    )
    required_receipts = [
        receipt
        for receipt in (
            equity_entry_receipt,
            equity_exit_receipt,
            benchmark_entry_receipt,
            benchmark_exit_receipt,
        )
        if receipt is not None
    ] + label_receipts

    action_receipts = _validate_action_coverage(
        label.get("action_coverage_evidence"),
        start_date=entry_date,
        end_date=exit_date,
        sources=sources,
        issues=issues,
        fatal=fatal,
        required=(status == "observed"),
    )
    benchmark_evidence_receipts = _validate_benchmark_authority(
        label.get("benchmark_authority_evidence"),
        sources,
        issues,
        fatal,
        required=(status == "observed"),
    )
    required_receipts.extend(action_receipts)
    required_receipts.extend(benchmark_evidence_receipts)
    if computed_at is not None and required_receipts and computed_at < max(required_receipts):
        _add_issue(issues, fatal, "label_computed_before_source_receipt")

    if status == "observed":
        if None not in (equity_entry, equity_exit, benchmark_entry, benchmark_exit):
            calculated = _label_formula_bp(
                equity_entry,  # type: ignore[arg-type]
                equity_exit,  # type: ignore[arg-type]
                benchmark_entry,  # type: ignore[arg-type]
                benchmark_exit,  # type: ignore[arg-type]
                formula_id if isinstance(formula_id, str) else "",
            )
            if calculated is None or calculated != value:
                _add_issue(issues, fatal, "label_value_mismatch_to_contract_formula")
        else:
            _add_issue(issues, fatal, "label_endpoint_values_missing_for_formula")
    if maturity is not None and effective_at is not None:
        effective_dependencies = [maturity, *required_receipts]
        if computed_at is not None:
            effective_dependencies.append(computed_at)
        if effective_at < max(effective_dependencies):
            _add_issue(issues, fatal, "label_effective_time_precedes_dependency")

    mature = bool(
        status == "observed"
        and maturity is not None
        and bundle_created_at is not None
        and maturity <= bundle_created_at
        and effective_at is not None
        and effective_at <= bundle_created_at
        and sum(fatal.values()) == initial_fatal_count
    )
    return maturity, mature


def _validate_universe(
    bundle: dict[str, Any],
    issues: Counter[str],
    fatal: Counter[str],
) -> set[str]:
    universe = bundle.get("sample_universe")
    if not isinstance(universe, dict):
        _add_issue(issues, fatal, "sample_universe_missing")
        return set()
    for field in ("universe_id", "selection_policy_id", "temporal_scope"):
        if not _nonempty_string(universe.get(field)):
            _add_issue(issues, fatal, f"universe_{field}_missing")
    raw_symbols = universe.get("symbols")
    if not isinstance(raw_symbols, list) or not raw_symbols:
        _add_issue(issues, fatal, "universe_symbols_missing")
        return set()
    symbols: set[str] = set()
    for symbol in raw_symbols:
        if not isinstance(symbol, str) or not TICKER_RE.fullmatch(symbol):
            _add_issue(issues, fatal, "universe_symbol_invalid")
            continue
        if symbol in symbols:
            _add_issue(issues, fatal, "universe_symbol_duplicated")
        symbols.add(symbol)
    return symbols


def _validate_gates(
    bundle: dict[str, Any],
    issues: Counter[str],
    fatal: Counter[str],
) -> tuple[dict[str, str], bool]:
    raw = bundle.get("qualification_evidence")
    if not isinstance(raw, dict):
        _add_issue(issues, fatal, "qualification_evidence_missing", is_fatal=False)
        return {gate: "unknown" for gate in sorted(GATE_IDS)}, False
    statuses: dict[str, str] = {}
    all_claimed_verified = True
    for gate in sorted(GATE_IDS):
        record = raw.get(gate)
        if not isinstance(record, dict):
            statuses[gate] = "unknown"
            all_claimed_verified = False
            _add_issue(issues, fatal, f"qualification_gate_{gate}_missing", is_fatal=False)
            continue
        status = record.get("status")
        if not isinstance(status, str) or status not in {"verified", "unknown", "rejected"}:
            status = "unknown"
            _add_issue(issues, fatal, f"qualification_gate_{gate}_status_invalid", is_fatal=False)
        statuses[gate] = status
        refs = record.get("evidence_refs")
        if status == "verified" and (
            not isinstance(refs, list) or not refs or not all(_nonempty_string(ref) for ref in refs)
        ):
            _add_issue(issues, fatal, f"qualification_gate_{gate}_evidence_missing", is_fatal=False)
            all_claimed_verified = False
        if status != "verified":
            all_claimed_verified = False
            _add_issue(issues, fatal, f"qualification_gate_{gate}_{status}", is_fatal=False)
    return statuses, all_claimed_verified


def _check_authorization_artifact(
    manifest: dict[str, Any],
    manifest_path: Path,
    issues: Counter[str],
    fatal: Counter[str],
) -> tuple[bool, bool]:
    """Check a separate artifact descriptor and its digest, not its authority."""
    descriptor = manifest.get("training_authorization_artifact")
    if not isinstance(descriptor, dict):
        return False, False
    evidence_refs = descriptor.get("evidence_refs")
    filename = descriptor.get("artifact_filename")
    descriptor_valid = (
        isinstance(evidence_refs, list)
        and bool(evidence_refs)
        and all(_nonempty_string(ref) for ref in evidence_refs)
        and _nonempty_string(filename)
        and _nonempty_string(descriptor.get("authorized_by"))
        and _parse_timestamp(descriptor.get("authorized_at")) is not None
        and _hash_text(descriptor.get("artifact_sha256")) is not None
    )
    if not descriptor_valid:
        _add_issue(issues, fatal, "external_authorization_descriptor_invalid", is_fatal=False)
        return False, False
    assert isinstance(filename, str)
    if (
        Path(filename).is_absolute()
        or Path(filename).name != filename
        or "/" in filename
        or "\\" in filename
    ):
        _add_issue(issues, fatal, "external_authorization_artifact_path_invalid", is_fatal=False)
        return True, False
    artifact_path = manifest_path.parent / filename
    try:
        actual_hash = _file_sha256(artifact_path)
    except OSError:
        _add_issue(issues, fatal, "external_authorization_artifact_missing", is_fatal=False)
        return True, False
    declared_hash = _hash_text(descriptor.get("artifact_sha256"))
    if declared_hash is None or actual_hash != declared_hash:
        _add_issue(issues, fatal, "external_authorization_artifact_hash_mismatch", is_fatal=False)
        return True, False
    return True, True


def _empty_report(issue: str) -> dict[str, Any]:
    return {
        "schema_version": SCHEMA_VERSION,
        "status": "rejected",
        "structural_validation_passed": False,
        "training_authorized": False,
        "external_authorization_artifact_present": False,
        "external_authorization_descriptor_present": False,
        "source_artifact_hashes_verified": False,
        "source_hashes_are_registry_claims_only": True,
        "blocker_counts": {issue: 1},
        "fatal_blocker_counts": {issue: 1},
        "warnings": [],
        "structural_sample_row_count": 0,
        "unique_sample_key_count": 0,
        "decision_date_count": 0,
        "decision_dates_with_any_mature_usable_label": 0,
        "maturity_reached_decision_dates": 0,
        "complete_observed_label_decision_dates": 0,
        "mature_decision_dates": 0,
        "required_mature_decision_dates": MIN_MATURE_DECISION_DATES,
    }


def validate_bundle(bundle_path: str | Path, manifest_path: str | Path) -> dict[str, Any]:
    """Validate v2 bundle and its detached manifest without authorizing training.

    Expected bundle shape is documented by the field checks in this module:
    ``schema_version``, ``decision_policy``, ``label_contract``,
    ``sample_universe``, ``session_calendar``, ``sources``, ``samples``, and
    ``qualification_evidence``. The manifest binds the exact bundle filename,
    schema version, bundle ID, and SHA-256. All timestamps must include offsets.
    """
    bundle_file = Path(bundle_path)
    manifest_file = Path(manifest_path)
    try:
        bundle = _read_json_object(bundle_file)
    except (
        OSError,
        UnicodeError,
        json.JSONDecodeError,
        _DuplicateJSONKey,
        RecursionError,
        ValueError,
    ):
        return _empty_report("bundle_json_invalid_or_unreadable")
    try:
        manifest = _read_json_object(manifest_file)
    except (
        OSError,
        UnicodeError,
        json.JSONDecodeError,
        _DuplicateJSONKey,
        RecursionError,
        ValueError,
    ):
        return _empty_report("manifest_json_invalid_or_unreadable")

    issues: Counter[str] = Counter()
    fatal: Counter[str] = Counter()
    if bundle.get("schema_version") != SCHEMA_VERSION:
        _add_issue(issues, fatal, "bundle_schema_version_mismatch")
    if bundle.get("row_hash_policy") != ROW_HASH_POLICY:
        _add_issue(issues, fatal, "sample_row_hash_policy_invalid")
    if manifest.get("schema_version") != SCHEMA_VERSION:
        _add_issue(issues, fatal, "manifest_schema_version_mismatch")
    if bundle.get("bundle_id") != manifest.get("bundle_id") or not _nonempty_string(
        bundle.get("bundle_id")
    ):
        _add_issue(issues, fatal, "bundle_id_manifest_mismatch")
    if manifest.get("bundle_filename") != bundle_file.name:
        _add_issue(issues, fatal, "manifest_bundle_filename_mismatch")
    declared_hash = _hash_text(manifest.get("bundle_sha256"))
    try:
        actual_hash = _file_sha256(bundle_file)
    except OSError:
        actual_hash = None
    if declared_hash is None or actual_hash is None or declared_hash != actual_hash:
        _add_issue(issues, fatal, "bundle_artifact_hash_mismatch")

    decision_policy = bundle.get("decision_policy")
    if not isinstance(decision_policy, dict):
        _add_issue(issues, fatal, "decision_policy_missing")
    else:
        if decision_policy.get("timezone") != "Asia/Taipei":
            _add_issue(issues, fatal, "decision_policy_timezone_invalid")
        if decision_policy.get("cutoff_local_time") != "17:30:00+08:00":
            _add_issue(issues, fatal, "decision_policy_cutoff_invalid")

    label_contract = bundle.get("label_contract")
    if not isinstance(label_contract, dict):
        _add_issue(issues, fatal, "bundle_label_contract_missing")
        label_contract = {}
    if label_contract.get("equity_price_basis") != EQUITY_PRICE_BASIS:
        _add_issue(issues, fatal, "bundle_equity_price_basis_invalid")
    if label_contract.get("benchmark_id") != BENCHMARK_ID:
        _add_issue(issues, fatal, "bundle_benchmark_identity_invalid")
    if (
        not isinstance(label_contract.get("formula_id"), str)
        or label_contract.get("formula_id") not in FORMULA_IDS
    ):
        _add_issue(issues, fatal, "bundle_formula_id_invalid")
    if label_contract.get("rounding_policy") != ROUNDING_POLICY:
        _add_issue(issues, fatal, "bundle_rounding_policy_invalid")
    if (
        not _exact_int(label_contract.get("entry_offset_sessions"))
        or label_contract.get("entry_offset_sessions") != 1
        or not _exact_int(label_contract.get("exit_offset_sessions"))
        or label_contract.get("exit_offset_sessions") != 21
        or not _exact_int(label_contract.get("holding_intervals"))
        or label_contract.get("holding_intervals") != 20
        or label_contract.get("maturity_local_time") != "09:05:00+08:00"
    ):
        _add_issue(issues, fatal, "bundle_label_horizon_contract_invalid")

    created_at = _parse_timestamp(bundle.get("created_at"))
    if created_at is None:
        _add_issue(issues, fatal, "bundle_created_at_missing_or_timezone_naive")

    sources, _ = _source_registry(bundle, issues, fatal)
    sessions, calendar_version = _validate_calendar(bundle, sources, issues, fatal)
    universe_symbols = _validate_universe(bundle, issues, fatal)
    gate_statuses, gate_claims_verified = _validate_gates(bundle, issues, fatal)

    samples = bundle.get("samples")
    if not isinstance(samples, list):
        _add_issue(issues, fatal, "samples_not_list")
        samples = []
    if not samples:
        _add_issue(issues, fatal, "samples_empty")

    seen_keys: set[tuple[str, date]] = set()
    decision_instants: dict[date, set[datetime]] = {}
    decision_time_missing_by_date: Counter[date] = Counter()
    sample_counts_by_date: Counter[date] = Counter()
    symbols_by_date: dict[date, set[str]] = {}
    usable_labels_by_date: dict[date, list[bool]] = {}
    maturity_reached_dates: set[date] = set()
    row_hashes_checked = 0
    feature_statuses: Counter[str] = Counter()
    label_statuses: Counter[str] = Counter()
    for sample in samples:
        if not isinstance(sample, dict):
            _add_issue(issues, fatal, "sample_record_malformed")
            continue
        if not _nonempty_string(sample.get("row_version")):
            _add_issue(issues, fatal, "sample_row_version_missing")
        row_hash = _hash_text(sample.get("row_sha256"))
        calculated_row_hash = _sample_row_sha256(sample)
        if row_hash is None or calculated_row_hash is None or row_hash != calculated_row_hash:
            _add_issue(issues, fatal, "sample_row_hash_mismatch")
        else:
            row_hashes_checked += 1

        symbol = sample.get("symbol")
        if not isinstance(symbol, str) or not TICKER_RE.fullmatch(symbol):
            _add_issue(issues, fatal, "sample_symbol_invalid")
        elif symbol not in universe_symbols:
            _add_issue(issues, fatal, "sample_symbol_outside_declared_universe")

        decision_date, decision_at = _validate_decision_time(sample, issues, fatal)
        if decision_date is not None:
            sample_counts_by_date[decision_date] += 1
            if decision_date not in sessions:
                _add_issue(issues, fatal, "sample_decision_date_not_session")
            if decision_at is not None:
                decision_instants.setdefault(decision_date, set()).add(decision_at)
            else:
                decision_time_missing_by_date[decision_date] += 1
            if isinstance(symbol, str):
                key = (symbol, decision_date)
                if key in seen_keys:
                    _add_issue(issues, fatal, "sample_key_duplicated")
                seen_keys.add(key)
                symbols_by_date.setdefault(decision_date, set()).add(symbol)

        features = sample.get("features")
        if not isinstance(features, dict):
            _add_issue(issues, fatal, "sample_features_missing")
            features = {}
        if set(features) != FEATURE_IDS:
            _add_issue(issues, fatal, "sample_feature_id_set_mismatch")
        for feature_id in FEATURE_IDS:
            if feature_id not in features:
                _add_issue(issues, fatal, "required_feature_missing")
                continue
            _validate_feature(
                feature_id,
                features[feature_id],
                decision_at,
                sources,
                issues,
                fatal,
                feature_statuses,
            )

        maturity, mature = _validate_label(
            sample.get("label"),
            bundle_contract=label_contract,
            decision_date=decision_date,
            decision_at=decision_at,
            calendar_version=calendar_version,
            sessions=sessions,
            sources=sources,
            bundle_created_at=created_at,
            issues=issues,
            fatal=fatal,
            statuses=label_statuses,
        )
        if decision_date is not None:
            label_record = sample.get("label")
            label_observed = (
                isinstance(label_record, dict)
                and label_record.get("quality_status") == "observed"
                and mature
            )
            usable_labels_by_date.setdefault(decision_date, []).append(label_observed)
            if maturity is not None and created_at is not None and maturity <= created_at:
                maturity_reached_dates.add(decision_date)

    dates_with_noncommon_decision_at = sum(
        1 for instants in decision_instants.values() if len(instants) != 1
    )
    if dates_with_noncommon_decision_at:
        _add_issue(issues, fatal, "decision_at_not_common_within_cross_section")

    complete_observed_label_dates = {
        decision_date
        for decision_date, symbols in symbols_by_date.items()
        if symbols == universe_symbols
        and sample_counts_by_date.get(decision_date, 0) == len(universe_symbols)
        and len(decision_instants.get(decision_date, set())) == 1
        and decision_time_missing_by_date.get(decision_date, 0) == 0
        and len(usable_labels_by_date.get(decision_date, [])) == len(universe_symbols)
        and all(usable_labels_by_date.get(decision_date, []))
    }
    dates_with_any_mature_usable_label = {
        decision_date
        for decision_date, label_flags in usable_labels_by_date.items()
        if any(label_flags)
    }
    dates_missing_universe_members = sum(
        1 for symbols in symbols_by_date.values() if symbols != universe_symbols
    )
    if len(complete_observed_label_dates) < MIN_MATURE_DECISION_DATES:
        _add_issue(issues, fatal, "complete_observed_label_dates_below_minimum", is_fatal=False)

    # Structural checks never constitute external authorization. A supplied
    # authorization claim is reported as unverified evidence only.
    auth_descriptor_present, auth_artifact_present = _check_authorization_artifact(
        manifest, manifest_file, issues, fatal
    )
    if auth_artifact_present:
        _add_issue(issues, fatal, "external_training_authorization_not_cryptographically_verified", is_fatal=False)
    if gate_claims_verified:
        _add_issue(issues, fatal, "qualification_gate_claims_not_independently_verified", is_fatal=False)

    structural_passed = not fatal
    minimum_mature_dates_met = len(complete_observed_label_dates) >= MIN_MATURE_DECISION_DATES
    warning_counts = issues - fatal
    report_status = (
        "rejected"
        if not structural_passed
        else "structurally_valid_candidate"
        if minimum_mature_dates_met
        else "candidate_incomplete"
    )
    return {
        "schema_version": SCHEMA_VERSION,
        "status": report_status,
        "structural_validation_passed": structural_passed,
        "training_authorized": False,
        "external_authorization_artifact_present": auth_artifact_present,
        "external_authorization_descriptor_present": auth_descriptor_present,
        "external_authorization_cryptographically_verified": False,
        "qualification_gate_claims": gate_statuses,
        "qualification_gate_claims_independently_verified": False,
        "bundle_id": bundle.get("bundle_id"),
        "bundle_sha256_matches_manifest": declared_hash is not None
        and actual_hash is not None
        and declared_hash == actual_hash,
        "source_artifact_hashes_verified": False,
        "source_hashes_are_registry_claims_only": True,
        "session_calendar_version": calendar_version,
        "structural_sample_row_count": len(samples),
        "unique_sample_key_count": len(seen_keys),
        "sample_row_hashes_checked": row_hashes_checked,
        "sample_row_hash_policy": ROW_HASH_POLICY,
        "decision_date_count": len(symbols_by_date),
        "decision_dates_with_any_mature_usable_label": len(dates_with_any_mature_usable_label),
        "maturity_reached_decision_dates": len(maturity_reached_dates),
        "complete_observed_label_decision_dates": len(complete_observed_label_dates),
        "decision_dates_missing_declared_universe_members": dates_missing_universe_members,
        "minimum_mature_dates_met": minimum_mature_dates_met,
        "declared_universe_symbol_count": len(universe_symbols),
        "mature_decision_dates": len(complete_observed_label_dates),
        "required_mature_decision_dates": MIN_MATURE_DECISION_DATES,
        "feature_quality_status_counts": dict(sorted(feature_statuses.items())),
        "label_quality_status_counts": dict(sorted(label_statuses.items())),
        "observed_label_row_count": label_statuses.get("observed", 0),
        "decision_dates_with_noncommon_decision_at": dates_with_noncommon_decision_at,
        "blocker_counts": dict(sorted(issues.items())),
        "fatal_blocker_counts": dict(sorted(fatal.items())),
        "warning_counts": dict(sorted(warning_counts.items())),
        "warnings": sorted(warning_counts),
        "contract": {
            "decision_cutoff_local": "17:30:00+08:00",
            "label_entry_offset_sessions": 1,
            "label_exit_offset_sessions": 21,
            "label_holding_intervals": 20,
            "label_maturity_local_time": "09:05:00+08:00",
            "equity_price_basis": EQUITY_PRICE_BASIS,
            "benchmark_id": BENCHMARK_ID,
            "formula_ids": sorted(FORMULA_IDS),
            "rounding_policy": ROUNDING_POLICY,
            "feature_ids": sorted(FEATURE_IDS),
        },
    }


__all__ = ["validate_bundle", "SCHEMA_VERSION"]
