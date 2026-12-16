import pytest

from scripts.research.build_h20_exploratory_fold_input import join_train


def test_preserves_unresolved_and_purges_at_cutoff():
    feature = {'symbol': '2330', 'status': 'candidate', 'features': {'x': '1'}}
    outcome = {'symbol': '2330', 'assumed_label_maturity_at': '2022-01-02T13:30:00+08:00',
               'scenario_state': 'price_only_assumption', 'assumed_net_return': '0.1'}
    assert join_train(feature, outcome)['target'] == '0.1'
    outcome['assumed_label_maturity_at'] = '2022-01-03T00:00:00+08:00'
    assert join_train(feature, outcome)['reasons'] == ['outcome_not_mature']
    outcome['scenario_state'] = 'unresolved'
    assert join_train(feature, outcome)['target'] is None
    with pytest.raises(ValueError, match='symbol'):
        join_train(feature, {**outcome, 'symbol': '2317'})
