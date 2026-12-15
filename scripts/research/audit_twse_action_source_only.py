"""直接從決策前官方快照統計事件，不依事後封存挑選候選。"""
from bisect import bisect_right
from collections import Counter, defaultdict
from datetime import date, datetime, time
import csv
import gzip
import hashlib
import io
import json

from scripts.research.audit_twse_action_vintage_asof import ROOT, TAIPEI, load_snapshots
from scripts.research.audit_twse_action_label_lineage import normalized_price
from scripts.research.probe_archived_sleeve_signals import CALENDAR, CALENDAR_SHA


def day_report(day: date, cutoff: datetime, snapshots: list[tuple[datetime, dict]]) -> dict:
    usable = [(stamp, records) for stamp, records in snapshots if stamp <= cutoff]
    if not usable:
        return {'status': 'no_snapshot', 'events': 0, 'labels': {}}
    latest_at = max(stamp for stamp, _ in usable)
    latest = [records for stamp, records in usable if stamp == latest_at]
    if len(latest) != 1:
        return {'status': 'ambiguous_snapshot', 'events': 0, 'labels': {}}
    counts = Counter()
    matched = [(key, rows) for key, rows in latest[0].items() if key[1] == day.isoformat()]
    for (symbol, _), rows in matched:
        if len(rows) != 1:
            counts['ambiguous_row'] += 1
            continue
        row = rows[0]
        label = row['權/息']
        if (not symbol or label not in ('息', '權', '權息')
                or normalized_price(row['除權息前收盤價']) is None
                or normalized_price(row['除權息參考價']) is None):
            counts['invalid_row'] += 1
            continue
        counts[label] += 1
    return {'status': 'snapshot_observed', 'snapshot_at': latest_at.isoformat(),
            'snapshot_age_hours': str(round((cutoff - latest_at).total_seconds() / 3600, 2)),
            'events': len(matched), 'labels': dict(counts)}


def main() -> None:
    raw = CALENDAR.read_bytes()
    if hashlib.sha256(raw).hexdigest() != CALENDAR_SHA:
        raise ValueError('calendar hash mismatch')
    sessions = sorted({date.fromisoformat(row['date']) for row in csv.DictReader(io.StringIO(gzip.decompress(raw).decode('utf8')))})
    snapshots = load_snapshots(ROOT)
    monthly = defaultdict(Counter)
    details = []
    for day in sessions:
        if not date(2026, 7, 30) <= day <= date(2026, 10, 23):
            continue
        pos = bisect_right(sessions, day)
        if pos >= len(sessions):
            raise ValueError('next calendar session unknown')
        cutoff = datetime.combine(sessions[pos], time(21, 20), TAIPEI)
        result = day_report(day, cutoff, snapshots)
        bucket = monthly[day.isoformat()[:7]]
        bucket['sessions'] += 1
        bucket[result['status']] += 1
        bucket['days_with_rows'] += int(result['events'] > 0)
        bucket['days_with_no_rows'] += int(result['events'] == 0)
        for label, count in result['labels'].items():
            bucket[label] += count
        details.append({'event_date': day.isoformat(), 'decision_at': cutoff.isoformat(), **result})
    print(json.dumps({'by_month': {k: dict(v) for k, v in sorted(monthly.items())}, 'daily': details,
                      'snapshot_count': len(snapshots), 'candidate_only': True, 'formal_pit': False,
                      'promotion_eligible': False,
                      'limitations': ['無列可能為來源尚未更新，不能解讀為沒有事件',
                                      '使用事先固定的日曆但其完整性尚未驗證；收據多為 lineage-only',
                                      '來源標籤不證明無其他股數事件、實際訓練資格或身分完整']}, ensure_ascii=False))


if __name__ == '__main__':
    main()
