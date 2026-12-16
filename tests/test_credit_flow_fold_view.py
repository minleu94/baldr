import pytest

from scripts.research.credit_flow_fold_view import credit_complete, join_day, join_factor_day


def test_credit_view_uses_common_calendar_and_keeps_test_row_without_target():
    days = ['2022-01-03', '2022-01-04', '2022-01-05']
    base = {'day': days[2], 'rows': [{'symbol': '1', 'features': {}}]}
    fields = {name: {'status': 'retrospective_candidate', 'value': 0}
              for name in ('margin_balance', 'short_balance')}
    credit = {'decision_at': days[2] + 'T21:20:00+08:00', 'rows': [{'symbol': '1',
              'lags': {'1': {'source_day': days[1], 'fields': fields},
                       '2': {'source_day': days[0], 'fields': fields}}}]}
    row = list(join_day(base, credit, days))[0]
    assert credit_complete(row, '1') and 'target' not in row
    credit['rows'][0]['lags']['1']['source_day'] = days[0]
    with pytest.raises(ValueError, match='date'):
        list(join_day(base, credit, days))


def test_credit_factor_join_checks_symbol_and_both_calendar_offsets():
    from datetime import date, timedelta
    days = [(date(2021, 1, 1) + timedelta(days=i)).isoformat() for i in range(30)]
    base = {'day': days[25], 'rows': [{'symbol': '1'}]}
    factor = {'day': days[25], 'rows': [{'symbol': '1', 'lags': {
        '1': {'source_day': days[24], 'prior_source_day': days[4], 'values': {'x': '1'}},
        '2': {'source_day': days[23], 'prior_source_day': days[3], 'values': {'x': '1'}}}}]}
    assert list(join_factor_day(base, factor, days))[0]['credit_factor_lags']['1']['values']['x'] == '1'
    factor['rows'][0]['lags']['1']['prior_source_day'] = days[5]
    with pytest.raises(ValueError, match='prior source date'):
        list(join_factor_day(base, factor, days))
