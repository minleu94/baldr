"""擷取 3037 官方停復牌公告，僅記實際取得時鐘；不寫正式資料。"""
from __future__ import annotations

from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import urllib.request

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / 'output/tasks/p0-ml-research-20261215/official_3037_halt_notices_v1'
SOURCES = (
    ('halt', '2022-02-21', '2022-02-22',
     'https://investoredu.twse.com.tw/FileSystem/FileUpload/fa4214cf-f5f9-4d6f-898a-e9cf0946c588.pdf'),
    ('resume', '2022-02-22', '2022-02-23',
     'https://www.twse.com.tw/staticFiles/news/news/tsecnews/ff8080817d22b9cb017f20e22f4605dd.pdf'),
)


def main():
    OUT.mkdir(parents=True, exist_ok=False)
    entries = []
    for kind, publication_date, effective_date, url in SOURCES:
        request = urllib.request.Request(url, headers={'User-Agent': 'Mozilla/5.0 (Baldr research evidence)'})
        with urllib.request.urlopen(request, timeout=35) as response:
            raw = response.read(2_000_001)
        observed = datetime.now(timezone.utc)
        if not raw.startswith(b'%PDF-') or len(raw) > 2_000_000:
            raise ValueError('invalid official PDF')
        filename = kind + '.pdf'
        with (OUT / filename).open('xb') as handle:
            handle.write(raw)
        entries.append({'kind': kind, 'symbol': '3037', 'market': 'TWSE', 'url': url,
                        'publication_date_only': publication_date, 'effective_date': effective_date,
                        'observed_at_utc': observed.isoformat(), 'file': filename,
                        'sha256': hashlib.sha256(raw).hexdigest(), 'bytes': len(raw),
                        'source_text_validation': 'manual_official_pdf_reading_not_automated'})
    receipt = {'schema': 'baldr.official-dated-halt-notices.v1', 'entries': entries,
               'candidate_only': True, 'formal_pit': False, 'promotion_eligible': False,
               'limitations': ['公告僅有日期，未證明歷史精確發布時刻或版本', '實際擷取時間不得倒填']}
    data = json.dumps(receipt, ensure_ascii=False, sort_keys=True, indent=2).encode('utf8')
    with (OUT / 'capture_receipt.json').open('xb') as handle:
        handle.write(data)
    print(json.dumps({'receipt_sha256': hashlib.sha256(data).hexdigest(), 'entries': entries,
                      'candidate_only': True, 'formal_pit': False}, ensure_ascii=False))


if __name__ == '__main__':
    main()
