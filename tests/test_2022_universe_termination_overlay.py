import pytest

from scripts.research.build_2022_universe_termination_overlay import classify, overlay


def test_retrospective_event_does_not_remove_any_rows():
    event = {'termination_date': '2022-07-01', 'listing_date_candidate': '2022-02-01', 'market': 'TPEx'}
    assert classify('2022-01-01', [event]) == 'before_listing_candidate'
    assert classify('2022-02-01', [event]) == 'between_listing_and_termination_candidates'
    assert classify('2022-07-01', [event]) == 'on_or_after_termination_candidate'
    assert classify('2022-01-01', [{**event, 'listing_date_candidate': None}]) == 'before_termination_listing_unknown'
    assert classify('2022-01-01', []) == 'no_event_candidate'
    rows = [{'symbol': '1111', 'old_top300': True, 'price_row_present': True, 'liquidity_rank_candidate': 1},
            {'symbol': '2222', 'old_top300': False, 'price_row_present': True, 'liquidity_rank_candidate': None}]
    doc = {'days': [{'day': '2022-01-01', 'rows': rows}]}
    crosswalk = {'rows': [{'symbol': '1111', 'events': [event]}]}
    evidence = {'rows': [{'symbol': '1111', 'termination_date': '2022-07-01', 'market': 'TPEx'}]}
    result = overlay(doc, crosswalk, evidence)
    assert result['days'][0]['denominator'] == 2
    assert result['totals'] == {'before_listing_candidate': 1, 'no_event_candidate': 1}
    assert result['event_rows'][0]['historical_identity'] == 'unknown'
    assert result['training_authorized'] is False
    with pytest.raises(ValueError, match='provenance mismatch'):
        overlay(doc, crosswalk, {'rows': [{**evidence['rows'][0], 'termination_date': '2022-06-01'}]})
