"""唯讀重核舊多天期報告的缺失狀態，不覆寫既有結果。"""
from collections import Counter
import gzip
import hashlib
import json
from pathlib import Path

from scripts.research.read_v27_horizons import pool_days

ROOT = Path(__file__).resolve().parents[2]
FOLDER = ROOT / 'output/tasks/colab-horizons-20261214/evidence/result1'


def main():
    raw = (FOLDER / 'report.json.gz').read_bytes()
    hashes = json.loads((FOLDER / 'hashes.json').read_text(encoding='utf8'))
    if hashlib.sha256(raw).hexdigest() != hashes['outputs']['report.json.gz']:
        raise ValueError('report hash mismatch')
    data = json.loads(gzip.decompress(raw))
    counts = Counter()
    per_group = {}
    for horizon in (5, 10, 20, 60, 120, 180, 240, 360):
        for period, years in (('OOF', (2022, 2023, 2024)), ('DEV', (2025,))):
            keys = [f'{year}-H{horizon}' for year in years]
            days = [item for key in keys for item in data['daily'].get(key, {}).values()]
            if not days or len(days) != sum(data['summary'][key]['days'] for key in keys):
                raise ValueError('incomplete dates')
            names = set(days[0])
            if any(set(day) != names for day in days):
                raise ValueError('inconsistent models')
            groups = {name: pool_days([day[name] for day in days], name=name) for name in sorted(names)}
            counts['model_period_groups'] += len(groups)
            counts['pending_model_period_groups'] += sum(item['gross'] is None for item in groups.values())
            per_group[f'{period}-{horizon}'] = {'models': len(groups),
                'pending_models': sum(item['gross'] is None for item in groups.values()),
                'hgb_missing': groups['hgb']['missing'], 'lgbm_missing': groups['lgbm']['missing']}
    print(json.dumps({'report_sha256': hashlib.sha256(raw).hexdigest(), 'counts': dict(counts),
                      'groups': per_group, 'candidate_only': True, 'formal_pit': False,
                      'promotion_eligible': False,
                      'limitations': ['舊報告數值及其零填充未改寫；本次只標示完整分母下的未完成',
                                      '未驗來源 PIT、交易可行或補齊標籤；不得根據此結果宣稱績效']}, ensure_ascii=False))


if __name__ == '__main__':
    main()
