"""PFS-08 多天期橋接與 V27 HGB sklearn 相容規格單元測試。"""

from __future__ import annotations

from datetime import date, timedelta

import pytest

from data_module.gate7_pfs08_horizon_bridge import (
    Gate7Pfs08BridgeError,
    HorizonOutcome,
    MultiHorizonObservationRecord,
    audit_route_b_vs_pfs08_horizon_gap,
    build_v27_hgb_sklearn_compatibility_spec,
    evaluate_pfs08_multi_horizon_maturity,
)
from ml_module.gate7_frozen_hgb import FEATURES as V27_HGB_FEATURES


VALID_HASH = "sha256:" + ("c" * 64)


def _generate_trading_calendar(start: date, count: int) -> list[date]:
    days: list[date] = []
    cur = start
    while len(days) < count:
        if cur.weekday() < 5:
            days.append(cur)
        cur += timedelta(days=1)
    return days


def test_audit_route_b_vs_pfs08_horizon_gap_detects_missing_and_schedules_dates() -> None:
    calendar = _generate_trading_calendar(date(2026, 12, 22), 100)
    report = audit_route_b_vs_pfs08_horizon_gap(
        route_b_horizons=[20],
        required_horizons=(5, 10, 20, 60),
        first_decision_date=calendar[0],
        trading_calendar=calendar,
    )
    assert report["has_gap"] is True
    assert report["missing_horizons"] == (5, 10, 60)
    assert report["formal_credit"] is False
    assert report["blockers"] == (
        "route_b_missing_horizon:h5",
        "route_b_missing_horizon:h10",
        "route_b_missing_horizon:h60",
    )

    schedule = report["earliest_maturity_schedule"]
    assert schedule[5]["first_mature_label"] == "T+6"
    assert schedule[10]["first_mature_label"] == "T+11"
    assert schedule[20]["first_mature_label"] == "T+21"
    assert schedule[60]["first_mature_label"] == "T+61"
    assert schedule[5]["min_batch_mature_label"] == "T+25"
    assert schedule[10]["min_batch_mature_label"] == "T+30"
    assert schedule[20]["min_batch_mature_label"] == "T+40"
    assert schedule[60]["min_batch_mature_label"] == "T+80"
    assert schedule[20]["earliest_first_mature_date"] == calendar[21].isoformat()
    assert schedule[60]["earliest_min_batch_mature_date"] == calendar[80].isoformat()


def test_audit_route_b_vs_pfs08_no_gap_when_all_horizons_present() -> None:
    report = audit_route_b_vs_pfs08_horizon_gap(route_b_horizons=[5, 10, 20, 60])
    assert report["has_gap"] is False
    assert report["missing_horizons"] == ()
    assert report["blockers"] == ()


def _build_full_mature_records(
    calendar: list[date],
    *,
    num_days: int = 20,
    alternate_classes: bool = True,
) -> list[MultiHorizonObservationRecord]:
    records: list[MultiHorizonObservationRecord] = []
    for idx in range(num_days):
        decision_day = calendar[idx]
        label = idx % 2 if alternate_classes else 1
        outcomes = tuple(
            HorizonOutcome(
                horizon_trading_days=h,
                scheduled_mature_date=calendar[idx + h + 1],
                matured_trading_days_elapsed=h,
                is_matured=True,
                outcome_date=calendar[idx + h + 1],
                realized_return_bp=120 if label == 1 else -80,
                label_class=label,
                outcome_source_hash=VALID_HASH,
            )
            for h in (5, 10, 20, 60)
        )
        records.append(
            MultiHorizonObservationRecord(
                decision_date=decision_day,
                observation_hash=VALID_HASH,
                outcomes=outcomes,
                formal_credit=False,
            )
        )
    return records


def test_evaluate_pfs08_multi_horizon_maturity_passes_with_dual_class_coverage() -> None:
    calendar = _generate_trading_calendar(date(2026, 12, 22), 100)
    records = _build_full_mature_records(calendar, num_days=20, alternate_classes=True)
    report = evaluate_pfs08_multi_horizon_maturity(
        records, as_of_date=calendar[95], official_trading_dates=calendar,
    )

    assert report["maturity_gate_pass"] is True
    assert report["status"] == "maturity_gate_ready_shadow_only"
    assert report["observed_day_count"] == 20
    assert report["formal_credit"] is False
    assert report["promotion_eligible"] is False
    assert report["blockers"] == ()
    for h in (5, 10, 20, 60):
        assert report["horizon_maturity"][h]["matured_count"] == 20
        assert report["horizon_maturity"][h]["dual_class_covered"] is True

    without_calendar = evaluate_pfs08_multi_horizon_maturity(records, as_of_date=calendar[95])
    assert without_calendar["maturity_gate_pass"] is False
    assert "verified_trading_calendar_or_audit_date_missing" in without_calendar["blockers"]

    from dataclasses import replace

    first = records[0]
    early = replace(first.outcomes[0], scheduled_mature_date=calendar[5], outcome_date=calendar[5])
    early_record = replace(first, outcomes=(early, *first.outcomes[1:]))
    with pytest.raises(Gate7Pfs08BridgeError, match="預定退出日"):
        evaluate_pfs08_multi_horizon_maturity(
            [early_record], as_of_date=calendar[95], official_trading_dates=calendar,
        )


def test_evaluate_pfs08_multi_horizon_maturity_blocks_single_class() -> None:
    calendar = _generate_trading_calendar(date(2026, 12, 22), 100)
    records = _build_full_mature_records(calendar, num_days=20, alternate_classes=False)
    report = evaluate_pfs08_multi_horizon_maturity(records, as_of_date=calendar[95])

    assert report["maturity_gate_pass"] is False
    assert report["status"] == "waiting_for_maturity"
    for h in (5, 10, 20, 60):
        assert f"dual_class_coverage_missing:h{h}" in report["blockers"]


def test_evaluate_pfs08_rejects_premature_maturity_duplicate_dates_and_formal_credit() -> None:
    calendar = _generate_trading_calendar(date(2026, 12, 22), 30)

    # 1. 未到 H 提前成熟必須 fail-closed
    premature_record = MultiHorizonObservationRecord(
        decision_date=calendar[0],
        observation_hash=VALID_HASH,
        outcomes=(
            HorizonOutcome(
                horizon_trading_days=20,
                scheduled_mature_date=calendar[20],
                matured_trading_days_elapsed=10,
                is_matured=True,
                outcome_date=calendar[10],
                realized_return_bp=50,
                label_class=1,
                outcome_source_hash=VALID_HASH,
            ),
        ),
    )
    with pytest.raises(Gate7Pfs08BridgeError):
        evaluate_pfs08_multi_horizon_maturity([premature_record])

    # 2. 重複決策日必須 fail-closed
    valid_one = MultiHorizonObservationRecord(
        decision_date=calendar[0],
        observation_hash=VALID_HASH,
        outcomes=(
            HorizonOutcome(
                horizon_trading_days=5,
                scheduled_mature_date=calendar[5],
                matured_trading_days_elapsed=5,
                is_matured=True,
                outcome_date=calendar[5],
                realized_return_bp=10,
                label_class=1,
                outcome_source_hash=VALID_HASH,
            ),
        ),
    )
    with pytest.raises(Gate7Pfs08BridgeError):
        evaluate_pfs08_multi_horizon_maturity([valid_one, valid_one])

    # 3. 禁止宣告 formal_credit=True 或 replayed=True
    with pytest.raises(Gate7Pfs08BridgeError):
        MultiHorizonObservationRecord(
            decision_date=calendar[0],
            observation_hash=VALID_HASH,
            outcomes=(),
            formal_credit=True,
        )
    with pytest.raises(Gate7Pfs08BridgeError):
        MultiHorizonObservationRecord(
            decision_date=calendar[0],
            observation_hash=VALID_HASH,
            outcomes=(),
            replayed=True,
        )


def test_build_v27_hgb_sklearn_compatibility_spec() -> None:
    spec_mismatch = build_v27_hgb_sklearn_compatibility_spec(runtime_sklearn_version="1.8.0")
    assert spec_mismatch["archived_sklearn_version"] == "1.6.1"
    assert spec_mismatch["runtime_sklearn_version"] == "1.8.0"
    assert spec_mismatch["version_exact_match"] is False
    assert spec_mismatch["inconsistent_version_warning_expected"] is True
    assert spec_mismatch["parity_contract"]["max_abs_diff"] == 0
    assert spec_mismatch["parity_contract"]["parity_rows"] == 512
    assert spec_mismatch["feature_contract"]["feature_count"] == 26
    assert list(spec_mismatch["feature_contract"]["feature_order"]) == V27_HGB_FEATURES
    assert spec_mismatch["simple_imputer_compatibility_rule"]["mutate_archived_joblib"] is False
    assert "scikit-learn==1.6.1" in spec_mismatch["isolated_environment_lock_spec"]["pinned_packages"]
    assert spec_mismatch["formal_credit"] is False

    spec_exact = build_v27_hgb_sklearn_compatibility_spec(runtime_sklearn_version="1.6.1")
    assert spec_exact["version_exact_match"] is True
    assert spec_exact["inconsistent_version_warning_expected"] is False
def test_future_shadow_day_does_not_count_and_missing_horizons_remain_pending() -> None:
    from dataclasses import replace

    calendar = _generate_trading_calendar(date(2026, 1, 5), 100)
    record = _build_full_mature_records(calendar, num_days=1, alternate_classes=True)[0]
    empty_record = replace(record, outcomes=())
    report = evaluate_pfs08_multi_horizon_maturity([empty_record], as_of_date=record.decision_date)
    assert all(stat["pending_count"] == 1 for stat in report["horizon_maturity"].values())
    with pytest.raises(Gate7Pfs08BridgeError, match="decision_date 超過"):
        evaluate_pfs08_multi_horizon_maturity(
            [empty_record], as_of_date=record.decision_date - timedelta(days=1)
        )
