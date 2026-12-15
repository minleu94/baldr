"""對照事後上市清單與終止事件；不推定證券身分或 PIT。"""
from collections import Counter
import csv
from datetime import date, datetime
import gzip
import hashlib
from html.parser import HTMLParser
import io
import json
import re

from scripts.research.audit_termination_price_identity import FOLDER, MANIFEST_SHA
from scripts.research.capture_twse_listing_history import OUT

RECEIPT_SHA = '8383e146e077d516dd6c0dd93a33967ec7c80fdf24b3109a82461bb228fa253d'


class Rows(HTMLParser):
    def __init__(self):
        super().__init__()
        self.rows, self.row, self.cell = [], None, None

    def handle_starttag(self, tag, attrs):
        if tag == 'tr':
            self.row = []
        elif tag in ('td', 'th') and self.row is not None:
            self.cell = []

    def handle_data(self, data):
        if self.cell is not None:
            self.cell.append(data)

    def handle_endtag(self, tag):
        if tag in ('td', 'th') and self.cell is not None and self.row is not None:
            self.row.append(''.join(self.cell).strip())
            self.cell = None
        elif tag == 'tr' and self.row is not None:
            self.rows.append(self.row)
            self.row = None


def listing_rows(raw):
    parser = Rows()
    parser.feed(raw.decode('utf8'))
    headers = [i for i, row in enumerate(parser.rows)
               if '公司代號' in row and '公司簡稱' in row and '股票上市買賣日期' in row]
    if len(headers) != 1:
        raise ValueError('unexpected listing header')
    header = parser.rows[headers[0]]
    indexes = [header.index(name) for name in ('公司代號', '公司簡稱', '股票上市買賣日期')]
    result = []
    for row in parser.rows[headers[0]+1:]:
        if len(row) != len(header):
            continue
        code, name, stamp = (row[index] for index in indexes)
        if not re.fullmatch(r'\d{4}', code) or not stamp:
            continue
        match = re.fullmatch(r'(\d{2,3})\.(\d{2})\.(\d{2})', stamp)
        if not match:
            raise ValueError('unexpected listing date')
        listing = date(int(match[1]) + 1911, int(match[2]), int(match[3]))
        result.append({'code': code, 'name': name, 'listing_date': listing.isoformat()})
    if not result:
        raise ValueError('no listing rows')
    return result


def main():
    receipt_raw = (OUT / 'receipt.json').read_bytes()
    if hashlib.sha256(receipt_raw).hexdigest() != RECEIPT_SHA:
        raise ValueError('capture receipt hash mismatch')
    receipt = json.loads(receipt_raw)
    raw = (OUT / 'source.html').read_bytes()
    if len(raw) != receipt['bytes'] or hashlib.sha256(raw).hexdigest() != receipt['sha256']:
        raise ValueError('listing source hash mismatch')
    datetime.fromisoformat(receipt['observed_at_utc'])
    manifest_raw = (FOLDER / 'manifest.json').read_bytes()
    if hashlib.sha256(manifest_raw).hexdigest() != MANIFEST_SHA:
        raise ValueError('termination manifest hash mismatch')
    manifest = json.loads(manifest_raw)
    name = 'issuer_termination_events_2014_2026.csv.gz'
    events_raw = (FOLDER / name).read_bytes()
    if hashlib.sha256(events_raw).hexdigest() != manifest['artifacts'][name]['sha256']:
        raise ValueError('termination source hash mismatch')
    events = list(csv.DictReader(io.StringIO(gzip.decompress(events_raw).decode('utf8'), newline='')))
    if len(events) != manifest['artifacts'][name]['row_count']:
        raise ValueError('termination count mismatch')
    listings = listing_rows(raw)
    by_code = {}
    for row in listings:
        by_code.setdefault(row['code'], []).append(row)
    counts, matched = Counter(), []
    for event in events:
        if event['market'] != 'TWSE' or not re.fullmatch(r'\d{4}', event['code']):
            continue
        eligible = [row for row in by_code.get(event['code'], [])
                    if row['listing_date'] < event['termination_date']]
        status = 'no_prior_listing' if not eligible else 'one_prior_listing' if len(eligible) == 1 else 'ambiguous_prior_listings'
        counts[status] += 1
        if len(eligible) == 1:
            matched.append({'code': event['code'], 'listing_name': eligible[0]['name'],
                            'listing_date': eligible[0]['listing_date'], 'termination_name': event['company_name'],
                            'termination_date': event['termination_date']})
    print(json.dumps({'listing_rows': len(listings), 'termination_counts': dict(counts), 'matches': matched,
                      'source_sha256': receipt['sha256'], 'observed_at_utc': receipt['observed_at_utc'],
                      'candidate_only': True, 'formal_pit': False, 'promotion_eligible': False,
                      'limitations': ['同代號時間相符僅為候選，尚未證明同一 issuer、證券種類或全部 episode',
                                      '現行網頁是事後擷取，非歷史當下版本或完整歷史名錄',
                                      '上市期間不等同可交易期間；未核身分更名、併購或停牌']}, ensure_ascii=False))


if __name__ == '__main__':
    main()
