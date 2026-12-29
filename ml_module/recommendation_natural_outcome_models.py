"""自然結果資料型別與 current-observed 唯讀收據投影。"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Mapping
from ml_module.recommendation_calibration_evidence import NaturalEvidenceReceiptReference, _hash_payload


@dataclass(frozen=True)
class RecommendationNaturalOutcomeResult:
    status: str
    reason: str
    capture_path: str
    evaluation_date: str
    matured_sample_count: int
    evidence: NaturalEvidenceReceiptReference | None = None
    diagnostics: tuple[str, ...] = ()
    capture_paths: tuple[str, ...] = ()

    def to_dict(self) -> dict[str, Any]:
        return {
            "schema_version": "recommendation-natural-outcome-result.v1",
            "status": self.status,
            "reason": self.reason,
            "capture_path": self.capture_path,
            "capture_paths": list(self.capture_paths),
            "evaluation_date": self.evaluation_date,
            "matured_sample_count": self.matured_sample_count,
            "evidence": self.evidence.to_dict() if self.evidence is not None else None,
            "diagnostics": list(self.diagnostics),
            "historical_replay_is_natural_evidence": False,
        }


@dataclass(frozen=True)
class PersonalNaturalOutcomeProjection:
    """一次個人捕獲的唯讀成熟投影；不建立 promotion／global evidence。"""

    status: str
    reason: str
    capture_id: str
    result_id: str
    policy_sha256: str
    candidate_id: str
    receipt_hash: str
    cost_scenario_hash: str
    evaluation_at: str
    evaluation_date: str
    endpoint_date: str | None
    matured_sample_count: int
    pending_sample_count: int
    outcomes: tuple[Mapping[str, Any], ...] = ()
    metrics: Mapping[str, int | None] | None = None
    diagnostics: tuple[str, ...] = ()
    after_cost_status: str = "unknown"

    def to_dict(self) -> dict[str, Any]:
        return {
            "schema_version": "recommendation-personal-natural-outcome-projection.v1",
            "status": self.status,
            "reason": self.reason,
            "capture_id": self.capture_id,
            "result_id": self.result_id,
            "policy_sha256": self.policy_sha256,
            "candidate_id": self.candidate_id,
            "receipt_hash": self.receipt_hash,
            "cost_scenario_hash": self.cost_scenario_hash,
            "evaluation_at": self.evaluation_at,
            "evaluation_date": self.evaluation_date,
            "horizon_sessions": 20,
            "endpoint_date": self.endpoint_date,
            "matured_sample_count": self.matured_sample_count,
            "pending_sample_count": self.pending_sample_count,
            "outcomes": [dict(item) for item in self.outcomes],
            "metrics": dict(self.metrics) if self.metrics is not None else None,
            "after_cost_status": self.after_cost_status,
            "diagnostics": list(self.diagnostics),
            "global_natural_evidence_created": False,
            "promotion_credit_created": False,
        }


@dataclass(frozen=True)
class _CurrentObservedOutcomeSource:
    feature_snapshot: Mapping[str, Any]
    source_contract_path: str
    source_contract_file_sha256: str
    source_contract_content_sha256: str
    source_contract_binding_sha256: str
    raw_snapshot: Any
    session_proof: Mapping[str, Any]
    endpoint_date: str
    database_sha256: str
    source_rows_sha256_by_table: Mapping[str, str]
    observed_at: str
    observed_date: str
    raw_snapshots_by_symbol: Mapping[str, Any] = field(default_factory=dict)
    query_batch_by_symbol: Mapping[str, Mapping[str, Any]] = field(default_factory=dict)
    query_batches: tuple[Mapping[str, Any], ...] = ()
    input_capture_schema_version: str = "recommendation-current-observed-input-capture.v1"

    def to_receipt_dict(self) -> dict[str, Any]:
        snapshot = self.feature_snapshot
        payload: dict[str, Any] = {
            "schema_version": snapshot.get("schema_version"),
            "cycle_id": snapshot.get("cycle_id"),
            "raw_run_id": snapshot.get("raw_run_id"),
            "source_date": snapshot.get("cycle_source_date"),
            "decision_date": snapshot.get("decision_date"),
            "feature_as_of_date": snapshot.get("feature_as_of_date"),
            "observed_at": self.observed_at,
            "local_observed_at": self.observed_at,
            "discovery_status_path": snapshot.get("discovery_status_path"),
            "discovery_status_sha256": snapshot.get("discovery_status_sha256"),
            "cycle_terminal_path": snapshot.get("cycle_terminal_path"),
            "cycle_terminal_sha256": snapshot.get("cycle_terminal_sha256"),
            "snapshot_database_path": snapshot.get("snapshot_database_path"),
            "snapshot_database_sha256": self.database_sha256,
            "snapshot_receipt_path": snapshot.get("snapshot_receipt_path"),
            "snapshot_receipt_sha256": snapshot.get("snapshot_receipt_sha256"),
            "source_context_envelope_path": snapshot.get("source_context_envelope_path"),
            "source_context_envelope_sha256": snapshot.get("source_context_envelope_sha256"),
            "feature_snapshot_sha256": snapshot.get("content_sha256"),
            "resolver_session_proof": dict(self.session_proof),
            "source_contract_path": self.source_contract_path,
            "source_contract_file_sha256": self.source_contract_file_sha256,
            "source_contract_content_sha256": self.source_contract_content_sha256,
            "source_contract_binding_sha256": self.source_contract_binding_sha256,
            "historical_pit_eligible": False,
            "formal_training_allowed": False,
            "current_restated": True,
            "research_only": True,
        }
        if self.input_capture_schema_version == "recommendation-current-observed-input-capture.v2":
            if snapshot.get("schema_version") == "recommendation-current-observed-feature-snapshot.v2":
                payload["composition_sha256"] = snapshot.get("composition_sha256")
            else:
                payload["feature_source_rows_sha256_by_table"] = dict(
                    snapshot.get("source_rows_sha256_by_table") or {}
                )
            payload["outcome_query_batches"] = [dict(batch) for batch in self.query_batches]
            payload["outcome_query_batches_sha256"] = _hash_payload(
                {
                    "schema_version": "recommendation-current-observed-outcome-query-composition.v1",
                    "capture_symbols": sorted(self.query_batch_by_symbol),
                    "batches": [dict(batch) for batch in self.query_batches],
                }
            )
        else:
            feature_source_hashes = snapshot.get("source_rows_sha256_by_table")
            payload["source_rows_sha256_by_table"] = dict(
                feature_source_hashes
                if isinstance(feature_source_hashes, Mapping)
                else self.source_rows_sha256_by_table
            )
            payload["outcome_query_source_rows_sha256_by_table"] = dict(
                self.source_rows_sha256_by_table
            )
            if snapshot.get("schema_version") == "recommendation-current-observed-feature-snapshot.v2":
                payload["composition_sha256"] = snapshot.get("composition_sha256")
        return payload


# 保留舊公開入口的序列化身分；舊模組明確 re-export 同一類別。
RecommendationNaturalOutcomeResult.__module__ = "ml_module.recommendation_natural_outcome_service"
PersonalNaturalOutcomeProjection.__module__ = "ml_module.recommendation_natural_outcome_service"
_CurrentObservedOutcomeSource.__module__ = "ml_module.recommendation_natural_outcome_service"


def _current_observed_outcome_receipt_body(
    *,
    status: str,
    reason: str,
    capture_path: str,
    capture_sha256: str,
    capture_id: str | None,
    capture_cycle_id: str | None,
    decision_date: str | None,
    evaluation_at: str,
    endpoint_date: str | None,
    outcomes: tuple[Mapping[str, Any], ...] | list[Mapping[str, Any]],
    pending_rows: tuple[Mapping[str, Any], ...] | list[Mapping[str, Any]],
    diagnostics: tuple[str, ...] | list[str],
    current_observed_snapshot: Mapping[str, Any] | None,
    source_contract_binding_sha256: str | None,
    capture_schema_version: str = "",
) -> dict[str, Any]:
    receipt_schema = (
        "recommendation-current-observed-natural-outcome-receipt.v2"
        if capture_schema_version == "recommendation-current-observed-input-capture.v2"
        else "recommendation-current-observed-natural-outcome-receipt.v1"
    )
    body: dict[str, Any] = {
        "schema_version": receipt_schema,
        "status": status,
        "reason": reason,
        "capture_path": capture_path,
        "capture_sha256": capture_sha256,
        "capture_id": capture_id,
        "capture_cycle_id": capture_cycle_id,
        "decision_date": decision_date,
        "evaluation_at": evaluation_at,
        "horizon_sessions": 20,
        "endpoint_date": endpoint_date,
        "matured_sample_count": len(outcomes),
        "pending_sample_count": len(pending_rows),
        "source_contract_binding_sha256": source_contract_binding_sha256,
        "source_available_at": None,
        "current_observed_snapshot": (
            dict(current_observed_snapshot) if current_observed_snapshot is not None else None
        ),
        "outcomes": [dict(row) for row in outcomes],
        "pending_rows": [dict(row) for row in pending_rows],
        "diagnostics": list(diagnostics),
        "current_restated": True,
        "historical_pit_eligible": False,
        "formal_training_allowed": False,
        "research_only": True,
        "natural_outcome_only": True,
        "historical_replay_is_natural_evidence": False,
        "promotion_credit_created": False,
    }
    body["receipt_content_sha256"] = _hash_payload(body)
    return body


def _current_outcome_source_binding(
    contract: Mapping[str, Any],
    receipt: Mapping[str, Any],
    snapshot: Mapping[str, Any],
) -> dict[str, Any]:
    contract_path = str(receipt.get("contract_path") or "")
    content_hash = str(receipt.get("contract_content_sha256") or "")
    file_hash = str(receipt.get("contract_file_sha256") or "")
    feature_hash = str(snapshot.get("content_sha256") or "")
    if not contract_path or not all(
        _is_current_outcome_sha256(item) for item in (content_hash, file_hash, feature_hash)
    ):
        raise ValueError("later current-observed source contract receipt pins are incomplete")
    binding: dict[str, Any] = {
        "schema_version": "recommendation-calibration-capture-source-binding.v2",
        "binding_mode": "current_observed",
        "contract_path": contract_path,
        "contract_content_sha256": content_hash,
        "contract_file_sha256": file_hash,
        "decision_date": contract.get("decision_date"),
        "symbols": list(contract.get("symbols", ()))
        if isinstance(contract.get("symbols"), (list, tuple))
        else [],
        "current_observed_feature_snapshot": dict(snapshot),
        "current_observed_feature_snapshot_sha256": feature_hash,
        "feature_snapshot_content_sha256": feature_hash,
        "historical_pit_eligible": False,
        "formal_training_allowed": False,
        "current_restated": True,
        "research_only": True,
        "source_semantics": "current_observed_outcome_source;not_historical_PIT",
    }
    for field_name in (
        "cycle_id",
        "raw_run_id",
        "cycle_source_date",
        "discovery_status_path",
        "discovery_status_sha256",
        "cycle_terminal_path",
        "cycle_terminal_sha256",
        "discovery_raw_run_id",
        "discovery_cycle_terminal_path",
        "discovery_cycle_terminal_sha256",
        "discovery_cycle_terminal_status",
        "reuse_source_identity",
        "snapshot_database_path",
        "snapshot_database_sha256",
        "snapshot_receipt_path",
        "snapshot_receipt_sha256",
        "source_context_envelope_path",
        "source_context_envelope_sha256",
        "feature_as_of_date",
        "observed_at",
        "feature_registry_id",
        "feature_registry_hash",
        "feature_schema_hash",
        "rows_sha256",
        "row_count",
    ):
        binding[field_name] = snapshot.get(field_name)
    if snapshot.get("schema_version") == "recommendation-current-observed-feature-snapshot.v2":
        binding["scope_mode"] = snapshot.get("scope_mode")
        binding["cohort_hash"] = snapshot.get("cohort_hash")
        binding["composition_sha256"] = snapshot.get("composition_sha256")
    elif "composition_sha256" in snapshot:
        binding["composition_sha256"] = snapshot.get("composition_sha256")
    return binding


def _is_current_outcome_sha256(value: object) -> bool:
    return (
        isinstance(value, str)
        and len(value) == 71
        and value.startswith("sha256:")
        and all(character in "0123456789abcdef" for character in value[7:])
    )
