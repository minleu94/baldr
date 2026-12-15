from datetime import datetime

from scripts.research import credit_integrated_view as view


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
    source = {'venue': 'twse', 'available_at': cutoff, 'source_hashes': ('a', 'b'),
              'values': {'margin': {'status': 'equal_raw_proxy', 'raw_value': 0}}}
    item = {'identity': ('2026-12-01', '2330'), 'official': [source]}
    kwargs = dict(field='margin', venue='twse', decision_at=cutoff,
                  verify_identity=lambda *args: True, verify_unit=lambda *args: True)
    assert view.qualify_official_field(item, **kwargs)['value'] == 0
    assert view.qualify_official_field(item, **{**kwargs, 'verify_unit': lambda *args: False})['reason'] == 'unit_unverified'
    assert view.qualify_official_field({**item, 'official': [source, {**source, 'venue': 'tpex'}]}, **kwargs)['tier'] == 'D'
    source['values']['margin']['status'] = 'source_conflict'
    assert view.qualify_official_field(item, **kwargs)['value'] is None
