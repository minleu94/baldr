"""重用已完成的逐日全期掃描，證明無同日雙庫時不可能有跨庫同鍵衝突。"""
from datetime import date
import hashlib
import json

from scripts.research.historical_issuer_crosswalk import ROOT

BASE = ROOT / 'output/tasks/p0-ml-research-20261215'
FOLDER = BASE / 'evidence/chip-daily-gaps-v4'
AUDIT_SHA = '34e90c3349d4a36ef66e7f0e5f5607eee5bc13a26e93b35746acf4391a1bf62e'
PROCESS_SHA = '915acefc07602bfc3cfe0dc3ebc8e9b117af4a3386624c9b5444ac00292a1cd1'
TABLES = ('institutional_flows', 'credit_transactions')


def build(audit, process):
    if (audit['candidate_only'] is not True or audit['formal_pit'] is not False
            or process['name'] != 'audit' or process['status'] != 'pass' or process['return_code'] != 0
            or process['process_tree_closed'] is not True or process['active_processes_before_close'] != 0):
        raise ValueError('invalid source audit')
    outside = audit['outside_supplied_calendar']
    if set(outside) != {f'{source}:{table}' for source in ('historical', 'recent') for table in TABLES}:
        raise ValueError('missing outside-calendar scope')
    if any(outside.values()):
        raise ValueError('outside-calendar source dates require separate reconciliation')
    totals = {table: {'historical_rows': 0, 'recent_rows': 0, 'overlapping_dates': [],
                      'cross_db_conflict_cells': 0} for table in TABLES}
    output, seen = [], set()
    for row in audit['days']:
        day = row['day']
        if date.fromisoformat(day).isoformat() != day or day in seen or not '2017-01-01' <= day <= '2026-12-14':
            raise ValueError('invalid or duplicate date')
        seen.add(day)
        result = {'day': day, 'tables': {}}
        for table in TABLES:
            sources = row['sources'][table]
            if set(sources) != {'historical', 'recent'} or any(type(v) is not int or v < 0 for v in sources.values()):
                raise ValueError('invalid source count')
            old, new = sources['historical'], sources['recent']
            totals[table]['historical_rows'] += old
            totals[table]['recent_rows'] += new
            if old and new:
                totals[table]['overlapping_dates'].append(day)
                totals[table]['cross_db_conflict_cells'] = None
            result['tables'][table] = {'historical_rows': old, 'recent_rows': new,
                                       'same_day_overlap_possible': bool(old and new),
                                       'cross_db_conflict_cells': None if old and new else 0}
        output.append(result)
    if not output or len(output) != len(seen):
        raise ValueError('invalid days')
    return {'schema': 'baldr.p0.cross-db-conflict-evidence.v1', 'days': output, 'totals': totals,
            'candidate_only': True, 'formal_pit': False, 'promotion_eligible': False,
            'limitations': ['separate read-only connections were not one atomic snapshot across both databases',
                            'scope is ISO-text decision_date range in the pinned source scan, not malformed or later dates',
                            'zero cross-db conflict follows from no same-day rows, not row-by-row numeric verification',
                            'does not cover official report conflicts, within-source revisions, market identity or units',
                            'supplied calendar completeness and historical source clocks are not established']}


def main():
    raw, process_raw = (FOLDER / 'audit.log').read_bytes(), (FOLDER / 'audit.process.json').read_bytes()
    if hashlib.sha256(raw).hexdigest() != AUDIT_SHA or hashlib.sha256(process_raw).hexdigest() != PROCESS_SHA:
        raise ValueError('source hash mismatch')
    result = build(json.loads(raw), json.loads(process_raw))
    if len(result['days']) != 2423 or any(result['totals'][table]['overlapping_dates'] for table in TABLES):
        raise ValueError('unexpected scope or overlap requires row-level reconciliation')
    result.update({'audit_sha256': AUDIT_SHA, 'process_sha256': PROCESS_SHA})
    payload = (json.dumps(result, ensure_ascii=True, sort_keys=True, separators=(',', ':')) + '\n').encode()
    target = BASE / 'source_conflicts_cross_db_v1.json'
    with target.open('xb') as stream:
        stream.write(payload)
    if target.read_bytes() != payload:
        raise ValueError('readback mismatch')
    print(json.dumps({'days': len(result['days']), 'totals': result['totals'],
                      'sha256': hashlib.sha256(payload).hexdigest(), 'bytes': len(payload)}))


if __name__ == '__main__':
    main()
