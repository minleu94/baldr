"""以固定 T86 封存交叉核對單股單日投信股數候選。"""
import argparse
import csv
from datetime import date, datetime, time
import gzip
import hashlib
import io
import json
import sqlite3
import zipfile

from ml_module.feature_eligibility import build_feature_eligibility_manifest
from ml_module.research_historical_proxy import TAIPEI, historical_proxy_features
from ml_module.research_historical_proxy_ledger import build_proxy_ledger_candidate
from scripts.research.audit_t86_archived_capture_clocks import BUNDLE, PIN
from scripts.research.chip_join_view import joined_rows
from scripts.research.map_historical_chip_lags import CALENDAR, FIELDS, calendar_days, map_day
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
    if index < 2:
        raise ValueError('missing lag calendar')
    days = calendar[index-2:index+1]
    digest = hashlib.sha256()
    with BUNDLE.open('rb') as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b''):
            digest.update(chunk)
    if digest.hexdigest() != PIN:
        raise ValueError('T86 archive hash mismatch')
    matched = []
    with zipfile.ZipFile(BUNDLE) as archive, archive.open('t86_observed_symbol_source_observations.csv.gz') as packed, \
            gzip.GzipFile(fileobj=packed) as uncompressed, io.TextIOWrapper(uncompressed, encoding='utf-8-sig', newline='') as text:
        for row in csv.DictReader(text):
            if row['symbol'] == args.symbol and row['source_report_date'] == days[1]:
                matched.append(row)
    if len(matched) != 1 or matched[0]['observation_status'] != 'observed':
        raise ValueError('missing or ambiguous archived observation')
    reference = int(matched[0]['investment_trust_net_shares'])
    with sqlite3.connect(OLD.as_uri() + '?mode=ro', uri=True) as old, sqlite3.connect(NEW.as_uri() + '?mode=ro', uri=True) as recent:
        for db in (old, recent):
            db.execute('PRAGMA query_only=ON')
        manifest = build_feature_eligibility_manifest(recent, expected_tables=tuple(FIELDS), include_all_user_tables=False)
        records = [record for record in manifest.records if record.feature_id == 'institutional_flows.investment_trust_net']
        if len(records) != 1:
            raise ValueError('missing field contract')
        tables = {table: {(row['date'], row['symbol']): row for row in joined_rows(
            old, recent, table=table, first=days[0], last=days[1],
            order='symbol', symbols=[args.symbol])} for table in FIELDS}
    mapped, = map_day(args.decision_day, (days[1], days[0]), {args.symbol}, tables)
    decision = datetime.combine(date.fromisoformat(args.decision_day), time(21, 20), TAIPEI)
    candidate = historical_proxy_features(mapped, decision_at=decision, lag=1,
        sessions=tuple(date.fromisoformat(d) for d in days),
        allowed_versions={'institutional_flows': frozenset(['twse-T86.v1']),
                          'credit_transactions': frozenset(['twse-MI_MARGN.v1'])})
    value = candidate['values'].get('investment_trust_net')
    if value is None or value != reference:
        raise ValueError('T86 archive and database values differ')
    def unit_verified(feature, unit, item):
        return (feature == 'institutional_flows.investment_trust_net'
                and unit == 'shares' and item['values'].get('investment_trust_net') == reference)
    bridge = build_proxy_ledger_candidate(candidate, records, unit_verified=unit_verified)
    print(json.dumps({'symbol': args.symbol, 'decision_at': decision.isoformat(), 'source_day': days[1],
                      'unit': 'shares', 'archive_value': reference, 'database_value': str(value),
                      'archive_sha256': PIN, 'candidate_features': sorted(bridge['row'].values),
                      'intervals': len(bridge['intervals']), 'candidate_only': True, 'formal_pit': False,
                      'training_authorized': False, 'promotion_eligible': False,
                      'limitations': ['archived normalized row not original HTTP payload',
                                      'retrospective archive match does not establish historical version or PIT',
                                      'issuer continuity, units beyond selected field and cloud rights unverified']},
                     sort_keys=True))


if __name__ == '__main__':
    main()
