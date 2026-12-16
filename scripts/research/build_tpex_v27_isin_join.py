"""將逐股特徵與歷史 ISIN 觀測連結；非股票仍保留於分母。"""
from collections import Counter
import hashlib
import json

from scripts.research.historical_issuer_crosswalk import ROOT

BASE = ROOT / 'output/tasks/p0-ml-research-20261215'
SOURCES = {'features': ('tpex_v27_proxy_features_20261214_v1.json', '719bbce933e20a5b40550525a32818033cce0897411bb48255ba628b94681d53'),
           'isin': ('tpex_v27_isin_candidates_v1.json', '97954aee02f7b74b84186794da60b836c06e04dbf3ed87e9f93bbdf5e940cecb')}


def join(features, isin):
    if len({x['symbol'] for x in isin}) != len(isin):
        raise ValueError('ambiguous ISIN symbol')
    index = {row['symbol']: row for row in isin}
    if len({x['symbol'] for x in features}) != len(features):
        raise ValueError('duplicate feature symbol')
    rows = []
    for row in features:
        source = index.get(row['symbol'])
        category = source['security_category'] if source else 'unknown'
        rows.append({'symbol': row['symbol'], 'isin': source['isin'] if source else None,
                     'category_observed_20261021': category, 'feature_count': len(row['features']),
                     'all_eight_present': len(row['features']) == 8,
                     'historical_continuity': 'unverified', 'qualification': 'D', 'formal_pit': False})
    return rows


def main():
    docs = {}
    for key, (filename, expected) in SOURCES.items():
        raw = (BASE / filename).read_bytes()
        if hashlib.sha256(raw).hexdigest() != expected:
            raise ValueError('input digest mismatch')
        docs[key] = json.loads(raw)
        if docs[key]['formal_pit'] is not False or docs[key]['promotion_eligible'] is not False:
            raise ValueError('input scope mismatch')
    rows = join(docs['features']['rows'], docs['isin']['rows'])
    if len(rows) != 816:
        raise ValueError('unexpected candidate scope')
    counts = {'all_by_category': dict(Counter(r['category_observed_20261021'] for r in rows)),
              'eight_by_category': dict(Counter(r['category_observed_20261021'] for r in rows if r['all_eight_present']))}
    doc = {'schema': 'baldr.p0.tpex-v27-isin-join.v1', 'rows': rows, 'counts': counts,
           'source_sha256': {k: v[1] for k, v in SOURCES.items()},
           'candidate_only': True, 'formal_pit': False, 'promotion_eligible': False,
           'limitations': ['category observed 2026-10-21, not proof of category during full window',
                           'stock category does not establish ordinary-share status or continuous identity',
                           'all candidates retained; not a qualified universe or historical PIT dataset']}
    payload = (json.dumps(doc, ensure_ascii=True, sort_keys=True, separators=(',', ':')) + '\n').encode()
    target = BASE / 'tpex_v27_isin_feature_join_v1.json'
    with target.open('xb') as stream:
        stream.write(payload)
    if target.read_bytes() != payload:
        raise ValueError('readback mismatch')
    print(json.dumps({'rows': len(rows), 'counts': counts, 'sha256': hashlib.sha256(payload).hexdigest()}, ensure_ascii=True))


if __name__ == '__main__':
    main()
