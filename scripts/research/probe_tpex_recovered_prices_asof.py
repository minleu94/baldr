"""核對固定缺價鍵在擷取前後的研究可讀性，不執行回測。"""
from datetime import datetime
import hashlib
import json

from ml_module.research_price_overlay import merge_day_prices
from scripts.research.audit_tpex_missing_day_captures import BATCH, INPUT, INPUT_SHA256, RETRY, SINGLE
from scripts.research.read_tpex_price_capture_asof import read_prices

PINS = {SINGLE: '95356b3dad8d15341a7a47bb9035b00688e96e9c59b1546afacb969c0df9d3c4',
        BATCH: 'c8a0f741b945e9dec1fd4c7f23db7145bb8f0a6504d68ce754cae527ed5cad05',
        RETRY: '8db1f9e6495aafaec2f695803246f7b67e268a1224fc01de013aae6345282224'}
DAYS = {'2022-05-04': SINGLE, '2022-06-08': RETRY, **{day: BATCH for day in
        ('2023-08-10', '2024-01-24', '2024-07-05', '2024-08-14', '2024-10-11', '2025-05-16', '2025-07-28')}}


def main():
    raw = INPUT.read_bytes()
    if hashlib.sha256(raw).hexdigest() != INPUT_SHA256:
        raise ValueError('missing-key audit mismatch')
    keys = json.loads(raw)['keys']
    early = datetime.fromisoformat('2026-12-14T21:20:00+08:00')
    late = datetime.fromisoformat('2026-12-16T09:00:00+08:00')
    result = {}
    for day, folder in DAYS.items():
        symbols = sorted({item['symbol'] for item in keys if item['day'] == day})
        args = dict(receipt_sha256=PINS[folder], day=day, symbols=symbols)
        before = read_prices(folder, **args, known_at=early)
        after = read_prices(folder, **args, known_at=late)
        audit_rows = [item for item in keys if item['day'] == day]
        if any(item['current_db'] not in ('absent', 'invalid') for item in audit_rows):
            raise ValueError('original missing-key state changed')
        overlay = merge_day_prices({symbol: None for symbol in symbols}, after, day=day, known_at=late)
        result[day] = {'target': len(symbols), 'earlier_readable': len(before['rows']),
                       'later_readable': len(after['rows']), 'pending': after['pending'],
                       'overlay_recovered': sum(item['status'] == 'recovered_only' for item in overlay['rows'].values()),
                       'overlay_missing': sum(item['status'] == 'missing' for item in overlay['rows'].values())}
    print(json.dumps({'days': result, 'candidate_only': True, 'formal_pit': False, 'promotion_eligible': False,
                      'limitations': ['事後擷取不代表歷史版本、單位或可成交', '不執行回測或正式寫入']},
                     ensure_ascii=False, sort_keys=True))


if __name__ == '__main__':
    main()
