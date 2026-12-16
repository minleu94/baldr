from scripts.research.evaluate_h20_exploratory_rule import evaluate_day


def test_missing_top_slot_stays_pending_and_is_not_replaced():
    predictions = [{'symbol': str(i).zfill(2), 'score': str(20-i)} for i in range(11)]
    outcomes = [{'symbol': str(i).zfill(2), 'scenario_state': 'price_only_assumption',
                 'assumed_net_return': '0.1'} for i in range(11)]
    assert evaluate_day(predictions, outcomes)['assumed_mean_net_return'] == '0.1'
    outcomes[0]['scenario_state'] = 'unresolved'
    result = evaluate_day(predictions, outcomes)
    assert result['state'] == 'pending' and result['assumed_mean_net_return'] is None
    assert result['slots'][0]['symbol'] == '00' and all(row['symbol'] != '10' for row in result['slots'])
