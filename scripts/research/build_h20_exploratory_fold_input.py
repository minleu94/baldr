"""接合事後價量及歷史價格情境，保留外折分母；不授模型或雲端資格。"""
from collections import Counter
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation
import gzip
import hashlib
import io
import json

from scripts.research.audit_sleeve_replay_inputs import read_pinned
from scripts.research.build_h20_exploratory_price_features import DESTINATION as FEATURES
from scripts.research.build_h20_price_scenarios_training import DESTINATION as OUTCOMES
from scripts.research.build_universe_top300_diff import process_io

FEATURE_SHA = '15d41f0e74ea58fd536aec285716cff10babf5128c248af99b79e4ab75c1983b'
OUTCOME_SHA = '1cbe07f6d7315d6d049776c6d659100213fc95a9655a37f25fb46b6f4dc458c0'
DESTINATION = FEATURES.with_name('h20_exploratory_fold_input_2022_v1.json.gz')
CUTOFF = datetime.fromisoformat('2022-01-03T00:00:00+08:00')


def join_train(feature, outcome):
    """特徵與結果分開審核；不符合的槽位保留且不附目標。"""
    if feature['symbol'] != outcome['symbol']:
        raise ValueError('symbol mismatch')
    reasons = []
    if feature['status'] != 'candidate':
        reasons.append('feature_' + feature['status'])
    maturity = datetime.fromisoformat(outcome['assumed_label_maturity_at'])
    if maturity.utcoffset() is None:
        raise ValueError('outcome clock missing timezone')
    if maturity >= CUTOFF:
        reasons.append('outcome_not_mature')
    if outcome['scenario_state'] != 'price_only_assumption':
        reasons.append('outcome_unresolved')
    target = outcome.get('assumed_net_return')
    if not reasons:
        try:
            numeric = Decimal(target)
        except (InvalidOperation, TypeError):
            raise ValueError('invalid target')
        if not numeric.is_finite():
            raise ValueError('invalid target')
    return {'symbol': feature['symbol'], 'features': feature['features'], 'reasons': reasons,
            'assumed_label_maturity_at': outcome['assumed_label_maturity_at'],
            'target': target if not reasons else None,
            'candidate_state': 'eligible_assumption' if not reasons else 'excluded'}


def main():
    before = process_io()
    features = read_pinned(FEATURES, FEATURE_SHA)
    outcomes = read_pinned(OUTCOMES, OUTCOME_SHA)
    if (features['metadata']['formal_pit'] is not False
            or features['metadata']['cloud_upload_authorized'] is not False
            or outcomes['metadata']['formal_pit'] is not False
            or outcomes['metadata']['training_authorized'] is not False):
        raise ValueError('input scope mismatch')
    training_days = {item['day']: item for item in outcomes['days']}
    if len(training_days) != len(outcomes['days']):
        raise ValueError('duplicate outcome day')
    feature_days = features['days']
    if len({item['day'] for item in feature_days}) != len(feature_days):
        raise ValueError('duplicate feature day')
    out_days = {item['day'] for item in feature_days if item['day'] < '2022-01-03'}
    if out_days != set(training_days):
        raise ValueError('training calendar mismatch')
    observed = datetime.now(timezone.utc).isoformat()
    metadata = {'schema': 'baldr.p0.h20-exploratory-fold-input.v1',
        'feature_sha256': FEATURE_SHA, 'outcome_sha256': OUTCOME_SHA,
        'feature_source_observed_at': features['metadata']['source_read_finished_at_utc'],
        'outcome_source_observed_at': outcomes['metadata']['source_read_finished_at_utc'],
        'assembled_at_utc': observed, 'fold_cutoff': CUTOFF.isoformat(),
        'candidate_only': True, 'formal_pit': False, 'cloud_upload_authorized': False,
        'training_authorized': False, 'promotion_eligible': False,
        'limitations': ['retrospective sources and assumed availability; historical versions unverified',
                        'universe and source rights unverified; excluded outcomes may bias results',
                        'test outcomes not read; no actual fit, prediction or portfolio performance']}
    counts = Counter()
    with DESTINATION.open('xb') as raw, gzip.GzipFile(fileobj=raw, mode='wb', mtime=0) as zipped, \
            io.TextIOWrapper(zipped, encoding='utf8', newline='') as stream:
        stream.write('{"metadata":' + json.dumps(metadata, sort_keys=True, separators=(',', ':')) + ',"days":[')
        for number, day_data in enumerate(feature_days):
            day = day_data['day']
            rows = day_data['rows']
            if len({item['symbol'] for item in rows}) != len(rows):
                raise ValueError('duplicate feature symbol')
            if day < '2022-01-03':
                outcome_rows = training_days[day]['rows']
                if len(rows) != len(outcome_rows):
                    raise ValueError('daily universe mismatch')
                projected = [join_train(feature, outcome)
                             for feature, outcome in zip(rows, outcome_rows, strict=True)]
                counts['train_rows'] += len(projected)
                for row in projected:
                    counts['train_' + row['candidate_state']] += 1
                    counts.update('reason:' + reason for reason in row['reasons'])
                group = 'train'
            else:
                projected = [{'symbol': item['symbol'], 'features': item['features'],
                              'candidate_state': item['status']} for item in rows]
                counts['test_rows'] += len(projected)
                counts.update('test_' + row['candidate_state'] for row in projected)
                group = 'test'
            stream.write((',' if number else '') + json.dumps(
                {'day': day, 'window_last': day_data['window_last'], 'group': group, 'rows': projected},
                sort_keys=True, separators=(',', ':')))
        stream.write(']}')
    digest = hashlib.sha256()
    with DESTINATION.open('rb') as raw:
        for chunk in iter(lambda: raw.read(1024 * 1024), b''):
            digest.update(chunk)
    after = process_io()
    print(json.dumps({'counts': counts, 'bytes': DESTINATION.stat().st_size, 'sha256': digest.hexdigest(),
        'process_logical_read_bytes': after[0]-before[0], 'process_logical_write_bytes': after[1]-before[1],
        'candidate_only': True, 'training_authorized': False, 'cloud_upload_authorized': False}, sort_keys=True))


if __name__ == '__main__':
    main()
