"""以固定官方事後原件對帳隔日舊母體的上櫃法人原值。"""
from collections import Counter
from datetime import date, datetime
import hashlib
import json
import sqlite3

from scripts.research.audit_tpex_flow_missing import signed_int
from scripts.research.capture_tpex_20220119_flow import OUT, validate
from scripts.research.chip_join_view import joined_rows
from scripts.research.compare_flow_period_candidates import read_gzip
from scripts.research.probe_join_v27_coverage import OLD, NEW
from scripts.research.run_t86_flow_period import tpex_candidate_source

RECEIPT_SHA = 'd427d8627c129399583784516aa91d553651198601f492431ce9c3f5014f662f'
CANDIDATE = 'output/tasks/p0-ml-research-20261215/t86_period_candidates/tpex-2022-v1.json.gz'
CANDIDATE_SHA = '89fe67e3e26517539d187ed54d73fa923454fd227437cb3793a06f8eb4e97ecc'


def classify(candidate, raw):
    if candidate is None and raw is None:
        return 'both_missing'
    if candidate is None:
        return 'candidate_missing'
    if raw is None:
        return 'official_missing'
    if type(candidate) is not int or type(raw) is not int:
        return 'invalid'
    return 'equal' if candidate == raw else 'different'


def main():
    receipt_raw = (OUT / 'receipt.json').read_bytes()
    if hashlib.sha256(receipt_raw).hexdigest() != RECEIPT_SHA:
        raise ValueError('receipt changed')
    receipt = json.loads(receipt_raw)
    raw = (OUT / 'tpex_20220119.json').read_bytes()
    if hashlib.sha256(raw).hexdigest() != receipt['sha256']:
        raise ValueError('official response changed')
    official = {str(row[0]).strip(): row for row in validate(json.loads(raw.decode('utf-8-sig')))}
    candidate = read_gzip(CANDIDATE, CANDIDATE_SHA)
    matches = [d for d in candidate['days'] if d['decision_at'].startswith('2022-01-20T')]
    if len(matches) != 1 or len(matches[0]['rows']) != matches[0]['universe']:
        raise ValueError('candidate day missing or ambiguous')
    symbols = [row['symbol'] for row in matches[0]['rows']]
    if len(symbols) != len(set(symbols)):
        raise ValueError('duplicate universe symbol')
    decision = datetime.fromisoformat(matches[0]['decision_at'])
    research = datetime.fromisoformat(receipt['observed_at_utc'])
    with sqlite3.connect(OLD.as_uri() + '?mode=ro', uri=True) as old, sqlite3.connect(NEW.as_uri() + '?mode=ro', uri=True) as recent:
        for db in (old, recent):
            db.execute('PRAGMA query_only=ON')
        flows = {row['symbol']: row for row in joined_rows(old, recent, table='institutional_flows',
            first='2022-01-19', last='2022-01-19', order='symbol', symbols=symbols)}
    counts, rows = Counter(), []
    for symbol in symbols:
        flow, reference = flows.get(symbol), official.get(symbol)
        admitted = bool(flow and tpex_candidate_source(flow, date(2022, 1, 19), decision, research))
        if not admitted:
            counts['non_tpex_or_unusable_candidate'] += 1
            continue
        comparisons = {}
        for field, index in (('foreign_investor_net', 10), ('investment_trust_net', 13)):
            value = flow['fields'][field]['value']
            reported = signed_int(reference[index]) if reference else None
            state = classify(value, reported)
            counts[field + ':' + state] += 1
            comparisons[field] = {'candidate': value, 'official': reported, 'status': state}
        source = next(iter(flow['sources'].values()))
        rows.append({'symbol': symbol, 'source_observed_at': source['observed_at'], 'comparisons': comparisons})
    print(json.dumps({'decision_at': decision.isoformat(), 'source_day': '2022-01-19',
        'universe': len(symbols), 'tpex_candidate_symbols': len(rows), 'counts': dict(counts), 'rows': rows,
        'official_sha256': receipt['sha256'], 'receipt_sha256': RECEIPT_SHA, 'candidate_sha256': CANDIDATE_SHA,
        'official_observed_at': receipt['observed_at_utc'], 'candidate_only': True, 'formal_pit': False,
        'training_authorized': False, 'promotion_eligible': False,
        'limitations': ['single source day, retrospective official version', 'no issuer identity or price unit proof',
                        'same raw integers do not establish license, historical version or independently captured first publication']},
        sort_keys=True, separators=(',', ':')))


if __name__ == '__main__':
    main()
