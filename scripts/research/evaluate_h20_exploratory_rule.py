"""事後固定規則後才接價格情境；缺任一槽時保留整日 pending。"""
from collections import Counter, defaultdict
from decimal import Decimal
import hashlib
import json

from scripts.research.audit_sleeve_replay_inputs import read_pinned
from scripts.research.build_h20_exploratory_rule_predictions import OUTPUT as PREDICTIONS
from scripts.research.build_h20_price_scenarios_2022 import OUT as OUTCOMES
from scripts.research.build_universe_top300_diff import process_io

PRED_SHA = '3b61bc6fbdf7dad855e85d556d6e712066d0db4941b498472d536c0bebdb2383'
OUTCOME_SHA = 'd2d4d7d8b6e0f986eabeadd1bb2491f0c10dd92fbde8cb5d5db7e54d375f1b37'
OUTPUT = PREDICTIONS.with_name('h20_rule_low_range_price_sensitivity_2022_v1.json')


def evaluate_day(predictions, outcome_rows):
    """先按固定分數選 10 檔，再查價格情境；缺值不遞補。"""
    if len({row['symbol'] for row in predictions}) != len(predictions):
        raise ValueError('duplicate prediction')
    if len({row['symbol'] for row in outcome_rows}) != len(outcome_rows):
        raise ValueError('duplicate outcome')
    selected = sorted(predictions, key=lambda row: (-Decimal(row['score']), row['symbol']))[:10]
    if len(selected) != 10:
        return {'state': 'insufficient_predictions', 'slots': [], 'assumed_mean_net_return': None}
    outcomes = {row['symbol']: row for row in outcome_rows}
    slots = []
    for row in selected:
        outcome = outcomes.get(row['symbol'])
        value = outcome.get('assumed_net_return') if outcome and outcome['scenario_state'] == 'price_only_assumption' else None
        slots.append({'symbol': row['symbol'], 'assumed_net_return': value,
                      'state': 'price_only_assumption' if value is not None else 'unresolved'})
    values = [Decimal(row['assumed_net_return']) for row in slots if row['assumed_net_return'] is not None]
    if any(not value.is_finite() for value in values):
        raise ValueError('invalid outcome')
    return {'state': 'price_scenario_complete' if len(values) == 10 else 'pending', 'slots': slots,
            'assumed_mean_net_return': str(sum(values) / 10) if len(values) == 10 else None}


def main():
    before = process_io()
    predictions = read_pinned(PREDICTIONS, PRED_SHA)
    outcomes = read_pinned(OUTCOMES, OUTCOME_SHA)
    if (predictions.get('formal_pit') is not False or outcomes['metadata']['formal_pit'] is not False
            or outcomes['metadata']['training_authorized'] is not False):
        raise ValueError('unexpected scope')
    by_day = defaultdict(list)
    for row in predictions['rows']:
        by_day[row['decision_at'][:10]].append(row)
    if set(by_day) != {day['day'] for day in outcomes['days']}:
        raise ValueError('decision day mismatch')
    days, states = [], Counter()
    for batch in outcomes['days']:
        result = evaluate_day(by_day[batch['day']], batch['rows'])
        days.append({'day': batch['day'], **result})
        states[result['state']] += 1
    available = [Decimal(day['assumed_mean_net_return']) for day in days
                 if day['assumed_mean_net_return'] is not None]
    result = {'schema': 'baldr.p0.h20-rule-price-sensitivity.v1', 'candidate_only': True,
        'formal_pit': False, 'promotion_eligible': False, 'predictions_sha256': PRED_SHA,
        'outcomes_sha256': OUTCOME_SHA, 'counts': dict(states), 'days': days,
        'conditional_mean_on_complete_days': str(sum(available) / len(available)) if available else None,
        'limitations': ['retrospective rule and data, not a historical frozen prediction',
                        'price-only assumed return, no complete corporate actions or execution proof',
                        'conditional average excludes pending days and is not portfolio NAV or strategy performance',
                        'overlapping 20-day windows, no independent holdout or significance claim']}
    raw = json.dumps(result, sort_keys=True, separators=(',', ':')).encode('utf8')
    with OUTPUT.open('xb') as stream:
        stream.write(raw)
    after = process_io()
    print(json.dumps({'counts': states, 'conditional_mean_on_complete_days': result['conditional_mean_on_complete_days'],
        'bytes': len(raw), 'sha256': hashlib.sha256(raw).hexdigest(),
        'process_logical_read_bytes': after[0]-before[0], 'process_logical_write_bytes': after[1]-before[1],
        'candidate_only': True, 'formal_pit': False}, sort_keys=True))


if __name__ == '__main__':
    main()
