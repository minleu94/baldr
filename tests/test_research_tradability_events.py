from datetime import datetime, timedelta, timezone

from ml_module.research_tradability_events import TradingEvent, observed_status


def test_halt_is_known_but_resume_does_not_prove_unrestricted_trading():
    now = datetime(2026, 1, 3, tzinfo=timezone.utc)
    halt = TradingEvent("2330", "TWSE", "halt", now - timedelta(days=1), now - timedelta(days=1), "receipt")
    future = TradingEvent("2330", "TWSE", "resume", now + timedelta(days=1), now + timedelta(days=1), "receipt2")
    assert observed_status("2330", "TWSE", now, [halt, future]) == "suspended"
    assert observed_status("2330", "TWSE", now + timedelta(days=2), [halt, future]) == "unknown"
    assert observed_status("2330", "TPEx", now, [halt]) == "unknown"
