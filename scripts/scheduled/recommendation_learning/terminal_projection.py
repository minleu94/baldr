"""排程子程序可回傳的有界狀態與來源資訊投影。"""

from __future__ import annotations
from typing import Any, Mapping


def _terminal_projection_fields(value: object, fields: tuple[str, ...]) -> dict[str, object]:
    if not isinstance(value, Mapping):
        raise ValueError("parent_terminal_projection_mapping_missing")
    projected: dict[str, object] = {}
    for field in fields:
        item = value.get(field)
        if item is None or type(item) in {bool, int}:
            projected[field] = item
        elif type(item) is str:
            if len(item) > 1024:
                raise ValueError("parent_terminal_projection_string_over_bound")
            projected[field] = item
        else:
            raise ValueError("parent_terminal_projection_field_type_invalid")
    return projected


def _parent_terminal_child_projection(payload: Mapping[str, Any]) -> dict[str, object]:
    """以明確白名單保留 Bank wrapper 的 gate 欄位，不複製診斷列資料。"""
    run = _terminal_projection_fields(
        payload.get("run"),
        (
            "run_id", "status", "reason", "receipt_path", "latest_status_path",
            "dataset_id", "dataset_hash", "candidate_id", "candidate_root",
            "training_lineage_manifest_hash", "training_lineage_manifest_path",
            "training_lineage_status", "decision", "decision_reason", "idempotent_replay",
        ),
    )
    dependencies_value = payload.get("dependencies")
    dependencies = _terminal_projection_fields(
        dependencies_value,
        ("data_status", "outcome_status", "drift_status", "recovery_policy"),
    )
    if isinstance(dependencies_value, Mapping):
        contract_value = dependencies_value.get("source_contract")
        if isinstance(contract_value, Mapping):
            contract = _terminal_projection_fields(
                contract_value,
                (
                    "status", "reason", "decision_date", "contract_sha256", "checked_at",
                    "availability_cutoff_at", "history_start_date", "replay_start_date", "replay_end_date",
                ),
            )
            for key, fields in (
                ("technical", (
                    "status", "reason", "verified", "publication_time_verified",
                    "prospective_available", "latest_receipt_source_date", "technical_input_cutoff_max",
                )),
                ("corporate_actions", (
                    "status", "reason", "official_event_publication_verified", "formal_source_contract_verified",
                )),
            ):
                nested_value = contract_value.get(key)
                if isinstance(nested_value, Mapping):
                    nested = _terminal_projection_fields(nested_value, fields)
                    if key == "technical":
                        feature_value = nested_value.get("prospective_feature_snapshot")
                        if isinstance(feature_value, Mapping):
                            nested["prospective_feature_snapshot"] = _terminal_projection_fields(
                                feature_value,
                                ("status", "verified", "reason", "captured_at", "rows_sha256", "content_sha256", "row_count"),
                            )
                    else:
                        adjustment_value = nested_value.get("adjustment_custody")
                        if isinstance(adjustment_value, Mapping):
                            nested["adjustment_custody"] = _terminal_projection_fields(
                                adjustment_value,
                                ("status", "reason", "verified", "manifest_path", "manifest_sha256", "available_at", "row_count"),
                            )
                        event_value = nested_value.get("event_publication")
                        if isinstance(event_value, Mapping):
                            event_projection = _terminal_projection_fields(
                                event_value,
                                (
                                    "status", "reason", "publication_id", "manifest_path",
                                    "manifest_file_sha256", "manifest_hash", "canonical_events_hash",
                                    "consumer_binding_mode", "consumer_binding_verified",
                                    "consumer_binding_reason", "aggregate_run_id",
                                    "invocation_stdout_artifact_path", "invocation_stdout_sha256",
                                ),
                            )
                            for binding_key in ("expected_publication", "observed_publication"):
                                binding_value = event_value.get(binding_key)
                                if isinstance(binding_value, Mapping):
                                    event_projection[binding_key] = _terminal_projection_fields(
                                        binding_value,
                                        (
                                            "publication_id", "manifest_path", "manifest_hash",
                                            "manifest_file_hash", "canonical_events_hash",
                                        ),
                                    )
                            nested["event_publication"] = event_projection
                    contract[key] = nested
            lanes_value = contract_value.get("lanes")
            if isinstance(lanes_value, Mapping):
                lane_value = lanes_value.get("price_up_calibration")
                if isinstance(lane_value, Mapping):
                    lane = _terminal_projection_fields(lane_value, ("prospective_status", "status", "reason"))
                    blockers = lane_value.get("prospective_blockers") or lane_value.get("blockers")
                    if isinstance(blockers, list):
                        lane["blocker_count"] = len(blockers)
                    contract["lanes"] = {"price_up_calibration": lane}
            dependencies["source_contract"] = contract
        source_receipt = dependencies_value.get("source_contract_receipt")
        if isinstance(source_receipt, Mapping):
            dependencies["source_contract_receipt"] = _terminal_projection_fields(
                source_receipt,
                ("status", "reason", "contract_path", "contract_content_sha256", "contract_file_sha256", "contract_sha256", "decision_date", "checked_at", "availability_cutoff_at"),
            )
        diagnostics = dependencies_value.get("diagnostics")
        if isinstance(diagnostics, list):
            dependencies["diagnostic_count"] = len(diagnostics)
            dependencies["source_failure_diagnostic_present"] = any(
                "source" in str(item).lower() and "failed" in str(item).lower()
                for item in diagnostics
            )
    def record(key: str, fields: tuple[str, ...]) -> dict[str, object]:
        value = payload.get(key)
        return _terminal_projection_fields(value, fields) if isinstance(value, Mapping) else {}

    pointer_fields = (
        "status", "reason", "candidate_id", "candidate_root", "model_path", "artifact_path",
        "artifact_sha256", "manifest_path", "manifest_sha256", "cost_scenario_hash", "updated_at", "created_at",
    )
    evidence_fields = (
        "status", "reason", "checked_at", "decision_date", "source_date", "candidate_id", "model_id",
        "matured_count", "pending_count", "failed_count", "eligible_count", "row_count", "sample_count",
        "report_path", "receipt_path", "evidence_path", "evidence_sha256", "source_contract_sha256", "available_at",
    )
    live_capture = _terminal_projection_fields(
        payload.get("live_capture"),
        ("status", "reason", "checked_at", "decision_date", "source_contract_hash", "candidate_id", "capture_path", "capture_id", "capture_hash", "active_model_monitor_status", "active_model_monitor_reason"),
    )
    top = _terminal_projection_fields(
        payload,
        (
            "schema_version", "decision_date", "decision_timezone", "cost_scenario_hash",
            "symbol_source", "run_scope", "capture_scope", "experiment_scope", "recoverable",
            "formal_order_allowed", "shadow_only", "error", "decision", "decision_reason",
            "source_policy", "formal_pit", "promotion_eligible", "formal_run_status",
            "formal_training_performed", "gross_return_no_cost", "research_receipt_path",
            "research_receipt_sha256",
        ),
    )
    projection: dict[str, object] = {
        **top,
        "run": run,
        "dependencies": dependencies,
        "live_capture": live_capture,
        "active_pointer": record("active_pointer", pointer_fields),
        "challenger": record("challenger", pointer_fields),
        "natural_evidence": record("natural_evidence", evidence_fields),
        "active_model_natural_evidence": record("active_model_natural_evidence", evidence_fields),
        "after_close_research_entry": (
            _terminal_projection_fields(
                payload.get("after_close_research_entry"),
                (
                    "status", "reason", "source_policy", "formal_pit",
                    "promotion_eligible", "gross_return_no_cost",
                    "decision_cutoff_at", "source_availability_cutoff_at",
                ),
            )
            if isinstance(payload.get("after_close_research_entry"), Mapping)
            else {}
        ),
        "terminal_projection": {"schema_version": "banktaiwan-child-projection.v1"},
    }
    required = ("run_id", "status", "receipt_path")
    if any(not run.get(key) for key in required) or not payload.get("decision_date") or not payload.get("cost_scenario_hash"):
        raise ValueError("parent_terminal_projection_identity_missing")
    if type(payload.get("formal_order_allowed")) is not bool or type(payload.get("shadow_only")) is not bool:
        raise ValueError("parent_terminal_projection_lane_flags_missing")
    if (
        type(live_capture.get("status")) is not str
        or not live_capture.get("status")
        or any(type(dependencies.get(field)) is not str for field in ("data_status", "outcome_status", "drift_status"))
    ):
        raise ValueError("parent_terminal_projection_gate_fields_missing")
    return projection
