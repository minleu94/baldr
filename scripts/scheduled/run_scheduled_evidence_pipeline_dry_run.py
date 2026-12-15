from __future__ import annotations

import argparse
from datetime import date, datetime, timedelta, timezone
import hashlib
import json
from json import JSONDecodeError
import os
import re
import subprocess
import sys
from uuid import uuid4
from typing import Any
from pathlib import Path
from types import SimpleNamespace

REPO_ROOT = Path(__file__).resolve().parents[2]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from scripts.scheduled.scheduled_clock import scheduled_now
from scripts.scheduled.daily_operations_receipt import code_version, write_terminal_receipt
from app_module.saved_recommendation_queries import (
    build_recommendation_execution_queries,
    canonical_scheduled_decision_date,
)
from app_module.position_health_daily_refresh_service import PositionHealthDailyRefreshService
from app_module.forward_position_thesis_candidate_producer import (
    bind_available_candidates,
)
from app_module.paper_position_identity_provider import PaperPositionIdentityProvider
from app_module.position_health_market_source_producer import (
    PositionHealthMarketSourceProducer,
)
from app_module.position_health_transition_evaluator import evaluate_baseline_file
from app_module.position_health_transition_repository import (
    POSITION_HEALTH_TRANSITION_DB_FILENAME,
)
from app_module.exit_effectiveness_read_model import (
    DEFAULT_EXIT_HORIZON_TRADING_DAYS,
)
from app_module.recommendation.queries import _read_regular_file_no_follow
from app_module.recommendation.persistence import ExecutionArtifactIntegrityError


EXIT_EFFECTIVENESS_TIMEOUT_SECONDS = 300
EXIT_EFFECTIVENESS_ARTIFACT_MAX_BYTES = 32 * 1024 * 1024
EXIT_EFFECTIVENESS_SCHEMA_VERSION = "exit-effectiveness-evidence.v1"
EXIT_EFFECTIVENESS_POLICY_ID = "exit-effectiveness-research-policy.v1"
_SHA256_RE = re.compile(r"sha256:[0-9a-f]{64}\Z")
_EXIT_EFFECTIVENESS_SUFFIX_RE = re.compile(r"(?P<date>\d{8})_(?P<digest>[0-9a-f]{16})\.json\Z")
TAIPEI = timezone(timedelta(hours=8))
PIPELINE_TIMEOUT_SECONDS = 600
WATCHLIST_MAX_BYTES = 2 * 1024 * 1024


def _prepare_watchlist_source(
    source_root: Path | None,
    output_root: Path,
) -> dict[str, Any] | None:
    """將明選的手動 JSON Watchlist 唯讀複製到隔離 Evidence 輸出根。"""
    if source_root is None:
        return None
    resolved_source_root = Path(os.path.abspath(source_root))
    if not resolved_source_root.is_dir():
        raise ValueError("watchlist_source_root_missing_or_not_directory")
    resolved_output_root = output_root.resolve()
    if (
        resolved_source_root == resolved_output_root
        or resolved_source_root in resolved_output_root.parents
        or resolved_output_root in resolved_source_root.parents
    ):
        raise ValueError("controlled replay Watchlist source and output roots must be disjoint")

    repository_path = resolved_source_root / "watchlist" / "watchlists.db"
    active_markers = [repository_path.with_name(repository_path.name + ".active")]
    try:
        from app_module.watchlist_cow_activation import (
            watchlist_cow_activation_source_candidates,
        )

        active_markers.extend(
            marker
            for _, marker in watchlist_cow_activation_source_candidates(repository_path)
        )
    except (OSError, ValueError):
        raise ValueError("watchlist_source_repository_state_unverifiable") from None
    if repository_path.exists() or any(marker.exists() for marker in active_markers):
        raise ValueError("watchlist_source_requires_active_repository_snapshot")

    source_path = resolved_source_root / "watchlist" / "default.json"
    source_bytes = _read_regular_file_no_follow(
        source_path,
        resolved_source_root,
        max_bytes=WATCHLIST_MAX_BYTES,
    )
    try:
        source_payload = json.loads(source_bytes.decode("utf-8"))
    except (UnicodeError, JSONDecodeError):
        raise ValueError("watchlist_source_json_invalid") from None
    if not isinstance(source_payload, dict) or not isinstance(source_payload.get("items"), list):
        raise ValueError("watchlist_source_schema_invalid")

    target_root = resolved_output_root / "watchlist"
    target_root.mkdir(parents=True, exist_ok=True)
    target_path = target_root / "default.json"
    try:
        with target_path.open("xb") as stream:
            stream.write(source_bytes)
            stream.flush()
            os.fsync(stream.fileno())
    except FileExistsError:
        raise ValueError("watchlist_output_already_exists") from None
    copied_bytes = _read_regular_file_no_follow(
        target_path,
        resolved_output_root,
        max_bytes=WATCHLIST_MAX_BYTES,
    )
    source_sha256 = "sha256:" + hashlib.sha256(source_bytes).hexdigest()
    copied_sha256 = "sha256:" + hashlib.sha256(copied_bytes).hexdigest()
    if copied_bytes != source_bytes or copied_sha256 != source_sha256:
        raise ValueError("watchlist_source_copy_readback_mismatch")
    return {
        "status": "copied_and_verified",
        "source_path": str(source_path),
        "source_sha256": source_sha256,
        "output_path": str(target_path),
        "output_sha256": copied_sha256,
        "item_count": len(source_payload["items"]),
        "source_bytes_unchanged": True,
    }


def _scheduled_recommendation_binding(
    output_root: Path, *, decision_date: str, observed_at: datetime,
    recommendation_source_root: Path | None = None,
) -> dict[str, Any]:
    """只讀驗證當日排程快照的精確 canonical 身份，不猜 mixed 最新結果。"""
    source_root = recommendation_source_root or output_root
    path = source_root / "scheduled" / "recommendation_snapshot" / "latest_status.json"
    raw = path.read_bytes()
    payload = json.loads(raw.decode("utf-8"))
    if not isinstance(payload, dict):
        raise ValueError("scheduled_recommendation_status_not_object")
    if (
        payload.get("task") != "baldr-recommendation-snapshot-daily"
        or payload.get("decision_date") != decision_date
        or Path(str(payload.get("output_root", ""))).resolve() != source_root.resolve()
    ):
        raise ValueError("scheduled_recommendation_status_identity_mismatch")
    if payload.get("status") != "passed":
        raise ValueError(f"scheduled_recommendation_status_not_passed:{payload.get('status')}")
    if (
        payload.get("writes_recommendation_result") is not True
        or payload.get("writes_evidence_db") is not False
    ):
        raise ValueError("scheduled_recommendation_status_identity_mismatch")
    checked = datetime.fromisoformat(str(payload.get("checked_at", "")).replace("Z", "+00:00"))
    if checked.tzinfo is None or checked.utcoffset() is None or checked > observed_at:
        raise ValueError("scheduled_recommendation_clock_invalid")
    if checked.astimezone(TAIPEI).date().isoformat() != decision_date:
        raise ValueError("scheduled_recommendation_clock_date_mismatch")
    result_id = payload.get("result_id")
    if not isinstance(result_id, str) or not result_id.strip():
        raise ValueError("scheduled_recommendation_result_id_missing")
    queries = build_recommendation_execution_queries(SimpleNamespace(output_root=source_root))
    read_model = queries.get(result_id)
    if read_model is None or canonical_scheduled_decision_date(read_model) != decision_date:
        raise ValueError("scheduled_recommendation_canonical_identity_mismatch")
    persisted_at = read_model.persisted_at
    if (
        persisted_at is None or persisted_at.tzinfo is None
        or persisted_at.utcoffset() is None or persisted_at > observed_at
    ):
        raise ValueError("scheduled_recommendation_persisted_clock_invalid")
    return {
        "result_id": result_id,
        "decision_date": decision_date,
        "status_path": str(path.resolve()),
        "status_sha256": "sha256:" + hashlib.sha256(raw).hexdigest(),
        "artifact_payload_hash": read_model.payload_hash,
        "verified_at": observed_at.astimezone(timezone.utc).isoformat(),
    }


def _read_status(path: Path) -> str:
    if not path.exists():
        return "missing"
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except Exception:  # noqa: BLE001
        return "unreadable"
    return str(payload.get("status", "unknown"))


def _extract_json_object(text: str) -> dict[str, Any] | None:
    end = text.rfind("}")
    if end < 0:
        return None
    for start, char in enumerate(text):
        if char != "{":
            continue
        try:
            payload = json.loads(text[start : end + 1])
        except JSONDecodeError:
            continue
        if isinstance(payload, dict):
            return payload
    return None


def _freshness_action_classification(path: Path, status: str) -> dict[str, Any]:
    """Separate named fundamental qualification gaps from operational faults.

    This does not change aggregate freshness, scheduler eligibility, or PIT gates.
    Unknown sources, unexpected warnings, malformed receipts, and transport/data
    errors still require engineering investigation.
    """
    qualification_ids = {
        "fundamental.monthly_revenues", "fundamental.quarterly_statements",
        "fundamental.current_monthly_observations", "fundamental.current_statement_observations",
        "fundamental.statement_availability_map",
    }
    allowed_warnings = {
        "monthly_revenue_expected_period_not_available", "quarterly_statement_expected_period_not_available",
        "source_freshness_degraded:fundamental.current_monthly_observations",
        "source_freshness_degraded:fundamental.current_statement_observations",
    }
    try:
        if path.stat().st_size > 2 * 1024 * 1024:
            raise ValueError("freshness_receipt_too_large")
        payload = json.loads(path.read_text(encoding="utf-8-sig"))
        rows = payload.get("source_statuses", [])
        if not isinstance(rows, list) or not all(isinstance(item, dict) for item in rows):
            raise ValueError("freshness_source_statuses_invalid")
        gaps = [dict(item) for item in rows
            if item.get("freshness_status") not in {"current", "not_applicable", "expected_wait"}]
        engineering = bool(status not in {"passed", "degraded"} or payload.get("errors")
            or any(str(warning) not in allowed_warnings for warning in payload.get("warnings", []))
            or any(item.get("source_id") not in qualification_ids for item in gaps))
        qualifications = [item for item in gaps if item.get("source_id") in qualification_ids]
        # A degraded receipt must carry the specific qualification evidence.
        if status == "degraded" and not qualifications:
            engineering = True
        return {"freshness_engineering_action_required": engineering,
            "source_qualification_required": bool(qualifications), "source_qualification_gaps": qualifications}
    except (OSError, ValueError, TypeError, AttributeError):
        return {"freshness_engineering_action_required": True,
            "source_qualification_required": False, "source_qualification_gaps": [],
            "classification_error": "freshness_receipt_unverified"}


def _pipeline_status_fields(summary: dict[str, Any] | None) -> dict[str, Any]:
    if not summary:
        return {"pipeline_summary_available": False}
    source_coverage = summary.get("source_coverage")
    if not isinstance(source_coverage, dict):
        source_coverage = {}
    warning_counts = _warning_counts(summary.get("warning_counts"))
    advisory_counts = _warning_counts(summary.get("advisory_counts"))
    natural_maturity_warning_counts = {
        token: count
        for token, count in warning_counts.items()
        if token in {"insufficient_future_data", "forward_summary_status:INSUFFICIENT_SAMPLE"}
    }
    actionable_warning_counts = {
        token: count
        for token, count in warning_counts.items()
        if token not in natural_maturity_warning_counts
    }
    return {
        "pipeline_summary_available": True,
        "pipeline_overall_status": str(summary.get("overall_status") or "unknown"),
        "pipeline_warnings_count": int(summary.get("warnings_count") or 0),
        "pipeline_warning_counts": warning_counts,
        "pipeline_warning_unique_count": _warning_unique_count(summary, warning_counts),
        "pipeline_warning_top_counts": _top_warning_counts(warning_counts),
        "pipeline_natural_maturity_warning_count": sum(natural_maturity_warning_counts.values()),
        "pipeline_natural_maturity_warning_counts": natural_maturity_warning_counts,
        "pipeline_actionable_warning_count": sum(actionable_warning_counts.values()),
        "pipeline_actionable_warning_counts": actionable_warning_counts,
        "pipeline_dry_run": bool(summary.get("dry_run")),
        "pipeline_confirm": bool(summary.get("confirm")),
        "pipeline_advisories_count": int(summary.get("advisories_count") or 0),
        "pipeline_advisory_counts": advisory_counts,
        "pipeline_advisory_unique_count": _advisory_unique_count(summary, advisory_counts),
        "pipeline_advisory_top_counts": _top_advisory_counts(advisory_counts),
        "pipeline_errors_count": int(summary.get("errors_count") or 0),
        "pipeline_blocking_gaps": list(summary.get("blocking_gaps") or []),
        "pipeline_diagnostic_codes": list(summary.get("diagnostic_codes") or []),
        "scheduler_readiness_before": summary.get("scheduler_readiness_before"),
        "scheduler_readiness_after": summary.get("scheduler_readiness_after"),
        "source_coverage_warnings": list(source_coverage.get("warnings") or []),
        "source_coverage_blocking_gaps": list(source_coverage.get("blocking_gaps") or []),
        "source_coverage_basis": source_coverage.get("source_coverage_basis"),
        "recommendation_screening_matrix_available": bool(
            source_coverage.get("recommendation_screening_matrix_available")
        ),
        "recommendation_exclusion_payload_available": bool(
            source_coverage.get("recommendation_exclusion_payload_available")
        ),
        "why_not_capture_ready": bool(source_coverage.get("why_not_capture_ready")),
        "liquidity_gate_capture_ready": bool(source_coverage.get("liquidity_gate_capture_ready")),
        "screening_matrix_capture_ready": bool(source_coverage.get("screening_matrix_capture_ready")),
    }


def _runbook_pipeline_envelope(
    *,
    run_id: str,
    decision_date: str,
    started_at: str,
    completed_at: str,
    db_path: str | Path,
    fingerprint_before: dict[str, Any] | None,
    fingerprint_after: dict[str, Any] | None,
    recommendation_binding: dict[str, Any] | None,
    pipeline_execution_started: bool,
) -> dict[str, Any]:
    """Describe this wrapper invocation without claiming Task Scheduler provenance."""

    metadata_available = bool(
        isinstance(fingerprint_before, dict)
        and isinstance(fingerprint_after, dict)
        and fingerprint_before.get("method") == "sqlite_file_set_boundary_metadata.v1"
        and fingerprint_after.get("method") == "sqlite_file_set_boundary_metadata.v1"
    )
    boundary_metadata_equal = bool(
        metadata_available
        and fingerprint_before.get("files") == fingerprint_after.get("files")
    )
    return {
        "schema_version": "baldr-evidence-pipeline-runbook-envelope.v1",
        "artifact_role": "pipeline_dry_run_entrypoint",
        "invocation_id": run_id,
        "invocation_mode": "producer_entrypoint_execution",
        "scope": "pipeline_child_execution_boundary_only",
        "wrapper_run_id": run_id,
        "decision_date": decision_date,
        "started_at": started_at,
        "completed_at": completed_at,
        "producer_entrypoint_sha256": code_version(Path(__file__).resolve()),
        "pipeline_cli_sha256": code_version(REPO_ROOT / "scripts" / "run_evidence_pipeline.py"),
        "pipeline_execution_started": bool(pipeline_execution_started),
        "database_identity": {
            "path": str(Path(db_path).expanduser().resolve(strict=False)),
            "method": "sqlite_file_set_boundary_metadata.v1",
            "before": fingerprint_before,
            "after": fingerprint_after,
            "status": "boundary_metadata_equal" if boundary_metadata_equal else "boundary_metadata_changed" if metadata_available else "unknown",
            "content_hash_performed": False,
        },
        "source_identity": (
            {
                "recommendation_result_id": recommendation_binding.get("result_id"),
                "recommendation_decision_date": recommendation_binding.get("decision_date"),
                "recommendation_status_path": recommendation_binding.get("status_path"),
                "recommendation_status_sha256": recommendation_binding.get("status_sha256"),
                "recommendation_payload_sha256": recommendation_binding.get("artifact_payload_hash"),
            }
            if isinstance(recommendation_binding, dict)
            else None
        ),
        "scheduler_invocation": {
            "status": "unknown",
            "verified": False,
            "reason": "task_scheduler_readback_unavailable",
        },
    }


def _existing_database_boundary_metadata(db_path: str | Path) -> dict[str, Any] | None:
    path = Path(db_path).expanduser()
    try:
        if path.is_symlink() or not path.is_file():
            return None
        files: list[dict[str, Any]] = []
        for suffix in ("", "-journal", "-wal", "-shm"):
            member = Path(f"{path}{suffix}")
            if member.is_symlink():
                return None
            if not member.exists():
                files.append({"file": member.name, "state": "absent"})
                continue
            if not member.is_file():
                return None
            stat_result = member.stat()
            files.append({
                "file": member.name,
                "state": "present",
                "size_bytes": stat_result.st_size,
                "mtime_ns": stat_result.st_mtime_ns,
            })
        return {"method": "sqlite_file_set_boundary_metadata.v1", "files": files}
    except (OSError, ValueError):
        return None


def _warning_counts(value: Any) -> dict[str, int]:
    if not isinstance(value, dict):
        return {}
    counts: dict[str, int] = {}
    for key, raw_count in value.items():
        token = str(key).strip()
        if not token:
            continue
        try:
            count = int(raw_count)
        except (TypeError, ValueError):
            continue
        if count > 0:
            counts[token] = count
    return dict(sorted(counts.items()))


def _warning_unique_count(summary: dict[str, Any], warning_counts: dict[str, int]) -> int:
    parsed = _optional_int(summary.get("warning_unique_count"))
    if parsed is None:
        return len(warning_counts)
    return parsed if parsed >= 0 else len(warning_counts)


def _top_warning_counts(warning_counts: dict[str, int], *, limit: int = 10) -> list[dict[str, int | str]]:
    rows: list[dict[str, int | str]] = [
        {"warning": token, "count": count}
        for token, count in warning_counts.items()
        if token and count > 0
    ]
    return sorted(rows, key=lambda item: (-int(item["count"]), str(item["warning"])))[:limit]


def _advisory_unique_count(summary: dict[str, Any], advisory_counts: dict[str, int]) -> int:
    parsed = _optional_int(summary.get("advisory_unique_count"))
    if parsed is None:
        return len(advisory_counts)
    return parsed if parsed >= 0 else len(advisory_counts)


def _top_advisory_counts(advisory_counts: dict[str, int], *, limit: int = 10) -> list[dict[str, int | str]]:
    rows: list[dict[str, int | str]] = [
        {"advisory": token, "count": count}
        for token, count in advisory_counts.items()
        if token and count > 0
    ]
    return sorted(rows, key=lambda item: (-int(item["count"]), str(item["advisory"])))[:limit]


def _optional_int(value: Any) -> int | None:
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def _process_output_text(value: Any) -> str:
    """Normalize subprocess output for bounded logging and JSON parsing."""

    if value is None:
        return ""
    if isinstance(value, bytes):
        return value.decode("utf-8", errors="replace")
    return str(value)


def _persist_log(log_path: Path, text: str, *, failure_token: str) -> str | None:
    """Persist output without letting an audit-log collision crash the wrapper."""

    try:
        log_path.write_text(text, encoding="utf-8")
    except OSError as exc:
        return f"{failure_token}:{type(exc).__name__}"
    return None


def _utc_now() -> datetime:
    """Return the current aware UTC clock for child/artifact binding."""

    return datetime.now(timezone.utc)


def _sha256_text(value: bytes) -> str:
    return "sha256:" + hashlib.sha256(value).hexdigest()


def _canonical_exit_effectiveness_json(payload: dict[str, Any]) -> bytes:
    return json.dumps(
        payload,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    ).encode("utf-8")


def _verify_exit_effectiveness_artifact(
    *,
    receipt: dict[str, Any],
    requested_output_path: Path,
    child_started_at: datetime,
    child_completed_at: datetime,
) -> tuple[Path, str]:
    """Verify the exact create-only artifact returned by the producer."""

    requested_path = Path(os.path.abspath(requested_output_path))
    artifact_root = requested_path.parent
    expected_date_key = requested_path.stem
    if (
        requested_path.suffix != ".json"
        or not re.fullmatch(r"\d{8}", expected_date_key)
        or artifact_root.name != "exit_effectiveness"
    ):
        raise ValueError("exit_effectiveness_requested_path_shape_invalid")

    as_of_date = receipt.get("as_of_date")
    try:
        expected_business_date = child_started_at.astimezone(TAIPEI).date()
        parsed_as_of_date = datetime.strptime(str(as_of_date), "%Y-%m-%d").date()
    except (TypeError, ValueError) as exc:
        raise ValueError("exit_effectiveness_as_of_date_invalid") from exc
    if (
        parsed_as_of_date.isoformat() != as_of_date
        or parsed_as_of_date != expected_business_date
        or parsed_as_of_date.strftime("%Y%m%d") != expected_date_key
    ):
        raise ValueError("exit_effectiveness_as_of_date_mismatch")

    generated_at_value = receipt.get("generated_at")
    if not isinstance(generated_at_value, str) or not generated_at_value.strip():
        raise ValueError("exit_effectiveness_generated_at_missing")
    try:
        generated_at = datetime.fromisoformat(
            generated_at_value.replace("Z", "+00:00")
        )
    except ValueError as exc:
        raise ValueError("exit_effectiveness_generated_at_invalid") from exc
    if generated_at.tzinfo is None or generated_at.utcoffset() is None:
        raise ValueError("exit_effectiveness_generated_at_naive")
    generated_at_utc = generated_at.astimezone(timezone.utc)
    if generated_at.utcoffset() != timedelta(0):
        raise ValueError("exit_effectiveness_generated_at_not_utc")
    if (
        generated_at_utc < child_started_at - timedelta(seconds=2)
        or generated_at_utc > child_completed_at + timedelta(seconds=2)
    ):
        raise ValueError("exit_effectiveness_generated_at_outside_child_run")

    if receipt.get("schema_version") != EXIT_EFFECTIVENESS_SCHEMA_VERSION:
        raise ValueError("exit_effectiveness_schema_version_invalid")
    if receipt.get("policy_id") != EXIT_EFFECTIVENESS_POLICY_ID:
        raise ValueError("exit_effectiveness_policy_id_invalid")
    for field_name in (
        "policy_hash",
        "transition_policy_hash",
        "evidence_hash",
        "artifact_file_sha256",
    ):
        value = receipt.get(field_name)
        if not isinstance(value, str) or not _SHA256_RE.fullmatch(value):
            raise ValueError(f"exit_effectiveness_{field_name}_invalid")
    if receipt.get("artifact_write_status") not in {"inserted", "reused"}:
        raise ValueError("exit_effectiveness_artifact_write_status_invalid")
    horizon = receipt.get("horizon_trading_days")
    if (
        isinstance(horizon, bool)
        or not isinstance(horizon, int)
        or horizon != DEFAULT_EXIT_HORIZON_TRADING_DAYS
    ):
        raise ValueError("exit_effectiveness_horizon_invalid")
    for field_name, expected in (
        ("research_only", True),
        ("formal_credit", False),
        ("investment_effectiveness_claim", False),
        ("auto_exit_allowed", False),
        ("broker_order_allowed", False),
        ("historical_backfill", False),
    ):
        if receipt.get(field_name) is not expected:
            raise ValueError(f"exit_effectiveness_{field_name}_invalid")

    status_value = receipt.get("status")
    if status_value not in {"passed", "degraded", "blocked"}:
        raise ValueError("exit_effectiveness_status_invalid")
    observations = receipt.get("observations")
    report = receipt.get("report")
    if not isinstance(observations, list) or not isinstance(report, dict):
        raise ValueError("exit_effectiveness_body_shape_invalid")

    artifact_path_value = receipt.get("artifact_path")
    if not isinstance(artifact_path_value, str) or not artifact_path_value.strip():
        raise ValueError("exit_effectiveness_artifact_path_missing")
    artifact_path = Path(artifact_path_value)
    if (
        not artifact_path.is_absolute()
        or any(part in {".", ".."} for part in artifact_path.parts)
        or os.path.normcase(str(artifact_path.parent))
        != os.path.normcase(str(artifact_root))
    ):
        raise ValueError("exit_effectiveness_artifact_path_outside_root")
    if artifact_path.name != requested_path.name:
        suffix_match = _EXIT_EFFECTIVENESS_SUFFIX_RE.fullmatch(artifact_path.name)
        if suffix_match is None or suffix_match.group("date") != expected_date_key:
            raise ValueError("exit_effectiveness_artifact_filename_invalid")
        if suffix_match.group("digest") != receipt["artifact_file_sha256"][7:23]:
            raise ValueError("exit_effectiveness_artifact_suffix_mismatch")

    artifact_bytes = _read_regular_file_no_follow(
        artifact_path,
        artifact_root,
        max_bytes=EXIT_EFFECTIVENESS_ARTIFACT_MAX_BYTES,
    )
    if _sha256_text(artifact_bytes) != receipt["artifact_file_sha256"]:
        raise ValueError("exit_effectiveness_artifact_file_sha256_mismatch")
    try:
        artifact_payload = json.loads(artifact_bytes.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ValueError("exit_effectiveness_artifact_json_invalid") from exc
    if not isinstance(artifact_payload, dict):
        raise ValueError("exit_effectiveness_artifact_not_object")

    stdout_body = dict(receipt)
    for stdout_only_field in (
        "artifact_path",
        "artifact_write_status",
        "artifact_file_sha256",
    ):
        stdout_body.pop(stdout_only_field, None)
    expected_artifact_bytes = _canonical_exit_effectiveness_json(stdout_body) + b"\n"
    if artifact_payload != stdout_body or artifact_bytes != expected_artifact_bytes:
        raise ValueError("exit_effectiveness_artifact_body_stdout_mismatch")

    body_for_hash = dict(artifact_payload)
    body_for_hash.pop("evidence_hash", None)
    if _sha256_text(_canonical_exit_effectiveness_json(body_for_hash)) != receipt[
        "evidence_hash"
    ]:
        raise ValueError("exit_effectiveness_evidence_hash_mismatch")
    return artifact_path, receipt["artifact_file_sha256"]


def _exit_effectiveness_blocked_receipt(
    *,
    command: list[str],
    output_path: Path,
    log_path: Path,
    reason: str,
    return_code: int | None,
    log_write_error: str | None = None,
) -> dict[str, Any]:
    receipt = {
        "status": "blocked",
        "blocked": True,
        "blockers": [reason],
        "research_only": True,
        "formal_credit": False,
        "auto_exit_allowed": False,
        "broker_order_allowed": False,
        "historical_backfill": False,
        "artifact_path": None,
        "requested_artifact_path": str(output_path),
        "actual_artifact_path": None,
        "artifact_identity_status": "unverified",
        "artifact_file_sha256": None,
        "log_path": str(log_path),
        "command": command,
        "child_return_code": return_code,
        "timeout_seconds": EXIT_EFFECTIVENESS_TIMEOUT_SECONDS,
    }
    if log_write_error is not None:
        receipt["log_write_error"] = log_write_error
    return receipt


def _run_exit_effectiveness_child(
    *,
    transition_db: Path,
    paper_ledger_db: Path,
    market_db: Path,
    calendar_cache: Path,
    temporary_closure_cache: Path | None,
    output_path: Path,
    log_path: Path,
) -> dict[str, Any]:
    """Run the research-only exit producer with a bounded subprocess.

    The public child CLI intentionally has no historical as-of argument.  It
    derives its date from its own real UTC clock, so this caller never grants
    a prior date credit or falls back to a stale artifact after a failure.
    """

    command = [
        sys.executable,
        "scripts/run_exit_effectiveness_daily.py",
        "--transition-db",
        str(transition_db),
        "--paper-ledger-db",
        str(paper_ledger_db),
        "--market-db",
        str(market_db),
        "--calendar-cache",
        str(calendar_cache),
        "--output",
        str(output_path),
        "--horizon-trading-days",
        str(DEFAULT_EXIT_HORIZON_TRADING_DAYS),
    ]
    if temporary_closure_cache is not None:
        command.extend(("--temporary-closure-cache", str(temporary_closure_cache)))

    completed_stdout = ""
    child_started_at = _utc_now()
    try:
        completed = subprocess.run(
            command,
            check=False,
            text=True,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            cwd=str(REPO_ROOT),
            timeout=EXIT_EFFECTIVENESS_TIMEOUT_SECONDS,
        )
    except subprocess.TimeoutExpired as exc:
        completed_stdout = _process_output_text(getattr(exc, "stdout", None))
        log_write_error = _persist_log(
            log_path,
            completed_stdout,
            failure_token="exit_effectiveness_log_write_failed",
        )
        return _exit_effectiveness_blocked_receipt(
            command=command,
            output_path=output_path,
            log_path=log_path,
            reason="exit_effectiveness_child_timeout",
            return_code=None,
            log_write_error=log_write_error,
        )
    except OSError as exc:
        completed_stdout = _process_output_text(getattr(exc, "stdout", None))
        log_write_error = _persist_log(
            log_path,
            completed_stdout,
            failure_token="exit_effectiveness_log_write_failed",
        )
        return _exit_effectiveness_blocked_receipt(
            command=command,
            output_path=output_path,
            log_path=log_path,
            reason=f"exit_effectiveness_child_oserror:{type(exc).__name__}",
            return_code=None,
            log_write_error=log_write_error,
        )

    completed_stdout = _process_output_text(getattr(completed, "stdout", None))
    child_completed_at = _utc_now()
    log_write_error = _persist_log(
        log_path,
        completed_stdout,
        failure_token="exit_effectiveness_log_write_failed",
    )
    if log_write_error is not None:
        return _exit_effectiveness_blocked_receipt(
            command=command,
            output_path=output_path,
            log_path=log_path,
            reason=log_write_error,
            return_code=int(completed.returncode),
            log_write_error=log_write_error,
        )
    receipt = _extract_json_object(completed_stdout)
    if receipt is None:
        return _exit_effectiveness_blocked_receipt(
            command=command,
            output_path=output_path,
            log_path=log_path,
            reason="exit_effectiveness_child_json_missing",
            return_code=int(completed.returncode),
        )

    child_status = str(receipt.get("status") or "unknown").strip().lower()
    blockers_value = receipt.get("blockers")
    blockers = (
        [str(item) for item in blockers_value if str(item).strip()]
        if isinstance(blockers_value, list)
        else []
    )
    child_return_code = int(completed.returncode)
    blocked = child_return_code != 0 or child_status not in {"passed", "degraded"}
    if child_return_code != 0 and not blockers:
        blockers.append(f"exit_effectiveness_child_returncode:{child_return_code}")
    if child_status not in {"passed", "degraded"} and not blockers:
        blockers.append(f"exit_effectiveness_child_status:{child_status}")
    verified_artifact_path: Path | None = None
    verified_artifact_hash: str | None = None
    artifact_identity_status = "unknown_legacy"
    try:
        verified_artifact_path, verified_artifact_hash = (
            _verify_exit_effectiveness_artifact(
                receipt=receipt,
                requested_output_path=output_path,
                child_started_at=child_started_at,
                child_completed_at=child_completed_at,
            )
        )
        artifact_identity_status = "verified"
    except Exception as exc:  # noqa: BLE001 - child success needs exact artifact proof
        artifact_identity_status = (
            "unknown_legacy"
            if "schema_version" not in receipt
            and "artifact_path" not in receipt
            and "artifact_file_sha256" not in receipt
            else "invalid"
        )
        artifact_blocker = (
            f"exit_effectiveness_artifact_unverified:{type(exc).__name__}:{exc}"
        )
        if artifact_blocker not in blockers:
            blockers.append(artifact_blocker)
        blocked = True
    return {
        "status": "blocked" if blocked else child_status,
        "blocked": blocked,
        "blockers": blockers,
        "research_only": bool(receipt.get("research_only", True)),
        "historical_backfill": bool(receipt.get("historical_backfill", False)),
        "artifact_path": (
            None if verified_artifact_path is None else str(verified_artifact_path)
        ),
        "requested_artifact_path": str(output_path),
        "actual_artifact_path": (
            None if verified_artifact_path is None else str(verified_artifact_path)
        ),
        "artifact_identity_status": artifact_identity_status,
        "artifact_file_sha256": verified_artifact_hash,
        "log_path": str(log_path),
        "command": command,
        "child_return_code": child_return_code,
        "timeout_seconds": EXIT_EFFECTIVENESS_TIMEOUT_SECONDS,
        "receipt": {
            **receipt,
            "artifact_path": (
                None if verified_artifact_path is None else str(verified_artifact_path)
            ),
            "artifact_file_sha256": verified_artifact_hash,
            "artifact_identity_status": artifact_identity_status,
        },
        "producer_receipt": receipt,
    }


def _scheduled_status(
    *,
    return_code: int,
    freshness_status: str,
    pipeline_summary: dict[str, Any] | None,
) -> str:
    if return_code != 0 or freshness_status == "failed":
        return "failed"
    if not pipeline_summary:
        return "degraded"

    pipeline_status = str(pipeline_summary.get("overall_status") or "unknown")
    errors_count = int(pipeline_summary.get("errors_count") or 0)
    warnings_count = int(pipeline_summary.get("warnings_count") or 0)
    blocking_gaps = list(pipeline_summary.get("blocking_gaps") or [])
    if pipeline_status == "failed" or errors_count > 0:
        return "failed"
    if freshness_status == "passed" and pipeline_status == "ready_with_advisories" and not blocking_gaps:
        return "ready_with_advisories"
    if (
        freshness_status != "passed"
        or pipeline_status != "ready"
        or warnings_count > 0
        or blocking_gaps
    ):
        return "degraded"
    return "passed"


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Scheduled evidence pipeline dry-run wrapper.")
    parser.add_argument("--data-root", required=True)
    parser.add_argument("--output-root", required=True)
    parser.add_argument(
        "--recommendation-source-root",
        type=Path,
        help="read-only canonical output root for recommendation/freshness artifacts; defaults to --output-root",
    )
    parser.add_argument(
        "--watchlist-source-root",
        type=Path,
        help=(
            "read-only root containing the manual watchlist/default.json; "
            "copies and hash-verifies it inside the isolated --output-root"
        ),
    )
    parser.add_argument("--db-path", required=True)
    parser.add_argument("--sources", default="all")
    parser.add_argument("--validation-decision-date", help="Controlled read-only replay of an existing bound scheduled result; never changes its clocks")
    parser.add_argument("--status-path", type=Path, help="Controlled validation status path; production defaults unchanged")
    parser.add_argument(
        "--bind-scheduled-recommendation", action="store_true",
        help="require the same-day saved canonical scheduled snapshot and pass its exact result ID",
    )
    parser.add_argument(
        "--paper-evidence-operation-root",
        help="isolated repository output root containing Paper snapshot state",
    )
    parser.add_argument(
        "--paper-evidence-source-root",
        type=Path,
        help="read-only Paper state/status source root; controlled replays require this explicit binding",
    )
    parser.add_argument(
        "--paper-evidence-ledger-db",
        help="Paper trade ledger SQLite used to prove cross-date position continuity",
    )
    parser.add_argument(
        "--paper-evidence-health-status-path",
        help="Paper preopen status receipt used by the daily health refresh",
    )
    parser.add_argument(
        "--paper-evidence-health-baseline",
        help="position-health baseline JSON consumed read-only by evidence",
    )
    parser.add_argument("--paper-evidence-status-path")
    parser.add_argument(
        "--refresh-paper-health",
        action="store_true",
        help="refresh the derived Paper position-health baseline before evidence capture",
    )
    parser.add_argument(
        "--evaluate-position-health-transition",
        action="store_true",
        help="evaluate the refreshed health baseline into isolated proposal-only output",
    )
    parser.add_argument(
        "--paper-health-thesis-registry",
        help="derived append-only human thesis registry JSON",
    )
    parser.add_argument(
        "--paper-health-forward-binding",
        help=(
            "optional verified forward candidate-to-Paper-entry binding JSON; "
            "consumed as lineage provenance only"
        ),
    )
    parser.add_argument(
        "--bind-forward-thesis",
        action="store_true",
        help="automatically bind current-baseline candidate packets to verified Paper entries",
    )
    parser.add_argument(
        "--forward-candidate-root",
        help="repository-isolated forward candidate root used by the daily binder",
    )
    parser.add_argument(
        "--forward-paper-candidate-root",
        help="repository-isolated Paper candidate root scanned by the daily binder",
    )
    parser.add_argument(
        "--paper-health-condition-source",
        help="hash-bound PIT condition source JSON",
    )
    parser.add_argument(
        "--paper-health-metrics-source",
        help="hash-bound Decimal metric source JSON",
    )
    parser.add_argument(
        "--paper-health-policy-source",
        help=(
            "verified Formal machine Rule source status JSON; carries the "
            "frozen policy identity without creating a position thesis"
        ),
    )
    parser.add_argument(
        "--produce-position-health-sources",
        action="store_true",
        help=(
            "read the verified daily market source and create isolated PIT "
            "condition/Decimal metric artifacts before transition evaluation"
        ),
    )
    parser.add_argument(
        "--paper-health-source-output",
        help="isolated output directory for generated condition/metric artifacts",
    )
    parser.add_argument(
        "--paper-health-quick-status-path",
        help="data-update quick status JSON used by the generated sources",
    )
    parser.add_argument(
        "--paper-health-freshness-status-path",
        help="data-freshness status JSON used by the generated sources",
    )
    parser.add_argument(
        "--paper-health-calendar-cache",
        help="verified offline official calendar cache directory",
    )
    parser.add_argument(
        "--paper-health-temporary-closure-cache",
        help="verified official temporary-closure cache directory",
    )
    parser.add_argument(
        "--paper-health-calendar-db",
        help="optional read-only market DB fallback path",
    )
    parser.add_argument(
        "--paper-health-calendar-start-date",
        help="optional YYYY-MM-DD calendar range start",
    )
    parser.add_argument(
        "--run-exit-effectiveness",
        action="store_true",
        help=(
            "run the bounded research-only exit effectiveness child after the "
            "position-health transition proposal"
        ),
    )
    parser.add_argument("--dry-run", action="store_true", help="Required marker for scheduled dry-run mode.")
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    if not args.dry_run:
        raise SystemExit("scheduled evidence wrapper requires --dry-run")
    output_root = Path(args.output_root)
    recommendation_source_root = args.recommendation_source_root or output_root
    try:
        watchlist_source = _prepare_watchlist_source(args.watchlist_source_root, output_root)
    except (OSError, ValueError, ExecutionArtifactIntegrityError) as error:
        parser.error(f"手動 Watchlist 唯讀接線失敗：{error}")
    if args.validation_decision_date:
        source_resolved = recommendation_source_root.resolve()
        output_resolved = output_root.resolve()
        if source_resolved != output_resolved and (
            source_resolved in output_resolved.parents or output_resolved in source_resolved.parents
        ):
            raise ValueError("controlled replay source and output roots must be disjoint")
        if args.paper_evidence_source_root is not None:
            paper_source_resolved = args.paper_evidence_source_root.resolve()
            if paper_source_resolved == output_resolved or paper_source_resolved in output_resolved.parents or output_resolved in paper_source_resolved.parents:
                raise ValueError("controlled replay Paper source and output roots must be disjoint")
    run_root = output_root / "scheduled" / "evidence_pipeline_dry_run"
    report_root = run_root / "reports"
    run_root.mkdir(parents=True, exist_ok=True)
    report_root.mkdir(parents=True, exist_ok=True)

    run_now = scheduled_now()
    run_id = f"evidence-{run_now.strftime('%Y%m%dT%H%M%S%f')}-{uuid4().hex}"
    started_at = run_now.isoformat(timespec="microseconds")
    producer_code_version = code_version(Path(__file__))
    decision_date = run_now.astimezone(TAIPEI).date().isoformat()
    if args.validation_decision_date:
        replay_date = date.fromisoformat(args.validation_decision_date)
        if not args.bind_scheduled_recommendation or args.status_path is None or replay_date > run_now.astimezone(TAIPEI).date():
            raise ValueError("controlled replay requires exact binding, separate status and nonfuture date")
        decision_date = replay_date.isoformat()
    today_key = decision_date.replace("-", "")
    run_stamp = run_now.strftime("%Y%m%d_%H%M%S_%f")
    status_path = args.status_path or (run_root / "latest_status.json")
    if args.validation_decision_date and args.recommendation_source_root is not None:
        output_resolved = output_root.resolve()
        status_resolved = status_path.resolve()
        if status_resolved != output_resolved and output_resolved not in status_resolved.parents:
            raise ValueError("controlled replay status path must stay inside output root")
    status_path.parent.mkdir(parents=True, exist_ok=True)
    log_path = run_root / f"{run_stamp}_evidence_pipeline_dry_run.log"
    artifact_output_root = (
        status_path.parent / "controlled_runs" / run_stamp
        if args.validation_decision_date else output_root
    )
    if args.status_path is not None:
        report_root = status_path.parent / "reports"
        report_root.mkdir(parents=True, exist_ok=True)
    report_path = report_root / f"{today_key}_{run_stamp}_evidence_pipeline_dry_run.md"
    freshness_status_path = recommendation_source_root / "scheduled" / "data_freshness" / "latest_status.json"
    recommendation_binding = None
    if args.bind_scheduled_recommendation:
        try:
            recommendation_binding = _scheduled_recommendation_binding(
                output_root,
                decision_date=decision_date,
                observed_at=run_now,
                recommendation_source_root=recommendation_source_root,
            )
        except Exception as error:  # noqa: BLE001 - 不退回猜測 latest 或舊快照
            upstream_not_ready = isinstance(error, ValueError) and str(error) in {
                f"scheduled_recommendation_status_not_passed:{value}"
                for value in ("blocked", "degraded", "partial", "failed")
            }
            payload = {
                "schema_version": "baldr-evidence-pipeline-terminal-receipt.v1",
                "task": "baldr-evidence-pipeline-dry-run-daily", "status": "failed",
                "run_id": run_id, "started_at": started_at,
                "completed_at": scheduled_now().isoformat(timespec="microseconds"),
                "code_version": producer_code_version,
                "decision_date": decision_date, "checked_at": run_now.isoformat(),
                "dry_run": True, "confirm": False, "writes_evidence_db": False,
                "production_scheduler_allowed": False, "manual_action_required": False, "engineering_action_required": not upstream_not_ready,
                "dependency_readiness_status": "blocked" if upstream_not_ready else "unknown",
                "financial_qualification_status": "unknown",
                "blockers": ["scheduled_recommendation_not_ready"] if upstream_not_ready else [],
                "exit_code": 2, "pipeline_summary_available": False,
                "pipeline_execution_started": False,
                "recommendation_binding_error": f"{type(error).__name__}:{error}",
                "watchlist_source": watchlist_source,
            }
            try:
                payload["terminal_receipt"] = write_terminal_receipt(
                    status_path.parent / "receipts" / f"{run_id}.json", payload,
                    receipt_root=status_path.parent,
                )
            except Exception as receipt_error:  # noqa: BLE001 - 可觀測收據失敗須明示
                payload["terminal_receipt_error"] = (
                    f"terminal_receipt_write_failed:{type(receipt_error).__name__}:{receipt_error}"
                )
                payload["status"] = "failed"
                payload["exit_code"] = 2
                payload["engineering_action_required"] = True
            status_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
            print(json.dumps(payload, ensure_ascii=True, sort_keys=True))
            return 2
    paper_operation_root = Path(
        args.paper_evidence_operation_root
        or (
            artifact_output_root / "paper_execution_eod_replay"
            if args.validation_decision_date and args.recommendation_source_root is not None
            else REPO_ROOT / "output" / "paper_execution_eod_replay"
        )
    )
    if args.validation_decision_date and args.recommendation_source_root is not None:
        scratch_resolved = output_root.resolve()
        paper_resolved = paper_operation_root.resolve()
        if paper_resolved != scratch_resolved and scratch_resolved not in paper_resolved.parents:
            raise ValueError("controlled replay Paper operation root must stay inside output root")
    paper_health_baseline = Path(
        args.paper_evidence_health_baseline
        or (
            recommendation_source_root / "position_health" / "latest.json"
            if args.refresh_paper_health
            else recommendation_source_root / "position_health" / "baseline_20260712.json"
        )
    )
    paper_status_path = (
        Path(args.paper_evidence_status_path)
        if args.paper_evidence_status_path
        else paper_operation_root / "scheduled" / "paper_portfolio_isolated" / "latest_status.json"
    )
    paper_ledger_path = Path(
        args.paper_evidence_ledger_db
        or paper_operation_root / "paper_trade_ledger.sqlite"
    )
    paper_health_status_path = Path(
        args.paper_evidence_health_status_path
        or paper_operation_root
        / "scheduled"
        / "paper_portfolio_isolated"
        / "latest_status.json"
    )
    controlled_scratch_root = output_root.resolve()
    if args.validation_decision_date and args.recommendation_source_root is not None:
        controlled_write_paths = []
        if args.refresh_paper_health and args.paper_evidence_health_status_path:
            controlled_write_paths.append(Path(args.paper_evidence_health_status_path))
        if args.evaluate_position_health_transition and args.paper_health_thesis_registry:
            controlled_write_paths.append(Path(args.paper_health_thesis_registry))
        if args.produce_position_health_sources and args.paper_health_source_output:
            controlled_write_paths.append(Path(args.paper_health_source_output))
        if args.bind_forward_thesis:
            if args.forward_candidate_root:
                controlled_write_paths.append(Path(args.forward_candidate_root))
            if args.forward_paper_candidate_root:
                controlled_write_paths.append(Path(args.forward_paper_candidate_root))
        for candidate in controlled_write_paths:
            resolved = candidate.resolve()
            if resolved != controlled_scratch_root and controlled_scratch_root not in resolved.parents:
                raise ValueError("controlled replay write paths must stay inside output root")
    forward_candidate_root = Path(
        args.forward_candidate_root
        or REPO_ROOT / "output" / "forward_position_thesis"
    )
    forward_paper_candidate_root = Path(
        args.forward_paper_candidate_root
        or paper_operation_root / "candidates"
    )
    effective_forward_binding_path: str | Path | None = (
        args.paper_health_forward_binding
        if args.paper_health_forward_binding
        else (
            forward_candidate_root / "bindings"
            if args.bind_forward_thesis
            else None
        )
    )

    paper_health_refresh: dict[str, Any] | None = None
    if args.refresh_paper_health:
        previous_baseline = paper_health_baseline
        health_output_dir = (
            artifact_output_root / "position_health"
            if args.validation_decision_date else paper_health_baseline.parent
        )
        if not previous_baseline.is_file():
            previous_baseline = health_output_dir / "latest.json"
        try:
            paper_health_refresh = PositionHealthDailyRefreshService(
                state_db_path=paper_operation_root / "paper_portfolio" / "paper_portfolio.sqlite",
                status_path=paper_health_status_path,
                ledger_db_path=paper_ledger_path,
                coverage_status_path=paper_health_status_path,
                position_identity_provider=PaperPositionIdentityProvider(
                    state_db_path=paper_operation_root / "paper_portfolio" / "paper_portfolio.sqlite",
                    ledger_db_path=paper_ledger_path,
                    coverage_status_path=paper_health_status_path,
                ),
            ).refresh(
                as_of_date=date.fromisoformat(decision_date),
                output_dir=health_output_dir,
                previous_baseline_path=previous_baseline,
                observed_at=run_now,
            )
        except Exception as exc:  # noqa: BLE001
            paper_health_refresh = {
                "status": "blocked",
                "blockers": [f"paper_health_refresh_unhandled:{type(exc).__name__}"],
                "warnings": [str(exc)],
                "latest_path": str(health_output_dir / "latest.json"),
            }
        if paper_health_refresh.get("status") not in {"passed", "reused"}:
            # Do not let a stale prior baseline look current after a failed
            # refresh.  The missing path makes the downstream source return
            # explicit unknown/MISSING and keeps readiness fail-closed.
            paper_health_baseline = run_root / f".paper_health_unavailable_{today_key}.json"
        else:
            baseline_path = paper_health_refresh.get("baseline_path")
            if isinstance(baseline_path, str) and baseline_path.strip():
                # 封存見證綁定日期版基準的原始 bytes 與檔名。
                paper_health_baseline = Path(baseline_path)
            else:
                paper_health_baseline = run_root / f".paper_health_unavailable_{today_key}.json"

    forward_binding: dict[str, Any] | None = None
    if args.bind_forward_thesis:
        if paper_health_refresh is None or paper_health_refresh.get("status") not in {
            "passed",
            "reused",
        }:
            forward_binding = {
                "status": "blocked",
                "candidate_root": str(forward_candidate_root),
                "paper_candidate_root": str(forward_paper_candidate_root),
                "candidate_count": 0,
                "bound_count": 0,
                "awaiting_count": 0,
                "blocked_count": 1,
                "results": [],
                "warnings": [],
                "blockers": ["forward_daily_binding_health_baseline_unavailable"],
            }
        else:
            forward_binding = bind_available_candidates(
                candidate_root=forward_candidate_root,
                baseline_path=paper_health_baseline,
                paper_candidate_root=forward_paper_candidate_root,
            )

    paper_health_source: dict[str, Any] | None = None
    generated_condition_source: str | None = None
    generated_metrics_source: str | None = None
    if args.produce_position_health_sources:
        source_output = Path(
            args.paper_health_source_output
            or artifact_output_root / "position_health_sources"
        )
        quick_status_path = Path(
            args.paper_health_quick_status_path
            or recommendation_source_root / "scheduled" / "data_update_quick" / "latest_status.json"
        )
        source_freshness_path = Path(
            args.paper_health_freshness_status_path
            or recommendation_source_root / "scheduled" / "data_freshness" / "latest_status.json"
        )
        try:
            paper_health_source = PositionHealthMarketSourceProducer(
                market_db_path=args.db_path,
                quick_status_path=quick_status_path,
                freshness_status_path=source_freshness_path,
                calendar_cache_path=(args.paper_health_calendar_cache or paper_operation_root / "calendar_cache"),
                temporary_closure_path=args.paper_health_temporary_closure_cache,
            ).produce(
                baseline_path=paper_health_baseline,
                output_dir=source_output,
                decision_date=decision_date,
            )
            generated_condition_source = str(
                paper_health_source.get("condition_source_path") or ""
            ) or None
            generated_metrics_source = str(
                paper_health_source.get("metrics_source_path") or ""
            ) or None
        except Exception as exc:  # noqa: BLE001
            paper_health_source = {
                "status": "blocked",
                "blockers": [
                    f"position_health_market_source_unhandled:{type(exc).__name__}:{exc}"
                ],
                "warnings": [],
                "output_dir": str(source_output),
                "quick_status_path": str(quick_status_path),
                "freshness_status_path": str(source_freshness_path),
            }
            # Do not let a stale source path from a prior day be consumed when
            # the current source read failed.  The transition provider will
            # report explicit missing/unknown inputs instead.
            generated_condition_source = str(
                run_root / f".position_health_condition_unavailable_{today_key}.json"
            )
            generated_metrics_source = str(
                run_root / f".position_health_metrics_unavailable_{today_key}.json"
            )

    condition_source_for_evaluation = (
        args.paper_health_condition_source or generated_condition_source
    )
    metrics_source_for_evaluation = (
        args.paper_health_metrics_source or generated_metrics_source
    )

    # A natural source capture owns the effective health decision clock.  The
    # source provider records its real read completion; using it here keeps
    # the evaluator from consuming a market artifact as though it existed at
    # the wrapper's earlier startup timestamp.  A blocked/fake source falls
    # back to the wrapper clock so the failure remains explicit in the
    # evaluator result.
    position_health_observed_at: datetime | str = run_now
    if paper_health_source is not None and paper_health_source.get("status") != "blocked":
        captured_at = paper_health_source.get("market_capture_completed_at")
        if isinstance(captured_at, str) and captured_at.strip():
            position_health_observed_at = captured_at

    position_health_transition: dict[str, Any] | None = None
    position_health_transition_output: Path | None = None
    if args.evaluate_position_health_transition:
        position_health_transition_output = artifact_output_root / "position_health_transition"
        try:
            position_health_transition = evaluate_baseline_file(
                baseline_path=paper_health_baseline,
                output_dir=position_health_transition_output,
                observed_at=position_health_observed_at,
                decision_date=decision_date,
                transition_repository_path=(
                    position_health_transition_output
                    / POSITION_HEALTH_TRANSITION_DB_FILENAME
                ),
                thesis_registry_path=args.paper_health_thesis_registry,
                forward_binding_path=effective_forward_binding_path,
                condition_source_path=condition_source_for_evaluation,
                metrics_source_path=metrics_source_for_evaluation,
                policy_source_path=args.paper_health_policy_source,
                calendar_cache_path=(
                    args.paper_health_calendar_cache
                    or paper_operation_root / "calendar_cache"
                ),
                temporary_closure_path=args.paper_health_temporary_closure_cache,
                calendar_db_path=args.paper_health_calendar_db,
                calendar_start_date=args.paper_health_calendar_start_date,
            )
        except Exception as exc:  # noqa: BLE001
            position_health_transition = {
                "status": "blocked",
                "blockers": [
                    f"position_health_transition_unhandled:{type(exc).__name__}"
                ],
                "warnings": [str(exc)],
            }

    exit_effectiveness: dict[str, Any] | None = None
    exit_effectiveness_output: Path | None = None
    exit_effectiveness_log: Path | None = None
    exit_effectiveness_requested_as_of_date: str | None = None
    if args.run_exit_effectiveness:
        effective_transition_output = (
            position_health_transition_output
            or artifact_output_root / "position_health_transition"
        )
        exit_effectiveness_requested_as_of_date = (
            _utc_now()
            .astimezone(timezone.utc)
            .astimezone(TAIPEI)
            .date()
            .isoformat()
        )
        exit_effectiveness_output = (
            artifact_output_root
            / "exit_effectiveness"
            / f"{exit_effectiveness_requested_as_of_date.replace('-', '')}.json"
        )
        exit_effectiveness_log = run_root / f"{run_stamp}_exit_effectiveness.log"
        exit_calendar_cache = Path(
            args.paper_health_calendar_cache
            or paper_operation_root / "calendar_cache"
        )
        exit_temporary_closure_cache = (
            Path(args.paper_health_temporary_closure_cache)
            if args.paper_health_temporary_closure_cache
            else None
        )
        exit_effectiveness = _run_exit_effectiveness_child(
            transition_db=(
                effective_transition_output / POSITION_HEALTH_TRANSITION_DB_FILENAME
            ),
            paper_ledger_db=paper_ledger_path,
            market_db=Path(args.db_path),
            calendar_cache=exit_calendar_cache,
            temporary_closure_cache=exit_temporary_closure_cache,
            output_path=exit_effectiveness_output,
            log_path=exit_effectiveness_log,
        )

    exit_effectiveness_producer_receipt = (
        exit_effectiveness.get("producer_receipt")
        if isinstance(exit_effectiveness, dict)
        else None
    )
    exit_effectiveness_as_of_date = (
        exit_effectiveness_producer_receipt.get("as_of_date")
        if isinstance(exit_effectiveness_producer_receipt, dict)
        and isinstance(exit_effectiveness_producer_receipt.get("as_of_date"), str)
        else None
    )
    exit_effectiveness_date_role = (
        "not_requested"
        if exit_effectiveness is None
        else "unavailable"
        if exit_effectiveness_as_of_date is None
        else "same_analysis_day"
        if exit_effectiveness_as_of_date == decision_date
        else "current_outcome_sidecar"
    )

    command = [
        sys.executable,
        str(REPO_ROOT / "scripts/run_evidence_pipeline.py"),
        "--decision-date",
        decision_date,
        "--dry-run",
        "--db-path",
        args.db_path,
        "--data-root",
        args.data_root,
        "--output-root",
        args.output_root,
        "--recommendation-source-root",
        str(recommendation_source_root),
        "--sources",
        args.sources,
        "--report-output",
        str(report_path),
        "--json-output",
    ]
    controlled_replay = args.validation_decision_date is not None
    if args.paper_evidence_source_root is not None:
        paper_source_root = args.paper_evidence_source_root.resolve()
        command.extend((
            "--paper-evidence-source-root",
            str(paper_source_root),
            "--paper-evidence-health-baseline",
            str(paper_health_baseline),
            "--paper-evidence-status-path",
            str(Path(args.paper_evidence_status_path).resolve())
            if args.paper_evidence_status_path
            else str(paper_source_root / "scheduled" / "paper_portfolio_daily" / "latest_status.json"),
        ))
    elif not controlled_replay:
        command.extend((
            "--paper-evidence-operation-root",
            str(paper_operation_root),
            "--paper-evidence-health-baseline",
            str(paper_health_baseline),
            "--paper-evidence-status-path",
            str(paper_status_path),
        ))
    if recommendation_binding is not None:
        command.extend(("--result-id", recommendation_binding["result_id"]))
    pipeline_execution_error = None
    pipeline_db_fingerprint_before = _existing_database_boundary_metadata(args.db_path)
    child_stdout_path = log_path.with_suffix(".child-stdout.log")
    try:
        with child_stdout_path.open("xb") as stream:
            completed = subprocess.run(
                command, check=False, text=True, stdout=stream,
                stderr=subprocess.STDOUT, timeout=PIPELINE_TIMEOUT_SECONDS, cwd=REPO_ROOT,
            )
    except subprocess.TimeoutExpired as error:
        pipeline_execution_error = "evidence_pipeline_child_timeout"
        completed = subprocess.CompletedProcess(command, 2, stdout=_process_output_text(error.stdout))
    except OSError as error:
        pipeline_execution_error = f"evidence_pipeline_child_launch_failed:{type(error).__name__}"
        completed = subprocess.CompletedProcess(command, 2, stdout=str(error))
    pipeline_db_fingerprint_after = _existing_database_boundary_metadata(args.db_path)
    pipeline_output = _process_output_text(completed.stdout)
    if not pipeline_output and child_stdout_path.is_file():
        try:
            captured_bytes = _read_regular_file_no_follow(child_stdout_path.resolve(), run_root.resolve(), max_bytes=16 * 1024 * 1024)
            pipeline_output = captured_bytes.decode("utf8")
        except (OSError, ValueError, UnicodeError) as error:
            pipeline_execution_error = f"evidence_pipeline_stdout_readback_failed:{type(error).__name__}"
            if completed.returncode == 0:
                completed = subprocess.CompletedProcess(command, 2, stdout="")
    pipeline_log_write_error = _persist_log(
        log_path,
        pipeline_output,
        failure_token="evidence_pipeline_log_write_failed",
    )
    pipeline_summary = _extract_json_object(pipeline_output)

    freshness_status = _read_status(freshness_status_path)
    paper_health_refresh_blocked = bool(
        paper_health_refresh is not None
        and paper_health_refresh.get("status") not in {"passed", "reused"}
    )
    paper_health_source_blocked = bool(
        paper_health_source is not None
        and paper_health_source.get("status") == "blocked"
    )
    forward_binding_blocked = bool(
        forward_binding is not None and forward_binding.get("status") == "blocked"
    )
    # A blocked pre-child health refresh is a wrapper failure even when the
    # child happens to return zero.  Keep the child's code separately for
    # diagnosis, but propagate a non-zero scheduler result so a stale
    # baseline cannot look like a successful morning run.
    wrapper_exit_code = completed.returncode
    if pipeline_summary is None and wrapper_exit_code == 0:
        wrapper_exit_code = 2
        pipeline_execution_error = "evidence_pipeline_terminal_summary_missing"
    if pipeline_summary is not None and wrapper_exit_code == 0 and (
        pipeline_summary.get("overall_status") == "failed"
        or not isinstance(pipeline_summary.get("errors_count", 0), int)
        or isinstance(pipeline_summary.get("errors_count", 0), bool)
        or pipeline_summary.get("errors_count", 0) != 0
    ):
        wrapper_exit_code = 2
        pipeline_execution_error = "evidence_pipeline_terminal_summary_failed"
    if pipeline_log_write_error is not None and wrapper_exit_code == 0:
        wrapper_exit_code = 2
    if paper_health_refresh_blocked and wrapper_exit_code == 0:
        wrapper_exit_code = 2
    if paper_health_source_blocked and wrapper_exit_code == 0:
        wrapper_exit_code = 2
    if forward_binding_blocked and wrapper_exit_code == 0:
        wrapper_exit_code = 2
    position_health_transition_blocked = bool(
        position_health_transition is not None
        and position_health_transition.get("status") == "blocked"
    )
    if position_health_transition_blocked and wrapper_exit_code == 0:
        wrapper_exit_code = 2
    exit_effectiveness_blocked = bool(
        exit_effectiveness is not None
        and exit_effectiveness.get("blocked") is True
    )
    if exit_effectiveness_blocked and wrapper_exit_code == 0:
        wrapper_exit_code = 2
    status = _scheduled_status(
        return_code=wrapper_exit_code,
        freshness_status=freshness_status,
        pipeline_summary=pipeline_summary,
    )
    if (
        position_health_transition is not None
        and position_health_transition.get("status") == "degraded"
        and status in {"passed", "ready_with_advisories"}
    ):
        status = "degraded"
    if (
        exit_effectiveness is not None
        and exit_effectiveness.get("status") == "degraded"
        and status in {"passed", "ready_with_advisories"}
    ):
        status = "degraded"

    pipeline_fields = _pipeline_status_fields(pipeline_summary)
    pipeline_actionable_warning_count = int(pipeline_fields.get("pipeline_actionable_warning_count") or 0)
    pipeline_natural_maturity_warning_count = int(
        pipeline_fields.get("pipeline_natural_maturity_warning_count") or 0
    )
    pipeline_errors_count = int(pipeline_fields.get("pipeline_errors_count") or 0)
    pipeline_blocking_gaps = list(pipeline_fields.get("pipeline_blocking_gaps") or [])
    validation_attention_required = bool(
        wrapper_exit_code != 0
        or freshness_status != "passed"
        or pipeline_summary is None
        or pipeline_errors_count > 0
        or pipeline_blocking_gaps
        or pipeline_actionable_warning_count > 0
        or paper_health_refresh_blocked
        or paper_health_source_blocked
        or forward_binding_blocked
        or (
            position_health_transition is not None
            and position_health_transition.get("status") in {"degraded", "blocked"}
        )
        or exit_effectiveness_blocked
    )
    freshness_actions = _freshness_action_classification(freshness_status_path, freshness_status)
    coverage = (pipeline_summary or {}).get("source_coverage") or {}
    user_actions = list(coverage.get("user_actions") or [])
    manual_action_required = bool(coverage.get("user_action_required") is True or (
        position_health_transition is not None and position_health_transition.get("manual_action_required") is True))
    engineering_action_required = bool(wrapper_exit_code != 0 or freshness_actions["freshness_engineering_action_required"]
        or pipeline_summary is None or pipeline_errors_count or pipeline_blocking_gaps
        or pipeline_actionable_warning_count or paper_health_refresh_blocked or paper_health_source_blocked
        or forward_binding_blocked or exit_effectiveness_blocked)
    completed_at = scheduled_now().isoformat(timespec="microseconds")
    runbook_pipeline_envelope = _runbook_pipeline_envelope(
        run_id=run_id,
        decision_date=decision_date,
        started_at=started_at,
        completed_at=completed_at,
        db_path=args.db_path,
        fingerprint_before=pipeline_db_fingerprint_before,
        fingerprint_after=pipeline_db_fingerprint_after,
        recommendation_binding=recommendation_binding,
        pipeline_execution_started=not str(pipeline_execution_error or "").startswith(
            "evidence_pipeline_child_launch_failed:"
        ),
    )
    payload = {
        "schema_version": "baldr-evidence-pipeline-terminal-receipt.v1",
        "task": "baldr-evidence-pipeline-dry-run-daily",
        "run_id": run_id,
        "started_at": started_at,
        "completed_at": completed_at,
        "code_version": producer_code_version,
        "status": status,
        "dry_run": True,
        "confirm": False,
        "writes_evidence_db": False,
        "production_scheduler_allowed": False,
        "decision_date": decision_date,
        "db_path": args.db_path,
        "freshness_status": freshness_status,
        "freshness_status_path": str(freshness_status_path),
        "report_path": str(report_path),
        "log_path": str(log_path),
        "pipeline_log_write_error": pipeline_log_write_error,
        "pipeline_execution_error": pipeline_execution_error,
        "pipeline_execution_started": not str(pipeline_execution_error or "").startswith("evidence_pipeline_child_launch_failed:"),
        "pipeline_child_stdout_path": str(child_stdout_path),
        "pipeline_command": command,
        "pipeline_stdout_bytes": len(pipeline_output.encode("utf8")),
        "pipeline_stdout_sha256": "sha256:" + hashlib.sha256(pipeline_output.encode("utf8")).hexdigest(),
        "pipeline_report_exists": report_path.is_file(),
        "pipeline_timeout_seconds": PIPELINE_TIMEOUT_SECONDS,
        "recommendation_binding": recommendation_binding,
        "watchlist_source": watchlist_source,
        "controlled_validation": args.validation_decision_date is not None,
        "paper_evidence_input": {
            "status": (
                "read_only_source_configured"
                if args.paper_evidence_source_root is not None
                else "not_configured_for_controlled_replay"
                if controlled_replay
                else "legacy_operation_root"
            ),
            "source_root": (
                str(args.paper_evidence_source_root.resolve())
                if args.paper_evidence_source_root is not None
                else None
            ),
            "read_only": True,
            "formal_credit": False,
        },
        "decision_timezone": "Asia/Taipei",
        "exit_code": wrapper_exit_code,
        "checked_at": run_now.isoformat(timespec="seconds"),
        "manual_action_required": manual_action_required,
        "user_actions": user_actions,
        "engineering_action_required": engineering_action_required,
        **freshness_actions,
        "validation_attention_required": validation_attention_required,
        "paper_research": coverage.get("paper_research"),
        "research_qualification_required": bool(position_health_transition is not None
            and position_health_transition.get("research_qualification_required") is True),
        "natural_maturity_only": bool(
            pipeline_natural_maturity_warning_count > 0 and not validation_attention_required
        ),
        "paper_health_refresh_status": (
            "not_requested"
            if paper_health_refresh is None
            else paper_health_refresh.get("status", "unknown")
        ),
        "paper_health_refresh_receipt": paper_health_refresh,
        "paper_evidence_health_baseline": str(paper_health_baseline),
        "paper_evidence_health_status_path": str(paper_health_status_path),
        "paper_evidence_ledger_db": str(paper_ledger_path),
        "paper_health_refresh_blocked": paper_health_refresh_blocked,
        "paper_health_source_status": (
            "not_requested"
            if paper_health_source is None
            else paper_health_source.get("status", "unknown")
        ),
        "paper_health_source_receipt": paper_health_source,
        "paper_health_condition_source": condition_source_for_evaluation,
        "paper_health_metrics_source": metrics_source_for_evaluation,
        "paper_health_policy_source": args.paper_health_policy_source,
        "paper_health_forward_binding": (
            None
            if effective_forward_binding_path is None
            else str(effective_forward_binding_path)
        ),
        "forward_position_thesis_binding_root": (
            None
            if effective_forward_binding_path is None
            else str(effective_forward_binding_path)
        ),
        "forward_position_thesis_binding": forward_binding,
        "forward_position_thesis_binding_blocked": forward_binding_blocked,
        "paper_health_source_blocked": paper_health_source_blocked,
        "paper_health_transition_observed_at": (
            position_health_observed_at.isoformat()
            if isinstance(position_health_observed_at, datetime)
            else position_health_observed_at
        ),
        "pipeline_exit_code": completed.returncode,
        "position_health_transition_status": (
            "not_requested"
            if position_health_transition is None
            else position_health_transition.get("status", "unknown")
        ),
        "position_health_transition_output": (
            None
            if position_health_transition_output is None
            else str(position_health_transition_output)
        ),
        "position_health_transition_evaluation": position_health_transition,
        "exit_effectiveness_status": (
            "not_requested"
            if exit_effectiveness is None
            else exit_effectiveness.get("status", "unknown")
        ),
        "exit_effectiveness_blocked": exit_effectiveness_blocked,
        "exit_effectiveness_requested_as_of_date": (
            exit_effectiveness_requested_as_of_date
        ),
        "exit_effectiveness_as_of_date": exit_effectiveness_as_of_date,
        "exit_effectiveness_date_role": exit_effectiveness_date_role,
        "exit_effectiveness_output": (
            None
            if exit_effectiveness_output is None
            else str(exit_effectiveness_output)
        ),
        "exit_effectiveness_requested_output": (
            None
            if exit_effectiveness_output is None
            else str(exit_effectiveness_output)
        ),
        "exit_effectiveness_artifact_path": (
            None
            if exit_effectiveness is None
            else exit_effectiveness.get("actual_artifact_path")
        ),
        "exit_effectiveness_artifact_identity_status": (
            "not_requested"
            if exit_effectiveness is None
            else exit_effectiveness.get("artifact_identity_status", "unknown")
        ),
        "exit_effectiveness_log": (
            None
            if exit_effectiveness_log is None
            else str(exit_effectiveness_log)
        ),
        "exit_effectiveness_receipt": exit_effectiveness,
        "runbook_pipeline_envelope": runbook_pipeline_envelope,
    }
    payload.update(pipeline_fields)
    try:
        payload["terminal_receipt"] = write_terminal_receipt(
            status_path.parent / "receipts" / f"{run_id}.json", payload,
            receipt_root=status_path.parent,
        )
    except Exception as receipt_error:  # noqa: BLE001 - 可觀測收據失敗須明示
        payload["terminal_receipt_error"] = (
            f"terminal_receipt_write_failed:{type(receipt_error).__name__}:{receipt_error}"
        )
        payload["status"] = "failed"
        payload["exit_code"] = 2
        payload["engineering_action_required"] = True
        wrapper_exit_code = 2
    status_text = json.dumps(payload, ensure_ascii=False, sort_keys=True, indent=2)
    stdout_text = json.dumps(payload, ensure_ascii=True, sort_keys=True, indent=2)
    status_path.write_text(status_text + "\n", encoding="utf-8")
    print(stdout_text)
    return wrapper_exit_code


if __name__ == "__main__":
    raise SystemExit(main())
