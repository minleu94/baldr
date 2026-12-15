"""驗證兩日兩市場補抓時鐘及固定當期公司候選覆蓋。"""
from collections import Counter
from datetime import date, datetime
import json

from scripts.research.audit_price_amount_vintage_universe import DENOMINATOR
from scripts.research.read_backfilled_official_amounts import read_amounts
from scripts.research.read_prospective_company_listings import read_listings


def main() -> None:
    cutoff = datetime.fromisoformat('2026-12-11T21:20:00+08:00')
    cohort = read_listings(DENOMINATOR, decision_at=cutoff)
    result = {}
    for day in (date(2026, 11, 16), date(2026, 11, 17)):
        result[day.isoformat()] = {}
        for venue in ('twse', 'tpex'):
            symbols = sorted(symbol for symbol, meta in cohort['companies'].items() if meta['market'] == venue)
            early = read_amounts(day=day, venue=venue, symbols=symbols,
                                 known_at=datetime.fromisoformat('2026-11-17T21:20:00+08:00'))
            late = read_amounts(day=day, venue=venue, symbols=symbols, known_at=cutoff)
            result[day.isoformat()][venue] = {'candidates': len(symbols), 'early_rows': len(early['rows']),
                                              'early_pending': dict(Counter(early['pending'].values())),
                                              'late_rows': len(late['rows']),
                                              'late_pending': dict(Counter(late['pending'].values())),
                                              'evidence': late.get('evidence')}
    print(json.dumps({'results': result, 'candidate_only': True, 'formal_pit': False,
                      'promotion_eligible': False,
                      'limitations': ['12/11 當期名錄回看有事後選樣與存活偏差',
                                      '來源實際 11/18 補抓，不供其前決策使用',
                                      '原始首版、個股身分、可交易性與正式 PIT 尚未驗']}, ensure_ascii=False))


if __name__ == '__main__':
    main()
