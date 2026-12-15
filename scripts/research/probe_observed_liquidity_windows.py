"""比較當期名錄與日內分片的 5／20／60 日流動性窗口，不訓練模型。"""
from collections import Counter, defaultdict
from datetime import date, datetime, timedelta
import json
from pathlib import Path

from ml_module.research_dynamic_universe import UniverseCandidate, diagnose_universe
from scripts.research.audit_price_amount_vintage_sample import read_amounts
from scripts.research.audit_price_amount_vintage_universe import DENOMINATOR
from scripts.research.colab_shards import ROOT, select_shard, sessions
from scripts.research.read_prospective_company_listings import read_listings


def compare_windows(candidates: list[UniverseCandidate], decision: date,
                    calendar: tuple[date, ...], source_days: set[date], windows=(5, 20, 60)) -> dict:
    result = {}
    for window in windows:
        if len(calendar) < window:
            raise ValueError('insufficient calendar')
        required = calendar[-window:]
        relaxed = diagnose_universe(candidates, decision, trading_calendar=calendar,
                                    window=window, require_verified_tradability=False)
        strict = diagnose_universe(candidates, decision, trading_calendar=calendar,
                                   window=window, require_verified_tradability=True)
        exclusions = Counter(relaxed['excluded'].values())
        result[str(window)] = {'first': required[0].isoformat(), 'last': required[-1].isoformat(),
                               'available_shard_days': sum(day in source_days for day in required),
                               'missing_shard_days': [day.isoformat() for day in required if day not in source_days],
                               'eligible_before_limit': len(relaxed['selected']) + exclusions['outside_liquidity_limit'],
                               'selected_count': len(relaxed['selected']), 'excluded': dict(exclusions),
                               'strict_tradability_selected': len(strict['selected'])}
    return result


def main() -> None:
    decision = date(2026, 12, 11)
    cutoff = datetime.fromisoformat('2026-12-11T21:20:00+08:00')
    source = read_listings(DENOMINATOR, decision_at=cutoff)
    symbols = tuple(sorted(source['companies']))
    root = Path(json.loads((ROOT / 'output/ml_research_storage.json').read_bytes())['active_root'])
    calendar = tuple(date.fromisoformat(day) for day in sessions(decision - timedelta(days=120), decision))[-60:]
    grouped, found = defaultdict(list), set()
    for day in calendar:
        try:
            shard = select_shard(root / 'daily_source_rows' / day.isoformat(), day.isoformat())
        except ValueError as exc:
            if str(exc).startswith('no_eligible_run:'):
                continue
            raise
        observations = read_amounts(shard, day.isoformat(), symbols)
        found.add(day)
        for symbol, item in observations.items():
            if item['status'] == 'observed':
                grouped[symbol].append((day, item['value']))
    candidates = [UniverseCandidate(symbol, date.fromisoformat(item['listing_date']), None,
                                    source['denominator_sha256'], tuple(grouped[symbol]))
                  for symbol, item in source['companies'].items()]
    print(json.dumps({'decision_at': cutoff.isoformat(), 'denominator_sha256': source['denominator_sha256'],
                      'company_candidates': len(candidates), 'windows': compare_windows(candidates, decision, calendar, found),
                      'candidate_only': True, 'formal_pit': False, 'promotion_eligible': False,
                      'limitations': ['5 日流動性窗口僅為敏感度，非已核准選股或 H5 預測模型',
                                      '同日名錄不證普通股、歷史代號連續或可交易；分片不等於官方原件',
                                      '已下市母體、日曆與來源 PIT 未驗；不得作正式訓練或績效']}, ensure_ascii=False))


if __name__ == '__main__':
    main()
