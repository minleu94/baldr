"""以十組模型均有結果的共同日期，建立限定事後特徵對照。"""
from collections import Counter
from decimal import Decimal
import hashlib
import json

from scripts.research.build_universe_top300_diff import process_io
from scripts.research.compare_h20_archived_model_pairs import OUTPUT as INPUT, PROFILES

INPUT_SHA = '6ce5f01822b85d605a689f4897601cf0cae876aa74ce15706ab63263edbd2df1'
OUTPUT = INPUT.with_name('h20_common_feature_profiles_sensitivity_2022_v1.json')


def compare(document):
    if document.get('formal_pit') is not False or set(document['profiles']) != set(PROFILES):
        raise ValueError('unexpected input scope')
    grouped = {}
    for profile in PROFILES:
        days = document['profiles'][profile]['days']
        grouped[profile] = {row['day']: row for row in days}
        if len(grouped[profile]) != len(days):
            raise ValueError('duplicate day')
    calendar = set(grouped[PROFILES[0]])
    if not calendar or any(set(grouped[name]) != calendar for name in PROFILES):
        raise ValueError('calendar mismatch')
    days, counts = [], Counter()
    for day in sorted(calendar):
        incomplete = []
        values = {}
        for profile in PROFILES:
            row = grouped[profile][day]
            valid = all(row[model]['state'] == 'price_scenario_complete' for model in ('hgb', 'lgbm'))
            if valid != row['common_complete']:
                raise ValueError('pair status mismatch')
            if not valid:
                incomplete.append(profile)
                counts['excluded:' + profile] += 1
            else:
                values[profile] = {model: row[model]['assumed_mean_net_return'] for model in ('hgb', 'lgbm')}
                for value in values[profile].values():
                    if value is None or not Decimal(value).is_finite():
                        raise ValueError('invalid outcome')
        counts['common_complete' if not incomplete else 'pending'] += 1
        days.append({'day': day, 'incomplete_profiles': incomplete, 'values': values if not incomplete else {}})
    common = [row for row in days if not row['incomplete_profiles']]
    means = {profile: {model: str(sum(Decimal(row['values'][profile][model]) for row in common) / len(common))
                       for model in ('hgb', 'lgbm')} for profile in PROFILES} if common else {}
    return {'counts': dict(counts), 'conditional_means': means, 'days': days}


def main():
    before = process_io()
    raw_input = INPUT.read_bytes()
    if hashlib.sha256(raw_input).hexdigest() != INPUT_SHA:
        raise ValueError('input hash mismatch')
    result = compare(json.loads(raw_input))
    doc = {'schema': 'baldr.p0.h20-common-feature-profiles.v1', 'input_sha256': INPUT_SHA,
           'candidate_only': True, 'formal_pit': False, 'promotion_eligible': False, **result,
           'limitations': ['conditional on all 100 selected slots with assumed price scenarios',
               'excluded days and retrospective versions may bias results',
               'different models and preprocessing, overlapping windows, no independent holdout',
               'not complete settlement, portfolio NAV, significance, new fitting or P0 acceptance']}
    raw = json.dumps(doc, sort_keys=True, separators=(',', ':')).encode('utf8')
    with OUTPUT.open('xb') as stream:
        stream.write(raw)
    after = process_io()
    print(json.dumps({'counts': result['counts'], 'conditional_means': result['conditional_means'],
        'sha256': hashlib.sha256(raw).hexdigest(), 'bytes': len(raw),
        'process_logical_read_bytes': after[0]-before[0], 'process_logical_write_bytes': after[1]-before[1],
        'candidate_only': True, 'formal_pit': False}, sort_keys=True))


if __name__ == '__main__':
    main()
