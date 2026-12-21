from __future__ import annotations

import hashlib
from pathlib import Path
import sqlite3
import pytest

from data_module.prospective_ledger_continuity import (
    HistoricalBackfillForbiddenError,
    LedgerSessionGap,
    ProspectiveLedgerContinuityError,
    ProspectiveLedgerContinuityTracker,
    inventory_ledger_session_gaps,
    inventory_ledger_session_gaps_from_sqlite,
)


def test_inventory_ledger_session_gaps_detects_exact_boundaries_and_excludes_closures() -> None:
    # 模擬 GATE_7_ASTRA_HANDOFF 第 112 行結構：9/14 -> 9/18 缺 9/15、16、17，
    # 且 10/23 為官方臨時休市日（不在 official_trading_dates 中），不應計為缺口。
    official_days = [
        "2026-09-09",
        "2026-09-10",
        "2026-09-11",
        "2026-09-14",
        "2026-09-15",
        "2026-09-16",
        "2026-09-17",
        "2026-09-18",
        "2026-10-22",
        # 2026-10-23 官方臨時休市，排除
        "2026-10-26",
        "2026-12-02",
        "2026-12-03",
        "2026-12-04",
    ]
    snapshot_days = [
        "2026-09-09",
        "2026-09-10",
        "2026-09-11",
        "2026-09-14",
        "2026-09-18",
        "2026-10-22",
        "2026-10-26",
        "2026-12-02",
        "2026-12-04",
    ]

    result = inventory_ledger_session_gaps(snapshot_days, official_days)
    assert result.continuity_intact is False
    assert result.window_start == "2026-09-09"
    assert result.window_end == "2026-12-04"
    assert result.snapshot_count == 9
    assert result.official_trading_days_in_window == 13
    assert result.missing_count == 4
    assert result.first_gap_date == "2026-09-15"
    assert result.last_gap_date == "2026-12-03"
    assert result.gaps == (
        LedgerSessionGap(
            missing_date="2026-09-15",
            prev_snapshot_date="2026-09-14",
            next_snapshot_date="2026-09-18",
            boundary_span=3,
        ),
        LedgerSessionGap(
            missing_date="2026-09-16",
            prev_snapshot_date="2026-09-14",
            next_snapshot_date="2026-09-18",
            boundary_span=3,
        ),
        LedgerSessionGap(
            missing_date="2026-09-17",
            prev_snapshot_date="2026-09-14",
            next_snapshot_date="2026-09-18",
            boundary_span=3,
        ),
        LedgerSessionGap(
            missing_date="2026-12-03",
            prev_snapshot_date="2026-12-02",
            next_snapshot_date="2026-12-04",
            boundary_span=1,
        ),
    )


def test_inventory_ledger_session_gaps_intact_when_complete() -> None:
    official_days = ["2026-12-21", "2026-12-22", "2026-12-23", "2026-12-24"]
    result = inventory_ledger_session_gaps(official_days, official_days)
    assert result.continuity_intact is True
    assert result.missing_count == 0
    assert result.first_gap_date is None
    assert result.last_gap_date is None
    assert result.gaps == ()


def test_inventory_ledger_session_gaps_from_sqlite_readonly(tmp_path: Path) -> None:
    db_path = tmp_path / "paper_state.sqlite"
    conn = sqlite3.connect(str(db_path))
    try:
        conn.execute(
            "CREATE TABLE paper_portfolio_snapshots ("
            "snapshot_id TEXT PRIMARY KEY, portfolio_id TEXT, decision_date TEXT)"
        )
        conn.executemany(
            "INSERT INTO paper_portfolio_snapshots VALUES (?, ?, ?)",
            [
                ("s1", "paper-main", "2026-12-21"),
                ("s2", "paper-main", "2026-12-23"),
                ("s3", "other-portfolio", "2026-12-22"),
            ],
        )
        conn.commit()
    finally:
        conn.close()

    before_sha = hashlib.sha256(db_path.read_bytes()).hexdigest()
    result = inventory_ledger_session_gaps_from_sqlite(
        db_path,
        ["2026-12-21", "2026-12-22", "2026-12-23"],
        portfolio_id="paper-main",
    )
    after_sha = hashlib.sha256(db_path.read_bytes()).hexdigest()

    assert before_sha == after_sha
    assert result.continuity_intact is False
    assert result.missing_count == 1
    assert result.gaps[0].missing_date == "2026-12-22"
    assert result.gaps[0].boundary_span == 1


def test_prospective_tracker_continuous_and_idempotent() -> None:
    official_days = ["2026-12-21", "2026-12-22", "2026-12-23", "2026-12-24"]
    tracker = ProspectiveLedgerContinuityTracker(
        start_date="2026-12-21",
        official_trading_dates=official_days,
    )

    st1 = tracker.record_session_boundary("2026-12-21", boundary_hash="sha256:aaa")
    assert st1.status == "continuous"
    assert st1.continuity_broken is False
    assert st1.next_expected_date == "2026-12-22"
    assert st1.historical_backfill_allowed is False

    # 同日同雜湊重送維持冪等
    st1_dup = tracker.record_session_boundary("2026-12-21", boundary_hash="sha256:aaa")
    assert st1_dup == st1

    st2 = tracker.record_session_boundary("2026-12-22", boundary_hash="sha256:bbb")
    assert st2.status == "continuous"
    assert st2.recorded_count == 2
    assert st2.next_expected_date == "2026-12-23"


def test_prospective_tracker_marks_broken_on_gap_and_forbids_backfill() -> None:
    official_days = ["2026-12-21", "2026-12-22", "2026-12-23", "2026-12-24"]
    tracker = ProspectiveLedgerContinuityTracker(
        start_date="2026-12-21",
        official_trading_dates=official_days,
    )

    tracker.record_session_boundary("2026-12-21", boundary_hash="sha256:aaa")
    # 跳過 2026-12-22，直接登錄 2026-12-23 -> 立即標記 continuity_broken
    broken_status = tracker.record_session_boundary("2026-12-23", boundary_hash="sha256:ccc")
    assert broken_status.continuity_broken is True
    assert broken_status.status == "continuity_broken"
    assert broken_status.missing_dates == ("2026-12-22",)
    assert broken_status.historical_backfill_allowed is False

    # 嘗試回填遺漏日 2026-12-22 -> 必須禁止
    with pytest.raises(HistoricalBackfillForbiddenError):
        tracker.record_session_boundary("2026-12-22", boundary_hash="sha256:bbb")

    # 嘗試回填早於 start_date 之日期 -> 必須禁止
    with pytest.raises(HistoricalBackfillForbiddenError):
        tracker.record_session_boundary("2026-12-18", boundary_hash="sha256:old")

    # 嘗試以不同雜湊覆寫已登錄邊界 -> 必須禁止
    with pytest.raises(HistoricalBackfillForbiddenError):
        tracker.record_session_boundary("2026-12-23", boundary_hash="sha256:tampered")


def test_prospective_tracker_check_as_of_and_invalid_start_date() -> None:
    official_days = ["2026-12-21", "2026-12-22", "2026-12-23"]
    with pytest.raises(ProspectiveLedgerContinuityError):
        ProspectiveLedgerContinuityTracker(
            start_date="2026-12-20",  # 非官方開市日
            official_trading_dates=official_days,
        )

    tracker = ProspectiveLedgerContinuityTracker(
        start_date="2026-12-21",
        official_trading_dates=official_days,
    )
    tracker.record_session_boundary("2026-12-21", boundary_hash="sha256:d1")
    overdue = tracker.check_as_of("2026-12-23")
    assert overdue.continuity_broken is True
    assert overdue.missing_dates == ("2026-12-22", "2026-12-23")
