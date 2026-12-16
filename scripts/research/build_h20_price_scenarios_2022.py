"""保留 2022 全舊池 H20 退出狀態與事後價格情境，不產生訓練標籤。"""
from bisect import bisect_left, bisect_right
from collections import Counter, defaultdict
from datetime import datetime, timezone
from decimal import Decimal
import gzip
import hashlib
import io
import json
from pathlib import Path

from scripts.research.audit_sleeve_replay_inputs import DATA, PINS, read_pinned
from scripts.research.build_pending_price_sensitivity import scenario, valid_price
from scripts.research.build_universe_top300_diff import process_io
from scripts.research.map_historical_chip_lags import CALENDAR, CALENDAR_SHA, calendar_days

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / 'output/tasks/p0-ml-research-20261215/h20_oldpool_price_scenarios_2022_v1.json.gz'


def make_slot(day, symbol, sessions, prices, action_days):
    """T+1 進場、T+21 排定退出；缺件或事件不補值、不刪列。"""
    idx = sessions.index(day)
    if idx + 21 >= len(sessions):
        raise ValueError('missing future calendar')
    entry, exit_day = sessions[idx + 1], sessions[idx + 21]
    series = prices.get(symbol, {})
    entry_bar, exit_bar = series.get(entry), series.get(exit_day)
    entry_price = valid_price(entry_bar[0]) if isinstance(entry_bar, list) and entry_bar else None
    exit_price = valid_price(exit_bar[0]) if isinstance(exit_bar, list) and exit_bar else None
    events = action_days.get(symbol, [])
    hits = events[bisect_left(events, entry):bisect_right(events, exit_day)]
    reasons = []
    if entry_price is None:
        reasons.append('entry_open_missing')
    if exit_price is None:
        reasons.append('scheduled_exit_open_missing')
    if hits:
        reasons.append('recorded_action_requires_settlement')
    assumed = scenario(entry_price, exit_price) if not reasons else None
    return {'decision_day': day, 'symbol': symbol, 'entry_day': entry, 'scheduled_exit_day': exit_day,
            'entry_open': str(entry_price) if entry_price is not None else None,
            'scheduled_exit_open': str(exit_price) if exit_price is not None else None,
            'recorded_action_days': hits, 'strict_state': 'pending',
            'scenario_state': 'price_only_assumption' if assumed else 'unresolved',
            'reasons': reasons, 'assumed_net_return': assumed['assumed_net_return'] if assumed else None,
            'assumed_label_maturity_at': exit_day + 'T13:30:00+08:00'}


def main():
    io_before = process_io()
    prices_doc = read_pinned(DATA / 'top300_rich_ohlcv_2017_202611.json.gz', PINS['prices'])
    actions = read_pinned(DATA / 'twse_tpex_corp_actions_2017_202611.json.gz', PINS['actions'])
    sessions = calendar_days(CALENDAR.read_bytes())
    days = [day for day in sessions if '2022-01-01' <= day <= '2022-12-31']
    if not days or any(day not in prices_doc['top300_by_day'] for day in days):
        raise ValueError('missing daily universe')
    events = defaultdict(list)
    for item in actions['events']:
        symbol, day = str(item['symbol']), item['event_date']
        if not symbol or datetime.strptime(day, '%Y-%m-%d').date().isoformat() != day:
            raise ValueError('invalid action')
        events[symbol].append(day)
    for symbol in events:
        events[symbol].sort()
    read_finished = datetime.now(timezone.utc).isoformat()
    counts = Counter()
    metadata = {'schema': 'baldr.p0.h20-oldpool-price-scenarios.v1', 'horizon': 20,
        'source_read_finished_at_utc': read_finished, 'prices_sha256': PINS['prices'],
        'actions_sha256': PINS['actions'], 'calendar_sha256': CALENDAR_SHA,
        'candidate_only': True, 'formal_pit': False, 'training_authorized': False,
        'promotion_eligible': False, 'strict_state': 'pending',
        'assumptions': ['1000 shares, entry and exit at recorded open prices',
                        'commission 0.1425% each side, sell tax 0.3%, cents truncated',
                        'no slippage, minimum fee, partial fills or additional rights'],
        'limitations': ['price and event archives are retrospective, versions and issuer identity unverified',
            'no recorded action does not prove action-free or tradable',
            'assumed exit maturity is not historical source availability or cash settlement',
            'not benchmark-adjusted, not valid labels, no model or portfolio performance']}
    with OUT.open('xb') as raw, gzip.GzipFile(fileobj=raw, mode='wb', mtime=0) as zipped, \
            io.TextIOWrapper(zipped, encoding='utf8', newline='') as stream:
        stream.write('{"metadata":' + json.dumps(metadata, sort_keys=True, separators=(',', ':')) + ',"days":[')
        for index, day in enumerate(days):
            symbols = prices_doc['top300_by_day'][day]
            if not symbols or len(symbols) != len(set(symbols)):
                raise ValueError('invalid day universe')
            slots = [make_slot(day, str(symbol), sessions, prices_doc['prices'], events) for symbol in symbols]
            counts['stock_days'] += len(slots)
            for slot in slots:
                counts[slot['scenario_state']] += 1
                counts.update('reason:' + reason for reason in slot['reasons'])
            stream.write((',' if index else '') + json.dumps({'day': day, 'rows': slots},
                                                             sort_keys=True, separators=(',', ':')))
        stream.write(']}')
    digest = hashlib.sha256()
    with OUT.open('rb') as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b''):
            digest.update(chunk)
    io_after = process_io()
    print(json.dumps({'days': len(days), 'counts': counts, 'bytes': OUT.stat().st_size,
        'sha256': digest.hexdigest(), 'source_read_finished_at_utc': read_finished,
        'process_logical_read_bytes': io_after[0]-io_before[0],
        'process_logical_write_bytes': io_after[1]-io_before[1],
        'candidate_only': True, 'formal_pit': False, 'training_authorized': False}, sort_keys=True))


if __name__ == '__main__':
    main()
