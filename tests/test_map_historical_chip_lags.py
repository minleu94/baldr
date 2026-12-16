import pytest

import sqlite3
from scripts.research.map_historical_chip_lags import candidate_2016_prefix, map_day


def test_lag_keeps_sources_conflict_and_missing():
    flow = {'fields': {name: {'status': status, 'value': value} for name, status, value in (
        ('foreign_investor_net', 'conflict', None), ('investment_trust_net', 'single_source', 3),
        ('dealer_net', 'single_source', 2))}, 'sources': {'historical': {'observed_at': '2026-12-01'}}}
    tables = {'institutional_flows': {('2017-01-05', '2330'): flow}, 'credit_transactions': {}}
    row, = map_day('2017-01-06', ('2017-01-05', '2017-01-04'), {'2330'}, tables)
    assert row['lags']['1']['tables']['institutional_flows']['fields']['foreign_investor_net']['status'] == 'conflict'
    assert row['lags']['1']['tables']['institutional_flows']['sources']['historical']['observed_at'] == '2026-12-01'
    assert row['lags']['2']['tables']['credit_transactions']['fields']['margin_balance']['value'] is None
    assert row['identity'] == 'unverified'


def test_rejects_reversed_source_days():
    with pytest.raises(ValueError):
        list(map_day('2017-01-06', ('2017-01-04', '2017-01-05'), {'2330'}, {}))


def test_2016_prefix_requires_both_unique_verified_values():
    with sqlite3.connect(':memory:') as db:
        db.execute('CREATE TABLE market_indices (日期 TEXT, 指數名稱 TEXT, 收盤指數 REAL)')
        db.executemany('INSERT INTO market_indices VALUES (?,?,?)',
                       [('20161229', 'TAIEX', 9153.09), ('20161230', 'TAIEX', 9253.50)])
        assert candidate_2016_prefix(db) == ['2016-12-29', '2016-12-30']
        db.execute('INSERT INTO market_indices VALUES (?,?,?)', ('20161230', 'TAIEX', 9253.50))
        with pytest.raises(ValueError):
            candidate_2016_prefix(db)
