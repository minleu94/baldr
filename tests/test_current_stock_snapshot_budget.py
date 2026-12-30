from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path

import pytest

from scripts.scheduled import current_stock_snapshot_budget as budget
from scripts.scheduled import current_stock_research_cycle as cycle


def _snapshot(root: Path, name: str, payload: bytes) -> Path:
    directory = root / "2026-12-01" / name / "snapshot"
    directory.mkdir(parents=True)
    (directory / "source.sqlite").write_bytes(payload)
    return directory


def test_retained_budget_counts_completed_and_partial_snapshots(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(budget, "MAX_SNAPSHOT_BYTES", 10)
    monkeypatch.setattr(budget, "MAX_SNAPSHOTS", 3)
    first = _snapshot(tmp_path, "one", b"1234")
    second = _snapshot(tmp_path, "two", b"12")
    assert budget.snapshot_budget(tmp_path, incoming_bytes=4)["within_budget"] is True
    assert budget.snapshot_budget(tmp_path, incoming_bytes=5)["within_budget"] is False
    assert first.joinpath("source.sqlite").read_bytes() == b"1234"
    assert second.joinpath("source.sqlite").read_bytes() == b"12"
    _snapshot(tmp_path, "three", b"")
    assert budget.snapshot_budget(tmp_path, incoming_bytes=0)["within_budget"] is False


def test_retained_budget_fails_closed_for_unknown_nested_directory(tmp_path: Path) -> None:
    directory = _snapshot(tmp_path, "one", b"x")
    (directory / "unexpected").mkdir()
    with pytest.raises(ValueError, match="未知子目錄"):
        budget.snapshot_budget(tmp_path, incoming_bytes=1)


def test_retained_budget_rejects_invalid_input(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="非負整數"):
        budget.snapshot_budget(tmp_path, incoming_bytes=True)


def test_cycle_blocks_before_snapshot_when_retention_limit_is_reached(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    research = tmp_path / "research"
    cycles = research / "current_stock_cycles"
    prior = _snapshot(cycles, "prior", b"existing")
    data = tmp_path / "data"
    (data / "sqlite").mkdir(parents=True)
    (data / "sqlite" / "twstock.db").write_bytes(b"source")
    monkeypatch.setattr(budget, "MAX_SNAPSHOTS", 1)
    monkeypatch.setattr(cycle, "get_ml_research_root", lambda **kwargs: research)
    monkeypatch.setattr(cycle, "resolve_ml_research_output_path", lambda p, **kwargs: Path(p))
    monkeypatch.setattr(cycle, "research_policy_fields", lambda *args, **kwargs: {})
    monkeypatch.setattr(cycle, "_verify_b_terminal", lambda **kwargs: {
        "terminal_receipt_path": "b.json", "terminal_receipt_sha256": "a" * 64, "status": "completed"
    })
    monkeypatch.setattr(cycle, "_read_current_stock_scope", lambda *args: {
        "current_symbols": ["2330"], "watchlist_symbols": ["2330"], "holding_symbols": [],
        "watchlist_storage": "watchlist", "watchlist_sources": [], "portfolio_holding_source": None,
        "watchlist_input_pins": [], "position_input_pins": [],
    })
    monkeypatch.setattr(cycle, "_source_observation_pins", lambda *args: {"database": {"bytes": 6}})
    monkeypatch.setattr(cycle, "_verify_scope_input_pins", lambda *args: None)
    monkeypatch.setattr(cycle, "_current_price_fingerprints", lambda **kwargs: ({"2330": "p"}, "raw"))
    monkeypatch.setattr(cycle, "_current_b_semantic_identity", lambda **kwargs: "b")
    monkeypatch.setattr(cycle, "_current_cycle_reuse_key", lambda **kwargs: "a" * 64)
    monkeypatch.setattr(cycle, "_borrow_or_acquire_reservation", lambda *args: (object(), False))
    monkeypatch.setattr(cycle, "_read_cycle_reuse_index", lambda *args, **kwargs: [])
    monkeypatch.setattr(cycle, "_create_consistent_snapshot", lambda **kwargs: pytest.fail("不得建立新快照"))
    result = cycle.run_current_stock_research_cycle(
        raw_run_id="test-run", source_date="2026-12-01", b_adapter_terminal_path=None,
        b_adapter_terminal_sha256=None, data_root=data, canonical_output_root=tmp_path,
        release_root=tmp_path, repository_root=tmp_path, research_output_root=research,
        now_provider=lambda: datetime(2026, 12, 2, tzinfo=timezone.utc),
    )
    assert result["status"] == "blocked_capacity", result
    assert result["reason"] == "retained_snapshot_budget_exceeded"
    assert result["retained_snapshot_budget"]["snapshot_count"] == 1
    assert (prior / "source.sqlite").read_bytes() == b"existing"
