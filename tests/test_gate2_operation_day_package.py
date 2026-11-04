from __future__ import annotations

from hashlib import sha256
import json
import os
from pathlib import Path

import pytest

from app_module.evidence_event_importer_dtos import EvidenceCaptureRequest
from app_module.gate2_operation_day_package import (
    PACKAGE_SCHEMA,
    build_operation_day_runbook_package,
    write_operation_day_runbook_package,
)


def _digest(path: Path) -> str:
    return "sha256:" + sha256(path.read_bytes()).hexdigest()


def _digest_json(value: object) -> str:
    serialized = json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return "sha256:" + sha256(serialized.encode("utf-8")).hexdigest()


def _write_action_item_pair(
    references: Path,
    *,
    action_count: int = 5,
    dq_item_count: int | None = None,
) -> tuple[Path, Path, Path]:
    if dq_item_count is None:
        dq_item_count = action_count
    working_copy = references / "working-copy.db"
    working_copy.write_bytes(b"isolated working-copy fixture")
    normalized_path = os.path.normcase(str(working_copy.resolve())).casefold()
    source_identity = _digest_json({"resolved_source_path": normalized_path})
    review_id = "review-gate2-pair"
    review_hash = "sha256:" + "b" * 64
    action_ids = [f"action-{index}" for index in range(action_count)]
    events = []
    previous_hash = "sha256:" + "0" * 64
    for index, action_id in enumerate(action_ids):
        event = {
            "event_id": f"event-{index}",
            "recorded_at": f"2026-11-04T14:15:{index:02d}Z",
            "action_item_id": action_id,
            "review_id": review_id,
            "review_hash": review_hash,
            "period_start": "2026-10-29",
            "period_end": "2026-11-02",
            "source_database_identity": source_identity,
            "action_payload_sha256": "sha256:" + f"{index + 1:x}" * 64,
            "from_status": "open",
            "to_status": "follow_up",
            "actor_name": "Codex",
            "actor_role": "agent",
            "note": "保留待追蹤狀態",
            "previous_event_sha256": previous_hash,
            "formal_credit_authorized": False,
            "production_scheduler_allowed": False,
        }
        event["event_sha256"] = _digest_json(event)
        previous_hash = event["event_sha256"]
        events.append(event)

    lifecycle = references / "action_item_lifecycle.json"
    lifecycle.write_text(
        json.dumps(
            {
                "schema_version": "evidence-action-item-lifecycle.v1",
                "source_database_identity": source_identity,
                "candidate_only": True,
                "formal_credit_authorized": False,
                "production_scheduler_allowed": False,
                "downstream_eligibility": "none",
                "events": events,
            }
        ),
        encoding="utf-8",
    )
    idempotency = references / "action_item_idempotency_receipt.json"
    idempotency.write_text(
        json.dumps(
            {
                "working_copy": str(working_copy),
                "review_id": review_id,
                "working_copy_dq_item_count_before_after": dq_item_count,
                "working_copy_action_item_count_before_after": action_count,
                "action_items_planned": 0,
                "action_items_created_on_repeat": 0,
                "action_items_skipped_existing": action_count,
                "repeat_write_performed": False,
                "idempotency_verified": True,
                "production_scheduler_allowed": False,
                "formal_credit_authorized": False,
            }
        ),
        encoding="utf-8",
    )
    return lifecycle, idempotency, working_copy


def _write_fixture(tmp_path: Path) -> tuple[Path, Path]:
    bundle_root = tmp_path / "bundles"
    reference_root = tmp_path / "references"
    bundle_root.mkdir()
    reference_root.mkdir()
    freshness = reference_root / "freshness.json"
    freshness.write_text(
        json.dumps(
            {
                "decision_date": "2026-10-29",
                "checked_at": "2026-10-29T05:00:00-07:00",
                "read_only": True,
                "status": "ready",
                "stale_days": 0,
                "warnings": [],
                "errors": [],
                "source_statuses": [],
            }
        )
        + "\n",
        encoding="utf-8",
    )
    scheduled = reference_root / "scheduled.json"
    scheduled.write_text(
        json.dumps(
            {
                "decision_date": "2026-10-29",
                "dry_run": True,
                "status": "completed",
                "exit_code": 0,
                "pipeline_exit_code": 0,
                "writes_evidence_db": False,
                "production_scheduler_allowed": False,
                "source_coverage_basis": "fixture_basis",
                "source_coverage_blocking_gaps": [],
                "source_coverage_warnings": [],
                "pipeline_overall_status": "degraded",
                "paper_health_refresh_status": "blocked",
                "paper_health_refresh_receipt": {"blockers": ["paper_refresh_bad"]},
            }
        )
        + "\n",
        encoding="utf-8",
    )
    request = EvidenceCaptureRequest(
        source="all",
        decision_date="2026-10-29",
        as_of="2026-10-29",
        decision_at="2026-10-29T16:00:00+08:00",
        captured_at="2026-10-29T21:00:00+08:00",
        capture_mode="eod_research",
        confirm=True,
        dry_run=False,
    )
    context = request.capture_context
    assert context is not None
    event = {
        "decision_date": "2026-10-29",
        "event_date": "2026-10-29",
        "available_date": "2026-10-29",
        "data_quality": "observed",
        "event_id": "evt-1",
        "event_hash": "event-hash-1",
        "source_type": "recommendation_result",
        "source_id": "rec-1",
        "source_snapshot_id": "rec-1",
        "metadata": {"capture_context": context},
        "temporal_status": "verified",
    }
    rowset_hash = _digest_json([event])
    capture = reference_root / "capture.json"
    capture.write_text(
        json.dumps(
            {
                "receipt_schema_version": "decision-evidence-capture-receipt.v1",
                "receipt_status": "complete",
                "finalized": True,
                "status": "passed",
                **context,
                "decision_date": "2026-10-29",
                "run_id": "capture-run-1",
                "evidence": {"events_seen": 1, "persisted_capture_context": context},
                "snapshot": {
                    "status": "passed",
                    "snapshot_id": "dds-1",
                    "snapshot_hash": "sha256:" + "a" * 64,
                    "persisted_capture_context": context,
                },
            }
        ),
        encoding="utf-8",
    )
    bundle = {
        "schema_version": "baldr-gate2-operation-day-evidence-package.v1",
        "generated_at": "2026-10-30T08:00:00Z",
        "decision_date": "2026-10-29",
        "natural_capture": {
            "snapshot_status": "passed",
            "result_source_snapshot_identity_match": True,
            "result_id": "rec-1",
            "evidence_event_count": 1,
            "event_rowset_sha256": rowset_hash,
            "capture_run_id": "capture-run-1",
            "capture_context_hash": context["capture_context_hash"],
            "capture_context_identity_hash": context["capture_context_identity_hash"],
            "event_capture_context_hashes": [context["capture_context_hash"]],
            "event_attempt_binding": "semantic_context; event rows may predate this idempotent capture attempt",
            "data_quality_counts": {"observed": 1},
            "events": [event],
        },
        "artifact_references": [
            {
                "role": "decision_evidence_capture_receipt",
                "path": str(capture),
                "sha256": _digest(capture),
                "bytes": capture.stat().st_size,
            },
            {
                "role": "data_freshness_receipt",
                "path": str(freshness),
                "sha256": _digest(freshness),
                "bytes": freshness.stat().st_size,
            },
            {
                "role": "scheduled_evidence_pipeline_dry_run",
                "path": str(scheduled),
                "sha256": _digest(scheduled),
                "bytes": scheduled.stat().st_size,
            },
        ],
        "source_db_readback": {
            "mode": "sqlite mode=ro + query_only",
            "query_only": True,
            "file_set_fingerprint_before": "sha256:" + "2" * 64,
            "file_set_fingerprint_after": "sha256:" + "2" * 64,
            "event_rowset_sha256": rowset_hash,
            "event_row_count": 1,
            "capture_run_id": "capture-run-1",
        },
        "credit": {
            "formal_evidence_credit_allowed": False,
            "production_scheduler_allowed": False,
            "owner_reviewed": False,
        },
    }
    bundle_path = bundle_root / "operation-day.json"
    bundle_path.write_text(json.dumps(bundle), encoding="utf-8")
    return bundle_path, reference_root


def test_builds_explicit_gap_inventory_without_granting_credit(tmp_path: Path) -> None:
    bundle, references = _write_fixture(tmp_path)

    package = build_operation_day_runbook_package(
        bundle,
        authorized_bundle_root=bundle.parent,
        authorized_reference_roots=(references,),
    )

    assert package["schema_version"] == PACKAGE_SCHEMA
    assert package["decision_date"] == "2026-10-29"
    assert package["formal_evidence_credit_allowed"] is False
    assert package["production_scheduler_allowed"] is False
    inventory = {item["item_id"]: item for item in package["runbook_evidence_inventory"]}
    assert inventory["freshness_snapshot"]["status"] == "present_review_required"
    assert inventory["working_copy_smoke"]["status"] == "cross_cutting_evidence_missing"
    assert inventory["source_coverage_snapshot"]["status"] == "present_review_required"
    assert inventory["scheduled_pipeline_dry_run"]["status"] == "present_degraded"
    assert inventory["weekly_review_report"]["status"] == "weekly_review_due_missing"
    assert inventory["owner_review"]["status"] == "not_reviewed"
    assert package["scheduled_pipeline_details"]["source_coverage_basis"] == "fixture_basis"
    assert package["scheduled_pipeline_details"]["writes_evidence_db"] is False
    assert package["scheduled_pipeline_details"]["wrapper_failure_details"][
        "paper_health_refresh_blockers"
    ] == ["paper_refresh_bad"]
    assert package["source_database_binding"]["event_rowset_readback_verified"] is True
    assert package["source_database_binding"]["event_row_count"] == 1
    assert all(ref["status"] == "verified_reference" for ref in package["verified_references"])


def test_binds_task_scheduler_instance_to_capture_receipt(tmp_path: Path) -> None:
    bundle_path, references = _write_fixture(tmp_path)
    bundle = json.loads(bundle_path.read_text(encoding="utf-8"))
    capture_reference = next(
        item for item in bundle["artifact_references"]
        if item["role"] == "decision_evidence_capture_receipt"
    )
    capture_path = Path(capture_reference["path"])
    capture = json.loads(capture_path.read_text(encoding="utf-8"))
    capture.update(
        {
            "run_started_at": "2026-10-29T13:00:01.100Z",
            "run_completed_at": "2026-10-29T13:00:02.500Z",
            "process_identity": {"process_id": 901, "parent_process_id": 900},
        }
    )
    capture_path.write_text(json.dumps(capture), encoding="utf-8")
    capture_reference.update(sha256=_digest(capture_path), bytes=capture_path.stat().st_size)
    task_history_path = references / "task-scheduler-history.json"
    instance = "{12345678-1234-5678-9012-123456789abc}"
    event_specs = (
        (107, "2026-10-29T13:00:01.000Z", {"trigger_kind": "time_trigger"}),
        (129, "2026-10-29T13:00:01.010Z", {"action_pid": 900, "action_path": "cmd.exe"}),
        (100, "2026-10-29T13:00:01.020Z", {}),
        (200, "2026-10-29T13:00:01.030Z", {"action_pid": 900, "action_path": "cmd.exe"}),
        (201, "2026-10-29T13:00:03.000Z", {"action_pid": 900, "action_path": "cmd.exe", "return_code": 0}),
        (102, "2026-10-29T13:00:03.010Z", {}),
    )
    events = [
        {
            "event_id": event_id,
            "record_id": index + 1,
            "time_created_utc": timestamp,
            "task_name": r"\baldr-decision-evidence-capture-daily",
            "instance_id": instance,
            **details,
        }
        for index, (event_id, timestamp, details) in enumerate(event_specs)
    ]
    task_history_path.write_text(
        json.dumps(
            {
                "schema_version": "windows-task-scheduler-event-history.v1",
                "source_channel": "Microsoft-Windows-TaskScheduler/Operational",
                "read_only": True,
                "expected_task_path": r"\baldr-decision-evidence-capture-daily",
                "producer_receipt_sha256": _digest(capture_path),
                "events": events,
            }
        ),
        encoding="utf-8",
    )
    bundle["artifact_references"].append(
        {
            "role": "task_scheduler_run_history",
            "path": str(task_history_path),
            "sha256": _digest(task_history_path),
            "bytes": task_history_path.stat().st_size,
        }
    )
    bundle_path.write_text(json.dumps(bundle), encoding="utf-8")

    package = build_operation_day_runbook_package(
        bundle_path,
        authorized_bundle_root=bundle_path.parent,
        authorized_reference_roots=(references,),
    )

    inventory = {item["item_id"]: item for item in package["runbook_evidence_inventory"]}
    assert inventory["task_scheduler_origin"]["status"] == "verified"
    assert package["task_scheduler_binding"]["instance_id"] == instance
    assert package["natural_capture"]["task_scheduler_trigger_verified"] is True
    assert package["formal_evidence_credit_allowed"] is False


def test_cross_cutting_smoke_and_recovery_are_attached_without_day_credit(tmp_path: Path) -> None:
    bundle, references = _write_fixture(tmp_path)
    smoke = references / "smoke.json"
    smoke.write_text(
        json.dumps(
            {
                "schema_version": "baldr-weekly-runbook-artifact.v1",
                "artifact_role": "working_copy_smoke",
                "period_start": "2026-10-19",
                "period_end": "2026-10-25",
                "idempotency_check": {"passed": True},
                "source_identity_stable": True,
                "source_write_performed": False,
                "working_copy_write_performed": True,
                "working_copy_db_path": "C:/scratch/working-copy.db",
                "working_copy_fingerprint_after": "sha256:" + "3" * 64,
                "blocking_gaps": [],
            }
        ),
        encoding="utf-8",
    )
    recovery = references / "recovery.json"
    recovery.write_text(
        json.dumps(
            {
                "schema_version": "baldr.weekly_review_recovery_rehearsal.v1",
                "passed": True,
                "source_files_unchanged": True,
                "formal_credit_authorized": False,
                "task_scheduler_modified": False,
                "task_scheduler_api_called": False,
                "recovery": {
                    "database": {"restored": True, "quick_check_after": "ok", "weekly_review_identity_after": {"record_count": 3}},
                    "approval_projection": {"restored": True},
                },
                "source_db_path": "C:/scratch/working-copy.db",
                "source_projection_path": "C:/scratch/projection.json",
            }
        ),
        encoding="utf-8",
    )

    package = build_operation_day_runbook_package(
        bundle,
        authorized_bundle_root=bundle.parent,
        authorized_reference_roots=(references,),
        cross_cutting_artifacts={
            "working_copy_smoke": smoke,
            "backup_rollback_recovery": recovery,
        },
    )

    inventory = {item["item_id"]: item for item in package["runbook_evidence_inventory"]}
    assert inventory["working_copy_smoke"]["status"] == "cross_cutting_evidence_available"
    assert inventory["backup_rollback_recovery"]["status"] == "cross_cutting_evidence_available_day_binding_unverified"
    assert len(package["cross_cutting_evidence"]) == 2
    assert all(item["scope"] == "shared_engineering_evidence_not_operation_day_specific" for item in package["cross_cutting_evidence"])
    assert package["formal_evidence_credit_allowed"] is False


def test_action_item_lifecycle_pair_is_cross_cutting_and_hash_bound_without_gate_credit(
    tmp_path: Path,
) -> None:
    bundle, references = _write_fixture(tmp_path)
    lifecycle, idempotency, _working_copy = _write_action_item_pair(references)

    package = build_operation_day_runbook_package(
        bundle,
        authorized_bundle_root=bundle.parent,
        authorized_reference_roots=(references,),
        cross_cutting_artifacts={
            "action_item_lifecycle": lifecycle,
            "action_item_idempotency_receipt": idempotency,
        },
    )

    evidence = {item["artifact_role"]: item for item in package["cross_cutting_evidence"]}
    assert evidence["action_item_lifecycle"]["bytes"] == lifecycle.stat().st_size
    assert evidence["action_item_lifecycle"]["sha256"] == _digest(lifecycle)
    assert evidence["action_item_idempotency_receipt"]["bytes"] == idempotency.stat().st_size
    assert evidence["action_item_idempotency_receipt"]["sha256"] == _digest(idempotency)
    assert all(
        evidence[role]["scope"] == "shared_engineering_evidence_not_operation_day_specific"
        for role in ("action_item_lifecycle", "action_item_idempotency_receipt")
    )
    pair = package["action_item_lifecycle_pair"]
    assert pair["lifecycle_sha256"] == _digest(lifecycle)
    assert pair["idempotency_receipt_sha256"] == _digest(idempotency)
    assert pair["pair_sha256"] == _digest_json(
        {
            "schema_version": pair["schema_version"],
            "lifecycle_sha256": _digest(lifecycle),
            "idempotency_receipt_sha256": _digest(idempotency),
            "source_database_identity": pair["source_database_identity"],
            "review_id": pair["review_id"],
            "review_hash": pair["review_hash"],
            "period_start": pair["period_start"],
            "period_end": pair["period_end"],
            "action_item_count": 5,
        }
    )
    assert "original idempotency receipt has no schema version" in pair["pairing_semantics"]
    inventory = {item["item_id"]: item for item in package["runbook_evidence_inventory"]}
    assert inventory["action_item_lifecycle"]["scope"] == "cross_cutting"
    assert inventory["action_item_lifecycle"]["status"] == "cross_cutting_evidence_available"
    assert inventory["owner_review"]["status"] == "not_reviewed"
    assert inventory["review_identity_and_history"]["status"] == "missing"
    assert package["formal_evidence_credit_allowed"] is False
    assert package["production_scheduler_allowed"] is False


def test_action_item_lifecycle_pair_derives_counts_and_keeps_dq_count_independent(
    tmp_path: Path,
) -> None:
    bundle, references = _write_fixture(tmp_path)
    lifecycle, idempotency, _working_copy = _write_action_item_pair(
        references,
        action_count=3,
        dq_item_count=7,
    )

    package = build_operation_day_runbook_package(
        bundle,
        authorized_bundle_root=bundle.parent,
        authorized_reference_roots=(references,),
        cross_cutting_artifacts={
            "action_item_lifecycle": lifecycle,
            "action_item_idempotency_receipt": idempotency,
        },
    )

    pair = package["action_item_lifecycle_pair"]
    assert pair["action_item_count"] == 3
    idempotency_summary = next(
        item["summary"]
        for item in package["cross_cutting_evidence"]
        if item["artifact_role"] == "action_item_idempotency_receipt"
    )
    assert idempotency_summary["action_items_skipped_existing"] == 3
    assert idempotency_summary["working_copy_action_item_count_before_after"] == 3
    assert idempotency_summary["working_copy_dq_item_count_before_after"] == 7


def test_action_item_lifecycle_pair_requires_both_existing_files(tmp_path: Path) -> None:
    bundle, references = _write_fixture(tmp_path)
    lifecycle, idempotency, _working_copy = _write_action_item_pair(references)

    with pytest.raises(ValueError, match="must be supplied as a pair"):
        build_operation_day_runbook_package(
            bundle,
            authorized_bundle_root=bundle.parent,
            authorized_reference_roots=(references,),
            cross_cutting_artifacts={"action_item_lifecycle": lifecycle},
        )

    with pytest.raises(ValueError, match="is not a file"):
        build_operation_day_runbook_package(
            bundle,
            authorized_bundle_root=bundle.parent,
            authorized_reference_roots=(references,),
            cross_cutting_artifacts={
                "action_item_lifecycle": lifecycle,
                "action_item_idempotency_receipt": references / "missing-idempotency.json",
            },
        )


def test_action_item_lifecycle_pair_rejects_tampered_event_hash(tmp_path: Path) -> None:
    bundle, references = _write_fixture(tmp_path)
    lifecycle, idempotency, _working_copy = _write_action_item_pair(references)
    payload = json.loads(lifecycle.read_text(encoding="utf-8"))
    payload["events"][0]["note"] = "tampered without recomputing hash"
    lifecycle.write_text(json.dumps(payload), encoding="utf-8")

    with pytest.raises(ValueError, match="event hash chain is invalid"):
        build_operation_day_runbook_package(
            bundle,
            authorized_bundle_root=bundle.parent,
            authorized_reference_roots=(references,),
            cross_cutting_artifacts={
                "action_item_lifecycle": lifecycle,
                "action_item_idempotency_receipt": idempotency,
            },
        )


def test_action_item_lifecycle_pair_rejects_review_mismatch(tmp_path: Path) -> None:
    bundle, references = _write_fixture(tmp_path)
    lifecycle, idempotency, _working_copy = _write_action_item_pair(references)
    payload = json.loads(idempotency.read_text(encoding="utf-8"))
    payload["review_id"] = "different-review"
    idempotency.write_text(json.dumps(payload), encoding="utf-8")

    with pytest.raises(ValueError, match="review_id does not match"):
        build_operation_day_runbook_package(
            bundle,
            authorized_bundle_root=bundle.parent,
            authorized_reference_roots=(references,),
            cross_cutting_artifacts={
                "action_item_lifecycle": lifecycle,
                "action_item_idempotency_receipt": idempotency,
            },
        )


def test_action_item_lifecycle_pair_rejects_safety_flag_and_unallowed_path(
    tmp_path: Path,
) -> None:
    bundle, references = _write_fixture(tmp_path)
    lifecycle, idempotency, _working_copy = _write_action_item_pair(references)
    payload = json.loads(idempotency.read_text(encoding="utf-8"))
    payload["production_scheduler_allowed"] = True
    idempotency.write_text(json.dumps(payload), encoding="utf-8")

    with pytest.raises(ValueError, match="failed identity or safety checks"):
        build_operation_day_runbook_package(
            bundle,
            authorized_bundle_root=bundle.parent,
            authorized_reference_roots=(references,),
            cross_cutting_artifacts={
                "action_item_lifecycle": lifecycle,
                "action_item_idempotency_receipt": idempotency,
            },
        )

    payload["production_scheduler_allowed"] = False
    idempotency.write_text(json.dumps(payload), encoding="utf-8")
    outside = tmp_path / "outside-idempotency.json"
    outside.write_text(idempotency.read_text(encoding="utf-8"), encoding="utf-8")
    with pytest.raises(ValueError, match="escapes all authorized roots"):
        build_operation_day_runbook_package(
            bundle,
            authorized_bundle_root=bundle.parent,
            authorized_reference_roots=(references,),
            cross_cutting_artifacts={
                "action_item_lifecycle": lifecycle,
                "action_item_idempotency_receipt": outside,
            },
        )


def test_rejects_reference_hash_mismatch(tmp_path: Path) -> None:
    bundle, references = _write_fixture(tmp_path)
    payload = json.loads(bundle.read_text(encoding="utf-8"))
    payload["artifact_references"][0]["sha256"] = "sha256:" + "0" * 64
    bundle.write_text(json.dumps(payload), encoding="utf-8")

    with pytest.raises(ValueError, match="sha256 mismatch"):
        build_operation_day_runbook_package(
            bundle,
            authorized_bundle_root=bundle.parent,
            authorized_reference_roots=(references,),
        )


def test_rejects_reference_outside_authorized_roots(tmp_path: Path) -> None:
    bundle, references = _write_fixture(tmp_path)
    outside = tmp_path / "outside.json"
    outside.write_text("{}", encoding="utf-8")
    payload = json.loads(bundle.read_text(encoding="utf-8"))
    payload["artifact_references"][0]["path"] = str(outside)
    payload["artifact_references"][0]["sha256"] = _digest(outside)
    payload["artifact_references"][0]["bytes"] = outside.stat().st_size
    bundle.write_text(json.dumps(payload), encoding="utf-8")

    with pytest.raises(ValueError, match="escapes all authorized roots"):
        build_operation_day_runbook_package(
            bundle,
            authorized_bundle_root=bundle.parent,
            authorized_reference_roots=(references,),
        )


def test_rejects_mixed_operation_dates(tmp_path: Path) -> None:
    bundle, references = _write_fixture(tmp_path)
    payload = json.loads(bundle.read_text(encoding="utf-8"))
    payload["natural_capture"]["events"][0]["available_date"] = "2026-10-30"
    bundle.write_text(json.dumps(payload), encoding="utf-8")

    with pytest.raises(ValueError, match="mismatched available_date"):
        build_operation_day_runbook_package(
            bundle,
            authorized_bundle_root=bundle.parent,
            authorized_reference_roots=(references,),
        )


def test_writer_refuses_to_replace_existing_package(tmp_path: Path) -> None:
    target = tmp_path / "package.json"
    target.write_text("prior\n", encoding="utf-8")

    with pytest.raises(FileExistsError):
        write_operation_day_runbook_package({"schema_version": PACKAGE_SCHEMA}, target)

    assert target.read_text(encoding="utf-8") == "prior\n"
