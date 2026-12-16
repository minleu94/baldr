import gzip
import hashlib
import json
import sqlite3
import sys
import pytest

from scripts.research import price_chip_clock_coverage as coverage


def test_calendar_uses_next_supplied_session_and_rejects_bad_hash(monkeypatch):
    raw = gzip.compress(b'date\n2017-01-06\n2017-01-09\n2017-01-10\n', mtime=0)
    monkeypatch.setattr(coverage, 'CALENDAR_SHA', hashlib.sha256(raw).hexdigest())
    assert coverage.calendar_pairs(raw, '2017-01-06', '2017-01-09') == [
        ('20170106', '2017-01-09'), ('20170109', '2017-01-10')]
    with pytest.raises(ValueError, match='hash mismatch'):
        coverage.calendar_pairs(raw + b'bad', '2017-01-06', '2017-01-09')
    with pytest.raises(ValueError, match='no sessions'):
        coverage.calendar_pairs(raw, '2017-01-10', '2017-01-10')


def test_clock_query_accepts_known_and_excludes_late_and_missing(tmp_path, monkeypatch, capsys):
    old, new = tmp_path / 'old.db', tmp_path / 'new.db'
    for path, recent in ((old, False), (new, True)):
        with sqlite3.connect(path) as db:
            db.execute('CREATE TABLE institutional_flows (stock_code TEXT, decision_date TEXT, observed_at TEXT, '
                       + ('available_date TEXT, ' if recent else '')
                       + 'foreign_investor_net INTEGER, investment_trust_net INTEGER, dealer_net INTEGER)')
            db.execute('CREATE TABLE credit_transactions (stock_code TEXT, decision_date TEXT, observed_at TEXT, '
                       + ('available_date TEXT, ' if recent else '')
                       + 'margin_balance INTEGER, short_balance INTEGER)')
            if recent:
                db.execute('CREATE TABLE daily_prices ("日期" TEXT, "證券代號" TEXT)')
                db.executemany('INSERT INTO daily_prices VALUES (?,?)',
                               [('20170106', '1234'), ('20170106', '5678'), ('20170106', '9012')])
            else:
                db.executemany('INSERT INTO institutional_flows VALUES (?,?,?,?,?,?)', [
                    ('1234', '2017-01-06', '2017-01-09T12:00:00+00:00', 0, 1, 2),
                    ('5678', '2017-01-06', '2017-01-10T00:00:00+00:00', 1, 1, 1),
                    ('9012', '2017-01-06', None, 1, 1, 1)])
    raw = gzip.compress(b'date\n2017-01-06\n2017-01-09\n', mtime=0)
    calendar = tmp_path / 'calendar.gz'
    calendar.write_bytes(raw)
    monkeypatch.setattr(coverage, 'OLD', old)
    monkeypatch.setattr(coverage, 'NEW', new)
    monkeypatch.setattr(coverage, 'CALENDAR', calendar)
    monkeypatch.setattr(coverage, 'CALENDAR_SHA', hashlib.sha256(raw).hexdigest())
    monkeypatch.setattr(sys, 'argv', ['test', '--first', '2017-01-06', '--last', '2017-01-06'])
    coverage.main()
    result = json.loads(capsys.readouterr().out)
    row = result['daily']['institutional_flows'][0]
    assert row['price_candidates'] == 3
    assert row['clock_present'] == {'foreign_investor_net': 1, 'investment_trust_net': 1, 'dealer_net': 1}
    assert row['clock_by_open'] == {'foreign_investor_net': 0, 'investment_trust_net': 0, 'dealer_net': 0}
    assert result['daily']['credit_transactions'][0]['clock_present']['margin_balance'] == 0
