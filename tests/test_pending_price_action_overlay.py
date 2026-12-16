import pytest

from scripts.research.build_pending_price_action_overlay import annotate


def test_window_includes_boundaries_and_does_not_treat_no_match_as_clear():
    slot = {'fold': '2024', 'horizon': 20, 'model': 'hgb', 'decision': '2024-01-01',
            'rank': 1, 'symbol': '1234', 'entry': '2024-01-02', 'scheduled_exit': '2024-01-30'}
    row = {'slot': slot, 'strict_state': 'pending'}
    events = [{'symbol': '1234', 'event_date': day} for day in
              ('2024-01-01', '2024-01-02', '2024-01-30', '2024-01-31')]
    result, counts = annotate([row], events)
    assert [item['event_date'] for item in result[0]['recorded_actions']] == ['2024-01-02', '2024-01-30']
    assert counts == {'with_recorded_action': 1}
    result, _ = annotate([row], [])
    assert result[0]['action_status'] == 'unknown_not_proven_clear'


def test_duplicate_slot_or_malformed_event_fails_closed():
    row = {'slot': {'fold': '2024', 'horizon': 20, 'model': 'hgb', 'decision': '2024-01-01',
                    'rank': 1, 'symbol': '1234', 'entry': '2024-01-02', 'scheduled_exit': '2024-01-30'},
           'strict_state': 'pending'}
    with pytest.raises(ValueError, match='duplicate'):
        annotate([row, row], [])
    with pytest.raises(ValueError):
        annotate([row], [{'symbol': '1234', 'event_date': 'invalid'}])
