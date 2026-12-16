"""重用同一 V27 worker 輸出的模型名單，做同日成對價格情境比較。"""
from collections import Counter
from decimal import Decimal
import hashlib
import json

from scripts.research.audit_sleeve_replay_inputs import read_pinned
from scripts.research.build_h20_price_scenarios_2022 import OUT as OUTCOMES
from scripts.research.build_universe_top300_diff import process_io
from scripts.research.compare_h20_archived_models_rule import REPORT, REPORT_SHA, OUTCOME_SHA, model_day

PROFILES = ('price', 'flow', 'quarter', 'combined', 'full')
OUTPUT = OUTCOMES.with_name('h20_archived_model_pairs_sensitivity_2022_v1.json')


def compare_pair(hgb_top, lgbm_top, outcome_rows):
    """各自先固定前十名；任一模型有未知結果即不計配對日平均。"""
    hgb, lgbm = model_day(hgb_top, outcome_rows), model_day(lgbm_top, outcome_rows)
    common = hgb['state'] == lgbm['state'] == 'price_scenario_complete'
    return {'common_complete': common, 'hgb': hgb, 'lgbm': lgbm}


def main():
    before = process_io()
    report = read_pinned(REPORT, REPORT_SHA)
    outcomes = read_pinned(OUTCOMES, OUTCOME_SHA)
    if report.get('formal_pit') is not False or outcomes['metadata']['formal_pit'] is not False:
        raise ValueError('unexpected scope')
    fits = report['folds']['2022']['fits']
    dates = {row['day'] for row in outcomes['days']}
    profiles = {}
    for profile in PROFILES:
        hgb, lgbm = fits['hgb_' + profile]['daily'], fits['lgbm_' + profile]['daily']
        if set(hgb) != dates or set(lgbm) != dates:
            raise ValueError('decision dates differ')
        days, counts = [], Counter()
        for day in outcomes['days']:
            stamp = day['day']
            result = compare_pair(hgb[stamp]['top'], lgbm[stamp]['top'], day['rows'])
            counts['common_complete' if result['common_complete'] else 'pending'] += 1
            days.append({'day': stamp, **result})
        common = [row for row in days if row['common_complete']]
        means = {model: str(sum(Decimal(row[model]['assumed_mean_net_return']) for row in common) / len(common))
                 for model in ('hgb', 'lgbm')} if common else {}
        profiles[profile] = {'counts': dict(counts), 'conditional_means': means, 'days': days}
    doc = {'schema': 'baldr.p0.h20-archived-model-pairs.v1', 'candidate_only': True,
           'formal_pit': False, 'promotion_eligible': False,
           'inputs': {'warmup_report_sha256': REPORT_SHA, 'outcomes_sha256': OUTCOME_SHA},
           'profiles': profiles,
           'limitations': ['same worker and feature profile, but HGB and LightGBM configurations differ',
               'old retrospective source versions and historical PIT unverified',
               'conditional on 20 selected slots with price scenarios; unresolved days excluded',
               'not independent holdout, complete settlement, portfolio NAV or formal performance',
               'different feature profiles have different common-complete days; do not compare their averages directly',
               'no new model fitting or P0 acceptance']}
    raw = json.dumps(doc, sort_keys=True, separators=(',', ':')).encode('utf8')
    with OUTPUT.open('xb') as stream:
        stream.write(raw)
    after = process_io()
    print(json.dumps({'profiles': {name: {'counts': value['counts'], 'conditional_means': value['conditional_means']}
                                    for name, value in profiles.items()},
        'sha256': hashlib.sha256(raw).hexdigest(), 'bytes': len(raw),
        'process_logical_read_bytes': after[0]-before[0], 'process_logical_write_bytes': after[1]-before[1],
        'candidate_only': True, 'formal_pit': False}, sort_keys=True))


if __name__ == '__main__':
    main()
