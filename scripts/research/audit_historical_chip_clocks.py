"""唯讀抽查歷史候選庫的實際觀測時間；不以抓取時間倒填公告時鐘。"""
from collections import Counter
from datetime import date, datetime, time, timedelta, timezone
import json
from pathlib import Path
import sqlite3

DB = Path(r'D:\Min\Python\Project\FA_Data_candidate\free_data_completion_20261121\phase3c_history_2014_2026.db')
SYMBOLS = ('2330', '2317', '6488', '8069')
TAIPEI = timezone(timedelta(hours=8))


def classify(event: str, observed: str) -> tuple[str, str]:
    event_day = date.fromisoformat(event)
    stamp = datetime.fromisoformat(observed)
    if stamp.utcoffset() is None:
        return 'naive', 'unknown'
    local = stamp.astimezone(TAIPEI)
    if local.date() < event_day:
        return 'before_event', local.isoformat()
    if local <= datetime.combine(event_day, time(21, 20), TAIPEI):
        return 'same_day_by_2120', local.isoformat()
    return 'later', local.isoformat()


def main() -> None:
    output = {}
    with sqlite3.connect(DB.resolve().as_uri() + '?mode=ro', uri=True) as db:
        db.execute('PRAGMA query_only=ON')
        db.execute('BEGIN')
        for table in ('institutional_flows', 'credit_transactions'):
            groups = {}
            for symbol in SYMBOLS:
                counts = Counter()
                years = {}
                times = []
                rows = db.execute(f'''SELECT decision_date, observed_at, source_version, quality FROM {table}
                                      WHERE stock_code=? AND decision_date BETWEEN ? AND ? ORDER BY decision_date''',
                                  (symbol, '2017-01-01', '2026-08-25'))
                for day, observed, source, quality in rows:
                    status, local = classify(day, observed)
                    counts[status] += 1
                    counts['source:' + source] += 1
                    counts['quality:' + quality] += 1
                    bucket = years.setdefault(day[:4], Counter())
                    bucket[status] += 1
                    if local != 'unknown':
                        times.append(local)
                groups[symbol] = {'counts': counts, 'years': years, 'first_observed': min(times) if times else None,
                                  'last_observed': max(times) if times else None}
            output[table] = groups
    print(json.dumps({'symbols': SYMBOLS, 'tables': output, 'candidate_only': True, 'formal_pit': False,
                      'promotion_eligible': False,
                      'limitations': ['四檔非隨機抽樣，不能推論全庫', '觀測時間不代表首次發布或完整版本',
                                      '當日 21:20 只是指定研究截止，不等同 T+1 規則證明']}, ensure_ascii=False))


if __name__ == '__main__':
    main()
