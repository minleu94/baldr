"""擷取期交所群創衍生品調整函，保留其引述的現股換股條件。"""
from __future__ import annotations

from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import urllib.request

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / 'output/tasks/p0-ml-research-20261215/official_3481_taifex_v1'
SOURCES = (
    ('2022', 'https://www.taifex.com.tw/file/taifex/CHINESE/11/attach/3481_20221011.pdf'),
    ('2023', 'https://www.taifex.com.tw/file/taifex/CHINESE/11/attach/3481_20230828.pdf'),
)


def main():
    OUT.mkdir(parents=True, exist_ok=False)
    entries = []
    for year, url in SOURCES:
        request = urllib.request.Request(url, headers={'User-Agent': 'Mozilla/5.0 (Baldr research evidence)'})
        with urllib.request.urlopen(request, timeout=35) as response:
            raw = response.read(2_000_001)
        observed = datetime.now(timezone.utc)
        if not raw.startswith(b'%PDF-') or len(raw) > 2_000_000:
            raise ValueError('invalid PDF')
        filename = f'{year}.pdf'
        with (OUT / filename).open('xb') as handle:
            handle.write(raw)
        entries.append({'year': year, 'url': url, 'file': filename, 'sha256': hashlib.sha256(raw).hexdigest(),
                        'bytes': len(raw), 'observed_at_utc': observed.isoformat(),
                        'text_verification': 'manual_official_pdf_reading_not_automated'})
    receipt = {'schema': 'baldr.taifex-capital-terms-capture.v1', 'entries': entries,
               'candidate_only': True, 'formal_pit': False, 'promotion_eligible': False,
               'limitations': ['期交所衍生品函引述現股條件，不代表現金已支付', '事後擷取不得倒填歷史可得時鐘']}
    raw = json.dumps(receipt, ensure_ascii=False, sort_keys=True, indent=2).encode('utf8')
    with (OUT / 'capture_receipt.json').open('xb') as handle:
        handle.write(raw)
    print(json.dumps({'receipt_sha256': hashlib.sha256(raw).hexdigest(), 'entries': entries,
                      'candidate_only': True, 'formal_pit': False}, ensure_ascii=False))


if __name__ == '__main__':
    main()
