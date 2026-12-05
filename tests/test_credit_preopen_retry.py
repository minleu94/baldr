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


def test_preopen_blocks_legacy_credit_fetch_for_missing_or_existing_rows(tmp_path: Path) -> None:
    data = tmp_path / "formal"
    data.mkdir()
    candidate = tmp_path / "candidate.sqlite"
    _db(candidate)
    calls = []

    def update(**kwargs):
        calls.append(kwargs)
        raise AssertionError("舊版歷史網頁擷取不得執行")

    arguments = dict(observed=datetime(2026, 11, 19, 23, 45, tzinfo=timezone.utc),
                     data_root=data, candidate_path=candidate, calendar=Calendar(), updater=update)
    first = _run_once(**arguments)
    assert first["status"] == "blocked" and first["target_session"] == "2026-11-19"
    assert first["reason"] == "legacy_credit_retry_disabled_use_forward_openapi_snapshot"
    assert first["formal_db_written"] is False and first["historical_pit"] is False
    with sqlite3.connect(candidate) as connection:
        connection.executemany("INSERT INTO credit_transactions VALUES (?,?)", [
            ("2026-11-19", "twse-official-MI_MARGN"),
            ("2026-11-19", "tpex-official-margin_bal"),
        ])
        connection.execute("INSERT INTO phase3c_backfill_checkpoints VALUES (?,?,?,?)", ("2026-11-19", "credit", "SUCCESS", 2))
    second = _run_once(**arguments)
    assert second["status"] == "blocked" and second["network_attempted"] is False
    assert second["reason"] == "legacy_credit_source_not_accepted"
    assert calls == []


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
