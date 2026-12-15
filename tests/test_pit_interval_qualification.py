from datetime import date
from types import SimpleNamespace
import sqlite3

import pytest

from ml_module.pit_interval_qualification import (
    QualificationInterval, append_interval, append_intervals, coverage, create_research_ledger, decision_mask, eligible, lookup_intervals,
)


def test_per_day_and_overlaps_fail_closed():
    record = SimpleNamespace(feature_id="flows.net", formal_training_eligible=True,
                             is_numeric_feature=True)
    day = date(2026, 1, 2)
    item = QualificationInterval("2330", "flows.net", day, day, "B", "source-v1", "verified")
    assert not eligible(record, [item], "2330", day, formal=True)
    assert not eligible(record, [item], "2330", day, formal=False)
    assert eligible(record, [item], "2330", day, formal=False, evidence_verified=lambda _: True)
    assert not eligible(record, [item], "2330", date(2026, 1, 3), formal=True)
    assert not eligible(record, [item, item], "2330", day, formal=True)
    proxy = QualificationInterval("2330", "flows.net", day, day, "C", "proxy-v1", "no vintage")
    assert not eligible(record, [proxy], "2330", day, formal=False)
    assert eligible(record, [proxy], "2330", day, formal=False, include_proxy=True)
    assert not eligible(record, [proxy], "2330", day, formal=True)
    observed = QualificationInterval("2330", "flows.net", day, day, "A", "source-v2", "verified")
    assert not eligible(record, [observed], "2330", day, formal=True)
    assert eligible(record, [observed], "2330", day, formal=True, evidence_verified=lambda _: True)
    assert not eligible(record, [observed], "2330", day, formal=True, evidence_verified=lambda _: False)
    with pytest.raises(ValueError, match="formal mode"):
        eligible(record, [observed], "2330", day, formal=True, include_proxy=True)
    record.formal_training_eligible = False
    assert not eligible(record, [item], "2330", day, formal=True)


def test_invalid_interval_is_rejected():
    with pytest.raises(ValueError):
        QualificationInterval("2330", "x.y", date(2026, 1, 2), date(2026, 1, 1), "A", "e", "r")


def test_ledger_roundtrip_rejects_overlap_and_preserves_first():
    with sqlite3.connect(":memory:") as db:
        create_research_ledger(db)
        item = QualificationInterval("2330", "flows.net", date(2026, 1, 1),
                                     date(2026, 1, 5), "B", "source", "verified")
        append_interval(db, item)
        with pytest.raises(ValueError, match="overlapping"):
            append_interval(db, item)
        assert lookup_intervals(db, "2330", "flows.net", date(2026, 1, 3)) == [item]
        assert lookup_intervals(db, "2330", "flows.net", date(2026, 1, 6)) == []


def test_batch_is_atomic_on_overlap():
    day = date(2026, 1, 2)
    item = QualificationInterval("2330", "flows.net", day, day, "C", "e", "proxy")
    with sqlite3.connect(":memory:") as db:
        create_research_ledger(db)
        with pytest.raises(ValueError, match="overlapping"):
            append_intervals(db, [item, item])
        assert lookup_intervals(db, "2330", "flows.net", day) == []


def test_ledger_refuses_existing_application_database():
    with sqlite3.connect(":memory:") as db:
        db.execute("CREATE TABLE daily_prices (symbol TEXT)")
        with pytest.raises(ValueError, match="dedicated database"):
            create_research_ledger(db)


def test_ledger_refuses_wrong_filename_and_attached_database(tmp_path):
    with sqlite3.connect(tmp_path / "twstock.db") as db:
        with pytest.raises(ValueError, match="dedicated database filename"):
            create_research_ledger(db)
    with sqlite3.connect(tmp_path / "pit_interval_qualification_ledger.sqlite") as db:
        with pytest.raises(ValueError, match="isolated task output"):
            create_research_ledger(db)
    with sqlite3.connect(":memory:") as db:
        db.execute("ATTACH DATABASE ':memory:' AS other")
        with pytest.raises(ValueError, match="attached databases"):
            create_research_ledger(db)
        item = QualificationInterval("2330", "flows.net", date(2026, 1, 1),
                                     date(2026, 1, 5), "B", "source", "verified")
        with pytest.raises(ValueError, match="attached databases"):
            append_interval(db, item)


def test_coverage_counts_missing_days_and_rejects_duplicates():
    record = SimpleNamespace(feature_id="flows.net", formal_training_eligible=True,
                             is_numeric_feature=True)
    first, second = date(2026, 1, 1), date(2026, 1, 2)
    with sqlite3.connect(":memory:") as db:
        create_research_ledger(db)
        append_interval(db, QualificationInterval("2330", "flows.net", first, first,
                                                  "C", "evidence", "proxy"))
        rows = [(record, "2330", first), (record, "2330", second)]
        assert coverage(db, rows) == {"flows.net:2026": {
            "observed": 2, "formal": 0, "research": 0, "unqualified": 2}}
        with pytest.raises(ValueError, match="duplicate"):
            coverage(db, rows + rows[:1])


def test_decision_mask_keeps_order_and_reasons():
    record = SimpleNamespace(feature_id="flows.net", formal_training_eligible=True, is_numeric_feature=True)
    day = date(2026, 1, 2)
    with sqlite3.connect(":memory:") as db:
        create_research_ledger(db)
        append_interval(db, QualificationInterval("2330", "flows.net", day, day, "C", "e", "proxy"))
        assert decision_mask(db, record, ["other", "2330"], day, formal=True) == (
            [0, 0], ["missing_interval", "ineligible_feature_or_tier"])
        assert decision_mask(db, record, ["other", "2330"], day, formal=False)[0] == [0, 0]
        assert decision_mask(db, record, ["other", "2330"], day, formal=False, include_proxy=True)[0] == [0, 1]


def test_a_and_b_labels_alone_do_not_grant_eligibility():
    record = SimpleNamespace(feature_id="flows.net", formal_training_eligible=True, is_numeric_feature=True)
    day = date(2026, 1, 2)
    with sqlite3.connect(":memory:") as db:
        create_research_ledger(db)
        append_intervals(db, [QualificationInterval("a", "flows.net", day, day, "A", "a-proof", "candidate"),
                              QualificationInterval("b", "flows.net", day, day, "B", "b-proof", "candidate")])
        assert decision_mask(db, record, ["a", "b"], day, formal=False)[0] == [0, 0]
        verify = lambda item: item.evidence_id == "a-proof"
        assert decision_mask(db, record, ["a", "b"], day, formal=False, evidence_verified=verify)[0] == [1, 0]
        assert decision_mask(db, record, ["a", "b"], day, formal=True, evidence_verified=verify)[0] == [1, 0]
