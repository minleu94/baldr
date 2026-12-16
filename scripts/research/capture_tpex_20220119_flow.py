"""保存上櫃 2022-01-19 官方法人報表，實際取得時鐘不倒填。"""
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
from urllib.parse import urlencode
from urllib.request import Request, urlopen

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / 'output/tasks/p0-ml-research-20261215/tpex_flow_20220119_v1'
BASE = 'https://www.tpex.org.tw/web/stock/3insti/daily_trade/3itrade_hedge_result.php'


def validate(payload):
    if payload.get('date') != '20220119' or str(payload.get('stat', '')).lower() != 'ok':
        raise ValueError('unexpected date or status')
    tables = [table for table in payload.get('tables', []) if isinstance(table, dict)
              and isinstance(table.get('data'), list) and table['data']
              and all(isinstance(row, list) and len(row) >= 24 for row in table['data'])]
    if len(tables) != 1:
        raise ValueError('unexpected or ambiguous table')
    rows = tables[0]['data']
    symbols = [str(row[0]).strip() for row in rows]
    if any(not symbol for symbol in symbols) or len(set(symbols)) != len(symbols):
        raise ValueError('invalid or duplicate code')
    return rows


def main():
    OUT.mkdir(parents=True, exist_ok=False)
    url = BASE + '?' + urlencode({'l': 'zh-tw', 'o': 'json', 'd': '111/01/19', 'se': 'AL'})
    request = Request(url, headers={'User-Agent': 'Mozilla/5.0', 'Accept': 'application/json'})
    with urlopen(request, timeout=30) as response:
        raw = response.read(12_000_001)
        if len(raw) > 12_000_000:
            raise ValueError('response too large')
        observed = datetime.now(timezone.utc).isoformat()
        rows = validate(json.loads(raw.decode('utf-8-sig')))
        digest = hashlib.sha256(raw).hexdigest()
        with (OUT / 'tpex_20220119.json').open('xb') as stream:
            stream.write(raw)
        receipt = {'source_url': url, 'http_status': response.status, 'report_date': '2022-01-19',
                   'observed_at_utc': observed, 'sha256': digest, 'bytes': len(raw), 'rows': len(rows),
                   'candidate_only': True, 'formal_pit': False, 'training_authorized': False,
                   'limitation': '事後取得不證明歷史首版、公開時間或來源授權'}
        with (OUT / 'receipt.json').open('x', encoding='utf8') as stream:
            json.dump(receipt, stream, ensure_ascii=False, indent=2)
        print(json.dumps(receipt, ensure_ascii=False))


if __name__ == '__main__':
    main()
