"""固定四檔股票的接合前後法人代理窗口，不寫資料庫。"""
from collections import Counter
from datetime import date, datetime, timedelta
import json
from pathlib import Path
import sqlite3

from scripts.research.chip_join_view import PROXY_FLOW_VERSIONS, joined_rows, v27_proxy_row
from scripts.research.colab_shards import sessions
from scripts.research.probe_joint_credit_flow import price_decimal
from scripts.research.v27_observed import partial_factors

OLD = Path(r'D:\Min\Python\Project\FA_Data_candidate\free_data_completion_20261121\phase3c_history_2014_2026.db')
NEW = Path(r'F:\Min\Python\Project\FA_Data\sqlite\twstock.db')
SYMBOLS = ('2330', '2317', '6488', '8069')


def main():
    decision = date(2026, 9, 10)
    calendar = [date.fromisoformat(s) for s in sessions(decision - timedelta(days=90), decision)
                if s not in ('2026-07-10', '2026-10-23')]
    window = calendar[-21:-1]
    cutoff = datetime.fromisoformat('2026-09-10T21:20:00+08:00')
    counts = Counter()
    per_symbol = {symbol: Counter() for symbol in SYMBOLS}
    flows, prices = {}, {}
    with sqlite3.connect(OLD.as_uri() + '?mode=ro', uri=True) as old, sqlite3.connect(NEW.as_uri() + '?mode=ro', uri=True) as recent:
        for db in (old, recent):
            db.execute('PRAGMA query_only=ON')
        placeholders = ','.join('?' for _ in SYMBOLS)
        query = f'SELECT "日期", "證券代號", "收盤價", "成交金額" FROM daily_prices WHERE "證券代號" IN ({placeholders}) AND "日期" BETWEEN ? AND ?'
        for day, symbol, close, amount in recent.execute(query, (*SYMBOLS, window[0].strftime('%Y%m%d'), window[-1].strftime('%Y%m%d'))):
            parsed_close, parsed_amount = price_decimal(close), price_decimal(amount)
            if parsed_close is not None and parsed_amount is not None:
                prices[(str(day), symbol)] = {'close': parsed_close, 'amount': parsed_amount}
        for row in joined_rows(old, recent, table='institutional_flows', first=window[0].isoformat(), last=window[-1].isoformat()):
            if row['symbol'] not in SYMBOLS or date.fromisoformat(row['date']) not in window:
                continue
            proxy = v27_proxy_row(row, sessions=calendar, decision_at=cutoff)
            if proxy:
                flows[(row['date'], row['symbol'])] = (proxy, 'recent' in row['sources'])
                per_symbol[row['symbol']]['joined'] += 1
                if 'recent' in row['sources']:
                    per_symbol[row['symbol']]['recent_only_baseline'] += 1
            else:
                per_symbol[row['symbol']]['unqualified'] += 1
    for symbol, data in per_symbol.items():
        counts['joined_20_complete'] += data['joined'] == 20
        counts['recent_20_complete'] += data['recent_only_baseline'] == 20
        data['missing_or_excluded'] = 20 - data['joined']
        results = {}
        for mode in ('recent_only_baseline', 'joined'):
            series = []
            for day in window:
                item = flows.get((day.isoformat(), symbol))
                row = item[0] if item and (mode == 'joined' or item[1]) else None
                series.append((row, prices.get((day.strftime('%Y%m%d'), symbol)), cutoff))
            values, reasons = partial_factors(series, decision.isoformat(), allowed_versions=PROXY_FLOW_VERSIONS)
            results[mode] = {'feature_count': len(values), 'features': sorted(values), 'reasons': reasons}
        data['v27_features'] = results
    print(json.dumps({'decision_at': cutoff.isoformat(), 'window': [d.isoformat() for d in window],
                      'symbols': {key: dict(value) for key, value in per_symbol.items()}, 'counts': dict(counts),
                      'tier': 'C_proxy_only', 'formal_pit': False,
                      'limitation': '價格取自現行資料庫且未驗歷史版本，法人來源單位及身分未驗，非可訓練樣本'}))


if __name__ == '__main__':
    main()
