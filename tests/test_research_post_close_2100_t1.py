from __future__ import annotations

from datetime import date
import hashlib
import json
from pathlib import Path
from types import SimpleNamespace
from zoneinfo import ZoneInfo

import pytest

from data_module.research_post_close_2100_t1 import (
    BANK_WARNINGS,
    SOURCE_POLICY,
    cutoff_at,
    policy_fields,
    validate_approved_revision_scope,
    validate_terminal_binding,
)


TAIPEI = ZoneInfo("Asia/Taipei")
DECISION_DATE = date(2026, 11, 13)
CUTOFF = "2026-11-13T21:00:00+08:00"


def _approved_states() -> list[dict[str, str]]:
    return [
        {
            "namespace": "market_revision",
            "state": "applied",
            "source_start_date": "2014-01-02",
            "source_end_date": "2026-09-23",
        },
        {
            "namespace": "daily_price_repair_receipt",
            "state": "applied",
            "source_start_date": "2026-05-20",
            "source_end_date": "2026-05-20",
        },
    ]


def test_policy_fields_pin_taipei_cutoff_and_disable_formal_eligibility():
    assert policy_fields(None) == {}
    assert cutoff_at(DECISION_DATE).isoformat() == CUTOFF
    assert policy_fields(SOURCE_POLICY, decision_date=DECISION_DATE) == {
        "source_policy": SOURCE_POLICY,
        "formal_pit": False,
        "promotion_eligible": False,
        "decision_cutoff_at": CUTOFF,
    }


def test_revision_scope_accepts_only_owner_approved_custody_receipts():
    summary = {
        "current_restated_research": True,
        "formal_historical_PIT": False,
        "source_revision_evidence_sha256": "sha256:" + "a" * 64,
        "validated_revision_states": _approved_states(),
    }
    approved = validate_approved_revision_scope(summary)
    assert {row["namespace"] for row in approved} == {
        "market_revision", "daily_price_repair_receipt",
    }

    summary["validated_revision_states"] = [
        *summary["validated_revision_states"],
        {
            "namespace": "historical_session_revision",
            "state": "applied",
            "source_start_date": "2026-04-01",
            "source_end_date": "2026-04-02",
        },
    ]
    with pytest.raises(ValueError, match="outside the approved research scope"):
        validate_approved_revision_scope(summary)


def test_g6_terminal_binding_requires_same_run_custody_and_t1_policy():
    terminal = {
        "schema_version": "current-stock-research-cycle-terminal.v1",
        "status": "completed",
        "source_policy": SOURCE_POLICY,
        "formal_pit": False,
        "promotion_eligible": False,
        "raw_run_id": "raw-example",
        "cycle_id": "raw-example",
        "source_date": DECISION_DATE.isoformat(),
        "decision_cutoff_at": CUTOFF,
        "started_at": "2026-11-13T13:05:00+00:00",
        "same_run_pins": {
            "source_revision_evidence_sha256": "sha256:" + "a" * 64,
            "revision_dependency_bundle_sha256": "sha256:" + "b" * 64,
            "revision_namespace_bundle_sha256": "sha256:" + "c" * 64,
            "historical_decision_time_available_verified": False,
            "approved_revision_states": _approved_states(),
        },
    }
    pins = validate_terminal_binding(
        terminal,
        raw_run_id="raw-example",
        source_date=DECISION_DATE.isoformat(),
        decision_date=DECISION_DATE,
    )
    assert pins["historical_decision_time_available_verified"] is False
    terminal["same_run_pins"]["source_revision_evidence_sha256"] = "sha256:" + "z" * 64
    with pytest.raises(ValueError, match="custody pin is missing"):
        validate_terminal_binding(
            terminal,
            raw_run_id="raw-example",
            source_date=DECISION_DATE.isoformat(),
            decision_date=DECISION_DATE,
        )


def test_g6_terminal_pin_forwards_exact_policy_to_g9_child():
    from scripts.scheduled.current_observed_raw_cycle_dependency import (
        CurrentObservedRawCyclePin,
    )

    pin = CurrentObservedRawCyclePin(
        raw_run_id="raw-example",
        source_date=DECISION_DATE.isoformat(),
        terminal_path="C:/research/current_stock_cycles/terminal_receipt.json",
        terminal_sha256="sha256:" + "a" * 64,
        status_path="F:/data/output/scheduled/ml_raw_pit_refresh/latest_status.json",
        status_sha256="sha256:" + "b" * 64,
        raw_status="completed",
        cycle_status="completed",
        wait_started_at=CUTOFF,
        wait_completed_at="2026-11-13T21:05:00+08:00",
        wait_deadline_at="2026-11-13T23:00:00+08:00",
        wait_seconds=5.0,
        source_policy=SOURCE_POLICY,
        decision_date=DECISION_DATE.isoformat(),
        decision_cutoff_at=CUTOFF,
    )
    arguments = pin.learning_arguments(source_output_root=Path("F:/data/output"))
    assert arguments[-2:] == ["--current-observed-source-policy", SOURCE_POLICY]
    step = pin.as_step()
    assert step["source_policy"] == SOURCE_POLICY
    assert step["formal_pit"] is False and step["promotion_eligible"] is False
    assert step["decision_cutoff_at"] == CUTOFF


def test_g9_stdout_accepts_only_t1_research_and_explicitly_unrun_formal_lane():
    from scripts.scheduled.run_daily_recommendation_learning_pipeline import (
        _post_close_learning_payload_from_stdout,
    )

    lane = {
        "status": "planned",
        "source_policy": SOURCE_POLICY,
        "formal_pit": False,
        "promotion_eligible": False,
        "gross_return_no_cost": True,
        "warnings": list(BANK_WARNINGS),
    }
    payload = {
        "status": "passed_with_warnings",
        "source_policy": SOURCE_POLICY,
        "formal_pit": False,
        "promotion_eligible": False,
        "formal_run_status": "not_run_by_policy",
        "formal_training_performed": False,
        "gross_return_no_cost": True,
        "after_close_research_entry": lane,
    }
    stdout = b"G9 result: " + json.dumps(payload).encode("utf-8") + b"\n"
    assert _post_close_learning_payload_from_stdout(stdout) == payload

    payload["formal_run_status"] = "failed_dependency"
    with pytest.raises(ValueError, match=r"isolated T\+1 contract"):
        _post_close_learning_payload_from_stdout(json.dumps(payload).encode("utf-8"))


def test_bank_verifies_immutable_g9_receipt_against_exact_g6_pin(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
):
    import app_module.recommendation.queries as queries
    from scripts.scheduled import run_banktaiwan_recommendation_learning_daily as bank

    lane_root = tmp_path / "bank-lane" / "recommendation_learning"
    receipt_root = lane_root / SOURCE_POLICY / "runs"
    receipt_root.mkdir(parents=True)
    receipt_path = receipt_root / "2026-11-13-g9-research.json"
    g6_terminal_path = str((tmp_path / "g6" / "terminal_receipt.json").resolve())
    g6_terminal_sha = "sha256:" + "d" * 64
    lane = {
        "status": "planned",
        "source_policy": SOURCE_POLICY,
        "formal_pit": False,
        "promotion_eligible": False,
        "gross_return_no_cost": True,
        "warnings": list(BANK_WARNINGS),
        "entry_basis": "next_official_session_open",
        "planned_entry_date": "2026-11-16",
        "planned_entry_open_at": "2026-11-16T09:00:00+08:00",
    }
    scenario_hash = "sha256:" + "e" * 64
    receipt_body = {
        "schema_version": "g9-research-post-close-2100-t1-receipt.v1",
        "run_id": "g9-research-1",
        "receipt_path": str(receipt_path.resolve()),
        "decision_date": DECISION_DATE.isoformat(),
        "decision_cutoff_at": CUTOFF,
        "cost_scenario_hash": scenario_hash,
        "source_policy": SOURCE_POLICY,
        "formal_pit": False,
        "promotion_eligible": False,
        "gross_return_no_cost": True,
        "warnings": list(BANK_WARNINGS),
        "after_close_research_entry": lane,
        "g6_raw_run_id": "raw-example",
        "g6_source_date": DECISION_DATE.isoformat(),
        "g6_cycle_terminal_path": g6_terminal_path,
        "g6_cycle_terminal_sha256": g6_terminal_sha,
    }
    receipt_body["content_sha256"] = bank._hash_payload(receipt_body)
    raw = (json.dumps(receipt_body, ensure_ascii=False, sort_keys=True, indent=2) + "\n").encode()
    receipt_path.write_bytes(raw)
    receipt_sha = "sha256:" + hashlib.sha256(raw).hexdigest()

    def read_regular(path: Path, root: Path, *, max_bytes: int | None = None) -> bytes:
        resolved_root = root.resolve(strict=True)
        resolved_path = path.resolve(strict=True)
        resolved_path.relative_to(resolved_root)
        if path.is_symlink() or not resolved_path.is_file():
            raise OSError("unsafe test receipt")
        content = resolved_path.read_bytes()
        if max_bytes is not None and len(content) > max_bytes:
            raise OSError("test receipt exceeds limit")
        return content

    monkeypatch.setattr(queries, "_read_regular_file_no_follow", read_regular)
    child = {
        "schema_version": bank._CHILD_CLI_SCHEMA_VERSION,
        "decision_date": DECISION_DATE.isoformat(),
        "formal_order_allowed": False,
        "shadow_only": True,
        "cost_scenario_hash": scenario_hash,
        "source_policy": SOURCE_POLICY,
        "formal_pit": False,
        "promotion_eligible": False,
        "formal_run_status": "not_run_by_policy",
        "formal_training_performed": False,
        "gross_return_no_cost": True,
        "warnings": list(BANK_WARNINGS),
        "run": {
            "run_id": "g9-research-1",
            "status": "not_run_by_policy",
            "receipt_path": str(receipt_path.resolve()),
        },
        "after_close_research_entry": lane,
        "research_receipt_path": str(receipt_path.resolve()),
        "research_receipt_sha256": receipt_sha,
    }
    expected_pin = {
        "raw_run_id": "raw-example",
        "source_date": DECISION_DATE.isoformat(),
        "terminal_path": g6_terminal_path,
        "terminal_sha256": g6_terminal_sha,
        "decision_cutoff_at": CUTOFF,
    }
    result = bank._verify_child_terminal_readback(
        child,
        paths=SimpleNamespace(lane_learning_root=lane_root),
        decision_date=DECISION_DATE,
        scenario=SimpleNamespace(scenario_hash=scenario_hash),
        expected_g6_pin=expected_pin,
    )
    assert result["status"] == "verified"
    assert bank._child_classification({
        "returncode": 0,
        "terminal_readback": result,
        "child_payload": child,
    }) == (
        "completed_with_advisories",
        "research_post_close_2100_t1_planned",
        False,
    )

    mismatch = bank._verify_child_terminal_readback(
        child,
        paths=SimpleNamespace(lane_learning_root=lane_root),
        decision_date=DECISION_DATE,
        scenario=SimpleNamespace(scenario_hash=scenario_hash),
        expected_g6_pin={**expected_pin, "terminal_sha256": "sha256:" + "f" * 64},
    )
    assert mismatch == {"status": "failed", "reason": "research_post_close_g6_pin_mismatch"}
