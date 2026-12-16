"""隔離研究：以內層時間折選參，外層只產生待驗證預測。"""
from __future__ import annotations

from copy import deepcopy
from datetime import datetime, time, timedelta
from decimal import Decimal
import re
from typing import Callable, Mapping, Sequence

from ml_module.research_frozen_evaluation import evaluate_frozen, freeze_predictions
from ml_module.research_outcome_labels import build_outcome_label
from ml_module.research_selected_evaluation import evaluate_selected
from ml_module.research_training_dataset import TAIPEI, TrainingCandidate


def _validate_fold_clocks(fold: dict) -> None:
    """擬合前重核折次與標籤時鐘；來源真實性仍由外部驗證。"""
    cutoff = fold['training_cutoff']
    start, end = fold['test_start'], fold['test_end']
    if (cutoff.utcoffset() is None or start > end
            or cutoff > datetime.combine(start, time.min, TAIPEI)
            or not fold['train']['rows'] or not fold['test']):
        raise ValueError('invalid fold clock or empty fold')
    for row in fold['train']['rows']:
        decision, event, available = (row.get(key) for key in
                                      ('decision_at', 'label_event_at', 'label_available_at'))
        if (not all(isinstance(stamp, datetime) and stamp.utcoffset() is not None
                    for stamp in (decision, event, available))
                or decision >= cutoff or event < decision or available < event or available >= cutoff):
            raise ValueError('training label clock crosses fold cutoff')
    for row in fold['test']:
        if set(row) != {'decision_at', 'symbol', 'features'}:
            raise ValueError('test row contains unsupported or future fields')
        stamp = row.get('decision_at')
        if (not isinstance(stamp, datetime) or stamp.utcoffset() is None
                or not start <= stamp.astimezone(TAIPEI).date() <= end or stamp < cutoff):
            raise ValueError('test decision outside fold')


def _verify_nested_coverage(gate, folds, candidates, sessions, names, mode):
    """所有內外折先完成覆蓋檢查，任一受阻則不啟動任何擬合。"""
    from ml_module.research_nested_coverage_gate import NestedCoverageGate
    if not isinstance(gate, NestedCoverageGate):
        raise ValueError('nested coverage gate required')
    for fold in folds:
        gate.verify(cutoff=fold['training_cutoff'], candidates=candidates,
                    sessions=sessions, features=names, mode=mode)
        gate.verify_rows(rows=fold['train']['rows'], candidates=candidates, features=names, mode=mode)


def _verify_prediction_qualification(gate, rows, candidates, names, mode):
    # 每個決策時點才驗證其測試列，不用未來特徵決定之前的預測。
    gate.verify_rows(rows=rows, candidates=candidates, features=names, mode=mode)


def select_and_freeze_outer(nested: dict, candidates: Sequence[TrainingCandidate], *, sessions: Sequence,
                            model_specs: Mapping[str, str], fit_model: Callable,
                            register_fit: Callable, outcome_verified: Callable | None, mode: str = 'main',
                            stress: str | None = None, selection_metric: str = 'mean_squared_error',
                            top_n: int | None = None, coverage_gate=None) -> dict:
    """以內折 MSE 或固定前 N 名平均標籤選參；外折不讀取結果。

    呼叫端須證明折次、來源、日曆及擬合 callback 的隔離性；雜湊不是事前時鐘證據。
    這個研究函式不輸出正式排序或晉升資格。
    """
    if (not model_specs or any(not isinstance(k, str) or not k.strip() for k in model_specs)
            or any(not isinstance(v, str) or not re.fullmatch(r'[0-9a-f]{64}', v)
                   for v in model_specs.values())):
        raise ValueError('invalid model specifications')
    if hasattr(fit_model, 'spec_hashes') and dict(model_specs) != fit_model.spec_hashes:
        raise ValueError('model specification hash mismatch')
    if (selection_metric not in ('mean_squared_error', 'top_n_mean_target')
            or (selection_metric == 'mean_squared_error' and top_n is not None)
            or (selection_metric == 'top_n_mean_target' and (type(top_n) is not int or top_n < 1))
            or mode not in ('main', 'proxy_sensitivity')
            or stress not in (None, 'loss_50_pct', 'loss_85_pct', 'loss_100_pct')
            or (stress is not None and mode != 'proxy_sensitivity')):
        raise ValueError('invalid selection metric')
    outer, inner = nested['outer'], nested['inner']
    if not inner or outer['training_cutoff'].utcoffset() is None:
        raise ValueError('invalid nested folds')
    _validate_fold_clocks(outer)
    for fold in inner:
        _validate_fold_clocks(fold)
        if (fold['evaluation_latest_exclusive'] != outer['training_cutoff']
                or fold['test_end'] >= outer['test_start']):
            raise ValueError('inner fold crosses outer cutoff')
    candidate_index = {(c.decision_at, c.feature_row.symbol): c for c in candidates}
    if len(candidate_index) != len(candidates):
        raise ValueError('duplicate candidates')
    if not sessions or list(sessions) != sorted(set(sessions)):
        raise ValueError('invalid session calendar')
    session_positions = {day: index for index, day in enumerate(sessions)}
    names = outer['train']['features']
    if (not isinstance(names, (list, tuple)) or not names
            or any(not isinstance(name, str) or not name.strip() for name in names)
            or len(set(names)) != len(names)):
        raise ValueError('invalid fold feature contract')
    _verify_nested_coverage(coverage_gate, [outer, *inner], candidates, sessions, names, mode)
    for fold in [outer, *inner]:
        if list(fold['train']['features']) != list(names):
            raise ValueError('fold feature order differs')
        if fold['train'].get('mode') != mode or fold['train'].get('stress') != stress:
            raise ValueError('fold outcome policy differs')
        for row in [*fold['train']['rows'], *fold['test']]:
            candidate = candidate_index.get((row.get('decision_at'), row.get('symbol')))
            values = row.get('features')
            if (candidate is None or not isinstance(values, (list, tuple)) or len(values) != len(names)
                    or any(type(candidate.feature_row.values.get(name)) not in (int, Decimal)
                           or not Decimal(candidate.feature_row.values[name]).is_finite()
                           or not isinstance(value, Decimal) or not value.is_finite()
                           or value != Decimal(candidate.feature_row.values[name])
                           for name, value in zip(names, values, strict=True))):
                raise ValueError('fold features differ from candidate contract')
        # Fold objects may be persisted or handed across a process boundary. Rebuild
        # training labels from the supplied outcome evidence before any model fit.
        for row in fold['train']['rows']:
            candidate = candidate_index[(row['decision_at'], row['symbol'])]
            outcome = candidate.outcome
            index = session_positions.get(candidate.feature_row.day)
            cutoff = fold['training_cutoff']
            if (outcome is None or index is None or index + 1 >= len(sessions)
                    or outcome.symbol != row['symbol'] or outcome.entry_at.utcoffset() is None
                    or outcome.entry_at.astimezone(TAIPEI).date() != sessions[index + 1]
                    or outcome.entry_at <= row['decision_at']
                    or outcome.event_at != row['label_event_at']
                    or outcome.available_at != row['label_available_at']
                    or outcome_verified is None or outcome_verified(outcome, cutoff) is not True):
                raise ValueError('training outcome evidence differs or is unverified')
            rebuilt = build_outcome_label(outcome, known_at=cutoff, stress=stress)
            if (rebuilt['net_return'] is None or rebuilt['net_return'] != row['target']
                    or rebuilt['basis'] != row['target_basis']):
                raise ValueError('training outcome label differs from evidence')
    known_at = outer['training_cutoff'] - timedelta(microseconds=1)
    def predict_fold(spec_id, fold, fit_key):
        # 每折只擬合一次；逐決策時點提供候選，避免讀到未來日特徵。
        event = {'fit_key': fit_key, 'model_spec_sha256': model_specs[spec_id],
                 'test_start': fold['test_start'].isoformat(), 'test_end': fold['test_end'].isoformat(),
                 'training_cutoff': fold['training_cutoff'].isoformat(),
                 'train_rows': len(fold['train']['rows']), 'selection_metric': selection_metric,
                 'feature_names': list(names), 'top_n': top_n, 'mode': mode, 'stress': stress}
        planned_event = {**event, 'status': 'planned'}
        if register_fit(planned_event) is not True:
            raise ValueError('fit registration rejected')
        try:
            from ml_module.research_nested_trees import TreeFitAdapter
            training_rows = deepcopy(tuple(fold['train']['rows']))
            if isinstance(fit_model, TreeFitAdapter):
                predictor = fit_model(spec_id, training_rows, registrar=register_fit, fit_event=planned_event)
            else:
                predictor = fit_model(spec_id, training_rows)
        except Exception:
            register_fit({**event, 'status': 'fit_failed'})
            raise
        if not callable(predictor):
            register_fit({**event, 'status': 'fit_failed'})
            raise ValueError('model must return a predictor')
        if register_fit({**event, 'status': 'fit_succeeded'}) is not True:
            raise ValueError('fit completion registration rejected')
        predictions = {}
        for stamp in sorted({row['decision_at'] for row in fold['test']}):
            group = tuple(row for row in fold['test'] if row['decision_at'] == stamp)
            _verify_prediction_qualification(coverage_gate, group, candidates, names, mode)
            scores = predictor(deepcopy(group))
            if set(scores) != {(stamp, row['symbol']) for row in group}:
                raise ValueError('per-decision prediction coverage mismatch')
            predictions.update(scores)
        return predictions
    metrics = {}
    for spec_id in sorted(model_specs):
        sum_error, count = Decimal(0), 0
        for fold_index, fold in enumerate(inner):
            names = fold['train']['features']
            scores = predict_fold(spec_id, fold, f'inner:{fold_index}:{spec_id}')
            raw, digest = freeze_predictions(fold['test'], scores, model_spec_sha256=model_specs[spec_id],
                                             feature_names=names)
            keys = [(row['decision_at'], row['symbol']) for row in fold['test']]
            if selection_metric == 'top_n_mean_target':
                evaluated = evaluate_selected(raw, digest, [candidate_index[k] for k in keys if k in candidate_index],
                    top_n=top_n, sessions=sessions, known_at=known_at,
                    latest_exclusive=outer['training_cutoff'], outcome_verified=outcome_verified,
                    mode=mode, stress=stress)
                for day in evaluated['days']:
                    if day['status'] != 'complete':
                        raise ValueError('selected outcome pending; cannot choose model')
                    sum_error += sum((row['target'] for row in day['rows']), Decimal(0)) / top_n
                    count += 1
                continue
            try:
                outcomes = [candidate_index[key] for key in keys]
            except KeyError as exc:
                raise ValueError('missing inner outcome candidate') from exc
            evaluated = evaluate_frozen(raw, digest, outcomes, sessions=sessions, known_at=known_at,
                                        latest_exclusive=outer['training_cutoff'],
                                        outcome_verified=outcome_verified, mode=mode, stress=stress)
            for row in evaluated['rows']:
                sum_error += (row['score'] - row['target']) ** 2
                count += 1
        if not count:
            raise ValueError('no inner evaluations')
        metrics[spec_id] = ({'mean_squared_error': sum_error / count, 'count': count}
                            if selection_metric == 'mean_squared_error' else
                            {'mean_selected_target': sum_error / count, 'decision_count': count})
    selected = min(metrics, key=(lambda key: (metrics[key]['mean_squared_error'], key))
                   if selection_metric == 'mean_squared_error' else
                   (lambda key: (-metrics[key]['mean_selected_target'], key)))
    scores = predict_fold(selected, outer, f'outer:{selected}')
    raw, digest = freeze_predictions(outer['test'], scores, model_spec_sha256=model_specs[selected],
                                     feature_names=outer['train']['features'])
    return {'selected_spec': selected, 'inner_metrics': metrics, 'outer_frozen': raw,
            'outer_sha256': digest, 'candidate_only': True, 'formal_pit': False,
            'promotion_eligible': False, 'selection_metric': selection_metric, 'top_n': top_n,
            'limitations': 'callback 隔離、真實來源與預測事前收據須由外部證明；外層尚未評估；前 N 平均標籤非帳戶報酬'}
