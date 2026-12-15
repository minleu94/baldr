"""對 9/21 固定當期公司名錄檢查 gate 綁定行情覆蓋，不排序或訓練。"""
from collections import Counter
from datetime import date, datetime
import hashlib
import json
from pathlib import Path
import sqlite3

from scripts.research.audit_price_gate_receipts import DATA, GATES
from scripts.research.read_price_gate_asof import read_amounts
from scripts.research.read_prospective_company_listings import read_listings

DENOMINATOR = Path('output/formal_daily_publications/pit_denominator/2026-09-21-run-71d50957210c402f/denominator.json')
DB = DATA / 'sqlite/twstock.db'


def main() -> None:
    cutoff = datetime.fromisoformat('2026-09-21T21:20:00+08:00')
    cohort = read_listings(DENOMINATOR, decision_at=cutoff)
    receipt = GATES / 'dependency_gate_20260921T130003281060Z_attempt1.json'
    digest = hashlib.sha256(receipt.read_bytes()).hexdigest()
    by_market = {}
    with sqlite3.connect(DB.resolve().as_uri() + '?mode=ro', uri=True) as db:
        db.execute('PRAGMA query_only=ON')
        current = {}
        for code, amount in db.execute('SELECT "證券代號", "成交金額" FROM daily_prices WHERE "日期"=?', ('20260921',)):
            code = str(code)
            if code in current:
                raise ValueError('duplicate current database symbol')
            current[code] = amount
        for venue in ('twse', 'tpex'):
            symbols = sorted(code for code, item in cohort['companies'].items() if item['market'] == venue)
            rows = read_amounts(receipt, receipt_sha256=digest, data_root=DATA, day=date(2026, 9, 21),
                                venue=venue, symbols=symbols, known_at=cutoff)
            counts = Counter(rows['pending'].values())
            for symbol, row in rows['rows'].items():
                if symbol not in current:
                    counts['current_db_missing'] += 1
                elif type(current[symbol]) is not int:
                    counts['current_db_noninteger'] += 1
                elif current[symbol] == row['amount_raw_twd']:
                    counts['equal_raw_integer'] += 1
                else:
                    counts['different_raw_integer'] += 1
            by_market[venue] = {'candidate_count': len(symbols), 'counts': dict(counts),
                                'gate_status': rows.get('evidence', {}).get('gate_status')}
    print(json.dumps({'decision_at': cutoff.isoformat(), 'denominator_sha256': cohort['denominator_sha256'],
                      'receipt_sha256': digest, 'by_market': by_market,
                      'candidate_only': True, 'formal_pit': False, 'promotion_eligible': False,
                      'limitations': ['單日公司名錄不等於可交易普通股或完整歷史母體',
                                      '原 gate 為 ready_with_warnings，原件與來源時鐘尚待獨立驗證',
                                      '現行庫一致不證 PIT，缺列不填零、未排序或訓練']}, ensure_ascii=False))


if __name__ == '__main__':
    main()
