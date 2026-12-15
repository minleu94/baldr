"""邊界交易日官方原件與兩來源的四股逐欄唯讀對照。"""
from __future__ import annotations

from collections import Counter
import hashlib
import json
from pathlib import Path
import sqlite3

from scripts.research.audit_credit_gap_versions import integer
from scripts.research.audit_historical_chip_clocks import DB
from scripts.research.capture_credit_boundary import OUT
from scripts.research.capture_official_credit_gap import validate

RECEIPT_PIN = '4e5d8e6e4d2b2df98113183a9e72ce812480c92d924e0ade225d309d7321ae82'
RECENT = Path('F:/Min/Python/Project/FA_Data/sqlite/twstock.db')
SYMBOLS = {'twse': ('2330', '2317'), 'tpex': ('6488', '8069')}
FIELDS = ('margin_purchase', 'margin_balance', 'short_sale', 'short_balance')


def compare(row: tuple, raw: list, venue: str) -> dict:
    positions = (2, 6, 9, 12) if venue == 'twse' else (3, 6, 11, 14)
    result = {}
    for field, value, position in zip(FIELDS, row, positions, strict=True):
        official = integer(raw[position])
        result[field] = 'missing' if type(value) is not int or official is None else 'equal_raw' if value == official else 'different'
    return result


def main() -> None:
    raw_receipt = (OUT / 'capture_receipt.json').read_bytes()
    if hashlib.sha256(raw_receipt).hexdigest() != RECEIPT_PIN:
        raise ValueError('receipt hash mismatch')
    receipt = json.loads(raw_receipt)
    output = {}
    with sqlite3.connect(DB.resolve().as_uri() + '?mode=ro', uri=True) as old, \
         sqlite3.connect(RECENT.resolve().as_uri() + '?mode=ro', uri=True) as recent:
        for db in (old, recent):
            db.execute('PRAGMA query_only=ON')
        for entry in receipt['receipts']:
            venue, day = entry['venue'], entry['requested_date']
            key = venue + ':' + day
            if 'error_type' in entry:
                output[key] = {'status': 'official_capture_failed', 'error_type': entry['error_type']}
                continue
            path = (OUT / entry['file']).resolve()
            if not path.is_relative_to(OUT.resolve()):
                raise ValueError('raw path escapes capture')
            raw = path.read_bytes()
            if hashlib.sha256(raw).hexdigest() != entry['sha256']:
                raise ValueError('raw hash mismatch')
            data = json.loads(raw)
            details = validate(data, venue, day)
            if details['rows'] != entry['rows']:
                raise ValueError('raw row count mismatch')
            table = next(item for item in data['tables'] if item.get('fields') == details['fields'])
            official = {str(item[0]).strip(): item for item in table['data']}
            db = old if day == '20260825' else recent
            counts = Counter()
            for symbol in SYMBOLS[venue]:
                row = db.execute('''SELECT margin_purchase,margin_balance,short_sale,short_balance
                                    FROM credit_transactions WHERE stock_code=? AND decision_date=?''',
                                 (symbol, day[:4] + '-' + day[4:6] + '-' + day[6:])).fetchone()
                if row is None or symbol not in official:
                    counts['missing_symbol'] += 1
                    continue
                for field, state in compare(row, official[symbol], venue).items():
                    counts[field + ':' + state] += 1
            output[key] = {'status': 'compared', 'counts': counts, 'official_observed_at': entry['observed_at_utc'],
                           'raw_sha256': entry['sha256']}
    print(json.dumps({'comparisons': output, 'candidate_only': True, 'formal_pit': False,
                      'promotion_eligible': False,
                      'limitations': ['只抽四碼樣本，不能推論全市場或證券身分',
                                      '事後原件數值相等不證明歷史版本、原始來源或單位',
                                      '不可將此次擷取時鐘回填成歷史時點']}, ensure_ascii=False))


if __name__ == '__main__':
    import sys
    if len(sys.argv) > 1:
        if sys.argv[1:] != ['--retry']:
            raise ValueError('unknown capture')
        from scripts.research.capture_credit_boundary_retry import OUT as RETRY_OUT
        OUT = RETRY_OUT
        RECEIPT_PIN = '9833afdfc9d2e265edc4c86b769fd37e222100fb6f7f7659d80a39fef2e925a6'
    main()
