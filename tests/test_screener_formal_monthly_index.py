from contextlib import closing
from datetime import date, datetime
from zoneinfo import ZoneInfo
from decimal import Decimal
import sqlite3

import pytest

from app_module.screener_formal_monthly_index import (
    FormalMonthlyReadRequest,
    FormalMonthlyReadSession,
    open_formal_monthly_read_session,
    read_formal_monthly_yoy_snapshot,
)


def test_formal_index_uses_latest_available_period_and_excludes_degraded_or_ambiguous(tmp_path):
    path = tmp_path / "formal.sqlite"
    with sqlite3.connect(path) as connection:
        connection.execute("CREATE TABLE fundamental_monthly_revenues (stock_code TEXT, period TEXT, available_date TEXT, quality TEXT, revenue TEXT, source TEXT, source_version TEXT)")
        static = "mops.monthly_revenue_static_snapshot"
        f22 = "mops.monthly_revenue_f22_detail_revision"
        connection.executemany("INSERT INTO fundamental_monthly_revenues VALUES (?, ?, ?, ?, ?, ?, ?)", [
            ("A", "2026-10", "2026-11-24", "observed", "999", static, "future"),
            ("A", "2026-09", "2026-11-23", "observed", "120", static, "a-current"),
            ("A", "2025-09", "2025-10-15", "observed", "100", static, "a-prior"),
            ("B", "2026-10", "2026-11-20", "degraded", "130", static, "b-bad"),
            ("B", "2026-09", "2026-10-20", "observed", "120", static, "b-old"),
            ("C", "2026-09", "2026-11-20", "observed", "120", static, "c1"),
            ("C", "2026-09", "2026-11-20", "observed", "121", f22, "c2"),
            ("D", "2026-09", "2026-11-20", "observed", "120", static, "d-current"),
            ("D", "2025-09", "2025-10-15", "degraded", "100", static, "d-prior"),
            ("E", "2026-10", "2026-11-24", "observed", "999", static, "e-future"),
            ("F", "2026-10", "2026-11-20", "observed", "110", f22, "f-current"),
            ("F", "2025-10", "2025-11-20", "observed", "100", static, "f-prior"),
            ("G", "2026-09", "2026-11-20", "observed", "1", static, "g-current"),
            ("G", "2025-09", "2025-10-15", "observed", "0", static, "g-prior"),
            ("H", "2026-09", "2026-11-20", "observed", "12", "unproven.source", "h-current"),
        ])
    before = path.read_bytes()
    snapshot = read_formal_monthly_yoy_snapshot(path, decision_date=date(2026, 11, 23), stock_codes=tuple("HGFEDCBA"))
    assert path.read_bytes() == before
    facts = {fact.stock_code: fact for fact in snapshot.facts}
    assert [(code, facts[code].state) for code in sorted(facts)] == [
        ("A", "observed"), ("B", "degraded"), ("C", "unknown"), ("D", "degraded"),
        ("E", "unknown"), ("F", "observed"), ("G", "unknown"), ("H", "unknown"),
    ]
    assert snapshot.current_screening_partition() == (("A", "F", "G"), ("B", "D"), ("C", "E", "H"))
    assert snapshot.fact_for_stock("A") is facts["A"]
    assert snapshot.fact_for_stock("Z") is None
    assert facts["A"].current is not None and facts["A"].current.period == "2026-09"
    assert facts["A"].current.available_date == "2026-11-23"
    assert facts["A"].current.revenue_twd == Decimal("120000")
    assert facts["A"].growth_percent == Decimal("20")
    assert facts["F"].growth_percent == Decimal("10")
    assert snapshot.historical_pit_eligible is False
    approved = read_formal_monthly_yoy_snapshot(
        path, decision_date=date(2026, 11, 24), stock_codes=tuple("ABCDEFGH"),
        owner_cutoff_at=datetime(2026, 11, 24, 9, 0, tzinfo=ZoneInfo("Asia/Taipei")),
    )
    approved_facts = {fact.stock_code: fact for fact in approved.facts}
    assert approved.availability_basis == "owner_t_plus_one"
    assert approved.owner_cutoff_at == "2026-11-24T09:00:00+08:00"
    assert approved_facts["A"].current is not None and approved_facts["A"].current.period == "2026-10"
    assert approved_facts["B"].state == "degraded"
    assert approved.identity_sha256 != snapshot.identity_sha256
    again = read_formal_monthly_yoy_snapshot(path, decision_date=date(2026, 11, 23), stock_codes=tuple("ABCDEFGH"))
    assert again.identity_sha256 == snapshot.identity_sha256
    with sqlite3.connect(path) as connection:
        connection.execute("UPDATE fundamental_monthly_revenues SET revenue='125' WHERE source_version='a-current'")
    changed = read_formal_monthly_yoy_snapshot(path, decision_date=date(2026, 11, 23), stock_codes=tuple("ABCDEFGH"))
    assert changed.identity_sha256 != snapshot.identity_sha256
    assert changed.facts[0].growth_percent == Decimal("25")


def test_formal_index_honors_cancellation_and_rejects_duplicate_population(tmp_path):
    path = tmp_path / "formal.sqlite"
    with sqlite3.connect(path) as connection:
        connection.execute("CREATE TABLE fundamental_monthly_revenues (stock_code TEXT, period TEXT, available_date TEXT, quality TEXT, revenue TEXT, source TEXT, source_version TEXT)")
    def stop() -> None:
        raise RuntimeError("cancelled")
    with pytest.raises(RuntimeError, match="cancelled"):
        read_formal_monthly_yoy_snapshot(path, decision_date=date(2026, 11, 23), stock_codes=("A",), check_cancel=stop)
    with pytest.raises(ValueError, match="population|input"):
        read_formal_monthly_yoy_snapshot(path, decision_date=date(2026, 11, 23), stock_codes=("A", "A"))


def test_formal_read_session_pins_snapshot_and_closes_cleanly(tmp_path):
    path = tmp_path / "formal.sqlite"
    with closing(sqlite3.connect(path)) as writer, writer:
        assert writer.execute("PRAGMA journal_mode=WAL").fetchone()[0] == "wal"
        writer.execute("CREATE TABLE fundamental_monthly_revenues (stock_code TEXT, period TEXT, available_date TEXT, quality TEXT, revenue TEXT, source TEXT, source_version TEXT)")
        writer.execute("INSERT INTO fundamental_monthly_revenues VALUES (?, ?, ?, ?, ?, ?, ?)",
                       ("A", "2026-09", "2026-10-10", "observed", "100", "mops.monthly_revenue_static_snapshot", "v1"))
    with closing(sqlite3.connect(path)) as writer:
        writer.execute("BEGIN")
        with pytest.raises(ValueError, match="requires_read_only"):
            FormalMonthlyReadSession(writer)
    with open_formal_monthly_read_session(path) as session:
        first = session.read(decision_date=date(2026, 11, 23), stock_codes=("A",))
        with closing(sqlite3.connect(path)) as writer, writer:
            writer.execute("UPDATE fundamental_monthly_revenues SET quality='degraded' WHERE stock_code='A'")
        second = session.read(decision_date=date(2026, 11, 23), stock_codes=("A",))
        assert second.identity_sha256 == first.identity_sha256
        assert second.facts[0].current is not None and second.facts[0].current.state == "observed"
    with pytest.raises(ValueError, match="session_closed"):
        session.read(decision_date=date(2026, 11, 23), stock_codes=("A",))
    latest = read_formal_monthly_yoy_snapshot(path, decision_date=date(2026, 11, 23), stock_codes=("A",))
    assert latest.facts[0].state == "degraded"
    assert latest.identity_sha256 != first.identity_sha256


def test_batch_reuses_only_unchanged_asof_intervals_and_preserves_daily_identity(tmp_path, monkeypatch):
    path = tmp_path / "formal.sqlite"
    source = "mops.monthly_revenue_static_snapshot"
    with closing(sqlite3.connect(path)) as writer, writer:
        writer.execute("CREATE TABLE fundamental_monthly_revenues (stock_code TEXT, period TEXT, available_date TEXT, quality TEXT, revenue TEXT, source TEXT, source_version TEXT)")
        writer.executemany("INSERT INTO fundamental_monthly_revenues VALUES (?, ?, ?, ?, ?, ?, ?)", [
            ("A", "2026-09", "2026-11-20", "observed", "100", source, "v1"),
            ("A", "2026-10", "2026-11-24", "observed", "110", source, "v2"),
            ("A", "2026-11", "2026-11-24", "observed", "120", source, "invalid-early"),
        ])
    days = (20, 21, 23, 24, 25, 29, 30)
    requests = tuple(FormalMonthlyReadRequest(date(2026, 11, day), ("A",)) for day in days) + (
        FormalMonthlyReadRequest(date(2026, 11, 23), ("A",),
                                 datetime(2026, 11, 23, 9, 0, tzinfo=ZoneInfo("Asia/Taipei"))),
    )
    expected = tuple(read_formal_monthly_yoy_snapshot(path, decision_date=request.decision_date, stock_codes=("A",),
                                                     owner_cutoff_at=request.owner_cutoff_at)
                     for request in requests)
    from app_module import screener_formal_monthly_index as index
    original = index._read_formal_monthly_yoy_snapshot
    calls = []

    def instrumented(connection, **kwargs):
        calls.append(kwargs["decision_date"])
        return original(connection, **kwargs)

    monkeypatch.setattr(index, "_read_formal_monthly_yoy_snapshot", instrumented)
    with open_formal_monthly_read_session(path) as session:
        actual = session.read_many(requests)
    assert actual == expected
    assert calls == [date(2026, 11, 20), date(2026, 11, 24), date(2026, 11, 30)]
    assert actual[-2].facts[0].current is not None and actual[-2].facts[0].current.state == "unknown"
    assert actual[-1].facts == actual[2].facts
    assert actual[-1].identity_sha256 != actual[2].identity_sha256
    assert len({snapshot.identity_sha256 for snapshot in actual}) == len(requests)
