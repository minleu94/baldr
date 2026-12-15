"""固定完整候選後評估前 N 名；未知結果保持待核驗，不遞補。"""
from __future__ import annotations

from collections import defaultdict
from datetime import date, datetime
from decimal import Decimal
import hashlib
import json
import re
from typing import Callable, Sequence

from ml_module.research_frozen_evaluation import evaluate_frozen
from ml_module.research_outcome_labels import OutcomeEvidence
from ml_module.research_training_dataset import TrainingCandidate


def select_frozen_predictions(raw: bytes, expected_sha256: str, *, top_n: int) -> tuple[dict, list]:
    """只驗證與排序凍結候選；不讀取標籤或宣稱預測事前存在。"""
    if hashlib.sha256(raw).hexdigest() != expected_sha256 or type(top_n) is not int or top_n < 1:
        raise ValueError('invalid selected evaluation scope')
    doc = json.loads(raw)
    names = doc.get('feature_names')
    if (doc.get('schema') != 'baldr.research.frozen_predictions.v2'
            or doc.get('candidate_only') is not True or doc.get('formal_pit') is not False
            or doc.get('promotion_eligible') is not False
            or not isinstance(doc.get('model_spec_sha256'), str)
            or not re.fullmatch('[0-9a-f]{64}', doc['model_spec_sha256'])
            or not isinstance(names, list) or not names
            or any(not isinstance(name, str) or not name.strip() for name in names)
            or len(set(names)) != len(names) or not isinstance(doc.get('rows'), list) or not doc['rows']):
        raise ValueError('invalid frozen governance or features')
    grouped = defaultdict(list)
    identities = set()
    for row in doc['rows']:
        stamp = datetime.fromisoformat(row['decision_at'])
        symbol = row['symbol']
        features = row['features']
        if not isinstance(row['score'], str):
            raise ValueError('invalid frozen score')
        score = Decimal(row['score'])
        key = (stamp, symbol)
        if (stamp.utcoffset() is None or not isinstance(symbol, str) or not symbol.strip()
                or key in identities or not score.is_finite() or not isinstance(features, list)
                or len(features) != len(names)
                or any(not isinstance(x, str) or not Decimal(x).is_finite() for x in features)):
            raise ValueError('invalid frozen candidate')
        identities.add(key)
        grouped[stamp].append((symbol, score, row))
    chosen_groups = []
    for stamp, rows in sorted(grouped.items()):
        if len(rows) < top_n:
            raise ValueError('insufficient frozen candidates')
        chosen_groups.append((stamp, sorted(rows, key=lambda item: (-item[1], item[0]))[:top_n]))
    return doc, chosen_groups


def evaluate_selected(raw: bytes, expected_sha256: str, candidates: Sequence[TrainingCandidate], *,
                      top_n: int, sessions: Sequence[date], known_at: datetime, latest_exclusive: datetime,
                      outcome_verified: Callable[[OutcomeEvidence, datetime], bool] | None = None,
                      mode: str = 'main', stress: str | None = None) -> dict:
    """每個決策時點先選固定前 N 名；僅入選結果未成熟時，該日保留 pending。"""
    if (known_at.utcoffset() is None or latest_exclusive.utcoffset() is None
            or known_at >= latest_exclusive or not sessions or list(sessions) != sorted(set(sessions))
            or mode not in ('main', 'proxy_sensitivity') or (stress is not None and mode != 'proxy_sensitivity')
            or stress not in (None, 'loss_50_pct', 'loss_85_pct', 'loss_100_pct')):
        raise ValueError('invalid selected evaluation scope')
    doc, chosen_groups = select_frozen_predictions(raw, expected_sha256, top_n=top_n)
    indexed = {(c.decision_at, c.feature_row.symbol): c for c in candidates}
    if len(indexed) != len(candidates):
        raise ValueError('duplicate outcome candidate')
    results = []
    for stamp, chosen in chosen_groups:
        symbols = [item[0] for item in chosen]
        report = {'decision_at': stamp, 'selected': symbols, 'status': 'pending', 'rows': None}
        if any((stamp, symbol) not in indexed for symbol in symbols):
            report['reason'] = 'selected_candidate_missing'
            results.append(report)
            continue
        selected_doc = {**doc, 'rows': [item[2] for item in chosen]}
        selected_raw = json.dumps(selected_doc, sort_keys=True, ensure_ascii=False,
                                  separators=(',', ':')).encode('utf8')
        try:
            outcome = evaluate_frozen(selected_raw, hashlib.sha256(selected_raw).hexdigest(),
                                      [indexed[(stamp, symbol)] for symbol in symbols], sessions=sessions,
                                      known_at=known_at, latest_exclusive=latest_exclusive,
                                      outcome_verified=outcome_verified, mode=mode, stress=stress)
        except ValueError as exc:
            if str(exc) not in ('unverified or immature outcome', 'unresolved outcome'):
                raise
            report['reason'] = str(exc)
        else:
            report.update(status='complete', rows=outcome['rows'])
        results.append(report)
    return {'prediction_sha256': expected_sha256, 'top_n': top_n, 'days': results,
            'candidate_only': True, 'formal_pit': False, 'promotion_eligible': False,
            'limitation': '未證明預測事前固定、來源、完整母體或可成交；pending 不可填零或按事後結果挑日'}
