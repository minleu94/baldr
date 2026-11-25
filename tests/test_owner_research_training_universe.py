from contextlib import closing, contextmanager
from dataclasses import replace
from datetime import date, datetime
import json
import sqlite3
from zoneinfo import ZoneInfo

import pytest

from app_module.owner_research_training_universe import (
    OwnerResearchTrainingCohort,
    read_owner_research_training_universe,
    read_owner_research_training_universes,
)


class _Calendar:
    @contextmanager
    def read_operation(self, *, allow_online_probe):
        yield self

    def is_official_trading_day(self, day):
        return (day in {date(2026, 10, 2), date(2026, 10, 6)}), "test"


def _database(path):
    source = "mops.monthly_revenue_static_snapshot"
    with sqlite3.connect(path) as connection:
        connection.execute(
            "CREATE TABLE fundamental_monthly_revenues (stock_code TEXT, period TEXT, "
            "available_date TEXT, quality TEXT, revenue TEXT, source TEXT, source_version TEXT)"
        )
        connection.executemany("INSERT INTO fundamental_monthly_revenues VALUES (?, ?, ?, ?, ?, ?, ?)", [
            ("1000", "2026-09", "2026-10-06", "observed", "120", source, "current-a"),
            ("1000", "2025-09", "2025-10-10", "observed", "100", source, "prior-a"),
            ("1001", "2026-09", "2026-10-06", "observed", "200", source, "current-b"),
            ("1002", "2026-09", "2026-10-05", "degraded", "300", source, "bad-current"),
            ("1003", "2026-09", "2026-10-07", "observed", "400", source, "future"),
            ("1004", "2026-09", "2026-10-05", "observed", "500", source, "current-e"),
            ("1004", "2025-09", "2025-10-10", "degraded", "400", source, "bad-prior"),
        ])


def test_owner_universe_gates_before_teacher_and_preserves_its_exact_source(tmp_path):
    path = tmp_path / "formal.sqlite"
    _database(path)
    before = path.read_bytes()
    candidates = ("1004", "1002", "1001", "1000", "1003")
    now = datetime(2026, 10, 6, 9, 0, tzinfo=ZoneInfo("Asia/Taipei"))
    universe = read_owner_research_training_universe(
        path, data_date=date(2026, 10, 2), calendar=_Calendar(),
        observed_at=now, stock_codes=candidates,
    )
    assert path.read_bytes() == before
    assert universe.approval.decision_at == now
    assert datetime.fromisoformat(universe.batch_read_started_at) <= datetime.fromisoformat(universe.batch_read_finished_at)
    assert datetime.fromisoformat(universe.batch_read_finished_at) > universe.approval.decision_at
    trace = json.loads(universe.calendar_trace_json)
    assert [row["date"] for row in trace] == ["2026-10-02", "2026-10-03", "2026-10-04", "2026-10-05", "2026-10-06"]
    assert [row["is_trading_day"] for row in trace] == [True, False, False, False, True]
    assert universe.eligible_codes == ("1000", "1001")
    assert universe.degraded_codes == ("1002", "1004")
    assert universe.unknown_codes == ("1003",)
    assert universe.select_candidate_codes(candidates) == ("1001", "1000")
    assert universe.monthly_snapshot.historical_pit_eligible is False
    with pytest.raises(ValueError, match="population_mismatch"):
        universe.select_candidate_codes(("1000", "1001"))
    with pytest.raises(ValueError, match="partition_mismatch"):
        replace(universe, eligible_codes=("1000", "1002")).validate()
    yoy = read_owner_research_training_universe(
        path, data_date=date(2026, 10, 2), calendar=_Calendar(),
        observed_at=now, stock_codes=candidates, mode="observed_yoy",
    )
    assert yoy.eligible_codes == ("1000",)
    assert yoy.unknown_codes == ("1001", "1003")
    assert yoy.identity_sha256 != universe.identity_sha256
    with sqlite3.connect(path) as connection:
        connection.execute("UPDATE fundamental_monthly_revenues SET quality='degraded' WHERE source_version='current-a'")
    changed = read_owner_research_training_universe(
        path, data_date=date(2026, 10, 2), calendar=_Calendar(),
        observed_at=now, stock_codes=candidates,
    )
    assert changed.identity_sha256 != universe.identity_sha256
    assert changed.eligible_codes == ("1001",)
    assert universe.select_candidate_codes(candidates) == ("1001", "1000")


def test_owner_training_universe_rejects_early_cutoff_or_ambiguous_scope(tmp_path):
    path = tmp_path / "formal.sqlite"
    _database(path)
    with pytest.raises(ValueError, match="not_yet_available"):
        read_owner_research_training_universe(
            path, data_date=date(2026, 10, 2), calendar=_Calendar(),
            observed_at=datetime(2026, 10, 6, 8, 59, tzinfo=ZoneInfo("Asia/Taipei")),
            stock_codes=("1000",),
        )
    with pytest.raises(ValueError, match="population_invalid"):
        read_owner_research_training_universe(
            path, data_date=date(2026, 10, 2), calendar=_Calendar(),
            observed_at=datetime(2026, 10, 6, 9, 0, tzinfo=ZoneInfo("Asia/Taipei")),
            stock_codes=("1000", "1000"),
        )


def test_training_batch_pins_source_across_dates_even_if_database_changes(tmp_path, monkeypatch):
    path = tmp_path / "formal.sqlite"
    _database(path)
    with closing(sqlite3.connect(path)) as writer, writer:
        assert writer.execute("PRAGMA journal_mode=WAL").fetchone()[0] == "wal"
        writer.execute("INSERT INTO fundamental_monthly_revenues VALUES (?, ?, ?, ?, ?, ?, ?)",
                       ("1000", "2026-09", "2026-10-07", "observed", "120",
                        "mops.monthly_revenue_static_snapshot", "current-next-day"))

    class BusinessDays:
        @contextmanager
        def read_operation(self, *, allow_online_probe):
            yield self

        def is_official_trading_day(self, day):
            return day.weekday() < 5, "fixture"

    from app_module import screener_formal_monthly_index as index
    original = index._read_formal_monthly_yoy_snapshot
    calls = []

    def update_after_first_read(connection, **kwargs):
        result = original(connection, **kwargs)
        calls.append(kwargs["decision_date"])
        if len(calls) == 1:
            with closing(sqlite3.connect(path)) as writer, writer:
                writer.execute("UPDATE fundamental_monthly_revenues SET quality='degraded' WHERE stock_code='1000' AND period='2026-09'")
        return result

    monkeypatch.setattr(index, "_read_formal_monthly_yoy_snapshot", update_after_first_read)
    cohorts = (OwnerResearchTrainingCohort(date(2026, 10, 5), ("1000",)),
               OwnerResearchTrainingCohort(date(2026, 10, 6), ("1000",)))
    universes = read_owner_research_training_universes(
        path, cohorts=cohorts, calendar=BusinessDays(),
        observed_at=datetime(2026, 10, 7, 9, 0, tzinfo=ZoneInfo("Asia/Taipei")),
    )
    assert len(calls) == 2
    assert all(universe.eligible_codes == ("1000",) for universe in universes)
    assert universes[0].batch_identity_sha256 == universes[1].batch_identity_sha256
    assert universes[0].batch_read_started_at == universes[1].batch_read_started_at
    assert universes[0].batch_read_finished_at == universes[1].batch_read_finished_at
    latest = read_owner_research_training_universe(
        path, data_date=date(2026, 10, 6), calendar=BusinessDays(),
        observed_at=datetime(2026, 10, 7, 9, 0, tzinfo=ZoneInfo("Asia/Taipei")),
        stock_codes=("1000",),
    )
    assert latest.degraded_codes == ("1000",)
    assert latest.batch_identity_sha256 != universes[1].batch_identity_sha256
