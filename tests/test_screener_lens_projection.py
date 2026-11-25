"""跨組合彙整的來源、時間、計數與未知狀態防線。"""

from dataclasses import replace

import pytest

from app_module.screener_lens_projection import (
    LensCandidate,
    LensProjectionError,
    LensResult,
    LensSourcePin,
    project_combined_lenses,
)


@pytest.fixture
def pin() -> LensSourcePin:
    return LensSourcePin("source", "snapshot-sha", "2026-11-20", "2026-11-19")


def _result(pin: LensSourcePin, lens_id: str, *rows: LensCandidate) -> LensResult:
    return LensResult(lens_id, f"組合 {lens_id}", f"query-{lens_id}", pin, rows, len(rows),
                      sum(row.truth == "match" for row in rows), True, True, True)


def test_union_deduplicates_and_does_not_treat_unknown_as_match(pin: LensSourcePin) -> None:
    first = _result(pin, "a", LensCandidate("2330", "match"), LensCandidate("2317", "unknown"), LensCandidate("1101", "match"))
    second = _result(pin, "b", LensCandidate("2330", "match"), LensCandidate("2317", "match"), LensCandidate("1101", "not_evaluated"))
    combined = project_combined_lenses((first, second))
    assert combined.revenue_quality_checked_for_matches is False
    assert combined.lens_counts == (("a", 2), ("b", 2))
    assert [(row.stock_code, row.hit_count, row.lens_total) for row in combined.candidates] == [
        ("2330", 2, 2), ("1101", 1, 2), ("2317", 1, 2),
    ]
    assert combined.candidates[0].lens_ids == ("a", "b")
    assert combined.candidates[0].lens_names == ("組合 a", "組合 b")
    assert combined.candidates[1].unknown_lens_names == ("組合 b",)
    assert combined.candidates[2].unknown_lens_names == ("組合 a",)


@pytest.mark.parametrize("change", [
    {"source_key": "other"}, {"identity": "other"}, {"decision_date": "2026-11-21"}, {"data_date": "2026-11-18"},
])
def test_union_rejects_mixed_source_or_dates(pin: LensSourcePin, change: dict[str, str]) -> None:
    with pytest.raises(LensProjectionError, match="source_or_dates_mismatch"):
        project_combined_lenses((_result(pin, "a"), _result(replace(pin, **change), "b")))


@pytest.mark.parametrize("change,reason", [
    ({"complete": False}, "incomplete"),
    ({"source_verified": False}, "source_unverified"),
    ({"availability_verified": False}, "availability_unverified"),
])
def test_rejects_incomplete_unverified_or_time_unknown_results(
    pin: LensSourcePin, change: dict[str, bool], reason: str,
) -> None:
    with pytest.raises(LensProjectionError, match=reason):
        project_combined_lenses((replace(_result(pin, "a"), **change),))


def test_revenue_degraded_excluded_and_late_or_unknown_availability_rejected(pin: LensSourcePin) -> None:
    base = replace(_result(pin, "a", LensCandidate("2330", "match", "observed", "2026-11-19"), LensCandidate("2317", "match", "degraded")), revenue_threshold_applied=True)
    projection = project_combined_lenses((base,))
    assert projection.revenue_quality_checked_for_matches is True
    assert projection.lens_counts == (("a", 1),)
    assert [row.stock_code for row in projection.candidates] == ["2330"]
    unchecked = _result(pin, "b", LensCandidate("2330", "match"), LensCandidate("2317", "no_match"))
    assert project_combined_lenses((base, unchecked)).revenue_quality_checked_for_matches is False
    for candidate in (
        LensCandidate("2330", "match", "observed", "2026-11-21"),
        LensCandidate("2330", "match", "observed"),
        LensCandidate("2330", "match", "unknown", "2026-11-19"),
    ):
        with pytest.raises(LensProjectionError, match="revenue:"):
            project_combined_lenses((replace(base, candidates=(candidate,), expected_candidate_count=1,
                                             expected_match_count=1),))


def test_duplicate_lenses_or_stocks_rejected_and_empty_result_is_zero(pin: LensSourcePin) -> None:
    with pytest.raises(LensProjectionError, match="duplicate_stock"):
        _result(pin, "a", LensCandidate("2330", "match"), LensCandidate("2330", "unknown"))
    with pytest.raises(LensProjectionError, match="duplicate_lens"):
        project_combined_lenses((_result(pin, "a"), _result(pin, "a")))
    empty = project_combined_lenses((_result(pin, "a"),))
    assert empty.lens_counts == (("a", 0),)
    assert empty.candidates == ()


def test_degraded_stock_cannot_reenter_via_another_matching_lens(pin: LensSourcePin) -> None:
    checked = replace(_result(pin, "monthly", LensCandidate("2330", "no_match", "degraded"),
                              LensCandidate("2317", "match", "observed", "2026-11-19")),
                      revenue_threshold_applied=True)
    technical = _result(pin, "technical", LensCandidate("2330", "match"),
                        LensCandidate("2317", "match"))
    projection = project_combined_lenses((checked, technical))
    assert [candidate.stock_code for candidate in projection.candidates] == ["2317"]
    assert projection.lens_counts == (("monthly", 1), ("technical", 1))
    assert projection.revenue_quality_checked_for_matches is False


def test_incomplete_page_or_mismatched_match_count_is_never_treated_as_complete(pin: LensSourcePin) -> None:
    complete = _result(pin, "a", LensCandidate("2330", "match"), LensCandidate("2317", "unknown"))
    with pytest.raises(LensProjectionError, match="count_mismatch"):
        replace(complete, candidates=complete.candidates[:1])
    with pytest.raises(LensProjectionError, match="count_mismatch"):
        replace(complete, expected_match_count=2)
    with pytest.raises(LensProjectionError, match="population_mismatch"):
        project_combined_lenses((complete, _result(pin, "b", LensCandidate("2330", "match"))))


def test_missing_noncanonical_and_future_dates_rejected() -> None:
    with pytest.raises(LensProjectionError, match="decision_date"):
        LensSourcePin("source", "pin", "", "2026-11-19")
    with pytest.raises(LensProjectionError, match="data_date"):
        LensSourcePin("source", "pin", "2026-11-20", "2026-11-21")
    with pytest.raises(LensProjectionError, match="decision_date"):
        LensSourcePin("source", "pin", "20261120", "2026-11-19")
