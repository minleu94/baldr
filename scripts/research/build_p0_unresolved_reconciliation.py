"""對帳舊多天期 pending 槽位、股票日鍵及獨立模擬情境。"""
from collections import Counter, defaultdict
from datetime import datetime, timezone
import hashlib
import json

from scripts.research.read_pending_research_evidence import DEST, MANIFEST_SHA, read_bundle
from scripts.research.historical_issuer_crosswalk import ROOT

SCENARIO_SHA = 'a74a66a7574963b64b3876d53aa9ba32a4763a3ac755dd2ccfb2f8a84e3ed57e'
SCENARIO = ROOT / 'output/tasks/p0-ml-research-20261215/5820_merger_sensitivity_v1.json'


def slot_key(slot):
    return (slot['fold'], slot['horizon'], slot['model'], slot['decision'], slot['rank'])


def reconcile(rows, simulated):
    """嚴格狀態保持 pending，情境標籤獨立且不可覆寫原始資料。"""
    cases = {}
    for row in simulated:
        key = slot_key(row['slot'])
        allowed = {'simulated_cash_merger_sensitivity': 'corporate_action',
                   'simulated_split_sale_sensitivity': 'filled'}
        if (key in cases or row['original_state'] != 'pending'
                or allowed.get(row['basis']) != row['scenario_state']
                or row['formal_pit'] is not False or row['promotion_eligible'] is not False):
            raise ValueError('invalid simulated slot')
        cases[key] = row
    slots, seen, keys = [], set(), defaultdict(list)
    for row in rows:
        slot = row['slot']
        key = slot_key(slot)
        if key in seen or row['outcome_status'] != 'pending':
            raise ValueError('duplicate or non-pending original slot')
        seen.add(key)
        case = cases.pop(key, None)
        if case is not None and case['slot'] != slot:
            raise ValueError('scenario slot does not match original')
        missing_endpoints = []
        for role in ('entry', 'scheduled_exit'):
            endpoint = row['endpoints'][role]
            if endpoint['day'] != slot[role]:
                raise ValueError('endpoint date mismatch')
            if endpoint['current_db_open'] == 'missing_or_invalid':
                event = (slot['symbol'], endpoint['day'])
                keys[event].append({'slot_key': list(key), 'role': role})
                missing_endpoints.append(role)
            elif endpoint['current_db_open'] != 'positive':
                raise ValueError('unknown price presence status')
        slots.append({'slot': slot, 'original_state': 'pending',
                      'simulated_state': case['scenario_state'] if case else 'pending',
                      'scenario_basis': case['basis'] if case else None,
                      'current_database_missing_endpoints': missing_endpoints})
    if cases:
        raise ValueError('orphan simulated slots')
    states = Counter(row['simulated_state'] for row in slots)
    events = [{'symbol': symbol, 'day': day, 'occurrences': uses}
              for (symbol, day), uses in sorted(keys.items())]
    return {'slots': slots, 'distinct_current_missing_stock_days': events,
            'strict_states': {'filled': 0, 'pending': len(slots), 'corporate_action': 0, 'delisted_unknown': 0},
            'scenario_states': {s: states[s] for s in ('filled', 'pending', 'corporate_action', 'delisted_unknown')}}


def main():
    bundle = read_bundle(DEST, manifest_sha256=MANIFEST_SHA, asof=datetime.now(timezone.utc))
    raw = SCENARIO.read_bytes()
    if hashlib.sha256(raw).hexdigest() != SCENARIO_SHA:
        raise ValueError('scenario hash mismatch')
    source = json.loads(raw)
    if (source.get('schema') != 'baldr.p0.5820-merger-sensitivity.v1'
            or source.get('formal_pit') is not False or source.get('promotion_eligible') is not False
            or source.get('pending_manifest_sha256') != MANIFEST_SHA):
        raise ValueError('scenario scope mismatch')
    result = reconcile(bundle['rows'], source['rows'])
    if (len(result['slots']) != 3757 or result['scenario_states']['corporate_action'] != 79
            or result['scenario_states']['pending'] != 3678):
        raise ValueError('unexpected reconciliation scope')
    result.update({'schema': 'baldr.p0.unresolved-reconciliation.v1',
                   'pending_manifest_sha256': MANIFEST_SHA, 'scenario_sha256': SCENARIO_SHA,
                   'candidate_only': True, 'formal_pit': False, 'promotion_eligible': False,
                   'limitations': ['strict states do not establish purchase, trade or complete position history',
                                   'scenario state is hypothetical, not actual or eligible for training',
                                   'stock-day groups reflect current database missing endpoints, not proven historical causes',
                                   'other events and costs are not fully verified']})
    payload = (json.dumps(result, ensure_ascii=True, sort_keys=True, separators=(',', ':')) + '\n').encode()
    target = ROOT / 'output/tasks/p0-ml-research-20261215/unresolved_reconciliation_v1.json'
    with target.open('xb') as stream:
        stream.write(payload)
    if target.read_bytes() != payload:
        raise ValueError('readback mismatch')
    print(json.dumps({'slots': len(result['slots']), 'strict_states': result['strict_states'],
                      'scenario_states': result['scenario_states'],
                      'distinct_missing_stock_days': len(result['distinct_current_missing_stock_days']),
                      'sha256': hashlib.sha256(payload).hexdigest(), 'formal_pit': False}))


if __name__ == '__main__':
    main()
