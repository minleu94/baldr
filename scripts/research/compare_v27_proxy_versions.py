"""唯讀比較兩版凍結候選的逐股輸入及數值，不推定 PIT。"""
import hashlib
import json

from scripts.research.historical_issuer_crosswalk import ROOT

BASE = ROOT / 'output/tasks/p0-ml-research-20261215'
PINS = {'v1': '719bbce933e20a5b40550525a32818033cce0897411bb48255ba628b94681d53',
        'v2': '7a13c1300ed6caf536b69944572edd86f0d26bb4fff70330c59b729a3ae07e99'}


def main():
    versions = {}
    for version, expected in PINS.items():
        raw = (BASE / f'tpex_v27_proxy_features_20261214_{version}.json').read_bytes()
        if hashlib.sha256(raw).hexdigest() != expected:
            raise ValueError('source digest mismatch')
        doc = json.loads(raw)
        if (doc['schema'] != 'baldr.p0.tpex-v27-proxy-features.' + version
                or doc['formal_pit'] is not False or doc['promotion_eligible'] is not False):
            raise ValueError('scope mismatch')
        rows = {row['symbol']: row for row in doc['rows']}
        if len(rows) != len(doc['rows']):
            raise ValueError('duplicate symbols')
        versions[version] = rows
    if set(versions['v1']) != set(versions['v2']):
        raise ValueError('candidate universe changed')
    names = ('input_series_sha256', 'features', 'missing_reasons')
    differences = {name: sum(versions['v1'][s][name] != versions['v2'][s][name] for s in versions['v1'])
                   for name in names}
    print(json.dumps({'symbols': len(versions['v1']), 'differences': differences, 'source_sha256': PINS,
                      'candidate_only': True, 'formal_pit': False,
                      'limitation': 'matching input fingerprints and values do not independently establish source provenance or PIT'}))


if __name__ == '__main__':
    main()
