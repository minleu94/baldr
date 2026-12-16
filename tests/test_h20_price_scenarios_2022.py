from datetime import date, timedelta

import pytest

from scripts.research.build_h20_price_scenarios_2022 import make_slot


def test_h20_uses_common_calendar_and_preserves_unresolved():
    sessions = [(date(2022, 1, 1) + timedelta(days=i)).isoformat() for i in range(23)]
    symbol = '2330'
    prices = {symbol: {sessions[1]: ['100'], sessions[21]: ['110']}}
    slot = make_slot(sessions[0], symbol, sessions, prices, {})
    assert slot['entry_day'] == sessions[1]
    assert slot['scheduled_exit_day'] == sessions[21]
    assert slot['scenario_state'] == 'price_only_assumption' and slot['strict_state'] == 'pending'
    assert slot['assumed_net_return'] is not None
    blocked = make_slot(sessions[0], symbol, sessions, prices, {symbol: [sessions[21]]})
    assert blocked['assumed_net_return'] is None
    assert blocked['reasons'] == ['recorded_action_requires_settlement']
    missing = make_slot(sessions[0], symbol, sessions, {symbol: {}}, {})
    assert missing['reasons'] == ['entry_open_missing', 'scheduled_exit_open_missing']
    assert missing['strict_state'] == 'pending'
    with pytest.raises(ValueError, match='calendar'):
        make_slot(sessions[2], symbol, sessions, prices, {})
