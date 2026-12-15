"""比較使用實際完成時鐘後的 20 日資料覆蓋；僅隔離敏感度。"""
from collections import Counter, defaultdict
from datetime import date, datetime, timedelta
import hashlib
import json
from pathlib import Path

from ml_module.research_dynamic_universe import UniverseCandidate
from scripts.research.audit_price_amount_vintage_sample import read_amounts
from scripts.research.audit_price_amount_vintage_universe import DENOMINATOR
from scripts.research.audit_price_gate_receipts import DATA, GATES
from scripts.research.colab_shards import ROOT, sessions
from scripts.research.probe_observed_liquidity_windows import compare_windows
from scripts.research.read_delayed_price_shard import select_asof
from scripts.research.read_backfilled_official_amounts import read_amounts as read_backfilled_amounts
from scripts.research.read_price_gate_asof import read_amounts as read_gate_amounts
from scripts.research.read_prospective_company_listings import read_listings


def main() -> None:
    cutoff = datetime.fromisoformat('2026-12-11T21:20:00+08:00')
    decision = cutoff.date()
    cohort = read_listings(DENOMINATOR, decision_at=cutoff)
    symbols = tuple(sorted(cohort['companies']))
    root = Path(json.loads((ROOT / 'output/ml_research_storage.json').read_bytes())['active_root'])
    calendar = tuple(date.fromisoformat(day) for day in sessions(decision - timedelta(days=60), decision))[-20:]
    grouped, found, provenance = defaultdict(list), set(), {}
    for day in calendar:
        selected = select_asof(root / 'daily_source_rows' / day.isoformat(), day=day, known_at=cutoff)
        if selected['status'] == 'candidate_available':
            rows = read_amounts(selected['source'], day.isoformat(), symbols)
            found.add(day)
            provenance[day.isoformat()] = 'delayed_completed_shard' if datetime.fromisoformat(selected['completed_at']).date() > day else 'same_day_shard'
            for symbol, value in rows.items():
                if value['status'] == 'observed':
                    grouped[symbol].append((day, value['value']))
        elif day in (date(2026, 11, 16), date(2026, 11, 17)):
            venue_results = []
            for venue in ('twse', 'tpex'):
                selected_symbols = sorted(symbol for symbol, meta in cohort['companies'].items() if meta['market'] == venue)
                venue_results.append(read_backfilled_amounts(day=day, venue=venue, symbols=selected_symbols, known_at=cutoff))
            if all('evidence' in result for result in venue_results):
                found.add(day)
                provenance[day.isoformat()] = 'later_official_backfill_candidate'
                for result in venue_results:
                    for symbol, value in result['rows'].items():
                        grouped[symbol].append((day, value['amount_raw_twd']))
        elif day == date(2026, 11, 18):
            receipt = GATES / 'dependency_gate_20261118T140002315613Z_attempt1.json'
            digest = hashlib.sha256(receipt.read_bytes()).hexdigest()
            venue_results = []
            for venue in ('twse', 'tpex'):
                selected_symbols = sorted(symbol for symbol, meta in cohort['companies'].items() if meta['market'] == venue)
                venue_results.append(read_gate_amounts(receipt, receipt_sha256=digest, data_root=DATA, day=day,
                                                       venue=venue, symbols=selected_symbols, known_at=cutoff))
            if all('evidence' in result for result in venue_results):
                found.add(day)
                provenance[day.isoformat()] = 'later_ready_gate_raw_candidate'
                for result in venue_results:
                    for symbol, value in result['rows'].items():
                        grouped[symbol].append((day, value['amount_raw_twd']))
    candidates = [UniverseCandidate(symbol, date.fromisoformat(item['listing_date']), None,
                                    cohort['denominator_sha256'], tuple(grouped[symbol]))
                  for symbol, item in cohort['companies'].items()]
    windows = compare_windows(candidates, decision, calendar, found, windows=(5, 20))
    for window in windows.values():
        window['available_source_days'] = window.pop('available_shard_days')
        window['missing_source_days'] = window.pop('missing_shard_days')
    print(json.dumps({'decision_at': cutoff.isoformat(), 'company_candidates': len(symbols),
                      'source_day_kinds': dict(Counter(provenance.values())), 'source_by_day': provenance,
                      'windows': windows, 'candidate_only': True, 'formal_pit': False, 'promotion_eligible': False,
                      'limitations': ['11/16–17 原件於 11/18 補抓；11/18 gate 為 ready_with_warnings 且 22:00 才觀察；11/19 於次日完成',
                                      '較晚取得只可供取得後決策；來源及身份未證正式 PIT',
                                      '數值覆蓋不等於可交易、合格模型資料或績效']}, ensure_ascii=False))


if __name__ == '__main__':
    main()
