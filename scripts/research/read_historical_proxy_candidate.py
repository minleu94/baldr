"""唯讀驗證單股歷史 C 代理到欄位資格候選的接線。"""
import argparse
from datetime import date, datetime, time
import json
import sqlite3

from ml_module.feature_eligibility import build_feature_eligibility_manifest
from ml_module.pit_interval_qualification import append_intervals, create_research_ledger
from ml_module.research_feature_matrix_qualification import qualify_matrix
from ml_module.research_historical_proxy import FIELDS, TAIPEI, historical_proxy_features
from ml_module.research_historical_proxy_ledger import build_proxy_ledger_candidate
from scripts.research.chip_join_view import joined_rows
from scripts.research.map_historical_chip_lags import CALENDAR, calendar_days, map_day
from scripts.research.probe_join_v27_coverage import OLD, NEW


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--symbol', required=True)
    parser.add_argument('--decision-day', required=True)
    parser.add_argument('--flow-version', required=True)
    parser.add_argument('--credit-version', required=True)
    args = parser.parse_args()
    if len(args.symbol) != 4 or not args.symbol.isascii() or not args.symbol.isdigit():
        raise ValueError('invalid symbol')
    calendar = calendar_days(CALENDAR.read_bytes())
    index = calendar.index(args.decision_day)
    if index < 2:
        raise ValueError('insufficient sessions')
    dates = calendar[index-2:index+1]
    with sqlite3.connect(OLD.as_uri() + '?mode=ro', uri=True) as old, sqlite3.connect(NEW.as_uri() + '?mode=ro', uri=True) as recent:
        for db in (old, recent):
            db.execute('PRAGMA query_only=ON')
        manifest = build_feature_eligibility_manifest(recent, expected_tables=tuple(FIELDS), include_all_user_tables=False)
        ids = {f'{table}.{name}' for table, names in FIELDS.items() for name in names}
        records = [record for record in manifest.records if record.feature_id in ids]
        if {record.feature_id for record in records} != ids:
            raise ValueError('missing eligibility record')
        tables = {table: {(row['date'], row['symbol']): row for row in joined_rows(
            old, recent, table=table, first=dates[0], last=dates[1],
            order='symbol', symbols=[args.symbol])} for table in FIELDS}
    row, = map_day(args.decision_day, (dates[1], dates[0]), {args.symbol}, tables)
    decision = datetime.combine(date.fromisoformat(args.decision_day), time(21, 20), TAIPEI)
    candidate = historical_proxy_features(
        row, decision_at=decision, lag=1, sessions=tuple(date.fromisoformat(d) for d in dates),
        allowed_versions={'institutional_flows': frozenset([args.flow_version]),
                          'credit_transactions': frozenset([args.credit_version])})
    bridge = build_proxy_ledger_candidate(candidate, records)
    with sqlite3.connect(':memory:') as ledger:
        create_research_ledger(ledger)
        append_intervals(ledger, bridge['intervals'])
        result = qualify_matrix(ledger, [bridge['row']], records, require_proxy_evidence=True)
        permissive = qualify_matrix(ledger, [bridge['row']], records)
    print(json.dumps({'symbol': args.symbol, 'decision_at': decision.isoformat(),
                      'source_day': dates[1], 'features': sorted(bridge['row'].values),
                      'excluded': bridge['excluded'],
                      'retrospective_fields': sum(any(x['observed_after_decision'] for x in v)
                                                  for v in candidate['source_evidence'].values()),
                      'intervals': len(bridge['intervals']), 'main': bool(result['main_rows'][0]),
                      'proxy_verified': bool(result['proxy_rows'][0]),
                      'proxy_candidate': bool(permissive['proxy_rows'][0]),
                      'candidate_only': True, 'formal_pit': False, 'training_authorized': False,
                      'limitations': ['input version arguments are caller declarations, not source authentication',
                                      'memory-only ledger and unverified evidence are not training clearance',
                                      'identity, units, license and historical versions remain unverified']},
                     sort_keys=True))


if __name__ == '__main__':
    main()
