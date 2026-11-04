from __future__ import annotations

import io
import json
from pathlib import Path
import sqlite3
import subprocess
import sys
from types import SimpleNamespace

from app_module.dtos import RecommendationDTO, RecommendationResultDTO
from app_module.evidence_event_repository import EvidenceEventRepository
from app_module.recommendation_repository import RecommendationRepository
from data_module.config import TWStockConfig
from scripts import smoke_evidence_pipeline_working_copy
from scripts import run_evidence_pipeline
from tests.test_evidence_pipeline_smoke import _seed_market_db


def _config(tmp_path: Path, *, db_name: str = "source.db") -> TWStockConfig:
    config = TWStockConfig(data_root=tmp_path / "data", output_root=tmp_path / "output")
    config.db_file = tmp_path / db_name
    config.db_file.parent.mkdir(parents=True, exist_ok=True)
    return config


def _seed_recommendation(config: TWStockConfig) -> str:
    result = RecommendationResultDTO(
        result_id="working-copy-rec",
        result_name="Working copy smoke fixture",
        config={"profile_id": "balanced", "profile_version": "1.0"},
        recommendations=[
            RecommendationDTO(
                stock_code="2330",
                stock_name="TSMC",
                close_price=100.0,
                price_change=1.0,
                total_score=88.0,
                indicator_score=30.0,
                pattern_score=28.0,
                volume_score=30.0,
                recommendation_reasons="rank_top",
                industry="半導體",
                regime_match=True,
                score_percentile_bp=9300,
            )
        ],
        regime="Trend",
        created_at="2026-07-01T09:00:00",
    )
    return RecommendationRepository(config).save_result(result)


def _event_count(db_path: Path) -> int:
    with sqlite3.connect(db_path) as conn:
        row = conn.execute("SELECT name FROM sqlite_master WHERE type='table' AND name='evidence_events'").fetchone()
        if row is None:
            return 0
        return int(conn.execute("SELECT COUNT(*) FROM evidence_events").fetchone()[0])


def _outcome_count(db_path: Path) -> int:
    with sqlite3.connect(db_path) as conn:
        row = conn.execute("SELECT name FROM sqlite_master WHERE type='table' AND name='evidence_outcomes'").fetchone()
        if row is None:
            return 0
        return int(conn.execute("SELECT COUNT(*) FROM evidence_outcomes").fetchone()[0])


def _run_smoke(config: TWStockConfig, working_copy: Path, report_path: Path, *extra: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [
            sys.executable,
            "scripts/smoke_evidence_pipeline_working_copy.py",
            "--source-db-path",
            str(config.db_file),
            "--working-copy-db-path",
            str(working_copy),
            "--decision-date",
            "2026-07-01",
            "--sources",
            "recommendation",
            "--windows",
            "5",
            "--repeat",
            "2",
            "--report-output",
            str(report_path),
            "--json-output",
            "--data-root",
            str(config.data_root.parent if config.data_root.name == "_test" else config.data_root),
            "--output-root",
            str(config.output_root.parent if config.output_root.name == "_test" else config.output_root),
            *extra,
        ],
        capture_output=True,
        text=True,
        encoding="utf-8",
        check=False,
    )


def test_working_copy_smoke_writes_only_working_copy_and_repeat_is_idempotent(tmp_path: Path) -> None:
    source_config = _config(tmp_path)
    _seed_market_db(source_config)
    _seed_recommendation(source_config)
    working_copy = tmp_path / "working-copy.db"
    report_path = tmp_path / "smoke-report.md"

    completed = _run_smoke(source_config, working_copy, report_path)

    assert completed.returncode == 0, completed.stderr
    payload = json.loads(completed.stdout)
    assert payload["source_db_path"] == str(source_config.db_file)
    assert payload["working_copy_db_path"] == str(working_copy)
    assert payload["repeat_count"] == 2
    assert payload["run_summaries"][0]["started_at"] == payload["run_summaries"][1]["started_at"]
    assert payload["event_count_before"] == 0
    assert payload["event_count_after_run_1"] == 1
    assert payload["event_count_after_run_2"] == 1
    assert payload["outcome_count_after_run_1"] == 1
    assert payload["outcome_count_after_run_2"] == 1
    assert payload["duplicate_events_detected"] is False
    assert payload["idempotency_check"]["passed"] is True
    assert payload["idempotency_check"]["events_content_stable_after_run_2"] is True
    assert payload["idempotency_check"]["outcomes_semantic_content_stable_after_run_2"] is True
    assert payload["event_rowset_sha256_after_run_1"] == payload["event_rowset_sha256_after_run_2"]
    assert payload["outcome_semantic_sha256_after_run_1"] == payload["outcome_semantic_sha256_after_run_2"]
    assert "later repeats reuse that persisted snapshot" in payload["repeat_input_policy"]
    assert _event_count(source_config.db_file) == 0
    assert _event_count(working_copy) == 1
    assert _outcome_count(working_copy) == 1
    assert report_path.exists()


def test_working_copy_smoke_writes_versioned_exclusive_runbook_receipt(tmp_path: Path) -> None:
    source_config = _config(tmp_path)
    _seed_market_db(source_config)
    _seed_recommendation(source_config)
    working_copy = tmp_path / "working-copy.db"
    report_path = tmp_path / "smoke-report.md"
    receipt_path = tmp_path / "smoke-receipt.json"

    completed = _run_smoke(
        source_config,
        working_copy,
        report_path,
        "--receipt-output",
        str(receipt_path),
        "--start-date",
        "2026-06-01",
        "--end-date",
        "2026-06-30",
    )

    assert completed.returncode == 0, completed.stderr
    receipt = json.loads(receipt_path.read_text(encoding="utf-8"))
    assert receipt["schema_version"] == "baldr-weekly-runbook-artifact.v1"
    assert receipt["artifact_role"] == "working_copy_smoke"
    assert receipt["period_start"] == "2026-06-01"
    assert receipt["period_end"] == "2026-06-30"
    assert receipt["decision_date"] == "2026-07-01"
    assert receipt["repeat_count"] == 2
    assert receipt["idempotency_check"]["passed"] is True
    assert receipt["source_db_path"] == str(source_config.db_file.resolve())
    assert receipt["working_copy_db_path"] == str(working_copy.resolve())
    assert receipt["fingerprint_method"] == "sha256_sqlite_file_set.v1"
    assert receipt["source_fingerprint_before"] == receipt["source_fingerprint_after"]
    assert receipt["source_identity_stable"] is True
    assert (
        receipt["working_copy_fingerprint_before"]
        != receipt["working_copy_fingerprint_after"]
    )
    assert receipt["source_write_performed"] is False
    assert receipt["working_copy_write_performed"] is True

    before = receipt_path.read_bytes()
    duplicate = _run_smoke(
        source_config,
        working_copy,
        report_path,
        "--receipt-output",
        str(receipt_path),
        "--start-date",
        "2026-06-01",
        "--end-date",
        "2026-06-30",
    )
    assert duplicate.returncode != 0
    assert "receipt output already exists" in duplicate.stderr
    assert receipt_path.read_bytes() == before


def test_working_copy_smoke_receipt_requires_explicit_canonical_period(tmp_path: Path) -> None:
    source_config = _config(tmp_path)
    _seed_market_db(source_config)
    _seed_recommendation(source_config)
    working_copy = tmp_path / "working-copy.db"
    report_path = tmp_path / "smoke-report.md"
    receipt_path = tmp_path / "smoke-receipt.json"

    completed = _run_smoke(
        source_config,
        working_copy,
        report_path,
        "--receipt-output",
        str(receipt_path),
    )

    assert completed.returncode != 0
    assert "requires explicit --start-date and --end-date" in completed.stderr
    assert not receipt_path.exists()


def test_manual_pipeline_runbook_artifact_binds_period_source_and_unchanged_working_copy(
    tmp_path: Path, monkeypatch,
) -> None:
    db_path = tmp_path / "working-copy.sqlite"
    with sqlite3.connect(db_path) as connection:
        connection.execute("CREATE TABLE fixture(value TEXT)")
    output_path = tmp_path / "manual-pipeline.json"
    config = TWStockConfig(data_root=tmp_path / "data", output_root=tmp_path / "output")
    config.db_file = db_path
    started = "2026-07-01T08:00:00+00:00"
    finished = "2026-07-01T08:00:01+00:00"
    summary_data = {
        "run_id": "pipeline-run-1",
        "decision_date": "2026-07-01",
        "dry_run": True,
        "confirm": False,
        "db_path": str(db_path.resolve()),
        "started_at": started,
        "finished_at": finished,
        "overall_status": "degraded",
        "blocking_gaps": ["missing_source"],
        "warnings_count": 1,
        "errors_count": 0,
    }
    summary = SimpleNamespace(**summary_data, to_dict=lambda: dict(summary_data))
    fingerprint = run_evidence_pipeline.fingerprint_sqlite_file_set(db_path)
    recommendation = SimpleNamespace(
        result_id="saved-rec-1",
        payload_hash="sha256:" + ("a" * 64),
        artifact_location="runs/saved-rec-1.json",
        raw_artifact_sha256="sha256:" + ("b" * 64),
        integrity_basis="canonical_payload_and_index_verified",
    )
    monkeypatch.setattr(
        run_evidence_pipeline,
        "canonical_scheduled_decision_date",
        lambda _result: "2026-07-01",
    )

    written = run_evidence_pipeline._write_manual_runbook_artifact(
        output_path,
        period_start="2026-06-29",
        period_end="2026-07-05",
        summary=summary,
        config=config,
        db_path=db_path,
        fingerprint_before=fingerprint,
        fingerprint_after=fingerprint,
        recommendation_source_root=tmp_path / "recommendations",
        recommendation_result=recommendation,
    )

    receipt = json.loads(written.read_text(encoding="utf-8"))
    assert receipt["artifact_role"] == "manual_pipeline_dry_run"
    assert receipt["period_start"] == "2026-06-29"
    assert receipt["period_end"] == "2026-07-05"
    assert receipt["execution"]["pipeline_run_id"] == "pipeline-run-1"
    assert receipt["execution"]["producer_command_exit_code"] == 0
    assert receipt["database_identity"]["stable"] is True
    assert receipt["source_identity"]["recommendation_result_id"] == "saved-rec-1"
    assert receipt["source_identity"]["recommendation_artifact_location"] == "runs/saved-rec-1.json"
    assert receipt["safety"] == {
        "dry_run": True,
        "confirm": False,
        "writes_evidence_db": False,
        "source_db_changed": False,
        "production_scheduler_allowed": False,
    }
    assert receipt["business_result"]["status"] == "degraded"


def test_working_copy_smoke_missing_durable_source_becomes_blocking_gap(tmp_path: Path) -> None:
    source_config = _config(tmp_path)
    _seed_market_db(source_config)
    working_copy = tmp_path / "working-copy.db"
    report_path = tmp_path / "smoke-report.md"

    completed = _run_smoke(
        source_config,
        working_copy,
        report_path,
        "--sources",
        "watchlist-trigger",
    )

    assert completed.returncode == 0, completed.stderr
    payload = json.loads(completed.stdout)
    assert payload["readiness_after_smoke"] in {"not_ready", "dry_run_only", "ready_for_design"}
    assert "watchlist_trigger_not_ready" in payload["blocking_gaps"]
    assert payload["event_count_after_run_2"] == 0


def test_working_copy_smoke_stdout_survives_cp1252_console_with_chinese_payload(monkeypatch) -> None:
    def fake_run(args: object) -> dict[str, object]:
        return {"blocking_gaps": ["持倉警示"], "repeat_count": 2}

    output_buffer = io.BytesIO()
    stdout = io.TextIOWrapper(output_buffer, encoding="cp1252", errors="strict")
    monkeypatch.setattr(sys, "stdout", stdout)
    monkeypatch.setattr(smoke_evidence_pipeline_working_copy, "run_working_copy_smoke", fake_run)

    exit_code = smoke_evidence_pipeline_working_copy.main(
        [
            "--source-db-path",
            "source.db",
            "--working-copy-db-path",
            "working.db",
            "--decision-date",
            "2026-07-01",
        ]
    )

    stdout.flush()
    raw_output = output_buffer.getvalue().decode("cp1252")
    payload = json.loads(raw_output)
    assert exit_code == 0
    assert payload["blocking_gaps"] == ["持倉警示"]
    assert "\\u6301\\u5009\\u8b66\\u793a" in raw_output


def test_working_copy_smoke_rejects_same_source_and_working_copy_path(tmp_path: Path) -> None:
    source_config = _config(tmp_path)
    _seed_market_db(source_config)

    completed = _run_smoke(source_config, source_config.db_file, tmp_path / "smoke-report.md")

    assert completed.returncode != 0
    assert "working-copy DB must differ from source DB" in completed.stderr


def test_evidence_rowset_signature_detects_content_change_without_count_change(tmp_path: Path) -> None:
    db_path = tmp_path / "evidence.db"
    with sqlite3.connect(db_path) as conn:
        conn.execute("CREATE TABLE evidence_events (event_id TEXT PRIMARY KEY, data_quality TEXT NOT NULL)")
        conn.execute("INSERT INTO evidence_events VALUES ('evt-1', 'observed')")

    before = smoke_evidence_pipeline_working_copy._table_rowset_signature(db_path, "evidence_events")
    with sqlite3.connect(db_path) as conn:
        conn.execute("UPDATE evidence_events SET data_quality='missing' WHERE event_id='evt-1'")
    after = smoke_evidence_pipeline_working_copy._table_rowset_signature(db_path, "evidence_events")

    assert before["row_count"] == after["row_count"] == 1
    assert before["sha256"] != after["sha256"]


def test_evidence_rowset_signature_rejects_null_primary_key(tmp_path: Path) -> None:
    db_path = tmp_path / "evidence-null-key.db"
    with sqlite3.connect(db_path) as conn:
        conn.execute("CREATE TABLE evidence_events (event_id TEXT PRIMARY KEY, data_quality TEXT NOT NULL)")
        conn.execute("INSERT INTO evidence_events VALUES (NULL, 'observed')")

    try:
        smoke_evidence_pipeline_working_copy._table_rowset_signature(db_path, "evidence_events")
    except ValueError as exc:
        assert "NULL primary-key data" in str(exc)
    else:
        raise AssertionError("NULL primary-key rows must fail closed")


def test_outcome_semantic_signature_ignores_recalculation_timestamp(tmp_path: Path) -> None:
    db_path = tmp_path / "outcomes.db"
    with sqlite3.connect(db_path) as conn:
        conn.execute("CREATE TABLE evidence_outcomes (outcome_id TEXT PRIMARY KEY, value TEXT, calculated_at TEXT)")
        conn.execute("INSERT INTO evidence_outcomes VALUES ('out-1', 'stable', '2026-11-03T10:00:00')")

    full_before = smoke_evidence_pipeline_working_copy._table_rowset_signature(db_path, "evidence_outcomes")
    semantic_before = smoke_evidence_pipeline_working_copy._table_rowset_signature(
        db_path, "evidence_outcomes", excluded_columns=("calculated_at",)
    )
    with sqlite3.connect(db_path) as conn:
        conn.execute("UPDATE evidence_outcomes SET calculated_at='2026-11-03T10:01:00'")
    full_after = smoke_evidence_pipeline_working_copy._table_rowset_signature(db_path, "evidence_outcomes")
    semantic_after = smoke_evidence_pipeline_working_copy._table_rowset_signature(
        db_path, "evidence_outcomes", excluded_columns=("calculated_at",)
    )

    assert full_before["sha256"] != full_after["sha256"]
    assert semantic_before["sha256"] == semantic_after["sha256"]


def test_working_copy_smoke_script_has_no_forbidden_imports_or_language() -> None:
    text = Path("scripts/smoke_evidence_pipeline_working_copy.py").read_text(encoding="utf-8")
    lowered = text.lower()
    assert "ui_qt" not in text
    assert "ScoringEngine" not in text
    assert "portfolio_module" not in text
    for forbidden in ("buy", "sell", "target price", "fair price", "high confidence"):
        assert forbidden not in lowered
