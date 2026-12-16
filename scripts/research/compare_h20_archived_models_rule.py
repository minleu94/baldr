"""以既存真實 Colab 名單與規則名單，比較同日價格情境。"""
from collections import Counter
from decimal import Decimal
import hashlib
import json
from pathlib import Path

from scripts.research.audit_sleeve_replay_inputs import ROOT, read_pinned
from scripts.research.build_h20_price_scenarios_2022 import OUT as OUTCOMES
from scripts.research.build_universe_top300_diff import process_io
from scripts.research.evaluate_h20_exploratory_rule import evaluate_day

REPORT = ROOT / 'output/tasks/colab-warmup-v27-20261215/evidence/warmup-live-20261215/report.json.gz'
REPORT_SHA = '1cf1f03d0302f8f9a12372b28a0afa68f4f98cf9a3aa19d7e4f5e41da97a3960'
RULE = ROOT / 'output/tasks/p0-ml-research-20261215/h20_rule_low_range_price_sensitivity_2022_v1.json'
RULE_SHA = '5ff1ffb723d5ea3f6ada653841b215c49bae1c2ca8e840433f8fb57063ecf834'
OUTCOME_SHA = 'd2d4d7d8b6e0f986eabeadd1bb2491f0c10dd92fbde8cb5d5db7e54d375f1b37'
OUTPUT = RULE.with_name('h20_archived_models_rule_sensitivity_2022_v1.json')
MODELS = ('hgb_combined', 'lgbm_combined')


def model_day(top, outcomes):
    if len(top) != 10 or len(set(top)) != 10:
        raise ValueError('archived top ten missing or duplicated')
    # 舊報告已保存有序名單；不依事後結果重新選股或遞補。
    return evaluate_day([{'symbol': symbol, 'score': str(10-index)}
                         for index, symbol in enumerate(top)], outcomes)


def main():
    before = process_io()
    report = read_pinned(REPORT, REPORT_SHA)
    outcomes = read_pinned(OUTCOMES, OUTCOME_SHA)
    raw_rule = RULE.read_bytes()
    if hashlib.sha256(raw_rule).hexdigest() != RULE_SHA:
        raise ValueError('rule hash mismatch')
    rule = json.loads(raw_rule)
    if (report.get('formal_pit') is not False or rule.get('formal_pit') is not False
            or outcomes['metadata']['formal_pit'] is not False):
        raise ValueError('unexpected scope')
    rule_days = {row['day']: row for row in rule['days']}
    if len(rule_days) != len(rule['days']):
        raise ValueError('duplicate rule day')
    fits = report['folds']['2022']['fits']
    model_days = {name: fits[name]['daily'] for name in MODELS}
    outcome_days = {item['day'] for item in outcomes['days']}
    if (set(rule_days) != outcome_days or any(set(data) != outcome_days for data in model_days.values())):
        raise ValueError('decision days mismatch')
    days, counts = [], Counter()
    for item in outcomes['days']:
        day = item['day']
        results = {'rule': rule_days[day]}
        for model, records in model_days.items():
            results[model] = model_day(records[day]['top'], item['rows'])
        states = {name: result['state'] for name, result in results.items()}
        common = all(state == 'price_scenario_complete' for state in states.values())
        counts['common_complete' if common else 'any_pending'] += 1
        for name, state in states.items():
            counts[name + ':' + state] += 1
        days.append({'day': day, 'states': states, 'common_complete': common,
                     'results': {name: {'slots': result['slots'],
                                        'assumed_mean_net_return': result['assumed_mean_net_return']}
                                 for name, result in results.items()}})
    common = [row for row in days if row['common_complete']]
    means = {name: str(sum(Decimal(row['results'][name]['assumed_mean_net_return']) for row in common) / len(common))
             for name in ('rule', *MODELS)} if common else {}
    document = {'schema': 'baldr.p0.h20-archived-model-rule-sensitivity.v1',
        'candidate_only': True, 'formal_pit': False, 'promotion_eligible': False,
        'inputs': {'warmup_report_sha256': REPORT_SHA, 'rule_sensitivity_sha256': RULE_SHA,
                   'outcomes_sha256': OUTCOME_SHA}, 'counts': dict(counts),
        'common_complete_day_conditional_means': means, 'days': days,
        'limitations': ['old HGB and LightGBM fits use different features and timing from the new rule',
                        'same evaluation dates, but full prediction universes are not verified identical',
                        'retrospective price scenarios, no execution proof or complete corporate actions',
                        'conditional on all thirty selected slots available; missing days may bias results',
                        'overlapping windows, already-used period, not NAV, independent holdout or formal performance',
                        'not a new model fit or P0 acceptance']}
    raw = json.dumps(document, sort_keys=True, separators=(',', ':')).encode('utf8')
    with OUTPUT.open('xb') as stream:
        stream.write(raw)
    after = process_io()
    print(json.dumps({'counts': counts, 'means': means, 'bytes': len(raw),
        'sha256': hashlib.sha256(raw).hexdigest(), 'process_logical_read_bytes': after[0]-before[0],
        'process_logical_write_bytes': after[1]-before[1], 'candidate_only': True,
        'formal_pit': False}, sort_keys=True))


if __name__ == '__main__':
    main()
