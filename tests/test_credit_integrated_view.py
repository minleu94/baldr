from datetime import datetime
import sqlite3

from scripts.research import credit_integrated_view as view


def test_summary_retains_overlap_and_field_status_without_claiming_pit():
    row = {'identity': ('2026-12-01', '2330'), 'database': {'date': '2026-12-01',
           'sources': {'historical': {}}, 'fields': {'margin_balance': {'status': 'single_source'},
                                                      'short_balance': {'status': 'conflict'}}},
           'official': [{'venue': 'twse', 'values': {'margin': {'status': 'equal_raw_proxy'},
                                                     'short': {'status': 'source_conflict'}}}]}
    result = view.summarize(iter([row]))
    counts = result['days']['2026-12-01']
    assert counts['candidate_identities'] == counts['database_and_official'] == 1
    assert counts['twse:margin:equal_raw_proxy'] == counts['twse:short:source_conflict'] == 1
    assert counts['database_source:historical'] == counts['database:short_balance:conflict'] == 1
    assert result['formal_pit'] is False and result['promotion_eligible'] is False


def test_preserves_ambiguous_market_and_all_sources(monkeypatch):
    monkeypatch.setattr(view, 'joined_rows', lambda *a, **k: iter([
        {'date': '2026-11-30', 'symbol': '2330', 'fields': {'margin_balance': {'status': 'conflict'}}}]))
    def official(venue, cutoff):
        yield {'venue': venue, 'report_date': '20261130', 'symbol': '2330', 'values': {}}
        yield {'venue': venue, 'report_date': '20261201', 'symbol': '4567', 'values': {}}
    monkeypatch.setattr(view, 'full_gap_candidates', official)
    result = list(view.credit_rows(None, None, first='2026-11-30', last='2026-12-01',
                                   decision_at=datetime.fromisoformat('2026-12-16T06:00:00+08:00')))
    assert len(result) == 2
    assert result[0]['database']['fields']['margin_balance']['status'] == 'conflict'
    assert {row['venue'] for row in result[0]['official']} == {'twse', 'tpex'}
    assert result[1]['database'] is None and len(result[1]['official']) == 2
    assert all(not row['formal_pit'] for row in result)


def test_qualification_requires_independent_identity_unit_and_clock():
    cutoff = datetime.fromisoformat('2026-12-16T06:00:00+08:00')
    source = {'venue': 'twse', 'symbol': '2330', 'report_date': '20261201',
              'available_at': cutoff, 'source_hashes': ('a', 'b'),
              'values': {'margin': {'status': 'equal_raw_proxy', 'raw_value': 0}}}
    item = {'identity': ('2026-12-01', '2330'), 'official': [source]}
    kwargs = dict(field='margin', venue='twse', decision_at=cutoff,
                  verify_identity=lambda *args: True, verify_unit=lambda *args: True)
    assert view.qualify_official_field(item, **kwargs)['value'] == 0
    assert view.qualify_official_field(item, **{**kwargs, 'verify_unit': lambda *args: False})['reason'] == 'unit_unverified'
    assert view.qualify_official_field({**item, 'official': [source, {**source, 'venue': 'tpex'}]}, **kwargs)['tier'] == 'D'
    source['values']['margin']['status'] = 'source_conflict'
    assert view.qualify_official_field(item, **kwargs)['value'] is None


def test_qualification_rejects_source_identity_and_future_date_mismatch():
    cutoff = datetime.fromisoformat('2026-12-16T06:00:00+08:00')
    source = {'venue': 'twse', 'symbol': '2330', 'report_date': '20261201',
              'available_at': cutoff, 'source_hashes': ('a', 'b'),
              'values': {'margin': {'status': 'equal_raw_proxy', 'raw_value': 10}}}
    kwargs = dict(field='margin', venue='twse', decision_at=cutoff,
                  verify_identity=lambda *args: True, verify_unit=lambda *args: True)
    for identity, changed in (
        (('2026-12-01', '2330'), {'symbol': '2317'}),
        (('2026-12-01', '2330'), {'report_date': '20261130'}),
        (('2026-12-17', '2330'), {'report_date': '20261217'}),
        (('2026-12-01', '2330'), {'report_date': 'invalid'}),
    ):
        item = {'identity': identity, 'official': [{**source, **changed}]}
        result = view.qualify_official_field(item, **kwargs)
        assert result['tier'] == 'D' and result['value'] is None
        assert result['reason'] == 'source_identity_or_date_mismatch'


def test_database_overlap_is_quarantined_only_after_its_clock():
    cutoff = datetime.fromisoformat('2026-12-16T06:00:00+08:00')
    official = {'venue': 'twse', 'symbol': '2330', 'report_date': '20261201',
                'available_at': cutoff, 'source_hashes': ('a', 'b'),
                'values': {'margin': {'status': 'equal_raw_proxy', 'raw_value': 10}}}
    db_source = {'observed_at': '2026-12-16T06:00:00+08:00', 'available_date': None,
                 'values': {'margin_balance': 10, 'short_balance': None}}
    db = {'date': '2026-12-01', 'symbol': '2330', 'sources': {'recent': db_source}}
    item = {'identity': ('2026-12-01', '2330'), 'official': [official], 'database': db}
    kwargs = dict(field='margin', venue='twse', decision_at=cutoff,
                  verify_identity=lambda *args: True, verify_unit=lambda *args: True)
    assert view.qualify_official_field(item, **kwargs)['reason'] == 'database_overlap_unreconciled'
    db_source['observed_at'] = '2026-12-16T06:00:01+08:00'
    assert view.qualify_official_field(item, **kwargs)['tier'] == 'C'
    db_source['observed_at'] = '2026-12-16T06:00:00+08:00'
    db_source['available_date'] = '2026-12-16'
    assert view.qualify_official_field(item, **kwargs)['tier'] == 'C'
    db_source['available_date'] = None
    db_source['observed_at'] = 'invalid'
    assert view.qualify_official_field(item, **kwargs)['reason'] == 'database_provenance_unverified'
    db_source['values']['margin_balance'] = None
    assert view.qualify_official_field(item, **kwargs)['tier'] == 'C'


def test_symbol_order_preserves_identity_and_merges(monkeypatch):
    data = [{'date': '2026-12-01', 'symbol': '1000'}, {'date': '2026-11-30', 'symbol': '2000'}]
    def joined(*args, **kwargs):
        assert kwargs['order'] == 'symbol'
        return iter(data)
    def official(venue, cutoff):
        if venue == 'twse':
            yield {'venue': venue, 'report_date': '20261201', 'symbol': '1000', 'values': {}}
            yield {'venue': venue, 'report_date': '20261130', 'symbol': '2000', 'values': {}}
    monkeypatch.setattr(view, 'joined_rows', joined)
    monkeypatch.setattr(view, 'full_gap_candidates', official)
    rows = list(view.credit_rows(None, None, first='2026-11-30', last='2026-12-01',
                                 decision_at=datetime.fromisoformat('2026-12-16T06:00:00+08:00'), order='symbol'))
    assert [row['identity'] for row in rows] == [('2026-12-01', '1000'), ('2026-11-30', '2000')]
    assert all(row['database'] and len(row['official']) == 1 for row in rows)


def test_real_sqlite_stream_matches_date_order_with_official_sources(monkeypatch):
    from scripts.research.chip_join_view import FIELDS
    cols = ', '.join(f'{name} INTEGER' for name in FIELDS['credit_transactions'])
    def db_for(rows):
        db = sqlite3.connect(':memory:')
        db.execute(f'CREATE TABLE credit_transactions (stock_code TEXT, decision_date TEXT, '
                   f'source_version TEXT, observed_at TEXT, quality TEXT, {cols}, PRIMARY KEY(stock_code, decision_date))')
        db.executemany('INSERT INTO credit_transactions VALUES (?,?,?,?,?,?,?,?,?)', rows)
        db.execute('PRAGMA query_only=ON')
        return db
    old = db_for([('2000', '2026-11-30', 'v', '2026-12-01T00:00:00+08:00', 'accepted', 1, 2, 3, 4),
                  ('1000', '2026-12-01', 'v', '2026-12-02T00:00:00+08:00', 'accepted', 1, 2, 3, 4)])
    recent = db_for([('2000', '2026-11-30', 'v', '2026-12-01T00:00:00+08:00', 'accepted', 1, 9, 3, 4)])
    def official(venue, cutoff):
        if venue == 'twse':
            yield {'venue': venue, 'report_date': '20261130', 'symbol': '2000', 'values': {}}
            yield {'venue': venue, 'report_date': '20261201', 'symbol': '3000', 'values': {}}
    monkeypatch.setattr(view, 'full_gap_candidates', official)
    kwargs = dict(first='2026-11-30', last='2026-12-01',
                  decision_at=datetime.fromisoformat('2026-12-16T06:00:00+08:00'))
    by_day = list(view.credit_rows(old, recent, **kwargs, order='date'))
    by_symbol = list(view.credit_rows(old, recent, **kwargs, order='symbol'))
    assert sorted(by_day, key=lambda r: (r['identity'][1], r['identity'][0])) == by_symbol
    merged = next(row for row in by_symbol if row['identity'] == ('2026-11-30', '2000'))
    assert merged['database']['fields']['margin_balance']['status'] == 'conflict'
    assert len(merged['official']) == 1
