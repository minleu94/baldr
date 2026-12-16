import copy

import pytest

from scripts.research.build_p0_coverage_before_after import build


def evidence():
    day, n = '20261118', 4
    flow = {'day': day, 'price_candidates': n,
            'field_present': {'foreign_investor_net': 3, 'investment_trust_net': 2, 'dealer_net': 3}}
    credit = {'day': day, 'price_candidates': n, 'field_present': {'margin_balance': 0, 'short_balance': 0}}
    source = {'formal_pit': False, 'candidate_only': True,
              'coverage': {'institutional_flows': [flow], 'credit_transactions': [credit]}}
    proxy = {'formal_pit': False, 'candidate_only': True, 'days': {day: {'price_candidates': n,
              'margin:equal_raw_proxy': 2, 'margin:source_conflict': 1, 'short:equal_raw_proxy': 3}}}
    return source, proxy


def test_same_denominator_candidates_and_unknown_qualification():
    source, proxy = evidence()
    result = build([source], proxy)
    row = result['days'][0]
    assert row['fields']['margin_balance']['proxy_candidate_added'] == 2
    assert row['fields']['margin_balance']['no_accepted_candidate'] == 2
    assert row['fields']['margin_balance']['proxy_source_conflicts'] == 1
    assert row['fields']['margin_balance']['qualified'] is None
    assert result['annual']['2026']['price_candidate_days'] == 4
    assert result['formal_pit'] is False


def test_different_denominator_and_raw_overlap_rejected():
    source, proxy = evidence()
    wrong = copy.deepcopy(proxy)
    wrong['days']['20261118']['price_candidates'] = 3
    with pytest.raises(ValueError, match='denominator'):
        build([source], wrong)
    source['coverage']['credit_transactions'][0]['field_present']['margin_balance'] = 1
    with pytest.raises(ValueError, match='overlap'):
        build([source], proxy)


def test_duplicate_days_rejected():
    source, proxy = evidence()
    with pytest.raises(ValueError, match='overlapping'):
        build([source, source], proxy)
