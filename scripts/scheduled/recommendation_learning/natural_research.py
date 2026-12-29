"""收集每日 Capture 與已成熟自然結果，供研究及訓練讀取。"""

from __future__ import annotations

from datetime import date
from datetime import datetime
from datetime import time
from datetime import timezone
from datetime import tzinfo
from pathlib import Path
from pathlib import Path as _Type_Path
from types import ModuleType
from typing import Any
from typing import Callable
from typing import Mapping
import argparse

from data_module.config import TWStockConfig
from data_module.ml_historical_snapshot_provider import MLHistoricalSnapshotProvider
from data_module.natural_maturity_session_resolver import NaturalMaturitySessionResolver
from data_module.official_trading_calendar import OfficialTradingCalendar
from ml_module.feature_registry import FeatureRegistry
from ml_module.historical_feature_builder import HistoricalFeatureBuilder
from ml_module.recommendation_calibration_authority import RecommendationPromotionPolicy
from ml_module.recommendation_calibration_evidence import RecommendationPredictionCaptureInput
from ml_module.recommendation_calibration_evidence import RecommendationPredictionCaptureService
from ml_module.recommendation_calibration_training import RecommendationCalibrationSample
from ml_module.recommendation_calibration_training import RecommendationCalibrationSample as _Type_RecommendationCalibrationSample
from ml_module.recommendation_calibration_training import candidate_freeze_hash
from ml_module.recommendation_cost_scenario import RecommendationCostScenario
from ml_module.recommendation_cost_scenario import RecommendationCostScenarioError
from ml_module.recommendation_historical_replay import RecommendationHistoricalReplayConfig
from ml_module.recommendation_natural_outcome_service import RecommendationNaturalOutcomeService


def _persist_current_observed_input_capture(
    *,
    output_root: Path,
    source_contract_audit: Mapping[str, Any],
    decision_date: date,
    captured_at: datetime,
    cost_scenario: RecommendationCostScenario,
    fixed_round_trip_cost_bp: int | None,
    market_output_root: Path | None = None,
    data_root: Path | None = None,
    database_path: Path | None = None,
    calendar_cache_path: Path | None = None,
    temporary_closure_path: Path | None = None,
    CORE_LONG_HISTORY_FEATURE_REGISTRY: FeatureRegistry,
    CURRENT_OBSERVED_FEATURE_SNAPSHOT_V1: str,
    CURRENT_OBSERVED_FEATURE_SNAPSHOT_V2: str,
    Path: type[Path],
    RecommendationCostScenarioError: type[RecommendationCostScenarioError],
    TAIPEI: tzinfo,
    _CURRENT_RESEARCH_MARKET_CLOSE: time,
    _capture_source_contract_binding: Callable[..., tuple[dict[str, Any] | None, str | None]],
    _is_sha256_text: Callable[..., bool],
    _run_after_close_research_entry_lane: Callable[..., dict[str, Any]],
    _sha256_file: Callable[..., str],
    _source_contract_hash_payload: Callable[..., str],
    _write_json_once: Callable[..., None],
    datetime: type[datetime],
    hashlib: ModuleType,
    normalize_cost_scenario: Callable[..., RecommendationCostScenario],
    recommendation_cost_contract_hash: Callable[..., str],
    recommendation_label_registry_hash: Callable[..., str],
    sqlite3: ModuleType,
    verify_current_observed_feature_snapshot_v2: Callable[..., Mapping[str, Any]],
    verify_current_observed_input_capture: Callable[..., Mapping[str, Any]],
    verify_saved_scheduled_snapshot_source_binding: Callable[..., None],
) -> dict[str, Any]:
    """Persist a no-model feature/entry observation for future natural labels."""

    binding, reason = _capture_source_contract_binding(source_contract_audit)
    if binding is None or binding.get("binding_mode") != "current_observed":
        return {
            "status": "pending",
            "reason": reason or "current_observed_source_binding_unavailable",
            "capture_eligible": False,
        }
    feature_snapshot = binding.get("current_observed_feature_snapshot")
    if not isinstance(feature_snapshot, Mapping):
        return {"status": "blocked", "reason": "current_observed_feature_snapshot_missing"}
    feature_schema_version = feature_snapshot.get("schema_version")
    if feature_schema_version == CURRENT_OBSERVED_FEATURE_SNAPSHOT_V2:
        try:
            verify_current_observed_feature_snapshot_v2(feature_snapshot, source_binding_verifier=verify_saved_scheduled_snapshot_source_binding)
        except (TypeError, ValueError) as exc:
            return {
                "status": "blocked",
                "reason": "current_observed_v2_feature_snapshot_invalid",
                "diagnostic": str(exc),
                "capture_eligible": False,
            }
        composition = feature_snapshot.get("batch_composition")
        if (
            feature_snapshot.get("scope_mode") != "verified_scheduled_snapshot_cohort"
            or
            not isinstance(composition, Mapping)
            or composition.get("scope_mode") != "verified_scheduled_snapshot_cohort"
        ):
            return {"status": "blocked", "reason": "current_observed_v2_scope_mode_invalid"}
    elif feature_schema_version != CURRENT_OBSERVED_FEATURE_SNAPSHOT_V1:
        return {"status": "blocked", "reason": "current_observed_feature_snapshot_schema_unsupported"}
    if (
        captured_at.tzinfo is None
        or captured_at.utcoffset() is None
        or captured_at.astimezone(TAIPEI).date() != decision_date
    ):
        return {"status": "blocked", "reason": "current_input_capture_clock_invalid"}
    # 當日收盤價是研究結果的起點時，事後才完成的輸入不可假裝在收盤前已凍結。
    # 盤後決策須另接下一交易日的入場與標籤契約，不能借用當日收盤價。
    if captured_at.astimezone(TAIPEI) >= datetime.combine(
        decision_date, _CURRENT_RESEARCH_MARKET_CLOSE, tzinfo=TAIPEI
    ):
        after_close_entry: dict[str, Any] = {
            "status": "pending", "reason": "after_close_quick_bundle_roots_unavailable",
        }
        if market_output_root is not None and data_root is not None and database_path is not None:
            try:
                after_close_entry = _run_after_close_research_entry_lane(
                    learning_output_root=Path(output_root),
                    market_output_root=market_output_root,
                    data_root=data_root,
                    database_path=database_path,
                    source_db=Path(str(feature_snapshot.get("snapshot_database_path") or database_path)),
                    calendar_cache_path=calendar_cache_path,
                    temporary_closure_path=temporary_closure_path,
                    decision_date=decision_date,
                    observed_at=captured_at,
                    feature_snapshot=feature_snapshot,
                    source_binding=binding,
                )
            except (OSError, RuntimeError, TypeError, ValueError, sqlite3.Error) as exc:
                after_close_entry = {
                    "status": "blocked",
                    "reason": f"after_close_research_entry_lane_failed:{type(exc).__name__}",
                }
        return {
            "status": "pending",
            "reason": "same_day_close_precedes_research_capture",
            "capture_eligible": False,
            "next_action": "build_next_session_entry_for_after_close_decision",
            "after_close_research_entry": after_close_entry,
        }
    entry_observation = feature_snapshot.get("entry_observation")
    if not isinstance(entry_observation, Mapping):
        return {"status": "blocked", "reason": "same_date_entry_observation_missing"}
    if entry_observation.get("status") != "captured":
        return {
            "status": "pending",
            "reason": str(entry_observation.get("reason") or "same_date_entry_observation_pending"),
            "capture_eligible": False,
            "feature_snapshot_status": feature_snapshot.get("status"),
            "entry_observation_status": entry_observation.get("status"),
            "missing_symbols": list(entry_observation.get("missing_symbols", [])),
            "cycle_id": feature_snapshot.get("cycle_id"),
        }
    capture_rows = feature_snapshot.get("rows")
    entry_by_symbol = entry_observation.get("entry_price_pin_by_symbol")
    benchmark_pin = entry_observation.get("benchmark_entry_price_pin")
    symbols = feature_snapshot.get("symbols")
    if (
        not isinstance(capture_rows, list)
        or not capture_rows
        or not isinstance(entry_by_symbol, Mapping)
        or not isinstance(benchmark_pin, Mapping)
        or not isinstance(symbols, list)
    ):
        return {"status": "blocked", "reason": "current_input_capture_rows_or_entry_pins_invalid"}
    scenario_metadata = cost_scenario.metadata()
    normalized_scenario = normalize_cost_scenario(
        scenario_metadata,
        fixed_round_trip_cost_bp=None if cost_scenario.is_estimated else fixed_round_trip_cost_bp,
    )
    if normalized_scenario.scenario_hash != cost_scenario.scenario_hash:
        return {"status": "blocked", "reason": "current_input_capture_cost_scenario_identity_mismatch"}
    capture_body: dict[str, Any] = {
        "schema_version": (
            "recommendation-current-observed-input-capture.v2"
            if feature_schema_version == CURRENT_OBSERVED_FEATURE_SNAPSHOT_V2
            else "recommendation-current-observed-input-capture.v1"
        ),
        "status": "captured",
        "decision_date": decision_date.isoformat(),
        "captured_at": captured_at.isoformat(),
        "cycle_id": str(feature_snapshot.get("cycle_id") or ""),
        "raw_run_id": str(feature_snapshot.get("raw_run_id") or ""),
        "cycle_source_date": str(feature_snapshot.get("cycle_source_date") or ""),
        "feature_snapshot_sha256": str(feature_snapshot.get("content_sha256") or ""),
        "feature_registry_id": feature_snapshot.get("feature_registry_id"),
        "feature_registry_hash": feature_snapshot.get("feature_registry_hash"),
        "feature_schema_hash": feature_snapshot.get("feature_schema_hash"),
        "symbols": list(symbols),
        "rows": [],
        "entry_price_pin_by_symbol": dict(entry_by_symbol),
        "benchmark_entry_price_pin": dict(benchmark_pin),
        "source_contract_binding": dict(binding),
        "cost_status": "verified",
        "cost_scenario": scenario_metadata,
        "cost_scenario_id": normalized_scenario.scenario_id,
        "cost_scenario_version": normalized_scenario.scenario_version,
        "cost_scenario_hash": normalized_scenario.scenario_hash,
        "cost_scenario_basis": normalized_scenario.cost_basis,
        "cost_basis": normalized_scenario.cost_basis,
        "fixed_round_trip_cost_bp": (
            None if normalized_scenario.is_estimated else normalized_scenario.fixed_round_trip_cost_bp
        ),
        "cost_contract_hash": recommendation_cost_contract_hash(
            normalized_scenario.fixed_round_trip_cost_bp,
            cost_scenario=normalized_scenario if normalized_scenario.is_estimated else None,
        ),
        "label_registry_hash": recommendation_label_registry_hash(
            cost_scenario=normalized_scenario if normalized_scenario.is_estimated else None,
        ),
        "current_restated": True,
        "research_only": True,
        "natural_outcome_only": True,
        "historical_pit_eligible": False,
        "formal_training_allowed": False,
        "prediction_output_present": False,
    }
    if feature_schema_version == CURRENT_OBSERVED_FEATURE_SNAPSHOT_V2:
        capture_body.update(
            {
                "scope_mode": "verified_scheduled_snapshot_cohort",
                "composition_sha256": feature_snapshot.get("composition_sha256"),
                "cohort_hash": feature_snapshot.get("cohort_hash"),
            }
        )
    for raw_row in capture_rows:
        if not isinstance(raw_row, Mapping):
            return {"status": "blocked", "reason": "current_input_capture_feature_row_invalid"}
        symbol = str(raw_row.get("symbol") or "")
        entry_pin = entry_by_symbol.get(symbol)
        if not symbol or not isinstance(entry_pin, Mapping):
            return {"status": "blocked", "reason": "current_input_capture_entry_symbol_mismatch"}
        raw_values = raw_row.get("feature_values")
        feature_ids = raw_row.get("feature_ids")
        row_sha = str(raw_row.get("row_sha256") or "")
        source_row_hashes = raw_row.get("source_row_sha256_by_table")
        if (
            raw_row.get("decision_date") != decision_date.isoformat()
            or feature_ids != list(CORE_LONG_HISTORY_FEATURE_REGISTRY.canonical_ids)
            or not isinstance(raw_values, list)
            or len(raw_values) != len(CORE_LONG_HISTORY_FEATURE_REGISTRY.canonical_ids)
            or any(value is not None and type(value) is not int for value in raw_values)
            or not _is_sha256_text(row_sha)
            or not isinstance(source_row_hashes, list)
            or len(source_row_hashes) != 4
            or any(
                not isinstance(item, list)
                or len(item) != 2
                or type(item[0]) is not str
                or not _is_sha256_text(item[1])
                for item in source_row_hashes
            )
        ):
            return {"status": "blocked", "reason": "current_input_capture_feature_row_contract_invalid"}
        capture_body["rows"].append(
            {
                "row_id": str(entry_pin.get("row_id") or ""),
                "symbol": symbol,
                "decision_date": decision_date.isoformat(),
                "feature_as_of_date": str(raw_row.get("feature_as_of_date") or ""),
                "feature_available_date": str(raw_row.get("feature_available_date") or ""),
                "feature_available_at": str(raw_row.get("local_current_observed_at") or ""),
                "feature_registry_id": raw_row.get("feature_registry_id"),
                "feature_registry_hash": raw_row.get("feature_registry_hash"),
                "feature_schema_hash": raw_row.get("feature_schema_hash"),
                "feature_ids": list(feature_ids),
                "feature_values": list(raw_values),
                "source_row_sha256_by_table": [list(item) for item in source_row_hashes],
                "feature_row_sha256": row_sha,
                "entry_price_pin": dict(entry_pin),
            }
        )
    if {str(row["symbol"]) for row in capture_body["rows"]} != {
        str(symbol) for symbol in symbols
    } or len(capture_body["rows"]) != len(symbols):
        return {"status": "blocked", "reason": "current_input_capture_scope_is_not_unique"}
    content_sha256 = _source_contract_hash_payload(capture_body)
    capture_body["capture_id"] = (
        f"current-observed:{decision_date.isoformat()}:{capture_body['cycle_id']}:{content_sha256[7:]}"
    )
    capture_body["content_sha256"] = content_sha256
    try:
        verified = verify_current_observed_input_capture(capture_body, source_binding_verifier=verify_saved_scheduled_snapshot_source_binding)
        cycle_token = hashlib.sha256(str(capture_body["cycle_id"]).encode("utf-8")).hexdigest()[:20]
        capture_path = (
            Path(output_root).resolve()
            / "recommendation_learning"
            / "current_observed_captures"
            / decision_date.isoformat()
            / cycle_token
            / f"{content_sha256[7:]}.json"
        )
        _write_json_once(capture_path, verified)
        persisted = verify_current_observed_input_capture(
            capture_path,
            expected_sha256=_sha256_file(capture_path),
            source_binding_verifier=verify_saved_scheduled_snapshot_source_binding,
        )
    except (OSError, RuntimeError, TypeError, ValueError, RecommendationCostScenarioError) as exc:
        return {
            "status": "blocked",
            "reason": f"current_input_capture_verification_failed:{type(exc).__name__}",
            "diagnostic": str(exc),
            "capture_eligible": False,
        }
    return {
        "status": "captured",
        "reason": "immutable_no_model_current_observation_saved",
        "capture_id": persisted.get("capture_id"),
        "capture_path": str(capture_path),
        "capture_sha256": _sha256_file(capture_path),
        "content_sha256": persisted.get("content_sha256"),
        "cycle_id": persisted.get("cycle_id"),
        "decision_date": persisted.get("decision_date"),
        "symbol_count": len(persisted.get("rows", [])),
        "cost_scenario_hash": persisted.get("cost_scenario_hash"),
        "historical_pit_eligible": False,
        "formal_training_allowed": False,
        "research_only": True,
        "prediction_output_present": False,
    }


def _current_observed_natural_research_fit(
    *,
    learning_output_root: Path,
    data_root: Path,
    source_db: Path,
    source_contract_audit: Mapping[str, Any],
    current_feature_snapshot: Mapping[str, Any],
    decision_date: date,
    evaluation_at: datetime,
    fixed_round_trip_cost_bp: int | None,
    cost_scenario: RecommendationCostScenario,
    session_resolver: NaturalMaturitySessionResolver,
    personal_h20_activation_config: Path | None = None,
    CORE_LONG_HISTORY_FEATURE_REGISTRY: FeatureRegistry,
    MLHistoricalSnapshotProvider: type[MLHistoricalSnapshotProvider],
    Path: type[Path],
    TAIPEI: tzinfo,
    _assert_current_capture_precedes_same_day_close: Callable[..., None],
    _build_natural_outcome_service: Callable[..., RecommendationNaturalOutcomeService],
    _capture_source_contract_binding: Callable[..., tuple[dict[str, Any] | None, str | None]],
    _current_observed_capture_semantic_hash: Callable[..., str],
    _current_observed_outcome_samples: Callable[..., tuple[RecommendationCalibrationSample, ...]],
    _deduplicate_current_observed_samples: Callable[..., tuple[RecommendationCalibrationSample, ...]],
    _is_sha256_text: Callable[..., bool],
    _path_is_plain: Callable[..., bool],
    _sha256_file: Callable[..., str],
    date: type[date],
    fit_current_observed_natural_research: Callable[..., Mapping[str, Any]],
    hashlib: ModuleType,
    json: ModuleType,
    sqlite3: ModuleType,
    timezone: type[timezone],
    verify_current_observed_input_capture: Callable[..., Mapping[str, Any]],
    verify_current_observed_outcome_receipt: Callable[..., Mapping[str, Any]],
    verify_saved_scheduled_snapshot_source_binding: Callable[..., None],
) -> dict[str, Any]:
    """Build and consume exact current-observed outcome receipts in an isolated shadow root."""

    base_status = {
        "scope": "current_observed_natural_research_only",
        "historical_pit_eligible": False,
        "formal_training_allowed": False,
        "promotion_credit_created": False,
        "formal_lane_status": "blocked_by_historical_source_revision",
    }
    if (
        evaluation_at.tzinfo is None
        or evaluation_at.utcoffset() is None
        or evaluation_at.astimezone(TAIPEI).date() != decision_date
    ):
        return {**base_status, "status": "pending", "reason": "current_evaluation_clock_mismatch"}
    binding, binding_reason = _capture_source_contract_binding(source_contract_audit)
    snapshot_status = current_feature_snapshot.get("status")
    if (
        binding is None
        or binding.get("binding_mode") != "current_observed"
        or snapshot_status != "captured"
    ):
        return {
            **base_status,
            "status": "pending",
            "reason": binding_reason or "verified_current_g6_snapshot_unavailable",
            "snapshot_status": snapshot_status,
        }

    capture_root = (
        learning_output_root.resolve()
        / "recommendation_learning"
        / "current_observed_captures"
    )
    if not capture_root.exists():
        return {**base_status, "status": "pending", "reason": "no_current_observed_input_captures"}
    if not _path_is_plain(capture_root, directory=True):
        return {**base_status, "status": "blocked", "reason": "capture_root_is_not_a_plain_directory"}
    capture_paths: list[_Type_Path] = []
    try:
        for date_entry in sorted(capture_root.iterdir(), key=lambda item: item.name):
            if not _path_is_plain(date_entry, directory=True):
                return {**base_status, "status": "blocked", "reason": "unsafe_capture_date_entry"}
            try:
                capture_day = date.fromisoformat(date_entry.name)
            except ValueError:
                return {**base_status, "status": "blocked", "reason": "unrecognized_capture_date_directory"}
            if capture_day > decision_date:
                continue
            for cycle_entry in sorted(date_entry.iterdir(), key=lambda item: item.name):
                if not _path_is_plain(cycle_entry, directory=True):
                    return {**base_status, "status": "blocked", "reason": "unsafe_capture_cycle_entry"}
                for capture_entry in sorted(cycle_entry.iterdir(), key=lambda item: item.name):
                    if not _path_is_plain(capture_entry, directory=False) or capture_entry.suffix.lower() != ".json":
                        return {**base_status, "status": "blocked", "reason": "unsafe_or_unrecognized_capture_entry"}
                    capture_paths.append(capture_entry)
                    if len(capture_paths) > 512:
                        return {**base_status, "status": "blocked", "reason": "capture_scan_bound_exceeded"}
    except OSError as exc:
        return {
            **base_status,
            "status": "blocked",
            "reason": f"capture_scan_failed:{type(exc).__name__}",
        }
    if not capture_paths:
        return {**base_status, "status": "pending", "reason": "no_current_observed_input_captures"}

    service = _build_natural_outcome_service(
        provider=MLHistoricalSnapshotProvider(source_db),
        source_db=source_db,
        session_resolver=session_resolver,
        evaluation_at=evaluation_at,
    )
    outcome_root = capture_root.parent / "current_observed_outcomes"
    evaluation_token = evaluation_at.astimezone(timezone.utc).isoformat(timespec="microseconds")
    evaluation_date = evaluation_at.astimezone(TAIPEI).date().isoformat()
    outcome_refs: list[dict[str, str]] = []
    personal_h20_outcomes: list[Mapping[str, Any]] = []
    samples: list[tuple[RecommendationCalibrationSample, str]] = []
    pending_count = 0
    diagnostics: list[str] = []
    current_terminal_token = str(current_feature_snapshot.get("discovery_cycle_terminal_sha256") or "")
    current_snapshot_token = str(current_feature_snapshot.get("content_sha256") or "")
    if not _is_sha256_text(current_terminal_token) or not _is_sha256_text(current_snapshot_token):
        return {**base_status, "status": "blocked", "reason": "current_g6_terminal_or_snapshot_hash_missing"}
    for capture_path in capture_paths:
        try:
            capture_sha256 = _sha256_file(capture_path)
            capture = verify_current_observed_input_capture(
                capture_path,
                expected_sha256=capture_sha256,
                source_binding_verifier=verify_saved_scheduled_snapshot_source_binding,
            )
            _assert_current_capture_precedes_same_day_close(capture)
            capture_date = str(capture.get("decision_date") or "")
            if capture_date != capture_path.parent.parent.name:
                raise ValueError("capture path date does not match capture payload")
            token_body = {
                "capture_sha256": capture_sha256,
                "current_terminal_sha256": current_terminal_token,
                "current_snapshot_sha256": current_snapshot_token,
                "evaluation_at": evaluation_token,
            }
            token = hashlib.sha256(
                json.dumps(token_body, sort_keys=True, separators=(",", ":")).encode("utf-8")
            ).hexdigest()
            cycle_token = hashlib.sha256(
                str(capture.get("cycle_id") or "").encode("utf-8")
            ).hexdigest()[:20]
            receipt_path = (
                outcome_root
                / capture_date
                / cycle_token
                / evaluation_date
                / current_terminal_token.removeprefix("sha256:")[:20]
                / f"{token}.json"
            )
            outcome_unverified = service.build_current_observed_outcomes_for_capture(
                capture_path,
                required_source_contract=source_contract_audit,
                evaluation_at=evaluation_at,
                output_path=receipt_path,
                max_rows=1_000,
                source_binding_verifier=verify_saved_scheduled_snapshot_source_binding,
            )
            outcome_file_sha = outcome_unverified.get("receipt_file_sha256")
            if type(outcome_file_sha) is not str or not _is_sha256_text(outcome_file_sha):
                raise ValueError("outcome service returned no exact receipt file hash")
            outcome = verify_current_observed_outcome_receipt(
                receipt_path,
                expected_sha256=outcome_file_sha,
                capture_path=capture_path,
                source_binding_verifier=verify_saved_scheduled_snapshot_source_binding,
            )
            outcome_path = Path(str(outcome.get("receipt_path") or ""))
            if (
                outcome_path.resolve() != receipt_path.resolve()
                or outcome.get("receipt_file_sha256") != outcome_file_sha
                or outcome.get("verification_status") not in {
                    "verified",
                    "verified_pending",
                    "verified_without_matured_rows",
                    "verified_blocked_receipt",
                }
            ):
                raise ValueError("outcome receipt verifier identity or status differs")
            outcome_refs.append(
                {
                    "capture_path": str(capture_path.resolve()),
                    "capture_sha256": capture_sha256,
                    "capture_id": str(capture.get("capture_id") or ""),
                    "outcome_path": str(receipt_path.resolve()),
                    "outcome_sha256": outcome_file_sha,
                    "outcome_status": str(outcome.get("status") or ""),
                    "verification_status": str(outcome.get("verification_status") or ""),
                }
            )
            if personal_h20_activation_config is not None:
                from scripts.scheduled.personal_h20_natural_hook import consume_personal_h20_natural_outcome
                personal_h20_outcomes.append(consume_personal_h20_natural_outcome(
                    personal_h20_activation_config, pins=outcome_refs[-1]))
            if outcome.get("status") not in {"matured", "partial"}:
                pending_count += int(outcome.get("pending_sample_count") or 0)
                diagnostics.extend(
                    str(item) for item in outcome.get("diagnostics", ()) if isinstance(item, str)
                )
                continue
            mapped_samples = _current_observed_outcome_samples(
                capture=capture,
                outcome=outcome,
                training_as_of=decision_date,
                feature_count=len(CORE_LONG_HISTORY_FEATURE_REGISTRY.canonical_ids),
            )
            capture_rows = capture.get("rows")
            outcome_rows = outcome.get("outcomes")
            if not isinstance(capture_rows, list) or not isinstance(outcome_rows, list):
                raise ValueError("verified current-observed rows are missing for semantic deduplication")
            capture_id = str(capture.get("capture_id") or "")
            sample_prefix = f"current-observed-natural:{capture_id}:"
            for sample in mapped_samples:
                if not sample.row_id.startswith(sample_prefix):
                    raise ValueError("current-observed sample row identity is not capture-bound")
                capture_row_id = sample.row_id[len(sample_prefix) :]
                capture_row = next(
                    (
                        item
                        for item in capture_rows
                        if isinstance(item, Mapping) and item.get("row_id") == capture_row_id
                    ),
                    None,
                )
                outcome_row = next(
                    (
                        item
                        for item in outcome_rows
                        if isinstance(item, Mapping)
                        and item.get("capture_row_id") == capture_row_id
                    ),
                    None,
                )
                if not isinstance(capture_row, Mapping) or not isinstance(outcome_row, Mapping):
                    raise ValueError("verified current-observed semantic row proof is missing")
                semantic_hash = _current_observed_capture_semantic_hash(
                    capture_row=capture_row,
                    outcome_row=outcome_row,
                )
                samples.append((sample, semantic_hash))
            pending_count += int(outcome.get("pending_sample_count") or 0)
        except (OSError, RuntimeError, TypeError, ValueError, sqlite3.Error) as exc:
            diagnostics.append(f"capture_or_outcome_rejected:{capture_path.name}:{type(exc).__name__}")

    try:
        final_samples = _deduplicate_current_observed_samples(samples)
    except ValueError:
        return {
            **base_status,
            "status": "blocked",
            "reason": "conflicting_immutable_current_observed_rows_for_symbol_date_cost",
            "outcome_receipt_count": len(outcome_refs),
            "matured_row_count": len(samples),
            "diagnostics": diagnostics,
        }
    base_status.update(
        {
            "outcome_receipts": outcome_refs,
            "outcome_receipt_count": len(outcome_refs),
            "matured_row_count": len(final_samples),
            "pending_row_count": pending_count,
            "diagnostics": list(dict.fromkeys(diagnostics)),
            "current_snapshot_cycle_id": current_feature_snapshot.get("cycle_id"),
            "current_snapshot_raw_run_id": current_feature_snapshot.get("raw_run_id"),
            "current_snapshot_terminal_path": current_feature_snapshot.get("cycle_terminal_path"),
            "current_snapshot_terminal_sha256": current_feature_snapshot.get("cycle_terminal_sha256"),
            "current_snapshot_observed_at": current_feature_snapshot.get("observed_at"),
            "training_as_of": evaluation_token,
        }
    )
    if personal_h20_activation_config is not None:
        base_status["personal_h20_outcomes"] = personal_h20_outcomes
    if not final_samples:
        return {**base_status, "status": "pending", "reason": "no_matured_current_observed_rows"}

    source_contract_receipt = source_contract_audit.get("source_contract_receipt")
    source_contract_receipt = (
        source_contract_receipt if isinstance(source_contract_receipt, Mapping) else {}
    )
    discovery_status_bytes = current_feature_snapshot.get("discovery_status_bytes_base64")
    source_identity = {
        "schema_version": "current-observed-natural-research-source-identity.v1",
        "evaluation_at": evaluation_token,
        "training_as_of": decision_date.isoformat(),
        "formal_lane": {
            "status": "blocked_source_revision",
            "historical_pit_eligible": False,
            "formal_training_allowed": False,
        },
        "discovery": {
            "raw_status_path": current_feature_snapshot.get("discovery_status_path"),
            "raw_status_sha256": current_feature_snapshot.get("discovery_status_sha256"),
            "raw_status_bytes_base64": discovery_status_bytes,
            "discovery_raw_run_id": current_feature_snapshot.get("discovery_raw_run_id"),
            "cycle_terminal_path": current_feature_snapshot.get("discovery_cycle_terminal_path"),
            "cycle_terminal_sha256": current_feature_snapshot.get("discovery_cycle_terminal_sha256"),
            "cycle_terminal_status": current_feature_snapshot.get("discovery_cycle_terminal_status"),
        },
        "source_cycle": {
            "raw_run_id": current_feature_snapshot.get("raw_run_id"),
            "cycle_id": current_feature_snapshot.get("cycle_id"),
            "source_date": current_feature_snapshot.get("cycle_source_date"),
            "terminal_path": current_feature_snapshot.get("cycle_terminal_path"),
            "terminal_sha256": current_feature_snapshot.get("cycle_terminal_sha256"),
            "reuse_source_identity": current_feature_snapshot.get("reuse_source_identity"),
        },
        "snapshot": {
            "database_path": current_feature_snapshot.get("snapshot_database_path"),
            "database_sha256": current_feature_snapshot.get("snapshot_database_sha256"),
            "receipt_path": current_feature_snapshot.get("snapshot_receipt_path"),
            "receipt_sha256": current_feature_snapshot.get("snapshot_receipt_sha256"),
            "context_envelope_path": current_feature_snapshot.get("source_context_envelope_path"),
            "context_envelope_sha256": current_feature_snapshot.get(
                "source_context_envelope_sha256"
            ),
            "source_rows_sha256_by_table": current_feature_snapshot.get(
                "source_rows_sha256_by_table"
            ),
            "observed_at": current_feature_snapshot.get("observed_at"),
            "feature_as_of_date": current_feature_snapshot.get("feature_as_of_date"),
            "symbols": current_feature_snapshot.get("symbols"),
            "rows_sha256": current_feature_snapshot.get("rows_sha256"),
            "content_sha256": current_feature_snapshot.get("content_sha256"),
            "feature_registry_hash": current_feature_snapshot.get("feature_registry_hash"),
            "feature_schema_hash": current_feature_snapshot.get("feature_schema_hash"),
        },
        "source_contract": {
            "binding_mode": binding.get("binding_mode"),
            "path": binding.get("contract_path"),
            "content_sha256": binding.get("contract_content_sha256"),
            "file_sha256": binding.get("contract_file_sha256"),
            "receipt_path": source_contract_receipt.get("receipt_path"),
            "receipt_file_sha256": source_contract_receipt.get("receipt_file_sha256"),
        },
        "outcome_receipts": outcome_refs,
    }
    fit_result = fit_current_observed_natural_research(
        learning_output_root=learning_output_root,
        samples=final_samples,
        training_as_of=decision_date,
        evaluation_at=evaluation_at,
        fixed_round_trip_cost_bp=fixed_round_trip_cost_bp,
        cost_scenario=cost_scenario,
        outcome_receipts=outcome_refs,
        source_identity=source_identity,
        data_root=data_root,
        source_binding_verifier=verify_saved_scheduled_snapshot_source_binding,
    )
    return {
        **base_status,
        **dict(fit_result),
        "matured_training_row_count": len(final_samples),
        "formal_training_allowed": False,
        "historical_pit_eligible": False,
        "promotion_credit_created": False,
    }


def _capture_current_if_requested(
    *,
    args: argparse.Namespace,
    config: TWStockConfig,
    output_root: Path,
    source_db: Path,
    provider: MLHistoricalSnapshotProvider,
    symbols: tuple[str, ...],
    run_result: Any,
    run_scope: str | None = None,
    capture_scope: str | None = None,
    replay_config: RecommendationHistoricalReplayConfig,
    source_contract_audit: Mapping[str, Any] | None = None,
    cost_scenario: RecommendationCostScenario | Mapping[str, Any] | None = None,
    observed_at: datetime | None = None,
    AFTER_COST_NULL_BENCHMARK_PROBABILITY_BP: int,
    CORE_LONG_HISTORY_FEATURE_REGISTRY: FeatureRegistry,
    HistoricalFeatureBuilder: type[HistoricalFeatureBuilder],
    NULL_BENCHMARK_BASELINE_ID: str,
    NULL_BENCHMARK_PROBABILITY_BP: int,
    Path: type[Path],
    RecommendationPredictionCaptureInput: type[RecommendationPredictionCaptureInput],
    RecommendationPredictionCaptureService: type[RecommendationPredictionCaptureService],
    RecommendationPromotionPolicy: type[RecommendationPromotionPolicy],
    TAIPEI: tzinfo,
    _capture_active_model_monitor: Callable[..., dict[str, Any]],
    _capture_matches_request: Callable[..., bool],
    _capture_request_fingerprint: Callable[..., str],
    _capture_scope_token: Callable[..., str],
    _capture_source_contract_binding: Callable[..., tuple[dict[str, Any] | None, str | None]],
    _official_trading_day: Callable[..., tuple[bool | None, str]],
    _read_verified_candidate_capture: Callable[..., tuple[dict[str, Any] | None, str | None]],
    _scan_cross_capture_identity: Callable[..., dict[str, Any]],
    _taipei_now: Callable[..., datetime],
    _verified_current_capture_session_proof: Callable[..., dict[str, Any]],
    date: type[date],
    datetime: type[datetime],
    json: ModuleType,
    normalize_cost_scenario: Callable[..., RecommendationCostScenario],
    verify_saved_scheduled_snapshot_source_binding: Callable[..., None],
) -> dict[str, Any]:
    if not args.capture_current:
        return {"status": "not_requested"}
    resolved_scenario = normalize_cost_scenario(
        cost_scenario,
        fixed_round_trip_cost_bp=(
            int(args.fixed_round_trip_cost_bp)
            if cost_scenario is None and args.fixed_round_trip_cost_bp is not None
            else None
        ),
    )
    effective_fixed_cost = resolved_scenario.fixed_round_trip_cost_bp
    capture_clock = observed_at or _taipei_now()
    if capture_clock.tzinfo is None or capture_clock.utcoffset() is None:
        return {
            "status": "failed",
            "reason": "current_capture_clock_must_be_timezone_aware",
        }
    decision_day = (
        date.fromisoformat(str(args.decision_date)[:10])
        if args.decision_date
        else capture_clock.astimezone(TAIPEI).date()
    )
    if decision_day != capture_clock.astimezone(TAIPEI).date():
        return {
            "status": "skipped",
            "reason": "capture_current_requires_current_asia_taipei_date",
            "decision_timezone": "Asia/Taipei",
        }
    official_trading_day, calendar_reason = _official_trading_day(
        provider=provider,
        decision_date=decision_day,
        calendar_cache_path=args.calendar_cache_path,
        temporary_closure_path=args.temporary_closure_cache_path,
    )
    if official_trading_day is None:
        return {
            "status": "failed",
            "reason": "official_trading_calendar_unresolved_fail_closed",
            "decision_timezone": "Asia/Taipei",
            "calendar_reason": calendar_reason,
            "trading_calendar_source": "OfficialTradingCalendar:local_market_index_or_official_cache",
        }
    if official_trading_day is False:
        return {
            "status": "skipped",
            "reason": "non_trading_day_official_calendar",
            "decision_timezone": "Asia/Taipei",
            "calendar_reason": calendar_reason,
            "trading_calendar_source": "OfficialTradingCalendar",
        }
    try:
        entry_session_proof = _verified_current_capture_session_proof(
            provider=provider,
            decision_date=decision_day,
            observed_at=capture_clock,
            calendar_cache_path=args.calendar_cache_path,
            temporary_closure_path=args.temporary_closure_cache_path,
        )
        scheduled_close_at = datetime.fromisoformat(
            str(entry_session_proof["scheduled_market_close_at"])
        )
    except (OSError, RuntimeError, TypeError, ValueError) as exc:
        return {
            "status": "failed",
            "reason": "official_trading_calendar_evidence_unverified_fail_closed",
            "calendar_diagnostic": f"{type(exc).__name__}:{exc}",
            "decision_timezone": "Asia/Taipei",
        }
    if capture_clock.astimezone(scheduled_close_at.tzinfo) < scheduled_close_at:
        return {
            "status": "pending",
            "reason": "official_session_not_closed_yet_wait_for_scheduled_close",
            "decision_timezone": "Asia/Taipei",
            "scheduled_market_close_at": scheduled_close_at.isoformat(),
            "observed_at": capture_clock.isoformat(),
            "same_day_rows_consulted": False,
        }
    source_contract_binding, source_contract_reason = _capture_source_contract_binding(
        source_contract_audit
    )
    if source_contract_binding is None:
        return {
            "status": "blocked",
            "reason": source_contract_reason or "prospective_source_contract_not_ready",
            "source_contract": dict((source_contract_audit or {}).get("source_contract") or {}),
            "capture_eligible": False,
        }
    try:
        trading_dates = provider.list_trading_dates(
            start_date=decision_day.isoformat(),
            end_date=decision_day.isoformat(),
            symbols=symbols,
        )
    except (OSError, RuntimeError, ValueError) as exc:
        return {
            "status": "failed",
            "reason": f"live_capture_calendar_check_failed:{type(exc).__name__}",
            "decision_timezone": "Asia/Taipei",
        }
    if decision_day.isoformat() not in trading_dates:
        return {
            "status": "failed",
            "reason": "official_trading_day_explicit_symbol_rows_missing_fail_closed",
            "decision_timezone": "Asia/Taipei",
            "calendar_reason": calendar_reason,
            "trading_calendar_source": "OfficialTradingCalendar+MLHistoricalSnapshotProvider.daily_prices",
        }
    try:
        snapshot = provider.load(
            decision_date=decision_day.isoformat(),
            history_start_date=replay_config.history_start_date,
            symbols=symbols,
            industry_index_names=(),
        )
        feature_rows = HistoricalFeatureBuilder(CORE_LONG_HISTORY_FEATURE_REGISTRY).compute(
            snapshot,
            industry_index_name_by_symbol={},
        )
        inputs = tuple(
            RecommendationPredictionCaptureInput(
                row_id=f"scheduled-live:{decision_day.isoformat()}:{row.symbol}",
                symbol=row.symbol,
                decision_date=decision_day.isoformat(),
                feature_as_of_date=row.feature_as_of_date,
                feature_available_date=row.available_date,
                feature_values=tuple(value for _, value in row.values),
                rule_probability_bp=NULL_BENCHMARK_PROBABILITY_BP,
                # This is only an independent after-cost null baseline.  It
                # does not assert that a future liquidity cost exists; when
                # the trained artifact has no after-cost model the effective
                # value remains None and the outcome path stays missing.
                rule_after_cost_probability_bp=AFTER_COST_NULL_BENCHMARK_PROBABILITY_BP,
                rule_baseline_id=NULL_BENCHMARK_BASELINE_ID,
            )
            for row in feature_rows
        )
        if not inputs:
            return {
                "status": "skipped",
                "reason": "live_capture_feature_rows_missing",
                "candidate": {"status": "skipped", "reason": "live_capture_feature_rows_missing"},
                "active_model_monitor": {"status": "skipped", "reason": "live_capture_feature_rows_missing"},
            }
        capture_at = capture_clock.isoformat(timespec="seconds")
        scope_token = _capture_scope_token(capture_scope, symbols)
        candidate_capture: dict[str, Any]
        if not run_result.candidate_root or not run_result.candidate_id:
            candidate_capture = {"status": "skipped", "reason": "candidate_not_available"}
        else:
            candidate_root = Path(str(run_result.candidate_root)).resolve()
            candidate_metadata = json.loads(
                (candidate_root / "candidate.json").read_text(encoding="utf-8")
            )
            if not isinstance(candidate_metadata, Mapping):
                raise ValueError("candidate metadata is not an object")
            capture_root = (
                Path(output_root).resolve()
                / "recommendation_learning"
                / "captures"
                / decision_day.isoformat()
            )
            request_fingerprint = _capture_request_fingerprint(
                candidate_metadata=candidate_metadata,
                decision_date=decision_day.isoformat(),
                inputs=inputs,
                source_contract_binding=source_contract_binding,
            )
            scoped_root = capture_root / scope_token
            scoped_path = scoped_root / (
                f"{run_result.candidate_id}-{request_fingerprint.split(':', 1)[1][:24]}.json"
            )
            legacy_path = capture_root / f"{run_result.candidate_id}.json"
            capture_path = scoped_path
            legacy_reuse = False
            if run_scope is None and legacy_path.is_file():
                legacy_payload, legacy_error = _read_verified_candidate_capture(legacy_path)
                if legacy_payload is not None and _capture_matches_request(
                    legacy_payload,
                    candidate_metadata=candidate_metadata,
                    candidate_root=candidate_root,
                    decision_date=decision_day.isoformat(),
                    inputs=inputs,
                    source_contract_binding=source_contract_binding,
                ):
                    capture_path = legacy_path
                    legacy_reuse = True
                elif legacy_error is not None:
                    # A legacy artifact is immutable.  A malformed or
                    # mismatched file cannot be repaired in place; the new
                    # scope path below is the only safe retry destination.
                    pass

            cross_capture = _scan_cross_capture_identity(
                capture_root=capture_root,
                destination=capture_path,
                candidate_id=str(run_result.candidate_id),
                decision_date=decision_day.isoformat(),
                inputs=inputs,
                source_contract_binding=source_contract_binding,
                cost_scenario_hash=(
                    str(candidate_metadata.get("cost_scenario_hash") or "") or None
                    if str(candidate_metadata.get("cost_basis") or "")
                    == "estimated_research_only"
                    else None
                ),
            )
            if capture_path.is_file():
                payload, error = _read_verified_candidate_capture(capture_path)
                if payload is not None and _capture_matches_request(
                    payload,
                    candidate_metadata=candidate_metadata,
                    candidate_root=candidate_root,
                    decision_date=decision_day.isoformat(),
                    inputs=inputs,
                    source_contract_binding=source_contract_binding,
                ):
                    candidate_capture = {
                        "status": "already_captured",
                        "reuse_mode": "legacy_exact_identity" if legacy_reuse else "exact_scope_identity",
                        "capture_path": str(capture_path.resolve()),
                        "capture_id": payload.get("capture_id"),
                        "capture_hash": payload.get("capture_hash"),
                        "row_count": len(payload.get("rows", [])),
                        "capture_origin": payload.get("capture_origin"),
                        "capture_scope": scope_token,
                        "requested_symbols": sorted({str(item.symbol) for item in inputs}),
                        "captured_symbols": sorted(
                            str(row.get("symbol"))
                            for row in payload.get("rows", [])
                            if isinstance(row, Mapping)
                        ),
                        "capture_request_fingerprint": request_fingerprint,
                        "deduplicated_symbols": cross_capture["exact_symbols"],
                        "cross_capture_source_paths": cross_capture["source_capture_paths"],
                    }
                elif error is not None:
                    candidate_capture = {
                        "status": "failed",
                        "reason": "existing_capture_invalid_or_identity_conflict_refusing_overwrite",
                        "capture_path": str(capture_path.resolve()),
                        "capture_scope": scope_token,
                        "capture_request_fingerprint": request_fingerprint,
                        "existing_capture_error": error,
                    }
                else:
                    candidate_capture = {
                        "status": "failed",
                        "reason": "existing_capture_identity_conflict_refusing_overwrite",
                        "capture_path": str(capture_path.resolve()),
                        "capture_scope": scope_token,
                        "capture_request_fingerprint": request_fingerprint,
                    }
            else:
                from app_module.recommendation_calibration_consumer import (
                    RecommendationCalibrationConsumer,
                )

                champion_pointer_path = (
                    Path(output_root)
                    / "recommendation_learning"
                    / "recommendation-calibration-active-pointer.json"
                )
                champion_inference = RecommendationCalibrationConsumer(
                    pointer_path=champion_pointer_path,
                    feature_schema=CORE_LONG_HISTORY_FEATURE_REGISTRY.canonical_schema,
                    feature_registry_hash=CORE_LONG_HISTORY_FEATURE_REGISTRY.registry_hash,
                    data_root=config.data_root,
                )
                capture = RecommendationPredictionCaptureService().capture(
                    candidate_root=candidate_root,
                    feature_schema=CORE_LONG_HISTORY_FEATURE_REGISTRY.canonical_schema,
                    feature_registry_hash=CORE_LONG_HISTORY_FEATURE_REGISTRY.registry_hash,
                    policy_hash=RecommendationPromotionPolicy().policy_hash,
                    decision_date=decision_day.isoformat(),
                    captured_at=capture_at,
                    inputs=inputs,
                    fixed_round_trip_cost_bp=effective_fixed_cost,
                    cost_scenario=resolved_scenario,
                    data_root=config.data_root,
                    champion_pointer_path=champion_pointer_path,
                    champion_inference=champion_inference,
                    capture_origin="scheduled_live",
                    source_contract_binding=source_contract_binding,
                    source_binding_verifier=verify_saved_scheduled_snapshot_source_binding,
                )
                capture.persist(capture_path)
                candidate_capture = {
                    "status": "captured",
                    "reuse_mode": "new_immutable_scope_capture",
                    "capture_path": str(capture_path.resolve()),
                    "capture_id": capture.capture_id,
                    "capture_hash": capture.capture_hash,
                    "row_count": len(capture.rows),
                    "capture_origin": capture.capture_origin,
                    "capture_scope": scope_token,
                    "requested_symbols": sorted({str(item.symbol) for item in inputs}),
                    "captured_symbols": sorted(str(row["symbol"]) for row in capture.rows),
                    "capture_request_fingerprint": request_fingerprint,
                    "deduplicated_symbols": cross_capture["exact_symbols"],
                    "cross_capture_source_paths": cross_capture["source_capture_paths"],
                    "cross_capture_source_conflict_symbols": cross_capture["source_conflict_symbols"],
                    "cross_capture_feature_conflict_symbols": cross_capture["feature_conflict_symbols"],
                    "champion_kind": capture.probability_baseline_kind,
                    "champion_model_id": capture.champion_model_id,
                    "champion_candidate_id": capture.champion_candidate_id,
                    "probability_transform_id": capture.probability_transform_id,
                }
        active_capture = _capture_active_model_monitor(
            output_root=output_root,
            data_root=config.data_root,
            decision_date=decision_day,
            captured_at=capture_at,
            inputs=inputs,
            fixed_round_trip_cost_bp=effective_fixed_cost,
            cost_scenario=resolved_scenario,
        )
        statuses = {str(candidate_capture.get("status")), str(active_capture.get("status"))}
        if "captured" in statuses:
            overall_status = "captured"
        elif "already_captured" in statuses:
            overall_status = "already_captured"
        elif "failed" in statuses:
            overall_status = "failed"
        else:
            overall_status = "skipped"
        return {
            "status": overall_status,
            "capture_scope": scope_token,
            "requested_symbols": sorted({str(item.symbol) for item in inputs}),
            "candidate": candidate_capture,
            "active_model_monitor": active_capture,
            # Keep the old top-level fields for operators/scripts that only
            # inspect the challenger capture, while exposing the full pair.
            **candidate_capture,
        }
    except (OSError, RuntimeError, ValueError) as exc:
        return {
            "status": "failed",
            "reason": f"live_capture_failed:{type(exc).__name__}:{exc}",
        }


def _load_natural_training_samples(
    *,
    output_root: Path,
    challenger_payload: Mapping[str, Any] | None,
    feature_count: int,
    fixed_round_trip_cost_bp: int | None,
    training_as_of: str,
    data_root: Path | None,
    source_db: Path,
    cost_scenario: RecommendationCostScenario | Mapping[str, Any] | None = None,
    AFTER_COST_NULL_BENCHMARK_BASELINE_ID: str,
    AFTER_COST_NULL_BENCHMARK_PROBABILITY_BP: int,
    NULL_BENCHMARK_BASELINE_ID: str,
    NULL_BENCHMARK_PROBABILITY_BP: int,
    Path: type[Path],
    RecommendationCalibrationSample: type[RecommendationCalibrationSample],
    _load_active_model_training_samples: Callable[..., tuple[RecommendationCalibrationSample, ...]],
    _metadata_int_or_none: Callable[..., int | None],
    _verify_capture_document: Callable[..., None],
    cost_scenario_from_metadata: Callable[..., RecommendationCostScenario],
    date: type[date],
    json: ModuleType,
    normalize_cost_scenario: Callable[..., RecommendationCostScenario],
    verify_saved_scheduled_snapshot_source_binding: Callable[..., None],
) -> tuple[RecommendationCalibrationSample, ...]:
    """Recover traceable natural rows from retired and adopted model paths.

    The normal pending challenger remains frozen.  After a qualified natural
    no-improvement result, the next cycle may train on its matured rows.  Rows
    from an adopted model are converted to absolute-label rows with the
    explicit null benchmark as the training baseline; the active model's
    delivered probability is never used as a hidden target or benchmark.
    """

    expected_scenario = normalize_cost_scenario(
        cost_scenario,
        fixed_round_trip_cost_bp=(
            fixed_round_trip_cost_bp if cost_scenario is None else None
        ),
    )
    expected_scenario_hash = (
        expected_scenario.scenario_hash if expected_scenario.is_estimated else ""
    )
    samples: list[_Type_RecommendationCalibrationSample] = []
    seen_keys: set[tuple[str, str, int, str]] = set()
    seen_rows: set[str] = set()
    cutoff = date.fromisoformat(str(training_as_of)[:10])
    if challenger_payload and challenger_payload.get("status") == "retired":
        candidate_id = str(challenger_payload.get("candidate_id") or "")
        candidate_freeze_hash = str(challenger_payload.get("candidate_freeze_hash") or "")
        evidence_root = Path(output_root).resolve() / "recommendation_learning" / "evidence" / candidate_id
        if candidate_id and candidate_freeze_hash and evidence_root.is_dir():
            for evidence_path in sorted(evidence_root.glob("*.json")):
                try:
                    evidence_payload = json.loads(evidence_path.read_text(encoding="utf-8"))
                    if not isinstance(evidence_payload, Mapping):
                        continue
                    if evidence_payload.get("schema_version") not in {
                        "recommendation-natural-forward-evidence.v2",
                        "recommendation-natural-forward-evidence.v3",
                    }:
                        continue
                    if evidence_payload.get("candidate_freeze_hash") != candidate_freeze_hash:
                        continue
                    if evidence_payload.get("status") != "matured":
                        continue
                    evidence_scenario = cost_scenario_from_metadata(
                        evidence_payload,
                        fixed_round_trip_cost_bp=_metadata_int_or_none(
                            evidence_payload.get("fixed_round_trip_cost_bp")
                        ),
                    )
                    if evidence_scenario.is_estimated != expected_scenario.is_estimated:
                        continue
                    if expected_scenario_hash and evidence_scenario.scenario_hash != expected_scenario_hash:
                        continue
                    if not expected_scenario_hash and evidence_scenario.scenario_hash != expected_scenario.scenario_hash:
                        continue
                    capture_path = Path(str(evidence_payload.get("capture_path") or "")).resolve()
                    capture_payload = json.loads(capture_path.read_text(encoding="utf-8"))
                    if not isinstance(capture_payload, Mapping):
                        continue
                    _verify_capture_document(capture_payload, source_binding_verifier=verify_saved_scheduled_snapshot_source_binding)
                    capture_rows = {
                        str(row.get("row_id")): row
                        for row in capture_payload.get("rows", [])
                        if isinstance(row, Mapping) and row.get("row_id")
                    }
                    comparisons = evidence_payload.get("comparisons")
                    if not isinstance(comparisons, list):
                        continue
                    for comparison in comparisons:
                        if not isinstance(comparison, Mapping):
                            continue
                        row_id = str(comparison.get("capture_row_id") or "")
                        row_seen_key = f"{evidence_scenario.scenario_hash}:{row_id}"
                        capture_row = capture_rows.get(row_id)
                        if not row_id or row_seen_key in seen_rows or capture_row is None:
                            continue
                        baseline_id = str(
                            comparison.get("probability_baseline_id")
                            or capture_row.get("probability_baseline_id")
                            or evidence_payload.get("probability_baseline_id")
                            or ""
                        )
                        if baseline_id != NULL_BENCHMARK_BASELINE_ID:
                            continue
                        feature_values = comparison.get("feature_values") or capture_row.get("feature_values")
                        if not isinstance(feature_values, list) or len(feature_values) != feature_count:
                            continue
                        symbol = str(comparison.get("symbol") or capture_row.get("symbol") or "")
                        decision = str(comparison.get("capture_as_of_date") or capture_row.get("decision_date") or "")[:10]
                        key = (
                            symbol,
                            decision,
                            20,
                            evidence_scenario.scenario_hash,
                        )
                        if not symbol or key in seen_keys:
                            continue
                        benchmark = comparison.get("benchmark_return_bp")
                        stock_return = comparison.get("stock_return_bp")
                        label_available = str(comparison.get("label_available_date") or "")[:10]
                        if benchmark is None or stock_return is None or not label_available:
                            continue
                        if date.fromisoformat(label_available) > cutoff:
                            continue
                        liquidity = comparison.get("observed_liquidity_cost_bp")
                        if comparison.get("observed_liquidity_cost_source") is None:
                            liquidity = None
                        estimated = evidence_scenario.is_estimated
                        sample = RecommendationCalibrationSample.from_forward_return(
                            row_id=f"natural-forward:{candidate_id}:{row_id}",
                            symbol=symbol,
                            decision_date=decision,
                            feature_as_of_date=str(
                                comparison.get("feature_as_of_date")
                                or capture_row.get("feature_as_of_date")
                                or ""
                            )[:10],
                            feature_available_date=str(
                                comparison.get("feature_available_date")
                                or capture_row.get("feature_available_date")
                                or ""
                            )[:10],
                            label_end_date=str(comparison.get("label_end_date") or "")[:10],
                            label_available_date=label_available,
                            feature_values=tuple(
                                None if value is None else int(value) for value in feature_values
                            ),
                            stock_return_bp=int(stock_return),
                            benchmark_return_bp=int(benchmark),
                            fixed_round_trip_cost_bp=(
                                None
                                if estimated
                                else int(
                                    evidence_payload.get(
                                        "fixed_round_trip_cost_bp",
                                        fixed_round_trip_cost_bp,
                                    )
                                )
                            ),
                            cost_scenario=(evidence_scenario if estimated else None),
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
                            net_profit_twd=(
                                comparison.get("net_profit_twd") if estimated else None
                            ),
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
                            source_quality="natural_forward",
                        )
                        samples.append(sample)
                        seen_rows.add(row_seen_key)
                        seen_keys.add(key)
                except (OSError, UnicodeError, json.JSONDecodeError, TypeError, ValueError, KeyError):
                    continue
    samples.extend(
        _load_active_model_training_samples(
            output_root=output_root,
            feature_count=feature_count,
            fixed_round_trip_cost_bp=fixed_round_trip_cost_bp,
            cost_scenario=expected_scenario,
            training_as_of=cutoff.isoformat(),
            data_root=data_root,
            source_db=source_db,
            seen_keys=seen_keys,
            seen_rows=seen_rows,
        )
    )
    return tuple(samples)


def _verified_current_capture_session_proof(
    *,
    provider: MLHistoricalSnapshotProvider,
    decision_date: date,
    observed_at: datetime,
    calendar_cache_path: Path | None,
    temporary_closure_path: Path | None,
    OfficialTradingCalendar: type[OfficialTradingCalendar],
    _build_current_observed_entry_session_proof: Callable[..., dict[str, Any]],
    _natural_maturity_calendar_paths: Callable[..., tuple[Path, Path | None]],
) -> dict[str, Any]:
    """Return the hash-bound official session proof without a live lookup."""

    resolved_calendar_path, resolved_temporary_path = _natural_maturity_calendar_paths(
        calendar_cache_path=calendar_cache_path,
        temporary_closure_path=temporary_closure_path,
    )
    calendar = OfficialTradingCalendar(
        db_path=provider.database_path,
        calendar_cache_path=resolved_calendar_path,
        temporary_closure_path=resolved_temporary_path,
    )
    # 日曆證據由 operation 保存；不用已移除的 instance 私有 memo。
    # 同一 operation 重驗原 cache bytes／live freshness，不允許網路 fallback。
    with calendar.read_operation(allow_online_probe=False) as operation:
        is_trading_day, reason = operation.is_official_trading_day(decision_date)
        if is_trading_day is not True:
            raise ValueError(f"official session is unresolved or closed: {reason}")
        evidence = operation.evidence_for(decision_date)
    if evidence.get("mode") != "hash_bound_official_calendar_cache":
        # A local market-index row can also resolve a trading day, but it is
        # insufficient for a close-time proof. Never replace the official
        # cache with a weekday or database-presence assumption.
        raise ValueError("hash-bound official annual calendar cache is required")
    return _build_current_observed_entry_session_proof(
        decision_date=decision_date,
        observed_at=observed_at,
        calendar_evidence=evidence,
    )
