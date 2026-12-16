"""隔離探索折的逐次登錄、樹模型擬合與事後預測凍結。"""
from copy import deepcopy
from datetime import date, datetime, time, timezone, timedelta
from decimal import Decimal
from typing import Callable

from ml_module.research_exploratory_cv import FEATURES, FLOW_FEATURES
from ml_module.research_frozen_evaluation import freeze_predictions
from ml_module.research_nested_registry import NestedFitRegistrar
from ml_module.research_nested_trees import TreeFitAdapter

TAIPEI = timezone(timedelta(hours=8))


def run_fold(fold: dict, *, start: date, end: date, registrar: NestedFitRegistrar,
             verify_input: Callable, fit_key_prefix: str) -> dict:
    """來源及假設須由呼叫端先核；函式不授任何雲端傳輸權。"""
    if (not isinstance(registrar, NestedFitRegistrar) or not callable(verify_input)
            or not isinstance(fit_key_prefix, str) or not fit_key_prefix.strip()
            or not isinstance(start, date) or not isinstance(end, date) or start > end
            or fold.get('formal_pit') is not False or fold.get('training_authorized') is not False
            or fold.get('cloud_upload_authorized') is not False):
        raise ValueError('invalid exploratory run scope')
    cutoff = datetime.combine(start, time.min, TAIPEI)
    if fold.get('cutoff') != cutoff or verify_input(fold) is not True:
        raise ValueError('exploratory source not verified')
    train, predict = fold.get('train'), fold.get('predict')
    if not train or not predict:
        raise ValueError('empty exploratory fold')
    feature_names = tuple(fold.get('feature_names', FEATURES))
    if feature_names not in (FEATURES, FEATURES + FLOW_FEATURES):
        raise ValueError('invalid exploratory feature order')
    if (feature_names == FEATURES + FLOW_FEATURES and fold.get('flow_lag') not in ('1', '2')
            or feature_names == FEATURES and (fold.get('flow_lag') is not None
                                              or fold.get('require_flow_lag') not in (None, '1', '2'))):
        raise ValueError('invalid exploratory lag')
    for row in train:
        decision, maturity = row.get('decision_at'), row.get('assumed_maturity_at')
        if (not isinstance(decision, datetime) or decision.utcoffset() is None
                or not isinstance(maturity, datetime) or maturity.utcoffset() is None
                or not decision < maturity < cutoff):
            raise ValueError('training clock mismatch')
    keys = []
    for row in predict:
        stamp = row.get('decision_at')
        if (set(row) != {'decision_at', 'symbol', 'features'} or not isinstance(stamp, datetime)
                or stamp.utcoffset() is None or not start <= stamp.astimezone(TAIPEI).date() <= end):
            raise ValueError('prediction row contains invalid or future fields')
        keys.append((stamp, row['symbol']))
    if len(keys) != len(set(keys)):
        raise ValueError('duplicate prediction identity')
    adapter = TreeFitAdapter()
    outputs = {}
    for family in ('hgb', 'lgbm'):
        lag = fold.get('flow_lag') or fold.get('require_flow_lag') or 'none'
        pool = 'flow' if feature_names == FEATURES + FLOW_FEATURES else 'price'
        event = {'fit_key': f'{fit_key_prefix}:{pool}:lag-{lag}:{family}', 'model_spec_sha256': adapter.spec_hashes[family],
                 'test_start': start.isoformat(), 'test_end': end.isoformat(),
                 'training_cutoff': cutoff.isoformat(), 'train_rows': len(train),
                 'status': 'planned', 'selection_metric': 'mean_squared_error',
                 'feature_names': list(feature_names), 'top_n': None,
                 'mode': 'proxy_sensitivity', 'stress': None}
        if registrar(event) is not True:
            raise ValueError('fit registration failed')
        try:
            predictor = adapter(family, deepcopy(tuple(train)), registrar=registrar, fit_event=event)
        except Exception:
            registrar({**event, 'status': 'fit_failed'})
            raise
        if registrar({**event, 'status': 'fit_succeeded'}) is not True:
            raise ValueError('fit completion not recorded')
        scores = {}
        for stamp in sorted({row['decision_at'] for row in predict}):
            daily = tuple(row for row in predict if row['decision_at'] == stamp)
            result = predictor(deepcopy(daily))
            if set(result) != {(stamp, row['symbol']) for row in daily}:
                raise ValueError('prediction coverage mismatch')
            scores.update(result)
        raw, digest = freeze_predictions(predict, scores, model_spec_sha256=adapter.spec_hashes[family],
                                         feature_names=feature_names)
        outputs[family] = {'predictions': raw, 'sha256': digest}
    return {'models': outputs, 'candidate_only': True, 'formal_pit': False,
            'cloud_upload_authorized': False, 'promotion_eligible': False}
