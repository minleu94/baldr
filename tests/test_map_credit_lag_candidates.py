from scripts.research.map_credit_lag_candidates import map_rows


def report(day, symbol, venue, margin='equal_raw_proxy', short='equal_raw_proxy'):
    return {'report_date': day, 'symbol': symbol, 'venue': venue,
            'source_hashes': ('source-hash',), 'available_at': '2026-12-16T06:00:00+08:00',
            'values': {'margin': {'status': margin, 'raw_value': 3},
                       'short': {'status': short, 'raw_value': 4}}}


def test_lags_follow_market_calendar_and_preserve_missing_and_conflict():
    calendar = ['2026-11-19', '2026-11-20', '2026-11-23']
    prices = {'2026-11-23': {'1234', '5678'}}
    rows = list(map_rows(calendar, prices, [
        report('20261119', '1234', 'twse'),
        report('20261120', '1234', 'twse', margin='source_conflict'),
        report('20261120', '5678', 'twse'),
        report('20261120', '5678', 'tpex'),
    ]))
    first, second = rows
    assert first['1']['source_day'] == '2026-11-20'
    assert first['2']['source_day'] == '2026-11-19'
    assert first['1']['margin'] == 'source_conflict'
    assert first['2']['margin'] == 'equal_raw_proxy'
    assert second['1']['margin'] == 'ambiguous_venue'
    assert second['2']['margin'] == 'missing'
    assert all(row['identity'] == 'unverified' for row in rows)


def test_invalid_calendar_rejected():
    import pytest
    with pytest.raises(ValueError):
        list(map_rows(['2026-11-20', '2026-11-19'], {}, []))


def test_flow_status_is_joined_by_source_day_and_symbol():
    calendar = ['2026-11-19', '2026-11-20', '2026-11-23']
    fields = {name: {'status': status} for name, status in (
        ('foreign_investor_net', 'single_source'),
        ('investment_trust_net', 'conflict'),
        ('dealer_net', 'missing'))}
    flows = [{'date': '2026-11-20', 'symbol': '1234', 'fields': fields,
              'sources': {'recent': {'observed_at': '2026-12-16'}}}]
    row, = map_rows(calendar, {'2026-11-23': {'1234'}}, [], flows)
    assert row['1']['foreign_investor_net'] == 'single_source'
    assert row['1']['investment_trust_net'] == 'conflict'
    assert row['1']['flow_sources']['recent']['observed_at'] == '2026-12-16'
    assert row['2']['foreign_investor_net'] == 'missing'
