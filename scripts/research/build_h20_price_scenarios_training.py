"""建立 2022 外折之前的 H20 價格情境；保留所有未知且不授正式標籤。"""
from collections import Counter, defaultdict
from datetime import datetime, timezone
import gzip
import hashlib
import io
import json

from scripts.research.audit_sleeve_replay_inputs import DATA, PINS, read_pinned
from scripts.research.build_h20_price_scenarios_2022 import OUT, make_slot
from scripts.research.build_universe_top300_diff import process_io
from scripts.research.map_historical_chip_lags import CALENDAR, CALENDAR_SHA, calendar_days

DESTINATION = OUT.with_name('h20_oldpool_price_scenarios_2018_2021_v1.json.gz')


def selected_days(sessions, top_by_day):
    """保留共同日曆的完整年度分母，缺每日母體即拒絕。"""
    days = [day for day in sessions if '2018-01-01' <= day <= '2021-12-31']
    if not days or any(day not in top_by_day for day in days):
        raise ValueError('missing daily universe')
    return days


def main():
    io_before = process_io()
    prices_doc = read_pinned(DATA / 'top300_rich_ohlcv_2017_202611.json.gz', PINS['prices'])
    actions = read_pinned(DATA / 'twse_tpex_corp_actions_2017_202611.json.gz', PINS['actions'])
    sessions = calendar_days(CALENDAR.read_bytes())
    days = selected_days(sessions, prices_doc['top300_by_day'])
    events = defaultdict(list)
    for item in actions['events']:
        symbol, day = str(item['symbol']), item['event_date']
        if not symbol or datetime.strptime(day, '%Y-%m-%d').date().isoformat() != day:
            raise ValueError('invalid action')
        events[symbol].append(day)
    for values in events.values():
        values.sort()
    read_finished = datetime.now(timezone.utc).isoformat()
    metadata = {'schema': 'baldr.p0.h20-oldpool-price-scenarios.v1', 'horizon': 20,
        'decision_first': days[0], 'decision_last': days[-1],
        'source_read_finished_at_utc': read_finished, 'prices_sha256': PINS['prices'],
        'actions_sha256': PINS['actions'], 'calendar_sha256': CALENDAR_SHA,
        'candidate_only': True, 'formal_pit': False, 'training_authorized': False,
        'promotion_eligible': False, 'strict_state': 'pending',
        'assumptions': ['1000 shares, entry and exit at recorded open prices',
                        'commission 0.1425% each side, sell tax 0.3%, cents truncated',
                        'no slippage, minimum fee, partial fills or additional rights'],
        'limitations': ['price and event archives are retrospective, versions and issuer identity unverified',
                        'no recorded action does not prove action-free or tradable',
                        'assumed maturity is not historical source availability or cash settlement',
                        'not benchmark-adjusted; not strict labels or model performance',
                        'some outcomes mature after 2022 fold start and require purge',
                        'cloud transfer rights and per-row source provenance not established']}
    counts = Counter()
    years = defaultdict(Counter)
    with DESTINATION.open('xb') as raw, gzip.GzipFile(fileobj=raw, mode='wb', mtime=0) as zipped, \
            io.TextIOWrapper(zipped, encoding='utf8', newline='') as stream:
        stream.write('{"metadata":' + json.dumps(metadata, sort_keys=True, separators=(',', ':')) + ',"days":[')
        for index, day in enumerate(days):
            symbols = prices_doc['top300_by_day'][day]
            if not symbols or len(symbols) != len(set(symbols)):
                raise ValueError('invalid day universe')
            slots = [make_slot(day, str(symbol), sessions, prices_doc['prices'], events) for symbol in symbols]
            years[day[:4]]['days'] += 1
            for slot in slots:
                for target in (counts, years[day[:4]]):
                    target['stock_days'] += 1
                    target[slot['scenario_state']] += 1
                    target.update('reason:' + reason for reason in slot['reasons'])
                    if slot['scheduled_exit_day'] >= '2022-01-01':
                        target['purge_exit_on_or_after_2022'] += 1
            stream.write((',' if index else '') + json.dumps({'day': day, 'rows': slots},
                                                             sort_keys=True, separators=(',', ':')))
        stream.write(']}')
    digest = hashlib.sha256()
    with DESTINATION.open('rb') as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b''):
            digest.update(chunk)
    io_after = process_io()
    print(json.dumps({'days': len(days), 'counts': counts, 'years': years,
        'bytes': DESTINATION.stat().st_size, 'sha256': digest.hexdigest(),
        'source_read_finished_at_utc': read_finished,
        'process_logical_read_bytes': io_after[0] - io_before[0],
        'process_logical_write_bytes': io_after[1] - io_before[1],
        'candidate_only': True, 'formal_pit': False, 'training_authorized': False}, sort_keys=True))


if __name__ == '__main__':
    main()
