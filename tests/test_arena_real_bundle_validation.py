"""純本機 real-bundle validate-only 契約測試；本檔本輪未執行。"""

from __future__ import annotations

import hashlib
import json
import copy
from datetime import date, datetime, time, timedelta

import pytest

from colab_distribution.validate_real_bundle import _load_validator_module, main


validator = _load_validator_module()


def _valid_bundle() -> dict:
    start = date(2026, 1, 2)
    session_dates = []
    next_day = start
    while len(session_dates) < 81:
        if next_day.weekday() < 5:
            session_dates.append(next_day)
        next_day += timedelta(days=1)
    decision_days = session_dates[:60]
    samples = []
    for offset, day in enumerate(decision_days):
        entry_day = session_dates[offset + 1]
        label_end = session_dates[offset + 21]
        maturity = datetime.combine(label_end, time(9, 5)).isoformat() + "+08:00"
        samples.append(
            {
                "sample_id": f"fixture-{offset + 1}",
                "symbol": "2330",
                "decision_date": day.isoformat(),
                "decision_at": f"{day.isoformat()}T17:00:00+08:00",
                "decision_time_status": "qualified",
                "universe_status": "qualified",
                "features": [
                    {
                        "feature_id": feature_id,
                        "quality_status": "observed",
                        "qualified_value_bp": 0,
                        "candidate_value_bp": 12345,
                        "available_at": f"{day.isoformat()}T16:36:00+08:00",
                    }
                    for feature_id in (
                        "momentum20_adjusted_close_bp",
                        "volatility20_adjusted_close_bp",
                        "volume_change20_shares_bp",
                    )
                ],
                "feature_source_receipts": {
                    "equity": {
                        "source_available_at": f"{day.isoformat()}T16:30:00+08:00",
                        "response_received_at_utc": f"{day.isoformat()}T08:35:00+00:00",
                    },
                    "benchmark": {
                        "source_available_at": f"{day.isoformat()}T16:30:00+08:00",
                        "response_received_at_utc": f"{day.isoformat()}T08:36:00+00:00",
                    },
                },
                "label": {
                    "quality_status": "observed",
                    "entry_date": entry_day.isoformat(),
                    "label_end_date": label_end.isoformat(),
                    "candidate_maturity_at": maturity,
                    "label_available_at": f"{label_end.isoformat()}T01:09:00+00:00",
                    "horizon_sessions": 20,
                    "price_basis": "corporate_action_adjusted_open_total_return",
                    "equity_source_id": "fixture-equity-source",
                    "formula_id": "arithmetic_excess_return_bp_v1",
                    "equity_entry_observation_at": f"{entry_day.isoformat()}T09:05:00+08:00",
                    "equity_entry_adjusted_open_value": 1000,
                    "equity_entry_receipt_at": f"{entry_day.isoformat()}T01:06:00+00:00",
                    "equity_exit_observation_at": f"{label_end.isoformat()}T09:05:00+08:00",
                    "equity_exit_adjusted_open_value": 1010,
                    "equity_exit_receipt_at": f"{label_end.isoformat()}T01:08:00+00:00",
                    "benchmark_id": "TAIEX_TOTAL_RETURN_OPEN",
                    "benchmark_type": "total_return_index",
                    "benchmark_source_id": "fixture-index-source",
                    "benchmark_return_basis": "total_return_index_open",
                    "benchmark_entry_observation_at": f"{entry_day.isoformat()}T09:05:00+08:00",
                    "benchmark_entry_value": 1000,
                    "benchmark_entry_receipt_at": f"{entry_day.isoformat()}T01:06:00+00:00",
                    "benchmark_exit_observation_at": f"{label_end.isoformat()}T09:05:00+08:00",
                    "benchmark_exit_value": 1005,
                    "benchmark_exit_receipt_at": f"{label_end.isoformat()}T01:07:00+00:00",
                    "stock_total_return_bp": 100,
                    "benchmark_total_return_bp": 50,
                    "forward_excess_return_bp": 50,
                    "candidate_forward_excess_return_bp": 67890,
                },
                "source_receipts": {
                    "equity": {"response_received_at_utc": f"{label_end.isoformat()}T01:08:00+00:00"},
                    "benchmark": {"response_received_at_utc": f"{label_end.isoformat()}T01:07:00+00:00"},
                },
            }
        )
    for original in tuple(samples):
        second_symbol_sample = copy.deepcopy(original)
        second_symbol_sample["sample_id"] = f"{original['sample_id']}-2454"
        second_symbol_sample["symbol"] = "2454"
        samples.append(second_symbol_sample)
    return {
        "schema_version": "baldr.real_candidate_bundle.v1",
        "is_synthetic": False,
        "research_only": True,
        "training_eligible": True,
        "pit_eligible": True,
        "label_eligible": True,
        "candidate_sample_count": len(samples),
        "qualified_sample_count": len(samples),
        "feature_ids": [
            "momentum20_adjusted_close_bp",
            "volatility20_adjusted_close_bp",
            "volume_change20_shares_bp",
        ],
        "universe": ["2330", "2454"],
        "universe_status": "qualified",
        "trading_session_dates": [item.isoformat() for item in session_dates],
        "trading_calendar_sha256": hashlib.sha256(
            json.dumps(
                [item.isoformat() for item in session_dates], separators=(",", ":")
            ).encode("utf-8")
        ).hexdigest(),
        "decision_time_policy": {
            "timezone": "Asia/Taipei",
            "market_close_at": "13:30:00+08:00",
            "daily_bar_available_at": "16:30:00+08:00",
            "cutoff_at": "17:00:00+08:00",
        },
        "target_contract": {
            "entry_offset_sessions": 1,
            "exit_offset_sessions": 21,
            "horizon_sessions": 20,
            "equity_return_basis": "corporate_action_adjusted_open_total_return",
            "equity_source_id": "fixture-equity-source",
            "equity_return_formula": "simple_return_bp_from_adjusted_open_values_round_half_up",
            "benchmark_id": "TAIEX_TOTAL_RETURN_OPEN",
            "benchmark_type": "total_return_index",
            "benchmark_source_id": "fixture-index-source",
            "benchmark_return_basis": "total_return_index_open",
            "benchmark_observation_time": "09:05:00+08:00",
            "benchmark_return_formula": "simple_return_bp_from_index_levels_round_half_up",
            "excess_return_formula": "round_half_up((stock_gross - benchmark_gross) * 10000)",
            "formula_id": "arithmetic_excess_return_bp_v1",
            "rounding_policy": "round_half_up_to_integer_bp",
            "canonical_formula_locked": True,
            "rounded_component_subtraction_mismatch_count": 0,
            "return_unit": "bp",
            "maturity_local_time": "09:05:00+08:00",
        },
        "samples": samples,
    }


def _zero_qualified_bundle() -> dict:
    bundle = _valid_bundle()
    bundle.update(
        {
            "training_eligible": False,
            "pit_eligible": False,
            "label_eligible": False,
            "qualified_sample_count": 0,
        }
    )
    for sample in bundle["samples"]:
        for feature in sample["features"]:
            feature.update(
                {
                    "quality_status": "degraded",
                    "qualified_value_bp": None,
                    "candidate_value_bp": 12345,
                    "available_at": None,
                    "reason": "fixture quality gate not met",
                }
            )
        sample["label"].update(
            {
                "quality_status": "degraded",
                "forward_excess_return_bp": None,
                "label_available_at": None,
                "reason": "fixture receipt not present",
            }
        )
        sample["source_receipts"] = {}
    return bundle


def _write_inputs(tmp_path, bundle: dict):
    bundle_path = tmp_path / "real_candidate_bundle.json"
    manifest_path = tmp_path / "companion_manifest.json"
    bundle_bytes = json.dumps(bundle, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    bundle_path.write_bytes(bundle_bytes)
    digest = hashlib.sha256(bundle_bytes).hexdigest()
    universe_source_hash = hashlib.sha256(b"fixture qualified universe source").hexdigest()
    universe_list_hash = hashlib.sha256(
        json.dumps(sorted(bundle["universe"]), separators=(",", ":")).encode("utf-8")
    ).hexdigest()
    manifest = {
        "artifact_sha256": {bundle_path.name: digest},
        "candidate_sample_count": bundle["candidate_sample_count"],
        "qualified_sample_count": bundle["qualified_sample_count"],
        "training_eligible": bundle["training_eligible"],
        "decision_time_policy": bundle["decision_time_policy"],
        "trading_calendar_sha256": bundle["trading_calendar_sha256"],
        "trading_calendar_source_id": "fixture-trading-calendar-source",
        "universe_evidence": {
            "status": "qualified",
            "source_id": "fixture-list-source",
            "as_of": "2026-01-01",
            "source_filename": "qualified_universe_fixture.json",
            "source_sha256": universe_source_hash,
            "qualified_symbols_sha256": universe_list_hash,
            "qualified_symbol_count": len(bundle["universe"]),
        },
    }
    manifest["artifact_sha256"]["qualified_universe_fixture.json"] = universe_source_hash
    manifest_path.write_text(json.dumps(manifest), encoding="utf-8")
    return bundle_path, manifest_path


def test_valid_input_is_only_validate_only_and_never_promotes_candidate_values(tmp_path):
    bundle_path, manifest_path = _write_inputs(tmp_path, _valid_bundle())

    report = validator.validate_real_bundle(bundle_path, manifest_path)

    assert report["validation_status"] == "VALIDATE_ONLY_PASS"
    assert report["training_authorized"] is False
    assert report["candidate_fields_never_promoted"] is True
    assert report["sample_counts"]["validated_qualified"] == 120
    assert report["decision_time_checks"]["distinct_decision_dates"] == 60
    assert report["decision_time_checks"]["minimum_date_gate_passed"] is True
    assert report["decision_time_checks"]["official_trading_calendar_membership_verified"] is False
    assert report["trading_calendar_checks"]["bundle_and_manifest_hashes_match_sequence"] is True
    assert report["walk_forward_capacity_estimate"]["estimated_folds"] == 1
    assert report["label_maturity_checks"]["contract_maturity_present"] == 120
    assert report["label_maturity_checks"]["declared_actual_receipt_present"] == 120
    assert report["label_maturity_checks"]["actual_receipt_evidence_valid"] == 120
    assert report["label_maturity_checks"]["benchmark_0905_open_pairs_valid"] == 120
    assert report["label_contract_checks"]["source_methodology_or_authority_verified"] is False
    encoded = json.dumps(report)
    assert "candidate_value_bp" not in encoded
    assert "candidate_forward_excess_return_bp" not in encoded
    assert "12345" not in encoded
    assert "67890" not in encoded


def test_zero_qualified_bundle_reports_blockers_and_does_not_invent_receipt(tmp_path):
    bundle_path, manifest_path = _write_inputs(tmp_path, _zero_qualified_bundle())

    report = validator.validate_real_bundle(bundle_path, manifest_path)

    assert report["validation_status"] == "REJECTED_NOT_FOR_TRAINING"
    assert report["sample_counts"]["declared_qualified"] == 0
    assert report["sample_counts"]["validated_qualified"] == 0
    assert report["blocker_counts"]["bundle_training_eligible_flag_false"] == 1
    assert report["blocker_counts"]["feature_quality_degraded"] == 360
    assert report["blocker_counts"]["label_quality_degraded"] == 120
    assert report["label_maturity_checks"]["contract_maturity_present"] == 120
    assert report["label_maturity_checks"]["declared_actual_receipt_present"] == 0
    assert report["label_maturity_checks"]["actual_receipt_evidence_valid"] == 0
    assert report["label_maturity_checks"]["receipt_is_never_derived_from_contract_time"] is True


def test_candidate_only_formal_fields_fail_closed(tmp_path):
    bundle = _valid_bundle()
    feature = bundle["samples"][0]["features"][0]
    feature["qualified_value_bp"] = None
    bundle["samples"][0]["label"]["forward_excess_return_bp"] = None
    bundle_path, manifest_path = _write_inputs(tmp_path, bundle)

    report = validator.validate_real_bundle(bundle_path, manifest_path)

    assert report["validation_status"] == "REJECTED_NOT_FOR_TRAINING"
    assert report["sample_counts"]["structurally_qualified"] == 119
    assert report["blocker_counts"]["candidate_feature_value_not_qualified"] == 1
    assert report["blocker_counts"]["candidate_label_value_not_qualified"] == 1


def test_bundle_level_blocker_forces_validated_qualified_count_to_zero(tmp_path):
    bundle_path, manifest_path = _write_inputs(tmp_path, _valid_bundle())
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    manifest["candidate_sample_count"] += 1
    manifest_path.write_text(json.dumps(manifest), encoding="utf-8")

    report = validator.validate_real_bundle(bundle_path, manifest_path)

    assert report["sample_counts"]["structurally_qualified"] == 120
    assert report["sample_counts"]["validated_qualified"] == 0
    assert report["blocker_counts"]["manifest_candidate_sample_count_mismatch"] == 1


def test_feature_available_at_cannot_precede_source_receipt(tmp_path):
    bundle = _valid_bundle()
    bundle["samples"][0]["features"][0]["available_at"] = (
        f"{bundle['samples'][0]['decision_date']}T16:30:00+08:00"
    )
    bundle_path, manifest_path = _write_inputs(tmp_path, bundle)

    report = validator.validate_real_bundle(bundle_path, manifest_path)

    assert report["validation_status"] == "REJECTED_NOT_FOR_TRAINING"
    assert report["blocker_counts"]["feature_available_before_equity_source_receipt"] == 1
    assert report["blocker_counts"]["feature_available_before_benchmark_source_receipt"] == 1


def test_selected_relative_formula_is_calculated_from_open_values(tmp_path):
    bundle = _valid_bundle()
    contract = bundle["target_contract"]
    contract["formula_id"] = "relative_excess_return_bp_v1"
    contract["rounded_component_subtraction_mismatch_count"] = 614
    contract["excess_return_formula"] = (
        "round_half_up(((stock_gross / benchmark_gross) - 1) * 10000)"
    )
    for sample in bundle["samples"]:
        label = sample["label"]
        label["formula_id"] = contract["formula_id"]
        label["equity_exit_adjusted_open_value"] = 1100
        label["stock_total_return_bp"] = 1000
        label["benchmark_exit_value"] = 1500
        label["benchmark_total_return_bp"] = 5000
        label["forward_excess_return_bp"] = -2667
    bundle_path, manifest_path = _write_inputs(tmp_path, bundle)

    report = validator.validate_real_bundle(bundle_path, manifest_path)

    assert report["validation_status"] == "VALIDATE_ONLY_PASS"
    assert report["label_contract_checks"]["selected_formula_id"] == "relative_excess_return_bp_v1"
    assert report["label_contract_checks"]["rounded_component_subtraction_mismatch_count"] == 614


def test_selected_formula_mismatch_and_component_return_mismatch_are_blockers(tmp_path):
    bundle = _valid_bundle()
    label = bundle["samples"][0]["label"]
    label["stock_total_return_bp"] = 99
    label["forward_excess_return_bp"] = 49
    bundle_path, manifest_path = _write_inputs(tmp_path, bundle)

    report = validator.validate_real_bundle(bundle_path, manifest_path)

    assert report["blocker_counts"]["stock_total_return_bp_mismatch_to_adjusted_open_values"] == 1
    assert report["blocker_counts"]["label_forward_excess_return_bp_mismatch_to_selected_formula"] == 1


def test_formula_id_must_be_supported_locked_and_reconciled(tmp_path):
    bundle = _valid_bundle()
    contract = bundle["target_contract"]
    contract["formula_id"] = "owner_unselected_candidate"
    contract["canonical_formula_locked"] = False
    contract["rounded_component_subtraction_mismatch_count"] = 614
    for sample in bundle["samples"]:
        sample["label"]["formula_id"] = contract["formula_id"]
    bundle_path, manifest_path = _write_inputs(tmp_path, bundle)

    report = validator.validate_real_bundle(bundle_path, manifest_path)

    assert report["validation_status"] == "REJECTED_NOT_FOR_TRAINING"
    assert report["blocker_counts"]["label_contract_formula_id_missing_or_unsupported"] == 1
    assert report["blocker_counts"]["label_contract_canonical_formula_not_locked"] == 1


def test_formula_text_must_match_locked_formula_id(tmp_path):
    bundle = _valid_bundle()
    bundle["target_contract"]["excess_return_formula"] = (
        "round_half_up(((stock_gross / benchmark_gross) - 1) * 10000)"
    )
    bundle_path, manifest_path = _write_inputs(tmp_path, bundle)

    report = validator.validate_real_bundle(bundle_path, manifest_path)

    assert report["validation_status"] == "REJECTED_NOT_FOR_TRAINING"
    assert report["blocker_counts"]["label_contract_excess_formula_text_mismatch"] == 1


def test_horizon_sessions_must_be_an_integer(tmp_path):
    bundle = _valid_bundle()
    bundle["samples"][0]["label"]["horizon_sessions"] = 20.0
    bundle_path, manifest_path = _write_inputs(tmp_path, bundle)

    report = validator.validate_real_bundle(bundle_path, manifest_path)

    assert report["validation_status"] == "REJECTED_NOT_FOR_TRAINING"
    assert report["blocker_counts"]["label_horizon_not_20_sessions"] == 1


def test_session_sequence_enforces_t_plus_1_entry_date(tmp_path):
    bundle = _valid_bundle()
    entry_day = date.fromisoformat(bundle["trading_session_dates"][2])
    label = bundle["samples"][0]["label"]
    label["entry_date"] = entry_day.isoformat()
    label["equity_entry_observation_at"] = f"{entry_day.isoformat()}T09:05:00+08:00"
    label["equity_entry_receipt_at"] = f"{entry_day.isoformat()}T01:06:00+00:00"
    label["benchmark_entry_observation_at"] = f"{entry_day.isoformat()}T09:05:00+08:00"
    label["benchmark_entry_receipt_at"] = f"{entry_day.isoformat()}T01:06:00+00:00"
    bundle_path, manifest_path = _write_inputs(tmp_path, bundle)

    report = validator.validate_real_bundle(bundle_path, manifest_path)

    assert report["blocker_counts"]["label_entry_not_t_plus_1_session"] == 1


def test_session_sequence_enforces_t_plus_21_exit_date(tmp_path):
    bundle = _valid_bundle()
    exit_day = date.fromisoformat(bundle["trading_session_dates"][22])
    label = bundle["samples"][0]["label"]
    label["label_end_date"] = exit_day.isoformat()
    label["candidate_maturity_at"] = f"{exit_day.isoformat()}T09:05:00+08:00"
    label["label_available_at"] = f"{exit_day.isoformat()}T01:12:00+00:00"
    label["equity_exit_observation_at"] = f"{exit_day.isoformat()}T09:05:00+08:00"
    label["equity_exit_receipt_at"] = f"{exit_day.isoformat()}T01:11:00+00:00"
    label["benchmark_exit_observation_at"] = f"{exit_day.isoformat()}T09:05:00+08:00"
    label["benchmark_exit_receipt_at"] = f"{exit_day.isoformat()}T01:10:00+00:00"
    bundle["samples"][0]["source_receipts"]["equity"]["response_received_at_utc"] = (
        f"{exit_day.isoformat()}T01:11:00+00:00"
    )
    bundle["samples"][0]["source_receipts"]["benchmark"]["response_received_at_utc"] = (
        f"{exit_day.isoformat()}T01:10:00+00:00"
    )
    bundle_path, manifest_path = _write_inputs(tmp_path, bundle)

    report = validator.validate_real_bundle(bundle_path, manifest_path)

    assert report["blocker_counts"]["label_exit_not_t_plus_21_session"] == 1


def test_minimum_60_distinct_decision_dates_gate_rejects_59(tmp_path):
    bundle = _valid_bundle()
    last_day = max(sample["decision_date"] for sample in bundle["samples"])
    bundle["samples"] = [
        sample for sample in bundle["samples"] if sample["decision_date"] != last_day
    ]
    bundle["candidate_sample_count"] = len(bundle["samples"])
    bundle["qualified_sample_count"] = len(bundle["samples"])
    bundle_path, manifest_path = _write_inputs(tmp_path, bundle)

    report = validator.validate_real_bundle(bundle_path, manifest_path)

    assert report["sample_counts"]["structurally_qualified"] == 118
    assert report["decision_time_checks"]["distinct_decision_dates"] == 59
    assert report["decision_time_checks"]["minimum_date_gate_passed"] is False
    assert report["blocker_counts"]["minimum_60_distinct_decision_dates_not_met"] == 1


def test_fubon_1500_decision_cutoff_is_rejected(tmp_path):
    bundle = _valid_bundle()
    for sample in bundle["samples"]:
        sample["decision_at"] = f"{sample['decision_date']}T15:00:00+08:00"
    bundle_path, manifest_path = _write_inputs(tmp_path, bundle)

    report = validator.validate_real_bundle(bundle_path, manifest_path)

    assert report["validation_status"] == "REJECTED_NOT_FOR_TRAINING"
    assert report["blocker_counts"]["decision_at_not_declared_1700_cutoff"] == 120


def test_bundle_hash_mismatch_is_rejected(tmp_path):
    bundle_path, manifest_path = _write_inputs(tmp_path, _valid_bundle())
    bundle_path.write_bytes(bundle_path.read_bytes() + b"\n")

    with pytest.raises(validator.BundleInputError, match="SHA-256"):
        validator.validate_real_bundle(bundle_path, manifest_path)


def test_cli_creates_a_separate_report_and_refuses_to_overwrite_it(tmp_path):
    bundle_path, manifest_path = _write_inputs(tmp_path, _zero_qualified_bundle())
    report_path = tmp_path / "validation_report.json"

    first_exit = main(
        ["--bundle", str(bundle_path), "--manifest", str(manifest_path), "--report", str(report_path)]
    )
    first_contents = report_path.read_text(encoding="utf-8")
    second_exit = main(
        ["--bundle", str(bundle_path), "--manifest", str(manifest_path), "--report", str(report_path)]
    )

    assert first_exit == 2
    assert second_exit == 1
    assert json.loads(first_contents)["validation_status"] == "REJECTED_NOT_FOR_TRAINING"
    assert report_path.read_text(encoding="utf-8") == first_contents
