import pytest

from scripts.research.compare_h20_archived_models_rule import model_day


def test_archived_order_keeps_missing_slot_and_rejects_duplicates():
    top = [str(i).zfill(2) for i in range(10)]
    outcomes = [{'symbol': symbol, 'scenario_state': 'price_only_assumption',
                 'assumed_net_return': '0.1'} for symbol in top]
    assert model_day(top, outcomes)['assumed_mean_net_return'] == '0.1'
    outcomes[0]['scenario_state'] = 'unresolved'
    result = model_day(top, outcomes)
    assert result['state'] == 'pending' and result['slots'][0]['symbol'] == '00'
    with pytest.raises(ValueError, match='duplicated'):
        model_day(['00'] * 10, outcomes)
