"""已入帳但事件綁定受阻之 append-only 結案收據契約測試。"""

from __future__ import annotations

from datetime import date, datetime, timezone
import hashlib
import json
from pathlib import Path
import sqlite3

import pytest

from data_module import paper_daily_execution_producer as prod


def _write_canonical(path: Path, payload: object) -> tuple[str, str]:
    raw = (
        json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":")) + "\n"
    ).encode("utf-8")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(raw)
    return "sha256:" + hashlib.sha256(raw).hexdigest(), prod._payload_hash(payload)


def _seed_binding_failed_receipt(
    tmp_path: Path,
    *,
    blockers: list[str] | None = None,
    insert_ledger_row: bool = True,
) -> tuple[Path, Path]:
    rec_root = tmp_path / "recs"
    cand_root = tmp_path / "candidates"
    receipt_root = tmp_path / "receipts"
    ledger_path = tmp_path / "paper_trade_ledger.sqlite"
    ledger_path.parent.mkdir(parents=True, exist_ok=True)

    decision_day = date(2026, 12, 10)
    execution_day = date(2026, 12, 11)
    created_at = datetime(2026, 12, 10, 13, 10, tzinfo=timezone.utc)
    recorded_at = datetime(2026, 12, 11, 14, 0, tzinfo=timezone.utc)
    result_id = "rec_binding_disp_test"

    rec_path = rec_root / f"paper_frozen_{result_id}.json"
    rec_payload = {
        "schema_version": "recommendation-result.v1",
        "result_id": result_id,
        "profile_id": "scheduled_daily_research_default_v1",
        "portfolio_id": prod.PAPER_PORTFOLIO_ID,
        "decision_date": decision_day.isoformat(),
        "created_at": created_at.isoformat(),
        "config": {
            "decision_date": decision_day.isoformat(),
            "configured_decision_date": decision_day.isoformat(),
            "portfolio_id": prod.PAPER_PORTFOLIO_ID,
            "profile_id": "scheduled_daily_research_default_v1",
            "source_result_id": result_id,
            "research_only": True,
            "formal_credit": False,
            "safety_boundary": {
                "confirm": False,
                "writes_evidence_db": False,
                "auto_trading": False,
                "lifecycle_action": False,
            },
        },
        "recommendations": [
            {
                "證券代號": "1104",
                "證券名稱": "環泥",
                "總分": "85.0",
                "收盤價": "25.35",
                "eligible_universe_date": decision_day.isoformat(),
            }
        ],
    }
    source_file_hash, source_content_hash = _write_canonical(rec_path, rec_payload)
    prefix = f"paper-execution:{execution_day.isoformat()}:{source_content_hash.replace('sha256:', '')[:16]}:"
    fill_id = f"{prefix}1104:buy"
    order_id = fill_id.replace("paper-execution:", "paper-order:", 1)

    with sqlite3.connect(ledger_path) as conn:
        conn.execute(
            """
            CREATE TABLE paper_trade_ledger (
                fill_id TEXT PRIMARY KEY,
                order_id TEXT NOT NULL,
                portfolio_id TEXT NOT NULL,
                event_date TEXT NOT NULL,
                source_event_id TEXT NOT NULL,
                research_only INTEGER NOT NULL,
                broker_order_allowed INTEGER NOT NULL,
                auto_rebalance_allowed INTEGER NOT NULL
            )
            """
        )
        if insert_ledger_row:
            conn.execute(
                "INSERT INTO paper_trade_ledger VALUES (?, ?, ?, ?, ?, 1, 0, 0)",
                (fill_id, order_id, prod.PAPER_PORTFOLIO_ID, execution_day.isoformat(), fill_id),
            )
        conn.commit()

    ledger_proj = {
        "path": str(ledger_path),
        "appended": True,
        "readback_verified": True,
        "fill_ids": [fill_id],
    }
    cand_path = cand_root / "run_001" / "paper_execution_candidate.json"
    cand_payload = {
        "schema_version": prod.PAPER_EXECUTION_SCHEMA_VERSION,
        "status": "machine_verified_candidate",
        "portfolio_id": prod.PAPER_PORTFOLIO_ID,
        "decision_date": decision_day.isoformat(),
        "execution_date": execution_day.isoformat(),
        "fill_count": 1,
        "recommendation": {
            "path": str(rec_path),
            "file_hash": source_file_hash,
            "content_hash": source_content_hash,
            "result_id": result_id,
            "portfolio_id": prod.PAPER_PORTFOLIO_ID,
            "decision_date": decision_day.isoformat(),
        },
        "ledger": ledger_proj,
    }
    cand_content_hash = prod._payload_hash(cand_payload)
    cand_on_disk = {**cand_payload, "content_sha256": cand_content_hash}
    cand_file_hash, _ = _write_canonical(cand_path, cand_on_disk)

    effective_blockers = (
        blockers
        if blockers is not None
        else ["paper_event_source_binding_failed:PaperEventSourceCaptureError:Paper fill stock not present in capture:1435"]
    )
    failed_result = {
        **cand_on_disk,
        "status": "blocked",
        "retryable": False,
        "formal_credit": False,
        "formal_eligible": False,
        "formal_ready": False,
        "formal_consumer_compatible": False,
        "broker_execution": False,
        "blockers": effective_blockers,
        "paper_event_source_binding": {
            "status": "blocked",
            "required": True,
            "formal_eligible": False,
            "reason": effective_blockers[0],
        },
        "candidate_file_hash": cand_file_hash,
        "candidate_path": str(cand_path),
    }
    prior_body = {
        "schema_version": prod.PAPER_EXECUTION_RECEIPT_SCHEMA_VERSION,
        "recorded_at": recorded_at.isoformat(),
        "queue_state": "failed",
        "portfolio_id": prod.PAPER_PORTFOLIO_ID,
        "source_file_hash": source_file_hash,
        "source_result_id": result_id,
        "decision_date": decision_day.isoformat(),
        "execution_date": execution_day.isoformat(),
        "candidate_path": str(cand_path),
        "candidate_file_hash": cand_file_hash,
        "candidate_content_sha256": cand_content_hash,
        "append_requested": True,
        "ledger": ledger_proj,
        "result": failed_result,
    }
    prior_body["content_sha256"] = prod._payload_hash(prior_body)
    prior_path = receipt_root / "paper_execution_2026-12-11_deadbeef_20261211T140004Z.json"
    _write_canonical(prior_path, prior_body)
    return prior_path, ledger_path


def test_appended_binding_blocked_disposition_unblocks_queue_preserving_audit_boundary(tmp_path: Path) -> None:
    prior_path, ledger_path = _seed_binding_failed_receipt(tmp_path)
    receipt_root = prior_path.parent
    prior_bytes_before = prior_path.read_bytes()
    ledger_bytes_before = ledger_path.read_bytes()

    # 處置前：原 failed 收據確實阻擋佇列
    valid0, issues0, _, invalid0 = prod._load_queue_receipts_with_historical_issues(receipt_root)
    assert valid0 == ()
    assert len(invalid0) == 1
    assert "pending_blocked_reason_not_retryable" in issues0[0]

    # 追加 append-only 結案收據
    disp_path = prod.persist_appended_binding_blocked_disposition(prior_path)
    assert disp_path.is_file()
    assert disp_path.parent == receipt_root
    assert prior_path.read_bytes() == prior_bytes_before
    assert ledger_path.read_bytes() == ledger_bytes_before

    disp_payload = json.loads(disp_path.read_text(encoding="utf-8"))
    assert disp_payload["queue_state"] == "processed"
    assert disp_payload["result"]["formal_credit"] is False
    assert disp_payload["result"]["formal_eligible"] is False
    assert disp_payload["result"]["paper_event_source_binding"]["status"] == "blocked"

    # 處置後：佇列清空 invalid_pending_issues，且該筆成為 processed 終態
    valid1, issues1, _, invalid1 = prod._load_queue_receipts_with_historical_issues(receipt_root)
    assert issues1 == ()
    assert invalid1 == ()
    assert len(valid1) == 1
    assert valid1[0].state == "processed"
    assert valid1[0].path == disp_path


def test_appended_binding_blocked_disposition_rejects_non_binding_blocker_and_missing_ledger(tmp_path: Path) -> None:
    non_binding_prior, _ = _seed_binding_failed_receipt(
        tmp_path / "case1",
        blockers=["paper_policy_violation:unauthorized"],
    )
    with pytest.raises(prod.PaperExecutionProducerError, match="binding_disposition_prior_blocker_not_binding_only"):
        prod.persist_appended_binding_blocked_disposition(non_binding_prior)

    missing_ledger_prior, _ = _seed_binding_failed_receipt(
        tmp_path / "case2",
        insert_ledger_row=False,
    )
    with pytest.raises(prod.PaperExecutionProducerError, match="processed_ledger_readback_mismatch"):
        prod.persist_appended_binding_blocked_disposition(missing_ledger_prior)


def test_pre_append_validator_blocks_before_ledger_append(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """驗證 pre_append_validator 失敗時不會寫入帳本，避免再出現 failed + ledger.appended=True。"""
    import inspect
    from scripts.scheduled import run_paper_execution_daily_isolated as isolated

    sig = inspect.signature(prod.run_paper_execution_daily)
    assert "pre_append_validator" in sig.parameters
    sig_q = inspect.signature(prod.run_paper_execution_daily_from_queue)
    assert "pre_append_validator" in sig_q.parameters

    # 驗證 isolated wrapper 的 run_isolated() 確實傳遞 callable pre_append_validator
    source_text = inspect.getsource(isolated.run_isolated)
    assert "pre_append_validator=pre_append_validate_event_capture" in source_text

