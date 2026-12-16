"""固定 Top-300 同日母體的雙延遲、事後法人因子候選。"""
import argparse
from collections import Counter
import csv
from datetime import date, datetime, time, timedelta, timezone
from decimal import Decimal, InvalidOperation
import gzip
import hashlib
import io
import json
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


def source_allowed(flow, source_day, decision, research_at):
    if len(flow['sources']) != 1:
        return False
    source = next(iter(flow['sources'].values()))
    try:
        observed = datetime.fromisoformat(source['observed_at'])
        available = source.get('available_date')
        return (source['source_version'] == 'twse-T86.v1'
                and source['quality'] in ('degraded', 'accepted', 'good', 'verified')
                and observed.utcoffset() is not None and research_at.utcoffset() is not None
                and observed <= research_at and observed.astimezone(TAIPEI).date() >= source_day
                and (not available or datetime.combine(date.fromisoformat(available) + timedelta(days=1),
                                                        time.min, TAIPEI) <= decision))
    except (KeyError, TypeError, ValueError):
        return False


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--decision-day', required=True)
    args = parser.parse_args()
    calendar = calendar_days(CALENDAR.read_bytes())
    idx = calendar.index(args.decision_day)
    if idx < 21:
        raise ValueError('insufficient calendar')
    days = calendar[idx-21:idx]
    decision = datetime.combine(date.fromisoformat(args.decision_day), time(21, 20), TAIPEI)
    research_at = datetime.now(timezone.utc)
    bundle = read_pinned(DATA / 'top300_rich_ohlcv_2017_202611.json.gz', PINS['prices'])
    symbols = bundle['top300_by_day'][args.decision_day]
    if len(symbols) != len(set(symbols)) or not symbols:
        raise ValueError('invalid decision universe')
    symbols = [str(symbol) for symbol in symbols]
    symbol_set, day_set = set(symbols), set(days)
    digest = hashlib.sha256()
    with BUNDLE.open('rb') as source:
        for chunk in iter(lambda: source.read(1024 * 1024), b''):
            digest.update(chunk)
    if digest.hexdigest() != PIN:
        raise ValueError('T86 archive hash mismatch')
    references = {}
    with zipfile.ZipFile(BUNDLE) as archive, archive.open('t86_observed_symbol_source_observations.csv.gz') as packed, \
            gzip.GzipFile(fileobj=packed) as uncompressed, io.TextIOWrapper(uncompressed, encoding='utf-8-sig', newline='') as text:
        for row in csv.DictReader(text):
            key = (row['symbol'], row['source_report_date'])
            if key[0] in symbol_set and key[1] in day_set:
                if key in references or row['observation_status'] != 'observed':
                    raise ValueError('duplicate or invalid T86 row')
                raw = row['investment_trust_net_shares']
                references[key] = {'foreign': foreign_reference(row),
                                   'trust': int(raw) if raw else None}
    with sqlite3.connect(OLD.as_uri() + '?mode=ro', uri=True) as old, sqlite3.connect(NEW.as_uri() + '?mode=ro', uri=True) as recent:
        for db in (old, recent):
            db.execute('PRAGMA query_only=ON')
        flows = {(row['symbol'], row['date']): row for row in joined_rows(
            old, recent, table='institutional_flows', first=days[0], last=days[-1],
            order='symbol', symbols=symbols)}
    counts = {str(lag): Counter() for lag in (1, 2)}
    outputs = []
    for symbol in symbols:
        rows, checks = {}, {}
        for day in days:
            flow, bar = flows.get((symbol, day)), bundle['prices'].get(symbol, {}).get(day)
            if not flow or not bar or len(bar) < 6:
                continue
            try:
                close = Decimal(str(bar[3]).replace(',', ''))
                amount = Decimal(str(bar[5]).replace(',', ''))
            except InvalidOperation:
                continue
            values, ref = flow['fields'], references.get((symbol, day), {})
            source_day = date.fromisoformat(day)
            checks[source_day] = {actor: (source_allowed(flow, source_day, decision, research_at)
                and type(values[field]['value']) is int and values[field]['value'] == ref.get(actor)
                and values[field]['status'] in ('single_source', 'equal'))
                for actor, field in (('foreign', 'foreign_investor_net'),
                                     ('trust', 'investment_trust_net'))}
            rows[source_day] = {'symbol': symbol, 'source_day': source_day,
                'foreign_net_shares': values['foreign_investor_net']['value'],
                'trust_net_shares': values['investment_trust_net']['value'],
                'close': close, 'amount': amount}
        item = {'symbol': symbol, 'lags': {}}
        for lag in (1, 2):
            def verify_candidate(row, actor, when):
                return checks.get(row['source_day'], {}).get(actor) is True
            result = flow_factors_proxy(symbol=symbol, decision_at=decision,
                sessions=tuple(date.fromisoformat(day) for day in calendar[idx-21:idx+1]),
                lag=lag, rows=rows, verify_row=verify_candidate, evidence_mode='candidate')
            counts[str(lag)]['universe'] += 1
            for name in result['values']:
                counts[str(lag)]['present:' + name] += 1
            for name, reason in result['excluded'].items():
                counts[str(lag)][f'excluded:{name}:{reason}'] += 1
            item['lags'][str(lag)] = {'values': {k: str(v) for k, v in result['values'].items()},
                                      'excluded': result['excluded']}
        outputs.append(item)
    print(json.dumps({'decision_at': decision.isoformat(), 'research_at': research_at.isoformat(), 'universe': len(symbols),
                      'window': days, 'counts': {lag: dict(v) for lag, v in counts.items()},
                      'rows': outputs, 'archive_sha256': PIN, 'prices_sha256': PINS['prices'],
                      'candidate_only': True, 'formal_pit': False, 'training_authorized': False,
                      'promotion_eligible': False, 'limitations': ['only T86 archive evidence, OTC not established',
                      'retrospective archive, historical versions and issuer identities not proven',
                      'price units and transfer authorization not established; no training permitted']},
                     sort_keys=True))


if __name__ == '__main__':
    main()
