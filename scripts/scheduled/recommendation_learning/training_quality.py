"""歷史重播與前瞻 evidence 的訓練品質揭露。"""

from __future__ import annotations
from pathlib import Path
from typing import Any, Mapping
from ml_module.recommendation_probability_transform import NULL_BENCHMARK_BASELINE_ID


_HISTORICAL_REPLAY_SOURCE_BLOCKERS = frozenset(
    {
        "technical_publication_time_unverified",
        "corporate_action_source_or_adjustment_unverified",
        "observed_liquidity_cost_missing_after_cost_target_unavailable",
        "observed_liquidity_cost_partial_after_cost_target_unavailable",
    }
)


def _clean_blockers(value: object) -> list[str]:
    if not isinstance(value, (list, tuple, set)):
        return []
    return list(dict.fromkeys(str(item) for item in value if str(item).strip()))


def _replay_sample_count(replay_result: Any) -> int:
    value = getattr(replay_result, "sample_count", None)
    if isinstance(value, int):
        return value
    samples = getattr(replay_result, "samples", ())
    try:
        return len(samples)
    except TypeError:
        return 0


def _build_training_quality(
    *,
    replay_result: Any,
    source_contract: Mapping[str, Any],
    manifest_path: Path,
    symbol_source: str,
    natural_training_sample_count: int,
    replay_selection_policy: str,
    dependency_check: Mapping[str, Any],
) -> dict[str, Any]:
    """Separate historical replay notes from prospective promotion lanes.

    Historical replay is intentionally never relabeled as forward evidence.
    The price-up lane can nevertheless become eligible for later authority
    promotion when the immutable prospective input contract is ready.  Cost
    and broker-actual lanes remain independent and visible blockers.
    """

    lanes_value = source_contract.get("lanes")
    lanes = lanes_value if isinstance(lanes_value, Mapping) else {}
    price_up_value = lanes.get("price_up_calibration")
    price_up = price_up_value if isinstance(price_up_value, Mapping) else {}
    after_cost_value = lanes.get("after_cost_calibration")
    after_cost = after_cost_value if isinstance(after_cost_value, Mapping) else {}
    actual_value = lanes.get("actual_execution")
    actual = actual_value if isinstance(actual_value, Mapping) else {}

    price_up_prospective_blockers = _clean_blockers(price_up.get("prospective_blockers"))
    price_up_prospective_ready = (
        price_up.get("prospective_status") == "ready"
        and not price_up_prospective_blockers
    )
    historical_replay_blockers = _clean_blockers(
        getattr(replay_result, "candidate_blockers", ())
    )
    # These are historical-contract explanations, not blockers for a new
    # source-bound price-up capture.  Keep them under the explicit historical
    # fields so they remain inspectable and cannot be mistaken for proof.
    candidate_gate_blockers = [
        blocker
        for blocker in historical_replay_blockers
        if blocker not in _HISTORICAL_REPLAY_SOURCE_BLOCKERS
    ]
    if not price_up_prospective_ready:
        candidate_gate_blockers.extend(
            ["prospective_price_up_source_not_ready", *price_up_prospective_blockers]
        )
    candidate_gate_blockers = list(dict.fromkeys(candidate_gate_blockers))

    after_cost_blockers = _clean_blockers(
        after_cost.get("prospective_blockers") or after_cost.get("blockers")
    )
    actual_execution_blockers = _clean_blockers(actual.get("blockers"))
    lane_status = {
        "price_up_calibration": {
            "status": price_up.get("status"),
            "prospective_status": price_up.get("prospective_status"),
            "prospective_blockers": price_up_prospective_blockers,
            "promotion_target": "price_up_calibration",
            "promotion_source_bound": price_up_prospective_ready,
        },
        "after_cost_calibration": {
            "status": after_cost.get("status"),
            "prospective_status": after_cost.get("prospective_status"),
            "blockers": after_cost_blockers,
            "requires_observed_cost": after_cost.get("requires_observed_cost") is True,
            "estimated_cost_is_not_observed": after_cost.get("estimated_cost_is_not_observed") is True,
            "promotion_target": "after_cost_calibration",
        },
        "actual_execution": {
            "status": actual.get("status"),
            "blockers": actual_execution_blockers,
            "requires_broker_fill_custody": actual.get("requires_broker_fill_custody") is True,
            "promotion_target": "actual_execution",
        },
    }
    replay_coverage = getattr(replay_result, "coverage", {})
    replay_coverage = replay_coverage if isinstance(replay_coverage, Mapping) else {}
    source_disclosures = getattr(replay_result, "source_disclosures", {})
    source_disclosures = source_disclosures if isinstance(source_disclosures, Mapping) else {}
    lookahead_checks = getattr(replay_result, "lookahead_checks", {})
    lookahead_checks = lookahead_checks if isinstance(lookahead_checks, Mapping) else {}
    return {
        "training_data_eligible": replay_result.training_data_eligible,
        # These two fields retain the historical-replay semantics.  A replay
        # result is never promoted to forward evidence by setting them true.
        "forward_evidence_eligible": replay_result.forward_evidence_eligible,
        "formal_candidate_eligible": replay_result.formal_candidate_eligible,
        "historical_replay_forward_evidence_eligible": replay_result.forward_evidence_eligible,
        "historical_replay_formal_candidate_eligible": replay_result.formal_candidate_eligible,
        "historical_replay_candidate_blockers": historical_replay_blockers,
        "candidate_blockers": candidate_gate_blockers,
        "prospective_source_contract_ready": price_up_prospective_ready,
        "prospective_price_up_promotion_ready": price_up_prospective_ready,
        "prospective_price_up_blockers": price_up_prospective_blockers,
        "after_cost_blockers": after_cost_blockers,
        "actual_execution_blockers": actual_execution_blockers,
        "lane_status": lane_status,
        "promotion_target": "price_up_calibration",
        "replay_dataset_id": replay_result.dataset_id,
        "replay_dataset_manifest_path": str(manifest_path),
        "replay_dataset_hash": replay_result.dataset_hash,
        "replay_sample_count": _replay_sample_count(replay_result),
        "replay_decision_date_count": len(replay_result.decision_dates),
        "replay_coverage": dict(replay_coverage),
        "source_disclosures": source_disclosures,
        "lookahead_checks": lookahead_checks,
        "dependency_check": dependency_check,
        "probability_baseline_id": NULL_BENCHMARK_BASELINE_ID,
        "symbol_source": symbol_source,
        "natural_training_sample_count": natural_training_sample_count,
        "replay_selection_policy": replay_selection_policy,
        "source_contract": dict(source_contract),
    }
