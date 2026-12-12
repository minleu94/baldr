"""現行模型的 Capture、成熟證據、訓練列及績效核驗。"""

from __future__ import annotations

from datetime import date
from datetime import datetime
from pathlib import Path
from pathlib import Path as _Type_Path
from types import ModuleType
from typing import Any
from typing import Callable
from typing import Mapping
import hashlib

from data_module.ml_daily_price_revision_gate import DailyPriceSourceRevisionError
from data_module.ml_historical_snapshot_provider import MLHistoricalSnapshotProvider
from data_module.natural_maturity_session_resolver import NaturalMaturitySessionResolver
from ml_module.feature_registry import FeatureRegistry
from ml_module.recommendation_calibration_authority import RecommendationPromotionPolicy
from ml_module.recommendation_calibration_evidence import ActiveModelPredictionCaptureService
from ml_module.recommendation_calibration_evidence import RecommendationPredictionCaptureInput
from ml_module.recommendation_calibration_training import RecommendationCalibrationSample
from ml_module.recommendation_calibration_training import RecommendationCalibrationSample as _Type_RecommendationCalibrationSample
from ml_module.recommendation_cost_scenario import RecommendationCostScenario
from ml_module.recommendation_natural_outcome_service import RecommendationNaturalOutcomeService


def _capture_active_model_monitor(
    *,
    output_root: Path,
    data_root: Path,
    decision_date: date,
    captured_at: str,
    inputs: tuple[RecommendationPredictionCaptureInput, ...],
    fixed_round_trip_cost_bp: int | None,
    cost_scenario: RecommendationCostScenario | Mapping[str, Any] | None = None,
    source_contract_binding: Mapping[str, Any] | None = None,
    ActiveModelPredictionCaptureService: type[ActiveModelPredictionCaptureService],
    CORE_LONG_HISTORY_FEATURE_REGISTRY: FeatureRegistry,
    Path: type[Path],
    RecommendationPromotionPolicy: type[RecommendationPromotionPolicy],
    _capture_source_identity: Callable[..., dict[str, Any] | None],
    _source_contract_hash_payload: Callable[..., str],
    json: ModuleType,
    verify_saved_scheduled_snapshot_source_binding: Callable[..., None],
) -> dict[str, Any]:
    """Capture the actually delivered active output, even without a challenger."""

    pointer_path = Path(output_root).resolve() / "recommendation_learning" / "recommendation-calibration-active-pointer.json"
    pointer_status = "missing"
    try:
        pointer_payload = json.loads(pointer_path.read_text(encoding="utf-8"))
        if isinstance(pointer_payload, Mapping):
            pointer_status = str(pointer_payload.get("status") or "invalid")
    except (OSError, UnicodeError, json.JSONDecodeError):
        if pointer_path.is_file():
            return {
                "status": "failed",
                "reason": "active_pointer_invalid_json_fail_closed",
                "pointer_path": str(pointer_path),
            }
    if pointer_status != "active":
        return {"status": "skipped", "reason": "active_pointer_not_active"}
    try:
        from app_module.recommendation_calibration_consumer import RecommendationCalibrationConsumer

        consumer = RecommendationCalibrationConsumer(
            pointer_path=pointer_path,
            feature_schema=CORE_LONG_HISTORY_FEATURE_REGISTRY.canonical_schema,
            feature_registry_hash=CORE_LONG_HISTORY_FEATURE_REGISTRY.registry_hash,
            data_root=data_root,
        )
        if consumer.reload(decision_date=decision_date.isoformat()) != "active":
            return {
                "status": "failed",
                "reason": "active_pointer_fault_fail_closed",
                "pointer_path": str(pointer_path),
                "consumer_blocker": str(getattr(consumer, "_blocker", "active_pointer_unavailable")),
            }
        identity = consumer.active_identity(decision_date=decision_date.isoformat())
        if not isinstance(identity, Mapping):
            raise ValueError("active identity unavailable")
        candidate_id = str(identity.get("candidate_id") or "")
        if not candidate_id:
            raise ValueError("active candidate identity missing")
        current_binding_hash = (
            _source_contract_hash_payload(dict(source_contract_binding))
            if source_contract_binding is not None
            else ""
        )
        capture_name = (
            f"{candidate_id}-{current_binding_hash.split(':', 1)[-1][:20]}.json"
            if source_contract_binding is not None
            else f"{candidate_id}.json"
        )
        capture_path = (
            Path(output_root).resolve()
            / "recommendation_learning"
            / "active_captures"
            / decision_date.isoformat()
            / capture_name
        )
        if capture_path.is_file():
            from ml_module.recommendation_calibration_evidence import _verify_active_model_capture_payload

            payload = json.loads(capture_path.read_text(encoding="utf-8"))
            if not isinstance(payload, Mapping):
                raise ValueError("active model capture is not an object")
            _verify_active_model_capture_payload(payload, source_binding_verifier=verify_saved_scheduled_snapshot_source_binding)
            if source_contract_binding is not None and _capture_source_identity(
                payload.get("source_contract_binding")
            ) != _capture_source_identity(source_contract_binding):
                return {
                    "status": "failed",
                    "reason": "active_capture_exists_with_different_source_identity",
                    "capture_path": str(capture_path.resolve()),
                    "active_candidate_id": payload.get("active_candidate_id"),
                }
            return {
                "status": "already_captured",
                "capture_path": str(capture_path.resolve()),
                "capture_id": payload.get("capture_id"),
                "capture_hash": payload.get("capture_hash"),
                "row_count": len(payload.get("rows", [])),
                "active_candidate_id": payload.get("active_candidate_id"),
                "active_identity_hash": payload.get("active_identity_hash"),
                "capture_origin": payload.get("capture_origin"),
            }
        capture = ActiveModelPredictionCaptureService().capture(
            consumer=consumer,
            feature_schema=CORE_LONG_HISTORY_FEATURE_REGISTRY.canonical_schema,
            feature_registry_hash=CORE_LONG_HISTORY_FEATURE_REGISTRY.registry_hash,
            policy_hash=RecommendationPromotionPolicy().policy_hash,
            decision_date=decision_date.isoformat(),
            captured_at=captured_at,
            inputs=inputs,
            fixed_round_trip_cost_bp=fixed_round_trip_cost_bp,
            cost_scenario=cost_scenario,
            source_contract_binding=source_contract_binding,
            source_binding_verifier=verify_saved_scheduled_snapshot_source_binding,
        )
        capture.persist(capture_path)
        return {
            "status": "captured",
            "capture_path": str(capture_path.resolve()),
            "capture_id": capture.capture_id,
            "capture_hash": capture.capture_hash,
            "row_count": len(capture.rows),
            "active_candidate_id": capture.active_candidate_id,
            "active_identity_hash": capture.active_identity_hash,
            "active_pointer_version": capture.active_pointer_version,
            "capture_origin": capture.capture_origin,
        }
    except (OSError, RuntimeError, TypeError, ValueError, json.JSONDecodeError) as exc:
        return {
            "status": "failed",
            "reason": f"active_model_capture_failed:{type(exc).__name__}:{exc}",
            "pointer_path": str(pointer_path),
        }


def _scan_active_model_evidence(
    *,
    output_root: Path,
    data_root: Path,
    provider: MLHistoricalSnapshotProvider,
    source_db: Path,
    decision_date: date,
    active_capture_result: Mapping[str, Any] | None,
    session_resolver: NaturalMaturitySessionResolver,
    evaluation_at: datetime,
    CORE_LONG_HISTORY_FEATURE_REGISTRY: FeatureRegistry,
    DailyPriceSourceRevisionError: type[DailyPriceSourceRevisionError],
    Path: type[Path],
    _build_natural_outcome_service: Callable[..., RecommendationNaturalOutcomeService],
    _hash_payload_for_cli: Callable[..., str],
    json: ModuleType,
) -> dict[str, Any]:
    """Materialize the active model's matured monitoring window for this run."""

    pointer_path = Path(output_root).resolve() / "recommendation_learning" / "recommendation-calibration-active-pointer.json"
    try:
        pointer_payload = json.loads(pointer_path.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, json.JSONDecodeError):
        if pointer_path.is_file():
            return {
                "schema_version": "recommendation-natural-outcome-result.v1",
                "status": "failed",
                "reason": "active_pointer_invalid_json_fail_closed",
                "capture_path": str(Path(output_root).resolve() / "recommendation_learning" / "active_captures"),
                "capture_paths": [],
                "evaluation_date": decision_date.isoformat(),
                "matured_sample_count": 0,
                "evidence": None,
                "diagnostics": ["active_pointer_invalid_json_fail_closed"],
                "historical_replay_is_natural_evidence": False,
            }
        return {
            "schema_version": "recommendation-natural-outcome-result.v1",
            "status": "pending",
            "reason": "active_pointer_not_available",
            "capture_path": str(Path(output_root).resolve() / "recommendation_learning" / "active_captures"),
            "capture_paths": [],
            "evaluation_date": decision_date.isoformat(),
            "matured_sample_count": 0,
            "evidence": None,
            "diagnostics": ["active_pointer_not_available"],
            "historical_replay_is_natural_evidence": False,
        }
    if not isinstance(pointer_payload, Mapping) or pointer_payload.get("status") != "active":
        return {
            "schema_version": "recommendation-natural-outcome-result.v1",
            "status": "pending",
            "reason": "active_pointer_not_active",
            "capture_path": str(Path(output_root).resolve() / "recommendation_learning" / "active_captures"),
            "capture_paths": [],
            "evaluation_date": decision_date.isoformat(),
            "matured_sample_count": 0,
            "evidence": None,
            "diagnostics": ["active_pointer_not_active"],
            "historical_replay_is_natural_evidence": False,
        }
    try:
        from app_module.recommendation_calibration_consumer import RecommendationCalibrationConsumer

        consumer = RecommendationCalibrationConsumer(
            pointer_path=pointer_path,
            feature_schema=CORE_LONG_HISTORY_FEATURE_REGISTRY.canonical_schema,
            feature_registry_hash=CORE_LONG_HISTORY_FEATURE_REGISTRY.registry_hash,
            data_root=data_root,
        )
        if consumer.reload(decision_date=decision_date.isoformat()) != "active":
            return {
                "schema_version": "recommendation-natural-outcome-result.v1",
                "status": "failed",
                "reason": "active_pointer_fault_fail_closed",
                "capture_path": str(Path(output_root).resolve() / "recommendation_learning" / "active_captures"),
                "capture_paths": [],
                "evaluation_date": decision_date.isoformat(),
                "matured_sample_count": 0,
                "evidence": None,
                "diagnostics": [str(getattr(consumer, "_blocker", "active_pointer_unavailable"))],
                "historical_replay_is_natural_evidence": False,
            }
        identity = consumer.active_identity(decision_date=decision_date.isoformat())
        if not isinstance(identity, Mapping):
            raise ValueError("active identity unavailable")
        active_candidate_id = str(identity.get("candidate_id") or "")
        active_identity_hash = _hash_payload_for_cli(identity)
        active_effective_date = str(pointer_payload.get("effective_date") or "")[:10]
        if not active_candidate_id or not active_identity_hash or not active_effective_date:
            raise ValueError("active pointer identity is incomplete")
        evidence_path = (
            Path(output_root).resolve()
            / "recommendation_learning"
            / "active_evidence"
            / active_candidate_id
            / f"{decision_date.isoformat()}.json"
        )
        result = _build_natural_outcome_service(
            provider=provider,
            source_db=source_db,
            session_resolver=session_resolver,
            evaluation_at=evaluation_at,
        ).scan_and_build_active_model_evidence(
            output_root=output_root,
            evaluation_date=decision_date.isoformat(),
            output_path=evidence_path,
            active_candidate_id=active_candidate_id,
            active_identity_hash=active_identity_hash,
            active_effective_date=active_effective_date,
        )
        payload = result.to_dict()
        if active_capture_result:
            payload["capture_attempt"] = dict(active_capture_result)
        payload["active_identity_hash"] = active_identity_hash
        payload["active_candidate_id"] = active_candidate_id
        payload["monitoring_window_policy"] = "max(active_effective_date, evaluation_date-120 calendar days)"
        return payload
    except DailyPriceSourceRevisionError as exc:
        # A valid capture may have matured while the formal historical
        # revision gate is closed.  Keep that observation pending; do not
        # convert source qualification into an active-model failure or roll
        # back a model solely because the PIT-only label reader cannot use the
        # revised source yet.
        return {
            "schema_version": "recommendation-natural-outcome-result.v1",
            "status": "pending",
            "reason": "natural_outcome_waiting_for_revision_qualified_source",
            "capture_path": str(Path(output_root).resolve() / "recommendation_learning" / "active_captures"),
            "capture_paths": [],
            "evaluation_date": decision_date.isoformat(),
            "matured_sample_count": 0,
            "evidence": None,
            "diagnostics": [
                "formal_historical_source_revision_blocks_outcome_read",
                f"source_revision_reason:{type(exc).__name__}",
            ],
            "historical_replay_is_natural_evidence": False,
        }
    except (OSError, RuntimeError, TypeError, ValueError, json.JSONDecodeError) as exc:
        return {
            "schema_version": "recommendation-natural-outcome-result.v1",
            "status": "failed",
            "reason": f"active_model_evidence_failed:{type(exc).__name__}:{exc}",
            "capture_path": str(Path(output_root).resolve() / "recommendation_learning" / "active_captures"),
            "capture_paths": [],
            "evaluation_date": decision_date.isoformat(),
            "matured_sample_count": 0,
            "evidence": None,
            "diagnostics": ["active_model_evidence_failed_fail_closed"],
            "historical_replay_is_natural_evidence": False,
        }


def _hash_payload_for_cli(
    payload: Any,
    *,
    json: ModuleType,
) -> str:
    import hashlib

    return "sha256:" + hashlib.sha256(
        json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")
    ).hexdigest()


def _load_active_model_training_samples(
    *,
    output_root: Path,
    feature_count: int,
    fixed_round_trip_cost_bp: int | None,
    training_as_of: str,
    data_root: Path | None,
    source_db: Path,
    seen_keys: set[tuple[str, str, int, str]],
    seen_rows: set[str],
    cost_scenario: RecommendationCostScenario | Mapping[str, Any] | None = None,
    AFTER_COST_NULL_BENCHMARK_BASELINE_ID: str,
    AFTER_COST_NULL_BENCHMARK_PROBABILITY_BP: int,
    CORE_LONG_HISTORY_FEATURE_REGISTRY: FeatureRegistry,
    NULL_BENCHMARK_BASELINE_ID: str,
    NULL_BENCHMARK_PROBABILITY_BP: int,
    Path: type[Path],
    RecommendationCalibrationSample: type[RecommendationCalibrationSample],
    _hash_payload_for_cli: Callable[..., str],
    _metadata_int_or_none: Callable[..., int | None],
    cost_scenario_from_metadata: Callable[..., RecommendationCostScenario],
    date: type[date],
    json: ModuleType,
    normalize_cost_scenario: Callable[..., RecommendationCostScenario],
    verify_active_model_evidence_payload: Callable[..., None],
) -> tuple[RecommendationCalibrationSample, ...]:
    """Return matured post-adoption rows without leaking active predictions.

    Active monitor receipts contain the feature vector and the independently
    observed outcome.  They are valid future training evidence only after the
    label availability cutoff and only while the same active identity is
    reloadable.  The delivered active probability is deliberately not used as
    a rule baseline: the dataset uses the named null benchmark contract.
    """

    root = Path(output_root).resolve()
    pointer_path = root / "recommendation_learning" / "recommendation-calibration-active-pointer.json"
    try:
        expected_scenario = normalize_cost_scenario(
            cost_scenario,
            fixed_round_trip_cost_bp=(
                fixed_round_trip_cost_bp if cost_scenario is None else None
            ),
        )
        pointer = json.loads(pointer_path.read_text(encoding="utf-8"))
        if not isinstance(pointer, Mapping) or pointer.get("status") != "active":
            return ()
        candidate_id = str(pointer.get("candidate_id") or "")
        effective_date = date.fromisoformat(str(pointer.get("effective_date") or "")[:10])
        if not candidate_id:
            return ()
        pointer_scenario = cost_scenario_from_metadata(
            pointer,
            fixed_round_trip_cost_bp=_metadata_int_or_none(
                pointer.get("fixed_round_trip_cost_bp")
            ),
        )
        if pointer_scenario.is_estimated != expected_scenario.is_estimated:
            return ()
        if pointer_scenario.scenario_hash != expected_scenario.scenario_hash:
            return ()
        from app_module.recommendation_calibration_consumer import RecommendationCalibrationConsumer

        consumer = RecommendationCalibrationConsumer(
            pointer_path=pointer_path,
            feature_schema=CORE_LONG_HISTORY_FEATURE_REGISTRY.canonical_schema,
            feature_registry_hash=CORE_LONG_HISTORY_FEATURE_REGISTRY.registry_hash,
            data_root=data_root,
        )
        cutoff = date.fromisoformat(str(training_as_of)[:10])
        if consumer.reload(decision_date=cutoff.isoformat()) != "active":
            return ()
        identity = consumer.active_identity(decision_date=cutoff.isoformat())
        if not isinstance(identity, Mapping) or str(identity.get("candidate_id") or "") != candidate_id:
            return ()
        identity_hash = _hash_payload_for_cli(identity)
        evidence_root = root / "recommendation_learning" / "active_evidence" / candidate_id
        if not evidence_root.is_dir():
            return ()
        samples: list[_Type_RecommendationCalibrationSample] = []
        for evidence_path in sorted(evidence_root.glob("*.json")):
            try:
                payload = json.loads(evidence_path.read_text(encoding="utf-8"))
                if not isinstance(payload, Mapping) or payload.get("status") != "matured":
                    continue
                verify_active_model_evidence_payload(
                    payload,
                    active_candidate_id=candidate_id,
                    active_identity_hash=identity_hash,
                    decision_date=cutoff.isoformat(),
                    expected_db_path=source_db,
                )
                payload_scenario = cost_scenario_from_metadata(
                    payload,
                    fixed_round_trip_cost_bp=_metadata_int_or_none(
                        payload.get("fixed_round_trip_cost_bp")
                    ),
                )
                if payload_scenario.scenario_hash != expected_scenario.scenario_hash:
                    continue
                comparisons = payload.get("comparisons")
                if not isinstance(comparisons, list):
                    continue
                for comparison in comparisons:
                    if not isinstance(comparison, Mapping):
                        continue
                    row_id = str(comparison.get("capture_row_id") or "")
                    decision = str(comparison.get("capture_as_of_date") or "")[:10]
                    label_available = str(comparison.get("label_available_date") or "")[:10]
                    row_seen_key = f"{payload_scenario.scenario_hash}:{row_id}"
                    if not row_id or row_seen_key in seen_rows or not decision or not label_available:
                        continue
                    if date.fromisoformat(decision) < effective_date:
                        continue
                    if date.fromisoformat(label_available) > cutoff:
                        continue
                    symbol = str(comparison.get("symbol") or "")
                    feature_values = comparison.get("feature_values")
                    benchmark = comparison.get("benchmark_return_bp")
                    stock_return = comparison.get("stock_return_bp")
                    if (
                        not symbol
                        or not isinstance(feature_values, list)
                        or len(feature_values) != feature_count
                        or benchmark is None
                        or stock_return is None
                    ):
                        continue
                    key = (symbol, decision, 20, payload_scenario.scenario_hash)
                    if key in seen_keys:
                        continue
                    liquidity = comparison.get("observed_liquidity_cost_bp")
                    if comparison.get("observed_liquidity_cost_source") is None:
                        liquidity = None
                    estimated = payload_scenario.is_estimated
                    sample = RecommendationCalibrationSample.from_forward_return(
                        row_id=f"natural-active-forward:{candidate_id}:{row_id}",
                        symbol=symbol,
                        decision_date=decision,
                        feature_as_of_date=str(comparison.get("feature_as_of_date") or "")[:10],
                        feature_available_date=str(comparison.get("feature_available_date") or "")[:10],
                        label_end_date=str(comparison.get("label_end_date") or "")[:10],
                        label_available_date=label_available,
                        feature_values=tuple(None if value is None else int(value) for value in feature_values),
                        stock_return_bp=int(stock_return),
                        benchmark_return_bp=int(benchmark),
                        fixed_round_trip_cost_bp=(
                            None
                            if estimated
                            else int(payload.get("fixed_round_trip_cost_bp", fixed_round_trip_cost_bp))
                        ),
                        cost_scenario=(payload_scenario if estimated else None),
                        cost_estimate=(
                            {
                                "estimated_buy_cost_twd": comparison.get("estimated_buy_cost_twd"),
                                "estimated_sell_cost_twd": comparison.get("estimated_sell_cost_twd"),
                                "estimated_round_trip_cost_twd": comparison.get(
                                    "estimated_round_trip_cost_twd"
                                ),
                                "estimated_round_trip_cost_bp": comparison.get(
                                    "estimated_round_trip_cost_bp"
                                ),
                                "gross_buy_amount_twd": comparison.get("gross_buy_amount_twd"),
                                "gross_sell_amount_twd": comparison.get("gross_sell_amount_twd"),
                                "net_profit_twd": comparison.get("net_profit_twd"),
                                "market_replay_date": comparison.get("market_replay_date") or decision,
                            }
                            if estimated
                            else None
                        ),
                        estimated_buy_cost_twd=(
                            comparison.get("estimated_buy_cost_twd") if estimated else None
                        ),
                        estimated_sell_cost_twd=(
                            comparison.get("estimated_sell_cost_twd") if estimated else None
                        ),
                        estimated_round_trip_cost_twd=(
                            comparison.get("estimated_round_trip_cost_twd") if estimated else None
                        ),
                        estimated_round_trip_cost_bp=(
                            comparison.get("estimated_round_trip_cost_bp") if estimated else None
                        ),
                        net_profit_twd=(comparison.get("net_profit_twd") if estimated else None),
                        market_replay_date=(
                            str(comparison.get("market_replay_date") or decision)[:10]
                            if estimated
                            else None
                        ),
                        observed_liquidity_cost_bp=(int(liquidity) if liquidity is not None else None),
                        rule_probability_bp=NULL_BENCHMARK_PROBABILITY_BP,
                        rule_after_cost_probability_bp=(
                            AFTER_COST_NULL_BENCHMARK_PROBABILITY_BP
                            if liquidity is not None
                            else None
                        ),
                        rule_after_cost_baseline_id=(
                            AFTER_COST_NULL_BENCHMARK_BASELINE_ID
                            if liquidity is not None
                            else None
                        ),
                        rule_baseline_id=NULL_BENCHMARK_BASELINE_ID,
                        source_quality="natural_forward_active_model",
                    )
                    samples.append(sample)
                    seen_rows.add(row_seen_key)
                    seen_keys.add(key)
            except (OSError, UnicodeError, json.JSONDecodeError, TypeError, ValueError, KeyError):
                continue
        return tuple(samples)
    except (OSError, UnicodeError, json.JSONDecodeError, TypeError, ValueError, KeyError):
        return ()


def _inspect_active_model_performance(
    *,
    output_root: Path,
    data_root: Path | None,
    decision_date: date,
    policy: RecommendationPromotionPolicy,
    source_db: Path,
    CORE_LONG_HISTORY_FEATURE_REGISTRY: FeatureRegistry,
    Path: type[Path],
    _hash_payload_for_cli: Callable[..., str],
    date: type[date],
    json: ModuleType,
    verify_active_model_evidence_payload: Callable[..., None],
) -> dict[str, Any]:
    pointer_path = Path(output_root).resolve() / "recommendation_learning" / "recommendation-calibration-active-pointer.json"
    if not pointer_path.is_file():
        return {
            "status": "clean",
            "reason": "no_active_model_pointer",
            "diagnostics": ("active_model_performance_not_applicable",),
        }
    try:
        pointer = json.loads(pointer_path.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, json.JSONDecodeError):
        return {
            "status": "failed",
            "reason": "active_pointer_invalid_json_fail_closed",
            "diagnostics": ("active_model_pointer_fault",),
        }
    if not isinstance(pointer, Mapping):
        return {
            "status": "failed",
            "reason": "active_pointer_invalid_payload_fail_closed",
            "diagnostics": ("active_model_pointer_fault",),
        }
    if pointer.get("status") != "active":
        if pointer.get("status") in {"rule_only", "none", ""}:
            return {
                "status": "clean",
                "reason": "no_active_model_pointer",
                "diagnostics": ("active_model_performance_not_applicable",),
            }
        return {
            "status": "failed",
            "reason": "active_pointer_status_invalid_fail_closed",
            "diagnostics": ("active_model_pointer_fault",),
        }
    try:
        from app_module.recommendation_calibration_consumer import RecommendationCalibrationConsumer

        consumer = RecommendationCalibrationConsumer(
            pointer_path=pointer_path,
            feature_schema=CORE_LONG_HISTORY_FEATURE_REGISTRY.canonical_schema,
            feature_registry_hash=CORE_LONG_HISTORY_FEATURE_REGISTRY.registry_hash,
            data_root=data_root,
        )
        if consumer.reload(decision_date=decision_date.isoformat()) != "active":
            return {
                "status": "failed",
                "reason": "active_pointer_fault_fail_closed",
                "diagnostics": (str(getattr(consumer, "_blocker", "active_model_pointer_fault")),),
            }
        identity = consumer.active_identity(decision_date=decision_date.isoformat())
        if not isinstance(identity, Mapping):
            raise ValueError("active identity unavailable")
        candidate_id = str(identity.get("candidate_id") or "")
        identity_hash = _hash_payload_for_cli(identity)
        effective_date = date.fromisoformat(str(pointer.get("effective_date") or "")[:10])
    except (OSError, RuntimeError, TypeError, ValueError, json.JSONDecodeError) as exc:
        return {
            "status": "failed",
            "reason": f"active_pointer_fault_fail_closed:{type(exc).__name__}",
            "diagnostics": ("active_model_pointer_fault",),
        }
    evidence_root = Path(output_root).resolve() / "recommendation_learning" / "active_evidence" / candidate_id
    latest: Mapping[str, Any] | None = None
    latest_path: _Type_Path | None = None
    invalid_receipt = False
    for path in sorted(evidence_root.glob("*.json"), reverse=True) if evidence_root.is_dir() else ():
        try:
            payload = json.loads(path.read_text(encoding="utf-8"))
            if not isinstance(payload, Mapping) or payload.get("status") != "matured":
                continue
            verify_active_model_evidence_payload(
                payload,
                active_candidate_id=candidate_id,
                active_identity_hash=identity_hash,
                decision_date=decision_date.isoformat(),
                expected_db_path=source_db,
            )
            if date.fromisoformat(str(payload.get("window_start_date") or "")[:10]) < effective_date:
                raise ValueError("active evidence window predates active adoption")
            if date.fromisoformat(str(payload.get("as_of_date") or "")[:10]) > decision_date:
                continue
            if int(payload.get("matured_sample_count", 0)) <= 0:
                continue
        except (OSError, UnicodeError, json.JSONDecodeError, TypeError, ValueError):
            invalid_receipt = True
            continue
        latest = payload
        latest_path = path
        break
    if latest is None:
        if invalid_receipt:
            return {
                "status": "failed",
                "reason": "active_model_evidence_invalid_fail_closed",
                "diagnostics": ("active_model_evidence_integrity_fault",),
            }
        return {
            "status": "pending",
            "reason": "active_model_performance_has_no_matured_receipt",
            "active_candidate_id": candidate_id,
            "active_identity_hash": identity_hash,
            "diagnostics": ("active_model_performance_pending_natural_time",),
        }
    count = int(latest.get("matured_sample_count", 0))
    date_count = int(latest.get("matured_unique_decision_date_count", 0))
    if count < policy.minimum_natural_matured_samples or date_count < policy.minimum_natural_matured_decision_dates:
        return {
            "status": "pending",
            "reason": "active_model_performance_maturity_insufficient",
            "active_candidate_id": candidate_id,
            "active_identity_hash": identity_hash,
            "evidence_path": str(latest_path) if latest_path else None,
            "matured_sample_count": count,
            "matured_decision_date_count": date_count,
            "diagnostics": ("active_model_performance_pending_threshold",),
        }
    gap = int(latest.get("observed_calibration_gap_bp", 0))
    if gap > policy.maximum_calibration_gap_bp:
        return {
            "status": "drifted",
            "reason": "active_model_natural_performance_breached_threshold",
            "active_candidate_id": candidate_id,
            "active_identity_hash": identity_hash,
            "evidence_path": str(latest_path) if latest_path else None,
            "matured_sample_count": count,
            "matured_decision_date_count": date_count,
            "observed_brier_bp": int(latest.get("observed_brier_bp", 0)),
            "observed_calibration_gap_bp": gap,
            "diagnostics": ("active_model_performance_threshold_breached",),
        }
    return {
        "status": "clean",
        "reason": "active_model_natural_performance_within_threshold",
        "active_candidate_id": candidate_id,
        "active_identity_hash": identity_hash,
        "evidence_path": str(latest_path) if latest_path else None,
        "matured_sample_count": count,
        "matured_decision_date_count": date_count,
        "observed_brier_bp": int(latest.get("observed_brier_bp", 0)),
        "observed_calibration_gap_bp": gap,
        "diagnostics": ("active_model_performance_observed",),
    }
