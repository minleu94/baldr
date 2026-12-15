"""保存櫃買中心申請上櫃公開 CSV 與實際擷取時鐘。"""
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
from urllib.request import Request, urlopen

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / 'output/tasks/p0-ml-research-20261215/tpex-listing-history-capture-v1'
URL = 'https://www.tpex.org.tw/web/regular_emerging/apply_schedule/applicant/applicant_companies_download_UTF-8.php?l=zh-tw&y=ALL'


def main():
    with urlopen(Request(URL, headers={'User-Agent': 'Mozilla/5.0 BaldrResearch/1.0'}), timeout=45) as response:
        if response.status != 200:
            raise ValueError('unexpected response status')
        content_type = response.headers.get('Content-Type', '')
        raw = response.read(5_000_001)
    observed_at = datetime.now(timezone.utc).isoformat()
    if len(raw) > 5_000_000 or 'csv' not in content_type.lower() or '股票上櫃買賣日期'.encode('utf8') not in raw:
        raise ValueError('unexpected response content')
    OUT.mkdir(parents=True, exist_ok=False)
    with (OUT / 'source.csv').open('xb') as stream:
        stream.write(raw)
    receipt = {'url': URL, 'observed_at_utc': observed_at, 'status': 200, 'content_type': content_type,
               'bytes': len(raw), 'sha256': hashlib.sha256(raw).hexdigest(), 'candidate_only': True,
               'formal_pit': False, 'promotion_eligible': False}
    with (OUT / 'receipt.json').open('x', encoding='utf8') as stream:
        json.dump(receipt, stream, ensure_ascii=False, indent=2)
    print(json.dumps(receipt, ensure_ascii=False))


if __name__ == '__main__':
    main()
