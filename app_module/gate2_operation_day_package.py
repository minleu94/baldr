"""Build an auditable, read-only Gate 2 package for a natural operation day.

The input is an already captured natural-day bundle.  This module verifies its
referenced bytes and emits a gap inventory; it never runs a pipeline or grants
Gate, scheduler, or formal-evidence credit.
"""

from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
from hashlib import sha256
import json
from pathlib import Path
from typing import Any, Iterable, Mapping

from app_module.evidence_event_importer_dtos import capture_context_is_valid
from app_module.evidence_action_item_lifecycle import _path_identity, _validate_event_chain
from app_module.task_scheduler_receipt_binding import verify_task_scheduler_receipt_binding

NATURAL_BUNDLE_SCHEMA = "baldr-gate2-operation-day-evidence-package.v1"
PACKAGE_SCHEMA = "baldr-gate2-operation-day-runbook-package.v1"
CAPTURE_TASK_PATH = r"\baldr-decision-evidence-capture-daily"
TASK_SCHEDULER_HISTORY_SCHEMA = "windows-task-scheduler-event-history.v1"

_RUNBOOK_ITEMS: tuple[tuple[str, str, tuple[str, ...]], ...] = (
    ("working_copy_smoke", "Working-copy smoke：重複執行與冪等收據", ()),
    ("freshness_snapshot", "Freshness 快照", ("data_freshness_receipt",)),
    (
        "source_coverage_snapshot",
        "來源 coverage 快照",
        ("scheduled_evidence_pipeline_dry_run",),
    ),
    (
        "task_scheduler_origin",
        "Windows Task Scheduler 自然觸發證據",
        ("task_scheduler_run_history",),
    ),
    (
        "scheduled_pipeline_dry_run",
        "Scheduled pipeline dry-run",
        ("scheduled_evidence_pipeline_dry_run",),
    ),
    ("manual_pipeline_dry_run", "Manual pipeline dry-run", ()),
    ("evidence_review_dashboard", "Associated weekly Evidence Review dashboard", ()),
    ("weekly_review_report", "Associated weekly review report", ()),
    (
        "write_safety_assertions",
        "Write／scheduler／apply_action 安全斷言",
        ("decision_evidence_capture_receipt", "scheduled_evidence_pipeline_dry_run"),
    ),
    (
        "warnings_blocking_gaps",
        "Warnings、blocking gaps 與 degraded reasons",
        ("scheduled_evidence_pipeline_dry_run",),
    ),
    ("review_identity_and_history", "具名 review 與 history", ()),
    ("backup_rollback_recovery", "Backup／rollback／recovery", ()),
    ("action_item_lifecycle", "Action Item lifecycle／冪等確認", ()),
    ("owner_review", "Owner 具名覆核此操作日包", ()),
)


def _sha256_file(path: Path) -> str:
    digest = sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return f"sha256:{digest.hexdigest()}"


def _contained_file(path_value: Any, roots: tuple[Path, ...], *, label: str) -> Path:
    if not isinstance(path_value, (str, Path)) or not str(path_value).strip():
        raise ValueError(f"{label} path is missing")
    path = Path(path_value).expanduser().resolve(strict=False)
    if not path.is_file():
        raise ValueError(f"{label} is not a file")
    if not any(path == root or root in path.parents for root in roots):
        raise ValueError(f"{label} escapes all authorized roots")
    return path


def _authorized_roots(values: Iterable[str | Path]) -> tuple[Path, ...]:
    roots = tuple(Path(value).expanduser().resolve(strict=False) for value in values)
    if not roots or any(not root.is_dir() for root in roots):
        raise ValueError("at least one existing authorized directory root is required")
    return roots


def _canonical_day(value: Any, *, field: str) -> str:
    if not isinstance(value, str):
        raise ValueError(f"{field} must be an ISO date")
    try:
        parsed = date.fromisoformat(value)
    except ValueError as exc:
        raise ValueError(f"{field} must be an ISO date") from exc
    if parsed.isoformat() != value:
        raise ValueError(f"{field} must be canonical YYYY-MM-DD")
    return value


def _verify_references(
    payload: dict[str, Any], roots: tuple[Path, ...]
) -> list[dict[str, Any]]:
    references: list[dict[str, Any]] = []
    for key in ("artifact_references", "shared_three_day_outcome_dryrun_references"):
        raw_items = payload.get(key, [])
        if raw_items is None:
            continue
        if not isinstance(raw_items, list):
            raise ValueError(f"{key} must be a list")
        for index, item in enumerate(raw_items):
            if not isinstance(item, dict):
                raise ValueError(f"{key}[{index}] must be an object")
            role = item.get("role")
            if not isinstance(role, str) or not role.strip():
                raise ValueError(f"{key}[{index}] role is missing")
            path = _contained_file(item.get("path"), roots, label=f"{key}[{index}]")
            expected = item.get("sha256")
            if not isinstance(expected, str) or len(expected) != 71 or not expected.startswith("sha256:"):
                raise ValueError(f"{key}[{index}] sha256 is malformed")
            actual = _sha256_file(path)
            if actual != expected.lower():
                raise ValueError(f"{key}[{index}] sha256 mismatch")
            byte_count = path.stat().st_size
            recorded_bytes = item.get("bytes")
            if recorded_bytes is not None and recorded_bytes != byte_count:
                raise ValueError(f"{key}[{index}] byte count mismatch")
            references.append(
                {
                    "role": role,
                    "path": str(path),
                    "sha256": actual,
                    "bytes": byte_count,
                    "reference_set": key,
                    "status": "verified_reference",
                }
            )
    if not references:
        raise ValueError("natural bundle has no artifact references")
    return references


def _role_payload(
    by_role: dict[str, list[dict[str, Any]]], role: str
) -> dict[str, Any] | None:
    references = by_role.get(role, [])
    if not references:
        return None
    if len(references) != 1:
        raise ValueError(f"natural bundle must reference at most one {role}")
    try:
        payload = json.loads(Path(references[0]["path"]).read_text(encoding="utf-8-sig"))
    except (OSError, json.JSONDecodeError) as exc:
        raise ValueError(f"{role} reference is not readable JSON") from exc
    if not isinstance(payload, dict):
        raise ValueError(f"{role} reference must contain a JSON object")
    return payload


def _timestamp_day(value: Any, *, role: str, field: str) -> str:
    if not isinstance(value, str) or not value:
        raise ValueError(f"{role} {field} is missing")
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError as exc:
        raise ValueError(f"{role} {field} is not an ISO timestamp") from exc
    return parsed.date().isoformat()


def _canonical_hash(value: Any) -> str:
    serialized = json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return "sha256:" + sha256(serialized.encode("utf-8")).hexdigest()


def _is_sha256(value: Any) -> bool:
    if not isinstance(value, str) or len(value) != 71 or not value.startswith("sha256:"):
        return False
    try:
        int(value[7:], 16)
    except ValueError:
        return False
    return True


def _summarize_cross_cutting_artifact(
    role: str,
    path_value: str | Path,
    roots: tuple[Path, ...],
) -> dict[str, Any]:
    if role not in {
        "working_copy_smoke",
        "backup_rollback_recovery",
        "action_item_lifecycle",
        "action_item_idempotency_receipt",
    }:
        raise ValueError(f"unsupported cross-cutting artifact role: {role}")
    path = _contained_file(path_value, roots, label=f"cross-cutting {role}")
    try:
        payload = json.loads(path.read_text(encoding="utf-8-sig"))
    except (OSError, json.JSONDecodeError) as exc:
        raise ValueError(f"cross-cutting {role} is not readable JSON") from exc
    if not isinstance(payload, dict):
        raise ValueError(f"cross-cutting {role} must contain a JSON object")

    if role == "working_copy_smoke":
        identity = (
            payload.get("artifact_role") == "working_copy_smoke"
            and payload.get("schema_version") == "baldr-weekly-runbook-artifact.v1"
            and isinstance(payload.get("idempotency_check"), dict)
            and payload["idempotency_check"].get("passed") is True
            and payload.get("source_identity_stable") is True
            and payload.get("source_write_performed") is False
            and payload.get("working_copy_write_performed") is True
            and payload.get("blocking_gaps") == []
        )
        summary = {
            "period_start": payload.get("period_start"),
            "period_end": payload.get("period_end"),
            "working_copy_db_path": payload.get("working_copy_db_path"),
            "working_copy_fingerprint_after": payload.get("working_copy_fingerprint_after"),
            "idempotency_passed": (
                payload.get("idempotency_check", {}).get("passed")
                if isinstance(payload.get("idempotency_check"), dict)
                else False
            ),
        }
    elif role == "backup_rollback_recovery":
        recovery = payload.get("recovery")
        database = recovery.get("database") if isinstance(recovery, dict) else None
        projection = recovery.get("approval_projection") if isinstance(recovery, dict) else None
        identity = (
            payload.get("schema_version") == "baldr.weekly_review_recovery_rehearsal.v1"
            and payload.get("passed") is True
            and payload.get("source_files_unchanged") is True
            and payload.get("formal_credit_authorized") is False
            and payload.get("task_scheduler_modified") is False
            and payload.get("task_scheduler_api_called") is False
            and isinstance(database, dict)
            and database.get("restored") is True
            and database.get("quick_check_after") == "ok"
            and isinstance(projection, dict)
            and projection.get("restored") is True
        )
        summary = {
            "source_db_path": payload.get("source_db_path"),
            "source_projection_path": payload.get("source_projection_path"),
            "source_files_unchanged": payload.get("source_files_unchanged"),
            "database_restored": database.get("restored") if isinstance(database, dict) else False,
            "database_quick_check_after": (
                database.get("quick_check_after") if isinstance(database, dict) else None
            ),
            "database_weekly_history_count": (
                database.get("weekly_review_identity_after", {}).get("record_count")
                if isinstance(database, dict)
                and isinstance(database.get("weekly_review_identity_after"), dict)
                else None
            ),
            "approval_projection_restored": (
                projection.get("restored") if isinstance(projection, dict) else False
            ),
            "formal_credit_authorized": payload.get("formal_credit_authorized"),
        }
    elif role == "action_item_lifecycle":
        source_identity = payload.get("source_database_identity")
        events = payload.get("events")
        if (
            payload.get("schema_version") != "evidence-action-item-lifecycle.v1"
            or payload.get("candidate_only") is not True
            or payload.get("downstream_eligibility") != "none"
            or payload.get("formal_credit_authorized") is not False
            or payload.get("production_scheduler_allowed") is not False
            or not isinstance(source_identity, str)
            or not _is_sha256(source_identity)
            or not isinstance(events, list)
            or not events
        ):
            raise ValueError("cross-cutting action-item lifecycle failed schema or safety checks")
        try:
            _validate_event_chain(events, source_identity)
        except ValueError as exc:
            raise ValueError("cross-cutting action-item lifecycle event hash chain is invalid") from exc
        review_ids = {str(event["review_id"]) for event in events}
        review_hashes = {str(event["review_hash"]) for event in events}
        period_pairs = {
            (
                _canonical_day(event["period_start"], field="action-item period_start"),
                _canonical_day(event["period_end"], field="action-item period_end"),
            )
            for event in events
        }
        if len(review_ids) != 1 or len(review_hashes) != 1 or len(period_pairs) != 1:
            raise ValueError("cross-cutting action-item lifecycle mixes reviews or periods")
        period_start, period_end = next(iter(period_pairs))
        if date.fromisoformat(period_start) > date.fromisoformat(period_end):
            raise ValueError("cross-cutting action-item lifecycle period is reversed")
        action_item_ids = {str(event["action_item_id"]) for event in events}
        if not action_item_ids or any(not action_item_id.strip() for action_item_id in action_item_ids):
            raise ValueError("cross-cutting action-item lifecycle must identify action items")
        identity = True
        summary = {
            "source_database_identity": source_identity,
            "review_id": next(iter(review_ids)),
            "review_hash": next(iter(review_hashes)),
            "period_start": period_start,
            "period_end": period_end,
            "event_count": len(events),
            "action_item_count": len(action_item_ids),
        }
        pairing = {
            "source_database_identity": source_identity,
            "review_id": summary["review_id"],
            "review_hash": summary["review_hash"],
            "period_start": period_start,
            "period_end": period_end,
            "action_item_count": len(action_item_ids),
        }
    else:
        working_copy_value = payload.get("working_copy")
        if not isinstance(working_copy_value, str) or not working_copy_value.strip():
            raise ValueError("cross-cutting action-item idempotency receipt working-copy path is missing")
        working_copy = _contained_file(
            working_copy_value,
            roots,
            label="cross-cutting action-item idempotency working copy",
        )
        count_fields = (
            "action_items_planned",
            "action_items_created_on_repeat",
            "action_items_skipped_existing",
            "working_copy_action_item_count_before_after",
            "working_copy_dq_item_count_before_after",
        )
        counts_are_integers = all(type(payload.get(field)) is int for field in count_fields)
        identity = (
            payload.get("idempotency_verified") is True
            and payload.get("formal_credit_authorized") is False
            and payload.get("production_scheduler_allowed") is False
            and payload.get("repeat_write_performed") is False
            and counts_are_integers
            and payload.get("action_items_planned") == 0
            and payload.get("action_items_created_on_repeat") == 0
            and payload.get("action_items_skipped_existing", -1) >= 0
            and payload.get("working_copy_action_item_count_before_after", -1) >= 0
            and payload.get("working_copy_dq_item_count_before_after", -1) >= 0
        )
        summary = {
            "working_copy_path": str(working_copy),
            "working_copy_path_identity": _path_identity(working_copy),
            "review_id": payload.get("review_id"),
            "idempotency_verified": payload.get("idempotency_verified"),
            "action_items_planned": payload.get("action_items_planned"),
            "action_items_skipped_existing": payload.get("action_items_skipped_existing"),
            "action_items_created_on_repeat": payload.get("action_items_created_on_repeat"),
            "repeat_write_performed": payload.get("repeat_write_performed"),
            "working_copy_action_item_count_before_after": payload.get(
                "working_copy_action_item_count_before_after"
            ),
            "working_copy_dq_item_count_before_after": payload.get(
                "working_copy_dq_item_count_before_after"
            ),
        }
        pairing = {
            "source_database_identity": summary["working_copy_path_identity"],
            "review_id": payload.get("review_id"),
        }
    if not identity:
        raise ValueError(f"cross-cutting {role} failed identity or safety checks")
    result = {
        "artifact_role": role,
        "path": str(path),
        "sha256": _sha256_file(path),
        "bytes": path.stat().st_size,
        "status": "verified_cross_cutting_reference",
        "scope": "shared_engineering_evidence_not_operation_day_specific",
        "summary": summary,
    }
    if role in {"action_item_lifecycle", "action_item_idempotency_receipt"}:
        result["_pairing"] = pairing
    return result


def build_operation_day_runbook_package(
    bundle_path: str | Path,
    *,
    authorized_bundle_root: str | Path,
    authorized_reference_roots: Iterable[str | Path],
    cross_cutting_artifacts: Mapping[str, str | Path] | None = None,
) -> dict[str, Any]:
    """Verify one natural bundle and return an explicit per-day evidence inventory."""

    bundle_root = _authorized_roots((authorized_bundle_root,))[0]
    bundle = _contained_file(bundle_path, (bundle_root,), label="natural bundle")
    bundle_hash = _sha256_file(bundle)
    try:
        payload = json.loads(bundle.read_text(encoding="utf-8-sig"))
    except (OSError, json.JSONDecodeError) as exc:
        raise ValueError("natural bundle is not readable JSON") from exc
    if not isinstance(payload, dict) or payload.get("schema_version") != NATURAL_BUNDLE_SCHEMA:
        raise ValueError("natural bundle schema is unsupported")

    decision_day = _canonical_day(payload.get("decision_date"), field="decision_date")
    natural = payload.get("natural_capture")
    if not isinstance(natural, dict):
        raise ValueError("natural_capture is missing")
    events = natural.get("events")
    if not isinstance(events, list) or not events:
        raise ValueError("natural_capture has no natural events")
    if natural.get("snapshot_status") != "passed":
        raise ValueError("natural capture snapshot did not pass")
    if natural.get("result_source_snapshot_identity_match") is not True:
        raise ValueError("natural result/source snapshot identity does not match")
    if natural.get("evidence_event_count") != len(events):
        raise ValueError("natural event count does not match the event rows")
    credit = payload.get("credit")
    if (
        not isinstance(credit, dict)
        or credit.get("formal_evidence_credit_allowed") is not False
        or credit.get("production_scheduler_allowed") is not False
        or credit.get("owner_reviewed") is not False
    ):
        raise ValueError("natural bundle credit or scheduler boundary is invalid")
    event_ids: set[str] = set()
    data_quality_counts: dict[str, int] = {}
    for index, event in enumerate(events):
        if not isinstance(event, dict):
            raise ValueError(f"natural_capture.events[{index}] must be an object")
        for key in ("decision_date", "event_date", "available_date"):
            if event.get(key) != decision_day:
                raise ValueError(f"natural event {index} has a mismatched {key}")
        quality = event.get("data_quality")
        if quality not in {"observed", "estimated", "degraded", "missing"}:
            raise ValueError(f"natural event {index} has an invalid data quality")
        data_quality_counts[str(quality)] = data_quality_counts.get(str(quality), 0) + 1
        if event.get("temporal_status") != "verified":
            raise ValueError(f"natural event {index} has an unverified temporal status")
        for key in ("source_type", "source_id", "source_snapshot_id"):
            if not isinstance(event.get(key), str) or not event[key].strip():
                raise ValueError(f"natural event {index} has incomplete {key}")
        metadata = event.get("metadata")
        capture_context = metadata.get("capture_context") if isinstance(metadata, dict) else None
        if (
            not isinstance(capture_context, dict)
            or not capture_context_is_valid(capture_context)
            or capture_context.get("temporal_status") != "verified"
            or capture_context.get("capture_mode") != "eod_research"
            or capture_context.get("as_of") != decision_day
            or capture_context.get("research_only") is not True
            or capture_context.get("natural_authority") is not False
            or capture_context.get("capture_context_identity_hash")
            != natural.get("capture_context_identity_hash")
        ):
            raise ValueError(f"natural event {index} has no verified saved capture context")
        event_id = event.get("event_id")
        if not isinstance(event_id, str) or not event_id or event_id in event_ids:
            raise ValueError("natural event IDs are missing or duplicated")
        event_ids.add(event_id)

    roots = _authorized_roots(authorized_reference_roots)
    references = _verify_references(payload, roots)
    by_role: dict[str, list[dict[str, Any]]] = {}
    for reference in references:
        by_role.setdefault(reference["role"], []).append(reference)

    cross_cutting = [
        _summarize_cross_cutting_artifact(role, path, roots)
        for role, path in sorted((cross_cutting_artifacts or {}).items())
    ]
    cross_cutting_by_role = {item["artifact_role"]: item for item in cross_cutting}
    lifecycle_role = "action_item_lifecycle"
    idempotency_role = "action_item_idempotency_receipt"
    has_lifecycle = lifecycle_role in cross_cutting_by_role
    has_idempotency = idempotency_role in cross_cutting_by_role
    if has_lifecycle != has_idempotency:
        raise ValueError("action-item lifecycle and idempotency receipts must be supplied as a pair")
    action_item_lifecycle_pair: dict[str, Any] | None = None
    if has_lifecycle and has_idempotency:
        lifecycle_artifact = cross_cutting_by_role[lifecycle_role]
        idempotency_artifact = cross_cutting_by_role[idempotency_role]
        lifecycle_pairing = lifecycle_artifact.get("_pairing")
        idempotency_pairing = idempotency_artifact.get("_pairing")
        if not isinstance(lifecycle_pairing, dict) or not isinstance(idempotency_pairing, dict):
            raise ValueError("action-item cross-cutting pair lacks verified identity summaries")
        for field in ("source_database_identity", "review_id"):
            if lifecycle_pairing.get(field) != idempotency_pairing.get(field):
                raise ValueError(f"action-item lifecycle/idempotency {field} does not match")
        lifecycle_action_count = lifecycle_pairing.get("action_item_count")
        idempotency_summary = idempotency_artifact["summary"]
        if (
            idempotency_summary.get("action_items_skipped_existing") != lifecycle_action_count
            or idempotency_summary.get("working_copy_action_item_count_before_after")
            != lifecycle_action_count
        ):
            raise ValueError("action-item lifecycle/idempotency action-item counts do not match")
        pair_identity = {
            "schema_version": "baldr-gate2-action-item-lifecycle-pair.v1",
            "lifecycle_sha256": lifecycle_artifact["sha256"],
            "idempotency_receipt_sha256": idempotency_artifact["sha256"],
            "source_database_identity": lifecycle_pairing["source_database_identity"],
            "review_id": lifecycle_pairing["review_id"],
            "review_hash": lifecycle_pairing["review_hash"],
            "period_start": lifecycle_pairing["period_start"],
            "period_end": lifecycle_pairing["period_end"],
            "action_item_count": lifecycle_pairing["action_item_count"],
        }
        action_item_lifecycle_pair = {
            **pair_identity,
            "pair_sha256": _canonical_hash(pair_identity),
            "status": "verified_cross_cutting_pair",
            "scope": "shared_engineering_evidence_not_operation_day_specific",
            "pairing_semantics": (
                "Package-side binding of both file SHA-256 values plus matching working-copy path identity "
                "and review ID; lifecycle events provide one period. The original idempotency receipt has no "
                "schema version, period, or lifecycle digest. Its idempotency_verified flag asserts equal "
                "before/after counts represented by the receipt's count fields."
            ),
        }
        for item in (lifecycle_artifact, idempotency_artifact):
            item.pop("_pairing", None)

    capture_payload = _role_payload(by_role, "decision_evidence_capture_receipt")
    capture_summary: dict[str, Any] | None = None
    if capture_payload is None:
        raise ValueError("natural bundle must reference its completed capture receipt")
    if capture_payload is not None:
        if (
            capture_payload.get("receipt_schema_version") != "decision-evidence-capture-receipt.v1"
            or capture_payload.get("receipt_status") != "complete"
            or capture_payload.get("finalized") is not True
            or capture_payload.get("status") != "passed"
            or capture_payload.get("decision_date") != decision_day
            or capture_payload.get("capture_mode") != "eod_research"
            or capture_payload.get("temporal_status") != "verified"
            or capture_payload.get("research_only") is not True
            or capture_payload.get("natural_authority") is not False
            or _timestamp_day(
                capture_payload.get("captured_at"),
                role="decision_evidence_capture_receipt",
                field="captured_at",
            )
            != decision_day
        ):
            raise ValueError("decision evidence capture receipt identity or temporal boundary mismatches")
        receipt_context = {
            key: capture_payload.get(key)
            for key in (
                "decision_at",
                "as_of",
                "captured_at",
                "capture_mode",
                "temporal_status",
                "research_only",
                "preopen_authority",
                "natural_authority",
                "source_availability_preserved",
                "source_availability_policy",
                "capture_context_hash",
                "capture_context_identity_hash",
            )
        }
        if (
            not capture_context_is_valid(receipt_context)
            or receipt_context.get("as_of") != decision_day
            or not isinstance(capture_payload.get("evidence"), dict)
            or not isinstance(capture_payload.get("snapshot"), dict)
            or not capture_context_is_valid(
                capture_payload.get("evidence", {}).get("persisted_capture_context")
            )
            or not capture_context_is_valid(
                capture_payload.get("snapshot", {}).get("persisted_capture_context")
            )
            or capture_payload.get("evidence", {}).get("persisted_capture_context", {}).get(
                "capture_context_identity_hash"
            ) != receipt_context.get("capture_context_identity_hash")
            or capture_payload.get("snapshot", {}).get("persisted_capture_context", {}).get(
                "capture_context_identity_hash"
            ) != receipt_context.get("capture_context_identity_hash")
        ):
            raise ValueError("decision evidence capture receipt context integrity is invalid")
        capture_result_id = natural.get("result_id")
        evidence_receipt = capture_payload.get("evidence")
        snapshot_receipt = capture_payload.get("snapshot")
        if (
            capture_payload.get("run_id") != natural.get("capture_run_id")
            or capture_payload.get("capture_context_hash") != natural.get("capture_context_hash")
            or capture_payload.get("capture_context_identity_hash")
            != natural.get("capture_context_identity_hash")
            or not isinstance(evidence_receipt, dict)
            or evidence_receipt.get(
                "persisted_unique_event_count", evidence_receipt.get("events_seen")
            ) != len(events)
            or not isinstance(snapshot_receipt, dict)
            or snapshot_receipt.get("status") != "passed"
        ):
            raise ValueError("natural capture receipt run, context, or row count mismatches event bundle")
        if natural.get("data_quality_counts") != data_quality_counts:
            raise ValueError("natural capture data quality counts do not match event rows")
        event_context_hashes = sorted(
            {
                str(event["metadata"]["capture_context"]["capture_context_hash"])
                for event in events
            }
        )
        if natural.get("event_capture_context_hashes") != event_context_hashes:
            raise ValueError("natural event capture context hash inventory does not match event rows")
        if natural.get("event_rowset_sha256") != _canonical_hash(events):
            raise ValueError("natural capture event rowset hash does not match event rows")
        identity_manifest = [
            {"event_id": str(event["event_id"]), "event_hash": str(event["event_hash"])}
            for event in events
        ]
        identity_manifest_hash = _canonical_hash(identity_manifest)
        bundled_manifest_hash = natural.get("event_identity_manifest_sha256")
        if bundled_manifest_hash is not None and bundled_manifest_hash != identity_manifest_hash:
            raise ValueError("natural capture event identity manifest does not match event rows")
        receipt_manifest_hash = evidence_receipt.get("persisted_event_identity_manifest_sha256")
        if isinstance(receipt_manifest_hash, str) and receipt_manifest_hash != identity_manifest_hash:
            raise ValueError("event identities do not match the source capture receipt manifest")
        recommendation_rows = [
            event for event in events if event.get("source_type") == "recommendation_result"
        ]
        result_ids = {event.get("source_id") for event in recommendation_rows}
        snapshot_ids = {event.get("source_snapshot_id") for event in recommendation_rows}
        identity_match = (
            bool(recommendation_rows)
            and result_ids == snapshot_ids == {capture_result_id}
            and isinstance(capture_result_id, str)
            and bool(capture_result_id)
        )
        if natural.get("result_source_snapshot_identity_match") is not identity_match:
            raise ValueError("natural recommendation result/source snapshot identity does not match event rows")
        receipt_result_id = capture_payload.get("snapshot", {}).get("result_id") if isinstance(
            capture_payload.get("snapshot"), dict
        ) else None
        if receipt_result_id is not None and receipt_result_id != capture_result_id:
            raise ValueError("natural capture receipt result identity mismatches the event bundle")
        capture_summary = {
            "run_id": capture_payload.get("run_id"),
            "captured_at": capture_payload.get("captured_at"),
            "capture_mode": capture_payload.get("capture_mode"),
            "temporal_status": capture_payload.get("temporal_status"),
            "research_only": True,
            "natural_authority": False,
            "source_availability_preserved": capture_payload.get("source_availability_preserved"),
            "result_id": receipt_result_id or capture_result_id,
            "status": capture_payload.get("status"),
        }

    scheduler_history_payload = _role_payload(by_role, "task_scheduler_run_history")
    scheduler_binding: dict[str, Any]
    if scheduler_history_payload is None:
        scheduler_binding = {
            "schema_version": "windows-task-scheduler-receipt-binding.v1",
            "status": "unavailable",
            "binding_status": "unavailable",
            "reason": "task_scheduler_run_history_missing",
            "gate_credit_allowed": False,
        }
    elif (
        scheduler_history_payload.get("schema_version") != TASK_SCHEDULER_HISTORY_SCHEMA
        or scheduler_history_payload.get("source_channel") != "Microsoft-Windows-TaskScheduler/Operational"
        or scheduler_history_payload.get("read_only") is not True
        or scheduler_history_payload.get("expected_task_path") != CAPTURE_TASK_PATH
        or not isinstance(scheduler_history_payload.get("producer_receipt_sha256"), str)
        or scheduler_history_payload.get("producer_receipt_sha256")
        != _sha256_file(Path(next(
            reference["path"]
            for reference in by_role["decision_evidence_capture_receipt"]
        )))
    ):
        scheduler_binding = {
            "schema_version": "windows-task-scheduler-receipt-binding.v1",
            "status": "failed",
            "binding_status": "failed",
            "reason": "task_scheduler_history_artifact_identity_invalid",
            "gate_credit_allowed": False,
        }
    else:
        scheduler_events = scheduler_history_payload.get("events")
        if not isinstance(scheduler_events, list):
            scheduler_events = []
        scheduler_binding = verify_task_scheduler_receipt_binding(
            capture_payload,
            scheduler_events,
            expected_task_path=CAPTURE_TASK_PATH,
            allow_legacy_time_window_binding=True,
        )

    freshness_payload = _role_payload(by_role, "data_freshness_receipt")
    freshness_summary: dict[str, Any] | None = None
    if freshness_payload is not None:
        if (
            _timestamp_day(
                freshness_payload.get("checked_at"),
                role="data_freshness_receipt",
                field="checked_at",
            )
            != decision_day
            or freshness_payload.get("read_only") is not True
            or not isinstance(freshness_payload.get("source_statuses"), list)
        ):
            raise ValueError("freshness receipt identity or read-only boundary mismatches")
        daily_price_statuses = [
            {
                "source_id": row.get("source_id"),
                "freshness_status": row.get("freshness_status"),
                "actual_period": row.get("actual_period"),
                "row_count": row.get("coverage", {}).get("row_count")
                if isinstance(row.get("coverage"), dict)
                else None,
            }
            for row in freshness_payload["source_statuses"]
            if isinstance(row, dict)
            and row.get("source_id") in {"twse.daily_prices.raw", "tpex.daily_prices.raw", "sqlite.daily_prices"}
        ]
        freshness_summary = {
            "run_id": freshness_payload.get("run_id"),
            "checked_at": freshness_payload.get("checked_at"),
            "status": freshness_payload.get("status"),
            "read_only": True,
            "stale_entry_count": freshness_payload.get("stale_days"),
            "warning_count": len(freshness_payload["warnings"])
            if isinstance(freshness_payload.get("warnings"), list)
            else None,
            "error_count": len(freshness_payload["errors"])
            if isinstance(freshness_payload.get("errors"), list)
            else None,
            "same_day_market_sources": daily_price_statuses,
        }

    market_bundle_payload = _role_payload(by_role, "daily_price_source_bundle")
    market_custody: list[dict[str, Any]] = []
    for role in ("twse_daily_price_custody", "tpex_daily_price_custody"):
        custody_payload = _role_payload(by_role, role)
        if custody_payload is None:
            continue
        if (
            custody_payload.get("source_date") != decision_day
            or _timestamp_day(custody_payload.get("captured_at"), role=role, field="captured_at")
            != decision_day
            or custody_payload.get("historical_pit_status") != "prospective_capture_only"
        ):
            raise ValueError(f"{role} source date or custody timing mismatches the operation day")
        market_custody.append(
            {
                "role": role,
                "source_date": custody_payload.get("source_date"),
                "available_at": custody_payload.get("available_at"),
                "captured_at": custody_payload.get("captured_at"),
                "row_count": custody_payload.get("row_count"),
                "historical_pit_status": custody_payload.get("historical_pit_status"),
                "formal_source_contract_eligible": custody_payload.get("formal_source_contract_eligible"),
            }
        )
    market_summary: dict[str, Any] | None = None
    if market_bundle_payload is not None:
        publications = market_bundle_payload.get("publications")
        if not isinstance(publications, list):
            raise ValueError("daily price source bundle publications are missing")
        if _timestamp_day(
            market_bundle_payload.get("completed_at"),
            role="daily_price_source_bundle",
            field="completed_at",
        ) != decision_day:
            raise ValueError("daily price source bundle completion date mismatches the operation day")
        market_summary = {
            "quick_status": market_bundle_payload.get("quick_status"),
            "quick_execution_passed": market_bundle_payload.get("quick_execution_passed"),
            "natural_success": market_bundle_payload.get("natural_success"),
            "pit_eligible": market_bundle_payload.get("pit_eligible"),
            "training_eligible": market_bundle_payload.get("training_eligible"),
            "formal_source_contract_eligible": market_bundle_payload.get("formal_source_contract_eligible"),
            "publication_sources": [
                {
                    "source_id": item.get("source_id"),
                    "row_count": item.get("row_count"),
                    "sha256": item.get("sha256"),
                }
                for item in publications
                if isinstance(item, dict)
            ],
            "venue_custody": market_custody,
            "full_market_denominator_provided": False,
        }

    progress_payload = _role_payload(by_role, "natural_scheduled_evidence_progress_run")
    outcome_payload = _role_payload(by_role, "natural_scheduled_forward_outcome_run")
    natural_outcomes: dict[str, Any] = {}
    if progress_payload is not None:
        if progress_payload.get("daily", {}).get("run_date") != decision_day:
            raise ValueError("natural evidence progress run date mismatches the operation day")
        natural_outcomes["evidence_progress"] = {
            "run_id": progress_payload.get("run_id"),
            "status": progress_payload.get("status"),
            "blockers": progress_payload.get("blockers"),
            "daily_status": progress_payload.get("daily", {}).get("status"),
            "daily_blockers": progress_payload.get("daily", {}).get("blockers"),
            "weekly_status": progress_payload.get("weekly", {}).get("status"),
            "weekly_blockers": progress_payload.get("weekly", {}).get("blockers"),
            "research_only": progress_payload.get("safety_boundary", {}).get("research_only")
            if isinstance(progress_payload.get("safety_boundary"), dict)
            else None,
        }
    if outcome_payload is not None:
        if outcome_payload.get("data_as_of_date") != decision_day:
            raise ValueError("natural forward outcome run date mismatches the operation day")
        natural_outcomes["forward_outcome"] = {
            "run_id": outcome_payload.get("run_id"),
            "status": outcome_payload.get("status"),
            "blockers": outcome_payload.get("blockers"),
            "writes_evidence_db": outcome_payload.get("writes_evidence_db"),
            "research_only": outcome_payload.get("research_only"),
            "event_type": outcome_payload.get("event_type"),
        }

    scheduled_details: dict[str, Any] | None = None
    coverage_snapshot_available = False
    scheduled_payload = _role_payload(by_role, "scheduled_evidence_pipeline_dry_run")
    if scheduled_payload is not None:
        if (
            scheduled_payload.get("decision_date") != decision_day
            or scheduled_payload.get("dry_run") is not True
            or scheduled_payload.get("writes_evidence_db") is not False
            or scheduled_payload.get("production_scheduler_allowed") is not False
        ):
            raise ValueError("scheduled pipeline dry-run identity or write-safety fields do not match")
        coverage_basis = scheduled_payload.get("source_coverage_basis")
        coverage_gaps = scheduled_payload.get("source_coverage_blocking_gaps")
        coverage_warnings = scheduled_payload.get("source_coverage_warnings")
        coverage_snapshot_available = (
            isinstance(coverage_basis, str)
            and bool(coverage_basis.strip())
            and isinstance(coverage_gaps, list)
            and isinstance(coverage_warnings, list)
        )
        scheduled_details = {
            "decision_date": decision_day,
            "run_id": scheduled_payload.get("run_id"),
            "wrapper_status": scheduled_payload.get("status"),
            "wrapper_exit_code": scheduled_payload.get("exit_code"),
            "pipeline_execution_started": scheduled_payload.get("pipeline_execution_started"),
            "pipeline_report_exists": scheduled_payload.get("pipeline_report_exists"),
            "pipeline_summary_available": scheduled_payload.get("pipeline_summary_available"),
            "pipeline_exit_code": scheduled_payload.get("pipeline_exit_code"),
            "pipeline_overall_status": scheduled_payload.get("pipeline_overall_status"),
            "source_coverage_basis": coverage_basis,
            "source_coverage_blocking_gaps": coverage_gaps,
            "source_coverage_warnings": coverage_warnings,
            "pipeline_blocking_gaps": scheduled_payload.get("pipeline_blocking_gaps"),
            "pipeline_warning_counts": scheduled_payload.get("pipeline_warning_counts"),
            "pipeline_warnings_count": scheduled_payload.get("pipeline_warnings_count"),
            "pipeline_error_count": scheduled_payload.get("pipeline_errors_count"),
            "wrapper_failure_details": {
                "pipeline_execution_error": scheduled_payload.get("pipeline_execution_error"),
                "validation_attention_required": scheduled_payload.get("validation_attention_required"),
                "engineering_action_required": scheduled_payload.get("engineering_action_required"),
                "freshness_status": scheduled_payload.get("freshness_status"),
                "paper_health_refresh_status": scheduled_payload.get("paper_health_refresh_status"),
                "paper_health_refresh_blockers": (
                    scheduled_payload.get("paper_health_refresh_receipt", {}).get("blockers")
                    if isinstance(scheduled_payload.get("paper_health_refresh_receipt"), dict)
                    else None
                ),
                "paper_health_source_status": scheduled_payload.get("paper_health_source_status"),
                "paper_health_source_blockers": (
                    scheduled_payload.get("paper_health_source_receipt", {}).get("blockers")
                    if isinstance(scheduled_payload.get("paper_health_source_receipt"), dict)
                    else None
                ),
                "forward_position_binding_status": (
                    scheduled_payload.get("forward_position_thesis_binding", {}).get("status")
                    if isinstance(scheduled_payload.get("forward_position_thesis_binding"), dict)
                    else None
                ),
                "forward_position_binding_blockers": (
                    scheduled_payload.get("forward_position_thesis_binding", {}).get("blockers")
                    if isinstance(scheduled_payload.get("forward_position_thesis_binding"), dict)
                    else None
                ),
                "position_health_transition_status": scheduled_payload.get("position_health_transition_status"),
                "position_health_transition_blockers": (
                    scheduled_payload.get("position_health_transition_evaluation", {}).get("blockers")
                    if isinstance(scheduled_payload.get("position_health_transition_evaluation"), dict)
                    else None
                ),
                "exit_effectiveness_status": scheduled_payload.get("exit_effectiveness_status"),
                "exit_effectiveness_blockers": (
                    scheduled_payload.get("exit_effectiveness_receipt", {}).get("blockers")
                    if isinstance(scheduled_payload.get("exit_effectiveness_receipt"), dict)
                    else None
                ),
            },
            "writes_evidence_db": False,
            "production_scheduler_allowed": False,
        }

    operation_day = date.fromisoformat(decision_day)
    associated_week_start = operation_day - timedelta(days=operation_day.weekday())
    associated_week_end = associated_week_start + timedelta(days=6)
    associated_week_status = (
        "weekly_review_due_missing"
        if associated_week_end < datetime.now(timezone.utc).date()
        else "associated_week_open"
    )

    inventory: list[dict[str, Any]] = []
    for item_id, label, supporting_roles in _RUNBOOK_ITEMS:
        supports = [ref for role in supporting_roles for ref in by_role.get(role, [])]
        scope = "operation_day"
        if item_id == "working_copy_smoke":
            scope = "cross_cutting"
            status = (
                "cross_cutting_evidence_available"
                if "working_copy_smoke" in cross_cutting_by_role
                else "cross_cutting_evidence_missing"
            )
            reason = "Working-copy smoke 是共用工程證據，附檔不代表本自然日曾執行 smoke。"
        elif item_id == "backup_rollback_recovery":
            scope = "cross_cutting"
            status = (
                "cross_cutting_evidence_available_day_binding_unverified"
                if "backup_rollback_recovery" in cross_cutting_by_role
                else "cross_cutting_evidence_missing"
            )
            reason = "隔離 recovery rehearsal 可作共用復原證據；它沒有在本自然日對應的 DB 上演練。"
        elif item_id == "action_item_lifecycle":
            scope = "cross_cutting"
            status = (
                "cross_cutting_evidence_available"
                if action_item_lifecycle_pair is not None
                else "cross_cutting_evidence_missing"
            )
            reason = (
                "Action Item lifecycle 與重複確認收據以 package 內的雙檔 hash、working-copy path identity "
                "及 review ID 配對；這是隔離工程證據，不代表操作日 Owner 覆核或正式 DB 寫入。"
                if action_item_lifecycle_pair is not None
                else "需同時提供可驗證的隔離 Action Item lifecycle 與冪等確認收據。"
            )
        elif item_id in {"evidence_review_dashboard", "weekly_review_report"}:
            scope = "associated_week"
            status = associated_week_status
            reason = (
                f"此項屬週期層級；對應週期 {associated_week_start.isoformat()}.."
                f"{associated_week_end.isoformat()}。"
            )
        elif item_id == "owner_review":
            status = "not_reviewed"
            reason = "尚無針對本操作日包的具名 Owner 覆核。"
        elif item_id == "freshness_snapshot":
            if freshness_summary is None:
                status = "missing"
                reason = "bundle 沒有引用可核對的同日 freshness receipt。"
            else:
                status = "present_degraded" if freshness_summary["status"] != "ready" else "present_review_required"
                reason = (
                    f"同日唯讀 freshness 收據為 {freshness_summary['status']}；"
                    f"stale entries={freshness_summary['stale_entry_count']}，"
                    f"warnings={freshness_summary['warning_count']}，errors={freshness_summary['error_count']}。"
                )
        elif item_id == "source_coverage_snapshot":
            if not coverage_snapshot_available:
                status = "missing"
                reason = "scheduled receipt 沒有完整 source_coverage_basis／blocker／warning 欄位。"
                supports = []
            else:
                assert scheduled_details is not None
                gaps = scheduled_details.get("source_coverage_blocking_gaps", [])
                warnings = scheduled_details.get("source_coverage_warnings", [])
                status = "present_degraded" if gaps or warnings else "present_review_required"
                reason = (
                    f"coverage basis={scheduled_details.get('source_coverage_basis')}; "
                    f"blockers={gaps}; warnings={warnings}。"
                    "這是 transient snapshot，不表示全市場分母或來源資格已通過。"
                )
        elif item_id == "task_scheduler_origin":
            if scheduler_binding.get("binding_status") == "verified":
                if scheduler_binding.get("status") == "verified":
                    status = "verified"
                    if scheduler_binding.get("binding_method") == "unique_natural_scheduler_instance_time_window":
                        reason = (
                            "Task Scheduler 自然觸發的唯一 instance、完整 action 時間窗、"
                            "成功 exit code 與 capture run 時間已對上；舊收據未保留可核對的 PID 祖先鏈，"
                            "因此只確認排程實例與執行時段，不宣稱 producer PID 直連。"
                        )
                    else:
                        reason = (
                            "Task Scheduler 自然觸發、instance、action PID、producer parent PID、"
                            "run 時間與 exit code 已對上同一份 capture receipt。"
                        )
                else:
                    status = "verified_producer_failed"
                    reason = (
                        "Task Scheduler instance 已綁定到此 capture receipt，但 producer 或排程 action 失敗；"
                        f"reason={scheduler_binding.get('reason')}。"
                    )
            elif scheduler_binding.get("status") == "failed":
                status = "present_invalid"
                reason = f"Task Scheduler history 與 capture receipt 不一致：{scheduler_binding.get('reason')}。"
            else:
                status = "present_unverified" if supports else "missing"
                reason = (
                    f"Task Scheduler 歷史資料不足以綁定 capture receipt：{scheduler_binding.get('reason')}。"
                    if supports
                    else "沒有 Task Scheduler run history 證明；capture receipt 的 run_id 只代表 orchestrator 執行。"
                )
        elif item_id == "scheduled_pipeline_dry_run":
            if scheduled_details is None:
                status = "missing"
                reason = "bundle 沒有同日 scheduled pipeline dry-run receipt。"
            elif scheduled_details.get("wrapper_exit_code") != 0:
                status = "present_wrapper_failed"
                wrapper_details = scheduled_details.get("wrapper_failure_details", {})
                reason = (
                    f"外層 wrapper status={scheduled_details.get('wrapper_status')}／"
                    f"exit={scheduled_details.get('wrapper_exit_code')}；"
                    f"內層 pipeline status={scheduled_details.get('pipeline_overall_status')}／"
                    f"exit={scheduled_details.get('pipeline_exit_code')}；"
                    f"paper refresh blockers={wrapper_details.get('paper_health_refresh_blockers')}；"
                    f"paper source blockers={wrapper_details.get('paper_health_source_blockers')}；"
                    f"position transition blockers={wrapper_details.get('position_health_transition_blockers')}。"
                )
            elif scheduled_details.get("pipeline_overall_status") != "ready":
                status = "present_degraded"
                reason = (
                    f"內層 pipeline 為 {scheduled_details.get('pipeline_overall_status')}；"
                    f"blocking gaps={scheduled_details.get('pipeline_blocking_gaps')}。"
                )
            else:
                status = "present_review_required"
                reason = "同日 pipeline 收據已取得；仍須人工核對完整 warnings 與適用性。"
        elif item_id == "write_safety_assertions":
            safety_passed = bool(
                scheduled_details is not None
                and scheduled_details.get("writes_evidence_db") is False
                and scheduled_details.get("production_scheduler_allowed") is False
                and scheduled_payload is not None
                and scheduled_payload.get("confirm") is False
                and scheduled_payload.get("pipeline_confirm") is False
                and capture_summary is not None
                and capture_summary.get("research_only") is True
                and capture_summary.get("natural_authority") is False
            )
            status = "verified" if safety_passed else "missing_or_incomplete"
            reason = (
                "同日 capture／pipeline 收據明示 research-only、confirm=false、"
                "writes_evidence_db=false、production_scheduler_allowed=false。"
                if safety_passed
                else "無法從同日收據完整核對 write／scheduler 安全旗標。"
            )
        elif item_id == "warnings_blocking_gaps":
            if scheduled_details is None:
                status = "missing"
                reason = "缺少同日 pipeline warning／blocking 摘要。"
            else:
                warning_count = scheduled_details.get("pipeline_warnings_count") or 0
                gaps = scheduled_details.get("pipeline_blocking_gaps") or []
                status = "present_degraded" if warning_count or gaps else "present_review_required"
                reason = f"pipeline warnings={warning_count}; blockers={gaps}。"
        elif item_id == "manual_pipeline_dry_run":
            status = "missing_for_operation_day"
            reason = "本日 bundle 沒有同日 manual pipeline dry-run；其他日期的 dry-run 不代填。"
        elif item_id == "review_identity_and_history":
            status = "missing"
            reason = "自然 evidence event 不等於具名 Owner review 或已保存的 review history。"
        else:
            status = "source_material_present_review_required" if supports else "missing"
            reason = (
                "自然日 bundle 有可追溯原始材料；仍須依 Runbook 核對內容及適用性。"
                if supports
                else "此自然日 bundle 未引用符合本項目的材料。"
            )
        inventory.append(
            {
                "item_id": item_id,
                "label": label,
                "scope": scope,
                "status": status,
                "supporting_reference_roles": sorted({ref["role"] for ref in supports}),
                "reason": reason,
            }
        )

    outcome_statuses = [
        value.get("status") for value in natural_outcomes.values() if isinstance(value, dict)
    ]
    if outcome_statuses:
        inventory.append(
            {
                "item_id": "natural_outcome_capture",
                "label": "自然排程 outcome/progress",
                "scope": "operation_day",
                "status": "present_blocked" if "blocked" in outcome_statuses else "present_review_required",
                "supporting_reference_roles": [
                    role
                    for role in ("natural_scheduled_evidence_progress_run", "natural_scheduled_forward_outcome_run")
                    if by_role.get(role)
                ],
                "reason": "自然收據保留原始狀態與 blockers；此項不以後續 dry-run 改寫。",
            }
        )

    source_readback = payload.get("source_db_readback")
    if not isinstance(source_readback, dict):
        raise ValueError("source_db_readback is missing")
    source_before = source_readback.get("file_set_fingerprint_before")
    source_after = source_readback.get("file_set_fingerprint_after")
    if (
        source_readback.get("mode") != "sqlite mode=ro + query_only"
        or source_readback.get("query_only") is not True
        or not _is_sha256(source_before)
        or source_before != source_after
        or source_readback.get("event_rowset_sha256") != natural.get("event_rowset_sha256")
        or source_readback.get("event_row_count") != len(events)
        or source_readback.get("capture_run_id") != natural.get("capture_run_id")
    ):
        raise ValueError("natural source DB readback is missing its read-only fingerprint")

    selected_db_path = source_readback.get("source_db_path")
    declared_db_path = capture_payload.get("db_path")
    if isinstance(selected_db_path, str) and selected_db_path.strip():
        if isinstance(declared_db_path, str) and declared_db_path.strip():
            if Path(declared_db_path).resolve(strict=False) != Path(selected_db_path).resolve(strict=False):
                raise ValueError("capture receipt database path does not match the selected source database")
            expected_database_binding_status = "verified_by_capture_receipt"
        elif declared_db_path is None or declared_db_path == "":
            expected_database_binding_status = "capture_receipt_did_not_attest_database_path"
        else:
            raise ValueError("capture receipt database path is malformed")
    else:
        expected_database_binding_status = "selected_database_path_missing_from_bundle"
    declared_database_binding_status = source_readback.get("database_binding_status")
    if (
        declared_database_binding_status is not None
        and declared_database_binding_status != expected_database_binding_status
    ):
        raise ValueError("source database path attestation does not match the referenced capture receipt")
    database_binding_status = expected_database_binding_status
    source_database_binding = {
        "status": database_binding_status,
        "selected_source_db_path": selected_db_path,
        "receipt_path_attested": database_binding_status == "verified_by_capture_receipt",
        "event_rowset_readback_verified": True,
        "event_rowset_sha256": source_readback.get("event_rowset_sha256"),
        "event_row_count": source_readback.get("event_row_count"),
    }

    return {
        "schema_version": PACKAGE_SCHEMA,
        "artifact_role": "gate2_operation_day_runbook_package",
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "decision_date": decision_day,
        "package_status": "assembled_with_gaps",
        "source_natural_bundle": {
            "path": str(bundle),
            "sha256": bundle_hash,
            "generated_at": payload.get("generated_at"),
            "schema_version": NATURAL_BUNDLE_SCHEMA,
        },
        "natural_capture": {
            "result_id": natural.get("result_id"),
            "capture_run_id": natural.get("capture_run_id"),
            "event_count": len(events),
            "event_ids": sorted(event_ids),
            "event_rowset_sha256": natural.get("event_rowset_sha256"),
            "event_identity_manifest_status": (
                "attested_by_capture_receipt"
                if isinstance(receipt_manifest_hash, str)
                else "legacy_receipt_without_event_manifest"
            ),
            "event_identity_manifest_sha256": identity_manifest_hash,
            "result_source_snapshot_identity_match": True,
            "temporal_status_recorded_per_event": all(
                isinstance(event, dict) and event.get("temporal_status") == "verified" for event in events
            ),
            "research_only": True,
            "capture_orchestrator_run_id_present": bool(natural.get("capture_run_id")),
            "capture_run_id_semantics": "orchestrator_receipt_id_not_task_scheduler_instance_id",
            "task_scheduler_trigger_verified": (
                scheduler_binding.get("binding_status") == "verified"
                and scheduler_binding.get("natural_trigger_verified") is True
            ),
            "event_row_run_ids_present": all(
                isinstance(event, dict) and bool(str(event.get("run_id") or "").strip())
                for event in events
            ),
            "data_quality_counts": data_quality_counts,
            "run_level_capture_receipt": capture_summary,
        },
        "task_scheduler_binding": scheduler_binding,
        "source_database_binding": source_database_binding,
        "freshness_summary": freshness_summary,
        "scheduled_pipeline_details": scheduled_details,
        "daily_market_capture": market_summary,
        "natural_outcomes": natural_outcomes,
        "cross_cutting_evidence": cross_cutting,
        "action_item_lifecycle_pair": action_item_lifecycle_pair,
        "associated_week": {
            "period_start": associated_week_start.isoformat(),
            "period_end": associated_week_end.isoformat(),
            "status": associated_week_status,
        },
        "verified_references": references,
        "runbook_evidence_inventory": inventory,
        "formal_evidence_credit_allowed": False,
        "production_scheduler_allowed": False,
        "interpretation": [
            "此套件保留自然日 bundle 的來源身分，並核對列出的引用檔案 bytes 與 SHA-256。",
            "各項狀態分開表示 degraded、wrapper failure、自然 outcome blocked、週期項目及缺件，不把內層完成包裝成整體通過。",
            "cross-cutting smoke/recovery 只作共用工程證據，不代表該操作日曾執行或完成對日覆核。",
            "Action Item lifecycle pair 只表示隔離工作副本的 lifecycle 與重複確認收據已核對；不表示 Owner 已覆核本操作日，也不授予正式資料或 Gate credit。",
            "來源 custody 的 prospective_capture_only、非正式資格與缺少全市場分母均保留，不推論 PIT 或全市場 coverage。",
            "Owner review 需針對本套件另行具名完成；自然 event 不代替人工作業紀錄。",
            "本工具不執行資料 pipeline、不寫資料庫、不補造歷史 PIT，也不授予 Gate 或 scheduler 權限。",
        ],
    }


def write_operation_day_runbook_package(
    package: dict[str, Any], output_path: str | Path
) -> Path:
    """Create a package file without replacing an existing artifact."""

    output = Path(output_path).expanduser().resolve(strict=False)
    output.parent.mkdir(parents=True, exist_ok=True)
    serialized = json.dumps(package, ensure_ascii=False, sort_keys=True, indent=2) + "\n"
    with output.open("x", encoding="utf-8", newline="\n") as handle:
        handle.write(serialized)
    return output
