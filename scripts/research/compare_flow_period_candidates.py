"""按相同股票日比較上市與上櫃事後法人候選，不合併來源。"""
from __future__ import annotations

from collections import Counter
import gzip
import hashlib
import json
from pathlib import Path
import sys

FIELDS = ('foreign_net_turnover_ratio_5', 'foreign_net_turnover_ratio_20',
          'foreign_positive_buy_streak', 'trust_net_turnover_ratio_5',
          'trust_net_turnover_ratio_20', 'trust_positive_buy_streak')


def compare(listed, otc):
    a, b = listed['days'], otc['days']
    if len(a) != len(b) or not a:
        raise ValueError('decision coverage mismatch')
    totals = {str(lag): {field: Counter() for field in FIELDS} for lag in (1, 2)}
    daily = []
    for left, right in zip(a, b, strict=True):
        if left['decision_at'] != right['decision_at']:
            raise ValueError('decision mismatch')
        lr, rr = left['rows'], right['rows']
        if len(lr) != len(rr) or len(lr) != left['universe'] or len(rr) != right['universe']:
            raise ValueError('universe mismatch')
        if len({row['symbol'] for row in lr}) != len(lr):
            raise ValueError('duplicate stock')
        day = {'decision_at': left['decision_at'], 'universe': len(lr), 'counts': {}}
        for lag in ('1', '2'):
            day['counts'][lag] = {}
            for field in FIELDS:
                counts = Counter()
                for x, y in zip(lr, rr, strict=True):
                    if x['symbol'] != y['symbol']:
                        raise ValueError('stock order mismatch')
                    has_a = field in x['lags'][lag]['values']
                    has_b = field in y['lags'][lag]['values']
                    state = 'both_ambiguous' if has_a and has_b else 'listed_only' if has_a else 'otc_only' if has_b else 'neither'
                    counts[state] += 1
                totals[lag][field].update(counts)
                day['counts'][lag][field] = dict(counts)
        daily.append(day)
    return {'decision_days': len(daily), 'stock_days': sum(day['universe'] for day in daily),
            'totals': {lag: {field: dict(v) for field, v in fields.items()} for lag, fields in totals.items()},
            'daily': daily, 'candidate_only': True, 'formal_pit': False, 'training_authorized': False,
            'promotion_eligible': False,
            'limitations': ['OTC raw official source not independently checked',
                            'same code does not establish market identity',
                            'ambiguous both-source rows are not merged',
                            'not qualified PIT coverage or model data']}


def read_gzip(path, pin):
    raw = Path(path).read_bytes()
    if hashlib.sha256(raw).hexdigest() != pin:
        raise ValueError('input hash mismatch')
    return json.loads(gzip.decompress(raw))


def main():
    if len(sys.argv) != 5:
        raise ValueError('expected two file paths and two hashes')
    listed = read_gzip(sys.argv[1], sys.argv[2])
    otc = read_gzip(sys.argv[3], sys.argv[4])
    if (listed['metadata']['prices_sha256'] != otc['metadata']['prices_sha256']
            or listed['metadata']['calendar_sha256'] != otc['metadata']['calendar_sha256']
            or otc['metadata'].get('market_candidate') != 'tpex'):
        raise ValueError('input provenance mismatch')
    print(json.dumps(compare(listed, otc), sort_keys=True, separators=(',', ':')))


if __name__ == '__main__':
    main()
