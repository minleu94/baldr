"""每日快照排程的日期、Quick、寫入邊界與重跑回歸。"""
from datetime import date, datetime
from pathlib import Path
import json
import sqlite3
from types import SimpleNamespace
from zoneinfo import ZoneInfo

import pytest

from app_module.decision_desk_snapshot_repository import DecisionDeskSnapshotRepository
from scripts.scheduled import run_scheduled_decision_snapshot_only as task
from tests.test_decision_desk_snapshot_repository import _snapshot


@pytest.fixture
def setup(tmp_path, monkeypatch):
    db_path = tmp_path / "market.db"
    output = tmp_path / "output"
    status = output / "scheduled" / "data_update_quick" / "latest_status.json"
    status.parent.mkdir(parents=True)
    now = datetime(2026, 6, 30, 22, 30, tzinfo=ZoneInfo("Asia/Taipei"))
    config = SimpleNamespace(data_root=tmp_path, output_root=output, db_file=db_path)
    with sqlite3.connect(db_path) as db:
        db.execute("CREATE TABLE market_indices (日期 TEXT, 指數名稱 TEXT, 收盤指數 INTEGER)")
        db.execute("INSERT INTO market_indices VALUES ('20260630','TAIEX',20000)")
        db.execute("CREATE TABLE daily_prices (日期 TEXT, 收盤價 INTEGER)")
        db.execute("INSERT INTO daily_prices VALUES ('20260630',100)")
        db.execute("CREATE TABLE evidence_events (event_id TEXT)")
        db.execute("INSERT INTO evidence_events VALUES ('untouched')")
    DecisionDeskSnapshotRepository(config)
    status.write_text(json.dumps({
        "task": "baldr-data-update-quick-daily", "status": "passed_with_warnings",
        "end_date": "2026-06-30", "completed_at": now.replace(hour=20).isoformat(),
        "data_root": str(tmp_path), "output_root": str(output), "run_id": "fixture-quick",
    }), encoding="utf-8")
    monkeypatch.setattr(task, "OfficialTradingCalendar", lambda **_: SimpleNamespace(
        is_official_trading_day=lambda day: (True, "fixture"),
    ))
    monkeypatch.setattr(task, "wait_for_scheduled_writer_reservation", lambda **_: SimpleNamespace(
        reservation=object(), receipt={"status": "acquired"},
    ))
    monkeypatch.setattr(task, "release_heavy_chain_reservation", lambda _: None)
    monkeypatch.setattr(task, "build_service_backed_decision_desk_snapshot_builder", lambda *_args, **_kwargs:
                        SimpleNamespace(build_snapshot=lambda day: _snapshot(as_of=day)))
    return config, status, now


def test_snapshot_only_save_and_idempotence(setup):
    config, _, now = setup
    preview = task.run(config, confirm=False, clock=lambda: now)
    assert preview["status"] == "ready_preview"
    reader = DecisionDeskSnapshotRepository(config, read_only=True)
    assert reader.list_snapshots() == []
    saved = task.run(config, confirm=True, clock=lambda: now)
    assert saved["status"] == "saved" and saved["saved"]
    assert saved["research_only"] and not saved["writes_evidence_events"]
    row = reader.get_snapshot(saved["snapshot_id"])
    ctx = row.metadata_json["capture_context"]
    assert ctx["capture_mode"] == "scheduled_snapshot_research"
    assert not ctx["preopen_authority"] and not ctx["natural_authority"]
    assert task.run(config, confirm=True, clock=lambda: now)["status"] == "skipped_existing"
    assert len(reader.list_snapshots()) == 1
    with sqlite3.connect(config.db_file) as db:
        assert db.execute("SELECT event_id FROM evidence_events").fetchall() == [("untouched",)]


def test_snapshot_only_rejects_stale_quick_and_morning(setup):
    config, status, now = setup
    raw = json.loads(status.read_text(encoding="utf-8"))
    raw["end_date"] = "2026-06-29"
    status.write_text(json.dumps(raw), encoding="utf-8")
    with pytest.raises(ValueError, match="Quick"):
        task.run(config, confirm=True, clock=lambda: now)
    assert task.run(config, confirm=True, clock=lambda: now.replace(hour=9))["status"] == "blocked_before_close"
    assert DecisionDeskSnapshotRepository(config, read_only=True).list_snapshots() == []


def test_snapshot_only_holiday_or_unknown_calendar_skips_writes(setup, monkeypatch):
    config, _, now = setup
    for decision, expected in ((False, "skipped_non_trading_day"), (None, "blocked_calendar_unknown")):
        monkeypatch.setattr(task, "OfficialTradingCalendar", lambda **_: SimpleNamespace(
            is_official_trading_day=lambda day: (decision, "fixture"),
        ))
        assert task.run(config, confirm=True, clock=lambda: now)["status"] == expected
    assert DecisionDeskSnapshotRepository(config, read_only=True).list_snapshots() == []
