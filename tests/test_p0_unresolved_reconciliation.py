import copy

import pytest

from scripts.research.build_p0_unresolved_reconciliation import reconcile


def row(rank):
    slot = {'fold': '2022', 'horizon': 20, 'model': 'rule', 'decision': '2022-10-01',
            'rank': rank, 'symbol': '5820', 'entry': '2022-10-03', 'scheduled_exit': '2022-11-01'}
    return {'slot': slot, 'outcome_status': 'pending', 'endpoints': {
        'entry': {'day': '2022-10-03', 'current_db_open': 'positive'},
        'scheduled_exit': {'day': '2022-11-01', 'current_db_open': 'missing_or_invalid'}}}


def test_dedup_stock_day_and_keep_scenario_separate():
    first, second = row(1), row(2)
    case = {'slot': first['slot'], 'original_state': 'pending', 'scenario_state': 'corporate_action',
            'basis': 'simulated_cash_merger_sensitivity', 'formal_pit': False, 'promotion_eligible': False}
    result = reconcile([first, second], [case])
    assert result['strict_states']['pending'] == 2
    assert result['scenario_states']['corporate_action'] == 1
    assert result['scenario_states']['pending'] == 1
    assert len(result['distinct_current_missing_stock_days']) == 1
    assert len(result['distinct_current_missing_stock_days'][0]['occurrences']) == 2


def test_reject_scenario_with_mismatched_original_slot():
    first = row(1)
    different = copy.deepcopy(first['slot'])
    different['symbol'] = '9999'
    case = {'slot': different, 'original_state': 'pending', 'scenario_state': 'corporate_action',
            'basis': 'simulated_cash_merger_sensitivity', 'formal_pit': False, 'promotion_eligible': False}
    with pytest.raises(ValueError, match='does not match'):
        reconcile([first], [case])


def test_split_filled_remains_separate_from_strict_pending():
    first = row(1)
    case = {'slot': first['slot'], 'original_state': 'pending', 'scenario_state': 'filled',
            'basis': 'simulated_split_sale_sensitivity', 'formal_pit': False, 'promotion_eligible': False}
    result = reconcile([first], [case])
    assert result['strict_states']['pending'] == 1 and result['strict_states']['filled'] == 0
    assert result['scenario_states']['filled'] == 1
