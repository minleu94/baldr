import pytest

from scripts.research.compare_flow_period_candidates import compare


def row(symbol, has):
    return {'symbol': symbol, 'lags': {lag: {'values': {'foreign_net_turnover_ratio_20': '1'} if has else {}}
                                      for lag in ('1', '2')}}


def test_comparison_preserves_denominator_and_ambiguous_overlap():
    def doc(rows):
        return {'days': [{'decision_at': '2022-01-20', 'universe': len(rows), 'rows': rows}]}
    result = compare(doc([row('1', True), row('2', False), row('3', True), row('4', False)]),
                     doc([row('1', False), row('2', True), row('3', True), row('4', False)]))
    assert result['totals']['1']['foreign_net_turnover_ratio_20'] == {
        'listed_only': 1, 'otc_only': 1, 'both_ambiguous': 1, 'neither': 1}
    assert result['stock_days'] == 4
    assert result['training_authorized'] is False
    with pytest.raises(ValueError, match='stock order mismatch'):
        compare(doc([row('1', True)]), doc([row('2', True)]))
