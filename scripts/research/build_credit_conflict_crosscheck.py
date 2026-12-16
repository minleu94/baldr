"""以既有保管的上櫃官方快照交叉核對信用衝突，不自動裁決。"""
from collections import Counter
from datetime import datetime
import hashlib
import json

from scripts.research.historical_issuer_crosswalk import ROOT
from scripts.research.v27_observed import credit_endpoints

BASE = ROOT / 'output/tasks/p0-ml-research-20261215'
CONFLICT_SHA = '4e02f79511798bc455adfe1e6d8784b3b53af5d142f91baca5a9abea4f7063ac'
CUTOFF = datetime.fromisoformat('2026-12-16T06:00:00+08:00')


def compare(row, shares):
    """上櫃 OpenAPI 已按 1,000 股／張轉換；缺值不比較、不補零。"""
    if shares is None:
        return 'third_source_missing'
    if type(shares) is not int or shares < 0 or shares % 1000:
        raise ValueError('invalid official share count')
    raw = shares // 1000
    if type(row['today_raw']) is not int or type(row['next_previous_raw']) is not int:
        raise ValueError('invalid conflicting values')
    same_today = raw == row['today_raw']
    same_next = raw == row['next_previous_raw']
    if same_today and same_next:
        raise ValueError('input is not a conflict')
    return 'matches_today' if same_today else 'matches_next_previous' if same_next else 'matches_neither'


def main():
    raw = (BASE / 'credit_source_conflicts_v1.json').read_bytes()
    if hashlib.sha256(raw).hexdigest() != CONFLICT_SHA:
        raise ValueError('conflict source hash mismatch')
    source = json.loads(raw)
    if (source['schema'] != 'baldr.p0.credit-source-conflicts.v1' or source['formal_pit'] is not False
            or source['promotion_eligible'] is not False or len(source['rows']) != 122):
        raise ValueError('invalid source scope')
    days = sorted({f"{row['report_date'][:4]}-{row['report_date'][4:6]}-{row['report_date'][6:]}"
                   for row in source['rows'] if row['venue'] == 'tpex' and row['field'] == 'margin'})
    snapshots, pins = credit_endpoints(ROOT / 'output/pit_snapshots/credit_sbl', days, CUTOFF)
    rows, counts = [], Counter()
    for row in source['rows']:
        day = f"{row['report_date'][:4]}-{row['report_date'][4:6]}-{row['report_date'][6:]}"
        relevant = row['venue'] == 'tpex' and row['field'] == 'margin'
        if not relevant:
            status, pin, shares = 'outside_third_source_scope', None, None
        else:
            shares = snapshots.get(day, {}).get(row['symbol'])
            status, pin = compare(row, shares), pins.get(day)
        counts[status] += 1
        rows.append({**row, 'crosscheck_status': status, 'third_source_shares': shares,
                     'third_source': pin, 'resolution': 'unresolved_conflict'})
    doc = {'schema': 'baldr.p0.credit-conflict-crosscheck.v1', 'rows': rows, 'counts': dict(counts),
           'source_sha256': CONFLICT_SHA, 'snapshot_pins': pins, 'cutoff': CUTOFF.isoformat(),
           'candidate_only': True, 'formal_pit': False, 'promotion_eligible': False,
           'limitations': ['official formats may share an upstream source; matching is not independent adjudication',
                           'source captures are retrospective and do not establish historical PIT',
                           'only TPEx margin balance was compared; missing snapshots do not establish missing official data',
                           'all original conflicts remain unresolved and no values are selected']}
    payload = (json.dumps(doc, ensure_ascii=True, sort_keys=True, separators=(',', ':')) + '\n').encode()
    target = BASE / 'credit_conflict_crosscheck_v1.json'
    with target.open('xb') as stream:
        stream.write(payload)
    if target.read_bytes() != payload:
        raise ValueError('readback mismatch')
    print(json.dumps({'rows': len(rows), 'counts': dict(counts), 'snapshot_dates': sorted(pins),
                      'sha256': hashlib.sha256(payload).hexdigest(), 'bytes': len(payload)}))


if __name__ == '__main__':
    main()
