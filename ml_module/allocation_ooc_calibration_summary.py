"""只使用已成熟 OOF 資料的配置模型校準報告。"""

from __future__ import annotations

from decimal import Decimal, ROUND_HALF_EVEN
from pathlib import Path
from typing import Any, Mapping, Sequence, TYPE_CHECKING, cast

import numpy as np
from numpy.typing import NDArray

if TYPE_CHECKING:
    from ml_module.allocation_out_of_core_training_service import _NumericStore


def _calibration_summary(
    *,
    store: _NumericStore,
    artifacts: Sequence[Mapping[str, Any]],
    batch_size: int,
    _artifact_payload_path: Any,
    _batch_ranges: Any,
    _required_integer: Any,
    _required_text: Any,
    OOF_DTYPE: Any,
    EXPERT_VECTOR_WIDTH: int,
    _close_memmap: Any,
    cross_fitted_binned_calibration: Any,
    EXPERT_HEAD_IDS: Any,
) -> dict[str, Any]:
    """建立只用 prior、已成熟 OOF blocks 的 shadow calibration 報告。"""

    fold_by_id = {
        _required_text(fold.get("fold_id"), field_name="fold_id"): fold
        for fold in store.folds
    }
    fold_ids = tuple(
        _required_text(fold.get("fold_id"), field_name="fold_id")
        for fold in store.folds
    )
    fold_index_by_id = {
        fold_id: index for index, fold_id in enumerate(fold_ids)
    }
    horizons = tuple(
        sorted(
            {
                _required_integer(
                    artifact.get("horizon_trading_days"),
                    field_name="horizon_trading_days",
                )
                for artifact in artifacts
            }
        )
    )
    probability_width = 10_001
    raw_counts = {
        horizon: np.zeros(
            (len(fold_ids), probability_width),
            dtype=np.int64,
        )
        for horizon in horizons
    }
    raw_positive_counts = {
        horizon: np.zeros(
            (len(fold_ids), probability_width),
            dtype=np.int64,
        )
        for horizon in horizons
    }
    calibration_counts = {
        horizon: np.zeros(
            (len(fold_ids), probability_width),
            dtype=np.int64,
        )
        for horizon in horizons
    }
    calibration_positive_counts = {
        horizon: np.zeros(
            (len(fold_ids), probability_width),
            dtype=np.int64,
        )
        for horizon in horizons
    }

    # A source fold contributes to a later calibration fit only when its
    # labels are mature before the next outer fold starts. This keeps the
    # calibration boundary aligned with causal meta OOF fitting.
    calibration_ready_by_fold: dict[str, NDArray[np.bool_]] = {}
    for fold_index, fold in enumerate(store.folds[:-1]):
        fold_id = fold_ids[fold_index]
        refs = store.open_fold_refs(fold, "test")
        next_cutoff = _required_text(
            store.folds[fold_index + 1].get("test_start"),
            field_name="fold.test_start",
        )
        mature_positions = store.mature_positions(
            refs,
            cutoff=next_cutoff,
        )
        ready = np.zeros(len(refs), dtype=np.bool_)
        ready[mature_positions] = True
        calibration_ready_by_fold[fold_id] = ready
        _close_memmap(refs)

    probability_column = EXPERT_HEAD_IDS.index(
        "downside_probability_bp"
    )
    for artifact in artifacts:
        fold_id = _required_text(
            artifact.get("fold_id"),
            field_name="fold_id",
        )
        fold = fold_by_id[fold_id]
        refs = store.open_fold_refs(fold, "test")
        row_count = len(refs)
        if "_run_directory" not in artifact and not isinstance(
            artifact.get("_shared_artifact_paths"), Mapping
        ):
            _close_memmap(refs)
            continue
        horizon = _required_integer(
            artifact.get("horizon_trading_days"),
            field_name="horizon_trading_days",
        )
        fold_index = fold_index_by_id[fold_id]
        calibration_ready = calibration_ready_by_fold.get(fold_id)
        oof = np.memmap(
            _artifact_payload_path(
                artifact=artifact,
                run_directory=Path(str(artifact.get("_run_directory", ""))),
                relative_path="oof.i32",
            ),
            dtype=OOF_DTYPE,
            mode="r",
            shape=(row_count, EXPERT_VECTOR_WIDTH),
        )
        for start, stop in _batch_ranges(row_count, batch_size):
            labels, masks = store.read_label_batch(
                np.asarray(refs[start:stop], dtype=np.int64),
                horizon,
            )
            probability = np.asarray(
                oof[start:stop, probability_column],
                dtype=np.int64,
            )
            observed = np.asarray(labels[:, 2], dtype=np.int64)
            valid = masks[:, 2] == 0
            if np.any((probability < 0) | (probability > 10_000)):
                raise ValueError(
                    "OOF downside probability is outside bp range"
                )
            if np.any((observed[valid] < 0) | (observed[valid] > 1)):
                raise ValueError("downside labels must be binary")
            valid_probability = probability[valid]
            valid_observed = observed[valid]
            if len(valid_probability):
                np.add.at(
                    raw_counts[horizon][fold_index],
                    valid_probability,
                    1,
                )
                np.add.at(
                    raw_positive_counts[horizon][fold_index],
                    valid_probability,
                    valid_observed,
                )
            if calibration_ready is not None:
                ready = calibration_ready[start:stop][valid]
                if np.any(ready):
                    np.add.at(
                        calibration_counts[horizon][fold_index],
                        valid_probability[ready],
                        1,
                    )
                    np.add.at(
                        calibration_positive_counts[horizon][fold_index],
                        valid_probability[ready],
                        valid_observed[ready],
                    )
        _close_memmap(oof)
        _close_memmap(refs)

    reports: list[dict[str, Any]] = []
    for horizon in horizons:
        report = cross_fitted_binned_calibration(
            raw_counts_by_fold=raw_counts[horizon],
            raw_positive_counts_by_fold=raw_positive_counts[horizon],
            calibration_counts_by_fold=calibration_counts[horizon],
            calibration_positive_counts_by_fold=calibration_positive_counts[
                horizon
            ],
            fold_ids=fold_ids,
        )
        reports.append(
            {
                "horizon_trading_days": horizon,
                **report,
            }
        )
    evaluable_reports = [
        report
        for report in reports
        if report.get("cross_fitted_calibration") is True
    ]
    if not evaluable_reports:
        return {
            "status": "not_evaluable",
            "reason": (
                "insufficient_prior_oof_blocks_or_two_label_classes"
            ),
            "ece_bp": None,
            "brier_score_bp": None,
            "threshold_ece_bp": 500,
            "cross_fitted_calibration": False,
            "production_eligible": False,
            "oof_diagnostic_only": True,
            "horizons": reports,
        }
    return {
        "status": "measured_cross_fitted_oof",
        "ece_bp": max(
            int(cast(int, report["ece_bp"]))
            for report in evaluable_reports
        ),
        "brier_score_bp": max(
            int(cast(int, report["brier_score_bp"]))
            for report in evaluable_reports
        ),
        "calibrated_brier_score_bp": max(
            int(cast(int, report["brier_score_bp"]))
            for report in evaluable_reports
        ),
        "uncalibrated_ece_bp": max(
            int(cast(int, report["uncalibrated_ece_bp"]))
            for report in evaluable_reports
        ),
        "uncalibrated_brier_score_bp": max(
            int(cast(int, report["uncalibrated_brier_score_bp"]))
            for report in evaluable_reports
        ),
        "threshold_ece_bp": 500,
        "cross_fitted_calibration": True,
        "production_eligible": False,
        "oof_diagnostic_only": True,
        "horizons": reports,
        "promotion_pass": False,
    }


def _legacy_uncalibrated_calibration_summary(
    *,
    store: _NumericStore,
    artifacts: Sequence[Mapping[str, Any]],
    batch_size: int,
    _artifact_payload_path: Any,
    _batch_ranges: Any,
    _required_integer: Any,
    _required_text: Any,
    OOF_DTYPE: Any,
    EXPERT_VECTOR_WIDTH: int,
) -> dict[str, Any]:
    bins = 10
    count = np.zeros(bins, dtype=np.int64)
    predicted_sum = np.zeros(bins, dtype=np.int64)
    observed_sum = np.zeros(bins, dtype=np.int64)
    squared_error_sum = Decimal(0)
    total = 0
    fold_by_id = {
        _required_text(fold.get("fold_id"), field_name="fold_id"): fold
        for fold in store.folds
    }
    for artifact in artifacts:
        fold_id = _required_text(
            artifact.get("fold_id"),
            field_name="fold_id",
        )
        refs = store.open_fold_refs(fold_by_id[fold_id], "test")
        row_count = len(refs)
        if "_run_directory" not in artifact and not isinstance(
            artifact.get("_shared_artifact_paths"), Mapping
        ):
            # 呼叫端 canonical payload 不持有隱藏路徑時，由 artifact_path
            # 的絕對 parent 無法推導；校準改由 manifest 所在 run 注入。
            continue
        oof = np.memmap(
            _artifact_payload_path(
                artifact=artifact,
                run_directory=Path(str(artifact.get("_run_directory", ""))),
                relative_path="oof.i32",
            ),
            dtype=OOF_DTYPE,
            mode="r",
            shape=(row_count, EXPERT_VECTOR_WIDTH),
        )
        horizon = _required_integer(
            artifact.get("horizon_trading_days"),
            field_name="horizon_trading_days",
        )
        for start, stop in _batch_ranges(row_count, batch_size):
            labels, masks = store.read_label_batch(
                np.asarray(refs[start:stop], dtype=np.int64),
                horizon,
            )
            probability = np.asarray(
                oof[start:stop, 7],
                dtype=np.int64,
            )
            observed = np.asarray(labels[:, 2], dtype=np.int64)
            valid = masks[:, 2] == 0
            for probability_bp, outcome in zip(
                probability[valid],
                observed[valid],
            ):
                bin_index = min(9, int(probability_bp) // 1_000)
                count[bin_index] += 1
                predicted_sum[bin_index] += int(probability_bp)
                observed_sum[bin_index] += int(outcome) * 10_000
                difference = Decimal(int(probability_bp)) / Decimal(10_000)
                difference -= Decimal(int(outcome))
                squared_error_sum += difference * difference
                total += 1
        del oof, refs
    if total == 0:
        return {
            "status": "not_evaluable",
            "reason": "oof_paths_unavailable",
            "ece_bp": None,
            "brier_score_bp": None,
            "threshold_ece_bp": 500,
            "cross_fitted_calibration": False,
        }
    weighted_gap = Decimal(0)
    for index in range(bins):
        if count[index] == 0:
            continue
        predicted = Decimal(int(predicted_sum[index])) / Decimal(
            int(count[index])
        )
        observed_rate = Decimal(int(observed_sum[index])) / Decimal(
            int(count[index])
        )
        weighted_gap += (
            Decimal(int(count[index]))
            * abs(predicted - observed_rate)
        )
    ece_bp = int(
        (weighted_gap / Decimal(total)).quantize(
            Decimal("1"),
            rounding=ROUND_HALF_EVEN,
        )
    )
    brier_bp = int(
        (
            squared_error_sum
            * Decimal(10_000)
            / Decimal(total)
        ).quantize(Decimal("1"), rounding=ROUND_HALF_EVEN)
    )
    return {
        "status": "measured_uncalibrated_oof",
        "ece_bp": ece_bp,
        "brier_score_bp": brier_bp,
        "uncalibrated_brier_score_bp": brier_bp,
        "threshold_ece_bp": 500,
        "cross_fitted_calibration": False,
        "promotion_pass": False,
    }
