"""以實際時鐘比較同日分片與官方原件補足 60 日窗口，不訓練。"""
from collections import Counter, defaultdict
from datetime import date, datetime, timedelta
import json
from pathlib import Path

from ml_module.research_dynamic_universe import UniverseCandidate, diagnose_universe
from scripts.research.audit_price_amount_vintage_sample import read_amounts as read_shard
from scripts.research.audit_price_amount_vintage_universe import DENOMINATOR
from scripts.research.colab_shards import ROOT, select_shard, sessions
from scripts.research.probe_observed_liquidity_windows import compare_windows
from scripts.research.read_official_price_custody import read_amounts as read_official
from scripts.research.read_prospective_company_listings import read_listings


def main() -> None:
    import argparse
    parser = argparse.ArgumentParser()
    parser.add_argument('--decision', default='2026-12-11')
    parser.add_argument('--denominator', type=Path, default=DENOMINATOR)
    parser.add_argument('--max-window', type=int, choices=(20, 60), default=60)
    parser.add_argument('--blocked-gate-sensitivity', action='store_true')
    parser.add_argument('--revenue-overlap-sensitivity', action='store_true')
    args = parser.parse_args()
    decision = date.fromisoformat(args.decision)
    cutoff = datetime.fromisoformat(args.decision + 'T21:20:00+08:00')
    cohort = read_listings(args.denominator, decision_at=cutoff)
    symbols = tuple(sorted(cohort['companies']))
    by_venue = {venue: [s for s in symbols if cohort['companies'][s]['market'] == venue] for venue in ('twse', 'tpex')}
    root = Path(json.loads((ROOT / 'output/ml_research_storage.json').read_bytes())['active_root'])
    calendar = tuple(date.fromisoformat(day) for day in sessions(decision - timedelta(days=120), decision))[-args.max_window:]
    if len(calendar) != args.max_window or calendar[-1] != decision:
        raise ValueError('insufficient declared calendar')
    grouped, found, source_days = defaultdict(list), set(), {}
    failures = Counter()
    for day in calendar:
        try:
            shard = select_shard(root / 'daily_source_rows' / day.isoformat(), day.isoformat())
        except ValueError as exc:
            if not str(exc).startswith('no_eligible_run:'):
                raise
            shard = None
        if shard is not None:
            values = read_shard(shard, day.isoformat(), symbols)
            found.add(day)
            source_days[day.isoformat()] = {'kind': 'same_day_shard', 'source_sha256': shard[1]}
            for symbol, row in values.items():
                if row['status'] == 'observed':
                    grouped[symbol].append((day, row['value']))
            continue
        day_evidence = {}
        for venue in ('twse', 'tpex'):
            try:
                data = read_official(day=day, venue=venue, symbols=by_venue[venue], known_at=cutoff)
            except (ValueError, OSError) as exc:
                day_evidence[venue] = {'status': 'source_unverified', 'reason': str(exc)[:120]}
                failures[venue + ':source_unverified'] += 1
                continue
            if 'evidence' not in data:
                day_evidence[venue] = {'status': 'missing_custody'}
                failures[venue + ':missing_custody'] += 1
                continue
            day_evidence[venue] = {'status': 'candidate_verified_raw', **data['evidence'],
                                   'rows': len(data['rows']), 'pending': len(data['pending'])}
            for symbol, value in data['rows'].items():
                grouped[symbol].append((day, value))
        if all(day_evidence[venue]['status'] == 'candidate_verified_raw' for venue in ('twse', 'tpex')):
            found.add(day)
        source_days[day.isoformat()] = {'kind': 'official_raw_candidate', 'venues': day_evidence}
    candidates = [UniverseCandidate(symbol, date.fromisoformat(item['listing_date']), None,
                                    cohort['denominator_sha256'], tuple(grouped[symbol]))
                  for symbol, item in cohort['companies'].items()]
    windows = compare_windows(candidates, decision, calendar, found,
                              windows=(5, 20) if args.max_window == 20 else (5, 20, 60))
    sensitivity = None
    revenue_overlap = None
    if args.blocked_gate_sensitivity:
        expected_denominator = Path('output/formal_daily_publications/pit_denominator/2026-10-08-run-5848be7ca1ce4f2b/denominator.json')
        if (decision != date(2026, 10, 8) or args.max_window != 20
                or args.denominator.resolve() != expected_denominator.resolve()):
            raise ValueError('blocked sensitivity limited to declared 2026-10-08 scope')
        from scripts.research.audit_blocked_gate_amounts import audit
        blocked = audit(include_values=True)
        blocked_days = {date.fromisoformat(day) for day in blocked['results']}
        if blocked_days != set(calendar) - found:
            raise ValueError('blocked days do not match missing window')
        hypothetical = {symbol: list(grouped[symbol]) for symbol in symbols}
        for day, details in blocked['results'].items():
            for symbol, amount in details['unverified_amounts'].items():
                hypothetical[symbol].append((date.fromisoformat(day), amount))
        hypothetical_candidates = [UniverseCandidate(symbol, date.fromisoformat(item['listing_date']), None,
                                    cohort['denominator_sha256'], tuple(hypothetical[symbol]))
                                   for symbol, item in cohort['companies'].items()]
        sensitivity = compare_windows(hypothetical_candidates, decision, calendar, found | blocked_days, windows=(20,))['20']
        sensitivity['hypothetical_source_days'] = sensitivity.pop('available_shard_days')
        sensitivity['remaining_missing_source_days'] = sensitivity.pop('missing_shard_days')
        sensitivity['assumed_blocked_days'] = sorted(day.isoformat() for day in blocked_days)
        sensitivity['source_days_are_hypothetical'] = True
        if args.revenue_overlap_sensitivity:
            from scripts.research.audit_monthly_snapshot_pair import FILES, RAW_DIRS, audit, read
            from scripts.research.probe_monthly_snapshot_proxy import FEATURES, proxy_values, select_snapshot
            from data_module.current_monthly_revenue_materialization import plan_current_revenue
            verified = audit()
            revenue_snapshots = [read(path) for path in FILES]
            if [meta['sha256'] for _, meta in revenue_snapshots] != [verified['early']['sha256'], verified['late']['sha256']]:
                raise ValueError('revenue snapshot changed after verification')
            plan = plan_current_revenue(FILES[0].resolve(), raw_html_dir=RAW_DIRS[0].resolve())
            july = read(FILES[0], period='2026-07')
            if plan.custody['snapshot_sha256'] != july[1]['sha256']:
                raise ValueError('prior revenue snapshot changed')
            current = select_snapshot(revenue_snapshots, cutoff)
            prior = select_snapshot([july], cutoff)
            if current is None or prior is None:
                raise ValueError('revenue snapshot not available on declared clock')
            selection = diagnose_universe(hypothetical_candidates, decision, trading_calendar=calendar,
                                          window=20, require_verified_tradability=False)
            selected_symbols = set(selection['selected'])
            complete_symbols = set()
            for symbol, company in cohort['companies'].items():
                key = (company['market'], symbol)
                features = proxy_values(current[0].get(key), prior[0].get(key))
                if all(features[name] is not None for name in FEATURES):
                    complete_symbols.add(symbol)
            revenue_overlap = {'fixed_price_ranked_count': len(selected_symbols),
                               'three_revenue_features_complete': len(selected_symbols & complete_symbols),
                               'selected_missing_one_or_more': len(selected_symbols - complete_symbols),
                               'no_replacement': True,
                               'strict_tradability_selected': sensitivity['strict_tradability_selected'],
                               'blocked_price_sources_assumed': True,
                               'candidate_only': True, 'formal_pit': False, 'promotion_eligible': False}
    elif args.revenue_overlap_sensitivity:
        raise ValueError('revenue overlap requires explicit blocked gate sensitivity')
    for window in windows.values():
        window['available_source_days'] = window.pop('available_shard_days')
        window['missing_source_days'] = window.pop('missing_shard_days')
    print(json.dumps({'decision_at': cutoff.isoformat(), 'company_candidates': len(symbols),
                      'source_kinds': dict(Counter(item['kind'] for item in source_days.values())),
                      'source_failures': dict(failures), 'source_by_day': source_days, 'windows': windows,
                      'blocked_gate_sensitivity': sensitivity,
                      'revenue_overlap_sensitivity': revenue_overlap,
                      'candidate_only': True, 'formal_pit': False, 'promotion_eligible': False,
                      'limitations': ['按指定決策時點讀取後補原件，不能回用更早決策',
                                      '以決策當日名錄回看較早日期有存活與事後選樣偏差',
                                      '資料完整不證原始首版、歷史身分、可交易性或正式 PIT；未訓練']}, ensure_ascii=False))


if __name__ == '__main__':
    main()
