"""在共同分母核對已保存的兩庫覆蓋與官方信用代理候選。"""
import hashlib
import json
from pathlib import Path
import re

ROOT = Path('output/tasks/p0-ml-research-20261215/evidence')
INPUTS = {
    'base': ('historical-lag-map-2026-v1/q4.log',
             '96631cfc1ef8de2e1de2f544b7d0af7926456771502729a3014f1bdf52ed84e9'),
    'official': ('credit-flow-lag-map-v2/read.log',
                 '3527fa932292ce20934c39e3d0ec6202b0389e352547cb1bbb53b76238834f8b'),
}


def combine(base, official):
    days = {}
    for day, other in sorted(official.items()):
        old = base[day]
        n = old['price_candidates']
        if n != other['price_candidates']:
            raise ValueError('different decision-day denominator')
        # 相同總數不代表同一批股票或相同逐股法人狀態。
        for field in ('price_symbols_sha256', 'flow_mapping_sha256'):
            digest = old.get(field)
            if (not isinstance(digest, str) or re.fullmatch(r'[0-9a-f]{64}', digest) is None
                    or other.get(field) != digest):
                raise ValueError('unverified matching per-stock ' + field)
        values = {}
        for lag in ('1', '2'):
            for field in ('margin_balance', 'short_balance'):
                if old.get(f'{lag}:{field}:missing', 0) != n:
                    raise ValueError('database source overlaps official candidate scope')
            for field in ('foreign_investor_net', 'investment_trust_net', 'dealer_net'):
                for status in ('single_source', 'equal', 'missing', 'conflict'):
                    if old.get(f'{lag}:{field}:{status}', 0) != other.get(f'lag{lag}:{field}:{status}', 0):
                        raise ValueError('flow mapping mismatch')
            before = old.get(f'{lag}:joined_all_fields_candidate', 0)
            after = other.get(f'lag{lag}:credit_and_flow_candidates', 0)
            if before != 0 or not 0 <= after <= n:
                raise ValueError('invalid disjoint candidate counts')
            values[lag] = {'before': before, 'official_proxy_candidate_added': after,
                           'after_candidate': after, 'remaining': n - after}
        days[day] = {'price_candidates': n, 'lags': values}
    return days


def main():
    docs, hashes = {}, {}
    for key, (relative, expected) in INPUTS.items():
        raw = (ROOT / relative).read_bytes()
        digest = hashlib.sha256(raw).hexdigest()
        if expected is not None and digest != expected:
            raise ValueError('source hash mismatch')
        docs[key] = json.loads(raw)
        hashes[key] = digest
    days = combine(docs['base']['days'], docs['official']['days'])
    print(json.dumps({'days': days, 'input_sha256': hashes, 'candidate_only': True,
                      'formal_pit': False, 'promotion_eligible': False,
                      'limitations': ['identity, market continuity and units unverified',
                                      'official pair is retrospective and cannot establish PIT',
                                      'coverage is restricted to 17 mapped decision sessions']},
                     sort_keys=True))


if __name__ == '__main__':
    main()
