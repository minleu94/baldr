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


def _completed_cycle(root: Path, date_str: str, run_name: str, *, status: str = "completed") -> Path:
    cycle_dir = root / date_str / run_name
    for sub in ("snapshot", "outcome_artifacts", "raw_publication", "model", "context"):
        (cycle_dir / sub).mkdir(parents=True)
    (cycle_dir / "snapshot" / "source.sqlite").write_bytes(b"12345678")
    (cycle_dir / "outcome_artifacts" / "observations.jsonl").write_bytes(b"abcd")
    (cycle_dir / "raw_publication" / "shard.gz").write_bytes(b"ef")
    (cycle_dir / "model" / "fit_receipt.json").write_text('{"ok": true}', encoding="utf-8")
    (cycle_dir / "context" / "source_context.json").write_text("{}", encoding="utf-8")
    (cycle_dir / "terminal_receipt.json").write_text(
        f'{{"status": "{status}", "completed_at": "{date_str}T13:30:00+00:00"}}',
        encoding="utf-8",
    )
    return cycle_dir


def test_prune_completed_cycle_intermediates_retains_latest_and_preserves_models_and_failed(
    tmp_path: Path,
) -> None:
    c1 = _completed_cycle(tmp_path, "2026-12-01", "run1", status="completed")
    c2 = _completed_cycle(tmp_path, "2026-12-02", "run2", status="completed")
    c3 = _completed_cycle(tmp_path, "2026-12-03", "run3", status="completed")
    failed = _completed_cycle(tmp_path, "2026-12-01", "run_failed", status="failed")

    summary = budget.prune_completed_cycle_intermediates(tmp_path, retain_latest=2)

    assert summary["pruned_cycle_count"] == 1
    assert summary["retained_completed_cycles"] == 2
    assert summary["reclaimed_bytes"] == 14
    assert summary["errors"] == []
    # 最舊已完成週期只清中間暫存，完整保留模型與收據
    assert not (c1 / "snapshot").exists()
    assert not (c1 / "outcome_artifacts").exists()
    assert not (c1 / "raw_publication").exists()
    assert (c1 / "model" / "fit_receipt.json").is_file()
    assert (c1 / "terminal_receipt.json").is_file()
    assert (c1 / "context" / "source_context.json").is_file()
    # 最新兩個已完成週期完整保留
    assert (c2 / "snapshot" / "source.sqlite").is_file()
    assert (c3 / "snapshot" / "source.sqlite").is_file()
    # 失敗週期絕不自動清理
    assert (failed / "snapshot" / "source.sqlite").is_file()


def test_cycle_skips_duplicate_snapshot_on_same_trading_day_when_db_mtime_drifts(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    research = tmp_path / "research"
    cycles = research / "current_stock_cycles"
    cycles.mkdir(parents=True)
    data = tmp_path / "data"
    (data / "sqlite").mkdir(parents=True)
    (data / "sqlite" / "twstock.db").write_bytes(b"source")

    verified_calls: list[str | None] = []

    def fake_verify_reuse(entry, **kwargs):
        verified_calls.append(kwargs.get("expected_reuse_key_sha256"))
        return {"raw_run_id": "prior-run", "last_success_at": "2026-12-24T13:30:00+00:00"}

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
    monkeypatch.setattr(cycle, "_current_price_fingerprints", lambda **kwargs: ({"2330": "p"}, {"raw": "ok"}))
    monkeypatch.setattr(cycle, "_current_b_semantic_identity", lambda **kwargs: {"2330": "b"})
    monkeypatch.setattr(cycle, "_current_cycle_reuse_key", lambda **kwargs: "new_key_" + "b" * 56)
    monkeypatch.setattr(cycle, "_borrow_or_acquire_reservation", lambda *args: (object(), False))
    monkeypatch.setattr(
        cycle,
        "_read_cycle_reuse_index",
        lambda *args, **kwargs: [{"source_date": "2026-12-24", "reuse_key_sha256": "old_key_" + "a" * 56}],
    )
    monkeypatch.setattr(cycle, "_verify_cycle_reuse_target", fake_verify_reuse)
    monkeypatch.setattr(cycle, "_create_consistent_snapshot", lambda **kwargs: pytest.fail("無新交易日時不得建立新快照"))

    result = cycle.run_current_stock_research_cycle(
        raw_run_id="weekend-run", source_date="2026-12-24", b_adapter_terminal_path=None,
        b_adapter_terminal_sha256=None, data_root=data, canonical_output_root=tmp_path,
        release_root=tmp_path, repository_root=tmp_path, research_output_root=research,
        now_provider=lambda: datetime(2026, 12, 25, tzinfo=timezone.utc),
    )
    assert result["status"] == "skipped_same_inputs", result
    assert result["reason"] == "same_trading_day_price_scope_and_b_inputs_match_a_verified_completed_cycle"
    assert verified_calls == [None]
