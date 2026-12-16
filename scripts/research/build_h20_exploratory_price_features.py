"""產生 T-1 原始價量視窗的隔離研究候選，不還原價格或授予訓練資格。"""
from collections import Counter
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation, localcontext
import gzip
import hashlib
import io
import json

from scripts.research.audit_sleeve_replay_inputs import DATA, PINS, read_pinned
from scripts.research.build_h20_price_scenarios_2022 import OUT
from scripts.research.build_universe_top300_diff import process_io
from scripts.research.map_historical_chip_lags import CALENDAR, CALENDAR_SHA, calendar_days

DESTINATION = OUT.with_name('h20_price_features_t1_2018_2022_v1.json.gz')


def _positive(value):
    try:
        number = Decimal(str(value).replace(',', ''))
    except (InvalidOperation, TypeError, ValueError):
        return None
    return number if number.is_finite() and number > 0 else None


def feature_row(symbol, decision, history, prices):
    """只讀前 20 個共同交易日，缺列、異常或不足時保留原因。"""
    if len(history) != 20 or history != sorted(set(history)) or history[-1] >= decision:
        raise ValueError('invalid historical window')
    amounts, ranges = [], []
    series = prices.get(symbol, {})
    for day in history:
        bar = series.get(day)
        if not isinstance(bar, list) or len(bar) < 6:
            return {'symbol': symbol, 'status': 'missing_bar', 'features': {}}
        high, low, close, amount = (_positive(bar[index]) for index in (1, 2, 3, 5))
        if any(value is None for value in (high, low, close, amount)) or not low <= close <= high:
            return {'symbol': symbol, 'status': 'invalid_bar', 'features': {}}
        amounts.append(amount)
        ranges.append((high - low) / close)
    with localcontext() as ctx:
        ctx.prec = 34
        features = {'amount_ratio_5_20': str((sum(amounts[-5:]) / 5) / (sum(amounts) / 20)),
                    'mean_intraday_range_20': str(sum(ranges) / 20)}
    return {'symbol': symbol, 'status': 'candidate', 'features': features}


def main():
    before = process_io()
    source = read_pinned(DATA / 'top300_rich_ohlcv_2017_202611.json.gz', PINS['prices'])
    sessions = calendar_days(CALENDAR.read_bytes())
    indices = [(idx, day) for idx, day in enumerate(sessions)
               if '2018-01-01' <= day <= '2022-12-31']
    if not indices or any(idx < 20 or day not in source['top300_by_day'] for idx, day in indices):
        raise ValueError('calendar history or universe missing')
    observed_at = datetime.now(timezone.utc).isoformat()
    metadata = {'schema': 'baldr.p0.h20-exploratory-price-features.v1',
        'source_read_finished_at_utc': observed_at, 'prices_sha256': PINS['prices'],
        'calendar_sha256': CALENDAR_SHA, 'candidate_only': True, 'formal_pit': False,
        'cloud_upload_authorized': False, 'promotion_eligible': False,
        'feature_window': '20 calendar sessions through T-1',
        'assumed_decision': 'T 21:20 Asia/Taipei',
        'limitations': ['retrospective prices, prior versions and actual historical availability unknown',
                        'universe, issuer identity, price units and source rights not verified',
                        'no causal adjustment; within-session range and money amount are raw data',
                        'not a full price-volume baseline, not qualified feature rows']}
    counts, yearly = Counter(), {}
    with DESTINATION.open('xb') as raw, gzip.GzipFile(fileobj=raw, mode='wb', mtime=0) as zipped, \
            io.TextIOWrapper(zipped, encoding='utf8', newline='') as stream:
        stream.write('{"metadata":' + json.dumps(metadata, sort_keys=True, separators=(',', ':')) + ',"days":[')
        for number, (idx, day) in enumerate(indices):
            symbols = source['top300_by_day'][day]
            if not symbols or len(symbols) != len(set(symbols)):
                raise ValueError('invalid daily universe')
            history = sessions[idx - 20:idx]
            rows = [feature_row(str(symbol), day, history, source['prices']) for symbol in symbols]
            annual = yearly.setdefault(day[:4], Counter())
            for counter in (counts, annual):
                counter['days'] += 1
                counter['stock_days'] += len(rows)
                counter.update(row['status'] for row in rows)
            stream.write((',' if number else '') + json.dumps(
                {'day': day, 'window_first': history[0], 'window_last': history[-1], 'rows': rows},
                sort_keys=True, separators=(',', ':')))
        stream.write(']}')
    digest = hashlib.sha256()
    with DESTINATION.open('rb') as raw:
        for chunk in iter(lambda: raw.read(1024 * 1024), b''):
            digest.update(chunk)
    after = process_io()
    print(json.dumps({'counts': counts, 'years': yearly, 'bytes': DESTINATION.stat().st_size,
        'sha256': digest.hexdigest(), 'source_read_finished_at_utc': observed_at,
        'process_logical_read_bytes': after[0] - before[0],
        'process_logical_write_bytes': after[1] - before[1],
        'candidate_only': True, 'cloud_upload_authorized': False}, sort_keys=True))


if __name__ == '__main__':
    main()
