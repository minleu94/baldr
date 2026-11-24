from datetime import date, datetime
from zoneinfo import ZoneInfo
from decimal import Decimal
import sqlite3

import pytest

from app_module.screener_formal_monthly_index import read_formal_monthly_yoy_snapshot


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
