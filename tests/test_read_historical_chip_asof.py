from datetime import date, datetime
import sqlite3

import pytest

from scripts.research.read_historical_chip_asof import join_historical_recent, read_asof


def test_asof_excludes_future_observation_and_same_day_event():
    with sqlite3.connect(':memory:') as db:
        db.execute('CREATE TABLE institutional_flows (stock_code TEXT, decision_date TEXT, observed_at TEXT, '
                   'source_version TEXT, quality TEXT, foreign_investor_net INTEGER, investment_trust_net INTEGER)')
        db.executemany('INSERT INTO institutional_flows VALUES (?,?,?,?,?,?,?)', [
            ('a', '2026-01-01', '2026-01-02T08:00:00+08:00', 'src', 'degraded', 1, 2),
            ('a', '2026-01-02', '2026-01-02T08:00:00+08:00', 'src', 'degraded', 3, 4)])
        db.execute('PRAGMA query_only=ON')
        args = dict(table='institutional_flows', symbol='a', first=date(2026, 1, 1), last=date(2026, 1, 2))
        before = read_asof(db, **args, decision_at=datetime.fromisoformat('2026-01-02T07:59:59+08:00'))
        assert before['rows'] == [] and before['excluded']['recorded_after_decision'] == 1
        after = read_asof(db, **args, decision_at=datetime.fromisoformat('2026-01-02T08:00:00+08:00'))
        assert len(after['rows']) == 1 and after['rows'][0]['values_raw']['foreign_investor_net'] == 1
        assert after['excluded']['event_not_prior_day'] == 1 and after['formal_pit'] is False
        with pytest.raises(ValueError):
            read_asof(db, **{**args, 'table': 'institutional_flows; DROP TABLE institutional_flows'},
                      decision_at=datetime.fromisoformat('2026-01-02T08:00:00+08:00'))


def test_join_respects_both_clocks_and_preserves_source_segments():
    with sqlite3.connect(':memory:') as historical, sqlite3.connect(':memory:') as recent:
        for db in (historical, recent):
            db.execute('CREATE TABLE credit_transactions (stock_code TEXT, decision_date TEXT, observed_at TEXT, '
                       'source_version TEXT, quality TEXT, margin_balance INTEGER, short_balance INTEGER, available_date TEXT)')
        historical.execute('INSERT INTO credit_transactions VALUES (?,?,?,?,?,?,?,?)',
                           ('a', '2026-08-25', '2026-11-22T09:00:00+08:00', 'old', 'degraded', 1, 2, None))
        recent.execute('INSERT INTO credit_transactions VALUES (?,?,?,?,?,?,?,?)',
                       ('a', '2026-08-26', '2026-09-09T09:00:00+08:00', 'new', 'degraded', 3, 4, None))
        for db in (historical, recent):
            db.execute('PRAGMA query_only=ON')
        args = dict(table='credit_transactions', symbol='a', first=date(2026, 8, 25), last=date(2026, 8, 26))
        early = join_historical_recent(historical, recent, **args,
                                       decision_at=datetime.fromisoformat('2026-09-10T21:00:00+08:00'))
        assert [r['segment'] for r in early['rows']] == ['recent']
        assert early['excluded']['historical']['recorded_after_decision'] == 1
        late = join_historical_recent(historical, recent, **args,
                                      decision_at=datetime.fromisoformat('2026-12-14T21:00:00+08:00'),
                                      expected_sessions=[date(2026, 8, 25), date(2026, 8, 26)])
        assert [r['segment'] for r in late['rows']] == ['historical', 'recent']
        assert late['missing_expected_sessions'] == []
        assert late['tier'] == 'C_proxy_only' and late['formal_pit'] is False
        missing = join_historical_recent(historical, recent, **args,
                                         decision_at=datetime.fromisoformat('2026-09-10T21:00:00+08:00'),
                                         expected_sessions=[date(2026, 8, 25), date(2026, 8, 26)])
        assert missing['missing_expected_sessions'] == ['2026-08-25']
        assert missing['missing_session_reasons'] == {'2026-08-25': 'recorded_after_decision'}
        with_absent = join_historical_recent(historical, recent, **{**args, 'first': date(2026, 8, 24)},
                            decision_at=datetime.fromisoformat('2026-09-10T21:00:00+08:00'),
                            expected_sessions=[date(2026, 8, 24), date(2026, 8, 25), date(2026, 8, 26)])
        assert with_absent['missing_session_reasons']['2026-08-24'] == 'missing_source_row'


def test_date_only_availability_cannot_be_used_same_day():
    with sqlite3.connect(':memory:') as db:
        db.execute('CREATE TABLE credit_transactions (stock_code TEXT, decision_date TEXT, observed_at TEXT, '
                   'source_version TEXT, quality TEXT, margin_balance INTEGER, short_balance INTEGER, available_date TEXT)')
        db.execute('INSERT INTO credit_transactions VALUES (?,?,?,?,?,?,?,?)',
                   ('a', '2026-08-25', '2026-08-26T09:00:00+08:00', 'x', 'degraded', 1, 2, '2026-08-26'))
        db.execute('PRAGMA query_only=ON')
        args = dict(table='credit_transactions', symbol='a', first=date(2026, 8, 25), last=date(2026, 8, 25))
        same = read_asof(db, **args, decision_at=datetime.fromisoformat('2026-08-26T23:59:59+08:00'))
        assert same['rows'] == [] and same['excluded']['available_date_not_prior_day'] == 1
        assert len(read_asof(db, **args, decision_at=datetime.fromisoformat('2026-08-27T00:00:00+08:00'))['rows']) == 1
