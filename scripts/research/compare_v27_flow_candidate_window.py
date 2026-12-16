"""同日同股票比較 V27 原法人因子及 T-1／T-2 事後候選。"""
from collections import Counter
from decimal import Decimal, InvalidOperation
import hashlib
import json
from pathlib import Path

from scripts.research.audit_sleeve_replay_inputs import DATA, read_pinned

ROOT = Path('output/tasks/p0-ml-research-20261215/evidence')
CANDIDATE = ROOT / 't86-flow-universe-20220120-v1/read.log'
CANDIDATE_SHA = '17e8af99785fdfd9350afd2cbafe472211ff3dfcf89046714139e3b6ac2e4653'
CHIP = 'v21_v25_pit_features/chip_factors_top300_2018_2026.json.gz'
CHIP_SHA = '4852fe7e17e9e45590e521214d2066cf8ed8c987b3695e28ea5e48d0bebde5d0'
FEATURES = tuple(f'{actor}_{tail}' for actor in ('foreign', 'trust')
                 for tail in ('net_turnover_ratio_5', 'net_turnover_ratio_20', 'positive_buy_streak'))


def value_or_none(raw):
    if raw is None:
        return None
    try:
        value = Decimal(str(raw))
    except (ValueError, InvalidOperation):
        raise ValueError('invalid factor')
    if not value.is_finite():
        raise ValueError('invalid factor')
    return value


def compare(candidate, original, day):
    counts = {lag: {name: Counter() for name in FEATURES} for lag in ('1', '2')}
    seen = set()
    for row in candidate:
        symbol = row['symbol']
        if symbol in seen:
            raise ValueError('duplicate symbol')
        seen.add(symbol)
        old = original.get(symbol) or {}
        for lag in ('1', '2'):
            values = row['lags'][lag]['values']
            for name in FEATURES:
                when = old.get('available_dates', {}).get(name)
                before = value_or_none(old.get('values', {}).get(name)) if when and when <= day else None
                after = value_or_none(values.get(name))
                status = ('both_missing' if before is None and after is None else
                          'added_candidate' if before is None else
                          'missing_candidate' if after is None else
                          'equal' if before == after else 'changed')
                counts[lag][name][status] += 1
    return {lag: {name: dict(status) for name, status in features.items()}
            for lag, features in counts.items()}


def main():
    raw = CANDIDATE.read_bytes()
    if hashlib.sha256(raw).hexdigest() != CANDIDATE_SHA:
        raise ValueError('candidate hash mismatch')
    source = json.loads(raw)
    if (source['candidate_only'] is not True or source['formal_pit'] is not False
            or source['training_authorized'] is not False or len(source['rows']) != source['universe']):
        raise ValueError('invalid candidate scope')
    day = source['decision_at'][:10]
    original = read_pinned(DATA / CHIP, CHIP_SHA)
    if original['schema'] != 'baldr.arena.v21_v25_pit_feature_bundle.v1':
        raise ValueError('unexpected old bundle')
    counts = compare(source['rows'], original['by_day'].get(day, {}), day)
    print(json.dumps({'day': day, 'universe': source['universe'], 'counts': counts,
                      'candidate_sha256': CANDIDATE_SHA, 'original_sha256': CHIP_SHA,
                      'candidate_only': True, 'formal_pit': False, 'training_authorized': False,
                      'limitations': ['one decision day only; matches do not prove original PIT',
                                      'candidate TWSE-only, missing candidate does not imply absent official data',
                                      'compares raw factors before cross-sectional ranking']}, sort_keys=True))


if __name__ == '__main__':
    main()
