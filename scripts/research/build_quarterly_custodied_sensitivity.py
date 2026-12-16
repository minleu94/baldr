"""依索引保管時鐘重建季報逐股代理；不建立主模型訓練集。"""
from collections import Counter
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
import hashlib
import json
import sqlite3
from types import SimpleNamespace

from ml_module.pit_interval_qualification import QualificationInterval, append_intervals, create_research_ledger
from ml_module.research_feature_matrix_qualification import FeatureRow, qualify_matrix
from scripts.research.build_quarterly_custody_index import INDEX
from scripts.research.probe_quarterly_matrix import NAMES, select_values
from scripts.research.read_quarterly_evidence import PIN, read_asof_many
from scripts.research.historical_issuer_crosswalk import ROOT

BASE = ROOT / 'output/tasks/p0-ml-research-20261215'
CUSTODY = BASE / 'quarterly_custody_index_v1.json'
CUSTODY_SHA = 'de294df0d6a7a158ab6c3cbec274b7fa6211d6a53bf221ae82d9e96df4713f52'
TAIPEI = timezone(timedelta(hours=8))


def eligible_date(index_known_at, decision):
    """日期介面保守延至取得後下一個台北日，不聲稱完整交易日曆。"""
    if index_known_at.utcoffset() is None or type(decision) is not date:
        raise ValueError('invalid observation clock')
    return decision >= index_known_at.astimezone(TAIPEI).date() + timedelta(days=1)


def evaluate(custody, decision):
    known = datetime.fromisoformat(custody['index_known_at'])
    symbols = [r['symbol'] for r in custody['symbols']]
    if len(symbols) != 117 or len(set(symbols)) != len(symbols):
        raise ValueError('invalid custody symbols')
    if not eligible_date(known, decision):
        return {'decision': decision.isoformat(), 'symbols': len(symbols), 'rows': [],
                'counts': {'not_yet_available': len(symbols), 'proxy_complete_rows': 0,
                           'main_rows': 0, 'formal_rows': 0}}
    batch = read_asof_many(INDEX, decision, symbols, retrospective_assumption=True)
    custody_by_symbol = {r['symbol']: r for r in custody['symbols']}
    feature_rows, intervals, output = [], [], []
    earliest_day = known.astimezone(TAIPEI).date() + timedelta(days=1)
    for symbol in symbols:
        rows = batch[symbol]
        if len(rows) != custody_by_symbol[symbol]['indexed_rows']:
            raise ValueError('index rows not all available or custody differs')
        # 既有完整稽核核對全部所引用原件雜湊；不聲稱逐筆數值已獨立解析。
        for row in rows:
            row['proof_verified'] = True
            row['available_date'] = max(date.fromisoformat(row['available_date']), earliest_day).isoformat()
        period, age, values, error = select_values(rows, decision)
        values = {name: Decimal(value) for name, value in values.items()}
        feature_rows.append(FeatureRow(decision, symbol, {'quarter.' + k: v for k, v in values.items()}))
        for name in NAMES:
            intervals.append(QualificationInterval(symbol, 'quarter.' + name, decision, decision,
                'C' if name in values and error is None else 'D', 'sha256:' + CUSTODY_SHA,
                'custodied_retrospective_proxy' if name in values and error is None else (error or 'missing_factor')))
        output.append({'symbol': symbol, 'latest_indexed_period': period, 'quarter_age': age,
                       'values': {name: str(value) for name, value in values.items()},
                       'reason': error, 'identity_and_latest_filing_unverified': True})
    with sqlite3.connect(':memory:') as db:
        create_research_ledger(db)
        append_intervals(db, intervals)
        records = [SimpleNamespace(feature_id='quarter.' + name, is_numeric_feature=True,
                                   formal_training_eligible=False) for name in NAMES]
        matrix = qualify_matrix(db, feature_rows, records)
    if matrix['formal_rows'].any() or matrix['main_rows'].any():
        raise ValueError('proxy cannot enter main or formal rows')
    counts = {'not_yet_available': 0, 'proxy_complete_rows': int(matrix['proxy_rows'].sum()),
              'main_rows': int(matrix['main_rows'].sum()), 'formal_rows': int(matrix['formal_rows'].sum()),
              'any_factor': sum(bool(row['values']) for row in output)}
    return {'decision': decision.isoformat(), 'symbols': len(symbols), 'rows': output, 'counts': counts,
            'latest_indexed_periods': dict(Counter(r['latest_indexed_period'] or 'unknown' for r in output))}


def main():
    raw = CUSTODY.read_bytes()
    if hashlib.sha256(raw).hexdigest() != CUSTODY_SHA:
        raise ValueError('custody index hash mismatch')
    custody = json.loads(raw)
    if (custody['schema'] != 'baldr.p0.quarterly-custody-index.v1' or custody['index_sha256'] != PIN
            or custody['formal_pit'] is not False or custody['promotion_eligible'] is not False):
        raise ValueError('custody scope mismatch')
    scenarios = [evaluate(custody, date.fromisoformat(day)) for day in ('2026-10-05', '2026-11-16', '2026-12-14')]
    doc = {'schema': 'baldr.p0.quarterly-custodied-sensitivity.v1', 'scenarios': scenarios,
           'custody_sha256': CUSTODY_SHA, 'index_sha256': PIN, 'index_known_at': custody['index_known_at'],
           'files_last_hash_verified_at': custody['files_last_hash_verified_at'],
           'candidate_only': True, 'formal_pit': False, 'promotion_eligible': False,
           'training_upload_eligible': False,
           'limitations': ['C is an isolated sensitivity feature, never main or formal training',
                           'index may omit newer filings, revisions or issuers; no universe completeness',
                           'PDF hashes verified but normalized values not independently reparsed for every row',
                           'capture ledgers are local and not independently timestamped',
                           'date-only lower bound is conservative and does not verify a market calendar']}
    payload = (json.dumps(doc, ensure_ascii=True, sort_keys=True, separators=(',', ':')) + '\n').encode()
    target = BASE / 'quarterly_custodied_sensitivity_v1.json'
    with target.open('xb') as stream:
        stream.write(payload)
    if target.read_bytes() != payload:
        raise ValueError('readback mismatch')
    print(json.dumps({'scenarios': [{'decision': s['decision'], 'counts': s['counts']} for s in scenarios],
                      'sha256': hashlib.sha256(payload).hexdigest(), 'bytes': len(payload),
                      'training_upload_eligible': False}))


if __name__ == '__main__':
    main()
