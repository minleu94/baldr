"""事後擷取上櫃除權息結果，僅作多天期事件線索。"""
from datetime import date, datetime, timezone
import hashlib
import json
from pathlib import Path

import requests

from scripts.research.capture_tpex_historical_action_candidates import _parse_roc_date
from scripts.research.capture_twse_action_window_20261120 import positive_price

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / 'output/tasks/p0-ml-research-20261215/tpex_action_window_20261120_v1'
URL = 'https://www.tpex.org.tw/www/zh-tw/bulletin/exDailyQ'
PARAMS = {'startDate': '2026/11/20', 'endDate': '2026/12/14', 'response': 'json'}


def parse(raw):
    doc = json.loads(raw.decode('utf-8-sig'))
    if (str(doc.get('stat', '')).strip().lower() != 'ok' or doc.get('date') != '20261120~20261214'
            or not isinstance(doc.get('tables'), list) or len(doc['tables']) != 1):
        raise ValueError('official report not OK')
    table = doc['tables'][0]
    fields, data = table['fields'], table['data']
    if (len(set(fields)) != len(fields) or not {'代號', '除權息日期'} <= set(fields)
            or int(table['totalCount']) != len(data)):
        raise ValueError('unexpected official fields or count')
    rows = []
    for values in data:
        row = dict(zip(fields, values, strict=True))
        day = date.fromisoformat(_parse_roc_date(row['除權息日期']))
        if not date(2026, 11, 20) <= day <= date(2026, 12, 14):
            raise ValueError('event outside requested range')
        symbol = str(row['代號']).strip()
        if not symbol:
            raise ValueError('missing symbol')
        rows.append({'day': day.isoformat(), 'symbol': symbol,
                     'pre_close': positive_price(row.get('除權息前收盤價')),
                     'reference_price': positive_price(row.get('除權息參考價'))})
    return rows


def main():
    if OUT.exists():
        raise FileExistsError('destination exists')
    started = datetime.now(timezone.utc)
    response = requests.post(URL, data=PARAMS, timeout=45, headers={'User-Agent': 'Mozilla/5.0 BaldrResearch/1.0'})
    response.raise_for_status()
    finished = datetime.now(timezone.utc)
    if response.url != URL:
        raise ValueError('unexpected source redirect')
    raw = response.content
    rows = parse(raw)
    OUT.mkdir(parents=True, exist_ok=False)
    (OUT / 'response.json').write_bytes(raw)
    receipt = {'endpoint': URL, 'params': PARAMS, 'started_at_utc': started.isoformat(),
               'finished_at_utc': finished.isoformat(), 'response_sha256': hashlib.sha256(raw).hexdigest(),
               'response_bytes': len(raw), 'rows': len(rows), 'candidate_only': True,
               'formal_pit': False, 'promotion_eligible': False,
               'limitations': ['retrospective capture cannot be backdated',
                               'TPEx ex-rights only; absence does not prove no other actions',
                               'no execution, historical issuer identity or source completeness proof']}
    (OUT / 'receipt.json').write_text(json.dumps(receipt, ensure_ascii=False, indent=2), encoding='utf8')
    print(json.dumps(receipt, ensure_ascii=False))


if __name__ == '__main__':
    main()
