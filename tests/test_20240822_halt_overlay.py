from datetime import datetime, timezone

import pytest

from ml_module.research_tradability_events import TradingEvent
from scripts.research.build_20240822_halt_overlay import attach


def test_halt_overlay_preserves_pending_and_does_not_match_existing_prices():
    event = TradingEvent('2887', 'TWSE', 'halt', datetime.fromisoformat('2024-08-22T08:00:00+08:00'),
                         datetime(2026, 10, 25, tzinfo=timezone.utc), 'a' * 64)
    row = {'slot': {'symbol': '2887'}, 'endpoints': {
        'entry': {'day': '2024-08-22', 'current_db_open': 'missing_or_invalid'},
        'scheduled_exit': {'day': '2024-08-22', 'current_db_open': 'positive'}}}
    result = attach([row], {'2887': [event]})
    assert len(result) == 1 and result[0]['endpoint'] == 'entry'
    assert result[0]['outcome_status'] == 'pending'
    assert result[0]['source_observed_at'] == event.available_at.isoformat()
    with pytest.raises(ValueError, match='missing or ambiguous'):
        attach([row], {'2887': []})
