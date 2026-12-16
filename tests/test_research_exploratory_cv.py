from datetime import date, timedelta

from ml_module.research_exploratory_cv import CREDIT_FEATURES, FLOW_FEATURES, prepare_fold


def test_purge_maturity_and_prediction_pool_do_not_use_future_results():
    dates = [date(2021, 1, 1) + timedelta(days=i) for i in range(8)]
    batches = []
    for day in dates:
        rows = [{'symbol': '1', 'features': {'amount_ratio_5_20': '1', 'mean_intraday_range_20': '0.1'},
                 'candidate_state': 'eligible_assumption', 'assumed_label_maturity_at': (day + timedelta(days=1)).isoformat() + 'T13:30:00+08:00', 'target': '0.02'}]
        batches.append({'day': day.isoformat(), 'window_last': (day - timedelta(days=1)).isoformat(),
                        'group': 'train', 'rows': rows})
    doc = {'metadata': {'formal_pit': False, 'cloud_upload_authorized': False}, 'days': batches}
    batches[3]['rows'][0]['assumed_label_maturity_at'] = dates[5].isoformat() + 'T00:00:00+08:00'
    result = prepare_fold(doc, start=dates[5], end=dates[6], purge_sessions=1)
    assert len(result['train']) == 3 and len(result['predict']) == 2
    assert result['counts']['training_not_mature'] == 1
    batches[5]['rows'][0].update(candidate_state='excluded', target=None, assumed_label_maturity_at='corrupt')
    assert prepare_fold(doc, start=dates[5], end=dates[6], purge_sessions=1)['predict'] == result['predict']
    assert all('target' not in row for row in result['predict'])


def test_price_and_flow_use_same_pool_and_lag_without_outcome_selection():
    dates = [date(2021, 1, 1) + timedelta(days=i) for i in range(5)]
    batches = []
    for day in dates:
        vals = {name: {'source_state': 'listed', 'value': '1'} for name in FLOW_FEATURES}
        row = {'symbol': '1', 'features': {'amount_ratio_5_20': '1', 'mean_intraday_range_20': '0.1'},
               'flow_lags': {'1': vals, '2': {name: {'source_state': 'missing', 'value': None}
                                                  for name in FLOW_FEATURES}},
               'candidate_state': 'eligible_assumption', 'assumed_label_maturity_at': (day + timedelta(days=1)).isoformat() + 'T13:30:00+08:00', 'target': '0.02'}
        batches.append({'day': day.isoformat(), 'window_last': (day - timedelta(days=1)).isoformat(),
                        'group': 'train', 'rows': [row]})
    doc = {'metadata': {'formal_pit': False, 'cloud_upload_authorized': False}, 'days': batches}
    price = prepare_fold(doc, start=dates[3], end=dates[4], purge_sessions=1, require_flow_lag='1')
    flow = prepare_fold(doc, start=dates[3], end=dates[4], purge_sessions=1, feature_mode='flow', flow_lag='1')
    assert [(r['decision_at'], r['symbol']) for r in price['train']] == [(r['decision_at'], r['symbol']) for r in flow['train']]
    assert [(r['decision_at'], r['symbol']) for r in price['predict']] == [(r['decision_at'], r['symbol']) for r in flow['predict']]
    assert len(price['predict'][0]['features']) == 2 and len(flow['predict'][0]['features']) == 8
    missing = prepare_fold(doc, start=dates[3], end=dates[4], purge_sessions=1, feature_mode='flow', flow_lag='2')
    assert not missing['predict'] and missing['counts']['prediction_missing_flow'] == 2
    batches[3]['rows'][0]['flow_lags']['1'][FLOW_FEATURES[0]] = {'source_state': 'otc', 'value': '1'}
    mixed = prepare_fold(doc, start=dates[3], end=dates[4], purge_sessions=1, feature_mode='flow', flow_lag='1')
    assert len(mixed['predict']) == 1 and mixed['counts']['prediction_missing_flow'] == 1


def test_credit_comparison_uses_same_pool_without_future_outcome():
    dates = [date(2021, 1, 1) + timedelta(days=i) for i in range(5)]
    batches = []
    for day in dates:
        flow = {name: {'source_state': 'listed', 'value': '1'} for name in FLOW_FEATURES}
        row = {'symbol': '1', 'features': {'amount_ratio_5_20': '1', 'mean_intraday_range_20': '0.1'},
               'flow_lags': {'1': flow}, 'credit_factor_lags': {'1': {'values': {name: '0.2' for name in CREDIT_FEATURES}}},
               'candidate_state': 'eligible_assumption', 'assumed_label_maturity_at': (day + timedelta(days=1)).isoformat() + 'T13:30:00+08:00', 'target': '0.02'}
        batches.append({'day': day.isoformat(), 'window_last': (day - timedelta(days=1)).isoformat(),
                        'group': 'train', 'rows': [row]})
    doc = {'metadata': {'formal_pit': False, 'cloud_upload_authorized': False}, 'days': batches}
    kwargs = dict(start=dates[3], end=dates[4], purge_sessions=1, require_credit_lag='1')
    price = prepare_fold(doc, require_flow_lag='1', **kwargs)
    flow = prepare_fold(doc, feature_mode='flow', flow_lag='1', **kwargs)
    credit = prepare_fold(doc, feature_mode='flow_credit', flow_lag='1', **kwargs)
    for group in ('train', 'predict'):
        keys = lambda x: [(r['decision_at'], r['symbol']) for r in x[group]]
        assert keys(price) == keys(flow) == keys(credit)
    assert len(credit['predict'][0]['features']) == 10
    batches[3]['rows'][0]['target'] = '9999'
    assert prepare_fold(doc, feature_mode='flow_credit', flow_lag='1', **kwargs)['predict'] == credit['predict']
    batches[3]['rows'][0]['credit_factor_lags']['1']['values'].pop(CREDIT_FEATURES[0])
    assert len(prepare_fold(doc, feature_mode='flow_credit', flow_lag='1', **kwargs)['predict']) == 1
