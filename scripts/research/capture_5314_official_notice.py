"""Capture the official 5314 share-exchange notice as retrospective research evidence."""
from datetime import datetime, timezone
import hashlib
from html.parser import HTMLParser
import json
from pathlib import Path
import re
from urllib.parse import urlparse

import requests

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / 'output/tasks/p0-ml-research-20261215/official_5314_exchange_notice_v1'
URL = ('https://dsp.tpex.org.tw/web/announcement/announcement_detail.php?'
       'content_file=MTE0MDAwMDg5MDEuaHRtbA%3D%3D&content_number=MTE0MDAwMDg5MDE%3D')


class Text(HTMLParser):
    def __init__(self):
        super().__init__()
        self.parts = []

    def handle_data(self, data):
        self.parts.append(data)


def validate(raw: bytes) -> dict:
    parser = Text()
    parser.feed(raw.decode('utf-8'))
    text = re.sub(r'\s+', '', ''.join(parser.parts))
    required = ('114年03月12日', '11400008901', '5314', '每1股換發新股票20股',
                '114年3月20日至114年3月28日', '新股票換發基準日：114年3月28日',
                '新股票換發日期：114年3月31日', '新股票開始櫃檯買賣日期：114年3月31日')
    if any(marker not in text for marker in required):
        raise ValueError('official notice content mismatch')
    return {'symbol': '5314', 'issue_date': '2025-03-12', 'pause_start': '2025-03-20',
            'pause_end': '2025-03-28', 'record_date': '2025-03-28', 'delivery_date': '2025-03-31',
            'resume_date': '2025-03-31', 'new_shares_per_old': 20, 'cash_terms': None}


def main():
    if OUT.exists():
        raise FileExistsError('capture destination already exists')
    start = datetime.now(timezone.utc)
    response = requests.get(URL, headers={'User-Agent': 'Mozilla/5.0 BaldrResearch/1.0'}, timeout=35)
    response.raise_for_status()
    if urlparse(response.url).hostname != 'dsp.tpex.org.tw':
        raise ValueError('unexpected source redirect')
    raw = response.content
    finished = datetime.now(timezone.utc)
    terms = validate(raw)
    OUT.mkdir(parents=True, exist_ok=False)
    digest = hashlib.sha256(raw).hexdigest()
    with (OUT / 'notice.html').open('xb') as stream:
        stream.write(raw)
    receipt = {'url': URL, 'resolved_url': response.url, 'status': response.status_code,
               'started_at_utc': start.isoformat(), 'finished_at_utc': finished.isoformat(),
               'body_sha256': digest, 'body_bytes': len(raw), 'terms': terms,
               'candidate_only': True, 'formal_pit': False, 'promotion_eligible': False,
               'limitations': ['issue date is not a precise publication timestamp',
                               'retrieval time is not historical contemporaneous custody',
                               'absence of cash terms is not proof no cash was due',
                               'no account delivery or execution evidence']}
    with (OUT / 'receipt.json').open('x', encoding='utf8') as stream:
        json.dump(receipt, stream, ensure_ascii=False, indent=2)
    print(json.dumps(receipt, ensure_ascii=True))


if __name__ == '__main__':
    main()
