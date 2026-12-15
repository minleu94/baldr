"""依事後事件線索盤點固定 H20 名單窗口；不計算績效或假設成交。"""
from collections import Counter
import csv
import gzip
import hashlib
import io
import json

from scripts.research.audit_recovered_sleeve_coverage import REPORT_SHA
from scripts.research.audit_v27_warmup_result import WARM
from scripts.research.audit_warmup_corporate_pause_leads import LEADS
from scripts.research.probe_archived_sleeve_signals import CALENDAR, CALENDAR_SHA


def classify_windows(report, calendar, leads):
    if not calendar or calendar != sorted(set(calendar)):
        raise ValueError('日曆重複或非遞增')
    index = {day: pos for pos, day in enumerate(calendar)}
    results = []
    for lead in leads:
        start, end, symbol = lead['start'], lead['end'], lead['symbol']
        if start > end:
            raise ValueError('事件區間倒置')
        for fold in ('2022', '2023', '2024', '2025'):
            boundary = '2024-12-31' if fold != '2025' else '2026-10-05'
            for model in ('hgb_combined', 'lgbm_combined'):
                windows = []
                for decision, row in sorted(report['folds'][fold]['fits'][model]['daily'].items()):
                    if decision not in index:
                        raise ValueError('決策日未在日曆中')
                    top = row['top']
                    if len(top) != 10 or len(set(top)) != 10:
                        raise ValueError('固定名單不完整')
                    pos = index[decision]
                    if symbol not in top or pos + 21 >= len(calendar):
                        continue
                    entry, exit_day = calendar[pos + 1], calendar[pos + 21]
                    if exit_day > boundary or entry > end or exit_day < start:
                        continue
                    role = ('entry_in_pause' if start <= entry <= end else
                            'exit_in_pause' if start <= exit_day <= end else 'crosses_pause')
                    windows.append({'decision': decision, 'entry': entry, 'exit': exit_day, 'role': role})
                if windows:
                    results.append({'symbol': symbol, 'start': start, 'end': end, 'kind': lead['kind'],
                                    'source_url': lead['url'], 'fold': fold, 'model': model,
                                    'count': len(windows), 'roles': dict(Counter(w['role'] for w in windows)),
                                    'windows': windows})
    return results


def main():
    report_raw, calendar_raw = (WARM / 'report.json.gz').read_bytes(), CALENDAR.read_bytes()
    if hashlib.sha256(report_raw).hexdigest() != REPORT_SHA or hashlib.sha256(calendar_raw).hexdigest() != CALENDAR_SHA:
        raise ValueError('來源雜湊不符')
    report = json.loads(gzip.decompress(report_raw))
    if (report.get('candidate_only') is not True or report.get('formal_pit') is not False
            or report.get('promotion_eligible') is not False):
        raise ValueError('研究範圍不符')
    calendar = sorted({row['date'] for row in csv.DictReader(io.StringIO(gzip.decompress(calendar_raw).decode('utf8')))})
    results = classify_windows(report, calendar, LEADS)
    print(json.dumps({'results': results, 'candidate_only': True, 'formal_pit': False,
                      'promotion_eligible': False, 'limitations': [
                          '事件窗口為事後線索，非已驗證歷史公告或完整事件集',
                          '固定名單與排程不代表實際持倉、成交或可交易性',
                          '各模型及高度重疊窗口不可視為獨立試驗，未計算績效']}, ensure_ascii=False))


if __name__ == '__main__':
    main()
