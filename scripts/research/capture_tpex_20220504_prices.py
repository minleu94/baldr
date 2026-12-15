"""擷取 TPEx 單日歷史行情，唯讀比對缺價鍵；不修改正式資料。"""
from datetime import date, datetime, timezone
from decimal import Decimal, InvalidOperation
import hashlib
import json
from pathlib import Path
from urllib.request import Request, urlopen

from scripts.research.audit_warmup_corporate_pause_leads import INPUT, INPUT_SHA256
from scripts.research.capture_official_credit_gap import ROOT

URL = 'https://www.tpex.org.tw/web/stock/aftertrading/otc_quotes_no1430/stk_wn1430_result.php?l=zh-tw&d=111%2F05%2F04&se=AL&s=0%2Casc%2C0&o=json'
OUT = ROOT / 'output/tasks/p0-ml-research-20261215/official_tpex_prices_20220504_v2'


def analyze(doc, symbols, *, day='2022-05-04'):
    day_value = date.fromisoformat(day)
    if str(doc.get('stat', '')).lower() != 'ok' or doc.get('date') != day_value.strftime('%Y%m%d'):
        raise ValueError('unexpected source date or status')
    tables = [t for t in doc.get('tables', []) if isinstance(t, dict)
              and all(name in [str(field).strip() for field in t.get('fields', [])]
                      for name in ('代號', '開盤', '收盤')) and t.get('data')]
    if len(tables) != 1:
        raise ValueError('unexpected quote table')
    table = tables[0]
    fields = [str(field).strip() for field in table['fields']]
    roc = f'{day_value.year - 1911:03d}/{day_value.month:02d}/{day_value.day:02d}'
    if table.get('date') != roc or len(fields) != len(set(fields)):
        raise ValueError('invalid table date or duplicate fields')
    indices = [fields.index(name) for name in ('代號', '開盤', '收盤')]
    found = {}
    for row in table['data']:
        symbol = str(row[indices[0]]).strip()
        if symbol not in symbols:
            continue
        if symbol in found:
            raise ValueError('duplicate symbol')
        try:
            prices = [Decimal(str(row[i]).replace(',', '')) for i in indices[1:]]
            valid = all(p.is_finite() and p > 0 for p in prices)
        except (InvalidOperation, ValueError):
            valid = False
        found[symbol] = 'valid_open_close' if valid else 'invalid_open_close'
    return {'requested_symbols': len(symbols), 'found': len(found),
            'valid_open_close': sum(value == 'valid_open_close' for value in found.values()),
            'missing': sorted(set(symbols) - set(found)), 'states': found,
            'source_date_field': doc.get('date'), 'title': table.get('title')}


def main():
    audit_raw = INPUT.read_bytes()
    if hashlib.sha256(audit_raw).hexdigest() != INPUT_SHA256:
        raise ValueError('missing-key source hash mismatch')
    keys = json.loads(audit_raw)['keys']
    symbols = sorted({row['symbol'] for row in keys if row['day'] == '2022-05-04'})
    if not symbols:
        raise ValueError('no targeted missing keys')
    OUT.mkdir(parents=True, exist_ok=False)
    req = Request(URL, headers={'User-Agent': 'Mozilla/5.0', 'Accept': 'application/json'})
    with urlopen(req, timeout=30) as response:
        raw = response.read(5000001)
        observed_at = datetime.now(timezone.utc).isoformat()
        if response.status != 200 or len(raw) > 5000000:
            raise ValueError('invalid HTTP response')
    digest = hashlib.sha256(raw).hexdigest()
    (OUT / 'response.json').write_bytes(raw)
    doc = json.loads(raw.decode('utf-8-sig'))
    summary = analyze(doc, symbols)
    result = {'requested_date': '2022-05-04', 'url': URL, 'observed_at_utc': observed_at,
              'sha256': digest, 'bytes': len(raw), 'summary': summary,
              'candidate_only': True, 'formal_pit': False, 'promotion_eligible': False,
              'limitations': ['事後擷取不證明歷史版本或可成交', '必須核實回應日期及欄位單位',
                              '僅比對固定缺價鍵，不能推斷其他資料']}
    (OUT / 'capture_receipt.json').write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding='utf8')
    print(json.dumps(result, ensure_ascii=False))


if __name__ == '__main__':
    main()
