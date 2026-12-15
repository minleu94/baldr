"""依固定日曆列舉籌碼來源每日列數，缺來源不補零。"""
import csv
from datetime import date
import gzip
import hashlib
import io
import json
import sqlite3

from scripts.research.probe_archived_sleeve_signals import CALENDAR, CALENDAR_SHA
from scripts.research.probe_join_v27_coverage import OLD, NEW
from scripts.research.colab_shards import sessions


def main():
    raw = CALENDAR.read_bytes()
    if hashlib.sha256(raw).hexdigest() != CALENDAR_SHA:
        raise ValueError('historical calendar hash mismatch')
    historic = {row['date'] for row in csv.DictReader(io.StringIO(gzip.decompress(raw).decode('utf8')))
                if '2017-01-01' <= row['date'] < '2026-01-01'}
    calendar = sorted(historic | set(sessions(date(2026, 1, 1), date(2026, 12, 14))))
    all_counts = {}
    for label, path in (('historical', OLD), ('recent', NEW)):
        with sqlite3.connect(path.as_uri() + '?mode=ro', uri=True) as db:
            db.execute('PRAGMA query_only=ON')
            db.execute('PRAGMA temp_store=MEMORY')
            for table in ('institutional_flows', 'credit_transactions'):
                query = f"""SELECT decision_date, count(*) FROM {table}
                    WHERE decision_date BETWEEN '2017-01-01' AND '2026-12-14'
                    GROUP BY decision_date"""
                all_counts[(label, table)] = dict(db.execute(query))
    days = []
    for day in calendar:
        counts = {table: {source: all_counts[(source, table)].get(day, 0)
                          for source in ('historical', 'recent')}
                  for table in ('institutional_flows', 'credit_transactions')}
        days.append({'day': day, 'sources': counts})
    calendar_set = set(calendar)
    outside_calendar = {label + ':' + table: sorted(set(counts) - calendar_set)
                        for (label, table), counts in all_counts.items()}
    print(json.dumps({'days': days, 'calendar_sha256': CALENDAR_SHA, 'candidate_only': True,
                      'outside_supplied_calendar': outside_calendar,
                      'formal_pit': False, 'limitations': [
                          '只統計來源列存在，不驗股票身分、單位或可得時間',
                          '2026 日曆為預排日加兩個已知休市，其他臨時休市仍需核對']}))


if __name__ == '__main__':
    main()
