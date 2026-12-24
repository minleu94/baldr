"""將 Owner 核准的月營收研究母體接入現況自然結果研究訓練。"""

from __future__ import annotations

from collections import defaultdict
from datetime import date, datetime, timezone
import json
from pathlib import Path
from typing import Any, Mapping, Sequence

from app_module.owner_research_training_universe import (
    OwnerResearchTrainingCohort,
    OwnerResearchTrainingUniverse,
    TrainingMonthlyMode,
    read_owner_research_training_universes,
)
from ml_module.current_observed_feature_snapshot_composer import ScheduledSnapshotSourceBindingVerifier
from ml_module.current_observed_natural_research_fit import (
    VerifiedNaturalResearchCandidate,
    fit_current_observed_natural_research,
)
from ml_module.recommendation_calibration_training import RecommendationCalibrationSample
from ml_module.recommendation_cost_scenario import RecommendationCostScenario
from zoneinfo import ZoneInfo


def fit_owner_t_plus_one_natural_research_from_database(
    *,
    learning_output_root: Path,
    monthly_quality_database: str | Path,
    calendar: object,
    samples: Sequence[RecommendationCalibrationSample],
    fixed_round_trip_cost_bp: int | None,
    cost_scenario: RecommendationCostScenario,
    outcome_receipts: Sequence[Mapping[str, str]],
    source_identity: Mapping[str, Any],
    mode: TrainingMonthlyMode = "observed_monthly",
    data_root: Path | None = None,
    source_binding_verifier: ScheduledSnapshotSourceBindingVerifier | None = None,
) -> Mapping[str, Any]:
    """由完整樣本直接固定單一來源交易，再以實際讀取後的時鐘啟動研究訓練。"""
    rows = tuple(samples)
    if not rows or any(not isinstance(row, RecommendationCalibrationSample) for row in rows):
        raise ValueError("owner_training_samples_required")
    grouped: dict[str, tuple[str, set[str]]] = {}
    for row in rows:
        current = grouped.get(row.decision_date)
        if current is None:
            grouped[row.decision_date] = (row.feature_as_of_date, {row.symbol})
        else:
            source_day, codes = current
            if source_day != row.feature_as_of_date:
                raise ValueError("owner_training_feature_source_date_mismatch")
            codes.add(row.symbol)
    try:
        cohorts = tuple(OwnerResearchTrainingCohort(
            date.fromisoformat(source_day), tuple(sorted(codes)),
        ) for _decision, (source_day, codes) in sorted(grouped.items()))
    except ValueError as exc:
        raise ValueError("owner_training_feature_source_date_invalid") from exc
    universes = read_owner_research_training_universes(
        monthly_quality_database, cohorts=cohorts, calendar=calendar,
        observed_at=datetime.now(timezone.utc), mode=mode,
    )
    evaluation_at = datetime.now(ZoneInfo("Asia/Taipei"))
    return fit_owner_t_plus_one_natural_research(
        learning_output_root=learning_output_root, samples=rows,
        training_as_of=evaluation_at.date(), evaluation_at=evaluation_at,
        fixed_round_trip_cost_bp=fixed_round_trip_cost_bp, cost_scenario=cost_scenario,
        outcome_receipts=outcome_receipts, source_identity=source_identity,
        universes=universes, data_root=data_root, source_binding_verifier=source_binding_verifier,
    )


def fit_owner_t_plus_one_natural_research(
    *,
    learning_output_root: Path,
    samples: Sequence[RecommendationCalibrationSample],
    training_as_of: date,
    evaluation_at: datetime,
    fixed_round_trip_cost_bp: int | None,
    cost_scenario: RecommendationCostScenario,
    outcome_receipts: Sequence[Mapping[str, str]],
    source_identity: Mapping[str, Any],
    universes: Sequence[OwnerResearchTrainingUniverse],
    data_root: Path | None = None,
    source_binding_verifier: ScheduledSnapshotSourceBindingVerifier | None = None,
) -> Mapping[str, Any]:
    """核原收據後、訓練前以固定逐日母體過濾；不授正式訓練或 PIT 資格。"""
    pinned = tuple(universes)
    if not pinned or any(type(universe) is not OwnerResearchTrainingUniverse for universe in pinned):
        raise ValueError("owner_training_universes_required")
    if len({universe.batch_identity_sha256 for universe in pinned}) != 1:
        raise ValueError("owner_training_universe_mixed_source_sessions")
    by_date: dict[str, OwnerResearchTrainingUniverse] = {}
    for universe in pinned:
        universe.validate()
        if evaluation_at.tzinfo is None or evaluation_at.utcoffset() is None:
            raise ValueError("owner_training_evaluation_clock_invalid")
        if universe.approval.decision_at > evaluation_at:
            raise ValueError("owner_training_decision_after_evaluation")
        if datetime.fromisoformat(universe.batch_read_finished_at) > evaluation_at:
            raise ValueError("owner_training_source_read_after_evaluation")
        day = universe.monthly_snapshot.decision_date
        if day in by_date:
            raise ValueError("owner_training_universe_duplicate_date")
        by_date[day] = universe

    def select_verified(
        candidates: tuple[VerifiedNaturalResearchCandidate, ...],
    ) -> tuple[tuple[str, ...], Mapping[str, Any]]:
        groups: dict[str, list[VerifiedNaturalResearchCandidate]] = defaultdict(list)
        for candidate in candidates:
            groups[candidate.decision_date].append(candidate)
        if set(groups) != set(by_date):
            raise ValueError("owner_training_universe_date_scope_mismatch")
        included_ids: set[str] = set()
        evidence: list[dict[str, Any]] = []
        for day in sorted(groups):
            universe = by_date[day]
            universe.validate()
            rows = groups[day]
            candidate_codes = tuple(sorted({row.symbol for row in rows}))
            eligible_codes = frozenset(universe.select_candidate_codes(candidate_codes))
            selected = [row for row in rows if row.symbol in eligible_codes]
            for row in selected:
                if row.feature_as_of_date != universe.approval.source_date.isoformat():
                    raise ValueError("owner_training_feature_source_date_mismatch")
                available = row.feature_available_at
                if type(available) is not str:
                    raise ValueError("owner_training_feature_available_at_missing")
                try:
                    available_at = datetime.fromisoformat(available.replace("Z", "+00:00"))
                except ValueError as exc:
                    raise ValueError("owner_training_feature_available_at_invalid") from exc
                if available_at.tzinfo is None or available_at.utcoffset() is None:
                    raise ValueError("owner_training_feature_available_at_invalid")
                if available_at > universe.approval.decision_at:
                    raise ValueError("owner_training_feature_observed_after_decision")
                included_ids.add(row.row_id)
            evidence.append({
                "source_date": universe.approval.source_date.isoformat(),
                "decision_at": universe.approval.decision_at.isoformat(),
                "mode": universe.mode,
                "universe_sha256": universe.identity_sha256,
                "batch_identity_sha256": universe.batch_identity_sha256,
                "batch_read_started_at": universe.batch_read_started_at,
                "batch_read_finished_at": universe.batch_read_finished_at,
                "monthly_snapshot_sha256": universe.monthly_snapshot.identity_sha256,
                "calendar_trace": json.loads(universe.calendar_trace_json),
                "monthly_facts": [fact.to_dict() for fact in universe.monthly_snapshot.facts],
                "eligible_codes": list(universe.eligible_codes),
                "degraded_codes": list(universe.degraded_codes),
                "unknown_codes": list(universe.unknown_codes),
                "candidate_row_count": len(rows),
                "selected_row_count": len(selected),
            })
        return tuple(row.row_id for row in candidates if row.row_id in included_ids), {
            "schema_version": "owner-t-plus-one-natural-training-selection.v1",
            "source_policy": "owner_t_plus_one_0900_taipei",
            "historical_pit_eligible": False,
            "formal_training_allowed": False,
            "universe_by_decision_date": evidence,
        }

    return fit_current_observed_natural_research(
        learning_output_root=learning_output_root, samples=samples,
        training_as_of=training_as_of, evaluation_at=evaluation_at,
        fixed_round_trip_cost_bp=fixed_round_trip_cost_bp, cost_scenario=cost_scenario,
        outcome_receipts=outcome_receipts, source_identity=source_identity,
        data_root=data_root, source_binding_verifier=source_binding_verifier,
        _verified_sample_selector=select_verified,
    )
