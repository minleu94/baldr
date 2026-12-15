"""唯讀盤點暖機報告中的群創換股窗口，不計算或選擇績效。"""
from __future__ import annotations

import json

from scripts.research.audit_sleeve_replay_inputs import DATA, PINS, read_pinned, valid_bar
from scripts.research.audit_v27_warmup_result import WARM


def main():
    pins = json.loads((WARM / 'hashes.json').read_text(encoding='utf8'))
    if pins['inputs']['data/top300_rich_ohlcv_2017_202611.json.gz'] != PINS['prices']:
        raise ValueError('price input mismatch')
    report = read_pinned(WARM / 'report.json.gz', pins['outputs']['report.json.gz'])
    prices = read_pinned(DATA / 'top300_rich_ohlcv_2017_202611.json.gz', PINS['prices'])
    if report.get('candidate_only') is not True or report.get('formal_pit') is not False:
        raise ValueError('report scope mismatch')
    calendar = sorted(prices['top300_by_day'])
    by_day = {day: i for i, day in enumerate(calendar)}
    events = (('2022', '2022-09-29', '2022-10-11'), ('2023', '2023-08-17', '2023-08-28'))
    output = []
    for fold, halt, resume in events:
        for model in ('hgb_combined', 'lgbm_combined'):
            windows = []
            for day, row in sorted(report['folds'][fold]['fits'][model]['daily'].items()):
                i = by_day[day]
                if '3481' not in row['top'] or i + 21 >= len(calendar):
                    continue
                start, end = calendar[i + 1], calendar[i + 21]
                if start >= halt or end < resume:
                    continue
                days = calendar[i + 1:i + 22]
                missing = [d for d in days if not valid_bar(prices['prices'].get('3481', {}).get(d))]
                windows.append({'decision': day, 'entry': start, 'scheduled_exit': end, 'missing_dates': missing})
            output.append({'fold': fold, 'model': model, 'windows': windows})
    print(json.dumps({'events': output, 'candidate_only': True, 'formal_pit': False, 'promotion_eligible': False,
                      'limitations': ['以報告名單事後診斷，不是實際持倉或收益', '未證明事件、行情與日期的 PIT 或成交性',
                                      '窗口彼此重疊，不代表獨立樣本']}, ensure_ascii=False))


if __name__ == '__main__':
    main()
