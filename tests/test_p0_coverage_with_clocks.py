from copy import deepcopy

import pytest

from scripts.research.build_p0_coverage_before_after import FIELDS
from scripts.research.build_p0_coverage_with_clocks import combine


def evidence():
    cells = {field: {'raw_present': 1, 'qualified': None, 'proxy_candidate_added': 0}
             for fields in FIELDS.values() for field in fields}
    coverage = {'schema': 'baldr.p0.coverage-before-after.v1', 'formal_pit': False,
                'candidate_only': True, 'days': [{'day': '20261214', 'price_candidates': 2, 'fields': cells}]}
    daily = {}
    for table, fields in FIELDS.items():
        daily[table] = [{'data_day': '20261214', 'decision_day': '2026-12-15', 'price_candidates': 2,
                         'clock_present': {field: 1 for field in fields},
                         'clock_by_open': {field: 0 for field in fields}}]
    return coverage, [{'formal_pit': False, 'candidate_only': True, 'daily': daily}]


def test_clock_counts_remain_separate_from_unknown_qualification():
    coverage, clocks = evidence()
    result = combine(coverage, clocks)
    cell = result['days'][0]['fields']['foreign_investor_net']
    assert cell['qualified'] is None
    assert cell['clock_by_09_upper_bound'] == 0
    assert cell['clock_by_2120_upper_bound'] == 1
    assert result['annual_record_clock_upper_bounds']['2026']['foreign_investor_net']['clock_by_2120_upper_bound'] == 1


def test_mismatched_or_missing_denominator_fails_closed():
    coverage, clocks = evidence()
    clocks[0]['daily']['institutional_flows'][0]['price_candidates'] = 1
    with pytest.raises(ValueError, match='denominator'):
        combine(coverage, clocks)
    coverage, clocks = evidence()
    clocks[0]['daily']['institutional_flows'] = []
    with pytest.raises(ValueError, match='incomplete'):
        combine(coverage, clocks)


def test_duplicates_or_inverted_clock_counts_fail_closed():
    coverage, clocks = evidence()
    clocks[0]['daily']['institutional_flows'].append(deepcopy(clocks[0]['daily']['institutional_flows'][0]))
    with pytest.raises(ValueError, match='duplicate'):
        combine(coverage, clocks)
    coverage, clocks = evidence()
    cell = clocks[0]['daily']['institutional_flows'][0]
    cell['clock_by_open']['foreign_investor_net'] = 2
    with pytest.raises(ValueError, match='clock counts'):
        combine(coverage, clocks)


def test_missing_open_clock_remains_unknown():
    coverage, clocks = evidence()
    del clocks[0]['daily']['institutional_flows'][0]['clock_by_open']
    result = combine(coverage, clocks)
    assert result['days'][0]['fields']['foreign_investor_net']['clock_by_09_upper_bound'] is None
    assert result['annual_record_clock_upper_bounds']['2026']['foreign_investor_net']['clock_by_09_missing_days'] == 1
