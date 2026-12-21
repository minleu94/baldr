"""Gate 2 逐日收據鏈、Action Items 登錄與隔離演練單元測試。"""

from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path
import sqlite3

import pytest

from data_module.gate2_rehearsal_audit import (
    ActionItemRegistry,
    Gate2RehearsalAuditError,
    compute_file_sha256,
    compute_payload_sha256,
    rehearse_backup_restore_disable_first_rollback,
    verify_daily_receipt_chain,
)


def _make_verified_trading_receipt(day: str, instance_id: str) -> dict[str, object]:
    payload = {
        "receipt_date": day,
        "scheduler_instance_id": instance_id,
        "business_status": "passed",
    }
    return {
        "receipt_date": day,
        "day_type": "trading_day",
        "payload": payload,
        "receipt_sha256": compute_payload_sha256(payload),
        "scheduler_instance_id": instance_id,
        "trigger_source": "windows_task_scheduler",
        "action_exit_code": 0,
        "business_status": "passed",
        "production_scheduler_allowed": False,
    }


def _make_verified_weekend_receipt(day: str) -> dict[str, object]:
    payload = {"receipt_date": day, "note": "weekend_no_trading"}
    return {
        "receipt_date": day,
        "day_type": "weekend",
        "payload": payload,
        "receipt_sha256": compute_payload_sha256(payload),
        "weekend_skip_confirmed": True,
        "production_scheduler_allowed": False,
    }


def test_verify_daily_receipt_chain_passes_with_trading_and_weekend_split(tmp_path: Path) -> None:
    file_receipt = tmp_path / "2026-12-21.json"
    file_receipt.write_text('{"status":"ok"}', encoding="utf-8")
    receipts = [
        _make_verified_trading_receipt("2026-12-18", "task-20261218-01"),
        _make_verified_weekend_receipt("2026-12-19"),
        _make_verified_weekend_receipt("2026-12-20"),
        {
            "receipt_date": "2026-12-21",
            "file_path": str(file_receipt),
            "sha256": compute_file_sha256(file_receipt),
            "scheduler_instance_id": "task-20261221-01",
            "trigger_source": "windows_task_scheduler",
            "action_exit_code": 0,
            "business_status": "ok",
            "production_scheduler_allowed": False,
        },
    ]
    report = verify_daily_receipt_chain(receipts)
    assert report["chain_valid"] is True
    assert report["production_scheduler_allowed"] is False
    assert report["formal_credit"] is False
    assert report["trading_day_count"] == 2
    assert report["weekend_count"] == 2
    assert report["verified_count"] == 4
    assert report["unverified_count"] == 0
    assert report["blockers"] == ()


def test_verify_daily_receipt_chain_detects_tampered_hash_and_unverified_binding() -> None:
    bad_hash = _make_verified_trading_receipt("2026-12-18", "task-01")
    bad_hash["receipt_sha256"] = "sha256:" + ("0" * 64)

    missing_binding = _make_verified_trading_receipt("2026-12-21", "task-02")
    missing_binding["scheduler_instance_id"] = ""
    missing_binding["action_exit_code"] = 1

    report = verify_daily_receipt_chain([bad_hash, missing_binding])
    assert report["chain_valid"] is False
    assert report["production_scheduler_allowed"] is False
    assert report["verified_count"] == 0
    assert report["unverified_count"] == 2
    assert "payload_sha256_mismatch:2026-12-18" in report["blockers"]
    assert "missing_scheduler_instance_id" in report["items"][1]["unverified_reasons"]
    assert "nonzero_or_missing_action_exit_code" in report["items"][1]["unverified_reasons"]


def test_verify_daily_receipt_chain_blocks_production_scheduler_flag_and_duplicates() -> None:
    r1 = _make_verified_trading_receipt("2026-12-18", "task-01")
    r1["production_scheduler_allowed"] = True
    r2 = _make_verified_trading_receipt("2026-12-18", "task-02")

    report = verify_daily_receipt_chain([r1, r2])
    assert report["chain_valid"] is False
    assert report["production_scheduler_allowed"] is False
    assert "production_scheduler_flag_violation:2026-12-18" in report["blockers"]
    assert "duplicate_receipt_date:2026-12-18" in report["blockers"]


def test_action_item_registry_lifecycle_and_coverage_only_guard() -> None:
    empty_registry = ActionItemRegistry(review_id="weekly-20261221")
    summary_empty = empty_registry.evaluate_review_authenticity(claimed_mode="real_review")
    assert summary_empty["is_authentic_real_review"] is False
    assert summary_empty["classification"] == "coverage_only"
    assert "zero_action_items_cannot_claim_real_review" in summary_empty["blockers"]

    with pytest.raises(Gate2RehearsalAuditError):
        empty_registry.assert_authentic_real_review(claimed_mode="real_review")

    registry = ActionItemRegistry(review_id="weekly-20261221")
    item = registry.add_item(
        item_id="AI-001",
        title="補齊 12/22 盤前 witness 與 Paper health 原件",
        owner="QA",
        severity="high",
        due_date="2026-12-22",
    )
    assert item.status == "open"

    # 不可跳階直接 open -> resolved
    with pytest.raises(Gate2RehearsalAuditError):
        registry.transition(
            "AI-001",
            "resolved",
            actor="QA",
            resolution_evidence_ref="receipt-001",
        )

    # 正確遷移 open -> in_progress -> resolved
    ts1 = datetime(2026, 12, 21, 9, 0, tzinfo=timezone.utc)
    ts2 = datetime(2026, 12, 22, 9, 0, tzinfo=timezone.utc)
    registry.transition("AI-001", "in_progress", actor="QA", note="開始追查", transitioned_at=ts1)

    # 結案缺少 resolution_evidence_ref 必須拒絕
    with pytest.raises(Gate2RehearsalAuditError):
        registry.transition("AI-001", "resolved", actor="QA", transitioned_at=ts2)

    resolved_item = registry.transition(
        "AI-001",
        "resolved",
        actor="QA",
        note="已核對自然收據",
        resolution_evidence_ref="output/tasks/receipt-20261222.json",
        transitioned_at=ts2,
    )
    assert resolved_item.status == "resolved"
    assert len(resolved_item.history) == 2

    # 已結案不可回退
    with pytest.raises(Gate2RehearsalAuditError):
        registry.transition("AI-001", "in_progress", actor="QA", transitioned_at=ts2)

    # coverage_only 即使有項目也不得冒充真實覆盤
    with pytest.raises(Gate2RehearsalAuditError):
        registry.assert_authentic_real_review(claimed_mode="coverage_only")

    authentic = registry.assert_authentic_real_review(claimed_mode="real_review")
    assert authentic["is_authentic_real_review"] is True
    assert authentic["status_counts"] == {"open": 0, "in_progress": 0, "resolved": 1}


def test_rehearse_backup_restore_disable_first_rollback_isolated(tmp_path: Path) -> None:
    source_db = tmp_path / "source_sample.sqlite"
    conn = sqlite3.connect(str(source_db))
    try:
        conn.execute("CREATE TABLE positions (symbol TEXT PRIMARY KEY, shares INTEGER NOT NULL)")
        conn.execute("INSERT INTO positions (symbol, shares) VALUES ('2330', 100)")
        conn.execute("INSERT INTO positions (symbol, shares) VALUES ('2317', 200)")
        conn.commit()
    finally:
        conn.close()

    working_dir = tmp_path / "isolated_work"
    result = rehearse_backup_restore_disable_first_rollback(source_db, working_dir)

    assert result["passed"] is True
    assert result["production_scheduler_allowed"] is False
    assert result["formal_credit"] is False
    assert result["source_unchanged"] is True
    assert result["zero_residual"] is True
    assert result["backup_sha256"] == result["restored_sha256"]
    assert result["backup_content_hash"] == result["restored_content_hash"]
    assert [step["step"] for step in result["steps"]] == [
        "disable_first",
        "backup",
        "controlled_mutation",
        "restore",
        "rollback",
    ]
    assert not (working_dir / "_gate2_rehearsal_sandbox").exists()


def test_rehearse_rejects_production_fa_data_working_dir(tmp_path: Path) -> None:
    source_db = tmp_path / "source.sqlite"
    conn = sqlite3.connect(str(source_db))
    conn.execute("CREATE TABLE t (id INTEGER PRIMARY KEY)")
    conn.commit()
    conn.close()

    forbidden_dir = tmp_path / "FA_Data" / "work"
    with pytest.raises(Gate2RehearsalAuditError):
        rehearse_backup_restore_disable_first_rollback(source_db, forbidden_dir)
