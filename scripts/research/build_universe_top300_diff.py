"""串流讀取封存 Top-300 清單並對帳全行情代碼，非歷史身分判定。"""
from collections import Counter, defaultdict
import ctypes
import gzip
import hashlib
import json
from pathlib import Path

from scripts.research.historical_issuer_crosswalk import ROOT

BASE = ROOT / 'output/tasks/p0-ml-research-20261215'
TOP = ROOT / 'output/tasks/ml-arena-routing-100-20261118/data/top300_rich_ohlcv_2017_202611.json.gz'
TOP_SHA = 'e6d62952d85e9d8f3204c98af810848c37c43f54d4a37a2e3d9439cde9407165'
DIFF = BASE / 'historical_universe_diff_v1.json'
DIFF_SHA = '09fd2b90a062b91aa16fa7c13dec2b9acbfc64e201866900900d2cc2055b5160'


def process_io():
    counters = (ctypes.c_uint64 * 6)()
    if not ctypes.windll.kernel32.GetProcessIoCounters(ctypes.c_void_p(-1), ctypes.byref(counters)):
        raise OSError('process IO counters unavailable')
    return counters[3], counters[4]


def extract_top300(stream, *, limit=32 * 1024 * 1024):
    """逐字串掃描 JSON 的第一個目標物件，避免解壓後續價格矩陣。"""
    marker = '"top300_by_day"'
    buffer = ''
    while marker not in buffer:
        chunk = stream.read(65536)
        if not chunk or len(buffer) + len(chunk) > limit:
            raise ValueError('top300 field missing or too large')
        buffer += chunk
    mark = buffer.index(marker) + len(marker)
    colon = buffer.find(':', mark)
    if colon < 0:
        raise ValueError('invalid top300 field')
    pos = colon + 1
    depth = 0
    inside = False
    escaped = False
    start = None
    while True:
        while pos < len(buffer):
            char = buffer[pos]
            if start is None:
                if char.isspace():
                    pos += 1
                    continue
                if char != '{':
                    raise ValueError('top300 must be object')
                start = pos
            if inside:
                if escaped:
                    escaped = False
                elif char == '\\':
                    escaped = True
                elif char == '"':
                    inside = False
            elif char == '"':
                inside = True
            elif char == '{':
                depth += 1
            elif char == '}':
                depth -= 1
                if depth == 0:
                    return json.loads(buffer[start:pos + 1])
            pos += 1
        chunk = stream.read(65536)
        if not chunk or len(buffer) + len(chunk) > limit:
            raise ValueError('unterminated or oversized top300')
        buffer += chunk


def build(universe, daily):
    seen = set()
    appearances = defaultdict(list)
    annual = defaultdict(set)
    for day, symbols in sorted(daily.items()):
        if len(day) != 10 or not isinstance(symbols, list) or len(symbols) != len(set(symbols)):
            raise ValueError('invalid daily top300')
        for symbol in symbols:
            if not isinstance(symbol, str) or not symbol:
                raise ValueError('invalid symbol')
            seen.add(symbol)
            appearances[symbol].append(day)
            annual[day[:4]].add(symbol)
    if len({r['symbol'] for r in universe}) != len(universe):
        raise ValueError('duplicate price inventory')
    inventory = {r['symbol'] for r in universe}
    rows = []
    for row in universe:
        dates = appearances.get(row['symbol'], [])
        rows.append({'symbol': row['symbol'], 'first_price_row': row['first_price_row'],
                     'last_price_row': row['last_price_row'], 'snapshot_classification': row['snapshot_classification'],
                     'old_top300_days': len(dates), 'old_top300_first': dates[0] if dates else None,
                     'old_top300_last': dates[-1] if dates else None, 'historical_identity': 'unverified'})
    return {'rows': rows, 'old_top300_outside_current_inventory': sorted(seen-inventory),
            'counts': {'price_codes': len(inventory), 'old_top300_symbols': len(seen),
                       'in_both': len(seen & inventory), 'price_only': len(inventory-seen),
                       'old_only': len(seen-inventory), 'old_top300_days': len(daily)},
            'old_annual_distinct_symbols': {year: len(values) for year, values in sorted(annual.items())},
            'price_only_by_observed_category': dict(Counter(r['snapshot_classification'] for r in rows if not r['old_top300_days']))}


def main():
    io_start = process_io()
    digest = hashlib.sha256()
    with TOP.open('rb') as source:
        for chunk in iter(lambda: source.read(1024 * 1024), b''):
            digest.update(chunk)
    if digest.hexdigest() != TOP_SHA:
        raise ValueError('top300 package hash mismatch')
    raw = DIFF.read_bytes()
    if hashlib.sha256(raw).hexdigest() != DIFF_SHA:
        raise ValueError('price inventory diff hash mismatch')
    doc = json.loads(raw)
    with gzip.open(TOP, 'rt', encoding='utf8') as source:
        daily = extract_top300(source)
    result = build(doc['rows'], daily)
    if result['counts']['price_codes'] != 2221 or result['counts']['old_top300_symbols'] != 1336:
        raise ValueError('unexpected source populations')
    result.update({'schema': 'baldr.p0.universe-top300-diff.v1', 'top300_sha256': TOP_SHA,
                   'universe_diff_sha256': DIFF_SHA, 'first_old_day': min(daily), 'last_old_day': max(daily),
                   'candidate_only': True, 'formal_pit': False, 'promotion_eligible': False,
                   'limitations': ['old top300 and price inventories use different periods and source vintages',
                                   'stock codes do not establish issuer continuity or daily eligibility',
                                   'not in old top300 is not proof of delisting or historical exclusion bias',
                                   'ISIN classification is a single 2026-10-21 snapshot']})
    payload = (json.dumps(result, sort_keys=True, ensure_ascii=True, separators=(',', ':')) + '\n').encode()
    target = BASE / 'universe_top300_diff_v1.json'
    with target.open('xb') as stream:
        stream.write(payload)
    if target.read_bytes() != payload:
        raise ValueError('readback mismatch')
    io_end = process_io()
    print(json.dumps({'counts': result['counts'], 'sha256': hashlib.sha256(payload).hexdigest(), 'bytes': len(payload),
                      'process_logical_read_bytes': io_end[0] - io_start[0],
                      'process_logical_write_bytes': io_end[1] - io_start[1]}))


if __name__ == '__main__':
    main()
