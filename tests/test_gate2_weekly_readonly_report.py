from __future__ import annotations

import hashlib
import json
from functools import partial
from pathlib import Path

import pytest

from app_module.gate2_weekly_readonly_report import build_weekly_review, publish_weekly_review


def _collection() -> dict[str, object]:
    return {
        "collection_id": "ewc_test",
        "period_start": "2026-11-30",
        "period_end": "2026-12-02",
        "status": "pending_human_review",
        "payload_json": {
            "source_coverage": {
                "status": "degraded",
                "trading_day_count": 3,
                "observed_row_count": 17,
                "incomplete_row_count": 2,
                "expected_universe_count": None,
            }
        },
    }


def _daily(root: Path, day: str, *, status: str, exit_code: int, safe: bool = True) -> Path:
    root.mkdir(parents=True, exist_ok=True)
    run_id = f"evidence-{day.replace('-', '')}T051503123456-{'a' * 32}"
    payload = {
        "schema_version": "baldr-evidence-pipeline-terminal-receipt.v1",
        "task": "baldr-evidence-pipeline-dry-run-daily",
        "run_id": run_id,
        "decision_date": day,
        "started_at": f"{day}T21:15:00+08:00",
        "completed_at": f"{day}T21:16:00+08:00",
        "status": status,
        "exit_code": exit_code,
        "dry_run": True,
        "writes_evidence_db": not safe,
        "production_scheduler_allowed": False,
        "paper_health_refresh_status": "passed",
        "paper_health_source_status": "degraded",
        "position_health_transition_status": "blocked",
        "pipeline_blocking_gaps": ["risk_prompt_not_ready"],
        "paper_health_source_receipt": {"warnings": ["position_health_source_no_verified_position_id"]},
        "position_health_transition_evaluation": {"blockers": ["frozen_rule_policy_source_status_invalid"]},
    }
    path = root / f"{run_id}.json"
    path.write_text(json.dumps(payload), encoding="utf-8")
    return path


def test_nested_blockers_visible_without_pipeline_gaps(tmp_path: Path) -> None:
    path = _daily(tmp_path, "2026-11-30", status="failed", exit_code=2)
    payload = json.loads(path.read_text(encoding="utf-8"))
    payload["pipeline_blocking_gaps"] = []
    payload["paper_health_source_receipt"] = {"blockers": ["quick_status_not_passed"]}
    path.write_text(json.dumps(payload), encoding="utf-8")
    report = build_weekly_review(collection_record=_collection(), evidence_receipt_root=tmp_path)
    assert report["days"][0]["receipts"][0]["gaps"] == [
        "Paper source blockers: quick_status_not_passed",
        "Health transition blockers: frozen_rule_policy_source_status_invalid",
    ]


def test_weekly_report_preserves_failure_degradation_missing_and_source_bytes(tmp_path: Path) -> None:
    source = tmp_path / "source"
    receipts = source / "scheduled" / "evidence_pipeline_dry_run" / "receipts"
    failed = _daily(receipts, "2026-11-30", status="failed", exit_code=2)
    degraded = _daily(receipts, "2026-12-01", status="degraded", exit_code=0)
    before = {path: path.read_bytes() for path in (failed, degraded)}

    result = publish_weekly_review(
        collection_record=_collection(),
        source_output_root=source,
        report_output_root=tmp_path / "reports",
        run_id="weekly_" + "b" * 32,
    )

    report = Path(result["path"]).read_text(encoding="utf-8")
    assert "failed／2" in report
    assert "degraded／0" in report
    assert "risk_prompt_not_ready" in report
    assert "position_health_source_no_verified_position_id" in report
    assert "frozen_rule_policy_source_status_invalid" in report
    assert "2026-12-02 | 未確認" in report
    assert "預期母體：`未知`" in report
    assert "不授予正式 Evidence 或 Gate credit" in report
    assert result["daily_receipt_count"] == 2
    assert result["formal_evidence_credit_allowed"] is False
    assert result["production_scheduler_allowed"] is False
    assert result["sha256"] == hashlib.sha256(Path(result["path"]).read_bytes()).hexdigest()
    assert {path: path.read_bytes() for path in (failed, degraded)} == before


def test_weekly_report_does_not_treat_unsafe_or_mismatched_receipts_as_success(tmp_path: Path) -> None:
    receipts = tmp_path / "receipts"
    unsafe = _daily(receipts, "2026-11-30", status="passed", exit_code=0, safe=False)
    invalid = _daily(receipts, "2026-12-01", status="passed", exit_code=0)
    payload = json.loads(invalid.read_text(encoding="utf-8"))
    payload["decision_date"] = "2026-11-30"
    invalid.write_text(json.dumps(payload), encoding="utf-8")

    result = build_weekly_review(collection_record=_collection(), evidence_receipt_root=receipts)

    assert result["days"][0]["receipts"][0]["safety_verified"] is False
    assert result["days"][1]["receipts"] == []
    assert "daily_receipt_identity_mismatch" in result["days"][1]["errors"][0]
    assert unsafe.exists()


def test_weekly_report_rejects_ambiguous_duplicate_receipt_keys(tmp_path: Path) -> None:
    receipts = tmp_path / "receipts"
    path = _daily(receipts, "2026-11-30", status="passed", exit_code=0)
    raw = path.read_text(encoding="utf-8")
    path.write_text(raw[:-1] + ', "exit_code": 2}', encoding="utf-8")

    result = build_weekly_review(collection_record=_collection(), evidence_receipt_root=receipts)

    assert result["days"][0]["receipts"] == []
    assert "daily_receipt_duplicate_json_key" in result["days"][0]["errors"][0]


def test_weekly_report_refuses_source_overlap_and_existing_output(tmp_path: Path) -> None:
    source = tmp_path / "source"
    source.mkdir()
    run_id = "weekly_" + "c" * 32
    with pytest.raises(ValueError, match="output_overlaps_source"):
        publish_weekly_review(
            collection_record=_collection(), source_output_root=source,
            report_output_root=source / "reports", run_id=run_id,
        )
    publish = partial(
        publish_weekly_review, collection_record=_collection(), source_output_root=source,
        report_output_root=tmp_path / "reports", run_id=run_id,
    )
    first = publish()
    before = Path(first["path"]).read_bytes()
    with pytest.raises(FileExistsError):
        publish()
    assert Path(first["path"]).read_bytes() == before
