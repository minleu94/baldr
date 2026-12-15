"""隔離研究：先固定完整候選與分數，再按截止時點讀標籤。"""
from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
import hashlib
import json
import re
from typing import Callable, Mapping, Sequence

from ml_module.research_outcome_labels import OutcomeEvidence, build_outcome_label
from ml_module.research_training_dataset import TrainingCandidate

TAIPEI = timezone(timedelta(hours=8))


def freeze_predictions(test_rows: Sequence[dict], scores: Mapping[tuple[datetime, str], Decimal], *,
                       model_spec_sha256: str, feature_names: Sequence[str]) -> tuple[bytes, str]:
    """固定候選、特徵順序及數值、原始分數與模型規格；需事前留存收據。"""
    if (not re.fullmatch(r'[0-9a-f]{64}', model_spec_sha256) or not feature_names
            or any(not isinstance(name, str) or not name.strip() for name in feature_names)
            or len(set(feature_names)) != len(feature_names)):
        raise ValueError('invalid model spec digest')
    identities = [(row['decision_at'], row['symbol']) for row in test_rows]
    if not identities or len(set(identities)) != len(identities) or set(identities) != set(scores):
        raise ValueError('prediction coverage mismatch')
    rows = []
    indexed = {(row['decision_at'], row['symbol']): row for row in test_rows}
    for stamp, symbol in sorted(identities):
        score = scores[(stamp, symbol)]
        values = indexed[(stamp, symbol)].get('features')
        if (stamp.utcoffset() is None or not symbol.strip() or not isinstance(score, Decimal)
                or not score.is_finite() or not isinstance(values, (tuple, list))
                or len(values) != len(feature_names)
                or any(not isinstance(value, Decimal) or not value.is_finite() for value in values)):
            raise ValueError('invalid prediction')
        rows.append({'decision_at': stamp.isoformat(), 'symbol': symbol, 'score': str(score),
                     'features': [str(value) for value in values]})
    payload = {'schema': 'baldr.research.frozen_predictions.v2', 'model_spec_sha256': model_spec_sha256,
               'feature_names': list(feature_names),
               'candidate_only': True, 'formal_pit': False, 'promotion_eligible': False, 'rows': rows}
    raw = json.dumps(payload, sort_keys=True, ensure_ascii=False, separators=(',', ':')).encode('utf8')
    return raw, hashlib.sha256(raw).hexdigest()


def evaluate_frozen(raw: bytes, expected_sha256: str, candidates: Sequence[TrainingCandidate], *,
                    sessions: Sequence[date], known_at: datetime, latest_exclusive: datetime,
                    outcome_verified: Callable[[OutcomeEvidence, datetime], bool] | None = None,
                    mode: str = 'main', stress: str | None = None) -> dict:
    """完整評估固定名單，任一標籤缺失／未成熟即拒絕；不做事後替換。"""
    if (hashlib.sha256(raw).hexdigest() != expected_sha256 or known_at.utcoffset() is None
            or latest_exclusive.utcoffset() is None or known_at >= latest_exclusive
            or not sessions or list(sessions) != sorted(set(sessions))
            or mode not in ('main', 'proxy_sensitivity') or (stress is not None and mode != 'proxy_sensitivity')):
        raise ValueError('invalid frozen receipt, cutoff or calendar')
    doc = json.loads(raw)
    if (doc.get('schema') != 'baldr.research.frozen_predictions.v2'
            or doc.get('candidate_only') is not True or doc.get('formal_pit') is not False
            or doc.get('promotion_eligible') is not False):
        raise ValueError('invalid frozen governance')
    names = doc.get('feature_names')
    if (not isinstance(names, list) or not names
            or any(not isinstance(name, str) or not name.strip() for name in names)
            or len(set(names)) != len(names)):
        raise ValueError('invalid frozen feature names')
    indexed = {(c.decision_at.isoformat(), c.feature_row.symbol): c for c in candidates}
    if len(indexed) != len(candidates):
        raise ValueError('duplicate outcome candidate')
    positions = {day: i for i, day in enumerate(sessions)}
    seen = set()
    result = []
    for frozen in doc['rows']:
        key = (frozen['decision_at'], frozen['symbol'])
        if key in seen or key not in indexed:
            raise ValueError('missing or duplicate frozen candidate')
        seen.add(key)
        candidate = indexed[key]
        stamp, row, outcome = candidate.decision_at, candidate.feature_row, candidate.outcome
        frozen_values = frozen.get('features')
        if (not isinstance(frozen_values, list) or len(frozen_values) != len(names)
                or any(type(row.values.get(name)) not in (int, Decimal)
                       or not Decimal(row.values[name]).is_finite()
                       or not isinstance(value, str) or not Decimal(value).is_finite()
                       or Decimal(value) != Decimal(row.values[name])
                       for name, value in zip(names, frozen_values, strict=True))):
            raise ValueError('frozen feature mismatch')
        i = positions.get(row.day)
        if (stamp.utcoffset() is None or stamp.astimezone(TAIPEI).date() != row.day
                or outcome is None or outcome.symbol != row.symbol or i is None or i + 1 >= len(sessions)
                or outcome.entry_at.utcoffset() is None or outcome.entry_at <= stamp
                or outcome.entry_at.astimezone(TAIPEI).date() != sessions[i + 1]
                or outcome.available_at.utcoffset() is None or outcome.available_at > known_at
                or outcome.available_at >= latest_exclusive
                or outcome_verified is None or outcome_verified(outcome, known_at) is not True):
            raise ValueError('unverified or immature outcome')
        label = build_outcome_label(outcome, known_at=known_at, stress=stress)
        if label['net_return'] is None:
            raise ValueError('unresolved outcome')
        score = Decimal(frozen['score'])
        if not score.is_finite():
            raise ValueError('invalid frozen score')
        result.append({'decision_at': stamp, 'symbol': row.symbol, 'score': score,
                       'target': label['net_return'], 'target_basis': label['basis']})
    if not result or seen != set(indexed):
        raise ValueError('frozen candidate coverage mismatch')
    return {'rows': result, 'prediction_sha256': expected_sha256, 'candidate_only': True,
            'formal_pit': False, 'promotion_eligible': False, 'mode': mode, 'stress': stress,
            'limitation': '雜湊本身不證明預測早於標籤固定；需獨立不可竄改收據及來源驗證'}
