import sqlite3
from datetime import datetime, timezone
from types import SimpleNamespace

from ml_module.pit_interval_qualification import create_research_ledger, decision_mask
from ml_module.pit_reconciliation_ledger import record_reconciliation
from ml_module.pit_source_reconciliation import SourceObservation


def test_reconciliation_records_research_only_and_missing_reason():
    now = datetime(2026, 1, 5, tzinfo=timezone.utc)
    record = SimpleNamespace(feature_id="flows.net", formal_training_eligible=True, is_numeric_feature=True)
    with sqlite3.connect(":memory:") as db:
        create_research_ledger(db)
        row = SourceObservation("2330", "2026-01-02", 100, "v1", now, "receipt")
        assert record_reconciliation(db, feature_id="flows.net", symbol="2330", decision_at=now, observations=[row]) == (100, "observed")
        assert record_reconciliation(db, feature_id="flows.net", symbol="2454", decision_at=now, observations=[]) == (None, "missing")
        assert decision_mask(db, record, ["2330", "2454"], now.date(), formal=False)[0] == [0, 0]
        assert decision_mask(db, record, ["2330", "2454"], now.date(), formal=False, include_proxy=True)[0] == [1, 0]
        assert decision_mask(db, record, ["2330", "2454"], now.date(), formal=True)[0] == [0, 0]
