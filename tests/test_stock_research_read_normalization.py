from datetime import date

from app_module.stock_research_read_normalization import (
    _decimal, _freshness_from_evidence, _json_strings, _normalize_period,
)
from app_module.stock_research_report_dtos import ReportFreshness


def test_freshness_does_not_certify_future_data_or_missing_evidence():
    cutoff = date(2026, 9, 8)
    evidence = {"freshness_status": "current", "expected_period": "2026-09-09"}
    assert _freshness_from_evidence("2026-09-09", cutoff, evidence)[0] == ReportFreshness.UNKNOWN.value
    assert _freshness_from_evidence("2026-09-08", cutoff, None)[0] == ReportFreshness.UNKNOWN.value


def test_normalization_keeps_missing_nonfinite_and_json_semantics():
    assert _decimal("NaN") is None
    assert _decimal("") is None
    assert _normalize_period("20260908") == "2026-09-08"
    assert _json_strings('["a", "b"]') == ("a", "b")
    assert _json_strings("bad json") == ("bad json",)
