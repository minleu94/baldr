import sqlite3
import pytest

from scripts.research.chip_join_view import FIELDS, joined_rows, v27_proxy_row


def make_db(rows, recent=False):
    db = sqlite3.connect(':memory:')
    cols = ', '.join(f'{name} INTEGER' for name in FIELDS['credit_transactions'])
    db.execute(f'CREATE TABLE credit_transactions (decision_date TEXT, stock_code TEXT, source_version TEXT, observed_at TEXT, quality TEXT, {"available_date TEXT," if recent else ""} {cols})')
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
