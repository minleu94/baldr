from __future__ import annotations

from hashlib import sha256
from pathlib import Path
import sqlite3

from app_module.decision_quality_candidate_preview import build_decision_quality_candidate_preview
from app_module.evidence_event_dtos import EvidenceEvent
from app_module.evidence_event_repository import EvidenceEventRepository
from types import SimpleNamespace


def _event(
    *,
    event_id: str,
    day: str,
    quality: str = "observed",
    warnings: tuple[str, ...] = (),
) -> EvidenceEvent:
    return EvidenceEvent(
        event_id=event_id,
        event_hash=f"hash-{event_id}",
        event_date=day,
        decision_date=day,
        symbol="1416",
        event_type="why_not_excluded",
        event_family="recommendation_exclusion",
        source_type="recommendation_result_why_not",
        source_id=f"rec-{day}",
        source_snapshot_id=f"rec-{day}",
        reason_codes=("liquidity",),
        data_quality=quality,
        warnings=warnings,
        as_of_date=day,
        available_date=day,
    )


def _file_hash(path: Path) -> str:
    return sha256(path.read_bytes()).hexdigest()


def test_preview_groups_real_warning_codes_and_never_mutates_source(tmp_path: Path) -> None:
    db_path = tmp_path / "evidence.sqlite"
    config = SimpleNamespace(db_file=db_path)
    repository = EvidenceEventRepository(config, db_path=db_path)
    for event in (
        _event(event_id="warn-1", day="2026-10-01", warnings=("legacy_source_identity_unbound",)),
        _event(event_id="warn-2", day="2026-10-30", warnings=("legacy_source_identity_unbound",)),
        _event(event_id="degraded-1", day="2026-10-30", quality="degraded"),
        _event(event_id="clean-1", day="2026-10-30"),
        _event(event_id="outside-1", day="2026-09-30", warnings=("ignored",)),
    ):
        repository.insert_event(event)

    before_hash = _file_hash(db_path)
    before_stat = (db_path.stat().st_size, db_path.stat().st_mtime_ns)
    result = build_decision_quality_candidate_preview(
        db_path,
        start_date="2026-10-01",
        end_date="2026-10-30",
    )

    assert _file_hash(db_path) == before_hash
    assert (db_path.stat().st_size, db_path.stat().st_mtime_ns) == before_stat
    assert result["read_only"] is True
    assert result["persisted"] is False
    assert result["not_an_action_item"] is True
    assert result["summary"]["total_event_rows"] == 4
    assert result["summary"]["low_quality_or_warned_event_rows"] == 3
    assert result["summary"]["low_quality_rows_without_warning_code"] == 1
    assert len(result["candidate_groups"]) == 1
    group = result["candidate_groups"][0]
    assert group["event_count"] == 2
    assert group["warning_codes"] == ["legacy_source_identity_unbound"]
    assert [sample["event_id"] for sample in group["sample_events"]] == ["warn-1", "warn-2"]
    with sqlite3.connect(f"file:{db_path.as_posix()}?mode=ro", uri=True) as conn:
        tables = {row[0] for row in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    assert "decision_quality_reviews" not in tables
    assert "decision_quality_items" not in tables
    assert "decision_quality_action_items" not in tables
