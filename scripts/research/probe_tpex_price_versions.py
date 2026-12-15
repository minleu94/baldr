"""唯讀對照 2024-01-24 固定缺價鍵的兩個實際封存版本。"""
from datetime import datetime
import hashlib
import json

from ml_module.research_price_versions import reconcile_versions
from scripts.research.audit_warmup_corporate_pause_leads import INPUT, INPUT_SHA256
from scripts.research.probe_tpex_recovered_prices_asof import BATCH, PINS
from scripts.research.read_archived_tpex_20240124_asof import ARCHIVE, ARCHIVE_SHA, read_archived
from scripts.research.read_tpex_price_capture_asof import read_prices


def main():
    raw = INPUT.read_bytes()
    if hashlib.sha256(raw).hexdigest() != INPUT_SHA256:
        raise ValueError('source audit hash mismatch')
    symbols = sorted(item['symbol'] for item in json.loads(raw)['keys'] if item['day'] == '2024-01-24')
    if len(symbols) != 15:
        raise ValueError('unexpected target count')
    results = {}
    for text in ('2024-01-25T09:00:00+08:00', '2026-12-14T21:20:00+08:00', '2026-12-16T09:00:00+08:00'):
        at = datetime.fromisoformat(text)
        early = read_archived(ARCHIVE, archive_sha256=ARCHIVE_SHA, symbols=symbols, known_at=at)
        later = read_prices(BATCH, receipt_sha256=PINS[BATCH], day='2024-01-24', symbols=symbols, known_at=at)
        joined = reconcile_versions({'archive': early, 'recapture': later}, day='2024-01-24',
                                    symbols=symbols, known_at=at)
        results[text] = {'readable': len(joined['rows']), 'pending': len(joined['pending']),
                         'conflicts': len(joined['conflicts']),
                         'matching_both': sum(len(row['matching_sources']) == 2 for row in joined['rows'].values())}
    print(json.dumps({'results': results, 'candidate_only': True, 'formal_pit': False,
                      'promotion_eligible': False, 'limitation': '兩份事後原件一致不證明 2024 首版或可成交'},
                     ensure_ascii=False))


if __name__ == '__main__':
    main()
