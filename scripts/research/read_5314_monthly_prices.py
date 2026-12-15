"""Verify retrospective TPEx 5314 monthly quotes and their observation clocks."""
from datetime import datetime
from decimal import Decimal, InvalidOperation
import hashlib
import json
from pathlib import Path
import sqlite3

from scripts.research.capture_5314_monthly_prices import OUT, ITEMS
from scripts.research.capture_arena_missing_stock_open_endpoints import _match_endpoints, _request_for
from scripts.research.audit_pending_price_presence import PRICE_DB

RECEIPT_SHA = '8e18224de34c1844103180d13d6c1bfa404a6f00118e0e6f1b0b5bd717d878f7'


def read_month(folder: Path, *, month: str, asof: datetime, receipt_sha256: str) -> dict:
    if asof.utcoffset() is None:
        raise ValueError('timezone required')
    receipt_raw = (folder / 'receipt.json').read_bytes()
    if hashlib.sha256(receipt_raw).hexdigest() != receipt_sha256:
        raise ValueError('receipt hash mismatch')
    receipt = json.loads(receipt_raw)
    if (receipt.get('candidate_only') is not True or receipt.get('formal_pit') is not False
            or receipt.get('promotion_eligible') is not False):
        raise ValueError('invalid scope')
    records = [item for item in receipt['reports'] if item['month'] == month]
    requests = [item for item in ITEMS if item['month'] == month]
    if len(records) != 1 or len(requests) != 1:
        raise ValueError('invalid report scope')
    item, request = records[0], requests[0]
    expected_url, method, params, _, _ = _request_for(request)
    if (method != 'POST' or item.get('symbol') != '5314' or item.get('url') != expected_url
            or item.get('request') != params or item.get('filename') != month + '.json'):
        raise ValueError('source request mismatch')
    observed = datetime.fromisoformat(item['finished_at_utc'])
    started = datetime.fromisoformat(item['started_at_utc'])
    if observed.utcoffset() is None or started.utcoffset() is None or started > observed:
        raise ValueError('invalid capture clock')
    if asof < observed:
        return {'month': month, 'rows': [], 'observed': False}
    path = (folder / item['filename']).resolve()
    if not path.is_relative_to(folder.resolve()):
        raise ValueError('path escapes source')
    raw = path.read_bytes()
    if item['http_status'] != 200 or len(raw) != item['bytes'] or hashlib.sha256(raw).hexdigest() != item['sha256']:
        raise ValueError('source hash mismatch')
    doc = json.loads(raw.decode('utf-8-sig'))
    if (doc.get('stat') != 'ok' or str(doc.get('code')) != '5314'
            or str(doc.get('date')) != month.replace('-', '') + '01'):
        raise ValueError('source identity or month mismatch')
    rows = _match_endpoints(request, doc)
    if rows != item['matches']:
        raise ValueError('source rows mismatch')
    for row in rows:
        if row['status'] != 'source_open_positive':
            raise ValueError('missing requested open')
        try:
            value = Decimal(row['raw_open'].replace(',', ''))
            if not value.is_finite() or value <= 0:
                raise ValueError('invalid open')
        except (InvalidOperation, AttributeError) as exc:
            raise ValueError('invalid open') from exc
    return {'month': month, 'rows': rows, 'observed': True, 'observed_at': observed.isoformat(),
            'source_sha256': item['sha256'], 'source_code': str(doc['code'])}


def main():
    before = datetime.fromisoformat('2025-03-31T09:00:00+08:00')
    after = datetime.fromisoformat('2026-12-16T09:00:00+08:00')
    reports = [read_month(OUT, month=month, asof=after, receipt_sha256=RECEIPT_SHA)
               for month in ('2025-02', '2025-03')]
    if any(read_month(OUT, month=month, asof=before, receipt_sha256=RECEIPT_SHA)['rows']
           for month in ('2025-02', '2025-03')):
        raise ValueError('historical asof unexpectedly returned data')
    matched, missing, different = [], [], []
    with sqlite3.connect(PRICE_DB.resolve().as_uri() + '?mode=ro', uri=True) as db:
        db.execute('PRAGMA query_only=ON')
        for report in reports:
            for item in report['rows']:
                rows = db.execute('SELECT "開盤價" FROM daily_prices WHERE "證券代號"=? AND "日期"=?',
                                  ('5314', item['endpoint_date'].replace('-', ''))).fetchall()
                if len(rows) > 1:
                    raise ValueError('duplicate local rows')
                if not rows or rows[0][0] is None:
                    missing.append(item['endpoint_date'])
                elif Decimal(str(rows[0][0])) == Decimal(item['raw_open'].replace(',', '')):
                    matched.append(item['endpoint_date'])
                else:
                    different.append(item['endpoint_date'])
    print(json.dumps({'reports': reports, 'historical_readable': 0, 'local_equal': matched,
                      'local_missing': missing, 'local_different': different,
                      'candidate_only': True, 'formal_pit': False, 'promotion_eligible': False,
                      'limitations': ['request and response code match does not prove historical issuer episode',
                                      'retrospective quotes do not prove historical version or execution']}))


if __name__ == '__main__':
    main()
