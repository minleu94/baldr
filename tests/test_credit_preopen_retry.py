"""信用交易盤前補試只允許已驗前一 session 與 candidate 資料庫。"""
from datetime import datetime, timezone
from pathlib import Path
import sqlite3

import pytest

from scripts.scheduled.run_credit_preopen_retry import _run_once


class Calendar:
    def get_recent_official_trading_days(self, reference, count, **kwargs):
        assert kwargs == {"include_reference": False, "allow_online_probe": False}
        return [{"date_str": "2026-11-19", "is_trading_day": True}]


def _db(path: Path) -> None:
    with sqlite3.connect(path) as connection:
        connection.execute("CREATE TABLE credit_transactions (decision_date TEXT, source_version TEXT)")
        connection.execute("CREATE TABLE phase3c_backfill_checkpoints (decision_date TEXT, source TEXT, status TEXT, row_count INTEGER)")


def test_preopen_retries_previous_session_and_skips_when_complete(tmp_path: Path) -> None:
    data = tmp_path / "formal"
    data.mkdir()
    candidate = tmp_path / "candidate.sqlite"
    _db(candidate)
    calls = []

    def update(**kwargs):
        calls.append(kwargs)
        with sqlite3.connect(candidate) as connection:
            connection.executemany("INSERT INTO credit_transactions VALUES (?,?)", [
                ("2026-11-19", "twse-official-MI_MARGN"),
                ("2026-11-19", "tpex-official-margin_bal"),
            ])
            connection.execute("INSERT INTO phase3c_backfill_checkpoints VALUES (?,?,?,?)", ("2026-11-19", "credit", "SUCCESS", 2))
        return {"success": True, "summary": {"source": "credit"}}

    arguments = dict(observed=datetime(2026, 11, 19, 23, 45, tzinfo=timezone.utc),
                     data_root=data, candidate_path=candidate, calendar=Calendar(), updater=update)
    first = _run_once(**arguments)
    assert first["status"] == "captured" and first["target_session"] == "2026-11-19"
    assert calls[0]["sources"] == ("credit",) and calls[0]["dry_run"] is False
    assert calls[0]["start_date"] == calls[0]["end_date"] == "2026-11-19"
    assert first["formal_db_written"] is False and first["historical_pit"] is False
    second = _run_once(**arguments)
    assert second["status"] == "already_current" and second["network_attempted"] is False
    assert len(calls) == 1


def test_preopen_cannot_treat_partial_or_formal_db_as_success(tmp_path: Path) -> None:
    data = tmp_path / "formal"
    data.mkdir()
    candidate = tmp_path / "candidate.sqlite"
    _db(candidate)
    with sqlite3.connect(candidate) as connection:
        connection.execute("INSERT INTO credit_transactions VALUES (?,?)", ("2026-11-19", "twse-official-MI_MARGN"))
        connection.execute("INSERT INTO phase3c_backfill_checkpoints VALUES (?,?,?,?)", ("2026-11-19", "credit", "SUCCESS", 1))
    result = _run_once(observed=datetime(2026, 11, 19, 23, 45, tzinfo=timezone.utc),
                       data_root=data, candidate_path=candidate, calendar=Calendar(),
                       updater=lambda **kwargs: {"success": True})
    assert result["status"] == "blocked"
    formal_db = data / "sqlite" / "twstock.db"
    formal_db.parent.mkdir()
    _db(formal_db)
    with pytest.raises(ValueError):
        _run_once(observed=datetime(2026, 11, 19, 23, 45, tzinfo=timezone.utc),
                  data_root=data, candidate_path=formal_db, calendar=Calendar(),
                  updater=lambda **kwargs: {"success": True})
