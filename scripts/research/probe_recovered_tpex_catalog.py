"""以原固定缺價鍵核對目錄在不同截止時點的結果。"""
from datetime import datetime
import hashlib
import json

from scripts.research.audit_warmup_corporate_pause_leads import INPUT, INPUT_SHA256
from scripts.research.probe_tpex_recovered_prices_asof import DAYS
from scripts.research.recovered_tpex_price_catalog import read_recovered


def main():
    raw = INPUT.read_bytes()
    if hashlib.sha256(raw).hexdigest() != INPUT_SHA256:
        raise ValueError('source audit hash mismatch')
    keys = json.loads(raw)['keys']
    counts = {}
    for stamp in ('2024-01-25T09:00:00+08:00', '2026-12-14T21:20:00+08:00', '2026-12-16T09:00:00+08:00'):
        at = datetime.fromisoformat(stamp)
        readable = pending = conflicts = 0
        for day in DAYS:
            symbols = sorted({item['symbol'] for item in keys if item['day'] == day})
            result = read_recovered(day=day, symbols=symbols, known_at=at)
            readable += len(result['rows'])
            pending += len(result['pending'])
            conflicts += len(result['conflicts'])
        counts[stamp] = {'readable': readable, 'pending': pending, 'conflicts': conflicts}
    print(json.dumps({'counts': counts, 'candidate_only': True, 'formal_pit': False, 'promotion_eligible': False,
                      'limitations': ['截止點只約束本次取得時鐘，不證明歷史首版、單位或可成交',
                                      '目錄僅限九日固定來源，不是完整行情']}, ensure_ascii=False))


if __name__ == '__main__':
    main()
