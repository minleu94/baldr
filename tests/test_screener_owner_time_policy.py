from datetime import date, datetime
from contextlib import contextmanager
from dataclasses import replace
from zoneinfo import ZoneInfo

import pytest

from app_module.screener_owner_time_policy import approve_owner_t_plus_one_cutoff, owner_t_plus_one_cutoff


def test_owner_policy_uses_next_trading_day_and_waits_for_open():
    friday = date(2026, 10, 2)
    next_session = date(2026, 10, 6)
    days = {friday: True, date(2026, 10, 3): False, date(2026, 10, 4): False,
            date(2026, 10, 5): False, next_session: True}
    taipei = ZoneInfo("Asia/Taipei")
    result = owner_t_plus_one_cutoff(friday, is_trading_day=days.get,
                                     observed_at=datetime(2026, 10, 6, 9, 0, tzinfo=taipei))
    assert result == datetime(2026, 10, 6, 9, 0, tzinfo=taipei)
    with pytest.raises(ValueError, match="not_yet_available"):
        owner_t_plus_one_cutoff(friday, is_trading_day=days.get,
                               observed_at=datetime(2026, 10, 6, 8, 59, tzinfo=taipei))
    with pytest.raises(ValueError, match="calendar_unknown"):
        owner_t_plus_one_cutoff(friday, is_trading_day=lambda day: True if day == friday else None,
                               observed_at=datetime(2026, 10, 6, 9, 0, tzinfo=taipei))


@pytest.mark.parametrize("invalid", [1, 0, "open", "closed"])
def test_owner_policy_rejects_non_boolean_calendar_states(invalid):
    source = date(2026, 10, 2)
    now = datetime(2026, 10, 6, 9, 0, tzinfo=ZoneInfo("Asia/Taipei"))
    with pytest.raises(ValueError, match="calendar_unknown"):
        owner_t_plus_one_cutoff(source, is_trading_day=lambda _day: invalid, observed_at=now)
    with pytest.raises(ValueError, match="calendar_unknown"):
        owner_t_plus_one_cutoff(source, is_trading_day=lambda day: True if day == source else invalid, observed_at=now)


def test_owner_approval_retries_unknown_calendar_and_cannot_be_replaced():
    source = date(2026, 10, 2)
    now = datetime(2026, 10, 6, 9, 0, tzinfo=ZoneInfo("Asia/Taipei"))

    class Calendar:
        calls = []

        @contextmanager
        def read_operation(self, *, allow_online_probe):
            self.calls.append(allow_online_probe)
            self.online = allow_online_probe
            yield self

        def is_official_trading_day(self, day):
            if not self.online:
                return None, "offline unknown"
            return (day in (source, date(2026, 10, 6))), "fixture"

    calendar = Calendar()
    approval = approve_owner_t_plus_one_cutoff(source, calendar=calendar, observed_at=now)
    assert calendar.calls == [False, True]
    assert approval.decision_at == now
    with pytest.raises(ValueError, match="not_calendar_issued"):
        replace(approval, decision_at=datetime(2026, 10, 5, 9, 0, tzinfo=ZoneInfo("Asia/Taipei")))
