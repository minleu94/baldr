"""將實際候選接到現有逐格資格介面，未驗身分／單位時維持 D。"""
from datetime import datetime, timezone, timedelta
from types import SimpleNamespace
import argparse
import hashlib
import json
import sqlite3

from ml_module.pit_interval_qualification import QualificationInterval, append_intervals, create_research_ledger
from ml_module.research_feature_matrix_qualification import FeatureRow, qualify_matrix
from scripts.research.read_tpex_v27_proxy_features import NAMES, ROOT, read


def main():
    parser = argparse.ArgumentParser(description='對固定版本的 V27 事後候選建立資格遮罩')
    parser.add_argument('--version', choices=('v1', 'v2'), default='v1')
    args = parser.parse_args()
    source = read(asof=datetime.now(timezone.utc), version=args.version)
    data_sha = source['data_sha256']
    available_at = source['artifact_available_at']
    day = available_at.astimezone(timezone(timedelta(hours=8))).date()
    records = [SimpleNamespace(feature_id='research_v27.' + name,
                               is_numeric_feature=True, formal_training_eligible=False) for name in NAMES]
    rows, intervals = [], []
    for item in source['rows']:
        values = {'research_v27.' + name: value for name, value in item['values'].items()}
        rows.append(FeatureRow(day, item['symbol'], values))
        for name in values:
            intervals.append(QualificationInterval(item['symbol'], name, day, day, 'D', 'sha256:' + data_sha,
                                                    'identity_and_unit_unverified'))
    with sqlite3.connect(':memory:') as db:
        create_research_ledger(db)
        append_intervals(db, intervals)
        matrix = qualify_matrix(db, rows, records)
    if matrix['bits'].any() or matrix['formal_rows'].any() or matrix['main_rows'].any() or matrix['proxy_rows'].any():
        raise ValueError('unverified source unexpectedly eligible')
    doc = {'schema': 'baldr.p0.tpex-v27-proxy-qualification.' + args.version, 'source_sha256': data_sha,
           'source_report_date': source['report_date'], 'artifact_available_at': available_at.isoformat(),
           'qualification_date': day.isoformat(), 'features': matrix['features'],
           'rows': [{'symbol': item['symbol'], 'bits_uint8': matrix['bits'][i].tolist(),
                     'reasons': matrix['reasons'][i]} for i, item in enumerate(source['rows'])],
           'counts': {'candidates': len(rows), 'present_cells': len(intervals), 'formal_rows': 0,
                      'main_rows': 0, 'proxy_rows': 0},
           'candidate_only': True, 'formal_pit': False, 'promotion_eligible': False,
           'limitations': ['D for identity and unit unverified, not a complete market universe',
                           'artifact generation clock is not historical availability',
                           'not a complete PIT coverage audit or proof of candidate identity']}
    payload = (json.dumps(doc, sort_keys=True, ensure_ascii=True, separators=(',', ':')) + '\n').encode()
    target = ROOT / f'output/tasks/p0-ml-research-20261215/tpex_v27_proxy_qualification_{args.version}.json'
    with target.open('xb') as stream:
        stream.write(payload)
    if target.read_bytes() != payload:
        raise ValueError('readback mismatch')
    print(json.dumps({'counts': doc['counts'], 'sha256': hashlib.sha256(payload).hexdigest(),
                      'bytes': len(payload), 'artifact_available_at': available_at.isoformat()}))


if __name__ == '__main__':
    main()
