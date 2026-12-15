"""唯讀核對既有 T86 大包的擷取與下一交易日決策時鐘。"""
from collections import Counter
import csv
from datetime import date, datetime, time, timedelta, timezone
import hashlib
import io
import json
from pathlib import Path
import zipfile

ROOT = Path(__file__).resolve().parents[2]
BUNDLE = ROOT / 'output/ml_arena_observed_population_t86_20261108_v1/arena_observed_population_t86_candidates.zip'
PIN = 'c2afa6c5346cb0ca408750ad86a69b9139c72e987def38d9ce3905e84dfef36a'
TAIPEI = timezone(timedelta(hours=8))


def clock_status(row):
    source = date.fromisoformat(row['source_report_date'])
    captured = datetime.fromisoformat(row['captured_at_utc'])
    if captured.utcoffset() is None or captured.astimezone(TAIPEI).date() < source:
        raise ValueError('invalid source or capture clock')
    if not row['available_session_date'] and row['availability_mapping_status'] == 'no_next_session_in_calendar':
        return 'next_session_unknown'
    decision_day = date.fromisoformat(row['available_session_date'])
    if (decision_day <= source or row['availability_mapping_status'] != 'next_taiex_session'):
        raise ValueError('invalid source, decision or capture clock')
    decision = datetime.combine(decision_day, time(21, 20), TAIPEI)
    return 'captured_by_next_decision' if captured <= decision else 'captured_after_next_decision'


def main():
    digest = hashlib.sha256()
    with BUNDLE.open('rb') as source:
        for chunk in iter(lambda: source.read(1024 * 1024), b''):
            digest.update(chunk)
    if digest.hexdigest() != PIN:
        raise ValueError('bundle digest mismatch')
    counts, years, seen = Counter(), {}, set()
    with zipfile.ZipFile(BUNDLE) as bundle:
        with bundle.open('t86_source_report_sessions.csv') as source:
            for row in csv.DictReader(io.TextIOWrapper(source, encoding='utf-8-sig', newline='')):
                day = row['source_report_date']
                if day in seen:
                    raise ValueError('duplicate source day')
                seen.add(day)
                status = clock_status(row)
                counts[status] += 1
                years.setdefault(day[:4], Counter())[status] += 1
    print(json.dumps({'bundle_sha256': PIN, 'report_days': len(seen), 'counts': dict(counts),
                      'years': {y: dict(v) for y, v in sorted(years.items())},
                      'candidate_only': True, 'formal_pit': False, 'promotion_eligible': False,
                      'limitations': ['收據日曆映射由封存提供，未獨立證明交易日曆完整',
                                      '當時封存時間非官方首次發布時間；未核逐股數值或歷史版本',
                                      '上市 T86 不代表上櫃或完整普通股母體']}, ensure_ascii=False))


if __name__ == '__main__':
    main()
