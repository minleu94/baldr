"""H6d 週資料包在來源證據不足時的唯讀阻擋測試。"""
from __future__ import annotations

from datetime import date, timedelta
import hashlib
import json
from pathlib import Path
import sqlite3

import pytest

from scripts.scheduled.export_weekly_colab_bundle import inspect_sources, main


def _database(path: Path, later_dates: int) -> None:
    with sqlite3.connect(path) as connection:
        connection.execute('CREATE TABLE daily_prices ("日期" TEXT)')
        connection.execute('CREATE TABLE market_indices ("日期" TEXT)')
        connection.execute('CREATE TABLE fundamental_monthly_revenues (available_date TEXT)')
        start = date(2026, 1, 1)
        connection.executemany(
            'INSERT INTO market_indices VALUES (?)',
            [((start + timedelta(days=offset)).strftime("%Y%m%d"),) for offset in range(1, later_dates + 1)],
        )


def _snapshot(directory: Path, name: str, generated: str = "2026-01-01T22:00:00+08:00") -> None:
    directory.mkdir(exist_ok=True)
    (directory / name).write_text(json.dumps({
        "schema_version": "h6d-daily-screener.v1",
        "decision_date": "2026-01-01",
        "generated_at": generated,
        "selected_count": 1,
        "candidates": [{"stock_code": "2330"}],
    }), encoding="utf-8")


def test_dry_run_reads_database_and_snapshot_without_writing(tmp_path: Path, capsys) -> None:
    db = tmp_path / "twstock.db"
    snapshots = tmp_path / "snapshots"
    inbox = tmp_path / "inbox"
    _database(db, later_dates=20)
    _snapshot(snapshots, "h6d_one.json")
    before = hashlib.sha256(db.read_bytes()).hexdigest()

    result = main(["--dry-run", "--db-path", str(db), "--snapshots-dir", str(snapshots), "--inbox", str(inbox)])
    report = json.loads(capsys.readouterr().out)

    assert result == 0
    assert report["status"] == "blocked"
    assert report["database"]["opened_read_only"] is True
    assert report["database"]["query_only"] is True
    assert report["maturity_diagnostic_only"][0]["date_count_suggests_h20_mature"] is False
    assert "no_date_mature_h20_snapshots" in report["blockers"]
    assert report["writes_performed"] is False
    assert report["schedule_registered"] is False
    assert not inbox.exists()
    assert hashlib.sha256(db.read_bytes()).hexdigest() == before


def test_maturity_count_never_replaces_source_or_action_evidence(tmp_path: Path) -> None:
    db = tmp_path / "twstock.db"
    snapshots = tmp_path / "snapshots"
    _database(db, later_dates=21)
    _snapshot(snapshots, "h6d_one.json", generated="2026-01-02T10:00:00+08:00")

    report = inspect_sources(db, snapshots, tmp_path / "inbox")

    assert report["maturity_diagnostic_only"][0]["date_count_suggests_h20_mature"] is True
    assert report["maturity_diagnostic_only"][0]["snapshot_recorded_before_next_open"] is False
    assert report["ready_to_export"] is False
    assert "corporate_actions_and_tradability_not_closed" in report["blockers"]
    assert "price_and_market_row_availability_not_proven" in report["blockers"]


def test_ambiguous_snapshots_and_missing_database_stay_blocked(tmp_path: Path, capsys) -> None:
    snapshots = tmp_path / "snapshots"
    _snapshot(snapshots, "h6d_one.json")
    _snapshot(snapshots, "h6d_two.json")
    inbox = tmp_path / "inbox"

    result = main(["--db-path", str(tmp_path / "missing.db"), "--snapshots-dir", str(snapshots), "--inbox", str(inbox)])
    report = json.loads(capsys.readouterr().out)

    assert result == 2
    assert report["duplicate_decision_dates"] == ["2026-01-01"]
    assert "ambiguous_multiple_snapshots_per_decision_date" in report["blockers"]
    assert report["database"]["opened_read_only"] is False
    assert not inbox.exists()


def test_rejects_snapshot_without_generation_timezone(tmp_path: Path) -> None:
    db = tmp_path / "twstock.db"
    snapshots = tmp_path / "snapshots"
    _database(db, later_dates=21)
    _snapshot(snapshots, "h6d_bad.json", generated="2026-01-01T22:00:00")

    report = inspect_sources(db, snapshots, tmp_path / "inbox")

    assert report["snapshot_count"] == 0
    assert "input_inspection_errors" in report["blockers"]
    assert "no_valid_snapshots" in report["blockers"]


def test_same_day_close_signal_cannot_precede_market_close(tmp_path: Path) -> None:
    db = tmp_path / "twstock.db"
    snapshots = tmp_path / "snapshots"
    _database(db, later_dates=21)
    _snapshot(snapshots, "h6d_early.json", generated="2026-01-01T13:29:59+08:00")

    report = inspect_sources(db, snapshots, tmp_path / "inbox")

    assert report["maturity_diagnostic_only"][0]["snapshot_recorded_at_or_after_close"] is False
    assert "snapshot_generation_precedes_market_close" in report["blockers"]


def test_normal_entry_remains_blocked_even_when_date_count_is_mature(tmp_path: Path, capsys) -> None:
    db = tmp_path / "twstock.db"
    snapshots = tmp_path / "snapshots"
    inbox = tmp_path / "inbox"
    _database(db, later_dates=21)
    _snapshot(snapshots, "h6d_one.json")

    result = main(["--db-path", str(db), "--snapshots-dir", str(snapshots), "--inbox", str(inbox)])
    report = json.loads(capsys.readouterr().out)

    assert result == 2
    assert report["maturity_diagnostic_only"][0]["date_count_suggests_h20_mature"] is True
    assert report["writes_performed"] is False
    assert not inbox.exists()


def test_snapshot_at_next_open_is_too_late_for_that_open(tmp_path: Path) -> None:
    db = tmp_path / "twstock.db"
    snapshots = tmp_path / "snapshots"
    _database(db, later_dates=21)
    _snapshot(snapshots, "h6d_at_open.json", generated="2026-01-02T09:00:00+08:00")

    report = inspect_sources(db, snapshots, tmp_path / "inbox")

    assert report["maturity_diagnostic_only"][0]["snapshot_recorded_before_next_open"] is False
    assert "snapshot_generation_missed_next_open" in report["blockers"]


def test_sqlite_connection_is_read_only_even_before_query_only(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    db = tmp_path / "twstock.db"
    snapshots = tmp_path / "snapshots"
    _database(db, later_dates=1)
    _snapshot(snapshots, "h6d_one.json")
    real_connect = sqlite3.connect
    observed: list[bool] = []

    def checked_connect(database: str, **kwargs: object) -> sqlite3.Connection:
        assert "mode=ro" in database and kwargs.get("uri") is True
        connection = real_connect(database, uri=True, timeout=10)
        with pytest.raises(sqlite3.OperationalError):
            connection.execute("CREATE TABLE forbidden_write (value INTEGER)")
        observed.append(True)
        return connection

    monkeypatch.setattr(sqlite3, "connect", checked_connect)
    report = inspect_sources(db, snapshots, tmp_path / "inbox")
    assert observed == [True]
    assert report["database"]["query_only"] is True
