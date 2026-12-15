"""當期公司名錄加現行行情的流動性敏感度，不聲稱歷史價格 PIT。"""
from collections import Counter, defaultdict
from datetime import date, datetime, timedelta
import json
from pathlib import Path
import sqlite3
import sys

from ml_module.research_dynamic_universe import UniverseCandidate, diagnose_universe
from scripts.research.colab_shards import sessions
from scripts.research.read_prospective_company_listings import read_listings
from scripts.research.read_prospective_universe import TAIPEI


def probe(denominator: Path, db_path: Path, decision_at: datetime) -> dict:
    source = read_listings(denominator, decision_at=decision_at)
    day = decision_at.astimezone(TAIPEI).date()
    calendar = tuple(date.fromisoformat(d) for d in sessions(day - timedelta(days=120), day))
    if len(calendar) < 60 or calendar[-1] != day:
        raise ValueError('insufficient candidate calendar')
    required = set(calendar[-60:])
    grouped = defaultdict(list)
    with sqlite3.connect(db_path.resolve().as_uri() + '?mode=ro', uri=True) as db:
        db.execute('PRAGMA query_only=ON')
        rows = db.execute('SELECT "日期", "證券代號", "成交金額" FROM daily_prices WHERE "日期" BETWEEN ? AND ?',
                          (calendar[-60].strftime('%Y%m%d'), day.strftime('%Y%m%d')))
        for raw_day, raw_code, amount in rows:
            code = str(raw_code)
            text = str(raw_day)
            if code not in source['companies'] or len(text) != 8:
                continue
            observed = date(int(text[:4]), int(text[4:6]), int(text[6:]))
            if observed in required:
                grouped[code].append((observed, amount))
    candidates = [UniverseCandidate(symbol, date.fromisoformat(item['listing_date']), None,
                                    source['denominator_sha256'], tuple(grouped[symbol]))
                  for symbol, item in source['companies'].items()]
    result = diagnose_universe(candidates, day, trading_calendar=calendar, require_verified_tradability=False)
    return {'decision_at': decision_at.isoformat(), 'calendar_first': calendar[-60].isoformat(),
            'calendar_last': day.isoformat(), 'window_days': 60,
            'denominator_sha256': source['denominator_sha256'], 'company_candidates': len(candidates),
            'company_excluded': dict(Counter(source['excluded'].values())),
            'ranked_count': len(result['selected']), 'ranking_excluded': dict(Counter(result['excluded'].values())),
            'candidate_only': True, 'formal_pit': False, 'promotion_eligible': False,
            'limitations': ['來源只證當期公司名錄，不證普通股、代號歷史連續或可交易',
                            '行情為事後現行資料，修訂與可得時鐘未驗；名單不是當時可訓練母體',
                            '未納入當日已終止上市櫃者，日曆完整性未驗']}


if __name__ == '__main__':
    print(json.dumps(probe(Path(sys.argv[1]), Path(sys.argv[2]), datetime.fromisoformat(sys.argv[3])), ensure_ascii=False))
