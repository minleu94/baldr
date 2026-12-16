from scripts.research.compare_h20_common_feature_profiles import compare, PROFILES


def test_every_profile_must_be_complete_on_the_same_day():
    row = {'day': '2022-01-03', 'common_complete': True,
           'hgb': {'state': 'price_scenario_complete', 'assumed_mean_net_return': '0.1'},
           'lgbm': {'state': 'price_scenario_complete', 'assumed_mean_net_return': '0.2'}}
    doc = {'formal_pit': False, 'profiles': {name: {'days': [dict(row)]} for name in PROFILES}}
    assert compare(doc)['counts']['common_complete'] == 1
    doc['profiles']['full']['days'][0] = {**row, 'common_complete': False,
        'hgb': {'state': 'pending', 'assumed_mean_net_return': None}}
    result = compare(doc)
    assert result['counts']['pending'] == 1 and result['conditional_means'] == {}
