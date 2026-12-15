"""Cross-check frozen missing-price slots against retained TPEx annual raw events."""
from collections import Counter
from datetime import date, datetime
import gzip
import hashlib
import io
import json
import math
from zipfile import ZipFile
import sqlite3

from scripts.research.audit_pending_price_presence import FOLDER, PRICE_DB
from scripts.research.read_tpex_halt_capture_asof import OUT, RECEIPT_SHA, ARCHIVE_SHA
from scripts.research.v27_trial_registration import validate_pending


def roc_date(raw):
    if raw == '-':
        return None
    year, month, day = map(int, raw.split('/'))
    return date(year + 1911, month, day).isoformat()


def main():
    report_raw = (FOLDER / 'report.json.gz').read_bytes()
    hashes = json.loads((FOLDER / 'hashes.json').read_text())
    if hashlib.sha256(report_raw).hexdigest() != hashes['outputs']['report.json.gz']:
        raise ValueError('report hash mismatch')
    report = json.loads(gzip.decompress(report_raw))
    validate_pending(report)
    slots = [row for row in report['pending'] if row['horizon'] == 20 and row['model'] == 'lgbm']
    receipt_raw = (OUT / 'capture_receipt.json').read_bytes()
    if hashlib.sha256(receipt_raw).hexdigest() != RECEIPT_SHA:
        raise ValueError('receipt hash mismatch')
    receipt = json.loads(receipt_raw)
    archive = (OUT / receipt['archive_path']).resolve()
    if not archive.is_relative_to(OUT.resolve()):
        raise ValueError('archive path escapes source')
    packed = archive.read_bytes()
    if hashlib.sha256(packed).hexdigest() != ARCHIVE_SHA or receipt['archive_sha256'] != ARCHIVE_SHA:
        raise ValueError('archive hash mismatch')
    events, covered_years = {}, []
    years = sorted({int(row[field][:4]) for row in slots for field in ('entry', 'scheduled_exit')})
    with ZipFile(io.BytesIO(packed)) as bundle:
        for year in years:
            name = f'raw/tpex_sprc_historical_{year}.json'
            entries = [item for item in receipt['requests'] if item.get('raw_path') == name
                       and item.get('capture_status') == 'captured_http_200']
            if len(entries) != 1:
                raise ValueError('annual capture unavailable')
            entry = entries[0]
            observed = datetime.fromisoformat(entry['finished_at_utc'])
            if observed.utcoffset() is None:
                raise ValueError('unknown observation clock')
            raw = bundle.read(name)
            if hashlib.sha256(raw).hexdigest() != entry['sha256'] or len(raw) != entry['received_bytes']:
                raise ValueError('annual source hash mismatch')
            doc = json.loads(raw)
            fields = ('有價證券類別', '有價證券代號', '暫停交易日期', '暫停交易時間')
            tables = [table for table in doc['tables'] if all(field in table.get('fields', []) for field in fields)]
            if str(doc.get('stat', '')).lower() != 'ok' or str(doc.get('date')) != str(year) or len(tables) != 1:
                raise ValueError('annual source schema mismatch')
            table = tables[0]
            for row in table['data']:
                item = dict(zip(table['fields'], row, strict=True))
                day = roc_date(item['暫停交易日期'])
                if item['有價證券類別'] == '上櫃股票' and day:
                    key = (str(item['有價證券代號']).strip(), day)
                    events.setdefault(key, []).append({'halt_time': item['暫停交易時間'],
                                                     'observed_at': observed.isoformat(), 'sha256': entry['sha256']})
            covered_years.append(year)
    counts, matches = Counter(), []
    with sqlite3.connect(PRICE_DB.resolve().as_uri() + '?mode=ro', uri=True) as db:
        db.execute('PRAGMA query_only=ON')
        for row in slots:
            for endpoint in ('entry', 'scheduled_exit'):
                price = db.execute('SELECT "開盤價" FROM daily_prices WHERE "證券代號"=? AND "日期"=?',
                                   (row['symbol'], row[endpoint].replace('-', ''))).fetchall()
                if len(price) > 1:
                    raise ValueError('duplicate price')
                try:
                    valid = bool(price and price[0][0] is not None and math.isfinite(float(price[0][0]))
                                 and float(price[0][0]) > 0)
                except (TypeError, ValueError):
                    valid = False
                if valid:
                    continue
                found = events.get((row['symbol'], row[endpoint]), [])
                if found:
                    counts[endpoint] += 1
                    matches.append({'symbol': row['symbol'], 'decision': row['decision'], 'endpoint': endpoint,
                                    'day': row[endpoint], 'official_rows': found})
    print(json.dumps({'slots': len(slots), 'covered_years': covered_years, 'matches': matches,
                      'counts': dict(counts), 'candidate_only': True, 'formal_pit': False,
                      'promotion_eligible': False,
                      'limitations': ['annual TPEx raw sources observed retrospectively',
                                      'exact-date halt matches only; absence is unknown',
                                      'does not establish historical availability, market identity or execution']},
                     ensure_ascii=True))


if __name__ == '__main__':
    main()
