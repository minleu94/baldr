"""As-of verification of retained 5820 monthly official quote responses."""
from datetime import datetime
from decimal import Decimal
import hashlib
import json
from pathlib import Path
import sqlite3

from scripts.research.audit_pending_price_presence import PRICE_DB
from scripts.research.capture_5820_monthly_prices import OUT, ITEMS
from scripts.research.capture_arena_missing_stock_open_endpoints import _match_endpoints, _request_for

RECEIPT_SHA = '5510d5bb0697aeb1bd84522ddebf4f866ce0f043e78d3bd0dec9f989d3e345f0'


def read_month(folder: Path, *, month: str, receipt_sha256: str, asof: datetime) -> dict:
    if asof.utcoffset() is None:
        raise ValueError('timezone required')
    receipt_raw = (folder / 'receipt.json').read_bytes()
    if hashlib.sha256(receipt_raw).hexdigest() != receipt_sha256:
        raise ValueError('receipt hash mismatch')
    receipt = json.loads(receipt_raw)
    if (receipt.get('candidate_only') is not True or receipt.get('formal_pit') is not False
            or receipt.get('promotion_eligible') is not False):
        raise ValueError('invalid scope')
    reports = [r for r in receipt['reports'] if r['month'] == month]
    requests = [r for r in ITEMS if r['month'] == month]
    if len(reports) != 1 or len(requests) != 1:
        raise ValueError('invalid report scope')
    item, request = reports[0], requests[0]
    url, method, params, _, _ = _request_for(request)
    if (method != 'POST' or item.get('symbol') != '5820' or item.get('url') != url
            or item.get('request') != params or item.get('filename') != month + '.json'):
        raise ValueError('request mismatch')
    started = datetime.fromisoformat(item['started_at_utc'])
    observed = datetime.fromisoformat(item['finished_at_utc'])
    if started.utcoffset() is None or observed.utcoffset() is None or started > observed:
        raise ValueError('invalid capture clock')
    if asof < observed:
        return {'month': month, 'rows': [], 'observed': False}
    path = (folder / item['filename']).resolve()
    if not path.is_relative_to(folder.resolve()):
        raise ValueError('source path escapes')
    raw = path.read_bytes()
    if item['http_status'] != 200 or len(raw) != item['bytes'] or hashlib.sha256(raw).hexdigest() != item['sha256']:
        raise ValueError('source hash mismatch')
    doc = json.loads(raw.decode('utf-8-sig'))
    if (doc.get('stat') != 'ok' or str(doc.get('code')) != '5820'
            or str(doc.get('date')) != month.replace('-', '') + '01'):
        raise ValueError('source identity or month mismatch')
    rows = _match_endpoints(request, doc)
    if rows != item['matches'] or any(row['status'] != 'source_open_positive' for row in rows):
        raise ValueError('source endpoint mismatch')
    return {'month': month, 'rows': rows, 'observed': True, 'observed_at': observed.isoformat(),
            'source_sha256': item['sha256'], 'source_code': '5820'}


def main():
    before = datetime.fromisoformat('2022-11-11T09:00:00+08:00')
    after = datetime.now().astimezone()
    months = ('2022-09', '2022-10')
    if any(read_month(OUT, month=m, receipt_sha256=RECEIPT_SHA, asof=before)['rows'] for m in months):
        raise ValueError('historical source unexpectedly available')
    reports = [read_month(OUT, month=m, receipt_sha256=RECEIPT_SHA, asof=after) for m in months]
    equal, missing, different = [], [], []
    with sqlite3.connect(PRICE_DB.resolve().as_uri() + '?mode=ro', uri=True) as db:
        db.execute('PRAGMA query_only=ON')
        for report in reports:
            for item in report['rows']:
                rows = db.execute('SELECT "開盤價" FROM daily_prices WHERE "證券代號"=? AND "日期"=?',
                                  ('5820', item['endpoint_date'].replace('-', ''))).fetchall()
                if len(rows) > 1:
                    raise ValueError('duplicate local rows')
                if not rows or rows[0][0] is None:
                    missing.append(item['endpoint_date'])
                elif Decimal(str(rows[0][0])) == Decimal(item['raw_open'].replace(',', '')):
                    equal.append(item['endpoint_date'])
                else:
                    different.append(item['endpoint_date'])
    print(json.dumps({'reports': reports, 'historical_readable': 0, 'local_equal': equal,
                      'local_missing': missing, 'local_different': different,
                      'candidate_only': True, 'formal_pit': False, 'promotion_eligible': False,
                      'limitations': ['retrospective quote not contemporaneous custody or executable fill',
                                      'gross merger price is not net proceeds or proof of payment']}))


if __name__ == '__main__':
    main()
