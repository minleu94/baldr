"""合併全行情母體與事後名稱證據，保留未知身分。"""
from collections import Counter
from datetime import date
import hashlib
import json
from pathlib import Path

BASE = Path(__file__).resolve().parents[2] / 'output/tasks/p0-ml-research-20261215'
INPUTS = {
    'universe': ('historical_universe_diff_v1.json', '09fd2b90a062b91aa16fa7c13dec2b9acbfc64e201866900900d2cc2055b5160'),
    'names': ('historical_observed_name_crosswalk_v1.json', 'd0b4235572ec61d2eeea66d369f305eb6e4eff29cba1bf54921b6cd2bf51f7da'),
}
RULE_DATE = date(2016, 6, 27)
RULE_URL = 'https://www.tpex.org.tw/storage/eb_data/10506/10503006281.htm'


def possible_foreign_rename(names):
    """名稱格式與公告規則相容，並不推定 issuer 或期間連續。"""
    old = [n for n in names if n['name'].startswith('F-') and n['before_termination_rows'] > 0
           and date.fromisoformat(n['last_day']) < RULE_DATE]
    new = [n for n in names if n['name'].endswith('-KY') and n['before_termination_rows'] > 0
           and date.fromisoformat(n['first_day']) >= RULE_DATE]
    return any(a['name'][2:] == b['name'][:-3] for a in old for b in new)


def assemble(universe, name_doc):
    entries = {row['symbol']: row for row in name_doc['rows']}
    if len(entries) != len(name_doc['rows']):
        raise ValueError('duplicate name symbol')
    symbols = [row['symbol'] for row in universe['rows']]
    if len(set(symbols)) != len(symbols) or set(entries) - set(symbols):
        raise ValueError('duplicate or missing universe symbol')
    result = []
    for base in universe['rows']:
        evidence = entries.get(base['symbol'])
        flags = []
        if evidence:
            names = evidence['observed_names']
            if len(names) > 1:
                flags.append('multiple_observed_names')
            if any(name['last_day'] >= evidence['termination_date'] for name in names):
                flags.append('name_observed_on_or_after_termination_candidate')
            if possible_foreign_rename(names):
                flags.append('foreign_short_name_rule_consistent')
        result.append({**base, 'termination_name_evidence': evidence, 'review_flags': flags})
    counts = Counter(flag for row in result for flag in row['review_flags'])
    return result, dict(counts)


def main():
    docs = {}
    for label, (name, expected) in INPUTS.items():
        raw = (BASE / name).read_bytes()
        if hashlib.sha256(raw).hexdigest() != expected:
            raise ValueError('input hash mismatch')
        docs[label] = json.loads(raw)
    rows, flags = assemble(docs['universe'], docs['names'])
    doc = {'schema': 'baldr.p0.historical-universe-diff.v3', 'rows': rows,
           'snapshot_counts': docs['universe']['counts'], 'review_flag_counts': flags,
           'input_sha256': {key: item[1] for key, item in INPUTS.items()},
           'foreign_short_name_rule': {'effective_date': RULE_DATE.isoformat(), 'source_url': RULE_URL,
                                       'source_independently_captured': False},
           'candidate_only': True, 'formal_pit': False, 'promotion_eligible': False,
           'limitations': ['retrospective sources do not establish issuer or market continuity',
                           'rule consistency is a naming clue, not proof of issuer identity',
                           'single snapshot and liquid-150 samples do not establish a daily universe',
                           'no historical training eligibility is granted']}
    payload = (json.dumps(doc, ensure_ascii=True, sort_keys=True, separators=(',', ':')) + '\n').encode()
    target = BASE / 'historical_universe_diff_v3.json'
    with target.open('xb') as stream:
        stream.write(payload)
    if target.read_bytes() != payload:
        raise ValueError('readback mismatch')
    print(json.dumps({'rows': len(rows), 'review_flag_counts': flags, 'bytes': len(payload),
                      'sha256': hashlib.sha256(payload).hexdigest()}, sort_keys=True))


if __name__ == '__main__':
    main()
