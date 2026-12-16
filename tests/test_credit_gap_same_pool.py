from scripts.research.credit_gap_same_pool import summarize


def mapped(symbol, db_day='2026-11-20', official='equal_raw_proxy'):
    item = {'source_day': db_day, 'margin': official, 'short': official,
            'foreign_investor_net': 'single_source', 'investment_trust_net': 'single_source',
            'dealer_net': 'single_source'}
    return {'decision_day': '2026-11-23', 'symbol': symbol, '1': item, '2': item}


def credit(symbol, margin, short):
    return {'date': '2026-11-20', 'symbol': symbol,
            'fields': {'margin_balance': {'status': margin}, 'short_balance': {'status': short}}}


def test_counts_each_stock_once_and_does_not_splice_partial_or_conflict():
    rows = [mapped('1'), mapped('2'), mapped('3'), mapped('4')]
    sources = [credit('1', 'single_source', 'single_source'),
               credit('2', 'missing', 'missing'),
               credit('3', 'single_source', 'missing'),
               credit('4', 'conflict', 'missing')]
    result = summarize(rows, sources)['2026-11-23']
    assert result['price_candidates'] == 4
    assert result['lag1:database_candidate'] == 1
    assert result['lag1:official_disjoint_candidate_added'] == 1
    assert result['lag1:combined_candidate'] == 2
    assert result['lag1:remaining'] == 2
    assert result['lag1:partial_or_conflicting_database'] == 2


def test_official_missing_and_duplicate_database_identity():
    import pytest
    assert summarize([mapped('1', official='missing')], [])['2026-11-23']['lag1:combined_candidate'] == 0
    duplicate = credit('1', 'missing', 'missing')
    with pytest.raises(ValueError, match='duplicate'):
        summarize([mapped('1')], [duplicate, duplicate])
