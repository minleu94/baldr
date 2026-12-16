"""核對上櫃法人事後原件與固定母體的雙延遲視窗，不授訓練資格。"""
from collections import Counter
from datetime import date, datetime, timezone
import gzip
import hashlib
import json
from pathlib import Path
import sqlite3
import sys

from scripts.research.audit_tpex_flow_missing import signed_int
from scripts.research.capture_tpex_20220120_window import OUT, PRIOR, PRIOR_SHA, CANDIDATE, PIN, validate
from scripts.research.chip_join_view import joined_rows
from scripts.research.compare_flow_period_candidates import read_gzip
from scripts.research.compare_tpex_20220119_raw import classify
from scripts.research.probe_join_v27_coverage import OLD, NEW
from scripts.research.run_t86_flow_period import tpex_candidate_source
from scripts.research.retry_tpex_20220120_window import RETRY


def window_state(states, width, lag):
    """未取得及缺列保持不明；任何差異不能轉成合格。"""
    selected = states[21 - lag - width + 1:21 - lag + 1]
    if len(selected) != width:
        raise ValueError('invalid window length')
    if all(state == 'equal' for state in selected):
        return 'all_equal'
    return 'different' if 'different' in selected else 'missing_or_unverified'


def main():
    if len(sys.argv) not in (2, 3):
        raise ValueError('original and optional retry manifest SHA required')
    raw_manifest = (OUT / 'manifest.json').read_bytes()
    if hashlib.sha256(raw_manifest).hexdigest() != sys.argv[1]:
        raise ValueError('manifest hash mismatch')
    manifest = json.loads(raw_manifest)
    candidate = read_gzip(CANDIDATE, PIN)
    days = [item for item in candidate['days'] if item['decision_at'].startswith('2022-01-20T')]
    if len(days) != 1 or days[0]['window'] != manifest['window'] or len(manifest['window']) != 21:
        raise ValueError('window mismatch')
    window = manifest['window']
    symbols = [row['symbol'] for row in days[0]['rows']]
    if len(symbols) != days[0]['universe'] or len(symbols) != len(set(symbols)):
        raise ValueError('invalid universe')
    records = {item['day']: item for item in manifest['results']}
    if len(records) != 21 or set(records) != set(window):
        raise ValueError('source manifest dates mismatch')
    retry_records = {}
    if len(sys.argv) == 3:
        retry_raw = (RETRY / 'manifest.json').read_bytes()
        if hashlib.sha256(retry_raw).hexdigest() != sys.argv[2]:
            raise ValueError('retry manifest hash mismatch')
        retry = json.loads(retry_raw)
        if retry.get('original_manifest_sha256') != sys.argv[1]:
            raise ValueError('retry manifest parent mismatch')
        retry_records = {item['day']: item for item in retry['results']}
        if (len(retry_records) != len(retry['results']) or
                set(retry_records) != {day for day, item in records.items() if item['status'] == 'failed'}):
            raise ValueError('retry scope mismatch')
    references = {}
    for day in window:
        item = records[day]
        source_root = OUT
        if item['status'] == 'failed' and day in retry_records:
            item = retry_records[day]
            source_root = RETRY
        if item['status'] == 'failed':
            continue
        if item['status'] == 'reused' and day == '2022-01-19':
            raw = (PRIOR / 'tpex_20220119.json').read_bytes()
            if item['raw_sha256'] != PRIOR_SHA:
                raise ValueError('prior hash mismatch')
        elif item['status'] == 'captured':
            path = source_root / (day + '.json.gz')
            compressed = path.read_bytes()
            if hashlib.sha256(compressed).hexdigest() != item['compressed_sha256']:
                raise ValueError('compressed source mismatch')
            raw = gzip.decompress(compressed)
        else:
            raise ValueError('invalid source status')
        if hashlib.sha256(raw).hexdigest() != item['raw_sha256']:
            raise ValueError('raw source mismatch')
        observed = datetime.fromisoformat(item['observed_at_utc'])
        if observed.utcoffset() is None or observed > datetime.now(timezone.utc):
            raise ValueError('invalid source clock')
        rows = validate(json.loads(raw.decode('utf-8-sig')), day)
        references[day] = {str(row[0]).strip(): row for row in rows}
    decision = datetime.fromisoformat(days[0]['decision_at'])
    research = datetime.now(timezone.utc)
    with sqlite3.connect(OLD.as_uri() + '?mode=ro', uri=True) as old, sqlite3.connect(NEW.as_uri() + '?mode=ro', uri=True) as recent:
        for db in (old, recent):
            db.execute('PRAGMA query_only=ON')
        flows = {(row['symbol'], row['date']): row for row in joined_rows(old, recent,
            table='institutional_flows', first=window[0], last=window[-1], order='symbol', symbols=symbols)}
    counts, results = Counter(), []
    for symbol in symbols:
        states = {'foreign': [], 'trust': []}
        for day in window:
            flow, table = flows.get((symbol, day)), references.get(day)
            eligible = bool(flow and tpex_candidate_source(flow, date.fromisoformat(day), decision, research))
            official = table.get(symbol) if table is not None else None
            for actor, field, index in (('foreign', 'foreign_investor_net', 10),
                                         ('trust', 'investment_trust_net', 13)):
                value = flow['fields'][field]['value'] if eligible else None
                reported = signed_int(official[index]) if official else None
                state = classify(value, reported) if table is not None else 'source_unavailable'
                states[actor].append(state)
                counts[f'cell:{actor}:{state}'] += 1
        summary = {}
        for actor in states:
            for lag in (1, 2):
                for width in (5, 20):
                    key = f'{actor}:T-{lag}:{width}'
                    state = window_state(states[actor], width, lag)
                    counts[f'window:{key}:{state}'] += 1
                    summary[key] = state
        results.append({'symbol': symbol, 'states': states, 'windows': summary})
    print(json.dumps({'decision_at': days[0]['decision_at'], 'window': window, 'universe': len(symbols),
        'source_days_present': len(references), 'counts': dict(counts), 'rows': results,
        'manifest_sha256': sys.argv[1], 'retry_manifest_sha256': sys.argv[2] if len(sys.argv) == 3 else None,
        'candidate_sha256': PIN, 'candidate_only': True,
        'formal_pit': False, 'training_authorized': False, 'promotion_eligible': False,
        'limitations': ['retrospective source versions and common provider may not be independent',
                        'no issuer continuity, historic first version or price unit proof',
                        'no source licensing or cloud training authorization']}, sort_keys=True, separators=(',', ':')))


if __name__ == '__main__':
    main()
