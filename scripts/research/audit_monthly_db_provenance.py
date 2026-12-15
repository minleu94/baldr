"""唯讀比對早期月營收快照與現況資料庫，不授 PIT。"""
from collections import Counter
from decimal import Decimal, InvalidOperation
import csv
import hashlib
import io
import json
from pathlib import Path
import sqlite3

from scripts.research.audit_monthly_snapshot_pair import FILES

DB = Path('F:/Min/Python/Project/FA_Data/sqlite/twstock.db')
DIGESTS = ('046b37bd80c21d0ca235dcffc6289079e6f6c9e6a329796b6536de5e0055d93e',
           '7c713c3b66f6878dd62a9e9770533cff9c3364d8b656a93ee9bea0e98509fefd')


def main() -> None:
    raw = FILES[0].read_bytes()
    snapshot = {(row['market'], row['stock_code']): row for row in
                csv.DictReader(io.StringIO(raw.decode('utf-8-sig'), newline='')) if row['period'] == '2026-08'}
    with sqlite3.connect(DB.resolve().as_uri() + '?mode=ro', uri=True) as db:
        db.execute('PRAGMA query_only=ON')
        records = list(db.execute('''SELECT market, stock_code, value, unit, observed_at, source_version,
                                     source_available_at, basis_verified, aggregate_feature_eligible
                                     FROM fundamental_current_observations
                                     WHERE kind=? AND period=? AND item_code=?
                                     AND (source_version LIKE ? OR source_version LIKE ?)''',
                                  ('monthly_revenue', '2026-08', 'revenue', '%' + DIGESTS[0] + '%',
                                   '%' + DIGESTS[1] + '%')))
    counts, clocks = Counter(), Counter()
    seen = set()
    for market, symbol, value, unit, observed, version, available, basis, aggregate in records:
        key = (market, symbol)
        if key in seen:
            raise ValueError('duplicate database key')
        seen.add(key)
        row = snapshot.get(key)
        if row is None:
            counts['missing_snapshot_key'] += 1
            continue
        try:
            matched = (unit == 'TWD' and Decimal(value) == Decimal(row['current_month_revenue']) * 1000
                       and version == row['source_version'])
        except InvalidOperation:
            matched = False
        counts['matched' if matched else 'different_or_invalid'] += 1
        counts['source_available_at_present'] += int(available is not None)
        counts['basis_verified'] += int(basis == 1)
        counts['aggregate_eligible'] += int(aggregate == 1)
        clocks[observed] += 1
    print(json.dumps({'snapshot_sha256': hashlib.sha256(raw).hexdigest(), 'snapshot_keys': len(snapshot),
                      'database_rows': len(records), 'snapshot_keys_not_in_database': len(snapshot.keys() - seen),
                      'counts': dict(counts), 'database_observed_at': dict(clocks),
                      'candidate_only': True, 'formal_pit': False, 'promotion_eligible': False,
                      'limitations': ['資料庫觀測時鐘不證官方公布時間或不可變事前收據',
                                      '僅比對相同來源版本之月營收，非歷史母體與完整修訂',
                                      '資料庫僅讀取，未修改或授訓練資格']}, ensure_ascii=False))


if __name__ == '__main__':
    main()
