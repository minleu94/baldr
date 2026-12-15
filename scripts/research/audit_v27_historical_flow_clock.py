"""交叉檢查固定 V27 籌碼包與歷史候選觀測時鐘；不訓練、不改資料。"""
from collections import Counter
from datetime import date, datetime
import json
import sqlite3

from scripts.research.audit_historical_chip_clocks import DB, SYMBOLS
from scripts.research.audit_sleeve_replay_inputs import DATA, read_pinned
from scripts.research.audit_v27_warmup_scope import TAIEX, csv_dates
from scripts.research.read_historical_chip_asof import read_asof

CHIP = '4852fe7e17e9e45590e521214d2066cf8ed8c987b3695e28ea5e48d0bebde5d0'
DAYS = ('2022-01-03', '2023-01-03', '2024-01-02', '2025-01-02')
FEATURES = ('foreign_net_turnover_ratio_5', 'foreign_net_turnover_ratio_20',
            'trust_net_turnover_ratio_5', 'trust_net_turnover_ratio_20')


def main() -> None:
    chip = read_pinned(DATA / 'v21_v25_pit_features/chip_factors_top300_2018_2026.json.gz', CHIP)
    calendar = sorted(csv_dates(DATA / 'taiex_daily_2017_202611.csv.gz', TAIEX))
    counts, details = Counter(), []
    with sqlite3.connect(DB.resolve().as_uri() + '?mode=ro', uri=True) as db:
        db.execute('PRAGMA query_only=ON')
        db.execute('BEGIN')
        for day in DAYS:
            pos = calendar.index(day)
            window = calendar[pos - 20:pos]
            if len(window) != 20:
                raise ValueError('insufficient calendar')
            decision = datetime.fromisoformat(day + 'T21:20:00+08:00')
            for symbol in SYMBOLS:
                cell = chip['by_day'].get(day, {}).get(symbol, {})
                present = [name for name in FEATURES if name in cell.get('values', {})]
                if not present:
                    counts['symbol_days_without_selected_features'] += 1
                    continue
                availability = cell.get('available_dates', {})
                if any(name not in availability or availability[name] > day for name in present):
                    raise ValueError('unexpected bundle date')
                observed = read_asof(db, table='institutional_flows', symbol=symbol,
                                     first=date.fromisoformat(window[0]), last=date.fromisoformat(window[-1]),
                                     decision_at=decision)
                counts['symbol_days_with_features'] += 1
                counts['feature_cells'] += len(present)
                counts['symbol_days_with_late_source_rows'] += int(bool(observed['excluded'].get('recorded_after_decision')))
                counts['late_source_rows'] += observed['excluded'].get('recorded_after_decision', 0)
                details.append({'day': day, 'symbol': symbol, 'feature_count': len(present),
                                'recorded_before_cutoff': len(observed['rows']), 'excluded': observed['excluded']})
    print(json.dumps({'counts': counts, 'samples': details, 'bundle_sha256': CHIP,
                      'candidate_only': True, 'formal_pit': False, 'promotion_eligible': False,
                      'limitations': ['四檔四天定向抽查，非全包統計',
                                      '源程式使用交易日加一代理，不核候選庫記錄觀測時鐘',
                                      '時鐘晚於決策不證明市場當時資訊不可得，但不能證明這個回補版本當時相同',
                                      '未驗價格、公司行動或季報 PIT']}, ensure_ascii=False))


if __name__ == '__main__':
    main()
