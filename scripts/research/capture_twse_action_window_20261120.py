"""事後擷取上市除權息結果，僅作多天期事件線索。"""
from datetime import date, datetime, timezone
from decimal import Decimal, InvalidOperation
import hashlib
import json
from pathlib import Path

import requests

from scripts.research.audit_twse_action_label_lineage import event_date

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / 'output/tasks/p0-ml-research-20261215/twse_action_window_20261120_v1'
URL = 'https://www.twse.com.tw/exchangeReport/TWT49U'
PARAMS = {'response': 'json', 'startDate': '20261120', 'endDate': '20261214'}


def parse(raw):
    doc = json.loads(raw.decode('utf-8-sig'))
    if doc.get('stat') != 'OK':
        raise ValueError('official report not OK')
    fields = doc['fields']
    if len(set(fields)) != len(fields) or not {'股票代號', '資料日期', '權/息'} <= set(fields):
        raise ValueError('unexpected official fields')
    selected = []
    for values in doc['data']:
        row = dict(zip(fields, values, strict=True))
        day = date.fromisoformat(event_date(row['資料日期']))
        if date(2026, 11, 20) <= day <= date(2026, 12, 14):
            selected.append({'day': day.isoformat(), 'symbol': row['股票代號'].strip(), 'kind': row['權/息'],
                             'pre_close': positive_price(row.get('除權息前收盤價')),
                             'reference_price': positive_price(row.get('除權息參考價'))})
    return selected


def positive_price(value):
    try:
        number = Decimal(str(value).replace(',', ''))
        return str(number) if number.is_finite() and number > 0 else None
    except InvalidOperation:
        return None


def main():
    if OUT.exists():
        raise FileExistsError('destination exists')
    started = datetime.now(timezone.utc)
    response = requests.get(URL, params=PARAMS, timeout=35, headers={'User-Agent': 'Mozilla/5.0 BaldrResearch/1.0'})
    response.raise_for_status()
    finished = datetime.now(timezone.utc)
    if not response.url.startswith(URL + '?'):
        raise ValueError('unexpected source redirect')
    raw = response.content
    rows = parse(raw)
    OUT.mkdir(parents=True, exist_ok=False)
    (OUT / 'response.json').write_bytes(raw)
    receipt = {'endpoint': URL, 'params': PARAMS, 'started_at_utc': started.isoformat(),
               'finished_at_utc': finished.isoformat(), 'response_sha256': hashlib.sha256(raw).hexdigest(),
               'response_bytes': len(raw), 'rows': len(rows), 'candidate_only': True,
               'formal_pit': False, 'promotion_eligible': False,
               'limitations': ['retrospective source; capture time cannot be backdated',
                               'TWSE ex-rights only; absence does not prove no other actions',
                               'no execution, historical issuer identity or source completeness proof']}
    (OUT / 'receipt.json').write_text(json.dumps(receipt, ensure_ascii=False, indent=2), encoding='utf8')
    print(json.dumps(receipt, ensure_ascii=False))


if __name__ == '__main__':
    main()
