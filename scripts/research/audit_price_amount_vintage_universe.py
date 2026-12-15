"""以固定事後公司群組核對已保存分片，不選股或產生績效。"""
from collections import Counter, defaultdict
from datetime import date, datetime, timedelta
import json
from pathlib import Path
import sqlite3

from scripts.research.audit_price_amount_vintage_sample import DB, read_amounts
from scripts.research.colab_shards import ROOT, select_shard, sessions
from scripts.research.read_prospective_company_listings import read_listings

DENOMINATOR = Path('output/formal_daily_publications/pit_denominator/2026-12-11-run-601681112e024b45/denominator.json')


def compare_status(item: dict, values: list) -> str:
    if item['status'] != 'observed':
        if item['status'] == 'missing_symbol':
            return 'missing_symbol_db_present' if values else 'missing_symbol_db_missing'
        return item['status']
    if not values:
        return 'current_db_missing'
    if len(values) != 1:
        return 'current_db_ambiguous'
    if type(values[0]) is not int:
        return 'current_db_noninteger'
    return 'equal_raw_integer' if values[0] == item['value'] else 'different_raw_integer'


def main() -> None:
    decision = date(2026, 12, 11)
    cohort = read_listings(DENOMINATOR, decision_at=datetime.fromisoformat('2026-12-11T21:20:00+08:00'))
    symbols = tuple(sorted(cohort['companies']))
    root = Path(json.loads((ROOT / 'output/ml_research_storage.json').read_bytes())['active_root'])
    calendar = list(sessions(decision - timedelta(days=120), decision))[-60:]
    counts, by_day, by_market = Counter(), {}, defaultdict(Counter)
    with sqlite3.connect(DB.resolve().as_uri() + '?mode=ro', uri=True) as db:
        db.execute('PRAGMA query_only=ON')
        db.execute('BEGIN')
        for day in calendar:
            try:
                source = select_shard(root / 'daily_source_rows' / day, day)
            except ValueError as exc:
                if str(exc).startswith('no_eligible_run:'):
                    continue
                raise
            observed = read_amounts(source, day, symbols)
            db_by_symbol = defaultdict(list)
            for code, amount in db.execute('SELECT "證券代號", "成交金額" FROM daily_prices WHERE "日期"=?',
                                           (day.replace('-', ''),)):
                db_by_symbol[str(code)].append(amount)
            daily = Counter()
            for symbol, meta in cohort['companies'].items():
                if meta['listing_date'] > day:
                    status = 'listing_after_day'
                else:
                    status = compare_status(observed[symbol], db_by_symbol[symbol])
                daily[status] += 1
                by_market[meta['market']][status] += 1
                counts[status] += 1
            by_day[day] = dict(daily)
    print(json.dumps({'decision': decision.isoformat(), 'denominator_sha256': cohort['denominator_sha256'],
                      'fixed_company_count': len(symbols), 'declared_window_days': len(calendar),
                      'checked_shard_days': len(by_day), 'counts': dict(counts), 'by_day': by_day,
                      'by_market': {key: dict(value) for key, value in by_market.items()},
                      'candidate_only': True, 'formal_pit': False, 'promotion_eligible': False,
                      'limitations': ['12/11 名錄回看較早日期，有存活及事後選樣偏差',
                                      '缺失分片不補零；同值不證官方原件、歷史身分、單位或正式 PIT',
                                      '非當時完整母體，未執行流動性排序或回測']}, ensure_ascii=False))


if __name__ == '__main__':
    main()
