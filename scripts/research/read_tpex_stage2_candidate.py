"""以 V27 原欄位讀取函式檢查事後上櫃候選，不執行模型。"""
import argparse
from collections import Counter
from datetime import datetime, timedelta, timezone
import hashlib
import importlib.util
import json
import math
import sys

from scripts.research.read_tpex_v27_proxy_features import NAMES, ROOT, read
from scripts.research.run_v27_trees import SOURCES, STAGE


def load_stage2():
    folder = STAGE / 'src'
    for name, expected in SOURCES.items():
        if hashlib.sha256((folder / name).read_bytes()).hexdigest() != expected:
            raise ValueError('stage2 source hash mismatch')
    sys.path.insert(0, str(folder))
    spec = importlib.util.spec_from_file_location('baldr_p0_fixed_stage2', folder / 'stage2_features.py')
    if spec is None or spec.loader is None:
        raise ValueError('cannot load fixed stage2')
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    if len(module.CHIP_NAMES) != len(NAMES) or set(module.CHIP_NAMES) != set(NAMES):
        raise ValueError('feature contract mismatch')
    return module


def stage2_rows(source, *, decision_at, observed_factor, feature_names=NAMES):
    """同時要求含時區的封存可用時鐘及 stage2 原欄位日期規則。"""
    if (decision_at.utcoffset() is None or source['artifact_available_at'] > decision_at
            or source['formal_pit'] is not False or source['promotion_eligible'] is not False):
        raise ValueError('artifact not available for decision')
    if len(feature_names) != len(NAMES) or set(feature_names) != set(NAMES):
        raise ValueError('feature contract mismatch')
    taipei = timezone(timedelta(hours=8))
    day = decision_at.astimezone(taipei).date().isoformat()
    available_day = source['artifact_available_at'].astimezone(taipei).date().isoformat()
    rows = []
    for item in source['rows']:
        if any(name not in NAMES for name in item['values']):
            raise ValueError('unexpected feature')
        stage2_row = {'values': item['values'], 'available_dates': {name: available_day for name in item['values']}}
        values = [observed_factor(stage2_row, name, day) for name in feature_names]
        rows.append({'symbol': item['symbol'],
                     'present': [math.isfinite(value) for value in values],
                     'values': [str(item['values'][name]) if math.isfinite(value) else None
                                for name, value in zip(feature_names, values, strict=True)],
                     'input_series_sha256': item.get('input_series_sha256')})
    return rows


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--version', choices=('v1', 'v2'), default='v2')
    parser.add_argument('--rows', action='store_true', help='輸出逐股候選原值與來源指紋')
    args = parser.parse_args()
    now = datetime.now(timezone.utc)
    source = read(asof=now, version=args.version)
    stage2 = load_stage2()
    rows = stage2_rows(source, decision_at=now, observed_factor=stage2._observed_factor,
                       feature_names=stage2.CHIP_NAMES)
    counts = Counter()
    for row in rows:
        counts['all_eight'] += all(row['present'])
        for name, present in zip(stage2.CHIP_NAMES, row['present'], strict=True):
            counts[name] += present
    print(json.dumps({'actual_read_at': now.isoformat(), 'source_report_date': source['report_date'],
                      'artifact_available_at': source['artifact_available_at'].isoformat(),
                      'source_sha256': source['data_sha256'], 'rows': len(rows), 'counts': dict(counts),
                      'feature_order': list(stage2.CHIP_NAMES),
                      'candidates': rows if args.rows else None,
                      'candidate_only': True, 'formal_pit': False, 'training_authorized': False,
                      'promotion_eligible': False, 'limitations': [
                          'source is retrospective and was unavailable on its report date',
                          'this only exercises V27 observed_factor, not build_dataset or worker',
                          'identity, units, price and trading universe not verified']}, sort_keys=True))


if __name__ == '__main__':
    main()
