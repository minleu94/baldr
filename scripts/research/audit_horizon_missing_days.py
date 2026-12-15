"""盤點舊多天期報告中完整候選日；不補零、不以完整日挑選績效。"""
from __future__ import annotations

import gzip
import hashlib
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
FOLDER = ROOT / 'output/tasks/colab-horizons-20261214/evidence/result1'
REPORT_SHA = '56cccdd4f9909bdbe587224c94498510348378cdce3cf34d5dde9ee0ac6ff0e0'
HORIZONS = (5, 10, 20, 60, 120, 180, 240, 360)


def count_days(days: list[dict], names: tuple[str, ...]) -> dict:
    if not days:
        return {'days': 0, 'complete_by_model': {}, 'joint_complete_days': 0}
    complete = {name: 0 for name in names}
    joint = 0
    for day in days:
        flags = []
        for name in names:
            values = day[name]
            if len(values) != 4 or values[0] != 10 or not 0 <= values[1] <= 10:
                raise ValueError('invalid model slots')
            valid = values[1] == 0
            complete[name] += int(valid)
            flags.append(valid)
        joint += int(all(flags))
    return {'days': len(days), 'complete_by_model': complete, 'joint_complete_days': joint}


def main():
    src = (FOLDER / 'report.json.gz').read_bytes()
    hashes = json.loads((FOLDER / 'hashes.json').read_text(encoding='utf8'))
    if (hashlib.sha256(src).hexdigest() != REPORT_SHA
            or hashes['outputs']['report.json.gz'] != REPORT_SHA):
        raise ValueError('report digest mismatch')
    doc = json.loads(gzip.decompress(src))
    if (doc.get('candidate_only') is not True or doc.get('formal_pit') is not False
            or doc.get('promotion_eligible') is not False
            or any(exit_day >= first for _, _, _, exit_day, first in doc['fits'])):
        raise ValueError('invalid report scope or purge')
    result = {}
    for horizon in HORIZONS:
        names = ('hgb', 'lgbm') if horizon == 20 else ('hgb', 'lgbm', 'hgb_20', 'lgbm_20')
        for period, years in (('OOF', (2022, 2023, 2024)), ('DEV', (2025,))):
            keys = [f'{year}-H{horizon}' for year in years]
            daily = [row for key in keys for row in doc['daily'].get(key, {}).values()]
            if len(daily) != sum(doc['summary'][key]['days'] for key in keys):
                raise ValueError('daily coverage mismatch')
            result[f'{period}-H{horizon}'] = count_days(daily, names)
    print(json.dumps({'report_sha256': REPORT_SHA, 'results': result, 'candidate_only': True,
                      'formal_pit': False, 'promotion_eligible': False,
                      'limitations': ['完整槽位是事後狀態，不是決策時可得或可交易證據',
                                      '不以完整日選績效，未檢查停牌、公司行動及來源時鐘',
                                      '保留集已被檢視，窗口重疊']}, ensure_ascii=False))


if __name__ == '__main__':
    main()
