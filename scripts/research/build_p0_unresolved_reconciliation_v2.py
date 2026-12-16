"""保留嚴格 pending，將兩組假設性結算獨立映回原槽位。"""
from datetime import datetime, timezone
import hashlib
import json

from scripts.research.build_p0_unresolved_reconciliation import reconcile
from scripts.research.read_pending_research_evidence import DEST, MANIFEST_SHA, read_bundle
from scripts.research.historical_issuer_crosswalk import ROOT

BASE = ROOT / 'output/tasks/p0-ml-research-20261215'
SOURCES = (('5820_merger_sensitivity_v2.json', '05cd78e224dee40efc7bff0d2f96d1f209dd55d737ee1ff7b0c712374af661b3',
            'baldr.p0.5820-merger-sensitivity.v2'),
           ('5314_split_sensitivity_v2.json', '1cc93f734a0c8a41b634f5063cf29f107b116c639a76529f09148081fd6de426',
            'baldr.p0.5314-split-sensitivity.v2'))


def main():
    bundle = read_bundle(DEST, manifest_sha256=MANIFEST_SHA, asof=datetime.now(timezone.utc))
    cases = []
    for name, expected, schema in SOURCES:
        raw = (BASE / name).read_bytes()
        if hashlib.sha256(raw).hexdigest() != expected:
            raise ValueError('scenario hash mismatch')
        doc = json.loads(raw)
        if (doc.get('schema') != schema or doc.get('pending_manifest_sha256') != MANIFEST_SHA
                or doc.get('formal_pit') is not False or doc.get('promotion_eligible') is not False):
            raise ValueError('scenario scope mismatch')
        cases.extend(doc['rows'])
    result = reconcile(bundle['rows'], cases)
    if (len(result['slots']) != 3757 or result['strict_states']['pending'] != 3757
            or result['scenario_states'] != {'filled': 19, 'pending': 3659,
                                              'corporate_action': 79, 'delisted_unknown': 0}):
        raise ValueError('unexpected reconciled scope')
    result.update({'schema': 'baldr.p0.unresolved-reconciliation.v2', 'pending_manifest_sha256': MANIFEST_SHA,
                   'scenario_sha256': {name: sha for name, sha, _ in SOURCES},
                   'candidate_only': True, 'formal_pit': False, 'promotion_eligible': False,
                   'limitations': ['scenario states are hypothetical, not actual or training-eligible',
                                   'strict slots remain unresolved, not a completed performance report',
                                   'source input timestamps are not scenario artifact creation times',
                                   'stock-day grouping is based on current database missing endpoints']})
    payload = (json.dumps(result, ensure_ascii=True, sort_keys=True, separators=(',', ':')) + '\n').encode()
    target = BASE / 'unresolved_reconciliation_v2.json'
    with target.open('xb') as stream:
        stream.write(payload)
    if target.read_bytes() != payload:
        raise ValueError('readback mismatch')
    print(json.dumps({'slots': len(result['slots']), 'strict_states': result['strict_states'],
                      'scenario_states': result['scenario_states'], 'sha256': hashlib.sha256(payload).hexdigest()}))


if __name__ == '__main__':
    main()
