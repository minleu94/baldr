"""比較 2022 逐日同池的舊法人因子與兩市場 C 候選。"""
from collections import Counter
import json
import sys

from scripts.research.audit_sleeve_replay_inputs import DATA, read_pinned
from scripts.research.compare_flow_period_candidates import read_gzip
from scripts.research.compare_v27_flow_candidate_window import CHIP, CHIP_SHA, FEATURES, value_or_none


def compare_days(listed, otc, original):
    if len(listed) != len(otc) or not listed:
        raise ValueError('decision coverage mismatch')
    totals = {lag: {name: Counter() for name in FEATURES} for lag in ('1', '2')}
    days = []
    seen_dates = set()
    for left, right in zip(listed, otc, strict=True):
        stamp = left['decision_at']
        if stamp != right['decision_at'] or stamp in seen_dates:
            raise ValueError('decision mismatch or duplicate')
        seen_dates.add(stamp)
        day = stamp[:10]
        a, b = left['rows'], right['rows']
        if len(a) != len(b) or len(a) != left['universe'] or len(b) != right['universe']:
            raise ValueError('universe mismatch')
        if len({row['symbol'] for row in a}) != len(a):
            raise ValueError('duplicate symbol')
        daily = {lag: {name: Counter() for name in FEATURES} for lag in ('1', '2')}
        for x, y in zip(a, b, strict=True):
            if x['symbol'] != y['symbol']:
                raise ValueError('stock order mismatch')
            old = original.get(day, {}).get(x['symbol']) or {}
            for lag in ('1', '2'):
                av, bv = x['lags'][lag]['values'], y['lags'][lag]['values']
                for name in FEATURES:
                    timestamp = old.get('available_dates', {}).get(name)
                    previous = value_or_none(old.get('values', {}).get(name)) if timestamp and timestamp <= day else None
                    first, second = value_or_none(av.get(name)), value_or_none(bv.get(name))
                    if first is not None and second is not None:
                        state = 'both_sources_ambiguous'
                    else:
                        current = first if first is not None else second
                        state = ('both_missing' if previous is None and current is None else
                                 'added_candidate' if previous is None else
                                 'missing_candidate' if current is None else
                                 'equal' if previous == current else 'changed')
                    daily[lag][name][state] += 1
        for lag in ('1', '2'):
            for name in FEATURES:
                totals[lag][name].update(daily[lag][name])
        days.append({'decision_at': stamp, 'universe': len(a), 'counts': daily})
    return {'decision_days': len(days), 'stock_days': sum(d['universe'] for d in days),
            'totals': totals, 'days': days, 'candidate_only': True, 'formal_pit': False,
            'training_authorized': False, 'promotion_eligible': False,
            'limitations': ['original date-only availability uses legacy rule, not proven same-day PIT',
                'OTC source values are not independently checked against official raw data',
                'issuer identity, price and flow units, source rights and versions unverified',
                'raw factors before cross-sectional ranking; missing is not zero']}


def main():
    if len(sys.argv) != 5:
        raise ValueError('expected two file paths and two hashes')
    listed = read_gzip(sys.argv[1], sys.argv[2])
    otc = read_gzip(sys.argv[3], sys.argv[4])
    lm, om = listed['metadata'], otc['metadata']
    if (lm['prices_sha256'] != om['prices_sha256'] or lm['calendar_sha256'] != om['calendar_sha256']
            or om.get('market_candidate') != 'tpex'
            or any(m.get('candidate_only') is not True or m.get('formal_pit') is not False
                   or m.get('training_authorized') is not False for m in (lm, om))):
        raise ValueError('input provenance mismatch')
    original = read_pinned(DATA / CHIP, CHIP_SHA)
    if original['schema'] != 'baldr.arena.v21_v25_pit_feature_bundle.v1':
        raise ValueError('unexpected old bundle')
    result = compare_days(listed['days'], otc['days'], original['by_day'])
    result['input_sha256'] = {'listed': sys.argv[2], 'otc': sys.argv[4], 'original': CHIP_SHA}
    print(json.dumps(result, sort_keys=True, separators=(',', ':')))


if __name__ == '__main__':
    main()
