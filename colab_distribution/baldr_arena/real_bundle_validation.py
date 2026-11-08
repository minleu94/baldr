"""唯讀檢查真實資料候選包；本模組不提供訓練或資料轉換功能。

輸入契約假設：bundle 根層包含 ``samples``、``feature_ids``、樣本數與
training / PIT / label flags；每筆樣本包含 ``decision_at``、``decision_date``、
feature list、label 及 source receipts。決策政策固定要求台北時間 17:00，且
bundle / manifest 必須一致宣告收盤及日 K 發布時點。Manifest 必須以
``artifact_sha256[basename]`` 綁定 bundle 的 SHA-256，另附合格宇宙清單證據宣告。

只有 ``qualified_value_bp``、``forward_excess_return_bp`` 這些正式欄位可參與
結構檢查。任何 ``candidate_*`` 欄位都只視為診斷欄位，絕不回填正式值。
"""

from __future__ import annotations

from collections import Counter, defaultdict
from datetime import date, datetime, time, timedelta
import hashlib
import json
from pathlib import Path
import re
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP, localcontext
from typing import Any
from zoneinfo import ZoneInfo


VALIDATION_SCHEMA_VERSION = "baldr.real_bundle_validation.v1"
TAIPEI = ZoneInfo("Asia/Taipei")
SHA256_RE = re.compile(r"\A(?:sha256:)?[0-9a-fA-F]{64}\Z")
TICKER_RE = re.compile(r"\A[0-9]{4,6}\Z")
QUALITY_STATUSES = {"observed", "degraded", "missing"}
MIN_DECISION_DATES = 60
MIN_QUALIFIED_SYMBOLS = 2
WF_MIN_TRAIN_DATES = 55
WF_TEST_DATES = 5
WF_EMBARGO_DATES = 1
REQUIRED_FEATURE_IDS = {
    "momentum20_adjusted_close_bp",
    "volatility20_adjusted_close_bp",
    "volume_change20_shares_bp",
}
EXCESS_FORMULA_ARITHMETIC = "arithmetic_excess_return_bp_v1"
EXCESS_FORMULA_RELATIVE = "relative_excess_return_bp_v1"
EXCESS_FORMULA_TEXT = {
    EXCESS_FORMULA_ARITHMETIC: "round_half_up((stock_gross - benchmark_gross) * 10000)",
    EXCESS_FORMULA_RELATIVE: "round_half_up(((stock_gross / benchmark_gross) - 1) * 10000)",
}
SUPPORTED_EXCESS_FORMULA_IDS = {
    EXCESS_FORMULA_ARITHMETIC,
    EXCESS_FORMULA_RELATIVE,
}
ROUNDING_POLICY = "round_half_up_to_integer_bp"
DECISION_POLICY = {
    "timezone": "Asia/Taipei",
    "market_close_at": "13:30:00+08:00",
    "daily_bar_available_at": "16:30:00+08:00",
    "cutoff_at": "17:00:00+08:00",
}


class BundleInputError(ValueError):
    """Bundle / manifest 無法安全解析或無法驗證完整性。"""


def _read_json_object(path: Path, label: str) -> dict[str, Any]:
    if not path.is_file():
        raise BundleInputError(f"{label} must be an existing regular file")
    try:
        with path.open("r", encoding="utf-8") as stream:
            value = json.load(stream, parse_float=Decimal)
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        raise BundleInputError(f"{label} is not readable UTF-8 JSON") from exc
    if not isinstance(value, dict):
        raise BundleInputError(f"{label} root must be a JSON object")
    return value


def _sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    try:
        with path.open("rb") as stream:
            for chunk in iter(lambda: stream.read(1024 * 1024), b""):
                digest.update(chunk)
    except OSError as exc:
        raise BundleInputError("bundle SHA-256 could not be calculated") from exc
    return digest.hexdigest()


def _bound_bundle_digest(manifest: dict[str, Any], bundle_path: Path) -> str:
    artifact_hashes = manifest.get("artifact_sha256")
    if not isinstance(artifact_hashes, dict):
        raise BundleInputError("manifest artifact_sha256 must be an object")
    expected = artifact_hashes.get(bundle_path.name)
    if not isinstance(expected, str) or not SHA256_RE.fullmatch(expected):
        raise BundleInputError(
            "manifest artifact_sha256 must contain a SHA-256 for the exact bundle filename"
        )
    return expected.removeprefix("sha256:").lower()


def _aware_timestamp(value: Any) -> datetime | None:
    if not isinstance(value, str) or not value.strip():
        return None
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None
    if parsed.tzinfo is None or parsed.utcoffset() is None:
        return None
    return parsed


def _exact_int(value: Any) -> bool:
    # bool is an int subclass in Python, but is not a valid bp observation.
    return type(value) is int


def _parse_date(value: Any) -> date | None:
    if not isinstance(value, str):
        return None
    try:
        return date.fromisoformat(value)
    except ValueError:
        return None


def _decimal_index_value(value: Any) -> Decimal | None:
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
        # Do not accept binary floating point as a financial index value.
        return None
    if not parsed.is_finite() or parsed <= 0:
        return None
    return parsed


def _simple_return_bp(entry_value: Decimal, exit_value: Decimal) -> tuple[Decimal, int] | None:
    try:
        with localcontext() as context:
            context.prec = 50
            raw_bp = (exit_value / entry_value - Decimal(1)) * Decimal(10_000)
            rounded_bp = int(raw_bp.quantize(Decimal("1"), rounding=ROUND_HALF_UP))
    except (InvalidOperation, ArithmeticError):
        return None
    return raw_bp, rounded_bp


def _selected_excess_bp(
    stock_entry: Decimal,
    stock_exit: Decimal,
    benchmark_entry: Decimal,
    benchmark_exit: Decimal,
    formula_id: str,
) -> int | None:
    try:
        with localcontext() as context:
            context.prec = 50
            stock_gross = stock_exit / stock_entry
            benchmark_gross = benchmark_exit / benchmark_entry
            if formula_id == EXCESS_FORMULA_ARITHMETIC:
                raw_excess_bp = (stock_gross - benchmark_gross) * Decimal(10_000)
            elif formula_id == EXCESS_FORMULA_RELATIVE:
                raw_excess_bp = (stock_gross / benchmark_gross - Decimal(1)) * Decimal(10_000)
            else:
                return None
            return int(raw_excess_bp.quantize(Decimal("1"), rounding=ROUND_HALF_UP))
    except (InvalidOperation, ArithmeticError):
        return None


def _add(blockers: Counter[str], key: str, amount: int = 1) -> None:
    blockers[key] += amount


def _validate_feature(
    feature: Any,
    decision_date: date | None,
    decision_at: datetime | None,
    source_receipt_times: dict[str, datetime],
    blockers: Counter[str],
) -> bool:
    if not isinstance(feature, dict):
        _add(blockers, "feature_record_malformed")
        return False

    status = feature.get("quality_status")
    if not isinstance(status, str) or status not in QUALITY_STATUSES:
        _add(blockers, "feature_quality_status_invalid")
        return False

    formal_value = feature.get("qualified_value_bp")
    available_at_raw = feature.get("available_at")
    available_at = _aware_timestamp(available_at_raw)
    valid = True

    if status == "observed":
        if not _exact_int(formal_value):
            _add(blockers, "observed_feature_formal_value_invalid")
            valid = False
            if feature.get("candidate_value_bp") is not None:
                _add(blockers, "candidate_feature_value_not_qualified")
        if available_at is None:
            _add(blockers, "observed_feature_available_at_missing_or_invalid")
            valid = False
        else:
            if decision_at is not None and available_at > decision_at:
                _add(blockers, "feature_available_after_decision")
                valid = False
            if decision_date is not None:
                daily_bar_release = datetime.combine(
                    decision_date, time(hour=16, minute=30), tzinfo=TAIPEI
                )
                available_taipei = available_at.astimezone(TAIPEI)
                if available_taipei.date() != decision_date or available_taipei < daily_bar_release:
                    _add(blockers, "feature_available_before_same_day_bar_release")
                    valid = False
    else:
        if formal_value is not None:
            _add(blockers, "non_observed_feature_has_formal_value")
            valid = False
        if status == "missing" and available_at_raw is not None:
            _add(blockers, "missing_feature_has_available_at")
            valid = False
        elif status == "degraded" and available_at_raw is not None:
            if available_at is None:
                _add(blockers, "degraded_feature_available_at_invalid")
                valid = False
            elif decision_at is not None and available_at > decision_at:
                _add(blockers, "feature_available_after_decision")
                valid = False
            elif decision_date is not None and (
                available_at.astimezone(TAIPEI).date() != decision_date
                or available_at.astimezone(TAIPEI).time()
                < time(hour=16, minute=30)
            ):
                _add(blockers, "feature_available_before_same_day_bar_release")
                valid = False
        reason = feature.get("reason")
        if not isinstance(reason, str) or not reason.strip():
            _add(blockers, "non_observed_feature_reason_missing")
            valid = False
        _add(blockers, f"feature_quality_{status}")
        valid = False

    if available_at is not None:
        for source_name, received_at in source_receipt_times.items():
            if available_at < received_at:
                _add(blockers, f"feature_available_before_{source_name}_source_receipt")
                valid = False

    return valid


def _validate_feature_source_receipts(
    sample: dict[str, Any],
    decision_date: date | None,
    decision_at: datetime | None,
    blockers: Counter[str],
) -> tuple[bool, dict[str, datetime]]:
    receipts = sample.get("feature_source_receipts")
    if not isinstance(receipts, dict):
        _add(blockers, "feature_source_receipts_missing")
        return False, {}
    if decision_date is None or decision_at is None:
        _add(blockers, "feature_source_receipts_cannot_be_timed")
        return False, {}

    daily_bar_release = datetime.combine(
        decision_date, time(hour=16, minute=30), tzinfo=TAIPEI
    )
    valid = True
    receipt_times: dict[str, datetime] = {}
    for source_name in ("equity", "benchmark"):
        source = receipts.get(source_name)
        if not isinstance(source, dict):
            _add(blockers, f"feature_{source_name}_receipt_missing")
            valid = False
            continue
        source_available_at = _aware_timestamp(source.get("source_available_at"))
        received_at = _aware_timestamp(source.get("response_received_at_utc"))
        if source_available_at is None or received_at is None:
            _add(blockers, f"feature_{source_name}_receipt_timestamp_missing_or_invalid")
            valid = False
            continue
        receipt_times[source_name] = received_at
        source_available_taipei = source_available_at.astimezone(TAIPEI)
        if source_available_taipei.date() != decision_date or source_available_taipei < daily_bar_release:
            _add(blockers, f"feature_{source_name}_source_available_before_bar_release")
            valid = False
        if source_available_at > decision_at or received_at > decision_at:
            _add(blockers, f"feature_{source_name}_receipt_after_decision_cutoff")
            valid = False
        if received_at < source_available_at:
            _add(blockers, f"feature_{source_name}_receipt_precedes_source_availability")
            valid = False
    return valid, receipt_times


def _receipt_evidence(sample: dict[str, Any]) -> tuple[list[datetime], bool]:
    receipts = sample.get("source_receipts")
    if not isinstance(receipts, dict):
        return [], False
    parsed: list[datetime] = []
    for source_name in ("equity", "benchmark"):
        source = receipts.get(source_name)
        if not isinstance(source, dict):
            return parsed, False
        received_at = _aware_timestamp(source.get("response_received_at_utc"))
        if received_at is None:
            return parsed, False
        parsed.append(received_at)
    return parsed, True


def _canonical_symbols_sha256(symbols: list[str]) -> str:
    payload = json.dumps(sorted(symbols), ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(payload).hexdigest()


def _estimated_walk_forward_folds(decision_date_count: int) -> int:
    first_fold_dates = WF_MIN_TRAIN_DATES + WF_TEST_DATES
    if decision_date_count < first_fold_dates:
        return 0
    fold_step = WF_TEST_DATES + WF_EMBARGO_DATES
    return 1 + (decision_date_count - first_fold_dates) // fold_step


def _trading_calendar_sha256(session_dates: list[date]) -> str:
    payload = json.dumps(
        [item.isoformat() for item in session_dates], separators=(",", ":")
    ).encode("utf-8")
    return hashlib.sha256(payload).hexdigest()


def _validate_trading_calendar(
    bundle: dict[str, Any], manifest: dict[str, Any], blockers: Counter[str]
) -> tuple[dict[date, int], bool, dict[str, Any]]:
    raw_dates = bundle.get("trading_session_dates")
    parsed_dates = [_parse_date(item) for item in raw_dates] if isinstance(raw_dates, list) else []
    valid_dates = [item for item in parsed_dates if item is not None]
    valid = isinstance(raw_dates, list) and bool(raw_dates) and len(valid_dates) == len(raw_dates)
    if not valid:
        _add(blockers, "trading_session_dates_missing_or_invalid")
    if len(set(valid_dates)) != len(valid_dates):
        _add(blockers, "trading_session_dates_duplicate")
        valid = False
    if valid_dates != sorted(valid_dates):
        _add(blockers, "trading_session_dates_not_ascending")
        valid = False

    actual_digest = _trading_calendar_sha256(valid_dates)
    bundle_digest = bundle.get("trading_calendar_sha256")
    manifest_digest = manifest.get("trading_calendar_sha256")
    for label, digest in (("bundle", bundle_digest), ("manifest", manifest_digest)):
        if (
            not isinstance(digest, str)
            or not SHA256_RE.fullmatch(digest)
            or digest.removeprefix("sha256:").lower() != actual_digest
        ):
            _add(blockers, f"{label}_trading_calendar_hash_mismatch")
            valid = False
    source_id = manifest.get("trading_calendar_source_id")
    if not isinstance(source_id, str) or not source_id.strip():
        _add(blockers, "trading_calendar_source_id_missing")
        valid = False

    index_by_date = {item: index for index, item in enumerate(valid_dates)}
    return index_by_date, valid, {
        "session_date_count": len(valid_dates),
        "bundle_and_manifest_hashes_match_sequence": valid
        and isinstance(bundle_digest, str)
        and isinstance(manifest_digest, str),
        "source_id_declared": isinstance(source_id, str) and bool(source_id.strip()),
        "official_calendar_authority_verified": False,
    }


def _validate_universe_evidence(
    bundle: dict[str, Any],
    manifest: dict[str, Any],
    blockers: Counter[str],
) -> tuple[set[str], bool, dict[str, Any]]:
    universe_raw = bundle.get("universe")
    universe_status = bundle.get("universe_status")
    if not isinstance(universe_raw, list) or not universe_raw:
        _add(blockers, "qualified_universe_list_missing")
        symbols: list[str] = []
    else:
        symbols = [item for item in universe_raw if isinstance(item, str)]
        if len(symbols) != len(universe_raw):
            _add(blockers, "qualified_universe_symbol_invalid")
        if any(not TICKER_RE.fullmatch(item) for item in symbols):
            _add(blockers, "qualified_universe_symbol_format_invalid")
        if len(set(symbols)) != len(symbols):
            _add(blockers, "qualified_universe_symbol_duplicate")
    symbol_set = set(symbols)
    if len(symbol_set) < MIN_QUALIFIED_SYMBOLS:
        _add(blockers, "qualified_universe_below_two_symbols")
        evidence_valid = False
    if universe_status != "qualified":
        _add(blockers, "bundle_universe_status_not_qualified")
        evidence_valid = False

    evidence = manifest.get("universe_evidence")
    evidence_valid = isinstance(evidence, dict)
    if not evidence_valid:
        _add(blockers, "qualified_universe_evidence_missing")
        evidence = {}
    if evidence.get("status") != "qualified":
        _add(blockers, "manifest_universe_evidence_not_qualified")
        evidence_valid = False
    if not isinstance(evidence.get("source_id"), str) or not evidence["source_id"].strip():
        _add(blockers, "universe_evidence_source_id_missing")
        evidence_valid = False
    if _parse_date(evidence.get("as_of")) is None:
        _add(blockers, "universe_evidence_as_of_missing_or_invalid")
        evidence_valid = False

    source_filename = evidence.get("source_filename")
    source_digest = evidence.get("source_sha256")
    artifact_hashes = manifest.get("artifact_sha256")
    if (
        not isinstance(source_filename, str)
        or not isinstance(source_digest, str)
        or not SHA256_RE.fullmatch(source_digest)
        or not isinstance(artifact_hashes, dict)
    ):
        _add(blockers, "universe_source_artifact_hash_missing_or_invalid")
        evidence_valid = False
    else:
        artifact_digest = artifact_hashes.get(source_filename)
        normalized_artifact_digest = (
            artifact_digest.removeprefix("sha256:").lower()
            if isinstance(artifact_digest, str)
            else None
        )
        normalized_source_digest = source_digest.removeprefix("sha256:").lower()
        if normalized_artifact_digest != normalized_source_digest:
            _add(blockers, "universe_source_artifact_hash_not_bound")
            evidence_valid = False

    declared_symbol_hash = evidence.get("qualified_symbols_sha256")
    actual_symbol_hash = _canonical_symbols_sha256(symbols)
    if (
        not isinstance(declared_symbol_hash, str)
        or not SHA256_RE.fullmatch(declared_symbol_hash)
        or declared_symbol_hash.removeprefix("sha256:").lower() != actual_symbol_hash
    ):
        _add(blockers, "qualified_universe_list_hash_mismatch")
        evidence_valid = False
    if type(evidence.get("qualified_symbol_count")) is not int or evidence.get(
        "qualified_symbol_count"
    ) != len(symbols):
        _add(blockers, "qualified_universe_symbol_count_mismatch")
        evidence_valid = False

    checks = {
        "declared_status_qualified": universe_status == "qualified" and evidence.get("status") == "qualified",
        "symbol_count": len(symbols),
        "minimum_symbol_count": MIN_QUALIFIED_SYMBOLS,
        "minimum_symbol_gate_passed": len(symbol_set) >= MIN_QUALIFIED_SYMBOLS,
        "symbol_list_hash_matches_manifest": "qualified_universe_list_hash_mismatch" not in blockers,
        "source_artifact_hash_bound_in_manifest": "universe_source_artifact_hash_not_bound" not in blockers
        and "universe_source_artifact_hash_missing_or_invalid" not in blockers,
        "source_document_bytes_loaded": False,
        "source_authority_verified": False,
    }
    return symbol_set, evidence_valid and not any(
        key.startswith("qualified_universe_")
        or key.startswith("universe_evidence_")
        or key.startswith("universe_source_")
        or key.startswith("manifest_universe_")
        for key in blockers
    ), checks


def _validate_decision_policy(
    bundle: dict[str, Any], manifest: dict[str, Any], blockers: Counter[str]
) -> bool:
    bundle_policy = bundle.get("decision_time_policy")
    manifest_policy = manifest.get("decision_time_policy")
    if not isinstance(bundle_policy, dict):
        _add(blockers, "bundle_decision_time_policy_missing")
        bundle_policy = {}
    if not isinstance(manifest_policy, dict):
        _add(blockers, "manifest_decision_time_policy_missing")
        manifest_policy = {}
    valid = True
    for key, expected in DECISION_POLICY.items():
        if bundle_policy.get(key) != expected:
            _add(blockers, f"bundle_decision_policy_{key}_missing_or_incorrect")
            valid = False
        if manifest_policy.get(key) != expected:
            _add(blockers, f"manifest_decision_policy_{key}_missing_or_incorrect")
            valid = False
        if bundle_policy.get(key) != manifest_policy.get(key):
            _add(blockers, f"decision_policy_{key}_bundle_manifest_mismatch")
            valid = False
    return valid


def _validate_label_contract(contract: Any, blockers: Counter[str]) -> tuple[dict[str, Any], bool]:
    if not isinstance(contract, dict):
        _add(blockers, "label_contract_missing")
        return {}, False
    valid = True
    expected_ints = {
        "entry_offset_sessions": 1,
        "exit_offset_sessions": 21,
        "horizon_sessions": 20,
    }
    for key, expected in expected_ints.items():
        if contract.get(key) != expected or type(contract.get(key)) is not int:
            _add(blockers, f"label_contract_{key}_missing_or_invalid")
            valid = False
    required_strings = (
        "equity_return_basis",
        "equity_source_id",
        "equity_return_formula",
        "benchmark_id",
        "benchmark_return_basis",
        "benchmark_source_id",
        "benchmark_return_formula",
        "excess_return_formula",
        "formula_id",
        "rounding_policy",
    )
    for key in required_strings:
        if not isinstance(contract.get(key), str) or not contract[key].strip():
            _add(blockers, f"label_contract_{key}_missing_or_invalid")
            valid = False
    equity_basis = contract.get("equity_return_basis")
    benchmark_basis = contract.get("benchmark_return_basis")
    if isinstance(equity_basis, str) and not all(
        token in equity_basis.lower() for token in ("total_return", "open", "adjust")
    ):
        _add(blockers, "label_contract_equity_basis_not_adjusted_total_return_open")
        valid = False
    if isinstance(benchmark_basis, str) and not all(
        token in benchmark_basis.lower() for token in ("total_return", "open")
    ):
        _add(blockers, "label_contract_benchmark_basis_not_total_return_open")
        valid = False
    if contract.get("benchmark_type") != "total_return_index":
        _add(blockers, "label_contract_benchmark_type_not_total_return_index")
        valid = False
    if contract.get("benchmark_observation_time") != "09:05:00+08:00":
        _add(blockers, "label_contract_benchmark_observation_time_invalid")
        valid = False
    if contract.get("benchmark_return_formula") != "simple_return_bp_from_index_levels_round_half_up":
        _add(blockers, "label_contract_benchmark_return_formula_invalid")
        valid = False
    if contract.get("equity_return_formula") != "simple_return_bp_from_adjusted_open_values_round_half_up":
        _add(blockers, "label_contract_equity_return_formula_invalid")
        valid = False
    if contract.get("formula_id") not in SUPPORTED_EXCESS_FORMULA_IDS:
        _add(blockers, "label_contract_formula_id_missing_or_unsupported")
        valid = False
    else:
        expected_excess_formula = EXCESS_FORMULA_TEXT[contract["formula_id"]]
        if contract.get("excess_return_formula") != expected_excess_formula:
            _add(blockers, "label_contract_excess_formula_text_mismatch")
            valid = False
    if contract.get("return_unit") != "bp":
        _add(blockers, "label_contract_return_unit_not_bp")
        valid = False
    if contract.get("rounding_policy") != ROUNDING_POLICY:
        _add(blockers, "label_contract_rounding_policy_missing_or_unsupported")
        valid = False
    if contract.get("maturity_local_time") != "09:05:00+08:00":
        _add(blockers, "label_contract_maturity_time_missing_or_invalid")
        valid = False
    if contract.get("canonical_formula_locked") is not True:
        _add(blockers, "label_contract_canonical_formula_not_locked")
        valid = False
    mismatch_count = contract.get("rounded_component_subtraction_mismatch_count")
    if type(mismatch_count) is not int:
        _add(blockers, "label_contract_rounding_mismatch_count_missing_or_invalid")
        valid = False
    elif contract.get("formula_id") == EXCESS_FORMULA_ARITHMETIC and mismatch_count != 0:
        _add(blockers, "label_contract_rounding_mismatch_count_nonzero")
        valid = False
    return contract, valid


def _validate_label(
    label: Any,
    sample: dict[str, Any],
    decision_date: date | None,
    decision_at: datetime | None,
    trading_calendar_index: dict[date, int],
    label_contract: dict[str, Any],
    label_contract_valid: bool,
    blockers: Counter[str],
    maturity_counts: Counter[str],
) -> bool:
    if not isinstance(label, dict):
        _add(blockers, "label_record_malformed")
        return False

    status = label.get("quality_status")
    if not isinstance(status, str) or status not in QUALITY_STATUSES:
        _add(blockers, "label_quality_status_invalid")
        return False

    end_date = _parse_date(label.get("label_end_date"))
    contract_maturity = (
        datetime.combine(end_date, time(hour=9, minute=5), tzinfo=TAIPEI)
        if end_date is not None
        else None
    )
    if contract_maturity is None:
        _add(blockers, "label_contract_maturity_missing_or_invalid")
    else:
        maturity_counts["contract_maturity_present"] += 1
        if decision_at is not None and contract_maturity <= decision_at:
            _add(blockers, "label_contract_maturity_not_after_decision")
        if decision_date is not None and contract_maturity.date() <= decision_date:
            _add(blockers, "label_contract_maturity_not_after_decision_date")

    entry_date = _parse_date(label.get("entry_date"))
    if entry_date is None:
        _add(blockers, "label_entry_date_missing_or_invalid")
    else:
        if decision_date is not None and entry_date <= decision_date:
            _add(blockers, "label_entry_not_after_decision_date")
        if end_date is not None and entry_date >= end_date:
            _add(blockers, "label_entry_not_before_end_date")
    decision_session_index = trading_calendar_index.get(decision_date) if decision_date else None
    entry_session_index = trading_calendar_index.get(entry_date) if entry_date else None
    exit_session_index = trading_calendar_index.get(end_date) if end_date else None
    if decision_session_index is None:
        _add(blockers, "decision_date_missing_from_trading_session_sequence")
    if entry_session_index is None or decision_session_index is None:
        _add(blockers, "label_entry_missing_from_trading_session_sequence")
    elif entry_session_index != decision_session_index + 1:
        _add(blockers, "label_entry_not_t_plus_1_session")
    if exit_session_index is None or decision_session_index is None:
        _add(blockers, "label_exit_missing_from_trading_session_sequence")
    elif exit_session_index != decision_session_index + 21:
        _add(blockers, "label_exit_not_t_plus_21_session")

    # candidate_maturity_at is checked only as a candidate contract assertion;
    # it is never used as evidence that a label was actually received.
    candidate_maturity_raw = label.get("candidate_maturity_at")
    if candidate_maturity_raw is not None:
        candidate_maturity = _aware_timestamp(candidate_maturity_raw)
        if candidate_maturity is None or (
            contract_maturity is not None
            and candidate_maturity != contract_maturity
        ):
            _add(blockers, "candidate_maturity_contract_mismatch")

    declared_receipt_raw = label.get("label_available_at")
    declared_receipt = _aware_timestamp(declared_receipt_raw)
    if declared_receipt is not None:
        maturity_counts["declared_actual_receipt_present"] += 1
    elif declared_receipt_raw is not None:
        _add(blockers, "label_actual_receipt_timestamp_invalid")

    actual_receipt_has_evidence = False
    receipt_times, receipt_evidence_complete = _receipt_evidence(sample)
    if receipt_evidence_complete:
        actual_receipt_has_evidence = True
        maturity_counts["source_receipt_evidence_complete"] += 1
        latest_source_receipt = max(receipt_times)
        if contract_maturity is not None and latest_source_receipt < contract_maturity:
            _add(blockers, "label_source_receipt_precedes_contract_maturity")
            actual_receipt_has_evidence = False
        if declared_receipt is not None and declared_receipt < latest_source_receipt:
            _add(blockers, "label_receipt_precedes_source_receipt")
            actual_receipt_has_evidence = False
    elif status == "observed":
        _add(blockers, "label_source_receipt_evidence_missing")

    if declared_receipt is not None and contract_maturity is not None:
        if declared_receipt < contract_maturity:
            _add(blockers, "label_actual_receipt_precedes_contract_maturity")
            actual_receipt_has_evidence = False

    maturity_counts[
        "actual_receipt_evidence_valid"
        if declared_receipt is not None and actual_receipt_has_evidence
        else "actual_receipt_evidence_absent_or_invalid"
    ] += 1

    formal_value = label.get("forward_excess_return_bp")
    if status == "observed":
        valid = True
        if not _exact_int(formal_value):
            _add(blockers, "observed_label_formal_value_invalid")
            valid = False
            if label.get("candidate_forward_excess_return_bp") is not None:
                _add(blockers, "candidate_label_value_not_qualified")
        if declared_receipt is None:
            _add(blockers, "observed_label_actual_receipt_missing")
            valid = False
        if not actual_receipt_has_evidence:
            _add(blockers, "observed_label_actual_receipt_unverified")
            valid = False
        if contract_maturity is None:
            valid = False
        if type(label.get("horizon_sessions")) is not int or label.get("horizon_sessions") != 20:
            _add(blockers, "label_horizon_not_20_sessions")
            valid = False
        if not label_contract_valid:
            valid = False
        if label.get("price_basis") != label_contract.get("equity_return_basis"):
            _add(blockers, "label_equity_return_basis_mismatch")
            valid = False
        if label.get("equity_source_id") != label_contract.get("equity_source_id"):
            _add(blockers, "label_equity_source_id_missing_or_mismatched")
            valid = False
        selected_formula_id = label_contract.get("formula_id")
        if label.get("formula_id") != selected_formula_id:
            _add(blockers, "label_formula_id_missing_or_mismatched")
            valid = False
        if label.get("benchmark_id") != label_contract.get("benchmark_id"):
            _add(blockers, "label_benchmark_id_mismatch")
            valid = False
        if label.get("benchmark_return_basis") != label_contract.get("benchmark_return_basis"):
            _add(blockers, "label_benchmark_return_basis_mismatch")
            valid = False
        if label.get("benchmark_type") != "total_return_index" or label.get(
            "benchmark_type"
        ) != label_contract.get("benchmark_type"):
            _add(blockers, "label_benchmark_type_not_total_return_index")
            valid = False
        if label.get("benchmark_source_id") != label_contract.get("benchmark_source_id"):
            _add(blockers, "label_benchmark_source_id_missing_or_mismatched")
            valid = False
        for field_name in ("stock_total_return_bp", "benchmark_total_return_bp"):
            if not _exact_int(label.get(field_name)):
                _add(blockers, f"label_{field_name}_missing_or_invalid")
                valid = False

        equity_endpoints = (
            ("equity_entry_observation_at", entry_date, "entry"),
            ("equity_exit_observation_at", end_date, "exit"),
        )
        equity_values: dict[str, Decimal] = {}
        for field_name, observation_date, endpoint in equity_endpoints:
            observation_at = _aware_timestamp(label.get(field_name))
            expected_observation = (
                datetime.combine(observation_date, time(9, 5), tzinfo=TAIPEI)
                if observation_date is not None
                else None
            )
            if observation_at is None or expected_observation is None:
                _add(blockers, f"label_equity_{endpoint}_observation_missing_or_invalid")
                valid = False
            elif observation_at.astimezone(TAIPEI) != expected_observation:
                _add(blockers, f"label_equity_{endpoint}_observation_not_0905")
                valid = False

            value_field = f"equity_{endpoint}_adjusted_open_value"
            equity_value = _decimal_index_value(label.get(value_field))
            if equity_value is None:
                _add(blockers, f"label_{value_field}_missing_or_invalid")
                valid = False
            else:
                equity_values[endpoint] = equity_value

            receipt_field = f"equity_{endpoint}_receipt_at"
            actual_equity_receipt = _aware_timestamp(label.get(receipt_field))
            if actual_equity_receipt is None:
                _add(blockers, f"label_{receipt_field}_missing_or_invalid")
                valid = False
            elif expected_observation is not None and actual_equity_receipt < expected_observation:
                _add(blockers, f"label_{receipt_field}_precedes_observation")
                valid = False
            if (
                declared_receipt is not None
                and actual_equity_receipt is not None
                and actual_equity_receipt > declared_receipt
            ):
                _add(blockers, f"label_{receipt_field}_after_label_receipt")
                valid = False

        benchmark_dates = (
            ("benchmark_entry_observation_at", entry_date, "entry"),
            ("benchmark_exit_observation_at", end_date, "exit"),
        )
        benchmark_blockers_before = sum(blockers.values())
        for field_name, observation_date, endpoint in benchmark_dates:
            observation_at = _aware_timestamp(label.get(field_name))
            expected_observation = (
                datetime.combine(observation_date, time(9, 5), tzinfo=TAIPEI)
                if observation_date is not None
                else None
            )
            if observation_at is None or expected_observation is None:
                _add(blockers, f"label_benchmark_{endpoint}_observation_missing_or_invalid")
                valid = False
            elif observation_at.astimezone(TAIPEI) != expected_observation:
                _add(blockers, f"label_benchmark_{endpoint}_observation_not_0905")
                valid = False
            value_field = f"benchmark_{endpoint}_value"
            if _decimal_index_value(label.get(value_field)) is None:
                _add(blockers, f"label_{value_field}_missing_or_invalid")
                valid = False

            receipt_field = f"benchmark_{endpoint}_receipt_at"
            actual_benchmark_receipt = _aware_timestamp(label.get(receipt_field))
            if actual_benchmark_receipt is None:
                _add(blockers, f"label_{receipt_field}_missing_or_invalid")
                valid = False
            elif expected_observation is not None and actual_benchmark_receipt < expected_observation:
                _add(blockers, f"label_{receipt_field}_precedes_observation")
                valid = False
            if (
                declared_receipt is not None
                and actual_benchmark_receipt is not None
                and actual_benchmark_receipt > declared_receipt
            ):
                _add(blockers, f"label_{receipt_field}_after_label_receipt")
                valid = False

        entry_index = _decimal_index_value(label.get("benchmark_entry_value"))
        exit_index = _decimal_index_value(label.get("benchmark_exit_value"))
        benchmark_return = label.get("benchmark_total_return_bp")
        if entry_index is not None and exit_index is not None and _exact_int(benchmark_return):
            calculated_benchmark = _simple_return_bp(entry_index, exit_index)
            if calculated_benchmark is None:
                _add(blockers, "benchmark_index_return_calculation_invalid")
                valid = False
            elif calculated_benchmark[1] != benchmark_return:
                _add(blockers, "benchmark_total_return_bp_mismatch_to_open_values")
                valid = False
        else:
            valid = False

        equity_entry = equity_values.get("entry")
        equity_exit = equity_values.get("exit")
        stock_return = label.get("stock_total_return_bp")
        if equity_entry is not None and equity_exit is not None and _exact_int(stock_return):
            calculated_stock = _simple_return_bp(equity_entry, equity_exit)
            if calculated_stock is None:
                _add(blockers, "equity_adjusted_open_return_calculation_invalid")
                valid = False
            elif calculated_stock[1] != stock_return:
                _add(blockers, "stock_total_return_bp_mismatch_to_adjusted_open_values")
                valid = False
        else:
            calculated_stock = None
            valid = False

        if (
            equity_entry is not None
            and equity_exit is not None
            and entry_index is not None
            and exit_index is not None
        ):
            calculated_excess = _selected_excess_bp(
                equity_entry,
                equity_exit,
                entry_index,
                exit_index,
                selected_formula_id if isinstance(selected_formula_id, str) else "",
            )
            if calculated_excess is None:
                _add(blockers, "selected_excess_formula_cannot_be_evaluated")
                valid = False
            elif not _exact_int(formal_value) or calculated_excess != formal_value:
                _add(blockers, "label_forward_excess_return_bp_mismatch_to_selected_formula")
                valid = False
        else:
            _add(blockers, "equity_or_benchmark_open_values_missing_for_excess_formula")
            valid = False
        if sum(blockers.values()) == benchmark_blockers_before:
            maturity_counts["benchmark_0905_open_pairs_valid"] += 1
        else:
            maturity_counts["benchmark_0905_open_pairs_invalid"] += 1
        return valid

    if formal_value is not None:
        _add(blockers, "non_observed_label_has_formal_value")
    reason = label.get("reason")
    if not isinstance(reason, str) or not reason.strip():
        _add(blockers, "non_observed_label_reason_missing")
    _add(blockers, f"label_quality_{status}")
    return False


def validate_real_bundle(bundle_path: str | Path, manifest_path: str | Path) -> dict[str, Any]:
    """驗證明確指定的 bundle 與 companion manifest，不寫檔、不訓練、不連線。

    ``label_end_date`` 只用來計算契約成熟時刻（台北時間 09:05）。
    ``label_available_at`` 則是輸入宣告的實際可用／收件時刻，必須另有
    equity 與 benchmark 的 response receipt 作佐證；本函式絕不以契約時刻填補它。
    """
    bundle_path = Path(bundle_path)
    manifest_path = Path(manifest_path)
    if bundle_path.resolve() == manifest_path.resolve():
        raise BundleInputError("bundle and manifest must be different files")

    bundle = _read_json_object(bundle_path, "bundle")
    manifest = _read_json_object(manifest_path, "manifest")
    expected_hash = _bound_bundle_digest(manifest, bundle_path)
    actual_hash = _sha256_file(bundle_path)
    if actual_hash != expected_hash:
        raise BundleInputError("bundle SHA-256 does not match its manifest")

    samples = bundle.get("samples")
    if not isinstance(samples, list):
        raise BundleInputError("bundle samples must be a JSON array")

    blockers: Counter[str] = Counter()
    maturity_counts: Counter[str] = Counter()
    policy_valid = _validate_decision_policy(bundle, manifest, blockers)
    trading_calendar_index, trading_calendar_valid, trading_calendar_checks = _validate_trading_calendar(
        bundle, manifest, blockers
    )
    qualified_symbols, universe_valid, universe_checks = _validate_universe_evidence(
        bundle, manifest, blockers
    )
    label_contract, label_contract_valid = _validate_label_contract(
        bundle.get("target_contract"), blockers
    )
    flags: dict[str, bool | None] = {}
    for name in ("training_eligible", "pit_eligible", "label_eligible", "is_synthetic"):
        value = bundle.get(name)
        flags[name] = value if type(value) is bool else None
        if type(value) is not bool:
            _add(blockers, f"bundle_{name}_flag_missing_or_invalid")
        elif name != "is_synthetic" and not value:
            _add(blockers, f"bundle_{name}_flag_false")
        elif name == "is_synthetic" and value:
            _add(blockers, "synthetic_bundle_rejected")

    research_only = bundle.get("research_only")
    if type(research_only) is not bool:
        _add(blockers, "bundle_research_only_flag_missing_or_invalid")
    elif not research_only:
        _add(blockers, "bundle_research_only_flag_false")

    declared_sample_count = bundle.get("candidate_sample_count")
    if not _exact_int(declared_sample_count) or declared_sample_count != len(samples):
        _add(blockers, "bundle_candidate_sample_count_mismatch")
    declared_qualified_count = bundle.get("qualified_sample_count")
    if not _exact_int(declared_qualified_count) or declared_qualified_count < 0:
        _add(blockers, "bundle_qualified_sample_count_invalid")
        declared_qualified_count = None

    for manifest_field, bundle_field in (
        ("candidate_sample_count", "candidate_sample_count"),
        ("qualified_sample_count", "qualified_sample_count"),
    ):
        if manifest.get(manifest_field) != bundle.get(bundle_field):
            _add(blockers, f"manifest_{manifest_field}_mismatch")
    for flag_name in ("training_eligible",):
        if manifest.get(flag_name) != bundle.get(flag_name):
            _add(blockers, f"manifest_{flag_name}_mismatch")

    expected_feature_ids_raw = bundle.get("feature_ids")
    feature_id_list_valid = isinstance(expected_feature_ids_raw, list) and all(
        isinstance(item, str) and item for item in expected_feature_ids_raw
    )
    declared_feature_ids = set(expected_feature_ids_raw) if feature_id_list_valid else set()
    expected_feature_ids = REQUIRED_FEATURE_IDS
    if (
        not feature_id_list_valid
        or declared_feature_ids != REQUIRED_FEATURE_IDS
        or len(declared_feature_ids) != len(expected_feature_ids_raw)
    ):
        _add(blockers, "bundle_feature_ids_do_not_match_phase_a_contract")

    decision_instants_by_date: dict[date, set[datetime]] = defaultdict(set)
    row_blocker_count = 0
    structural_qualified_count = 0
    candidate_diagnostic_value_count = 0
    decision_dates_checked: set[date] = set()
    feature_source_receipt_rows = 0
    symbols_by_decision_date: dict[date, set[str]] = defaultdict(set)
    sample_ids_seen: set[str] = set()

    for sample in samples:
        row_blockers_before = sum(blockers.values())
        if not isinstance(sample, dict):
            _add(blockers, "sample_record_malformed")
            row_blocker_count += 1
            continue

        decision_at = _aware_timestamp(sample.get("decision_at"))
        decision_date = _parse_date(sample.get("decision_date"))
        if decision_at is None:
            _add(blockers, "decision_at_missing_or_timezone_invalid")
        else:
            if decision_at.utcoffset() != timedelta(hours=8) or (
                decision_at.hour,
                decision_at.minute,
                decision_at.second,
                decision_at.microsecond,
            ) != (17, 0, 0, 0):
                _add(blockers, "decision_at_not_declared_1700_cutoff")
            if decision_date is not None:
                decision_instants_by_date[decision_date].add(decision_at.astimezone(TAIPEI))
                expected_cutoff = datetime.combine(
                    decision_date, time(hour=17), tzinfo=TAIPEI
                )
                if decision_at.astimezone(TAIPEI) != expected_cutoff:
                    _add(blockers, "decision_at_does_not_match_declared_cutoff")
        if decision_date is None:
            _add(blockers, "decision_date_missing_or_invalid")
        else:
            decision_dates_checked.add(decision_date)
            if decision_at is not None and decision_at.astimezone(TAIPEI).date() != decision_date:
                _add(blockers, "decision_at_date_mismatch")
        if sample.get("decision_time_status") != "qualified":
            _add(blockers, "decision_time_status_not_qualified")
        sample_id = sample.get("sample_id")
        if not isinstance(sample_id, str) or not sample_id.strip() or sample_id in sample_ids_seen:
            _add(blockers, "sample_id_missing_or_duplicate")
        elif isinstance(sample_id, str):
            sample_ids_seen.add(sample_id)
        symbol = sample.get("symbol")
        if not isinstance(symbol, str) or not TICKER_RE.fullmatch(symbol):
            _add(blockers, "sample_symbol_code_invalid")
        elif symbol not in qualified_symbols:
            _add(blockers, "sample_symbol_missing_from_qualified_universe")
        elif decision_date is not None:
            if symbol in symbols_by_decision_date[decision_date]:
                _add(blockers, "duplicate_symbol_decision_date_sample")
            symbols_by_decision_date[decision_date].add(symbol)
        if sample.get("universe_status") != "qualified":
            _add(blockers, "sample_universe_status_not_qualified")
        feature_receipts_valid, feature_source_receipt_times = _validate_feature_source_receipts(
            sample, decision_date, decision_at, blockers
        )
        if feature_receipts_valid:
            feature_source_receipt_rows += 1

        feature_records = sample.get("features")
        feature_valid = True
        if not isinstance(feature_records, list):
            _add(blockers, "sample_features_malformed")
            feature_valid = False
            feature_records = []
        actual_ids = [
            feature.get("feature_id")
            for feature in feature_records
            if isinstance(feature, dict) and isinstance(feature.get("feature_id"), str)
        ]
        if len(actual_ids) != len(feature_records) or len(set(actual_ids)) != len(actual_ids):
            _add(blockers, "sample_feature_ids_invalid_or_duplicate")
            feature_valid = False
        if expected_feature_ids and set(actual_ids) != expected_feature_ids:
            _add(blockers, "sample_feature_set_mismatch")
            feature_valid = False
        for feature in feature_records:
            if isinstance(feature, dict):
                candidate_diagnostic_value_count += sum(
                    1
                    for key, value in feature.items()
                    if key.startswith("candidate_") and value is not None
                )
            if not _validate_feature(
                feature, decision_date, decision_at, feature_source_receipt_times, blockers
            ):
                feature_valid = False

        label = sample.get("label")
        if isinstance(label, dict):
            candidate_diagnostic_value_count += sum(
                1
                for key, value in label.items()
                if key.startswith("candidate_") and value is not None
            )
        label_valid = _validate_label(
            label,
            sample,
            decision_date,
            decision_at,
            trading_calendar_index,
            label_contract,
            label_contract_valid,
            blockers,
            maturity_counts,
        )

        if sum(blockers.values()) > row_blockers_before:
            row_blocker_count += 1
        elif feature_valid and label_valid:
            structural_qualified_count += 1

    mismatched_dates = 0
    for instants in decision_instants_by_date.values():
        if len(instants) > 1:
            mismatched_dates += 1
            _add(blockers, "decision_at_not_common_within_date")

    incomplete_universe_dates = 0
    for decision_day in decision_dates_checked:
        if symbols_by_decision_date.get(decision_day, set()) != qualified_symbols:
            incomplete_universe_dates += 1
            _add(blockers, "decision_date_qualified_universe_coverage_incomplete")
    universe_checks["decision_dates_with_complete_qualified_universe"] = (
        len(decision_dates_checked) - incomplete_universe_dates
    )
    universe_checks["decision_dates_with_incomplete_qualified_universe"] = incomplete_universe_dates

    if len(decision_dates_checked) < MIN_DECISION_DATES:
        _add(blockers, "minimum_60_distinct_decision_dates_not_met")

    if declared_qualified_count is not None and declared_qualified_count != structural_qualified_count:
        _add(blockers, "bundle_qualified_sample_count_mismatch")

    global_gates_open = all(
        flags.get(name) is True for name in ("training_eligible", "pit_eligible", "label_eligible")
    ) and (
        flags.get("is_synthetic") is False
        and research_only is True
        and policy_valid
        and universe_valid
        and label_contract_valid
        and trading_calendar_valid
        and len(decision_dates_checked) >= MIN_DECISION_DATES
        and not blockers
    )
    validated_qualified_count = structural_qualified_count if global_gates_open else 0
    if validated_qualified_count == 0:
        _add(blockers, "qualified_sample_count_zero")

    validation_status = "VALIDATE_ONLY_PASS" if not blockers else "REJECTED_NOT_FOR_TRAINING"
    return {
        "schema_version": VALIDATION_SCHEMA_VERSION,
        "validation_only": True,
        "inputs_read_only": True,
        "candidate_fields_never_promoted": True,
        "training_authorized": False,
        "validation_status": validation_status,
        "bundle": {
            "filename": bundle_path.name,
            "sha256": actual_hash,
            "manifest_filename": manifest_path.name,
        },
        "input_flags": {
            **flags,
            "research_only": research_only if type(research_only) is bool else None,
        },
        "sample_counts": {
            "actual": len(samples),
            "declared_candidate": declared_sample_count if _exact_int(declared_sample_count) else None,
            "declared_qualified": declared_qualified_count,
            "structurally_qualified": structural_qualified_count,
            "validated_qualified": validated_qualified_count,
            "row_blocked": row_blocker_count,
        },
        "decision_time_checks": {
            "distinct_decision_dates": len(decision_dates_checked),
            "minimum_required_dates": MIN_DECISION_DATES,
            "minimum_date_gate_passed": len(decision_dates_checked) >= MIN_DECISION_DATES,
            "dates_with_non_common_decision_at": mismatched_dates,
            "contract": "17:00:00 at UTC+08:00; common within each decision_date",
            "source_policy_declared_consistently": policy_valid,
            "market_close_and_daily_bar_release_policy": dict(DECISION_POLICY),
            "feature_source_receipt_rows_checked": feature_source_receipt_rows,
            "official_trading_calendar_membership_verified": False,
        },
        "walk_forward_capacity_estimate": {
            "min_train_dates": WF_MIN_TRAIN_DATES,
            "test_dates": WF_TEST_DATES,
            "embargo_dates": WF_EMBARGO_DATES,
            "estimated_folds": _estimated_walk_forward_folds(len(decision_dates_checked)),
            "notes": "60 decision dates provide one fold; this estimate does not establish model validity.",
        },
        "trading_calendar_checks": trading_calendar_checks,
        "universe_checks": universe_checks,
        "feature_contract_checks": {
            "required_feature_ids": sorted(REQUIRED_FEATURE_IDS),
            "declared_feature_ids_match": declared_feature_ids == REQUIRED_FEATURE_IDS,
            "formal_values_must_be_integer_bp": True,
            "observed_features_must_be_available_by_cutoff": True,
            "unknown_or_missing_feature_ids_rejected": True,
        },
        "label_contract_checks": {
            "contract_fields_valid": label_contract_valid,
            "selected_formula_id": label_contract.get("formula_id"),
            "formula_locked": label_contract.get("canonical_formula_locked") is True,
            "supported_formula_ids": sorted(SUPPORTED_EXCESS_FORMULA_IDS),
            "rounding_policy": label_contract.get("rounding_policy"),
            "rounded_component_subtraction_mismatch_count": label_contract.get(
                "rounded_component_subtraction_mismatch_count"
            ),
            "required_entry_offset_sessions": 1,
            "required_exit_offset_sessions": 21,
            "required_horizon_sessions": 20,
            "requires_adjusted_equity_total_return_open": True,
            "requires_benchmark_total_return_open": True,
            "requires_benchmark_type_total_return_index": True,
            "requires_benchmark_source_id": True,
            "requires_t_plus_1_and_t_plus_21_0905_observation_value_receipt": True,
            "source_methodology_or_authority_verified": False,
        },
        "label_maturity_checks": {
            "contract_time": "label_end_date at 09:05:00 Asia/Taipei",
            "contract_maturity_present": maturity_counts["contract_maturity_present"],
            "declared_actual_receipt_present": maturity_counts["declared_actual_receipt_present"],
            "source_receipt_evidence_complete": maturity_counts["source_receipt_evidence_complete"],
            "actual_receipt_evidence_valid": maturity_counts["actual_receipt_evidence_valid"],
            "actual_receipt_evidence_absent_or_invalid": maturity_counts[
                "actual_receipt_evidence_absent_or_invalid"
            ],
            "source_receipt_authenticity_verified": False,
            "benchmark_0905_open_pairs_valid": maturity_counts[
                "benchmark_0905_open_pairs_valid"
            ],
            "benchmark_0905_open_pairs_invalid": maturity_counts[
                "benchmark_0905_open_pairs_invalid"
            ],
            "receipt_is_never_derived_from_contract_time": True,
        },
        "candidate_diagnostics": {
            "non_null_candidate_fields_ignored": candidate_diagnostic_value_count,
        },
        "validation_limits": [
            "This report checks declared structure, timestamps, hashes, and field consistency only; it does not prove source authenticity or official-source authority.",
            "The declared universe source document bytes are not loaded; only manifest hash bindings and the embedded list hash are compared.",
            "Distinct decision dates are counted, but membership in an official trading calendar is not verified.",
            "Walk-forward fold count is a capacity estimate and does not establish model validity.",
        ],
        "blocker_counts": dict(sorted(blockers.items())),
    }
