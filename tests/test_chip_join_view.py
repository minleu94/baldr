import sqlite3
import pytest

from scripts.research.chip_join_view import FIELDS, joined_rows, v27_proxy_row


def make_db(rows, recent=False, indexed=False):
    db = sqlite3.connect(':memory:')
    cols = ', '.join(f'{name} INTEGER' for name in FIELDS['credit_transactions'])
    primary = ', PRIMARY KEY(stock_code, decision_date)' if indexed else ''
    db.execute(f'CREATE TABLE credit_transactions (decision_date TEXT, stock_code TEXT, source_version TEXT, observed_at TEXT, quality TEXT, {"available_date TEXT," if recent else ""} {cols}{primary})')
    for day, symbol, values in rows:
        values = [day, symbol, 'source', '2026-09-01T00:00:00+08:00', 'accepted'] + (['2026-09-02'] if recent else []) + values
        db.execute('INSERT INTO credit_transactions VALUES (' + ','.join('?' for _ in values) + ')', values)
    db.execute('PRAGMA query_only=ON')
    return db


def test_merge_preserves_overlap_conflicts_and_missing():
    old = make_db([('2026-08-24', 'a', [1, 2, None, 4]), ('2026-08-25', 'b', [4, 5, 6, 7])])
    new = make_db([('2026-08-24', 'a', [1, 3, None, 4]), ('2026-08-26', 'c', [8, 9, 0, 1])], True)
    rows = list(joined_rows(old, new, table='credit_transactions', first='2026-08-24', last='2026-08-26'))
    assert [r['symbol'] for r in rows] == ['a', 'b', 'c']
    assert rows[0]['fields']['margin_purchase'] == {'value': 1, 'status': 'equal'}
    assert rows[0]['fields']['margin_balance'] == {'value': None, 'status': 'conflict'}
    assert rows[0]['fields']['short_sale'] == {'value': None, 'status': 'missing'}
    assert rows[0]['sources']['recent']['values']['margin_balance'] == 3
    assert rows[2]['fields']['short_sale']['value'] == 0
    assert all(r['tier'] == 'unqualified' for r in rows)
    new.execute('PRAGMA query_only=OFF')
    with pytest.raises(ValueError, match='read-only'):
        list(joined_rows(old, new, table='credit_transactions', first='2026-08-24', last='2026-08-26'))


def test_symbol_order_preserves_results_and_conflicts():
    old = make_db([('2026-08-24', 'b', [1, 2, 3, 4]), ('2026-08-25', 'a', [1, 2, 3, 4])])
    new = make_db([('2026-08-24', 'b', [1, 9, 3, 4]), ('2026-08-26', 'a', [1, 2, 3, 4])], True)
    kwargs = dict(table='credit_transactions', first='2026-08-24', last='2026-08-26')
    by_day = list(joined_rows(old, new, **kwargs))
    by_symbol = list(joined_rows(old, new, order='symbol', **kwargs))
    assert [(r['symbol'], r['date']) for r in by_symbol] == [
        ('a', '2026-08-25'), ('a', '2026-08-26'), ('b', '2026-08-24')]
    assert sorted(by_day, key=lambda r: (r['symbol'], r['date'])) == by_symbol
    assert by_symbol[-1]['fields']['margin_balance']['status'] == 'conflict'
    with pytest.raises(ValueError):
        list(joined_rows(old, new, order='invalid', **kwargs))


def test_symbol_stream_uses_stock_date_index_without_sorting():
    db = make_db([('2026-08-24', 'b', [1, 2, 3, 4]), ('2026-08-25', 'a', [1, 2, 3, 4])], indexed=True)
    sql = ('EXPLAIN QUERY PLAN SELECT decision_date,stock_code FROM credit_transactions '
           'INDEXED BY sqlite_autoindex_credit_transactions_1 WHERE decision_date BETWEEN ? AND ? '
           'ORDER BY stock_code,decision_date')
    plan = [row[3] for row in db.execute(sql, ('2026-08-24', '2026-08-26'))]
    assert all('TEMP B-TREE' not in line.upper() for line in plan)
    recent = make_db([], recent=True, indexed=True)
    rows = list(joined_rows(db, recent, table='credit_transactions', first='2026-08-24',
                            last='2026-08-26', order='symbol'))
    assert [r['symbol'] for r in rows] == ['a', 'b']


def test_symbol_filter_preserves_overlaps_and_excludes_other_symbols():
    old = make_db([('2026-08-24', 'b', [1, 2, 3, 4]),
                   ('2026-08-25', 'a', [1, 2, 3, 4])], indexed=True)
    recent = make_db([('2026-08-24', 'b', [1, 9, 3, 4])], recent=True, indexed=True)
    kwargs = dict(table='credit_transactions', first='2026-08-24', last='2026-08-26', order='symbol')
    expected = [r for r in joined_rows(old, recent, **kwargs) if r['symbol'] == 'b']
    assert list(joined_rows(old, recent, symbols=['b', 'b'], **kwargs)) == expected
    assert list(joined_rows(old, recent, symbols=[], **kwargs)) == []
    with pytest.raises(ValueError):
        list(joined_rows(old, recent, table='credit_transactions', first='2026-08-24',
                         last='2026-08-26', symbols=['a']))


def test_v27_proxy_respects_observed_clock_and_next_session():
    from datetime import date, datetime
    source = {'source_version': 'twse-T86.v1', 'quality': 'accepted',
              'observed_at': '2026-08-24T20:00:00+08:00', 'available_date': None}
    item = {'date': '2026-08-24', 'sources': {'historical': source},
            'fields': {'foreign_investor_net': {'value': 0, 'status': 'single_source'},
                       'investment_trust_net': {'value': 2, 'status': 'single_source'}}}
    sessions = [date(2026, 8, 24), date(2026, 8, 25)]
    assert v27_proxy_row(item, sessions=sessions, decision_at=datetime.fromisoformat('2026-08-24T23:00:00+08:00')) is None
    result = v27_proxy_row(item, sessions=sessions, decision_at=datetime.fromisoformat('2026-08-25T21:00:00+08:00'))
    assert result['foreign_investor_net'] == 0 and result['tier'] == 'C_proxy_only'
    source['observed_at'] = '2026-08-26T20:00:00+08:00'
    assert v27_proxy_row(item, sessions=sessions, decision_at=datetime.fromisoformat('2026-08-25T21:00:00+08:00')) is None


def test_v27_proxy_date_only_availability_waits_for_next_taipei_day():
    from datetime import date, datetime
    source = {'source_version': 'twse-T86.v1', 'quality': 'accepted',
              'observed_at': '2026-08-24T20:00:00+08:00', 'available_date': '2026-08-25'}
    item = {'date': '2026-08-24', 'sources': {'recent': source},
            'fields': {'foreign_investor_net': {'value': 1, 'status': 'single_source'},
                       'investment_trust_net': {'value': 2, 'status': 'single_source'}}}
    sessions = [date(2026, 8, 24), date(2026, 8, 25)]
    assert v27_proxy_row(item, sessions=sessions, decision_at=datetime.fromisoformat('2026-08-25T23:59:59+08:00')) is None
    row = v27_proxy_row(item, sessions=sessions, decision_at=datetime.fromisoformat('2026-08-26T00:00:00+08:00'))
    assert row['available_at'] == '2026-08-26T00:00:00+08:00'
    assert row['available_date'] == '2026-08-25'
    assert row['formal_pit'] is False
