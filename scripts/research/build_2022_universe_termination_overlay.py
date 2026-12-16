"""將事後終止候選接至 2022 每日行情分母，未知列不刪除。"""
from collections import Counter
from datetime import date
import gzip
import hashlib
import io
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
BASE = ROOT / 'output/tasks/p0-ml-research-20261215'
UNIVERSE = BASE / 'universe_daily_candidate_2022_v1.json.gz'
UNIVERSE_SHA = '786ee72e0e5336f5640ada9392f39e0aaaf77c373c6e07adb74c235f3b303fc8'
CROSSWALK = BASE / 'historical_issuer_crosswalk_v3.json'
CROSSWALK_SHA = '66083dda34ce1e4634a90a88dbf1997678a8c52fd1fe60022e77bc578c03fbb4'
PROVENANCE = BASE / 'evidence/termination-provenance-v1/audit.log'
PROVENANCE_SHA = '230f92836229e3228a2781303349462590ab91b988930c4817a43fae4f960e42'
OUTPUT = BASE / 'universe_termination_overlay_2022_v1.json.gz'


def classify(day, events):
    """僅描述日期與事後事件的關係，不判定歷史發行人或交易資格。"""
    day_obj = date.fromisoformat(day)
    if not events:
        return 'no_event_candidate'
    if len(events) != 1:
        return 'multiple_event_candidates'
    event = events[0]
    termination = date.fromisoformat(event['termination_date'])
    if day_obj >= termination:
        return 'on_or_after_termination_candidate'
    listing = event.get('listing_date_candidate')
    if listing is None:
        return 'before_termination_listing_unknown'
    return ('before_listing_candidate' if day_obj < date.fromisoformat(listing)
            else 'between_listing_and_termination_candidates')


def overlay(universe, crosswalk, provenance):
    event_index = {row['symbol']: row for row in crosswalk['rows']}
    source_index = {row['symbol']: row for row in provenance['rows']}
    if len(event_index) != len(crosswalk['rows']) or len(source_index) != len(provenance['rows']):
        raise ValueError('duplicate event symbol')
    for symbol, source in source_index.items():
        item = event_index.get(symbol)
        if item is None or len(item['events']) != 1:
            raise ValueError('provenance without unique crosswalk event')
        event = item['events'][0]
        if event['termination_date'] != source['termination_date'] or event['market'].lower() != source['market'].lower():
            raise ValueError('event and provenance mismatch')
    totals, daily, selected = Counter(), [], []
    seen_days = set()
    for day in universe['days']:
        stamp = day['day']
        if stamp in seen_days or len({row['symbol'] for row in day['rows']}) != len(day['rows']):
            raise ValueError('duplicate day or symbol')
        seen_days.add(stamp)
        counts = Counter()
        for row in day['rows']:
            item = event_index.get(row['symbol'])
            state = classify(stamp, item['events']) if item else 'no_event_candidate'
            counts[state] += 1
            if item is not None:
                selected.append({'day': stamp, 'symbol': row['symbol'], 'state': state,
                    'old_top300': row['old_top300'], 'price_row_present': row['price_row_present'],
                    'liquidity_rank_candidate': row['liquidity_rank_candidate'],
                    'event_source': 'provenance_v1' if row['symbol'] in source_index else 'crosswalk_v3_only',
                    'historical_identity': 'unknown'})
        if sum(counts.values()) != len(day['rows']):
            raise ValueError('denominator mismatch')
        totals.update(counts)
        daily.append({'day': stamp, 'denominator': len(day['rows']), 'counts': dict(counts)})
    return {'days': daily, 'event_rows': selected, 'totals': dict(totals),
            'crosswalk_symbols_present': sorted({row['symbol'] for row in selected}),
            'event_candidates': crosswalk['rows'], 'provenance': provenance['rows'],
            'candidate_only': True, 'formal_pit': False, 'training_authorized': False,
            'promotion_eligible': False,
            'limitations': ['post-hoc sources cannot establish historical identity or availability',
                            'no event candidate does not imply no termination',
                            'price universe does not cover securities without price rows or old-pool membership',
                            'listing and termination relation does not prove tradability or settlement']}


def read(path, expected, compressed=False):
    raw = path.read_bytes()
    if hashlib.sha256(raw).hexdigest() != expected:
        raise ValueError('input hash mismatch')
    return json.loads(gzip.decompress(raw) if compressed else raw)


def main():
    universe = read(UNIVERSE, UNIVERSE_SHA, compressed=True)
    crosswalk = read(CROSSWALK, CROSSWALK_SHA)
    provenance = read(PROVENANCE, PROVENANCE_SHA)
    result = overlay(universe, crosswalk, provenance)
    result['input_sha256'] = {'universe': UNIVERSE_SHA, 'crosswalk': CROSSWALK_SHA, 'provenance': PROVENANCE_SHA}
    with OUTPUT.open('xb') as raw, gzip.GzipFile(fileobj=raw, mode='wb', mtime=0) as packed, \
            io.TextIOWrapper(packed, encoding='utf8', newline='') as stream:
        json.dump(result, stream, sort_keys=True, separators=(',', ':'))
    out = OUTPUT.read_bytes()
    loaded = json.loads(gzip.decompress(out))
    if loaded['totals'] != result['totals'] or len(loaded['event_rows']) != len(result['event_rows']):
        raise ValueError('output readback mismatch')
    print(json.dumps({'days': len(result['days']), 'totals': result['totals'],
        'event_symbols': len(result['crosswalk_symbols_present']), 'event_stock_days': len(result['event_rows']),
        'bytes': len(out), 'sha256': hashlib.sha256(out).hexdigest(),
        'candidate_only': True, 'formal_pit': False, 'training_authorized': False}, sort_keys=True))


if __name__ == '__main__':
    main()
