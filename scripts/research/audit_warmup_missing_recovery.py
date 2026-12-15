"""唯讀比對暖機版缺價鍵與現行庫及封存事件線索。"""
from __future__ import annotations

from collections import Counter
import json
import sqlite3

from scripts.research.audit_sleeve_missing_prices import DB, EVENTS, TPEX, event_hint, event_index, tpex_event_index
from scripts.research.audit_sleeve_replay_inputs import DATA, PINS, read_pinned, valid_bar
from scripts.research.audit_v27_warmup_result import WARM


def missing_keys(report, prices):
    calendar = sorted(prices['top300_by_day'])
    indices = {day: i for i, day in enumerate(calendar)}
    missing = {}
    for fold in ('2022', '2023', '2024', '2025'):
        stop = '2024-12-31' if fold != '2025' else '2026-10-05'
        for model in ('hgb_combined', 'lgbm_combined'):
            for day, item in report['folds'][fold]['fits'][model]['daily'].items():
                if len(item['top']) != 10 or len(set(item['top'])) != 10:
                    raise ValueError('invalid top ten')
                index = indices[day]
                if index + 21 >= len(calendar) or calendar[index + 21] > stop:
                    continue
                for symbol in item['top']:
                    for offset, current in enumerate(calendar[index + 1:index + 22]):
                        if not valid_bar(prices['prices'].get(symbol, {}).get(current)):
                            key = (current, symbol)
                            record = missing.setdefault(key, {'roles': set(), 'folds': set(), 'models': set()})
                            record['roles'].add('entry' if offset == 0 else 'exit' if offset == 20 else 'intermediate')
                            record['folds'].add(fold)
                            record['models'].add(model)
    return missing


def main():
    pins = json.loads((WARM / 'hashes.json').read_text(encoding='utf8'))
    if pins['inputs']['data/top300_rich_ohlcv_2017_202611.json.gz'] != PINS['prices']:
        raise ValueError('warmup input mismatch')
    report = read_pinned(WARM / 'report.json.gz', pins['outputs']['report.json.gz'])
    if report.get('candidate_only') is not True or report.get('formal_pit') is not False:
        raise ValueError('invalid report governance')
    prices = read_pinned(DATA / 'top300_rich_ohlcv_2017_202611.json.gz', PINS['prices'])
    missing = missing_keys(report, prices)
    crosswalk, tpex = event_index(EVENTS), tpex_event_index(TPEX)
    result, counts = [], Counter()
    with sqlite3.connect(DB.resolve().as_uri() + '?mode=ro', uri=True) as db:
        db.execute('PRAGMA query_only=ON')
        db.execute('BEGIN')
        for (day, symbol), info in sorted(missing.items()):
            row = db.execute('SELECT "開盤價", "收盤價" FROM daily_prices WHERE "日期"=? AND "證券代號"=?',
                             (day.replace('-', ''), symbol)).fetchone()
            state = ('absent' if row is None else 'valid' if valid_bar([row[0], None, None, row[1], None, None])
                     else 'invalid')
            counts[state] += 1
            result.append({'day': day, 'symbol': symbol, 'current_db': state,
                           'roles': sorted(info['roles']), 'folds': sorted(info['folds']),
                           'models': sorted(info['models']),
                           'crosswalk_hint': event_hint(crosswalk.get(symbol, []), day),
                           'tpex_hint': event_hint(tpex.get(symbol, []), day) if day <= '2024-12-31'
                           else 'outside_candidate_range'})
    by_fold = {}
    for fold in ('2022', '2023', '2024', '2025'):
        rows = [r for r in result if fold in r['folds']]
        by_fold[fold] = {'keys': len(rows), 'current_db': dict(Counter(r['current_db'] for r in rows)),
                         'crosswalk_hints': dict(Counter(r['crosswalk_hint'] for r in rows)),
                         'tpex_hints': dict(Counter(r['tpex_hint'] for r in rows))}
    print(json.dumps({'unique_keys': len(result), 'unique_symbols': len({r['symbol'] for r in result}),
                      'current_db_counts': dict(counts), 'by_fold': by_fold, 'keys': result,
                      'candidate_only': True, 'formal_pit': False, 'promotion_eligible': False,
                      'limitations': ['現行資料與事件為事後資料，不能證明歷史 PIT、可交易或版本',
                                      '缺報價不等於停牌或下市；事件清單不完整',
                                      'TPEx 事件僅涵蓋候選範圍，非完整市場證據']}, ensure_ascii=False))


if __name__ == '__main__':
    main()
