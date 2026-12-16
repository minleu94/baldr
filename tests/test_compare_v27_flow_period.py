import pytest

from scripts.research.compare_v27_flow_period import compare_days


def row(symbol, value):
    values = {'foreign_net_turnover_ratio_20': value} if value is not None else {}
    return {'symbol': symbol, 'lags': {lag: {'values': values} for lag in ('1', '2')}}


def test_same_pool_comparison_reports_ambiguous_missing_and_additions():
    def day(rows):
        return {'decision_at': '2022-01-20T21:20:00+08:00', 'universe': len(rows), 'rows': rows}
    name = 'foreign_net_turnover_ratio_20'
    old = {'2022-01-20': {'a': {'values': {name: '1'}, 'available_dates': {name: '2022-01-19'}},
                          'b': {'values': {name: '2'}, 'available_dates': {name: '2022-01-21'}}}}
    result = compare_days([day([row('a', '1'), row('b', None), row('c', '3'), row('d', None)])],
                          [day([row('a', None), row('b', '2'), row('c', '3'), row('d', None)])], old)
    assert result['totals']['1'][name] == {'equal': 1, 'added_candidate': 1,
                                            'both_sources_ambiguous': 1, 'both_missing': 1}
    assert result['stock_days'] == 4 and result['training_authorized'] is False
    with pytest.raises(ValueError, match='stock order mismatch'):
        compare_days([day([row('a', '1')])], [day([row('b', '1')])], old)
