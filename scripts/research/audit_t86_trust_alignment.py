"""比較事後 T86 封存與候選庫的上市法人原始數值。"""
from collections import Counter
from datetime import date, datetime
import csv
import gzip
import hashlib
import io
import json
import sqlite3
import zipfile

from scripts.research.audit_historical_chip_clocks import DB
from scripts.research.audit_t86_archived_capture_clocks import BUNDLE, PIN
from scripts.research.probe_chip_boundary_asof import RECENT
from scripts.research.read_historical_chip_asof import join_historical_recent

SYMBOLS = ('2330', '2317')
FIRST, LAST = date(2017, 1, 3), date(2026, 11, 6)


def compare(candidate, reference):
    if candidate is None or reference is None:
        return 'missing'
    if type(candidate) is not int or type(reference) is not int:
        raise ValueError('invalid raw integer')
    if candidate == reference:
        return 'equal_raw'
    if candidate * 1000 == reference:
        return 'candidate_times_1000'
    if reference * 1000 == candidate:
        return 'reference_times_1000'
    return 'other_conflict'


def foreign_reference(row):
    """依各日制度提供舊制數值或新制外陸資加外資自營商合計。"""
    if row['source_regime'] == 'foreign_legacy':
        raw = row['foreign_legacy_net_shares']
        return int(raw) if raw else None
    if row['source_regime'] == 'foreign_split_ex_dealer':
        first, second = row['foreign_ex_dealer_net_shares'], row['foreign_dealer_net_shares']
        return int(first) + int(second) if first and second else None
    raise ValueError('unknown foreign regime')


def main():
    digest = hashlib.sha256()
    with BUNDLE.open('rb') as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b''):
            digest.update(chunk)
    if digest.hexdigest() != PIN:
        raise ValueError('bundle digest mismatch')
    cutoff = datetime.fromisoformat('2026-12-14T21:20:00+08:00')
    candidates = {}
    with sqlite3.connect(DB.resolve().as_uri() + '?mode=ro', uri=True) as old, \
         sqlite3.connect(RECENT.resolve().as_uri() + '?mode=ro', uri=True) as recent:
        for db in (old, recent):
            db.execute('PRAGMA query_only=ON')
            db.execute('BEGIN')
        for symbol in SYMBOLS:
            result = join_historical_recent(old, recent, table='institutional_flows', symbol=symbol,
                                            first=FIRST, last=LAST, decision_at=cutoff)
            candidates.update({(row['event_day'], symbol): row['values_raw']
                               for row in result['rows']})
    counts = {symbol: {field: Counter() for field in ('trust', 'foreign')} for symbol in SYMBOLS}
    by_year = {symbol: {field: {} for field in ('trust', 'foreign')} for symbol in SYMBOLS}
    regimes = Counter()
    seen = set()
    with zipfile.ZipFile(BUNDLE) as archive, archive.open('t86_observed_symbol_source_observations.csv.gz') as packed, \
         gzip.GzipFile(fileobj=packed) as uncompressed, io.TextIOWrapper(uncompressed, encoding='utf-8-sig', newline='') as text:
        for row in csv.DictReader(text):
            symbol, day = row['symbol'], row['source_report_date']
            if symbol not in SYMBOLS or not FIRST.isoformat() <= day <= LAST.isoformat():
                continue
            key = (day, symbol)
            if key in seen:
                raise ValueError('duplicate T86 stock-day')
            seen.add(key)
            if row['observation_status'] != 'observed':
                raise ValueError('unexpected observation status')
            raw = row['investment_trust_net_shares']
            refs = {'trust': int(raw) if raw else None, 'foreign': foreign_reference(row)}
            source = candidates.get(key)
            regimes[row['source_regime']] += 1
            for field, candidate_name in (('trust', 'investment_trust_net'), ('foreign', 'foreign_investor_net')):
                status = compare(source[candidate_name] if source else None, refs[field])
                counts[symbol][field][status] += 1
                by_year[symbol][field].setdefault(day[:4], Counter())[status] += 1
    result = {symbol: {'t86_rows': sum(counts[symbol]['trust'].values()),
                       'counts': {field: dict(value) for field, value in counts[symbol].items()},
                       'years': {field: {year: dict(values) for year, values in sorted(groups.items())}
                                 for field, groups in by_year[symbol].items()},
                       'candidate_without_t86_row': sum(key[1] == symbol and key not in seen for key in candidates)}
              for symbol in SYMBOLS}
    print(json.dumps({'results': result, 'regimes': dict(regimes), 'cutoff': cutoff.isoformat(), 'bundle_sha256': PIN,
                      'candidate_only': True, 'formal_pit': False, 'promotion_eligible': False,
                      'limitations': ['現行候選及 T86 均為事後版本，一致不證明歷史 PIT',
                                      '新制合計僅供比對，不證明跨制度語義一致；單位與調整仍須驗證',
                                      '兩檔非隨機上市樣本，不代表全市場、不推論缺列為零']}, ensure_ascii=False))


if __name__ == '__main__':
    main()
