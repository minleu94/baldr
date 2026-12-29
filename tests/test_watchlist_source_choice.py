from datetime import date
from types import SimpleNamespace

import pytest

from ui_qt.views.watchlist.source_choice import format_saved_source_labels, validate_selected_source


def _source():
    return {"result_id": "run-a", "membership_status": "not_in_result",
            "decision_date": "2026-09-04", "data_date": "2026-09-03",
            "source_id": "origin", "source_snapshot_id": "snapshot",
            "source_snapshot_hash": "hash", "screening_reason": "條件排除"}


def _analysis(**changes):
    values = {"stock_code": "2330", "result_id": "run-a", "status": "not_in_result",
              "decision_date": "2026-09-04", "data_date": "2026-09-03",
              "source_id": "origin", "source_snapshot_id": "snapshot",
              "source_snapshot_hash": "hash", "reasons": "條件排除"}
    return SimpleNamespace(**(values | changes))


def test_excluded_same_stock_is_explicit_and_preserves_pinned_identity():
    source = _source()
    assert "明列未入選" in format_saved_source_labels([source])[0]
    identity, status = validate_selected_source("2330", "run-a", source, _analysis(), date(2026, 9, 5))
    assert status == "not_in_result"
    assert identity.result_id == "run-a" and identity.stock_code == "2330"
    assert identity.source_snapshot_id == "snapshot" and identity.decision_date == "2026-09-04"


@pytest.mark.parametrize("changes", [
    {"stock_code": "2317"}, {"result_id": "run-b"}, {"data_date": "2026-09-02"},
    {"source_snapshot_hash": "other"}, {"reasons": ""},
])
def test_mismatch_or_missing_exclusion_reason_never_returns_identity(changes):
    identity, _ = validate_selected_source("2330", "run-a", _source(), _analysis(**changes), date(2026, 9, 5))
    assert identity is None


def test_future_decision_date_is_rejected():
    identity, _ = validate_selected_source("2330", "run-a", _source(), _analysis(), date(2026, 9, 3))
    assert identity is None
