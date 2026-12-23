from __future__ import annotations

from datetime import date
import json
from pathlib import Path
import sqlite3

import pytest

from app_module.evidence_event_importer_dtos import EvidenceCaptureRequest
import app_module.gate2_natural_operation_day_bundle as natural_bundle
from app_module.gate2_natural_operation_day_bundle import build_natural_operation_day_bundle
from app_module.gate2_operation_day_package import build_operation_day_runbook_package


DAY = "2026-10-29"


def _context(captured_at: str, *, decision_at: str | None = None) -> dict[str, object]:
    request = EvidenceCaptureRequest(
        source="all",
        decision_date=DAY,
        as_of=DAY,
        decision_at=decision_at or f"{DAY}T16:00:00+08:00",
        captured_at=captured_at,
        capture_mode="eod_research",
        confirm=True,
        dry_run=False,
    )
    assert request.capture_context is not None
    return request.capture_context


def _create_source_db(path: Path, context: dict[str, object]) -> None:
    conn = sqlite3.connect(path)
    try:
        conn.execute(
            """
            CREATE TABLE evidence_events (
                event_id TEXT PRIMARY KEY, event_hash TEXT NOT NULL, event_date TEXT NOT NULL,
                decision_date TEXT NOT NULL, symbol TEXT, event_type TEXT NOT NULL,
                event_family TEXT NOT NULL, source_type TEXT NOT NULL, source_id TEXT NOT NULL,
                source_snapshot_id TEXT NOT NULL, strategy_version_id TEXT NOT NULL,
                profile_id TEXT NOT NULL, run_id TEXT NOT NULL, reason_codes_json TEXT NOT NULL,
                why_not_codes_json TEXT NOT NULL, risk_codes_json TEXT NOT NULL, score_bp INTEGER,
                score_percentile_bp INTEGER, regime TEXT, sector TEXT, liquidity_state TEXT,
                data_quality TEXT NOT NULL, warnings_json TEXT NOT NULL, as_of_date TEXT NOT NULL,
                available_date TEXT NOT NULL, metadata_json TEXT NOT NULL, created_at TEXT NOT NULL
            )
            """
        )
        rows = [
            (
                "evt-rec", "hash-rec", DAY, DAY, "1416", "recommendation_selected", "recommendation",
                "recommendation_result", "rec-natural-1", "rec-natural-1", "strategy-v1", "default", "",
                "[]", "[]", "[]", 8100, 7000, None, None, None, "observed", "[]", DAY, DAY,
                json.dumps({"capture_context": context}, sort_keys=True), f"{DAY} 13:00:00",
            ),
            (
                "evt-risk", "hash-risk", DAY, DAY, "1416", "risk_prompt_low_liquidity", "risk_prompt",
                "daily_decision_desk_risk_prompt", "risk-natural-1", "dds-natural-1", "", "", "",
                '["liquidity"]', "[]", "[]", None, None, None, None, "unknown", "estimated", "[]", DAY, DAY,
                json.dumps({"capture_context": context}, sort_keys=True), f"{DAY} 13:00:01",
            ),
        ]
        conn.executemany(
            "INSERT INTO evidence_events VALUES (" + ",".join("?" for _ in range(27)) + ")",
            rows,
        )
        conn.commit()
    finally:
        conn.close()


def _receipt(path: Path, db_path: Path, context: dict[str, object]) -> None:
    payload = {
        "receipt_schema_version": "decision-evidence-capture-receipt.v1",
        "receipt_status": "complete",
        "finalized": True,
        "status": "passed",
        **context,
        "decision_date": DAY,
        "run_id": "natural-capture-run-1",
        "db_path": str(db_path.resolve()),
        "snapshot": {
            "status": "passed",
            "snapshot_id": "dds-natural-1",
            "snapshot_hash": "sha256:" + "a" * 64,
            "persisted_capture_context": context,
        },
        "evidence": {"events_seen": 2, "persisted_capture_context": context},
    }
    path.write_text(json.dumps(payload), encoding="utf-8")


def test_builds_read_only_semantic_bundle_and_preserves_quality_counts(tmp_path: Path) -> None:
    receipt_root = tmp_path / "receipts"
    db_root = tmp_path / "database"
    receipt_root.mkdir()
    db_root.mkdir()
    db_path = db_root / "evidence.sqlite"
    receipt_path = receipt_root / "capture.json"
    event_context = _context(f"{DAY}T21:00:00+08:00")
    _create_source_db(db_path, event_context)

    # A later idempotent capture receipt may share the same semantic identity;
    # source events remain tied to that stable identity rather than this attempt.
    receipt_context = _context(f"{DAY}T21:05:00+08:00")
    assert receipt_context["capture_context_identity_hash"] == event_context["capture_context_identity_hash"]
    _receipt(receipt_path, db_path, receipt_context)
    before = (db_path.stat().st_size, db_path.stat().st_mtime_ns)

    bundle = build_natural_operation_day_bundle(
        receipt_path,
        db_path,
        authorized_roots=(receipt_root, db_root),
    )

    assert (db_path.stat().st_size, db_path.stat().st_mtime_ns) == before
    assert bundle["natural_capture"]["capture_run_id"] == "natural-capture-run-1"
    assert bundle["natural_capture"]["evidence_event_count"] == 2
    assert bundle["natural_capture"]["result_source_snapshot_identity_match"] is True
    assert bundle["natural_capture"]["data_quality_counts"] == {"estimated": 1, "observed": 1}
    assert bundle["natural_capture"]["event_attempt_binding"].startswith("semantic_context;")
    assert bundle["source_db_readback"]["mode"] == "sqlite mode=ro + query_only"
    assert bundle["source_db_readback"]["file_set_fingerprint_before"] == bundle[
        "source_db_readback"
    ]["file_set_fingerprint_after"]
    assert bundle["credit"] == {
        "formal_evidence_credit_allowed": False,
        "production_scheduler_allowed": False,
        "owner_reviewed": False,
    }


def test_read_only_wal_bundle_ignores_shm_coordination_stamp_changes(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    receipt_root = tmp_path / "receipts"
    db_root = tmp_path / "database"
    receipt_root.mkdir()
    db_root.mkdir()
    db_path = db_root / "evidence.sqlite"
    receipt_path = receipt_root / "capture.json"
    context = _context(f"{DAY}T21:00:00+08:00")
    _create_source_db(db_path, context)
    _receipt(receipt_path, db_path, context)

    writer = sqlite3.connect(db_path)
    try:
        assert str(writer.execute("PRAGMA journal_mode=WAL").fetchone()[0]).lower() == "wal"
        writer.execute("PRAGMA wal_autocheckpoint=0")
        writer.execute("UPDATE evidence_events SET run_id = 'wal-sidecar-test' WHERE event_id = 'evt-risk'")
        writer.commit()
        assert Path(f"{db_path}-wal").is_file()
        assert Path(f"{db_path}-shm").is_file()

        original_pin = natural_bundle._file_pin
        pin_count = 0

        def changing_shm_pin(path: Path) -> dict[str, object]:
            nonlocal pin_count
            pin_count += 1
            result = original_pin(path)
            shm = dict(result["shared_memory"])
            shm["mtime_ns"] = int(shm.get("mtime_ns") or 0) + pin_count
            result["shared_memory"] = shm
            return result

        monkeypatch.setattr(natural_bundle, "_file_pin", changing_shm_pin)
        bundle = build_natural_operation_day_bundle(
            receipt_path,
            db_path,
            authorized_roots=(receipt_root, db_root),
        )

        readback = bundle["source_db_readback"]
        assert readback["file_pins_before"] != readback["file_pins_after"]
        assert readback["file_set_fingerprint_before"] == readback["file_set_fingerprint_after"]
    finally:
        writer.close()


@pytest.mark.parametrize("slot", ("database", "journal", "wal"))
def test_read_only_bundle_rejects_data_file_pin_drift(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, slot: str
) -> None:
    receipt_root = tmp_path / "receipts"
    db_root = tmp_path / "database"
    receipt_root.mkdir()
    db_root.mkdir()
    db_path = db_root / "evidence.sqlite"
    receipt_path = receipt_root / "capture.json"
    context = _context(f"{DAY}T21:00:00+08:00")
    _create_source_db(db_path, context)
    _receipt(receipt_path, db_path, context)

    original_pin = natural_bundle._file_pin
    pin_count = 0

    def changing_data_pin(path: Path) -> dict[str, object]:
        nonlocal pin_count
        pin_count += 1
        result = original_pin(path)
        if pin_count > 1:
            data_pin = dict(result[slot])
            if data_pin.get("exists") is True:
                data_pin["mtime_ns"] = int(data_pin.get("mtime_ns") or 0) + pin_count
            else:
                data_pin.update(
                    {
                        "exists": True,
                        "size_bytes": 1,
                        "mtime_ns": pin_count,
                        "device": 1,
                        "inode": pin_count,
                    }
                )
            result[slot] = data_pin
        return result

    monkeypatch.setattr(natural_bundle, "_file_pin", changing_data_pin)
    with pytest.raises(ValueError, match="source database changed during read-only event capture"):
        build_natural_operation_day_bundle(
            receipt_path,
            db_path,
            authorized_roots=(receipt_root, db_root),
        )


def test_rejects_receipt_database_mismatch(tmp_path: Path) -> None:
    root = tmp_path / "root"
    root.mkdir()
    db_path = root / "evidence.sqlite"
    _create_source_db(db_path, _context(f"{DAY}T21:00:00+08:00"))
    receipt_path = root / "capture.json"
    _receipt(receipt_path, root / "other.sqlite", _context(f"{DAY}T21:00:00+08:00"))

    with pytest.raises(ValueError, match="database path does not match"):
        build_natural_operation_day_bundle(
            receipt_path,
            db_path,
            authorized_roots=(root,),
        )


def test_records_unattested_explicit_database_for_legacy_scheduled_receipt(tmp_path: Path) -> None:
    root = tmp_path / "root"
    root.mkdir()
    db_path = root / "evidence.sqlite"
    _create_source_db(db_path, _context(f"{DAY}T21:00:00+08:00"))
    receipt_path = root / "capture.json"
    _receipt(receipt_path, db_path, _context(f"{DAY}T21:00:00+08:00"))
    payload = json.loads(receipt_path.read_text(encoding="utf-8"))
    payload["db_path"] = None
    receipt_path.write_text(json.dumps(payload), encoding="utf-8")

    bundle = build_natural_operation_day_bundle(
        receipt_path,
        db_path,
        authorized_roots=(root,),
    )

    assert bundle["source_db_readback"]["database_binding_status"] == (
        "capture_receipt_did_not_attest_database_path"
    )
    assert bundle["source_db_readback"]["source_db_path"] == str(db_path.resolve())
    bundle_path = root / "natural-bundle.json"
    bundle_path.write_text(json.dumps(bundle), encoding="utf-8")
    package = build_operation_day_runbook_package(
        bundle_path,
        authorized_bundle_root=root,
        authorized_reference_roots=(root,),
    )
    assert package["source_database_binding"] == {
        "status": "capture_receipt_did_not_attest_database_path",
        "selected_source_db_path": str(db_path.resolve()),
        "receipt_path_attested": False,
        "event_row_count": 2,
        "event_rowset_readback_verified": True,
        "event_rowset_sha256": bundle["natural_capture"]["event_rowset_sha256"],
    }
    assert package["natural_capture"]["event_identity_manifest_status"] == (
        "legacy_receipt_without_event_manifest"
    )

    tampered_bundle = dict(bundle)
    tampered_readback = dict(bundle["source_db_readback"])
    tampered_readback["database_binding_status"] = "verified_by_capture_receipt"
    tampered_bundle["source_db_readback"] = tampered_readback
    tampered_path = root / "tampered-natural-bundle.json"
    tampered_path.write_text(json.dumps(tampered_bundle), encoding="utf-8")
    with pytest.raises(ValueError, match="attestation does not match"):
        build_operation_day_runbook_package(
            tampered_path,
            authorized_bundle_root=root,
            authorized_reference_roots=(root,),
        )


def test_rejects_event_context_mismatch_without_writing_source_db(tmp_path: Path) -> None:
    root = tmp_path / "root"
    root.mkdir()
    db_path = root / "evidence.sqlite"
    _create_source_db(db_path, _context(f"{DAY}T21:00:00+08:00"))
    receipt_path = root / "capture.json"
    _receipt(
        receipt_path,
        db_path,
        _context("2026-10-29T21:00:00+08:00", decision_at=f"{DAY}T16:01:00+08:00"),
    )
    before = (db_path.stat().st_size, db_path.stat().st_mtime_ns)

    with pytest.raises(ValueError, match="row count does not match"):
        build_natural_operation_day_bundle(
            receipt_path,
            db_path,
            authorized_roots=(root,),
        )
    assert (db_path.stat().st_size, db_path.stat().st_mtime_ns) == before


def test_natural_bundle_flows_into_gate2_runbook_inventory(tmp_path: Path) -> None:
    root = tmp_path / "evidence"
    root.mkdir()
    db_path = root / "evidence.sqlite"
    receipt_path = root / "capture.json"
    context = _context(f"{DAY}T21:00:00+08:00")
    _create_source_db(db_path, context)
    _receipt(receipt_path, db_path, context)
    bundle = build_natural_operation_day_bundle(
        receipt_path,
        db_path,
        authorized_roots=(root,),
    )
    bundle_path = root / "natural-bundle.json"
    bundle_path.write_text(json.dumps(bundle), encoding="utf-8")

    package = build_operation_day_runbook_package(
        bundle_path,
        authorized_bundle_root=root,
        authorized_reference_roots=(root,),
    )

    assert package["natural_capture"]["capture_run_id"] == "natural-capture-run-1"
    assert package["natural_capture"]["capture_orchestrator_run_id_present"] is True
    assert package["natural_capture"]["task_scheduler_trigger_verified"] is False
    assert package["natural_capture"]["event_row_run_ids_present"] is False
    assert package["natural_capture"]["data_quality_counts"] == {"estimated": 1, "observed": 1}
    assert package["source_database_binding"]["status"] == "verified_by_capture_receipt"
    assert package["natural_capture"]["event_identity_manifest_status"] == (
        "legacy_receipt_without_event_manifest"
    )
    assert package["formal_evidence_credit_allowed"] is False
