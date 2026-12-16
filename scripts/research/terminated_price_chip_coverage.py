"""以終止事件候選和個股行情日為分母，核對籌碼原始欄位存在性。"""
from collections import Counter, defaultdict
import argparse
from datetime import date
import hashlib
import json
import sqlite3

from scripts.research.historical_issuer_crosswalk import ROOT
from scripts.research.probe_join_v27_coverage import OLD, NEW

CROSSWALK = ROOT / 'output/tasks/p0-ml-research-20261215/evidence/historical-issuer-crosswalk-v1/audit.log'
CROSSWALK_SHA = 'e6f0f568a44fd7caabc8faefafc4e42f6ad743edfe6b329da89fecd0a3c20a1e'


def _summary(row):
    if row['status'] == 'missing_event':
        return 'missing_event'
    if row['status'] != 'identity_unverified':
        return 'multiple_events'
    event = row['events'][0]
    if not event['listing_date_candidate']:
        return 'listing_unknown'
    return 'name_equal' if event['listing_name_equals_termination_name'] else 'name_differs'


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--crosswalk', type=str)
    parser.add_argument('--crosswalk-sha256')
    parser.add_argument('--symbol')
    args = parser.parse_args()
    if bool(args.crosswalk) != bool(args.crosswalk_sha256):
        raise ValueError('crosswalk and hash must be supplied together')
    from pathlib import Path
    path = Path(args.crosswalk) if args.crosswalk else CROSSWALK
    expected = args.crosswalk_sha256 if args.crosswalk else CROSSWALK_SHA
    raw = path.read_bytes()
    if hashlib.sha256(raw).hexdigest() != expected:
        raise ValueError('crosswalk hash mismatch')
    crosswalk = json.loads(raw)
    rows, totals = [], defaultdict(Counter)
    with sqlite3.connect(NEW.as_uri() + '?mode=ro', uri=True) as db:
        db.execute('PRAGMA query_only=ON')
        db.execute('PRAGMA temp_store=MEMORY')
        db.execute('ATTACH DATABASE ? AS history', (OLD.as_uri() + '?mode=ro',))
        for item in crosswalk['rows']:
            if args.symbol and item['symbol'] != args.symbol:
                continue
            bucket = _summary(item)
            if len(item['events']) != 1:
                totals[bucket]['symbols_without_unique_event'] += 1
                continue
            event = item['events'][0]
            termination = date.fromisoformat(event['termination_date']).strftime('%Y%m%d')
            listing = (date.fromisoformat(event['listing_date_candidate']).strftime('%Y%m%d')
                       if event['listing_date_candidate'] else '20170101')
            start = max('20170101', listing)
            group = {'symbol': item['symbol'], 'market_candidate': event['market'], 'category': bucket,
                     'start': start, 'termination_exclusive': termination}
            for table, fields in (
                    ('institutional_flows', ('foreign_investor_net', 'investment_trust_net', 'dealer_net')),
                    ('credit_transactions', ('margin_balance', 'short_balance'))):
                projections = ', '.join(f'SUM(CASE WHEN h.{field} IS NOT NULL OR n.{field} IS NOT NULL THEN 1 ELSE 0 END)'
                                        for field in fields)
                query = f'''SELECT COUNT(*), {projections} FROM daily_prices p
                    LEFT JOIN history.{table} h ON h.stock_code=p."證券代號"
                      AND h.decision_date=substr(p."日期",1,4)||'-'||substr(p."日期",5,2)||'-'||substr(p."日期",7,2)
                    LEFT JOIN main.{table} n ON n.stock_code=p."證券代號"
                      AND n.decision_date=substr(p."日期",1,4)||'-'||substr(p."日期",5,2)||'-'||substr(p."日期",7,2)
                    WHERE p."證券代號"=? AND p."日期">=? AND p."日期"<?'''
                found = db.execute(query, (item['symbol'], start, termination)).fetchone()
                present = {field: int(value or 0) for field, value in zip(fields, found[1:], strict=True)}
                group[table] = {'price_days': found[0], 'field_present': present}
                totals[bucket][table + ':price_days'] += found[0]
                for field, value in present.items():
                    totals[bucket][table + ':' + field] += value
            totals[bucket]['symbols'] += 1
            rows.append(group)
    if args.symbol and len(rows) != 1:
        raise ValueError('symbol missing or has no unique event')
    print(json.dumps({'crosswalk_sha256': expected, 'rows': rows,
                      'totals': {k: dict(v) for k, v in totals.items()},
                      'candidate_only': True, 'formal_pit': False, 'promotion_eligible': False,
                      'limitations': ['matching code or name does not establish issuer identity',
                                      'unknown listing uses study start, not a proven listing date',
                                      'current price and chip rows are not proof of historical availability or units',
                                      'counts do not verify source conflict, tradability or complete calendar']}))


if __name__ == '__main__':
    main()
