"""以固定日曆核對來源記錄時鐘，不授予 PIT 或主要模型資格。"""
import argparse
import csv
from datetime import date, datetime
import gzip
import hashlib
import io
import json
import sqlite3

from scripts.research.probe_archived_sleeve_signals import CALENDAR, CALENDAR_SHA
from scripts.research.probe_join_v27_coverage import OLD, NEW
from scripts.research.colab_shards import PIN as CALENDAR_2026_SHA, sessions


def calendar_pairs(raw, first, last, extra_days=()):
    if hashlib.sha256(raw).hexdigest() != CALENDAR_SHA:
        raise ValueError('calendar hash mismatch')
    historical = {row['date'] for row in csv.DictReader(io.StringIO(gzip.decompress(raw).decode('utf8')))}
    days = sorted(({day for day in historical if day < '2026-01-01'} | set(extra_days))
                  if extra_days else historical)
    pairs = [(day.replace('-', ''), days[i + 1]) for i, day in enumerate(days[:-1])
             if first <= day <= last]
    if not pairs:
        raise ValueError('calendar has no sessions')
    return pairs


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--first', default='2017-01-01')
    parser.add_argument('--last', default='2017-12-31')
    args = parser.parse_args()
    if (datetime.fromisoformat(args.first).date().isoformat() != args.first
            or datetime.fromisoformat(args.last).date().isoformat() != args.last
            or not '2017-01-01' <= args.first <= args.last <= '2026-12-14'):
        raise ValueError('invalid or unsupported range')
    extra = list(sessions(date(2026, 1, 1), date(2026, 12, 15))) if args.last >= '2026-01-01' else ()
    pairs = calendar_pairs(CALENDAR.read_bytes(), args.first, args.last, extra_days=extra)
    values = ','.join('(?,?)' for _ in pairs)
    params = [value for pair in pairs for value in pair]
    output = {}
    with sqlite3.connect(NEW.as_uri() + '?mode=ro', uri=True) as db:
        db.execute('PRAGMA query_only=ON')
        db.execute('PRAGMA temp_store=MEMORY')
        db.execute('ATTACH DATABASE ? AS history', (OLD.as_uri() + '?mode=ro',))
        for table, fields in (
                ('institutional_flows', ('foreign_investor_net', 'investment_trust_net', 'dealer_net')),
                ('credit_transactions', ('margin_balance', 'short_balance'))):
            def available(alias, field, time):
                date_condition = (f" AND ({alias}.available_date IS NULL OR {alias}.available_date<=d.next_day)"
                                  if alias == 'n' else '')
                return (f"({alias}.{field} IS NOT NULL AND {alias}.observed_at IS NOT NULL "
                        f"AND julianday({alias}.observed_at)<=julianday(d.next_day||'T{time}+08:00')"
                        f"{date_condition})")
            projections = ', '.join(
                f'SUM(CASE WHEN {available("h", f, stamp)} OR {available("n", f, stamp)} THEN 1 ELSE 0 END)'
                for stamp in ('21:20:00', '09:00:00') for f in fields)
            query = f'''WITH decisions(data_day,next_day) AS (VALUES {values})
                SELECT p."日期", d.next_day, COUNT(*), {projections}
                FROM decisions d JOIN daily_prices p ON p."日期"=d.data_day
                LEFT JOIN history.{table} h ON h.stock_code=p."證券代號"
                  AND h.decision_date=substr(p."日期",1,4)||'-'||substr(p."日期",5,2)||'-'||substr(p."日期",7,2)
                LEFT JOIN main.{table} n ON n.stock_code=p."證券代號"
                  AND n.decision_date=substr(p."日期",1,4)||'-'||substr(p."日期",5,2)||'-'||substr(p."日期",7,2)
                WHERE length(p."證券代號")=4 AND p."證券代號" NOT GLOB '*[^0-9]*'
                  AND substr(p."證券代號",1,1)!='0'
                GROUP BY p."日期",d.next_day ORDER BY p."日期"'''
            output[table] = [{'data_day': row[0], 'decision_day': row[1], 'price_candidates': row[2],
                              'clock_present': dict(zip(fields, row[3:3+len(fields)], strict=True)),
                              'clock_by_open': dict(zip(fields, row[3+len(fields):], strict=True))}
                             for row in db.execute(query, params)]
    print(json.dumps({'first': args.first, 'last': args.last, 'daily': output,
                      'calendar_sha256': CALENDAR_SHA, 'calendar_2026_sha256': CALENDAR_2026_SHA if extra else None,
                      'candidate_only': True,
                      'formal_pit': False, 'promotion_eligible': False,
                      'limitations': ['next session 09:00 and 21:20 are clock checks, not executable-trade proof',
                                      'recorded timestamp is not proof of original source availability',
                                      'current price denominator may contain revisions and non-ordinary shares',
                                      '2026 schedule includes known closures but other unscheduled closures are unverified',
                                      'source authenticity, units and identity remain unverified']}))


if __name__ == '__main__':
    main()
