"""保留信用餘額的雙延遲原值候選與事後來源時鐘，不授 PIT。"""
from collections import Counter
import argparse
from datetime import date, datetime, time, timedelta, timezone
import gzip
import hashlib
import io
import json
from pathlib import Path
import re
import sqlite3

from scripts.research.audit_sleeve_replay_inputs import DATA, PINS, read_pinned
from scripts.research.chip_join_view import joined_rows
from scripts.research.map_historical_chip_lags import CALENDAR, calendar_days
from scripts.research.probe_join_v27_coverage import OLD, NEW
from scripts.research.run_t86_flow_period import process_io, scope, source_clock_rows, write_stream

TAIPEI = timezone(timedelta(hours=8))
ROOT = Path(__file__).resolve().parents[2] / 'output/tasks/p0-ml-research-20261215'
OUTPUT = ROOT / 'credit_period_candidates_2022_v1.json.gz'
FIELDS = ('margin_balance', 'short_balance')


def candidate(row, *, source_day, decision, research_at):
    """實際觀察時間保留事後值；假設截止前不可使用明知晚發的值。"""
    if row is None:
        return {field: {'status': 'missing', 'value': None} for field in FIELDS}
    sources = row.get('sources', {})
    try:
        if (row['date'] != source_day or not sources or decision.utcoffset() is None
                or research_at.utcoffset() is None):
            raise ValueError('invalid source')
        for source in sources.values():
            observed = datetime.fromisoformat(source['observed_at'])
            if observed.utcoffset() is None or observed > research_at:
                raise ValueError('invalid observation clock')
            available = source.get('available_date')
            if available and datetime.combine(date.fromisoformat(available) + timedelta(days=1),
                                               time.min, TAIPEI) > decision:
                return {field: {'status': 'known_late', 'value': None} for field in FIELDS}
    except (KeyError, TypeError, ValueError, OverflowError):
        return {field: {'status': 'unverified_clock', 'value': None} for field in FIELDS}
    result = {}
    for field in FIELDS:
        item = row['fields'][field]
        status, value = item['status'], item['value']
        if status not in ('single_source', 'equal') or type(value) is not int:
            result[field] = {'status': status if status in ('missing', 'conflict') else 'invalid_value',
                             'value': None}
        else:
            result[field] = {'status': 'retrospective_candidate', 'value': value}
    return result


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--first', default='2022-01-03')
    parser.add_argument('--last', default='2022-12-30')
    parser.add_argument('--output-name', default=OUTPUT.name)
    args = parser.parse_args()
    if (not re.fullmatch(r'credit_period_candidates_[a-zA-Z0-9_-]{1,80}\.json\.gz', args.output_name)
            or not '2018-01-02' <= args.first <= args.last <= '2022-12-30'):
        raise ValueError('invalid research range or output name')
    output = ROOT / args.output_name
    before = process_io()
    research_at = datetime.now(timezone.utc)
    calendar_raw = CALENDAR.read_bytes()
    calendar = calendar_days(calendar_raw)
    prices = read_pinned(DATA / 'top300_rich_ohlcv_2017_202611.json.gz', PINS['prices'])
    days, source_days, universes = scope(calendar, prices['top300_by_day'], args.first, args.last)
    symbols = sorted({symbol for day in days for symbol in universes[day]})
    with sqlite3.connect(OLD.as_uri() + '?mode=ro', uri=True) as old, sqlite3.connect(NEW.as_uri() + '?mode=ro', uri=True) as recent:
        for db in (old, recent):
            db.execute('PRAGMA query_only=ON')
            db.execute('PRAGMA temp_store=MEMORY')
        rows = {(row['symbol'], row['date']): row for row in joined_rows(old, recent,
            table='credit_transactions', first=source_days[0], last=source_days[-1],
            order='symbol', symbols=symbols)}
    counts = Counter()
    metadata = {'schema': 'baldr.p0.credit-period-candidate.v1', 'research_at': research_at.isoformat(),
        'first': days[0], 'last': days[-1], 'calendar_sha256': hashlib.sha256(calendar_raw).hexdigest(),
        'prices_sha256': PINS['prices'], 'candidate_only': True, 'formal_pit': False,
        'training_authorized': False, 'cloud_upload_authorized': False, 'promotion_eligible': False,
        'limitations': ['retrospective database rows and actual observed_at, not historical source receipts',
                        'missing source version, historical identity and units not verified',
                        'balances are not confirmed next-day prior-balance official reports',
                        'database snapshots not hashed atomically; no training or cloud authorization']}
    def matrices():
        for day in days:
            idx = calendar.index(day)
            decision = datetime.combine(date.fromisoformat(day), time(21, 20), TAIPEI)
            if decision > research_at:
                raise ValueError('decision after research clock')
            batch = []
            for symbol in universes[day]:
                lags = {}
                for lag in (1, 2):
                    source_day = calendar[idx-lag]
                    item = candidate(rows.get((symbol, source_day)), source_day=source_day,
                                     decision=decision, research_at=research_at)
                    counts.update('t' + str(lag) + ':' + field + ':' + values['status']
                                  for field, values in item.items())
                    lags[str(lag)] = {'source_day': source_day, 'fields': item}
                batch.append({'symbol': symbol, 'lags': lags})
            counts['stock_days'] += len(batch)
            yield {'decision_at': decision.isoformat(), 'universe': len(batch), 'rows': batch}
    with output.open('xb') as raw, gzip.GzipFile(fileobj=raw, mode='wb', mtime=0) as zipped, \
            io.TextIOWrapper(zipped, encoding='utf8', newline='') as stream:
        write_stream(stream, metadata, source_clock_rows(rows), matrices())
    digest = hashlib.sha256()
    with output.open('rb') as raw:
        for chunk in iter(lambda: raw.read(1024 * 1024), b''):
            digest.update(chunk)
    after = process_io()
    print(json.dumps({'decision_days': len(days), 'counts': counts, 'bytes': output.stat().st_size,
        'sha256': digest.hexdigest(), 'source_clock_rows': len(rows),
        'process_logical_read_bytes': after['read_bytes'] - before['read_bytes'],
        'process_logical_write_bytes': after['write_bytes'] - before['write_bytes'],
        'candidate_only': True, 'training_authorized': False}, sort_keys=True))


if __name__ == '__main__':
    main()
