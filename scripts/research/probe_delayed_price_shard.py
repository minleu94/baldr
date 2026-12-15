"""驗證 11/19 延後完成的行情分片，不建立交易或訓練資料。"""
from collections import Counter
from datetime import date, datetime
import json
from pathlib import Path

from scripts.research.audit_price_amount_vintage_sample import read_amounts
from scripts.research.audit_price_amount_vintage_universe import DENOMINATOR
from scripts.research.colab_shards import ROOT
from scripts.research.read_delayed_price_shard import select_asof
from scripts.research.read_prospective_company_listings import read_listings


def main() -> None:
    cutoff = datetime.fromisoformat('2026-12-11T21:20:00+08:00')
    day = date(2026, 11, 19)
    root = Path(json.loads((ROOT / 'output/ml_research_storage.json').read_bytes())['active_root'])
    folder = root / 'daily_source_rows' / day.isoformat()
    early = select_asof(folder, day=day, known_at=datetime.fromisoformat('2026-11-19T21:20:00+08:00'))
    later = select_asof(folder, day=day, known_at=cutoff)
    if early['status'] != 'no_completed_run_by_cutoff' or later['status'] != 'candidate_available':
        raise ValueError('unexpected availability')
    cohort = read_listings(DENOMINATOR, decision_at=cutoff)
    rows = read_amounts(later['source'], day.isoformat(), tuple(sorted(cohort['companies'])))
    print(json.dumps({'event_day': day.isoformat(), 'early_status': early['status'], 'late_status': later['status'],
                      'actual_completed_at': later['completed_at'], 'receipt_sha256': later['receipt_sha256'],
                      'manifest_sha256': later['manifest_sha256'], 'source_sha256': later['source'][1],
                      'company_candidates': len(rows), 'counts': dict(Counter(item['status'] for item in rows.values())),
                      'candidate_only': True, 'formal_pit': False, 'promotion_eligible': False,
                      'limitations': ['12/11 名錄回溯 11/19 有事後選樣偏差', '完成時間是 11/20，不能供 11/19 決策',
                                      '分片非已驗官方原件、個股身分或 PIT；未訓練']}, ensure_ascii=False))


if __name__ == '__main__':
    main()
