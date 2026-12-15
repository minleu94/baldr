"""核對暖機實驗產物及登錄，並與調整價基準做描述性比較。"""
from __future__ import annotations

from collections import Counter
from decimal import Decimal
import gzip
import hashlib
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
BASE = ROOT / 'output/tasks/colab-adjusted-v27-20261215/evidence/registry-live-20261215'
WARM = ROOT / 'output/tasks/colab-warmup-v27-20261215/evidence/warmup-live-20261215'
REGISTRY = ROOT / 'output/tasks/p0-ml-research-20261215/master_trial_registry_v2.jsonl'
SESSION = 'baldr-v27-e4aa07fc79'


def top_overlap(old: list[str], new: list[str]) -> int:
    if len(old) != 10 or len(new) != 10 or len(set(old)) != 10 or len(set(new)) != 10:
        raise ValueError('top ten must contain ten unique symbols')
    return len(set(old) & set(new))


def read_checked(folder: Path) -> tuple[dict, dict]:
    pins = json.loads((folder / 'hashes.json').read_text(encoding='utf-8'))
    expected = {'report.json.gz', 'hgb_full.joblib', 'hgb_combined.joblib',
                'lgbm_full.joblib', 'lgbm_combined.joblib'}
    if set(pins['outputs']) != expected:
        raise ValueError('unexpected artifact set')
    for name, digest in pins['outputs'].items():
        if hashlib.sha256((folder / name).read_bytes()).hexdigest() != digest:
            raise ValueError('artifact digest mismatch')
    with gzip.open(folder / 'report.json.gz', 'rt', encoding='utf-8') as f:
        report = json.load(f)
    if (report.get('candidate_only') is not True or report.get('formal_pit') is not False
            or report.get('promotion_eligible') is not False):
        raise ValueError('report governance mismatch')
    return pins, report


def main() -> None:
    baseline_pins, baseline = read_checked(BASE)
    warm_pins, warm = read_checked(WARM)
    base_inputs = {k: v for k, v in baseline_pins['inputs'].items() if k.startswith('data/')}
    warm_inputs = {k: v for k, v in warm_pins['inputs'].items() if k.startswith('data/')}
    if base_inputs != warm_inputs or baseline['features'] != warm['features'] or baseline['profiles'] != warm['profiles']:
        raise ValueError('baseline data or feature schema mismatch')
    counts: Counter = Counter()
    with REGISTRY.open(encoding='utf-8') as f:
        for line in f:
            record = json.loads(line)
            if record.get('run_id') != SESSION:
                continue
            status = record['fit_key'].split(':', 1)[0]
            counts[status] += 1
            if status == 'completed' and record['evidence']['report_sha256'] != warm_pins['outputs']['report.json.gz']:
                raise ValueError('registry digest mismatch')
    if counts != {'planned': 40, 'completed': 40}:
        raise ValueError('registry count mismatch')
    comparisons = {}
    for year in sorted(warm['folds']):
        old, new = baseline['folds'][year], warm['folds'][year]
        if old['latest_train_exit'] >= old['first'] or new['latest_train_exit'] >= new['first']:
            raise ValueError('training label overlap')
        detail = {'baseline_rows': old['rows'], 'warm_rows': new['rows'],
                  'baseline_train_rows': old['train_rows'], 'warm_train_rows': new['train_rows'],
                  'baseline_days': old['days'], 'warm_days': new['days'], 'models': {}}
        for model in ('hgb_combined', 'lgbm_combined'):
            a, b = old['fits'][model]['daily'], new['fits'][model]['daily']
            days = sorted(a.keys() & b.keys())
            if not days:
                raise ValueError('no common dates')
            deltas = [Decimal(str(b[d]['top_bp'])) - Decimal(str(a[d]['top_bp'])) for d in days
                      if a[d]['top_bp'] is not None and b[d]['top_bp'] is not None]
            overlap = [top_overlap(a[d]['top'], b[d]['top']) for d in days]
            detail['models'][model] = {'common_days': len(days),
                'same_top_list_days': sum(a[d]['top'] == b[d]['top'] for d in days),
                'same_top_set_days': sum(value == 10 for value in overlap),
                'mean_common_symbols': str(Decimal(sum(overlap)) / len(overlap)),
                'overlap_histogram': dict(sorted(Counter(overlap).items())),
                'paired_complete_days': len(deltas),
                'mean_top_bp_delta': str(sum(deltas) / len(deltas)) if deltas else None}
        comparisons[year] = detail
    print(json.dumps({'session': SESSION, 'registry': counts, 'folds': comparisons,
                      'report_sha256': warm_pins['outputs']['report.json.gz'],
                      'limitations': ['敘述性比較，候選母體及可評估日期可能改變，不是因果績效估計',
                                      '封存資料未證明 PIT，舊標籤與交易摩擦問題仍存在',
                                      '2025–2026 開發期已被反覆檢視，不是乾淨 holdout']},
                     ensure_ascii=False, sort_keys=True))


if __name__ == '__main__':
    main()
