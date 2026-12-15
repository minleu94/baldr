from datetime import datetime, timedelta

import pytest

from ml_module.research_tradability_events import observed_status
from scripts.research.read_20240822_halt_asof import read_events


def test_historical_halt_is_not_backdated_and_resume_is_not_tradability():
    seen = datetime.fromisoformat('2026-10-25T11:50:20.509853+00:00')
    for symbol in ('2887', '2888'):
        assert read_events(symbol, seen - timedelta(microseconds=1)) == []
        events = read_events(symbol, seen)
        assert [event.kind for event in events] == ['halt', 'resume']
        assert all(event.available_at == seen for event in events)
        assert observed_status(symbol, 'TWSE', seen, events) == 'unknown'
    with pytest.raises(ValueError):
        read_events('2330', seen)
