from datetime import date, datetime, timedelta, timezone
import io
import json

import pytest

from scripts.research.run_t86_flow_period import day_matrix, process_io, scope, source_clock_rows, write_stream


def test_daily_universe_is_preserved_and_missing_days_fail():
    calendar = [(date(2022, 1, 1) + timedelta(days=i)).isoformat() for i in range(25)]
    dates, source_days, universe = scope(calendar, {calendar[21]: ['2330'], calendar[22]: ['2317', '2330']},
                                         calendar[21], calendar[22])
    assert dates == calendar[21:23]
    assert source_days == calendar[:22]
    assert universe[dates[1]] == ['2317', '2330']
    with pytest.raises(ValueError, match='missing daily universe'):
        scope(calendar, {calendar[21]: ['2330']}, calendar[21], calendar[22])
    with pytest.raises(ValueError, match='invalid daily universe'):
        scope(calendar, {calendar[21]: ['2330', '2330']}, calendar[21], calendar[21])


def test_window_lags_and_stock_level_missing_without_future_data():
    calendar = [(date(2022, 1, 1) + timedelta(days=i)).isoformat() for i in range(24)]
    prices, flows, refs = {'2330': {}}, {}, {}
    for i, day in enumerate(calendar[:22]):
        prices['2330'][day] = ['10', '10', '10', '10', '100', '1000']
        net = 100 if i == 20 else 1
        flows[('2330', day)] = {'sources': {'historical': {'source_version': 'twse-T86.v1',
            'quality': 'accepted', 'observed_at': '2026-12-01T00:00:00+00:00', 'available_date': None}},
            'fields': {'foreign_investor_net': {'value': net, 'status': 'single_source'},
                       'investment_trust_net': {'value': 1, 'status': 'single_source'}}}
        refs[('2330', day)] = {'foreign': net, 'trust': 1}
    result = day_matrix(calendar, calendar[21], ['2330', '2317'], prices, flows, refs,
                        datetime(2026, 12, 16, tzinfo=timezone.utc))
    assert result['universe'] == 2
    first, missing = result['rows']
    clocks = list(source_clock_rows(flows))
    assert clocks[0]['sources']['historical']['observed_at'] == '2026-12-01T00:00:00+00:00'
    assert len(clocks) == 22
    assert first['lags']['1']['values']['foreign_net_turnover_ratio_5'] == '0.208000000000'
    assert first['lags']['2']['values']['foreign_net_turnover_ratio_5'] == '0.010000000000'
    assert missing['lags']['1']['excluded']['foreign_net_turnover_ratio_5'] == 'missing_or_mismatched_row'
    flows[('2330', calendar[21])] = flows[('2330', calendar[20])]
    assert day_matrix(calendar, calendar[21], ['2330', '2317'], prices, flows, refs,
                      datetime(2026, 12, 16, tzinfo=timezone.utc)) == result
    with pytest.raises(ValueError, match='decision after research clock'):
        day_matrix(calendar, calendar[21], ['2330'], prices, flows, refs,
                   datetime(2020, 1, 1, tzinfo=timezone.utc))


def test_stream_preserves_each_clock_once_and_days():
    output = io.StringIO()
    write_stream(output, {'candidate_only': True}, iter([{'symbol': '2330', 'source_day': '2022-01-01'}]),
                 iter([{'decision_at': '2022-01-02'}, {'decision_at': '2022-01-03'}]))
    doc = json.loads(output.getvalue())
    assert doc['metadata']['candidate_only'] is True
    assert len(doc['source_clocks']) == 1
    assert len(doc['days']) == 2


def test_process_io_reads_current_windows_process():
    values = process_io()
    assert values['read_bytes'] >= 0 and values['write_bytes'] >= 0


def test_tpex_candidate_does_not_claim_t86_reference_and_keeps_clock_rules():
    calendar = [(date(2022, 1, 1) + timedelta(days=i)).isoformat() for i in range(22)]
    prices, flows = {'6488': {}}, {}
    for day in calendar[:21]:
        prices['6488'][day] = [10, 10, 10, 10, 100, 1000]
        flows[('6488', day)] = {'sources': {'historical': {'source_version': 'tpex-3insti-web.v1',
            'quality': 'degraded', 'observed_at': '2026-12-01T00:00:00+00:00', 'available_date': None}},
            'fields': {'foreign_investor_net': {'value': 1, 'status': 'single_source'},
                       'investment_trust_net': {'value': 1, 'status': 'single_source'}}}
    now = datetime(2026, 12, 16, tzinfo=timezone.utc)
    otc = day_matrix(calendar, calendar[21], ['6488'], prices, flows, {}, now, 'tpex')
    listed = day_matrix(calendar, calendar[21], ['6488'], prices, flows, {}, now, 'twse')
    assert otc['rows'][0]['lags']['1']['values']['foreign_net_turnover_ratio_20'] == '0.010000000000'
    assert listed['rows'][0]['lags']['1']['excluded']['foreign_net_turnover_ratio_20'] == 'source_unverified'
    flows[('6488', calendar[20])]['sources']['historical']['available_date'] = calendar[21]
    late = day_matrix(calendar, calendar[21], ['6488'], prices, flows, {}, now, 'tpex')
    assert late['rows'][0]['lags']['1']['excluded']['foreign_net_turnover_ratio_5'] == 'source_unverified'
    assert 'foreign_net_turnover_ratio_5' in late['rows'][0]['lags']['2']['values']
