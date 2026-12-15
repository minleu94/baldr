"""依事後官方報表代碼排序等距抽樣，唯讀比對兩側候選信用數值。"""
from __future__ import annotations

from collections import Counter
import hashlib
import json
import sqlite3
import sys

from scripts.research.audit_credit_boundary_sources import DB, OUT, RECEIPT_PIN, RECENT, compare
from scripts.research.capture_credit_boundary_retry import OUT as RETRY
from scripts.research.capture_official_credit_gap import validate

RETRY_PIN = '9833afdfc9d2e265edc4c86b769fd37e222100fb6f7f7659d80a39fef2e925a6'


def sample_even(values: list[str], size: int) -> list[str]:
    if not values or values != sorted(set(values)) or size < 2 or size > len(values):
        raise ValueError('invalid sample universe')
    return [values[i * (len(values) - 1) // (size - 1)] for i in range(size)]


def checked_entry(folder, pin, venue, day):
    raw = (folder / 'capture_receipt.json').read_bytes()
    if hashlib.sha256(raw).hexdigest() != pin:
        raise ValueError('receipt hash mismatch')
    doc = json.loads(raw)
    entries = [e for e in doc['receipts'] if e['venue'] == venue and e['requested_date'] == day]
    if len(entries) != 1 or 'error_type' in entries[0]:
        raise ValueError('missing official capture')
    entry = entries[0]
    path = (folder / entry['file']).resolve()
    if not path.is_relative_to(folder.resolve()):
        raise ValueError('source escapes directory')
    source = path.read_bytes()
    if hashlib.sha256(source).hexdigest() != entry['sha256']:
        raise ValueError('source hash mismatch')
    obj = json.loads(source)
    details = validate(obj, venue, day)
    if details['rows'] != entry['rows']:
        raise ValueError('row count mismatch')
    table = next(t for t in obj['tables'] if t.get('fields') == details['fields'])
    return entry, {str(row[0]).strip(): row for row in table['data']}


def main() -> None:
    if sys.argv[1:] not in ([], ['--all']):
        raise ValueError('unknown sampling option')
    full = sys.argv[1:] == ['--all']
    output = {}
    with sqlite3.connect(DB.resolve().as_uri() + '?mode=ro', uri=True) as old, \
         sqlite3.connect(RECENT.resolve().as_uri() + '?mode=ro', uri=True) as recent:
        for db in (old, recent):
            db.execute('PRAGMA query_only=ON')
            db.execute('BEGIN')
        for day, folder, pin, db in (('20260825', OUT, RECEIPT_PIN, old),
                                     ('20260826', RETRY, RETRY_PIN, recent)):
            for venue in ('twse', 'tpex'):
                entry, official = checked_entry(folder, pin, venue, day)
                # 以原件所有代碼為母體，含非普通股；不事後刪除缺列。
                chosen = sorted(official) if full else sample_even(sorted(official), 25)
                counts, examples = Counter(), []
                for symbol in chosen:
                    record = db.execute('''SELECT margin_purchase,margin_balance,short_sale,short_balance
                                           FROM credit_transactions WHERE stock_code=? AND decision_date=?''',
                                        (symbol, day[:4] + '-' + day[4:6] + '-' + day[6:])).fetchone()
                    if record is None:
                        counts['missing_symbol'] += 1
                        continue
                    counts['matched_symbols'] += 1
                    for field, state in compare(record, official[symbol], venue).items():
                        counts[field + ':' + state] += 1
                        if state != 'equal_raw' and len(examples) < 5:
                            examples.append({'symbol': symbol, 'field': field, 'status': state})
                output[venue + ':' + day] = {'official_rows': len(official), 'sample_size': len(chosen),
                                             'counts': counts, 'examples': examples,
                                             'official_sha256': entry['sha256'], 'observed_at': entry['observed_at_utc']}
    print(json.dumps({'comparisons': output, 'sampling': 'all official codes' if full else 'sorted official code, 25 equally spaced positions',
                      'candidate_only': True, 'formal_pit': False, 'promotion_eligible': False,
                      'limitations': ['報表含非普通股，未查候選庫有而報表無的代碼；非完整母體證明',
                                      '事後原件不證明當時版本或單位', '不可回填擷取時鐘']}, ensure_ascii=False))


if __name__ == '__main__':
    main()
