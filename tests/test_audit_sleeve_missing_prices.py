from scripts.research.audit_sleeve_missing_prices import event_hint


def test_event_hints_are_retrospective_and_same_day_ambiguous():
    rows = [("2024-01-02", "trading_halt"), ("2024-01-10", "trading_resume")]
    assert event_hint(rows, "2024-01-01") == "no_recorded_prior_event"
    assert event_hint(rows, "2024-01-02") == "event_on_missing_day"
    assert event_hint(rows, "2024-01-03") == "prior_halt_no_later_recorded_resume"
    assert event_hint(rows, "2024-01-11") == "last_recorded_event_resume"
    rows.append(("2024-01-10", "trading_halt"))
    assert event_hint(rows, "2024-01-11") == "same_day_halt_resume_ambiguous"
