from datetime import date
import pytest

from scripts.research.audit_termination_price_identity import classify, roster_relation


def test_price_bounds_are_candidates_not_identity_proof():
    end = date(2020, 1, 5)
    assert classify(None, None, end) == 'no_price_for_code'
    assert classify(date(2019, 1, 1), date(2020, 1, 4), end) == 'only_before_termination'
    assert classify(date(2019, 1, 1), end, end) == 'before_and_on_or_after_termination'
    assert classify(end, date(2021, 1, 1), end) == 'only_on_or_after_termination'
    with pytest.raises(ValueError):
        classify(end, date(2019, 1, 1), end)


def test_roster_relation_keeps_ambiguity_and_market_changes_as_leads():
    event = {'market': 'TPEx', 'termination_date': '2020-01-05'}
    current = {'market': 'TWSE', 'listing_date': '2020-01-06'}
    assert roster_relation(event, []) == 'not_in_current_roster'
    assert roster_relation(event, [current]) == 'different_market_later_or_same_listing'
    assert roster_relation(event, [current, current]) == 'ambiguous_current_roster'
    assert roster_relation(event, [{**current, 'listing_date': '2019-01-01'}]) == 'current_listing_predates_termination'
