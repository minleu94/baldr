from datetime import date, timedelta
from decimal import Decimal
import pytest

from scripts.research.audit_h5_projection_gaps import classify, observe_reappearance, classify_reappearance_actions, delayed_price_sensitivity, classify_official_open
from ml_module.research_incremental_horizons import DailyOpenClose


def test_classification_follows_projection_filter_order():
    row = {'entity_id': '2330', 'quality_blocked_mask': [], 'staleness_mask': [], 'values': [
        {'feature_id': 'daily_prices.開盤價', 'value_int': 100, 'scale': 2, 'unit': 'TWD/share'},
        {'feature_id': 'daily_prices.收盤價', 'value_int': 110, 'scale': 2, 'unit': 'TWD/share'}]}
    assert classify(row) == ('projected', [100, 110])
    assert classify({**row, 'quality_blocked_mask': ['bad'], 'staleness_mask': ['stale']})[0] == 'quality_blocked'
    assert classify({**row, 'staleness_mask': ['stale']})[0] == 'staleness_flagged'
    assert classify({**row, 'values': row['values'][:1]})[0] == 'missing_or_invalid_close'
    assert classify({**row, 'values': row['values'][1:]})[0] == 'missing_or_invalid_open'
    assert classify({**row, 'values': []})[0] == 'missing_or_invalid_both'
    assert classify({**row, 'entity_id': '0050'})[0] == 'outside_four_digit_universe'


def test_reappearance_is_later_first_observation_not_a_trade():
    days = [date(2026, 1, 1) + timedelta(days=i) for i in range(4)]
    positions = {day: i for i, day in enumerate(days)}
    item = {'decision_day': days[0], 'symbol': 'a', 'scheduled_exit_day': days[1],
            'entry_day': days[0], 'entry_open': Decimal(9)}
    found = {}
    quotes = {'a': DailyOpenClose(Decimal(10), Decimal(11))}
    observe_reappearance([item], quotes, days[1], positions, found)
    assert not found
    observe_reappearance([item], quotes, days[2], positions, found)
    observe_reappearance([item], quotes, days[3], positions, found)
    assert found == {(days[0], 'a'): {'lag': 1, 'day': days[2], 'opening': Decimal(10),
                                      'entry_day': days[0], 'entry_open': Decimal(9)}}


def test_reappearance_action_leads_do_not_infer_absence():
    start, end = date(2026, 1, 2), date(2026, 1, 4)
    events = [('2026-01-02', 'a', '0.9'), ('2026-01-03', 'b', '0.8')]
    assert classify_reappearance_actions(start, end, 'a', events) == 'detected_entry_only'
    assert classify_reappearance_actions(start, end, 'b', events) == 'detected_after_entry'
    assert classify_reappearance_actions(start, end, 'c', events) == 'no_match_unknown'


def test_delayed_price_sensitivity_stays_pending_and_rejects_invalid():
    values = [{'entry_open': Decimal(10), 'opening': Decimal(9)},
              {'entry_open': Decimal(10), 'opening': Decimal(11)}]
    result = delayed_price_sensitivity(values)
    assert result['slots'] == 2 and result['negative_slots'] == 1
    assert result['label_status'] == 'pending' and not result['promotion_eligible']
    with pytest.raises(ValueError, match='invalid scenario'):
        delayed_price_sensitivity([{'entry_open': Decimal(0), 'opening': Decimal(10)}])


def test_official_open_requires_a_unique_matching_venue():
    sources = {'twse': {'rows': {'2330': Decimal('10')}}, 'tpex': {'rows': {}}}
    assert classify_official_open('2330', Decimal('10'), sources) == 'open_equal'
    assert classify_official_open('2330', Decimal('11'), sources) == 'open_differs'
    assert classify_official_open('9999', Decimal('10'), sources) == 'open_not_found_or_not_custodied'
    sources['tpex']['rows']['2330'] = Decimal('10')
    assert classify_official_open('2330', Decimal('10'), sources) == 'ambiguous_two_venues'
