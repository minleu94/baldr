"""將既有事後來源證據接回凍結的未解槽位；不推定成交或結算。"""
from collections import Counter
from datetime import datetime, timezone
import hashlib
import json

from scripts.research.build_p0_unresolved_reconciliation import slot_key
from scripts.research.historical_issuer_crosswalk import ROOT
from scripts.research.read_pending_research_evidence import DEST, MANIFEST_SHA, read_bundle

BASE = ROOT / 'output/tasks/p0-ml-research-20261215'
RECONCILIATION_SHA = 'bb3a78d7f25cbe3bfee776bda939b0e236e26ad4a53203bf23e18a3d80009b99'


def attach(reconciliation, bundle):
    """核對原始身分後保留端點證據；來源時間不可提前於實際擷取。"""
    if (reconciliation['schema'] != 'baldr.p0.unresolved-reconciliation.v2'
            or reconciliation['pending_manifest_sha256'] != MANIFEST_SHA
            or reconciliation['formal_pit'] is not False or bundle['formal_pit'] is not False):
        raise ValueError('source scope mismatch')
    source = {}
    for item in bundle['rows']:
        key = slot_key(item['slot'])
        if key in source or item['outcome_status'] != 'pending':
            raise ValueError('duplicate or non-pending source')
        source[key] = item
    output, seen, counts = [], set(), Counter()
    for row in reconciliation['slots']:
        slot = row['slot']
        key = slot_key(slot)
        if key in seen or key not in source or source[key]['slot'] != slot or row['original_state'] != 'pending':
            raise ValueError('slot mismatch')
        seen.add(key)
        evidence = source[key]
        endpoint_evidence = {}
        for role in ('entry', 'scheduled_exit'):
            endpoint = evidence['endpoints'][role]
            if endpoint['day'] != slot[role]:
                raise ValueError('endpoint mismatch')
            expected_missing = endpoint['current_db_open'] == 'missing_or_invalid'
            if endpoint['current_db_open'] not in ('positive', 'missing_or_invalid') or (
                    expected_missing != (role in row['current_database_missing_endpoints'])):
                raise ValueError('presence mismatch')
            quote = endpoint['retrospective_official_price']
            endpoint_evidence[role] = {'current_db_open': endpoint['current_db_open'], 'retrospective_official_price': quote}
            counts[role + '_official_quote_slots'] += int(quote is not None)
        counts['slots_with_any_official_quote'] += int(any(e['retrospective_official_price'] is not None
                                                            for e in endpoint_evidence.values()))
        counts['slots_with_event_lead'] += int(evidence['event_lead'] is not None)
        output.append({**row, 'endpoint_evidence': endpoint_evidence, 'event_lead': evidence['event_lead']})
    if seen != set(source):
        raise ValueError('source slots absent from reconciliation')
    return {'schema': 'baldr.p0.unresolved-evidence.v1', 'slots': output,
            'distinct_current_missing_stock_days': reconciliation['distinct_current_missing_stock_days'],
            'strict_states': reconciliation['strict_states'], 'scenario_states': reconciliation['scenario_states'],
            'evidence_counts': dict(counts), 'candidate_only': True, 'formal_pit': False,
            'promotion_eligible': False, 'training_eligible': False,
            'limitations': ['official prices and event leads are retrospective and retain their observed clocks',
                            'source quotation does not prove original version, execution, identity or action completeness',
                            'strict states remain pending; hypothetical states remain separate',
                            'current database missing-endpoint groups are not proven historical causes']}


def main():
    raw = (BASE / 'unresolved_reconciliation_v2.json').read_bytes()
    if hashlib.sha256(raw).hexdigest() != RECONCILIATION_SHA:
        raise ValueError('reconciliation hash mismatch')
    reconciliation = json.loads(raw)
    bundle = read_bundle(DEST, manifest_sha256=MANIFEST_SHA, asof=datetime.now(timezone.utc))
    result = attach(reconciliation, bundle)
    if len(result['slots']) != 3757 or result['strict_states']['pending'] != 3757:
        raise ValueError('unexpected frozen scope')
    result.update({'reconciliation_sha256': RECONCILIATION_SHA, 'pending_manifest_sha256': MANIFEST_SHA,
                   'evidence_bundle_generated_at': bundle['generated_at_utc']})
    payload = (json.dumps(result, ensure_ascii=True, sort_keys=True, separators=(',', ':')) + '\n').encode()
    target = BASE / 'unresolved_evidence_v1.json'
    with target.open('xb') as stream:
        stream.write(payload)
    if target.read_bytes() != payload:
        raise ValueError('readback mismatch')
    print(json.dumps({'slots': len(result['slots']), 'stock_days': len(result['distinct_current_missing_stock_days']),
                      'evidence_counts': result['evidence_counts'], 'strict_states': result['strict_states'],
                      'sha256': hashlib.sha256(payload).hexdigest(), 'bytes': len(payload)}))


if __name__ == '__main__':
    main()
