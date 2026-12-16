"""將既有官方停牌線索接回原槽位，獨立呈現事後取消進場情境。"""
from collections import Counter
from datetime import datetime, time, timedelta, timezone
import gzip
import hashlib
import json

from scripts.research.build_20240822_halt_overlay import DEST
from scripts.research.build_p0_unresolved_reconciliation import slot_key
from scripts.research.historical_issuer_crosswalk import ROOT
from scripts.research.read_20240822_halt_asof import read_events
from scripts.research.read_pending_research_evidence import MANIFEST_SHA

BASE = ROOT / 'output/tasks/p0-ml-research-20261215'
BASE_SHA = 'b6d95083597b850c2fbef016f7431394273c8600b55722ea6e54a3a314cc6592'
OVERLAY_MANIFEST_SHA = '28fcf3001d60d81c77fae59627e7fb6cc77b3161e1e2b57062a68b258b658464'
OVERLAY_SHA = '8ce193acf05bf00f4e8d1f08d75edeeeb383424e41938e2066f3ba52eefe6a40'
TAIPEI = timezone(timedelta(hours=8))


def attach(base, overlay, events):
    if (base['schema'] != 'baldr.p0.unresolved-evidence.v1'
            or overlay['schema'] != 'baldr.pending_halt_overlay.v1'
            or overlay['base_manifest_sha256'] != MANIFEST_SHA
            or any(doc['formal_pit'] is not False or doc['promotion_eligible'] is not False for doc in (base, overlay))):
        raise ValueError('source scope mismatch')
    slots = {slot_key(row['slot']): row for row in base['slots']}
    if len(slots) != len(base['slots']):
        raise ValueError('duplicate base slot')
    rows, seen, counts = [], set(), Counter()
    generated = datetime.fromisoformat(overlay['generated_at_utc'])
    for item in overlay['rows']:
        key = slot_key(item['slot'])
        if key in seen or key not in slots or slots[key]['slot'] != item['slot']:
            raise ValueError('duplicate or mismatched overlay slot')
        seen.add(key)
        role, symbol = item['endpoint'], item['slot']['symbol']
        source = events.get(symbol, [])
        if (role not in ('entry', 'scheduled_exit') or role not in slots[key]['current_database_missing_endpoints']
                or item['kind'] != 'halt_candidate' or item['outcome_status'] != 'pending'
                or len(source) != 2 or [event.kind for event in source] != ['halt', 'resume']):
            raise ValueError('invalid halt evidence')
        halt, resume = source
        opening = datetime.combine(datetime.fromisoformat(item['slot'][role]).date(), time(9), TAIPEI)
        observed = datetime.fromisoformat(item['source_observed_at'])
        if (observed.utcoffset() is None or generated.utcoffset() is None or observed > generated
                or item['source_sha256'] != halt.evidence_id or observed != halt.available_at
                or datetime.fromisoformat(item['event_effective_at']) != halt.effective_at
                or not halt.effective_at <= opening < resume.effective_at):
            raise ValueError('halt source or clock mismatch')
        state = 'assumed_entry_cancelled' if role == 'entry' else 'exit_pending_no_assumed_sale'
        counts[state] += 1
        rows.append({'slot': item['slot'], 'endpoint': role, 'event': item,
                     'strict_original_state': 'pending', 'sensitivity_state': state,
                     'source_inputs_available_at': observed.isoformat()})
    if len(seen) != len(overlay['rows']):
        raise ValueError('overlay coverage mismatch')
    return {'schema': 'baldr.p0.pending-halt-sensitivity.v1', 'rows': rows, 'counts': dict(counts),
            'original_strict_states': base['strict_states'], 'candidate_only': True,
            'formal_pit': False, 'promotion_eligible': False, 'training_eligible': False,
            'assumptions': ['retrospective halt is assumed applicable to the scheduled 09:00 open',
                            'untradable entry is cancelled without replacement',
                            'scheduled exit remains pending; resume does not itself prove a sale'],
            'limitations': ['annual source was captured retrospectively and is unavailable at the historical decision',
                            'simulation is not actual execution, complete outcomes or strategy performance',
                            'source input availability is not the generated artifact completion time']}


def main():
    raw = (BASE / 'unresolved_evidence_v1.json').read_bytes()
    meta = (DEST / 'manifest.json').read_bytes()
    packed = (DEST / 'overlay.json.gz').read_bytes()
    if any(hashlib.sha256(value).hexdigest() != expected for value, expected in
           ((raw, BASE_SHA), (meta, OVERLAY_MANIFEST_SHA), (packed, OVERLAY_SHA))):
        raise ValueError('source hash mismatch')
    manifest, overlay = json.loads(meta), json.loads(gzip.decompress(packed))
    if (manifest['sha256'] != OVERLAY_SHA or manifest['bytes'] != len(packed)
            or manifest['count'] != len(overlay['rows']) or manifest['generated_at_utc'] != overlay['generated_at_utc']):
        raise ValueError('overlay receipt mismatch')
    generated = datetime.fromisoformat(overlay['generated_at_utc'])
    events = {symbol: read_events(symbol, generated) for symbol in ('2887', '2888')}
    result = attach(json.loads(raw), overlay, events)
    if result['counts'] != {'assumed_entry_cancelled': 9, 'exit_pending_no_assumed_sale': 13}:
        raise ValueError('unexpected overlay coverage')
    result.update({'base_sha256': BASE_SHA, 'overlay_sha256': OVERLAY_SHA,
                   'overlay_manifest_sha256': OVERLAY_MANIFEST_SHA})
    payload = (json.dumps(result, ensure_ascii=True, sort_keys=True, separators=(',', ':')) + '\n').encode()
    target = BASE / 'pending_halt_sensitivity_v1.json'
    with target.open('xb') as stream:
        stream.write(payload)
    if target.read_bytes() != payload:
        raise ValueError('readback mismatch')
    print(json.dumps({'counts': result['counts'], 'sha256': hashlib.sha256(payload).hexdigest(), 'bytes': len(payload)}))


if __name__ == '__main__':
    main()
