"""固定個股的日內分片成交金額與現行庫唯讀對照，不授 PIT 資格。"""
from collections import Counter
from datetime import date, timedelta
import gzip
import hashlib
import json
from pathlib import Path
import sqlite3

from scripts.research.colab_shards import ROOT, select_shard, sessions, stamp

SYMBOLS = ('2330', '2317', '6488', '8069')
DB = Path('F:/Min/Python/Project/FA_Data/sqlite/twstock.db')


def read_amounts(source: tuple, day: str, symbols: tuple[str, ...]) -> dict:
    path, expected, count, cutoff = source
    raw = path.read_bytes()
    if hashlib.sha256(raw).hexdigest() != expected:
        raise ValueError('shard hash mismatch')
    selected, seen, wanted = {}, set(), set(symbols)
    for line in gzip.decompress(raw).splitlines():
        row = json.loads(line)
        symbol = row['entity_id']
        if (symbol in seen or row['event_date'] != day or row['family'] != 'daily_prices'
                or row['schema_version'] != 'ml-pit-observation.v1'
                or stamp(row['available_at']) > cutoff or stamp(row['source_available_at']) > cutoff):
            raise ValueError('invalid shard identity or clock')
        seen.add(symbol)
        if symbol not in wanted:
            continue
        matches = [item for item in row['values'] if item['feature_id'] == 'daily_prices.成交金額']
        if row['quality_blocked_mask'] or row['staleness_mask']:
            selected[symbol] = {'status': 'quality_or_staleness_blocked'}
        elif len(matches) != 1:
            selected[symbol] = {'status': 'missing_or_ambiguous_amount'}
        elif (matches[0]['unit'] != 'TWD' or matches[0]['scale'] != 0
              or type(matches[0]['value_int']) is not int or matches[0]['value_int'] <= 0):
            selected[symbol] = {'status': 'invalid_amount'}
        else:
            selected[symbol] = {'status': 'observed', 'value': matches[0]['value_int']}
    if len(seen) != count:
        raise ValueError('shard row count mismatch')
    return {symbol: selected.get(symbol, {'status': 'missing_symbol'}) for symbol in symbols}


def main() -> None:
    root = Path(json.loads((ROOT / 'output/ml_research_storage.json').read_bytes())['active_root'])
    decision = date(2026, 12, 11)
    calendar = list(sessions(decision - timedelta(days=120), decision))[-60:]
    counts, examined = Counter(), []
    with sqlite3.connect(DB.resolve().as_uri() + '?mode=ro', uri=True) as db:
        db.execute('PRAGMA query_only=ON')
        for day in calendar:
            folder = root / 'daily_source_rows' / day
            try:
                source = select_shard(folder, day)
            except ValueError as exc:
                if str(exc).startswith('no_eligible_run:'):
                    continue
                raise
            observed = read_amounts(source, day, SYMBOLS)
            examined.append(day)
            for symbol in SYMBOLS:
                item = observed[symbol]
                if item['status'] != 'observed':
                    counts[item['status']] += 1
                    continue
                row = db.execute('SELECT "成交金額" FROM daily_prices WHERE "日期"=? AND "證券代號"=?',
                                 (day.replace('-', ''), symbol)).fetchone()
                if row is None:
                    counts['current_db_missing'] += 1
                elif type(row[0]) is not int:
                    counts['current_db_noninteger'] += 1
                elif row[0] == item['value']:
                    counts['equal_raw_integer'] += 1
                else:
                    counts['different_raw_integer'] += 1
    print(json.dumps({'decision': decision.isoformat(), 'fixed_symbols': list(SYMBOLS),
                      'declared_window_days': len(calendar), 'checked_shard_days': len(examined),
                      'checked_dates': examined, 'counts': dict(counts), 'candidate_only': True,
                      'formal_pit': False, 'promotion_eligible': False,
                      'limitations': ['僅四檔非隨機樣本及可選分片；缺日不可補零',
                                      '現行庫可能修訂，數值相同不證明官方原件、完整母體或 PIT',
                                      '品質遮罩以整列保守排除，未執行流動性排名']}, ensure_ascii=False))


if __name__ == '__main__':
    main()
