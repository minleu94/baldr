"""Capture TPEx 5820 merger termination notice as retrospective evidence."""
from datetime import datetime, timezone
import hashlib
from html.parser import HTMLParser
import json
from pathlib import Path
import re
from urllib.parse import urlparse

import requests

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / 'output/tasks/p0-ml-research-20261215/official_5820_merger_notice_v1'
URL = 'https://www.tpex.org.tw/storage/eb_data/11109/11100107051.html'


class Text(HTMLParser):
    def __init__(self):
        super().__init__()
        self.parts = []

    def handle_data(self, data):
        self.parts.append(data)


def validate(raw: bytes, encoding: str) -> dict:
    if encoding not in ('utf-8', 'big5'):
        raise ValueError('unsupported encoding')
    parser = Text()
    parser.feed(raw.decode(encoding))
    text = re.sub(r'\s+', '', ''.join(parser.parts))
    required = ('11100107051', '5820', '111年11月1日', '111年11月11日', '11.71元', '合併對價')
    if any(marker not in text for marker in required):
        raise ValueError('notice content mismatch')
    return {'symbol': '5820', 'issue_date': '2022-09-29', 'halt_date': '2022-11-01',
            'termination_date': '2022-11-11', 'gross_cash_per_share_twd': '11.71',
            'cash_payment_date': None, 'merger_partner': '2881'}


def main():
    if OUT.exists():
        raise FileExistsError('capture destination exists')
    start = datetime.now(timezone.utc)
    response = requests.get(URL, headers={'User-Agent': 'Mozilla/5.0 BaldrResearch/1.0'}, timeout=35)
    response.raise_for_status()
    if urlparse(response.url).hostname != 'www.tpex.org.tw':
        raise ValueError('unexpected redirect')
    raw = response.content
    finished = datetime.now(timezone.utc)
    for encoding in ('utf-8', 'big5'):
        try:
            terms = validate(raw, encoding)
            break
        except UnicodeDecodeError:
            continue
    else:
        raise ValueError('notice encoding unknown')
    OUT.mkdir(parents=True, exist_ok=False)
    with (OUT / 'notice.html').open('xb') as stream:
        stream.write(raw)
    receipt = {'url': URL, 'status': response.status_code, 'encoding': encoding,
               'started_at_utc': start.isoformat(), 'finished_at_utc': finished.isoformat(),
               'body_sha256': hashlib.sha256(raw).hexdigest(), 'body_bytes': len(raw), 'terms': terms,
               'candidate_only': True, 'formal_pit': False, 'promotion_eligible': False,
               'limitations': ['issue date is not a verified precise publication time',
                               'actual acquisition occurs years after the event',
                               'cash amount is gross, payment date and taxes unverified',
                               'no proof of actual account holding or receipt']}
    with (OUT / 'receipt.json').open('x', encoding='utf8') as stream:
        json.dump(receipt, stream, ensure_ascii=False, indent=2)
    print(json.dumps(receipt, ensure_ascii=True))


if __name__ == '__main__':
    main()
