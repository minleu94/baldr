from scripts.research.compare_h20_archived_model_pairs import compare_pair


def test_pair_is_pending_if_either_model_has_unresolved_slot():
    top = [str(i).zfill(2) for i in range(10)]
    rows = [{'symbol': symbol, 'scenario_state': 'price_only_assumption', 'assumed_net_return': '0.1'}
            for symbol in top]
    assert compare_pair(top, top, rows)['common_complete'] is True
    rows[0]['scenario_state'] = 'unresolved'
    result = compare_pair(top, top, rows)
    assert result['common_complete'] is False
    assert result['hgb']['assumed_mean_net_return'] is None
