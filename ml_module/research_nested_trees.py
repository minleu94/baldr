"""巢狀研究使用的固定樹模型；浮點只在隔離的 ML 擬合邊界。"""
from __future__ import annotations

from decimal import Decimal
import math

import numpy as np

from ml_module.research_trial_registry import canonical_hash


TREE_SPECS = {
    'hgb': {'family': 'sklearn_hist_gradient_boosting', 'max_iter': 100,
            'learning_rate': '0.05', 'max_leaf_nodes': 15, 'l2_regularization': '8',
            'early_stopping': False, 'random_state': 20261123},
    'lgbm': {'family': 'lightgbm_regressor', 'n_estimators': 140, 'learning_rate': '0.035',
             'num_leaves': 15, 'min_child_samples': 50, 'reg_lambda': '10',
             'random_state': 20261123, 'n_jobs': 4, 'verbosity': -1,
             'deterministic': True, 'force_col_wise': True},
}


class TreeFitAdapter:
    """固定模型參數的研究 callback；特徵與標籤皆須已依決策時鐘篩選。"""

    def __init__(self, families=('hgb', 'lgbm')):
        if not families or len(set(families)) != len(families) or any(x not in TREE_SPECS for x in families):
            raise ValueError('invalid tree families')
        self._specs = {key: dict(TREE_SPECS[key]) for key in families}
        self.spec_hashes = {key: canonical_hash(spec) for key, spec in self._specs.items()}

    def __call__(self, spec_id, train, *, registrar=None, fit_event=None):
        from ml_module.research_nested_registry import NestedFitRegistrar
        if not isinstance(registrar, NestedFitRegistrar) or not isinstance(fit_event, dict):
            raise ValueError('persisted fit registration required')
        if (fit_event.get('model_spec_sha256') != self.spec_hashes.get(spec_id)
                or fit_event.get('train_rows') != len(train)):
            raise ValueError('fit plan does not match model or training rows')
        registrar.require_planned(fit_event)
        spec = dict(self._specs[spec_id])
        if canonical_hash(spec) != self.spec_hashes[spec_id]:
            raise ValueError('tree specification changed')
        family = spec.pop('family')
        for key in ('learning_rate', 'l2_regularization', 'reg_lambda'):
            if key in spec:
                spec[key] = float(spec[key])
        if family == 'sklearn_hist_gradient_boosting':
            from sklearn.ensemble import HistGradientBoostingRegressor
            model = HistGradientBoostingRegressor(**spec)
        elif family == 'lightgbm_regressor':
            from lightgbm import LGBMRegressor
            model = LGBMRegressor(**spec)
        else:
            raise ValueError('unknown tree family')
        def matrix(rows):
            if not rows or not rows[0]['features']:
                raise ValueError('empty features')
            width = len(rows[0]['features'])
            if any(len(row['features']) != width or any(not isinstance(v, Decimal) or not v.is_finite()
                    for v in row['features']) for row in rows):
                raise ValueError('invalid feature matrix')
            values = np.asarray([row['features'] for row in rows], dtype=np.float64)
            if not np.isfinite(values).all():
                raise ValueError('nonfinite float feature')
            return values
        x = matrix(train)
        training_width = x.shape[1]
        if len(fit_event['feature_names']) != training_width:
            raise ValueError('fit plan feature width differs from training')
        if any(not isinstance(row['target'], Decimal) or not row['target'].is_finite() for row in train):
            raise ValueError('invalid training target')
        y = np.asarray([row['target'] for row in train], dtype=np.float64)
        if not np.isfinite(y).all():
            raise ValueError('nonfinite float target')
        if family == 'lightgbm_regressor':
            import pandas as pd
            columns = [f'feature_{index:05d}' for index in range(training_width)]
            x = pd.DataFrame(x, columns=columns)
        model.fit(x, y)
        if family == 'sklearn_hist_gradient_boosting' and model.do_early_stopping_:
            raise ValueError('random early stopping forbidden')
        def predict(rows):
            if len({row['decision_at'] for row in rows}) != 1:
                raise ValueError('prediction must cover one decision time')
            values = matrix(rows)
            if values.shape[1] != training_width:
                raise ValueError('prediction feature width differs from training')
            if family == 'lightgbm_regressor':
                values = pd.DataFrame(values, columns=columns)
            scores = model.predict(values)
            if len(scores) != len(rows) or not all(math.isfinite(value) for value in scores):
                raise ValueError('invalid tree predictions')
            return {(row['decision_at'], row['symbol']): Decimal(str(value))
                    for row, value in zip(rows, scores, strict=True)}
        return predict
