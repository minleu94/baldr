"""保存 5483 的 2021 年官方重大訊息索引，保留實際取得時間。"""
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
from urllib.parse import urlencode
from urllib.request import Request, urlopen

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / 'output/tasks/p0-ml-research-20261215/mops_5483_dividend_2021_v1'
BASE = 'https://mopsov.twse.com.tw/mops/web/ajax_t05st01'


def main():
    OUT.mkdir(parents=True, exist_ok=False)
    url = BASE + '?' + urlencode({'TYPEK': 'all', 'co_id': '5483', 'encodeURIComponent': '1',
        'firstin': '1', 'inpuType': 'co_id', 'off': '1', 'step': '1', 'year': '110'})
    with urlopen(Request(url, headers={'User-Agent': 'Mozilla/5.0'}), timeout=30) as response:
        raw = response.read(10_000_001)
        captured = datetime.now(timezone.utc).isoformat()
        if response.status != 200 or not raw or len(raw) > 10_000_000:
            raise ValueError('invalid MOPS response')
        html = raw.decode('utf-8-sig')
        if '5483' not in html or '除息基準日' not in html:
            raise ValueError('expected company or announcement absent')
        with (OUT / 'index.html').open('xb') as stream:
            stream.write(raw)
        receipt = {'url': url, 'http_status': response.status, 'observed_at_utc': captured,
                   'bytes': len(raw), 'sha256': hashlib.sha256(raw).hexdigest(),
                   'candidate_only': True, 'formal_pit': False, 'training_authorized': False,
                   'limitation': '事後取得索引；尚未核對公告明細或付款'}
        with (OUT / 'index_receipt.json').open('x', encoding='utf8') as stream:
            json.dump(receipt, stream, ensure_ascii=False, indent=2)
        print(json.dumps(receipt, sort_keys=True))


if __name__ == '__main__':
    main()
