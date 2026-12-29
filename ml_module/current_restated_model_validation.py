"""Validation of research-model contracts, estimator bundles and fold evidence."""

from __future__ import annotations

from dataclasses import dataclass
from hashlib import sha256
import json
from typing import Any, Mapping, Sequence, cast

import numpy as np
from sklearn.ensemble import HistGradientBoostingRegressor
from sklearn.impute import SimpleImputer
from sklearn.linear_model import Ridge
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import StandardScaler
from sklearn.utils.validation import check_is_fitted

from ml_module.allocation_training_service import FeaturePackDefinition
from ml_module.current_restated_research_invocation import CurrentRestatedResearchError


@dataclass(frozen=True)
class ModelValidationPorts:
    _CURRENT_RESTATED_FOLD_CALENDAR_V1: Any
    _CURRENT_RESTATED_FOLD_CALENDAR_V2: Any
    _CURRENT_RESTATED_MINIMUM_CALENDAR_SESSIONS: Any
    _aware_iso: Any
    _canonical_json_bytes: Any
    _declared_estimator_classes: Any
    _mapping: Any
    _plain_sha256: Any
    _sha256_bytes: Any
    _strict_date: Any


def _validate_model_bundle(
    models: Mapping[str, Any],
    model_keys: tuple[str, ...],
    packs: Sequence[FeaturePackDefinition],
) -> dict[str, dict[str, Any]]:
    pack_by_id = {pack.pack_id: pack for pack in packs}
    if set(models) != set(model_keys):
        raise CurrentRestatedResearchError("model keys disagree with the fit audit")
    shape_map: dict[str, dict[str, Any]] = {}
    for key, model in models.items():
        try:
            prefix, pack_id, horizon_text, algorithm = key.split("|", 3)
            horizon = int(horizon_text.removeprefix("h"))
        except (ValueError, TypeError) as exc:
            raise CurrentRestatedResearchError("model key is malformed") from exc
        if prefix != "final" or pack_id not in pack_by_id or horizon <= 0:
            raise CurrentRestatedResearchError("model key is outside the final research profile")
        width = len(pack_by_id[pack_id].feature_ids)
        if algorithm == "ridge_logistic":
            if type(model) is not Pipeline:
                raise CurrentRestatedResearchError("Ridge estimator is not the expected sklearn pipeline")
            try:
                check_is_fitted(model)
            except Exception as exc:
                raise CurrentRestatedResearchError("Ridge pipeline is not fitted") from exc
            if tuple(name for name, _ in model.steps) != ("imputer", "scaler", "model"):
                raise CurrentRestatedResearchError("Ridge pipeline steps are incompatible")
            imputer = model.named_steps["imputer"]
            scaler = model.named_steps["scaler"]
            regressor = model.named_steps["model"]
            if (
                type(imputer) is not SimpleImputer
                or imputer.strategy != "median"
                or imputer.add_indicator is not True
                or imputer.keep_empty_features is not True
                or type(scaler) is not StandardScaler
                or type(regressor) is not Ridge
                or int(model.n_features_in_) != width
            ):
                raise CurrentRestatedResearchError("Ridge pipeline parameters or width are incompatible")
            for fitted_component in (imputer, scaler, regressor):
                try:
                    check_is_fitted(fitted_component)
                except Exception as exc:
                    raise CurrentRestatedResearchError("Ridge pipeline contains an unfitted component") from exc
            indicator = getattr(imputer, "indicator_", None)
            indicator_indices_value = getattr(indicator, "features_", None)
            if (
                indicator is None
                or not isinstance(indicator_indices_value, np.ndarray)
                or indicator_indices_value.ndim != 1
                or not np.issubdtype(indicator_indices_value.dtype, np.integer)
            ):
                raise CurrentRestatedResearchError("Ridge pipeline missing-indicator metadata is invalid")
            indicator_indices = tuple(int(value) for value in indicator_indices_value.tolist())
            if (
                len(indicator_indices) != len(set(indicator_indices))
                or tuple(sorted(indicator_indices)) != indicator_indices
                or any(value < 0 or value >= width for value in indicator_indices)
            ):
                raise CurrentRestatedResearchError("Ridge pipeline missing-indicator columns are invalid")
            transformed_width = width + len(indicator_indices)
            if (
                getattr(imputer, "statistics_", np.empty(0)).shape != (width,)
                or getattr(scaler, "n_features_in_", None) != transformed_width
                or getattr(regressor, "n_features_in_", None) != transformed_width
            ):
                raise CurrentRestatedResearchError("Ridge pipeline fitted component shapes are incompatible")
            matrix_width = transformed_width
        elif algorithm == "hist_gradient_boosting":
            if type(model) is not HistGradientBoostingRegressor or int(model.n_features_in_) != width * 2:
                raise CurrentRestatedResearchError("HistGradientBoosting shape or estimator class is incompatible")
            try:
                check_is_fitted(model)
            except Exception as exc:
                raise CurrentRestatedResearchError("HistGradientBoosting estimator is not fitted") from exc
            matrix_width = width * 2
            transformed_width = matrix_width
            indicator_indices = ()
        else:
            raise CurrentRestatedResearchError("model key names an unsupported algorithm")
        shape_map[key] = {
            "feature_width": width,
            "matrix_width": matrix_width,
            "transformed_width": transformed_width,
            "missing_indicator_indices": list(indicator_indices),
            "horizon": horizon,
        }
    return shape_map


def _validate_manifest_registry_impl(manifest: Mapping[str, Any], registry: Sequence[Mapping[str, Any]], *, ports: ModelValidationPorts) -> tuple[tuple[str, ...], dict[str, int], tuple[FeaturePackDefinition, ...]]:
    _canonical_json_bytes = ports._canonical_json_bytes
    _mapping = ports._mapping

    entry = _mapping(manifest.get("feature_registry"), "feature_registry")
    ids: list[str] = []
    scales: dict[str, int] = {}
    for item in registry:
        feature_id = item.get("feature_id")
        scale = item.get("scale")
        if not isinstance(feature_id, str) or isinstance(scale, bool) or not isinstance(scale, int) or not 0 <= scale <= 18:
            raise CurrentRestatedResearchError("loaded feature registry has an invalid ID or exponent")
        ids.append(feature_id)
        scales[feature_id] = scale
    if len(ids) != len(set(ids)) or ids != entry.get("feature_ids") or scales != entry.get("scale_exponents"):
        raise CurrentRestatedResearchError("loaded registry order or scales differ from model manifest")
    if sha256(_canonical_json_bytes(registry)).hexdigest() != entry.get("sha256"):
        raise CurrentRestatedResearchError("feature registry canonical hash mismatch")
    raw_packs = manifest.get("feature_packs")
    if not isinstance(raw_packs, list) or not raw_packs:
        raise CurrentRestatedResearchError("model feature packs are absent")
    packs = tuple(
        FeaturePackDefinition(str(item["pack_id"]), tuple(str(value) for value in item["feature_ids"]))
        for item in raw_packs
        if isinstance(item, dict)
    )
    if len(packs) != len(raw_packs) or [feature for pack in packs for feature in pack.feature_ids] != ids:
        raise CurrentRestatedResearchError("model packs do not partition the ordered registry")
    return tuple(ids), scales, packs


def _declared_estimator_classes(model_keys: Sequence[str]) -> dict[str, str]:
    classes: dict[str, str] = {}
    for key in model_keys:
        try:
            prefix, _pack_id, horizon_text, algorithm = key.split("|", 3)
            horizon = int(horizon_text.removeprefix("h"))
        except (AttributeError, TypeError, ValueError) as exc:
            raise CurrentRestatedResearchError("model key is malformed") from exc
        if prefix != "final" or horizon <= 0:
            raise CurrentRestatedResearchError("model key is outside the approved final profile")
        if algorithm == "ridge_logistic":
            classes[key] = "sklearn.pipeline.Pipeline"
        elif algorithm == "hist_gradient_boosting":
            classes[key] = "sklearn.ensemble.HistGradientBoostingRegressor"
        else:
            raise CurrentRestatedResearchError("model key names an unsupported estimator profile")
    return classes


def _validate_declared_model_contract_impl(entry: Mapping[str, Any], audit: Mapping[str, Any], packs: Sequence[FeaturePackDefinition], *, ports: ModelValidationPorts) -> list[str]:
    """Validate declared identity and dimensions using JSON before loading pickle bytes."""
    _declared_estimator_classes = ports._declared_estimator_classes
    _strict_date = ports._strict_date


    keys_value = entry.get("model_keys")
    if (
        not isinstance(keys_value, list)
        or not keys_value
        or any(not isinstance(key, str) for key in keys_value)
        or keys_value != sorted(set(keys_value))
    ):
        raise CurrentRestatedResearchError("model key list must be a sorted unique string list")
    model_keys = cast(list[str], keys_value)
    if audit.get("model_keys") != model_keys:
        raise CurrentRestatedResearchError("fit audit model keys differ from the declared bundle")
    classes = entry.get("estimator_classes")
    if not isinstance(classes, dict) or classes != _declared_estimator_classes(model_keys):
        raise CurrentRestatedResearchError("declared estimator classes differ from the fixed research profile")
    shapes = entry.get("shapes")
    if not isinstance(shapes, dict) or set(shapes) != set(model_keys):
        raise CurrentRestatedResearchError("declared model shapes are incomplete")
    pack_by_id = {pack.pack_id: pack for pack in packs}
    horizons: set[int] = set()
    algorithms: set[str] = set()
    for key in model_keys:
        try:
            prefix, pack_id, horizon_text, algorithm = key.split("|", 3)
            horizon_text_value = horizon_text.removeprefix("h")
            horizon = int(horizon_text_value)
        except (AttributeError, TypeError, ValueError) as exc:
            raise CurrentRestatedResearchError("model key is malformed") from exc
        if (
            prefix != "final"
            or pack_id not in pack_by_id
            or horizon <= 0
            or str(horizon) != horizon_text_value
            or algorithm not in {"ridge_logistic", "hist_gradient_boosting"}
        ):
            raise CurrentRestatedResearchError("model key is outside the declared feature/horizon profile")
        width = len(pack_by_id[pack_id].feature_ids)
        shape = shapes.get(key)
        if not isinstance(shape, dict):
            raise CurrentRestatedResearchError("declared model shape is outside the fixed profile")
        indicator_indices = shape.get("missing_indicator_indices")
        if (
            not isinstance(indicator_indices, list)
            or any(type(value) is not int for value in indicator_indices)
            or len(indicator_indices) != len(set(indicator_indices))
            or indicator_indices != sorted(indicator_indices)
            or any(value < 0 or value >= width for value in indicator_indices)
        ):
            raise CurrentRestatedResearchError("declared missing-indicator columns are invalid")
        transformed_width = width + len(indicator_indices) if algorithm == "ridge_logistic" else width * 2
        expected_matrix_width = transformed_width
        if algorithm == "hist_gradient_boosting" and indicator_indices:
            raise CurrentRestatedResearchError("HistGradientBoosting cannot declare imputer indicators")
        if (
            not isinstance(shape, dict)
            or set(shape)
            != {
                "feature_width",
                "matrix_width",
                "transformed_width",
                "missing_indicator_indices",
                "horizon",
            }
            or any(
                isinstance(shape.get(field), bool) or not isinstance(shape.get(field), int)
                for field in ("feature_width", "matrix_width", "transformed_width", "horizon")
            )
            or shape
            != {
                "feature_width": width,
                "matrix_width": expected_matrix_width,
                "transformed_width": transformed_width,
                "missing_indicator_indices": indicator_indices,
                "horizon": horizon,
            }
        ):
            raise CurrentRestatedResearchError("declared model shape is outside the fixed profile")
        horizons.add(horizon)
        algorithms.add(algorithm)
    audit_algorithms = audit.get("algorithm_ids")
    if (
        not isinstance(audit_algorithms, list)
        or any(not isinstance(item, str) for item in audit_algorithms)
        or sorted(set(audit_algorithms)) != sorted(algorithms)
        or len(audit_algorithms) != len(algorithms)
        or audit.get("horizons") != sorted(horizons)
    ):
        raise CurrentRestatedResearchError("fit audit algorithm or horizon inventory differs from model keys")
    if (
        audit.get("schema_version") != "current-restated-outcome-only-fit-audit.v1"
        or audit.get("dataset_temporality") != "current_restated_research"
        or audit.get("target_heads") != ["benchmark_excess_return_bp"]
        or audit.get("status") != "verified_base_outcome_only"
        or audit.get("historical_pit") is not False
        or audit.get("formal_oos_allowed") is not False
        or audit.get("production_action_allowed") is not False
        or audit.get("full_allocation_status") != "blocked_full_allocation_teacher_unavailable"
    ):
        raise CurrentRestatedResearchError("fit audit capability contract is invalid")
    sample_count = audit.get("sample_count")
    if isinstance(sample_count, bool) or not isinstance(sample_count, int) or sample_count <= 0:
        raise CurrentRestatedResearchError("fit audit sample count is invalid")
    calendar_value = audit.get("event_date_calendar")
    if (
        not isinstance(calendar_value, list)
        or not calendar_value
        or any(not isinstance(value, str) for value in calendar_value)
    ):
        raise CurrentRestatedResearchError("fit audit complete event-date calendar is invalid")
    parsed_calendar = [_strict_date(value, "fit_audit.event_date_calendar") for value in calendar_value]
    if parsed_calendar != sorted(set(parsed_calendar)):
        raise CurrentRestatedResearchError("fit audit event-date calendar is not sorted and unique")
    calendar_bytes = json.dumps(
        calendar_value,
        ensure_ascii=False,
        sort_keys=False,
        separators=(",", ":"),
        allow_nan=False,
    ).encode("utf-8")
    if audit.get("event_date_calendar_sha256") != sha256(calendar_bytes).hexdigest():
        raise CurrentRestatedResearchError("fit audit event-date calendar hash mismatch")
    calendar_value = audit.get("event_date_calendar")
    if (
        not isinstance(calendar_value, list)
        or not calendar_value
        or any(not isinstance(value, str) for value in calendar_value)
    ):
        raise CurrentRestatedResearchError("fit audit complete event-date calendar is invalid")
    parsed_calendar = [_strict_date(value, "fit_audit.event_date_calendar") for value in calendar_value]
    if parsed_calendar != sorted(set(parsed_calendar)):
        raise CurrentRestatedResearchError("fit audit event-date calendar is not sorted and unique")
    calendar_bytes = json.dumps(
        calendar_value,
        ensure_ascii=False,
        sort_keys=False,
        separators=(",", ":"),
        allow_nan=False,
    ).encode("utf-8")
    if audit.get("event_date_calendar_sha256") != sha256(calendar_bytes).hexdigest():
        raise CurrentRestatedResearchError("fit audit event-date calendar hash mismatch")
    folds = audit.get("folds")
    if not isinstance(folds, list) or not folds:
        raise CurrentRestatedResearchError("fit audit fold records are missing")
    for fold in folds:
        if (
            not isinstance(fold, dict)
            or fold.get("label_head") != "benchmark_excess_return_bp"
            or isinstance(fold.get("purge_trading_days"), bool)
            or fold.get("purge_trading_days") != 60
            or isinstance(fold.get("embargo_trading_days"), bool)
            or fold.get("embargo_trading_days") != 5
            or fold.get("preprocessing_fit_scope") != "fold-local-training-rows-only"
        ):
            raise CurrentRestatedResearchError("fit audit fold contract is invalid")
    return model_keys


def _validate_verified_current_restated_fold_qualification_impl(audit: Mapping[str, Any], *, expected_direct_manifest_sha256: str, expected_direct_event_date_calendar_sha256: str | None=None, ports: ModelValidationPorts) -> None:
    """拒絕只宣告 60/5 或小型 smoke fold 的模型發布與重載。"""
    _CURRENT_RESTATED_FOLD_CALENDAR_V1 = ports._CURRENT_RESTATED_FOLD_CALENDAR_V1
    _CURRENT_RESTATED_FOLD_CALENDAR_V2 = ports._CURRENT_RESTATED_FOLD_CALENDAR_V2
    _CURRENT_RESTATED_MINIMUM_CALENDAR_SESSIONS = ports._CURRENT_RESTATED_MINIMUM_CALENDAR_SESSIONS
    _canonical_json_bytes = ports._canonical_json_bytes
    _plain_sha256 = ports._plain_sha256
    _sha256_bytes = ports._sha256_bytes
    _strict_date = ports._strict_date


    qualification = audit.get("current_restated_verified_fold_qualification")
    fit_selection = audit.get("fit_selection")
    expected_fit_selection = {
        "profile": "core19_current_restated_outcome_only.v1",
        "horizons": [5],
        "algorithms": ["ridge_logistic"],
        "random_state": 42,
        "ridge_alpha": 1,
        "hgb_max_iter": 60,
        "hgb_max_iter_applicability": "not_used_by_ridge_logistic_profile",
    }
    if fit_selection != expected_fit_selection:
        raise CurrentRestatedResearchError("fit audit estimator selection differs from the fixed CORE19 profile")
    if not isinstance(qualification, Mapping):
        raise CurrentRestatedResearchError("fit audit lacks verified full-calendar fold qualification")
    calendar = audit.get("event_date_calendar")
    if not isinstance(calendar, list) or any(type(item) is not str for item in calendar):
        raise CurrentRestatedResearchError("fit audit complete event-date calendar is invalid")
    qualification_schema = qualification.get("schema_version")
    calendar_count = qualification.get("event_date_calendar_count")
    common_policy_valid = (
        type(calendar_count) is int
        and qualification.get("minimum_mature_train_dates") == 125
        and qualification.get("minimum_test_dates") == 63
        and qualification.get("minimum_purge_trading_days") == 60
        and qualification.get("minimum_embargo_trading_days") == 5
        and qualification.get("minimum_qualified_fold_count") == 4
    )
    if qualification_schema == _CURRENT_RESTATED_FOLD_CALENDAR_V1:
        calendar_contract_valid = len(calendar) == _CURRENT_RESTATED_MINIMUM_CALENDAR_SESSIONS and (
            calendar_count == _CURRENT_RESTATED_MINIMUM_CALENDAR_SESSIONS
        )
    elif qualification_schema == _CURRENT_RESTATED_FOLD_CALENDAR_V2:
        calendar_contract_valid = (
            len(calendar) >= _CURRENT_RESTATED_MINIMUM_CALENDAR_SESSIONS
            and calendar_count == len(calendar)
            and qualification.get("minimum_event_date_calendar_count")
            == _CURRENT_RESTATED_MINIMUM_CALENDAR_SESSIONS
            and qualification.get("calendar_scope")
            == "complete_verified_direct_event_date_calendar"
            and _plain_sha256(
                qualification.get("direct_event_date_calendar_sha256"),
                "fold_qualification.direct_event_date_calendar_sha256",
            )
            == _plain_sha256(
                qualification.get("event_date_calendar_sha256"),
                "fold_qualification.event_date_calendar_sha256",
            )
            and expected_direct_event_date_calendar_sha256 is not None
            and _plain_sha256(
                qualification.get("direct_event_date_calendar_sha256"),
                "fold_qualification.direct_event_date_calendar_sha256",
            )
            == _plain_sha256(
                expected_direct_event_date_calendar_sha256,
                "expected_direct_event_date_calendar_sha256",
            )
        )
    else:
        calendar_contract_valid = False
    if not common_policy_valid or not calendar_contract_valid:
        raise CurrentRestatedResearchError(
            "fit audit does not bind a complete verified calendar with the required 905/125/63/60/5/minimum-4 profile"
        )
    expected_direct = _plain_sha256(
        expected_direct_manifest_sha256, "expected_direct_manifest_sha256"
    )
    if _plain_sha256(
        qualification.get("direct_manifest_sha256"), "fold_qualification.direct_manifest_sha256"
    ) != expected_direct:
        raise CurrentRestatedResearchError("fold qualification is bound to another Direct manifest")
    parsed_calendar = [_strict_date(item, "fit_audit.event_date_calendar") for item in calendar]
    if parsed_calendar != sorted(set(parsed_calendar)):
        raise CurrentRestatedResearchError("fit audit event-date calendar is not sorted and unique")
    calendar_sha = _sha256_bytes(_canonical_json_bytes(calendar))
    if (
        _plain_sha256(
            audit.get("event_date_calendar_sha256"), "fit_audit.event_date_calendar_sha256"
        ) != calendar_sha
        or _plain_sha256(
            qualification.get("event_date_calendar_sha256"),
            "fold_qualification.event_date_calendar_sha256",
        ) != calendar_sha
    ):
        raise CurrentRestatedResearchError("fit audit calendar hash differs from qualified calendar bytes")
    calendar_positions = {value: index for index, value in enumerate(calendar)}
    raw_fold_rows = audit.get("folds")
    qualified_folds = qualification.get("folds")
    if not isinstance(raw_fold_rows, list) or not isinstance(qualified_folds, list):
        raise CurrentRestatedResearchError("fit audit fold inventories are invalid")
    if len(qualified_folds) < 4:
        raise CurrentRestatedResearchError("fit audit has fewer than four qualified folds")
    qualified_by_id: dict[str, Mapping[str, Any]] = {}
    previous_test_end: int | None = None
    for item in qualified_folds:
        if not isinstance(item, Mapping) or not isinstance(item.get("fold_id"), str):
            raise CurrentRestatedResearchError("qualified fold record is malformed")
        fold_id = str(item["fold_id"])
        if fold_id in qualified_by_id:
            raise CurrentRestatedResearchError("qualified fold ids are duplicated")
        qualified_by_id[fold_id] = item
        start_text = item.get("test_start")
        end_text = item.get("test_end")
        if type(start_text) is not str or type(end_text) is not str:
            raise CurrentRestatedResearchError("qualified fold test bounds are missing")
        start_date = _strict_date(start_text, "qualified_fold.test_start")
        end_date = _strict_date(end_text, "qualified_fold.test_end")
        if start_text not in calendar_positions or end_text not in calendar_positions:
            raise CurrentRestatedResearchError("qualified fold bounds are outside the full calendar")
        start_index = calendar_positions[start_text]
        end_index = calendar_positions[end_text]
        train_indices = item.get("train_date_indices")
        test_indices = item.get("test_date_indices")
        int_list = lambda value: (
            isinstance(value, list)
            and all(type(entry) is int and 0 <= entry < len(calendar) for entry in value)
            and value == sorted(set(value))
        )
        if not int_list(train_indices) or not int_list(test_indices):
            raise CurrentRestatedResearchError("qualified fold calendar indices are invalid")
        if (
            not train_indices
            or not test_indices
            or test_indices[0] != start_index
            or test_indices[-1] != end_index
            or len(test_indices) < 63
            or len(train_indices) < 125
        ):
            raise CurrentRestatedResearchError("qualified fold has fewer than 125/63 calendar dates")
        actual_purge = start_index - train_indices[-1] - 1
        if (
            type(item.get("actual_purge_trading_days")) is not int
            or item.get("actual_purge_trading_days") != actual_purge
            or actual_purge < 60
        ):
            raise CurrentRestatedResearchError("qualified fold does not prove 60 actual purge sessions")
        actual_embargo = item.get("actual_embargo_trading_days")
        if type(actual_embargo) is not int or actual_embargo < 5:
            raise CurrentRestatedResearchError("qualified fold does not prove 5 embargo sessions")
        if previous_test_end is None:
            if item.get("embargo_verification_basis") != "public_direct_loader_verified_initial_fold_policy":
                raise CurrentRestatedResearchError("first fold lacks the Direct-loader verified embargo basis")
        else:
            calendar_gap = start_index - previous_test_end - 1
            if (
                item.get("embargo_verification_basis") != "complete_verified_calendar_between_test_windows"
                or actual_embargo != calendar_gap
                or calendar_gap < 5
            ):
                raise CurrentRestatedResearchError("qualified fold embargo differs from full calendar dates")
        previous_test_end = end_index
        mature_count = item.get("mature_train_date_count")
        test_count = item.get("test_date_count")
        if (
            type(mature_count) is not int
            or mature_count < 125
            or mature_count > len(train_indices)
            or type(test_count) is not int
            or test_count != len(test_indices)
            or test_count < 63
        ):
            raise CurrentRestatedResearchError("qualified fold mature train/test counts are insufficient")
        max_label_end = item.get("max_train_label_end_date")
        if type(max_label_end) is not str or _strict_date(
            max_label_end, "qualified_fold.max_train_label_end_date"
        ) >= start_date:
            raise CurrentRestatedResearchError("qualified fold train label reaches its test boundary")
        if end_date < start_date:
            raise CurrentRestatedResearchError("qualified fold date bounds are reversed")

    grouped_raw: dict[str, list[Mapping[str, Any]]] = {}
    for row in raw_fold_rows:
        if not isinstance(row, Mapping) or not isinstance(row.get("fold_id"), str):
            raise CurrentRestatedResearchError("fit audit fold row is malformed")
        grouped_raw.setdefault(str(row["fold_id"]), []).append(row)
    if set(grouped_raw) != set(qualified_by_id):
        raise CurrentRestatedResearchError("fit audit fold qualification does not cover every fitted fold")
    for fold_id, rows in grouped_raw.items():
        qualified = qualified_by_id[fold_id]
        for row in rows:
            if (
                row.get("label_head") != "benchmark_excess_return_bp"
                or row.get("preprocessing_fit_scope") != "fold-local-training-rows-only"
                or row.get("purge_trading_days") != 60
                or row.get("embargo_trading_days") != 5
                or row.get("training_mature_date_count") != qualified.get("mature_train_date_count")
                or row.get("test_date_count") != qualified.get("test_date_count")
            ):
                raise CurrentRestatedResearchError("fitted fold audit disagrees with actual qualification")


def _verify_model_fit_clocks_impl(manifest: Mapping[str, Any], audit: Mapping[str, Any], *, ports: ModelValidationPorts) -> None:
    _aware_iso = ports._aware_iso

    fit_cutoff = _aware_iso(str(manifest.get("training_as_of")), "manifest.training_as_of")
    audit_cutoff = _aware_iso(str(audit.get("training_as_of")), "fit_audit.training_as_of")
    fit_completed = _aware_iso(str(manifest.get("fit_completed_at")), "manifest.fit_completed_at")
    model_available = _aware_iso(str(manifest.get("model_available_at")), "manifest.model_available_at")
    if audit_cutoff != fit_cutoff or fit_completed < fit_cutoff or model_available != fit_completed:
        raise CurrentRestatedResearchError("manifest and audit fit clocks are inconsistent")
    execution = manifest.get("fit_execution")
    if not isinstance(execution, dict):
        raise CurrentRestatedResearchError("fit execution receipt is missing")
    if (
        execution.get("fit_cutoff") != fit_cutoff.isoformat()
        or execution.get("started_or_frozen_at") != fit_cutoff.isoformat()
    ):
        raise CurrentRestatedResearchError("fit execution receipt clock differs from the fit cutoff")
    process_id = execution.get("process_id")
    argv = execution.get("argv")
    if isinstance(process_id, bool) or not isinstance(process_id, int) or process_id <= 0:
        raise CurrentRestatedResearchError("fit process identity is invalid")
    if not isinstance(argv, list) or any(not isinstance(item, str) for item in argv):
        raise CurrentRestatedResearchError("fit invocation receipt is invalid")
