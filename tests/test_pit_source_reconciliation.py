from datetime import datetime, timedelta, timezone

import pytest

from ml_module.pit_source_reconciliation import SourceObservation, reconcile


def test_source_conflicts_and_future_revisions():
    now = datetime(2026, 1, 5, tzinfo=timezone.utc)
    first = SourceObservation("2330", "2026-01-02", 100, "v1", now, "receipt")
    future = SourceObservation("2330", "2026-01-02", 200, "v2", now + timedelta(days=1), "receipt2")
    assert reconcile([first, future], now) == (100, "observed")
    assert reconcile([first, future], now + timedelta(days=2)) == (None, "source_conflict")
    assert reconcile([future], now) == (None, "availability_unproven")
    assert reconcile([], now) == (None, "missing")
    with pytest.raises(ValueError):
        reconcile([first], datetime(2026, 1, 5))


def test_future_event_and_premature_timestamp_are_not_admitted():
    now = datetime(2026, 1, 5, tzinfo=timezone.utc)
    premature = SourceObservation("2330", "2026-01-06", 100, "v1", now, "receipt")
    assert reconcile([premature], now) == (None, "availability_unproven")
    assert reconcile([premature], now + timedelta(days=2)) == (None, "availability_unproven")
