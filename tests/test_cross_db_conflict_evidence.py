from copy import deepcopy

import pytest

from scripts.research.build_cross_db_conflict_evidence import TABLES, build


def sample():
    audit = {'candidate_only': True, 'formal_pit': False,
             'outside_supplied_calendar': {f'{s}:{t}': [] for s in ('historical', 'recent') for t in TABLES},
             'days': [{'day': '2026-08-25', 'sources': {t: {'historical': 3, 'recent': 0} for t in TABLES}},
                      {'day': '2026-08-26', 'sources': {t: {'historical': 0, 'recent': 4} for t in TABLES}}]}
    process = {'name': 'audit', 'status': 'pass', 'return_code': 0,
               'process_tree_closed': True, 'active_processes_before_close': 0}
    return audit, process


def test_disjoint_days_prove_no_cross_source_same_key():
    audit, process = sample()
    result = build(audit, process)
    assert result['totals']['institutional_flows']['cross_db_conflict_cells'] == 0
    assert result['totals']['institutional_flows']['historical_rows'] == 3
    assert result['formal_pit'] is False


def test_same_day_overlap_is_unknown_not_automatically_a_conflict():
    audit, process = sample()
    audit['days'][0]['sources']['credit_transactions']['recent'] = 2
    result = build(audit, process)
    assert result['totals']['credit_transactions']['cross_db_conflict_cells'] is None
    assert result['totals']['credit_transactions']['overlapping_dates'] == ['2026-08-25']


def test_missing_scope_or_bad_audit_fails_closed():
    audit, process = sample()
    invalid = deepcopy(audit)
    invalid['outside_supplied_calendar']['recent:institutional_flows'] = ['2026-08-27']
    with pytest.raises(ValueError, match='outside-calendar'):
        build(invalid, process)
    process['process_tree_closed'] = False
    with pytest.raises(ValueError, match='source audit'):
        build(audit, process)
