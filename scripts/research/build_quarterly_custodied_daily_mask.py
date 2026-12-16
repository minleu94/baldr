"""重用固定保管索引，建立 21 個所供交易日的季報代理覆蓋候選。"""
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
import hashlib
import json
import sqlite3
from types import SimpleNamespace

from ml_module.pit_interval_qualification import QualificationInterval, append_intervals, create_research_ledger
from ml_module.research_feature_matrix_qualification import FeatureRow, qualify_matrix
from ml_module.research_pit_coverage import coverage_from_matrix
from scripts.research.build_quarterly_custodied_sensitivity import CUSTODY, CUSTODY_SHA, NAMES
from scripts.research.colab_shards import sessions, PIN as CALENDAR_SHA
from scripts.research.historical_issuer_crosswalk import ROOT

BASE = ROOT / 'output/tasks/p0-ml-research-20261215'
SENSITIVITY_SHA = '25e3eb75c4f2bb9dd7b68038c1c1c34f1cb053b7692663d649e0df1ef9238ddf'
TAIPEI = timezone(timedelta(hours=8))


def build(custody, prior, days):
    """固定同一季度及已取得的索引內容；不把此固定子集視為全市場。"""
    if (custody['schema'] != 'baldr.p0.quarterly-custody-index.v1'
            or prior['schema'] != 'baldr.p0.quarterly-custodied-sensitivity.v1'
            or prior['custody_sha256'] != CUSTODY_SHA
            or any(doc['formal_pit'] is not False or doc['promotion_eligible'] is not False for doc in (custody, prior))
            or prior['training_upload_eligible'] is not False):
        raise ValueError('invalid source scope')
    known = datetime.fromisoformat(custody['index_known_at'])
    if known.utcoffset() is None or not days or days != sorted(set(days)):
        raise ValueError('invalid custody clock or calendar')
    earliest = known.astimezone(TAIPEI).date() + timedelta(days=1)
    if days[0] < earliest or any((day.year, (day.month - 1)//3) != (days[0].year, (days[0].month - 1)//3)
                                for day in days):
        raise ValueError('outside fixed availability or quarter')
    source_days = {item['decision']: item for item in prior['scenarios']}
    first, last = source_days[days[0].isoformat()], source_days[days[-1].isoformat()]
    original = {row['symbol']: row for row in first['rows']}
    final = {row['symbol']: row for row in last['rows']}
    if len(original) != 117 or len(final) != 117 or original != final:
        raise ValueError('fixed endpoints differ')
    custody_symbols = {item['symbol']: item for item in custody['symbols']}
    if set(original) != set(custody_symbols):
        raise ValueError('custody identity mismatch')
    for item in custody_symbols.values():
        if datetime.fromisoformat(item['latest_official_upload']) > known:
            raise ValueError('index contains later source')
    intervals, feature_rows = [], []
    for symbol, row in sorted(original.items()):
        values = {'quarter.' + name: Decimal(value) for name, value in row['values'].items()}
        for name in NAMES:
            feature = 'quarter.' + name
            tier = 'C' if name in row['values'] and row['reason'] is None else 'D'
            intervals.append(QualificationInterval(symbol, feature, days[0], days[-1], tier,
                                                   'sha256:' + CUSTODY_SHA, 'retrospective_custody_candidate'))
        feature_rows.extend(FeatureRow(day, symbol, values) for day in days)
    records = [SimpleNamespace(feature_id='quarter.' + name, is_numeric_feature=True,
                               formal_training_eligible=False) for name in NAMES]
    with sqlite3.connect(':memory:') as db:
        create_research_ledger(db)
        append_intervals(db, intervals)
        matrix = qualify_matrix(db, feature_rows, records, require_proxy_evidence=True,
                                evidence_verified=lambda item, day: item.evidence_id == 'sha256:' + CUSTODY_SHA
                                and day >= earliest)
    if matrix['main_rows'].any() or matrix['formal_rows'].any():
        raise ValueError('proxy entered main or formal scope')
    expected = {day: sorted(original) for day in days}
    coverage = coverage_from_matrix(matrix, mode='proxy_sensitivity', sessions=days,
                                    expected_universe=expected, expected_features=matrix['features'])
    daily = [{'day': day.isoformat(), 'candidate_symbols': len(original),
              'complete_proxy_candidates': sum(bool(matrix['proxy_rows'][i]) for i, (d, _) in enumerate(matrix['identities']) if d == day)}
             for day in days]
    rows = [{'day': day.isoformat(), 'symbol': symbol, 'bits_uint8': matrix['bits'][i].tolist()}
            for i, (day, symbol) in enumerate(matrix['identities'])]
    return {'schema': 'baldr.p0.quarterly-custodied-daily-mask.v1', 'rows': rows, 'daily': daily,
            'features': matrix['features'], 'earliest_candidate_day': earliest.isoformat(),
            'fixed_scope_cliff_status': coverage['gate_status'],
            'fixed_scope_joint_cliff_status': coverage['joint_rows']['gate_status'],
            'candidate_only': True, 'formal_pit': False, 'promotion_eligible': False,
            'training_upload_eligible': False,
            'limitations': ['fixed 117-symbol evidence index is not the historical market universe',
                            'calendar is supplied, not independently proven complete',
                            'constant indexed values assume no newer filing or revision was added to this fixed index',
                            'local custody receipts are not independent timestamp witnesses; later PDF hash audit is retrospective',
                            'values were not independently reparsed from every PDF; identity and source license are unverified',
                            'cliff status is only for this declared sensitivity scope, never authorization to train or upload']}


def main():
    custody_raw = CUSTODY.read_bytes()
    prior_raw = (BASE / 'quarterly_custodied_sensitivity_v1.json').read_bytes()
    if hashlib.sha256(custody_raw).hexdigest() != CUSTODY_SHA or hashlib.sha256(prior_raw).hexdigest() != SENSITIVITY_SHA:
        raise ValueError('source hash mismatch')
    days = [date.fromisoformat(day) for day in sessions(date(2026, 11, 16), date(2026, 12, 14))]
    if len(days) != 21:
        raise ValueError('unexpected supplied calendar size')
    result = build(json.loads(custody_raw), json.loads(prior_raw), days)
    result.update({'custody_sha256': CUSTODY_SHA, 'sensitivity_sha256': SENSITIVITY_SHA,
                   'calendar_sha256': CALENDAR_SHA})
    payload = (json.dumps(result, ensure_ascii=True, sort_keys=True, separators=(',', ':')) + '\n').encode()
    target = BASE / 'quarterly_custodied_daily_mask_v1.json'
    with target.open('xb') as stream:
        stream.write(payload)
    if target.read_bytes() != payload:
        raise ValueError('readback mismatch')
    print(json.dumps({'days': len(days), 'rows': len(result['rows']), 'first': result['daily'][0],
                      'last': result['daily'][-1], 'cliff_status': result['fixed_scope_cliff_status'],
                      'joint_cliff_status': result['fixed_scope_joint_cliff_status'],
                      'sha256': hashlib.sha256(payload).hexdigest(), 'bytes': len(payload)}))


if __name__ == '__main__':
    main()
