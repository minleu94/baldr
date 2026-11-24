from datetime import date
from decimal import Decimal
import sqlite3
from dataclasses import replace

import pytest

from app_module.screener_formal_monthly_quality import MonthlyQualityRequest, bind_formal_monthly_quality, monthly_quality_fact_identity, read_formal_monthly_index_quality, read_formal_monthly_quality
from app_module.screener_lens_projection import LensCandidate, LensResult, LensSourcePin, project_combined_lenses


def test_formal_quality_exact_version_availability_and_degraded_exclusion(tmp_path):
    path = tmp_path / "monthly.sqlite"
    with sqlite3.connect(path) as connection:
        connection.execute("CREATE TABLE fundamental_monthly_revenues (stock_code TEXT, period TEXT, source_version TEXT, quality TEXT, available_date TEXT, revenue TEXT, source TEXT)")
        connection.executemany("INSERT INTO fundamental_monthly_revenues VALUES (?, ?, ?, ?, ?, ?, ?)", [
            ("A", "2026-09", "db|snapshot=raw-a", "observed", "2026-10-05", "12", "mops.monthly_revenue_static_snapshot"),
            ("B", "2026-09", "db|snapshot=raw-b", "degraded", "2026-10-05", "13", "mops.monthly_revenue_static_snapshot"),
            ("C", "2026-09", "db|snapshot=raw-c", "observed", "2026-10-08", "14", "mops.monthly_revenue_static_snapshot"),
            ("D", "2026-09", "db|snapshot=other", "observed", "2026-10-05", "15", "mops.monthly_revenue_static_snapshot"),
            ("E", "2026-09", "db|snapshot=raw-e", "observed", "2026-10-05", "16", "mops.monthly_revenue_static_snapshot"),
            ("F", "2026-09", "mops-f22-revision", "observed", "2026-10-05", "17", "mops.monthly_revenue_f22_detail_revision"),
        ])
    requests = tuple(MonthlyQualityRequest(code, "2026-09", f"raw-{code.lower()}", Decimal(value))
                     for code, value in [("A", 12000), ("B", 13000), ("C", 14000), ("D", 15000), ("E", 17000), ("F", 17000)])
    snapshot = read_formal_monthly_quality(path, decision_date=date(2026, 10, 6), requests=requests)
    assert [(row.stock_code, row.state) for row in snapshot.rows] == [
        ("A", "observed"), ("B", "degraded"), ("C", "unknown"), ("D", "observed"), ("E", "unknown"), ("F", "observed")
    ]
    assert snapshot.rows[0].available_date == "2026-10-05"
    assert "獨立正式批次" in snapshot.rows[3].reason
    assert snapshot.rows[5].formal_source == "mops.monthly_revenue_f22_detail_revision"
    assert len(snapshot.identity_sha256) == 64
    before = path.read_bytes()
    calls = 0
    def cancel_after_one() -> None:
        nonlocal calls
        calls += 1
        if calls == 2:
            raise RuntimeError("cancelled during formal quality scan")
    with pytest.raises(RuntimeError, match="cancelled during formal quality scan"):
        read_formal_monthly_quality(path, decision_date=date(2026, 10, 6), requests=requests, check_cancel=cancel_after_one)
    assert path.read_bytes() == before
    with sqlite3.connect(path) as connection:
        connection.execute("UPDATE fundamental_monthly_revenues SET available_date=NULL, revenue='99' WHERE stock_code='B'")
        connection.execute("INSERT INTO fundamental_monthly_revenues VALUES (?, ?, ?, ?, ?, ?, ?)",
                           ("B", "2026-09", "other|snapshot=raw-b", "observed", "2026-10-05", "13", "mops.monthly_revenue_static_snapshot"))
        connection.execute("INSERT INTO fundamental_monthly_revenues VALUES (?, ?, ?, ?, ?, ?, ?)",
                           ("D", "2026-09", "third|snapshot=else", "observed", "2026-10-05", "17", "mops.monthly_revenue_static_snapshot"))
    ambiguous_degraded = read_formal_monthly_quality(path, decision_date=date(2026, 10, 6), requests=requests)
    assert ambiguous_degraded.rows[1].state == "degraded"
    assert ambiguous_degraded.rows[3].state == "unknown"
    assert ambiguous_degraded.identity_sha256 != snapshot.identity_sha256
    pin = LensSourcePin("來源", "same-pin", "2026-10-06", "2026-10-05")
    candidates = tuple(LensCandidate(item.stock_code, "match", revenue_fact_identity=monthly_quality_fact_identity(item)) for item in requests)
    result = LensResult("monthly", "月營收", "query", pin, candidates, len(candidates),
                        len(candidates), True, True, True, revenue_threshold_applied=True)
    combined = project_combined_lenses((bind_formal_monthly_quality(result, snapshot),))
    assert [row.stock_code for row in combined.candidates] == ["A", "D", "F"]
    assert combined.lens_counts == (("monthly", 3),)
    foreign = replace(candidates[0], revenue_fact_identity="different-source")
    with pytest.raises(ValueError, match="fact_identity_mismatch"):
        bind_formal_monthly_quality(replace(result, candidates=(foreign, *candidates[1:])), snapshot)


@pytest.mark.parametrize("version", [1, 2])
def test_complete_verified_monthly_index_binds_formal_quality(tmp_path, version):
    if version == 1:
        from tests.test_daily_market_monthly_revenue_yoy_index_v1 import _open_index
        session = _open_index(tmp_path / "source", codes=("2330", "9999"))
    else:
        from tests.test_daily_market_monthly_revenue_yoy_index_v2 import _open_index
        _, _, _, session = _open_index(tmp_path / "source", stock_codes=("2330", "9999"))
    try:
        with pytest.raises(ValueError, match="index_not_finished"):
            read_formal_monthly_index_quality(tmp_path / "missing.sqlite", session)
        session.load_batch(("2330", "9999"))
        index = session.finish()
        observed = next(entry.source_fact.current for entry in index.entries if entry.stock_code == "2330")
        assert observed is not None
        db_path = tmp_path / "formal.sqlite"
        with sqlite3.connect(db_path) as connection:
            connection.execute("CREATE TABLE fundamental_monthly_revenues (stock_code TEXT, period TEXT, source_version TEXT, quality TEXT, available_date TEXT, revenue TEXT, source TEXT)")
            connection.execute("INSERT INTO fundamental_monthly_revenues VALUES (?, ?, ?, ?, ?, ?, ?)",
                               (observed.stock_code, observed.period, "db|snapshot=" + observed.raw_source_version,
                                "observed", "2020-01-01", str(observed.revenue / Decimal(1000)), observed.source))
        snapshot = read_formal_monthly_index_quality(db_path, session)
        assert snapshot.source_index_identity_sha256 == index.index_identity_sha256
        assert [(row.stock_code, row.state) for row in snapshot.rows] == [("2330", "observed"), ("9999", "unknown")]
        with sqlite3.connect(db_path) as connection:
            connection.execute("UPDATE fundamental_monthly_revenues SET quality = 'degraded'")
        degraded = read_formal_monthly_index_quality(db_path, session)
        assert degraded.rows[0].state == "degraded"
        assert degraded.identity_sha256 != snapshot.identity_sha256
        assert degraded.source_index_identity_sha256 == snapshot.source_index_identity_sha256
    finally:
        session.close()
