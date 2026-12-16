"""保存信用相鄰官方報表逐欄衝突與雙方來源，不覆寫任何來源。"""
from collections import Counter
from datetime import datetime
import hashlib
import json

from scripts.research.capture_official_credit_gap import DAYS, OUT, ROOT
from scripts.research.read_credit_gap_series import (NEXT, NEXT_SHA, DEC_OVERLAP, DEC_OVERLAP_SHA,
    DEC_REMAINING, DEC_REMAINING_SHA, DEC_DAYS)
from scripts.research.read_official_credit_capture import read_report

CUTOFF = datetime.fromisoformat('2026-12-16T06:00:00+08:00')


def report_location(day, venue):
    if day in DAYS:
        return OUT, None
    if day == '20261201':
        return NEXT, NEXT_SHA
    if day in ('20261203', '20261204', '20261208') or (day == '20261207' and venue == 'twse'):
        return DEC_OVERLAP, DEC_OVERLAP_SHA
    if day in DEC_DAYS:
        return DEC_REMAINING, DEC_REMAINING_SHA
    raise ValueError('unsupported report day')


def differences(venue, day, next_day, first, following):
    """不把缺列當成零，且僅比較同市場同代碼同欄位。"""
    rows = []
    for symbol, a in first.items():
        b = following.get(symbol)
        if b is None:
            continue
        for field in ('margin', 'short'):
            left, right = a[field + '_today_raw'], b[field + '_previous_raw']
            if left is None or right is None or left == right:
                continue
            if type(left) is not int or type(right) is not int:
                raise ValueError('invalid raw integer')
            rows.append({'venue': venue, 'symbol': symbol, 'field': field,
                         'report_date': day, 'next_report_date': next_day,
                         'today_raw': left, 'next_previous_raw': right,
                         'today_source_sha256': a['source_sha256'],
                         'next_source_sha256': b['source_sha256'],
                         'today_observed_at': a['observed_at'], 'next_observed_at': b['observed_at'],
                         'resolution': 'unresolved_conflict', 'formal_pit': False})
    return rows


def main():
    days = (*DAYS, *DEC_DAYS)
    if len(days) != 20 or len(set(days)) != 20 or list(days) != sorted(days):
        raise ValueError('unexpected ordered report days')
    rows = []
    for venue in ('twse', 'tpex'):
        previous = None
        for day in days:
            folder, sha = report_location(day, venue)
            kwargs = {'receipt_sha256': sha} if sha else {}
            current = read_report(folder, venue=venue, report_date=day, decision_at=CUTOFF, **kwargs)
            if current is None:
                raise ValueError('report unavailable at cutoff')
            if previous is not None:
                prior_day, prior = previous
                rows.extend(differences(venue, prior_day, day, prior, current))
            previous = (day, current)
    counts = Counter(row['venue'] + ':' + row['field'] for row in rows)
    if len({(r['venue'], r['symbol'], r['report_date'], r['field']) for r in rows}) != len(rows):
        raise ValueError('duplicate conflict identity')
    doc = {'schema': 'baldr.p0.credit-source-conflicts.v1', 'cutoff': CUTOFF.isoformat(),
           'rows': rows, 'counts': dict(counts), 'report_pairs_per_venue': len(days) - 1,
           'candidate_only': True, 'formal_pit': False, 'promotion_eligible': False,
           'limitations': ['retrospective reports; actual capture time cannot be backdated',
                           'identity and units not independently verified',
                           'conflicts are not resolved; missing records are not represented here',
                           'market-transition adjustments and revisions may cause differences']}
    payload = (json.dumps(doc, ensure_ascii=True, sort_keys=True, separators=(',', ':')) + '\n').encode()
    target = ROOT / 'output/tasks/p0-ml-research-20261215/credit_source_conflicts_v1.json'
    with target.open('xb') as stream:
        stream.write(payload)
    if target.read_bytes() != payload:
        raise ValueError('readback mismatch')
    print(json.dumps({'count': len(rows), 'counts': dict(counts), 'bytes': len(payload),
                      'sha256': hashlib.sha256(payload).hexdigest(), 'formal_pit': False}))


if __name__ == '__main__':
    main()
