"""Fail-closed Paper queue receipt and disposition validation."""

from __future__ import annotations

from collections.abc import Mapping
from contextlib import closing, nullcontext
from dataclasses import dataclass
from datetime import datetime, time
import json
from pathlib import Path
import re
import sqlite3
from typing import Any, TYPE_CHECKING

if TYPE_CHECKING:
    from data_module.paper_daily_execution_producer import (
        _InvalidPendingQueueReceiptIssue, _LedgerReadbackSession,
        _QueueReceipt, _RecoverableQueueReceiptIssue,
    )


@dataclass(frozen=True)
class QueueValidationPorts:
    CaptureValidationError: Any
    MAX_METADATA_BYTES: Any
    PAPER_EXECUTION_APPENDED_BINDING_BLOCKED_DISPOSITION_STATUS: Any
    PAPER_EXECUTION_LEGACY_PENDING_QUEUE_STATES: Any
    PAPER_EXECUTION_PENDING_QUEUE_STATES: Any
    PAPER_EXECUTION_RECEIPT_SCHEMA_VERSION: Any
    PAPER_EXECUTION_TERMINAL_QUEUE_STATES: Any
    PAPER_PORTFOLIO_ID: Any
    PaperExecutionProducerError: Any
    TAIPEI: Any
    _InvalidPendingQueueReceiptIssue: Any
    _LedgerReadbackSession: Any
    _QUEUE_RECEIPT_SCAN_BATCH_SIZE: Any
    _QueueReceipt: Any
    _RecoverableQueueReceiptIssue: Any
    _UNPROVEN_TWSE_CALENDAR_BLOCKER: Any
    _aware_datetime: Any
    _collect_processed_ledger_fill_ids: Any
    _has_retryable_source_blocker: Any
    _has_retryable_waiting_blocker: Any
    _invalid_pending_receipt_issue: Any
    _is_nonretryable_policy_rejection: Any
    _is_sha256: Any
    _ledger_readback_matches: Any
    _load_recommendation: Any
    _locate_pinned_relocated_recommendation_source: Any
    _missing_open_expired: Any
    _missing_open_source: Any
    _payload_hash: Any
    _read_regular_single_link_file: Any
    _recoverable_calendar_receipt_issue: Any
    _sha256_bytes: Any
    _strict_date: Any
    _validate_appended_binding_blocked_disposition: Any
    _validate_missed_session_disposition: Any
    _validate_optional_candidate_hashes: Any
    _validate_queue_receipt: Any
    _validate_required_candidate_hashes: Any


def _load_queue_receipts_with_historical_issues_impl(receipt_root: Path | None, *, ports: QueueValidationPorts) -> tuple[tuple[_QueueReceipt, ...], tuple[str, ...], tuple[_RecoverableQueueReceiptIssue, ...], tuple[_InvalidPendingQueueReceiptIssue, ...]]:
    """讀取完整 receipt，並只把可重驗狀態接回 queue。

    ``pending_execution``（以及舊版未完成 append 的
    ``candidate_only_pending_append``）不是 terminal state，但仍是重要的
    queue state：它把 execution session 綁回第一次選中的 recommendation，
    讓 crash／來源晚到的重試不會改用另一份 frozen source。
    """
    PAPER_EXECUTION_APPENDED_BINDING_BLOCKED_DISPOSITION_STATUS = ports.PAPER_EXECUTION_APPENDED_BINDING_BLOCKED_DISPOSITION_STATUS
    PAPER_EXECUTION_LEGACY_PENDING_QUEUE_STATES = ports.PAPER_EXECUTION_LEGACY_PENDING_QUEUE_STATES
    PAPER_EXECUTION_PENDING_QUEUE_STATES = ports.PAPER_EXECUTION_PENDING_QUEUE_STATES
    PAPER_EXECUTION_TERMINAL_QUEUE_STATES = ports.PAPER_EXECUTION_TERMINAL_QUEUE_STATES
    PAPER_PORTFOLIO_ID = ports.PAPER_PORTFOLIO_ID
    PaperExecutionProducerError = ports.PaperExecutionProducerError
    _LedgerReadbackSession = ports._LedgerReadbackSession
    _QUEUE_RECEIPT_SCAN_BATCH_SIZE = ports._QUEUE_RECEIPT_SCAN_BATCH_SIZE
    _queue_receipt_type = ports._QueueReceipt
    _aware_datetime = ports._aware_datetime
    _collect_processed_ledger_fill_ids = ports._collect_processed_ledger_fill_ids
    _invalid_pending_receipt_issue = ports._invalid_pending_receipt_issue
    _is_nonretryable_policy_rejection = ports._is_nonretryable_policy_rejection
    _recoverable_calendar_receipt_issue = ports._recoverable_calendar_receipt_issue
    _strict_date = ports._strict_date
    _validate_queue_receipt = ports._validate_queue_receipt


    if receipt_root is None:
        return (), (), (), ()
    resolved_root = receipt_root.expanduser().resolve()
    if not resolved_root.is_dir():
        return (), (), (), ()
    valid: list[_QueueReceipt] = []
    issues: list[str] = []
    recoverable_issues: list[_RecoverableQueueReceiptIssue] = []
    invalid_pending_issues: list[_InvalidPendingQueueReceiptIssue] = []
    resolved_binding_blocked_prior_names: set[str] = set()
    receipt_paths = sorted(resolved_root.glob("*.json"))
    known_states = (
        PAPER_EXECUTION_TERMINAL_QUEUE_STATES
        | PAPER_EXECUTION_PENDING_QUEUE_STATES
        | PAPER_EXECUTION_LEGACY_PENDING_QUEUE_STATES
    )
    ledger_session = _LedgerReadbackSession()
    try:
        for batch_start in range(0, len(receipt_paths), _QUEUE_RECEIPT_SCAN_BATCH_SIZE):
            batch_paths = receipt_paths[batch_start : batch_start + _QUEUE_RECEIPT_SCAN_BATCH_SIZE]
            parsed_batch: list[tuple[Path, Mapping[Any, Any]]] = []
            for path in batch_paths:
                try:
                    raw_value = json.loads(path.read_text(encoding="utf-8"))
                except (OSError, UnicodeError, json.JSONDecodeError) as error:
                    diagnostic = f"{path.name}:{type(error).__name__}:{str(error)[:160]}"
                    issues.append(diagnostic)
                    if path.name.startswith("paper_execution_"):
                        invalid_pending_issues.append(
                            _invalid_pending_receipt_issue(path, None, diagnostic)
                        )
                    continue
                if not isinstance(raw_value, Mapping):
                    diagnostic = f"{path.name}:receipt must be a JSON object"
                    issues.append(diagnostic)
                    if path.name.startswith("paper_execution_"):
                        invalid_pending_issues.append(
                            _invalid_pending_receipt_issue(path, None, diagnostic)
                        )
                    continue
                if raw_value.get("queue_state") not in known_states:
                    continue
                parsed_batch.append((path, raw_value))

            for ledger_path, fill_ids in _collect_processed_ledger_fill_ids(parsed_batch).items():
                ledger_session.prefetch_fill_ids(ledger_path, fill_ids)

            for path, raw_value in parsed_batch:
                state = raw_value.get("queue_state")
                validation_error = _validate_queue_receipt(
                    path,
                    raw_value,
                    ledger_session=ledger_session,
                )
                if validation_error is not None:
                    diagnostic = f"{path.name}:{validation_error}"
                    issues.append(diagnostic)
                    recoverable_issue = _recoverable_calendar_receipt_issue(
                        path,
                        raw_value,
                        validation_error=validation_error,
                        diagnostic=diagnostic,
                    )
                    if recoverable_issue is not None:
                        recoverable_issues.append(recoverable_issue)
                    elif state in (
                        PAPER_EXECUTION_PENDING_QUEUE_STATES
                        | PAPER_EXECUTION_LEGACY_PENDING_QUEUE_STATES
                    ):
                        invalid_pending_issues.append(
                            _invalid_pending_receipt_issue(path, raw_value, diagnostic)
                        )
                    continue
                source_hash = raw_value.get("source_file_hash")
                source_result_id = raw_value.get("source_result_id")
                portfolio_value = raw_value.get("portfolio_id", PAPER_PORTFOLIO_ID)
                recorded_value = raw_value.get("recorded_at")
                execution_value = raw_value.get("execution_date")
                execution_date = (
                    None
                    if execution_value is None
                    else _strict_date(execution_value, f"{path.name}.execution_date")
                )
                if not isinstance(source_hash, str) or not isinstance(source_result_id, str):
                    if source_hash is None and source_result_id is None:
                        # 上方已驗證 source-less queue diagnostic 的 receipt/candidate；
                        # 它不是待執行來源，不能永久自我衍生新的 queue blocker。
                        continue
                    # _validate_queue_receipt has already rejected this path.  Keep the
                    # guard for type narrowing and future schema additions.
                    issues.append(f"{path.name}:receipt source identity is invalid")
                    continue
                try:
                    recorded_at = _aware_datetime(recorded_value, f"{path.name}.recorded_at")
                except PaperExecutionProducerError as error:
                    issues.append(f"{path.name}:receipt recorded_at is invalid:{error}")
                    continue
                result_value = raw_value.get("result")
                recommendation_value = (
                    result_value.get("recommendation")
                    if isinstance(result_value, Mapping)
                    else None
                )
                source_path = (
                    recommendation_value.get("path")
                    if isinstance(recommendation_value, Mapping)
                    else None
                )
                if not isinstance(source_path, str) or not source_path.strip():
                    diagnostic = f"{path.name}:receipt recommendation path is invalid"
                    issues.append(diagnostic)
                    if state in (
                        PAPER_EXECUTION_PENDING_QUEUE_STATES
                        | PAPER_EXECUTION_LEGACY_PENDING_QUEUE_STATES
                    ):
                        invalid_pending_issues.append(
                            _invalid_pending_receipt_issue(path, raw_value, diagnostic)
                        )
                    continue
                if (
                    state == "processed"
                    and isinstance(result_value, Mapping)
                    and result_value.get("status")
                    == PAPER_EXECUTION_APPENDED_BINDING_BLOCKED_DISPOSITION_STATUS
                ):
                    prior_ref = result_value.get("prior_receipt")
                    if isinstance(prior_ref, Mapping) and isinstance(prior_ref.get("name"), str):
                        resolved_binding_blocked_prior_names.add(str(prior_ref["name"]))
                valid.append(
                    _queue_receipt_type(
                        path=path,
                        state=(
                            "rejected"
                            if _is_nonretryable_policy_rejection(raw_value)
                            else "pending_execution"
                            if state in PAPER_EXECUTION_LEGACY_PENDING_QUEUE_STATES
                            else str(state)
                        ),
                        source_file_hash=source_hash,
                        source_result_id=source_result_id,
                        portfolio_id=str(portfolio_value),
                        execution_date=execution_date,
                        recorded_at=recorded_at,
                        receipt_content_hash=str(raw_value.get("content_sha256")),
                        source_path=source_path,
                        closes_missing_open_session=(
                            state == "rejected"
                            and isinstance(result_value, Mapping)
                            and result_value.get("status") == "missed_session_no_fill"
                            and result_value.get("source_policy") in {
                                "missing_open_price", "missing_open_price_before_eod_gate",
                            }
                        ),
                    )
                )
    finally:
        ledger_session.close()
    if resolved_binding_blocked_prior_names:
        resolved_diagnostics = {
            f"{name}:pending_blocked_reason_not_retryable"
            for name in resolved_binding_blocked_prior_names
        }
        issues = [item for item in issues if item not in resolved_diagnostics]
        invalid_pending_issues = [
            item
            for item in invalid_pending_issues
            if item.diagnostic not in resolved_diagnostics
        ]
    return tuple(valid), tuple(issues), tuple(recoverable_issues), tuple(
        invalid_pending_issues
    )


def _invalid_pending_receipt_issue_impl(path: Path, value: Mapping[object, object] | None, diagnostic: str, *, ports: QueueValidationPorts) -> _InvalidPendingQueueReceiptIssue:
    """僅在 receipt 自身雜湊與時鐘有效時採信其待處理觀測時間。"""
    PaperExecutionProducerError = ports.PaperExecutionProducerError
    _InvalidPendingQueueReceiptIssue = ports._InvalidPendingQueueReceiptIssue
    _aware_datetime = ports._aware_datetime
    _is_sha256 = ports._is_sha256
    _payload_hash = ports._payload_hash


    if value is None:
        return _InvalidPendingQueueReceiptIssue(
            diagnostic=diagnostic,
            recorded_at=None,
            receipt_hash_verified=False,
        )
    declared_hash = value.get("content_sha256")
    if not _is_sha256(declared_hash):
        return _InvalidPendingQueueReceiptIssue(
            diagnostic=diagnostic,
            recorded_at=None,
            receipt_hash_verified=False,
        )
    body = dict(value)
    body.pop("content_sha256", None)
    if _payload_hash(body) != declared_hash:
        return _InvalidPendingQueueReceiptIssue(
            diagnostic=diagnostic,
            recorded_at=None,
            receipt_hash_verified=False,
        )
    try:
        recorded_at = _aware_datetime(value.get("recorded_at"), f"{path.name}.recorded_at")
    except PaperExecutionProducerError:
        recorded_at = None
    return _InvalidPendingQueueReceiptIssue(
        diagnostic=diagnostic,
        recorded_at=recorded_at,
        receipt_hash_verified=True,
    )


def _recoverable_calendar_receipt_issue_impl(path: Path, value: Mapping[object, object], *, validation_error: str, diagnostic: str, ports: QueueValidationPorts) -> _RecoverableQueueReceiptIssue | None:
    """僅辨識內容與 frozen source 都可重驗的精確舊 calendar failure。"""
    CaptureValidationError = ports.CaptureValidationError
    MAX_METADATA_BYTES = ports.MAX_METADATA_BYTES
    PaperExecutionProducerError = ports.PaperExecutionProducerError
    _RecoverableQueueReceiptIssue = ports._RecoverableQueueReceiptIssue
    _UNPROVEN_TWSE_CALENDAR_BLOCKER = ports._UNPROVEN_TWSE_CALENDAR_BLOCKER
    _aware_datetime = ports._aware_datetime
    _is_sha256 = ports._is_sha256
    _load_recommendation = ports._load_recommendation
    _locate_pinned_relocated_recommendation_source = ports._locate_pinned_relocated_recommendation_source
    _payload_hash = ports._payload_hash
    _read_regular_single_link_file = ports._read_regular_single_link_file
    _sha256_bytes = ports._sha256_bytes


    if validation_error != "execution_date_missing":
        return None
    if value.get("queue_state") != "failed" or value.get("status") != "blocked":
        return None
    if value.get("execution_date") is not None:
        return None
    declared_hash = value.get("content_sha256")
    if not _is_sha256(declared_hash):
        return None
    body = dict(value)
    body.pop("content_sha256", None)
    if _payload_hash(body) != declared_hash:
        return None

    source_file_hash = value.get("source_file_hash")
    source_result_id = value.get("source_result_id")
    portfolio_value = value.get("portfolio_id")
    if not _is_sha256(source_file_hash):
        return None
    if not isinstance(source_result_id, str) or not source_result_id.strip():
        return None
    if not isinstance(portfolio_value, str) or not portfolio_value.strip():
        return None
    try:
        recorded_at = _aware_datetime(value.get("recorded_at"), "receipt.recorded_at")
    except PaperExecutionProducerError:
        return None

    result_value = value.get("result")
    if not isinstance(result_value, Mapping):
        return None
    if result_value.get("status") != "blocked":
        return None
    if result_value.get("execution_date") is not None:
        return None
    blockers = result_value.get("blockers")
    if blockers != [_UNPROVEN_TWSE_CALENDAR_BLOCKER]:
        return None
    recommendation_value = result_value.get("recommendation")
    if not isinstance(recommendation_value, Mapping):
        return None
    if recommendation_value.get("file_hash") != source_file_hash:
        return None
    if recommendation_value.get("result_id") != source_result_id:
        return None
    if recommendation_value.get("portfolio_id") != portfolio_value:
        return None
    if recommendation_value.get("decision_date") != result_value.get("decision_date"):
        return None
    if recommendation_value.get("decision_date") != value.get("decision_date"):
        return None
    content_hash = recommendation_value.get("content_hash")
    source_path = recommendation_value.get("path")
    if not _is_sha256(content_hash):
        return None
    if not isinstance(source_path, str) or not source_path.strip():
        return None
    try:
        source_path_candidate = Path(source_path).expanduser()
        try:
            # 先辨識真正不存在的舊路徑；安全讀取器會將缺檔包成
            # CaptureValidationError，否則精確 pin 的搬遷備援永不會執行。
            source_path_candidate.lstat()
            source_raw = _read_regular_single_link_file(
                source_path_candidate,
                label="historical_queue_recommendation",
                max_bytes=MAX_METADATA_BYTES,
            )
            resolved_source = source_path_candidate.resolve(strict=True)
        except FileNotFoundError:
            relocated = _locate_pinned_relocated_recommendation_source(
                result_id=source_result_id,
                origin_path=source_path_candidate.resolve(),
                expected_file_hash=source_file_hash,
            )
            if relocated is None:
                return None
            resolved_source, source_raw = relocated
        if _sha256_bytes(source_raw) != source_file_hash:
            return None
        source_value = json.loads(source_raw.decode("utf-8"))
        if not isinstance(source_value, Mapping):
            return None
        if _payload_hash(source_value) != content_hash:
            return None
        recommendation = _load_recommendation(
            resolved_source,
            observed=recorded_at,
            _raw_bytes=source_raw,
        )
    except (
        OSError,
        UnicodeError,
        json.JSONDecodeError,
        CaptureValidationError,
        PaperExecutionProducerError,
        ValueError,
        RuntimeError,
    ):
        return None
    if recommendation.result_id != source_result_id:
        return None
    if recommendation.portfolio_id != portfolio_value:
        return None
    if recommendation.decision_date.isoformat() != recommendation_value.get(
        "decision_date"
    ):
        return None
    return _RecoverableQueueReceiptIssue(
        diagnostic=diagnostic,
        source_file_hash=source_file_hash,
        source_result_id=source_result_id,
        portfolio_id=portfolio_value,
        recorded_at=recorded_at,
    )


def _is_nonretryable_policy_rejection_impl(value: Mapping[str, object], *, ports: QueueValidationPorts) -> bool:
    """僅識別已保存的政策時間拒絕；不把來源缺漏或未知失敗當成功。"""
    PaperExecutionProducerError = ports.PaperExecutionProducerError
    TAIPEI = ports.TAIPEI
    _strict_date = ports._strict_date

    result = value.get("result")
    if not isinstance(result, Mapping):
        return False
    blockers = result.get("blockers")
    missing_frozen_mapping = (
        blockers == ["paper policy sector mapping missing as-of recommendation freeze:0052,0053"]
        and result.get("late_replay_policy") == "no_historical_backfill_pending_session_missed"
        and result.get("formal_credit") is False
        and result.get("broker_execution") is False
    )
    expired_capture = False
    if missing_frozen_mapping or (
        isinstance(blockers, list)
        and "paper_event_source_capture_missing_durable_manifest" in blockers
        and result.get("late_replay_policy") == "no_historical_backfill_pending_session_missed"
        and result.get("formal_credit") is False
        and result.get("broker_execution") is False
        and all(isinstance(item, str) and (
            item == "paper_event_source_capture_missing_durable_manifest"
            or item.startswith("paper policy adapter blocked:ledger row predates declared history:")
        ) for item in blockers)
    ):
        try:
            execution_day = _strict_date(value.get("execution_date"), "execution_date")
            recorded = datetime.fromisoformat(str(value.get("recorded_at")).replace("Z", "+00:00"))
            cutoff = datetime.combine(execution_day, time(15), tzinfo=TAIPEI)
            expired_capture = recorded.tzinfo is not None and recorded >= cutoff
        except (ValueError, TypeError, PaperExecutionProducerError):
            expired_capture = False
    return (
        value.get("queue_state") in {"failed", "rejected"}
        and result.get("status") == "blocked"
        and result.get("retryable") is False
        and value.get("ledger") is None
        and result.get("ledger") is None
        and isinstance(blockers, list) and bool(blockers)
        and (expired_capture or (all(isinstance(item, str) and (
            item == "paper_event_source_capture_missing_durable_manifest"
            or item == "paper policy sector archive rejected:PITArchiveConsumerError:archive was not persisted before consumer decision"
            or item == "paper_event_source_binding_failed:PaperEventSourceCaptureError:Paper result fills missing"
        ) for item in blockers)
        and any(isinstance(item, str) and item.startswith("paper policy sector archive rejected:") for item in blockers)))
    )


def _validate_queue_receipt_impl(path: Path, value: Mapping[str, object], *, ledger_session: _LedgerReadbackSession | None=None, ports: QueueValidationPorts) -> str | None:
    """驗證 receipt hash、source identity、日期與 ledger readback。

    Historical ``waiting``／``failed`` receipts receive the same immutable
    source/content/date checks as new ``pending_execution`` receipts.  Only a
    clearly missing/late execution source is adopted for retry; mixed timing or
    identity violations are rejected even if a missing-row marker is present.
    """
    PAPER_EXECUTION_APPENDED_BINDING_BLOCKED_DISPOSITION_STATUS = ports.PAPER_EXECUTION_APPENDED_BINDING_BLOCKED_DISPOSITION_STATUS
    PAPER_EXECUTION_LEGACY_PENDING_QUEUE_STATES = ports.PAPER_EXECUTION_LEGACY_PENDING_QUEUE_STATES
    PAPER_EXECUTION_PENDING_QUEUE_STATES = ports.PAPER_EXECUTION_PENDING_QUEUE_STATES
    PAPER_EXECUTION_RECEIPT_SCHEMA_VERSION = ports.PAPER_EXECUTION_RECEIPT_SCHEMA_VERSION
    PAPER_PORTFOLIO_ID = ports.PAPER_PORTFOLIO_ID
    PaperExecutionProducerError = ports.PaperExecutionProducerError
    _aware_datetime = ports._aware_datetime
    _has_retryable_source_blocker = ports._has_retryable_source_blocker
    _has_retryable_waiting_blocker = ports._has_retryable_waiting_blocker
    _is_nonretryable_policy_rejection = ports._is_nonretryable_policy_rejection
    _is_sha256 = ports._is_sha256
    _ledger_readback_matches = ports._ledger_readback_matches
    _load_recommendation = ports._load_recommendation
    _locate_pinned_relocated_recommendation_source = ports._locate_pinned_relocated_recommendation_source
    _missing_open_source = ports._missing_open_source
    _payload_hash = ports._payload_hash
    _sha256_bytes = ports._sha256_bytes
    _strict_date = ports._strict_date
    _validate_appended_binding_blocked_disposition = ports._validate_appended_binding_blocked_disposition
    _validate_missed_session_disposition = ports._validate_missed_session_disposition
    _validate_optional_candidate_hashes = ports._validate_optional_candidate_hashes
    _validate_required_candidate_hashes = ports._validate_required_candidate_hashes


    if value.get("schema_version") != PAPER_EXECUTION_RECEIPT_SCHEMA_VERSION:
        return "unsupported_schema_version"
    declared_hash = value.get("content_sha256")
    if not _is_sha256(declared_hash):
        return "content_hash_missing_or_invalid"
    body = dict(value)
    body.pop("content_sha256", None)
    if _payload_hash(body) != declared_hash:
        return "content_hash_mismatch"
    try:
        recorded_at = _aware_datetime(value.get("recorded_at"), f"{path.name}.recorded_at")
    except PaperExecutionProducerError as error:
        return f"recorded_at_invalid:{error}"
    result = value.get("result")
    value_ledger = value.get("ledger")
    result_ledger = result.get("ledger") if isinstance(result, Mapping) else None
    result_blockers = result.get("blockers") if isinstance(result, Mapping) else None
    if (
        value.get("queue_state") == "failed"
        and value.get("source_file_hash") is None
        and value.get("source_result_id") is None
        and value.get("decision_date") is None
        and value.get("execution_date") is None
        and isinstance(result, Mapping)
        and result.get("status") == "blocked"
        and (
            (
                value_ledger is None
                and result_ledger is None
                and isinstance(result.get("queue"), Mapping)
                and (
                    str(result["queue"].get("reason", "")).startswith("pending_execution_receipt_invalid:")
                    or re.fullmatch(
                        r"pending_execution_session_missed:\d{4}-\d{2}-\d{2}",
                        str(result["queue"].get("reason", "")),
                    ) is not None
                )
                and result_blockers == [result["queue"].get("reason")]
            )
            or (
                result.get("queue") is None
                and isinstance(value_ledger, Mapping)
                and value_ledger.get("appended") is False
                and value_ledger.get("readback_verified") is False
                and isinstance(result_ledger, Mapping)
                and result_ledger.get("appended") is False
                and result_ledger.get("readback_verified") is False
                and isinstance(result_blockers, list)
                and len(result_blockers) == 1
                and isinstance(result_blockers[0], str)
                and result_blockers[0].startswith("isolated_scope_preflight_failed:")
            )
        )
    ):
        # 沒有選中來源的診斷不建立待執行 identity；原始錯誤收據仍逐筆驗證。
        return _validate_required_candidate_hashes(value, result)
    source_hash = value.get("source_file_hash")
    if not isinstance(source_hash, str) or not _is_sha256(source_hash):
        return "source_file_hash_missing_or_invalid"
    source_result_id = value.get("source_result_id")
    if not isinstance(source_result_id, str) or not source_result_id.strip():
        return "source_result_id_missing"
    portfolio_value = value.get("portfolio_id", PAPER_PORTFOLIO_ID)
    if not isinstance(portfolio_value, str) or not portfolio_value.strip():
        return "portfolio_id_missing"
    execution_value = value.get("execution_date")
    if execution_value is None:
        return "execution_date_missing"
    try:
        _strict_date(execution_value, f"{path.name}.execution_date")
    except PaperExecutionProducerError as error:
        return str(error)

    result_value = value.get("result")
    if not isinstance(result_value, Mapping):
        return "result_missing"
    recommendation_value = result_value.get("recommendation")
    if not isinstance(recommendation_value, Mapping):
        return "result_recommendation_missing"
    if recommendation_value.get("file_hash") != source_hash:
        return "result_source_file_hash_mismatch"
    if recommendation_value.get("result_id") != source_result_id:
        return "result_source_result_id_mismatch"
    recommendation_content_hash = recommendation_value.get("content_hash")
    if not _is_sha256(recommendation_content_hash):
        return "result_source_content_hash_missing_or_invalid"
    source_path = recommendation_value.get("path")
    if not isinstance(source_path, str) or not source_path.strip():
        return "result_recommendation_path_missing"
    try:
        decision_date_value = _strict_date(value.get("decision_date"), "decision_date")
    except PaperExecutionProducerError:
        return "decision_date_invalid"
    if result_value.get("execution_date") != execution_value:
        return "result_execution_date_mismatch"
    if result_value.get("decision_date") != recommendation_value.get("decision_date"):
        return "result_decision_date_mismatch"
    if recommendation_value.get("decision_date") != decision_date_value.isoformat():
        return "receipt_recommendation_decision_date_mismatch"
    if recommendation_value.get("portfolio_id") != portfolio_value:
        return "receipt_recommendation_portfolio_id_mismatch"
    resolved_source_path = Path(source_path).expanduser().resolve()
    try:
        source_raw = resolved_source_path.read_bytes()
    except FileNotFoundError:
        relocated = _locate_pinned_relocated_recommendation_source(
            result_id=source_result_id,
            origin_path=resolved_source_path,
            expected_file_hash=source_hash,
        )
        if relocated is None:
            # Only the exact no-fill policy disposition may close without the
            # lost source bytes; it never selects work or credits a fill.
            if _is_nonretryable_policy_rejection(value):
                return _validate_required_candidate_hashes(
                    value, result_value, require_source_identity=True
                )
            return "recommendation_source_unreadable:FileNotFoundError"
        resolved_source_path, source_raw = relocated
    try:
        if _sha256_bytes(source_raw) != source_hash:
            return "recommendation_source_changed"
        source_value = json.loads(source_raw.decode("utf-8"))
        if not isinstance(source_value, Mapping):
            return "recommendation_source_not_object"
        if _payload_hash(source_value) != recommendation_content_hash:
            return "recommendation_source_content_changed"
        recommendation = _load_recommendation(
            resolved_source_path,
            observed=recorded_at,
        )
        if recommendation.result_id != source_result_id:
            return "recommendation_source_result_id_changed"
        if recommendation.decision_date.isoformat() != recommendation_value.get(
            "decision_date"
        ):
            return "recommendation_source_decision_date_changed"
        if recommendation.portfolio_id != portfolio_value:
            return "receipt_portfolio_id_mismatch"
    except PaperExecutionProducerError as error:
        return f"recommendation_source_contract_invalid:{type(error).__name__}"
    except (UnicodeError, json.JSONDecodeError):
        return "recommendation_source_invalid_json"
    except (OSError, ValueError, RuntimeError) as error:
        return f"recommendation_source_unreadable:{type(error).__name__}"

    raw_state = str(value.get("queue_state"))
    state = (
        "pending_execution"
        if raw_state in PAPER_EXECUTION_LEGACY_PENDING_QUEUE_STATES
        else raw_state
    )
    if result_value.get("execution_date") != execution_value:
        return "result_execution_date_mismatch"
    if result_value.get("decision_date") != recommendation_value.get("decision_date"):
        return "result_decision_date_mismatch"
    if state == "rejected" and result_value.get("status") == "missed_session_no_fill":
        return _validate_missed_session_disposition(path, value, ledger_session=ledger_session)
    if _is_nonretryable_policy_rejection(value):
        return _validate_required_candidate_hashes(value, result_value)
    if state == "superseded":
        superseded_by = value.get("superseded_by_source_file_hash")
        if not _is_sha256(superseded_by) or superseded_by == source_hash:
            return "superseded_source_identity_invalid"
        if result_value.get("status") != "superseded":
            return "superseded_result_status_mismatch"
        return None

    result_status = result_value.get("status")
    legacy_pending = raw_state in PAPER_EXECUTION_LEGACY_PENDING_QUEUE_STATES
    if state in PAPER_EXECUTION_PENDING_QUEUE_STATES:
        if result_status in {"waiting_for_execution_session", "waiting_for_execution_source"}:
            if not legacy_pending and result_value.get("retryable") is not True:
                return "pending_waiting_result_not_retryable"
            if not _has_retryable_waiting_blocker(result_value):
                return "pending_waiting_reason_not_retryable"
            return _validate_optional_candidate_hashes(value, result_value)
        if result_status == "blocked":
            if _missing_open_source(result_value) == "capture":
                if value_ledger != result_ledger:
                    return "pending_ledger_projection_mismatch"
                return _validate_required_candidate_hashes(
                    value, result_value, require_source_identity=True
                )
            if not legacy_pending and result_value.get("retryable") is not True:
                return "pending_blocked_result_not_retryable"
            if not _has_retryable_source_blocker(result_value):
                return "pending_blocked_reason_not_retryable"
            return _validate_optional_candidate_hashes(value, result_value)
        if result_status == "machine_verified_candidate":
            candidate_error = _validate_required_candidate_hashes(value, result_value)
            if candidate_error is not None:
                return candidate_error
            ledger_value = value.get("ledger")
            result_ledger = result_value.get("ledger")
            if not isinstance(ledger_value, Mapping) or not isinstance(result_ledger, Mapping):
                return "pending_ledger_missing"
            if dict(ledger_value) != dict(result_ledger):
                return "pending_ledger_projection_mismatch"
            if ledger_value.get("appended") is True:
                return "pending_ledger_already_appended"
            return None
        return "pending_result_status_invalid"

    if state != "processed":
        return "unsupported_terminal_queue_state"
    candidate_error = _validate_required_candidate_hashes(value, result_value)
    if candidate_error is not None:
        return candidate_error
    if result_status == "no_trade_required_candidate":
        if result_value.get("fill_count") != 0:
            return "no_trade_fill_count_mismatch"
        return None
    if result_status == PAPER_EXECUTION_APPENDED_BINDING_BLOCKED_DISPOSITION_STATUS:
        return _validate_appended_binding_blocked_disposition(
            path,
            value,
            recommendation_content_hash=str(recommendation_content_hash),
            execution_value=str(execution_value),
            portfolio_value=str(portfolio_value),
            ledger_session=ledger_session,
        )
    if result_status != "machine_verified_candidate":
        return "processed_result_status_invalid"
    ledger_value = value.get("ledger")
    result_ledger = result_value.get("ledger")
    if not isinstance(ledger_value, Mapping) or not isinstance(result_ledger, Mapping):
        return "processed_ledger_missing"
    if dict(ledger_value) != dict(result_ledger):
        return "processed_ledger_projection_mismatch"
    if ledger_value.get("appended") is not True:
        return "processed_ledger_not_appended"
    if ledger_value.get("readback_verified") is not True:
        return "processed_ledger_readback_not_verified"
    if not _ledger_readback_matches(
        ledger_value,
        recommendation_content_hash=str(recommendation_content_hash),
        execution_date=str(execution_value),
        portfolio_id=str(portfolio_value),
        ledger_session=ledger_session,
    ):
        return "processed_ledger_readback_mismatch"
    return None


def _validate_appended_binding_blocked_disposition_impl(path: Path, value: Mapping[str, object], *, recommendation_content_hash: str, execution_value: str, portfolio_value: str, ledger_session: _LedgerReadbackSession | None=None, ports: QueueValidationPorts) -> str | None:
    """驗證已入帳但事件來源綁定受阻的 append-only 結案收據。

    僅接受：已雜湊綁定原 failed 收據、原收據僅因 paper_event_source_binding_failed
    阻擋、原收據與帳本 readback 100% 吻合，且維持 formal_credit=False 的結案收據。
    """
    MAX_METADATA_BYTES = ports.MAX_METADATA_BYTES
    PaperExecutionProducerError = ports.PaperExecutionProducerError
    _aware_datetime = ports._aware_datetime
    _is_sha256 = ports._is_sha256
    _ledger_readback_matches = ports._ledger_readback_matches
    _payload_hash = ports._payload_hash
    _read_regular_single_link_file = ports._read_regular_single_link_file
    _sha256_bytes = ports._sha256_bytes

    result = value.get("result")
    if not isinstance(result, Mapping):
        return "binding_disposition_result_missing"
    if (
        value.get("queue_state") != "processed"
        or value.get("append_requested") is not True
        or result.get("formal_credit") is not False
        or result.get("formal_eligible") is not False
        or result.get("formal_ready") is not False
        or result.get("formal_consumer_compatible") is not False
        or result.get("broker_execution") is not False
    ):
        return "binding_disposition_safety_invalid"
    binding_value = result.get("paper_event_source_binding")
    if (
        not isinstance(binding_value, Mapping)
        or binding_value.get("status") != "blocked"
        or binding_value.get("formal_eligible") is not False
    ):
        return "binding_disposition_binding_status_invalid"
    reference = result.get("prior_receipt")
    if not isinstance(reference, Mapping):
        return "binding_disposition_prior_missing"
    name, digest = reference.get("name"), reference.get("sha256")
    if (
        not isinstance(name, str)
        or Path(name).name != name
        or not _is_sha256(digest)
        or name == path.name
    ):
        return "binding_disposition_prior_invalid"
    prior_path = path.parent / name
    try:
        if prior_path.is_symlink():
            return "binding_disposition_prior_invalid"
        prior_bytes = _read_regular_single_link_file(
            prior_path.resolve(strict=True),
            label="binding_disposition_prior_receipt",
            max_bytes=MAX_METADATA_BYTES,
        )
        if _sha256_bytes(prior_bytes) != digest:
            return "binding_disposition_prior_hash_mismatch"
        prior = json.loads(prior_bytes.decode("utf-8"))
        if not isinstance(prior, Mapping):
            return "binding_disposition_prior_invalid"
        prior_hash = prior.get("content_sha256")
        if not _is_sha256(prior_hash):
            return "binding_disposition_prior_content_hash_invalid"
        prior_body = dict(prior)
        prior_body.pop("content_sha256", None)
        if _payload_hash(prior_body) != prior_hash:
            return "binding_disposition_prior_content_hash_mismatch"
        if prior.get("queue_state") != "failed":
            return "binding_disposition_prior_not_failed"
        prior_result = prior.get("result")
        if (
            not isinstance(prior_result, Mapping)
            or prior_result.get("status") != "blocked"
            or prior_result.get("retryable") is not False
        ):
            return "binding_disposition_prior_status_invalid"
        prior_blockers = prior_result.get("blockers")
        if (
            not isinstance(prior_blockers, list)
            or not prior_blockers
            or not all(
                isinstance(item, str)
                and item.startswith("paper_event_source_binding_failed:")
                for item in prior_blockers
            )
        ):
            return "binding_disposition_prior_blocker_not_binding_only"
        for field in (
            "portfolio_id",
            "source_file_hash",
            "source_result_id",
            "decision_date",
            "execution_date",
            "candidate_path",
            "candidate_file_hash",
            "candidate_content_sha256",
        ):
            if prior.get(field) != value.get(field):
                return "binding_disposition_identity_mismatch"
        prior_at = _aware_datetime(prior.get("recorded_at"), "prior.recorded_at")
        recorded_at = _aware_datetime(value.get("recorded_at"), "disposition.recorded_at")
        if recorded_at < prior_at or (
            recorded_at == prior_at and result.get("automatic_disposition") is not True
        ):
            return "binding_disposition_clock_invalid"
        ledger_value = value.get("ledger")
        result_ledger = result.get("ledger")
        prior_ledger = prior.get("ledger")
        if (
            not isinstance(ledger_value, Mapping)
            or not isinstance(result_ledger, Mapping)
            or not isinstance(prior_ledger, Mapping)
        ):
            return "binding_disposition_ledger_missing"
        if dict(ledger_value) != dict(result_ledger) or dict(ledger_value) != dict(prior_ledger):
            return "binding_disposition_ledger_mismatch"
        if ledger_value.get("appended") is not True or ledger_value.get("readback_verified") is not True:
            return "binding_disposition_ledger_not_appended"
        if result.get("automatic_disposition") is True:
            ledger_path = path.parent.parent / "paper_trade_ledger.sqlite"
            if (
                ledger_path.is_symlink()
                or ledger_value.get("path") != str(ledger_path.resolve())
                or prior_result.get("formal_credit") is not False
                or prior_result.get("broker_execution") is not False
            ):
                return "binding_disposition_automatic_scope_invalid"
        if not _ledger_readback_matches(
            ledger_value,
            recommendation_content_hash=recommendation_content_hash,
            execution_date=execution_value,
            portfolio_id=portfolio_value,
            ledger_session=ledger_session,
        ):
            return "processed_ledger_readback_mismatch"
    except (
        OSError,
        UnicodeError,
        json.JSONDecodeError,
        sqlite3.Error,
        ValueError,
        TypeError,
        PaperExecutionProducerError,
    ):
        return "binding_disposition_evidence_invalid"
    return None


def _validate_missed_session_disposition_impl(path: Path, value: Mapping[str, object], *, ledger_session: _LedgerReadbackSession | None=None, ports: QueueValidationPorts) -> str | None:
    """驗證無成交結案：同來源舊 receipt、已過 session 與唯讀帳本均須一致。"""
    MAX_METADATA_BYTES = ports.MAX_METADATA_BYTES
    PAPER_EXECUTION_LEGACY_PENDING_QUEUE_STATES = ports.PAPER_EXECUTION_LEGACY_PENDING_QUEUE_STATES
    PAPER_EXECUTION_PENDING_QUEUE_STATES = ports.PAPER_EXECUTION_PENDING_QUEUE_STATES
    PaperExecutionProducerError = ports.PaperExecutionProducerError
    TAIPEI = ports.TAIPEI
    _aware_datetime = ports._aware_datetime
    _is_sha256 = ports._is_sha256
    _missing_open_expired = ports._missing_open_expired
    _read_regular_single_link_file = ports._read_regular_single_link_file
    _sha256_bytes = ports._sha256_bytes
    _strict_date = ports._strict_date
    _validate_queue_receipt = ports._validate_queue_receipt
    _validate_required_candidate_hashes = ports._validate_required_candidate_hashes

    result = value.get("result")
    if not isinstance(result, Mapping):
        return "missed_disposition_result_missing"
    if (value.get("queue_state") != "rejected" or value.get("ledger") is not None
            or value.get("append_requested") is not False or result.get("ledger") is not None
            or result.get("formal_credit") is not False or result.get("broker_execution") is not False
            or result.get("fills") != [] or result.get("reason") != "missed_session_no_fill"):
        return "missed_disposition_safety_invalid"
    if result.get("source_policy") == "missing_open_price_before_eod_gate":
        from data_module.paper_pre_gate_missed import validate_evidence

        return validate_evidence(path, dict(value))
    reference = result.get("prior_receipt")
    if not isinstance(reference, Mapping):
        return "missed_disposition_prior_missing"
    name, digest = reference.get("name"), reference.get("sha256")
    if (not isinstance(name, str) or Path(name).name != name or not _is_sha256(digest)
            or name == path.name):
        return "missed_disposition_prior_invalid"
    prior_path = path.parent / name
    try:
        if prior_path.is_symlink():
            return "missed_disposition_prior_invalid"
        prior_bytes = _read_regular_single_link_file(
            prior_path.resolve(strict=True), label="missed_prior_receipt", max_bytes=MAX_METADATA_BYTES,
        )
        if _sha256_bytes(prior_bytes) != digest:
            return "missed_disposition_prior_hash_mismatch"
        prior = json.loads(prior_bytes.decode("utf-8"))
        if not isinstance(prior, Mapping):
            return "missed_disposition_prior_invalid"
        if prior.get("queue_state") not in (PAPER_EXECUTION_PENDING_QUEUE_STATES | PAPER_EXECUTION_LEGACY_PENDING_QUEUE_STATES):
            return "missed_disposition_prior_not_pending"
        if _validate_queue_receipt(prior_path, prior, ledger_session=ledger_session) is not None:
            return "missed_disposition_prior_not_verified"
        for field in ("portfolio_id", "source_file_hash", "source_result_id", "decision_date", "execution_date"):
            if prior.get(field) != value.get(field):
                return "missed_disposition_identity_mismatch"
        prior_at = _aware_datetime(prior.get("recorded_at"), "prior.recorded_at")
        recorded_at = _aware_datetime(value.get("recorded_at"), "disposition.recorded_at")
        execution_day = _strict_date(value.get("execution_date"), "execution_date")
        if result.get("source_policy") == "missing_open_price":
            if not _missing_open_expired(prior, observed=recorded_at):
                return "missed_disposition_clock_invalid"
            prior_result = prior.get("result")
            if (
                result.get("formal_eligible") is not False
                or not isinstance(prior_result, Mapping)
                or _validate_required_candidate_hashes(
                    prior, prior_result, require_source_identity=True, require_attempt_match=True
                ) is not None
            ):
                return "missed_disposition_attempt_unverified"
        elif recorded_at <= prior_at or recorded_at.astimezone(TAIPEI).date() <= execution_day:
            return "missed_disposition_clock_invalid"
        ledger_path = path.parent.parent / "paper_trade_ledger.sqlite"
        if not ledger_path.is_file() or ledger_path.is_symlink():
            return "missed_disposition_ledger_missing"
        resolved_ledger = ledger_path.resolve()
        shared_conn = (
            ledger_session.get_connection(resolved_ledger)
            if ledger_session is not None
            else None
        )
        connection_scope = (
            nullcontext(shared_conn) if shared_conn is not None
            else closing(sqlite3.connect(resolved_ledger.as_uri() + "?mode=ro", uri=True))
        )
        with connection_scope as connection:
            if shared_conn is None:
                connection.execute("PRAGMA query_only=ON")
            # 三張表以同一份 SQLite 快照判定，判定後立即釋放讀取交易。
            connection.execute("BEGIN")
            try:
                for table in ("paper_trade_ledger", "paper_trade_transitions", "paper_trade_daily_operations"):
                    count = connection.execute(
                        f'SELECT COUNT(*) FROM "{table}" WHERE event_date=? AND portfolio_id=?',
                        (execution_day.isoformat(), value.get("portfolio_id")),
                    ).fetchone()[0]
                    if count != 0:
                        return "missed_disposition_ledger_not_empty"
            finally:
                connection.rollback()
    except (OSError, UnicodeError, json.JSONDecodeError, sqlite3.Error, ValueError, TypeError, PaperExecutionProducerError):
        return "missed_disposition_evidence_invalid"
    return None
