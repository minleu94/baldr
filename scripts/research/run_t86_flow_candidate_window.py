"""用固定封存與歷史庫計算單股事後法人因子候選。"""
import argparse
import csv
from datetime import date, datetime, time
from decimal import Decimal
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


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--symbol', required=True)
    parser.add_argument('--decision-day', required=True)
    args = parser.parse_args()
    if len(args.symbol) != 4 or not args.symbol.isascii() or not args.symbol.isdigit():
        raise ValueError('invalid symbol')
    calendar = calendar_days(CALENDAR.read_bytes())
    index = calendar.index(args.decision_day)
    if index < 20:
        raise ValueError('insufficient window')
    days = calendar[index-20:index]
    digest = hashlib.sha256()
    with BUNDLE.open('rb') as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b''):
            digest.update(chunk)
    if digest.hexdigest() != PIN:
        raise ValueError('T86 archive hash mismatch')
    reference = {}
    with zipfile.ZipFile(BUNDLE) as archive, archive.open('t86_observed_symbol_source_observations.csv.gz') as packed, \
            gzip.GzipFile(fileobj=packed) as uncompressed, io.TextIOWrapper(uncompressed, encoding='utf-8-sig', newline='') as text:
        for row in csv.DictReader(text):
            day = row['source_report_date']
            if row['symbol'] == args.symbol and day in days:
                if day in reference or row['observation_status'] != 'observed':
                    raise ValueError('duplicate or invalid reference')
                reference[day] = {'foreign': foreign_reference(row),
                                  'trust': int(row['investment_trust_net_shares'])}
    prices = read_pinned(DATA / 'top300_rich_ohlcv_2017_202611.json.gz', PINS['prices'])['prices'].get(args.symbol, {})
    with sqlite3.connect(OLD.as_uri() + '?mode=ro', uri=True) as old, sqlite3.connect(NEW.as_uri() + '?mode=ro', uri=True) as recent:
        for db in (old, recent):
            db.execute('PRAGMA query_only=ON')
        flows = {row['date']: row for row in joined_rows(old, recent, table='institutional_flows',
                 first=days[0], last=days[-1], order='symbol', symbols=[args.symbol])}
    rows, checks = {}, {}
    for day in days:
        flow, bar = flows.get(day), prices.get(day)
        if not flow or not bar or len(bar) < 6:
            checks[day] = {'status': 'missing_data'}
            continue
        vals = flow['fields']
        refs = reference.get(day, {})
        foreign = vals['foreign_investor_net']['value']
        trust = vals['investment_trust_net']['value']
        check = {actor: (type(value) is int and refs.get(actor) == value
                         and vals[field]['status'] in ('single_source', 'equal'))
                 for actor, value, field in (('foreign', foreign, 'foreign_investor_net'),
                                             ('trust', trust, 'investment_trust_net'))}
        day_date = date.fromisoformat(day)
        rows[day_date] = {'symbol': args.symbol, 'source_day': day_date,
                          'foreign_net_shares': foreign, 'trust_net_shares': trust,
                          'close': Decimal(str(bar[3]).replace(',', '')),
                          'amount': Decimal(str(bar[5]).replace(',', ''))}
        checks[day] = {'status': 'candidate', **check,
                       'observed_at': {name: source['observed_at'] for name, source in flow['sources'].items()}}
    def verify_candidate(row, actor, decision):
        return checks[row['source_day'].isoformat()].get(actor) is True
    decision = datetime.combine(date.fromisoformat(args.decision_day), time(21, 20), TAIPEI)
    result = flow_factors_proxy(symbol=args.symbol, decision_at=decision,
        sessions=tuple(date.fromisoformat(d) for d in calendar[index-20:index+1]),
        lag=1, rows=rows, verify_row=verify_candidate, evidence_mode='candidate')
    print(json.dumps({'symbol': args.symbol, 'decision_at': decision.isoformat(), 'window': days,
                      'per_day': checks, 'values': {k: str(v) for k, v in result['values'].items()},
                      'excluded': result['excluded'], 'archive_sha256': PIN, 'prices_sha256': PINS['prices'],
                      'candidate_only': True, 'formal_pit': False, 'training_authorized': False,
                      'promotion_eligible': False,
                      'limitations': ['T86 normalized archive and price bundle are retrospective',
                                      'price units and issuer continuity not independently verified',
                                      'values may be revised after historical decision',
                                      'exploration only, not an eligible training dataset']}, sort_keys=True))


if __name__ == '__main__':
    main()
