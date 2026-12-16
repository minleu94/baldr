"""一次讀取來源，產生連續決策日的隔離法人雙延遲候選矩陣。"""
from __future__ import annotations

import argparse
from collections import Counter
import csv
import ctypes
from ctypes import wintypes
from datetime import date, datetime, time, timedelta, timezone
from decimal import Decimal, InvalidOperation
import gzip
import hashlib
import io
import json
from pathlib import Path
import re
import sqlite3
import zipfile

from ml_module.research_historical_proxy import TAIPEI
from ml_module.research_proxy_flow_factors import flow_factors_proxy
from scripts.research.audit_sleeve_replay_inputs import DATA, PINS, read_pinned
from scripts.research.audit_t86_archived_capture_clocks import BUNDLE, PIN
from scripts.research.audit_t86_trust_alignment import foreign_reference
from scripts.research.chip_join_view import joined_rows
from scripts.research.map_historical_chip_lags import CALENDAR, calendar_days
from scripts.research.probe_join_v27_coverage import OLD, NEW
from scripts.research.run_t86_flow_universe_window import source_allowed


def scope(calendar, universes, first, last):
    """保留指定區間每個交易日，不以可得資料刪除日或股票。"""
    if not calendar or calendar != sorted(set(calendar)) or first not in calendar or last not in calendar:
        raise ValueError('invalid decision calendar')
    start, stop = calendar.index(first), calendar.index(last)
    if start < 21 or stop < start:
        raise ValueError('invalid range or insufficient history')
    dates = calendar[start:stop + 1]
    normalized = {}
    for day in dates:
        symbols = universes.get(day)
        if not isinstance(symbols, list) or not symbols:
            raise ValueError('missing daily universe: ' + day)
        symbols = [str(s) for s in symbols]
        if any(not s for s in symbols) or len(set(symbols)) != len(symbols):
            raise ValueError('invalid daily universe: ' + day)
        normalized[day] = symbols
    return dates, calendar[start - 21:stop], normalized


def tpex_candidate_source(flow, source_day, decision, research_at):
    """上櫃來源僅核候選列時鐘與格式，沒有原件獨立比對。"""
    if len(flow['sources']) != 1:
        return False
    source = next(iter(flow['sources'].values()))
    try:
        observed = datetime.fromisoformat(source['observed_at'])
        available = source.get('available_date')
        return (source['source_version'] == 'tpex-3insti-web.v1'
                and source['quality'] in ('degraded', 'accepted', 'good', 'verified')
                and observed.utcoffset() is not None and research_at.utcoffset() is not None
                and observed <= research_at and observed.astimezone(TAIPEI).date() >= source_day
                and (not available or datetime.combine(date.fromisoformat(available) + timedelta(days=1),
                                                        time.min, TAIPEI) <= decision))
    except (KeyError, TypeError, ValueError):
        return False


def day_matrix(calendar, day, symbols, prices, flows, references, research_at, market='twse'):
    idx = calendar.index(day)
    days = calendar[idx - 21:idx]
    if idx < 21 or research_at.utcoffset() is None or market not in ('twse', 'tpex'):
        raise ValueError('invalid history or research clock')
    decision = datetime.combine(date.fromisoformat(day), time(21, 20), TAIPEI)
    if decision > research_at:
        raise ValueError('decision after research clock')
    sessions = tuple(date.fromisoformat(d) for d in calendar[idx - 21:idx + 1])
    counts = {str(lag): Counter() for lag in (1, 2)}
    outputs = []
    for symbol in symbols:
        rows, checks = {}, {}
        for source_day in days:
            flow = flows.get((symbol, source_day))
            bar = prices.get(symbol, {}).get(source_day)
            if not flow or not bar or len(bar) < 6:
                continue
            try:
                close = Decimal(str(bar[3]).replace(',', ''))
                amount = Decimal(str(bar[5]).replace(',', ''))
            except InvalidOperation:
                continue
            values = flow['fields']
            reference = references.get((symbol, source_day), {})
            day_obj = date.fromisoformat(source_day)
            candidate_ok = (source_allowed(flow, day_obj, decision, research_at) if market == 'twse'
                            else tpex_candidate_source(flow, day_obj, decision, research_at))
            checks[day_obj] = {actor: (candidate_ok and type(values[field]['value']) is int
                and (market == 'tpex' or values[field]['value'] == reference.get(actor))
                and values[field]['status'] in ('single_source', 'equal'))
                for actor, field in (('foreign', 'foreign_investor_net'),
                                     ('trust', 'investment_trust_net'))}
            rows[day_obj] = {'symbol': symbol, 'source_day': day_obj,
                'foreign_net_shares': values['foreign_investor_net']['value'],
                'trust_net_shares': values['investment_trust_net']['value'], 'close': close, 'amount': amount}
        item = {'symbol': symbol, 'lags': {}}
        for lag in (1, 2):
            result = flow_factors_proxy(symbol=symbol, decision_at=decision, sessions=sessions, lag=lag,
                rows=rows, verify_row=lambda row, actor, when: checks.get(row['source_day'], {}).get(actor) is True,
                evidence_mode='candidate')
            counts[str(lag)]['universe'] += 1
            for name in result['values']:
                counts[str(lag)]['present:' + name] += 1
            for name, reason in result['excluded'].items():
                counts[str(lag)][f'excluded:{name}:{reason}'] += 1
            item['lags'][str(lag)] = {'values': {k: str(v) for k, v in result['values'].items()},
                                      'excluded': result['excluded']}
        outputs.append(item)
    return {'decision_at': decision.isoformat(), 'window': days, 'universe': len(symbols),
            'counts': {lag: dict(v) for lag, v in counts.items()}, 'rows': outputs}


def source_clock_rows(flows):
    """每個股票／來源日只保存一次時鐘，決策日以 window 對應。"""
    for (symbol, source_day), flow in sorted(flows.items()):
        yield {'symbol': symbol, 'source_day': source_day, 'sources': {
            name: {key: source.get(key) for key in ('source_version', 'observed_at', 'available_date', 'quality')}
            for name, source in sorted(flow['sources'].items())}}


def write_stream(stream, metadata, clocks, days):
    """逐日序列化；不在記憶體保留完整期間的候選矩陣。"""
    def encode(value):
        return json.dumps(value, ensure_ascii=True, sort_keys=True, separators=(',', ':'))
    stream.write('{"metadata":' + encode(metadata) + ',"source_clocks":[')
    for index, item in enumerate(clocks):
        stream.write((',' if index else '') + encode(item))
    stream.write('],"days":[')
    for index, item in enumerate(days):
        stream.write((',' if index else '') + encode(item))
    stream.write(']}')


def process_io():
    """Windows 程序邏輯讀寫計數，不等同實體 SSD 流量。"""
    counters = (ctypes.c_uint64 * 6)()
    if not ctypes.windll.kernel32.GetProcessIoCounters(wintypes.HANDLE(-1),
                                                      ctypes.byref(counters)):
        raise ctypes.WinError()
    return {'read_bytes': counters[3], 'write_bytes': counters[4]}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--first', required=True)
    parser.add_argument('--last', required=True)
    parser.add_argument('--market', choices=('twse', 'tpex'), default='twse')
    parser.add_argument('--output-name', required=True, help='隔離候選目錄中的新建 .json.gz 檔名')
    args = parser.parse_args()
    if not re.fullmatch(r'[a-zA-Z0-9][a-zA-Z0-9_-]{0,100}\.json\.gz', args.output_name):
        raise ValueError('invalid output name')
    task_root = Path(__file__).resolve().parents[2] / 'output/tasks/p0-ml-research-20261215'
    output_root = task_root / 't86_period_candidates'
    if output_root.is_symlink():
        raise ValueError('output root cannot be a link')
    output_root.mkdir(exist_ok=True)
    if output_root.resolve().parent != task_root.resolve():
        raise ValueError('output root outside task')
    target = output_root / args.output_name
    if target.exists():
        raise FileExistsError('output already exists')
    before = process_io()
    research_at = datetime.now(timezone.utc)
    calendar_raw = CALENDAR.read_bytes()
    calendar = calendar_days(calendar_raw)
    bundle = read_pinned(DATA / 'top300_rich_ohlcv_2017_202611.json.gz', PINS['prices'])
    dates, source_days, universes = scope(calendar, bundle['top300_by_day'], args.first, args.last)
    symbols = sorted({symbol for day in dates for symbol in universes[day]})
    symbol_set, day_set = set(symbols), set(source_days)
    references = {}
    if args.market == 'twse':
        digest = hashlib.sha256()
        with BUNDLE.open('rb') as source:
            for chunk in iter(lambda: source.read(1024 * 1024), b''):
                digest.update(chunk)
        if digest.hexdigest() != PIN:
            raise ValueError('T86 archive hash mismatch')
        with zipfile.ZipFile(BUNDLE) as archive, archive.open('t86_observed_symbol_source_observations.csv.gz') as packed, \
                gzip.GzipFile(fileobj=packed) as uncompressed, io.TextIOWrapper(uncompressed, encoding='utf-8-sig', newline='') as text:
            for row in csv.DictReader(text):
                key = (row['symbol'], row['source_report_date'])
                if key[0] in symbol_set and key[1] in day_set:
                    if key in references or row['observation_status'] != 'observed':
                        raise ValueError('duplicate or invalid T86 row')
                    raw = row['investment_trust_net_shares']
                    references[key] = {'foreign': foreign_reference(row), 'trust': int(raw) if raw else None}
    with sqlite3.connect(OLD.as_uri() + '?mode=ro', uri=True) as old, sqlite3.connect(NEW.as_uri() + '?mode=ro', uri=True) as recent:
        for db in (old, recent):
            db.execute('PRAGMA query_only=ON')
            db.execute('PRAGMA temp_store=MEMORY')
        flows = {(row['symbol'], row['date']): row for row in joined_rows(old, recent,
            table='institutional_flows', first=source_days[0], last=source_days[-1],
            order='symbol', symbols=symbols)}
    metadata = {'schema': 'baldr.flow.period_candidate.v3', 'research_at': research_at.isoformat(),
        'market_candidate': args.market, 'archive_sha256': PIN if args.market == 'twse' else None,
        'prices_sha256': PINS['prices'], 'first': args.first, 'last': args.last,
        'calendar_sha256': hashlib.sha256(calendar_raw).hexdigest(),
        'candidate_only': True, 'formal_pit': False, 'training_authorized': False, 'promotion_eligible': False,
        'limitations': [('T86 archive comparison only' if args.market == 'twse' else
                         'TPEx source metadata only, raw official data not independently checked'),
                        'retrospective source and issuer identity',
                        'price units and transfer authorization not established; no training permitted']}
    with target.open('xb') as raw, gzip.GzipFile(fileobj=raw, mode='wb', mtime=0) as zipped, \
            io.TextIOWrapper(zipped, encoding='utf8', newline='') as text:
        write_stream(text, metadata, source_clock_rows(flows),
                     (day_matrix(calendar, day, universes[day], bundle['prices'], flows, references, research_at, args.market)
                      for day in dates))
    digest = hashlib.sha256()
    with target.open('rb') as saved:
        for chunk in iter(lambda: saved.read(1024 * 1024), b''):
            digest.update(chunk)
    after = process_io()
    io_delta = {key: after[key] - before[key] for key in before}
    print(json.dumps({'output': str(target), 'sha256': digest.hexdigest(), 'bytes': target.stat().st_size,
                      'decision_days': len(dates), 'source_clock_rows': len(flows),
                      'process_io': io_delta, **metadata}, sort_keys=True))


if __name__ == '__main__':
    main()
