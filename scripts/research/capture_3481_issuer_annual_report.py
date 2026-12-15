"""擷取群創公開年報作事後付款執行證據；不記入正式帳或回填歷史時鐘。"""
from __future__ import annotations

from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import urllib.request

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / 'output/tasks/p0-ml-research-20261215/official_3481_2023_annual_v1'
URL = 'https://www.innolux.com/Uploads/22/2023Annual%20Report_5397ad.pdf'
MAX_BYTES = 20_000_000


def main():
    OUT.mkdir(parents=True, exist_ok=False)
    request = urllib.request.Request(URL, headers={'User-Agent': 'Mozilla/5.0 (Baldr research evidence)'})
    with urllib.request.urlopen(request, timeout=45) as response:
        length = response.headers.get('Content-Length')
        if length and int(length) > MAX_BYTES:
            raise ValueError('annual report exceeds evidence size limit')
        data = response.read(MAX_BYTES + 1)
    observed = datetime.now(timezone.utc)
    if not data.startswith(b'%PDF-') or len(data) > MAX_BYTES:
        raise ValueError('invalid or oversized annual report')
    with (OUT / '2023_annual.pdf').open('xb') as f:
        f.write(data)
    receipt = {'schema': 'baldr.issuer-annual-capture.v1', 'symbol': '3481', 'year': 2023,
               'url': URL, 'file': '2023_annual.pdf', 'bytes': len(data),
               'sha256': hashlib.sha256(data).hexdigest(), 'observed_at_utc': observed.isoformat(),
               'text_validation': 'manual_issuer_pdf_reading_not_automated',
               'candidate_only': True, 'formal_pit': False, 'promotion_eligible': False,
               'limitations': ['年報事後記載公司層級執行，非個別帳戶入帳證明', '取得時間不可倒填']}
    raw = json.dumps(receipt, ensure_ascii=False, sort_keys=True, indent=2).encode('utf8')
    with (OUT / 'capture_receipt.json').open('xb') as f:
        f.write(raw)
    print(json.dumps({'receipt_sha256': hashlib.sha256(raw).hexdigest(), **receipt}, ensure_ascii=False))


if __name__ == '__main__':
    main()
