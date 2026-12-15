"""固定暖機報告的 5314 換股窗口交叉檢查；不計算績效。"""
import csv
from datetime import datetime
import gzip
import hashlib
import io
import json

from scripts.research.audit_v27_warmup_result import WARM
from scripts.research.probe_archived_sleeve_signals import CALENDAR, CALENDAR_SHA
from scripts.research.audit_recovered_sleeve_coverage import REPORT_SHA
from scripts.research.read_5314_split_asof import TPEX_DIR, TPEX_SHA, read_terms


def find_windows(report, calendar, *, pause_start, resume):
    positions = {day: i for i, day in enumerate(calendar)}
    result = {}
    for model in ('hgb_combined', 'lgbm_combined'):
        windows = []
        for decision, row in sorted(report['folds']['2025']['fits'][model]['daily'].items()):
            i = positions[decision]
            if '5314' not in row['top'] or i + 21 >= len(calendar):
                continue
            entry, exit_day = calendar[i + 1], calendar[i + 21]
            if entry < resume and exit_day >= pause_start:
                role = ('entry_during_pause' if entry >= pause_start else
                        'exit_during_pause' if exit_day < resume else 'crosses_resume')
                windows.append({'decision': decision, 'scheduled_entry': entry, 'scheduled_exit': exit_day,
                                'role': role})
        result[model] = windows
    return result


def main():
    raw, calendar_raw = (WARM / 'report.json.gz').read_bytes(), CALENDAR.read_bytes()
    if (hashlib.sha256(raw).hexdigest() != REPORT_SHA
            or hashlib.sha256(calendar_raw).hexdigest() != CALENDAR_SHA):
        raise ValueError('source digest mismatch')
    report = json.loads(gzip.decompress(raw))
    if report.get('candidate_only') is not True or report.get('formal_pit') is not False:
        raise ValueError('invalid report scope')
    calendar = sorted({row['date'] for row in csv.DictReader(io.StringIO(gzip.decompress(calendar_raw).decode('utf8')))})
    terms = read_terms(TPEX_DIR, archive_sha256=TPEX_SHA,
                       asof=datetime.fromisoformat('2026-12-16T09:00:00+08:00'))
    windows = find_windows(report, calendar, pause_start=terms['pause_start'], resume=terms['resume_date'])
    print(json.dumps({'windows': windows, 'terms': terms, 'candidate_only': True, 'formal_pit': False,
                      'promotion_eligible': False, 'limitations': ['固定名單窗口不是實際成交或持倉',
                      '官方原件於事後取得，不證明歷史 PIT；現金及結算仍未知', '窗口高度重疊，不是獨立試驗']},
                     ensure_ascii=False))


if __name__ == '__main__':
    main()
