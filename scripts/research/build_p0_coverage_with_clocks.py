"""合併已封存覆蓋與來源記錄時鐘上界；不讀正式庫或授 PIT。"""
from collections import defaultdict
from datetime import date, datetime
import hashlib
import json

from scripts.research.build_p0_coverage_before_after import BASE, FIELDS

INPUTS = {
    'coverage_before_after_v1.json': '7b362e80a9f9a089c48456c8e644e3a2cb70e1f8c2d4d27d323b840edad387f2',
    'evidence/price-chip-clock-2017-v1/audit.log': '94bfb9fcddde1335a789b2ef538e03287427ece3fcf4d87fb72a4383cd5d218f',
    'evidence/price-chip-clock-2018-2025-v1/audit.log': '18db3dd4aa35dea506d40ed057e109eb2460a36a96e08cf0dfdf86049eb0a711',
    'evidence/price-chip-clock-2026-v1/audit.log': '0df8bd5f43e44e2cac89ad592e7ff3246ae869dfb2d203e49118036ae3ed0e4f',
}


def combine(coverage, clocks):
    """對齊日期及分母數；不同掃描分母成員仍不能視作完全相同。"""
    if (coverage['schema'] != 'baldr.p0.coverage-before-after.v1'
            or coverage['formal_pit'] is not False or coverage['candidate_only'] is not True):
        raise ValueError('unexpected coverage scope')
    days = {datetime.strptime(row['day'], '%Y%m%d').date().isoformat(): row for row in coverage['days']}
    if len(days) != len(coverage['days']):
        raise ValueError('duplicate coverage day')
    clock_days = {}
    for document in clocks:
        if document['formal_pit'] is not False or document['candidate_only'] is not True:
            raise ValueError('unexpected clock scope')
        for table, fields in FIELDS.items():
            for row in document['daily'][table]:
                day = date.fromisoformat(row['data_day'][:4] + '-' + row['data_day'][4:6] + '-' + row['data_day'][6:]).isoformat()
                target = days.get(day)
                if target is None or row['price_candidates'] != target['price_candidates']:
                    raise ValueError('unmatched date or denominator')
                key = (day, table)
                if key in clock_days or date.fromisoformat(row['decision_day']) <= date.fromisoformat(day):
                    raise ValueError('duplicate date or invalid next-session clock')
                if (set(row['clock_present']) != set(fields)
                        or ('clock_by_open' in row and set(row['clock_by_open']) != set(fields))):
                    raise ValueError('unexpected clock fields')
                for field in fields:
                    at_open, at_2120 = row.get('clock_by_open', {}).get(field), row['clock_present'][field]
                    if (type(at_2120) is not int or not 0 <= at_2120 <= row['price_candidates']
                            or (at_open is not None and (type(at_open) is not int or not 0 <= at_open <= at_2120))):
                        raise ValueError('invalid clock counts')
                clock_days[key] = row
    if set(clock_days) != {(day, table) for day in days for table in FIELDS}:
        raise ValueError('clock day coverage incomplete')
    annual = defaultdict(lambda: defaultdict(lambda: {'clock_by_09_known_days_sum': 0,
                                                       'clock_by_09_missing_days': 0,
                                                       'clock_by_2120_upper_bound': 0}))
    result = []
    for day, row in sorted(days.items()):
        output = {'day': day, 'price_candidates': row['price_candidates'], 'fields': {},
                  'next_session': clock_days[(day, 'institutional_flows')]['decision_day']}
        for table, fields in FIELDS.items():
            clock = clock_days[(day, table)]
            if clock['decision_day'] != output['next_session']:
                raise ValueError('next-session clocks disagree')
            for field in fields:
                cell = dict(row['fields'][field])
                cell['clock_by_09_upper_bound'] = clock.get('clock_by_open', {}).get(field)
                cell['clock_by_2120_upper_bound'] = clock['clock_present'][field]
                bucket = annual[day[:4]][field]
                if cell['clock_by_09_upper_bound'] is None:
                    bucket['clock_by_09_missing_days'] += 1
                else:
                    bucket['clock_by_09_known_days_sum'] += cell['clock_by_09_upper_bound']
                bucket['clock_by_2120_upper_bound'] += cell['clock_by_2120_upper_bound']
                output['fields'][field] = cell
        result.append(output)
    return {'schema': 'baldr.p0.coverage-before-after-clock.v1', 'days': result,
            'annual_record_clock_upper_bounds': annual,
            'candidate_only': True, 'formal_pit': False, 'promotion_eligible': False,
            'limitations': ['candidate denominators have equal counts but separately scanned membership is not proven identical',
                            'clock counts are upper bounds, not eligible counts; same-date available_date has no time of day',
                            '09:00 is unknown where not recorded; annual 09:00 sums include known days only',
                            '09:00 and 21:20 are next-session checks, not historical same-day decision or executable-trade evidence',
                            'recorded observation does not prove source authenticity, current version, units or identity',
                            'proxy increment and clock counts are different populations and cannot be summed',
                            'qualified counts, market breakdown and calendar completeness remain unknown']}


def main():
    docs = []
    for relative, expected in INPUTS.items():
        raw = (BASE / relative).read_bytes()
        if hashlib.sha256(raw).hexdigest() != expected:
            raise ValueError('input hash mismatch')
        docs.append(json.loads(raw))
    result = combine(docs[0], docs[1:])
    if len(result['days']) != 2423:
        raise ValueError('unexpected day count')
    result['input_sha256'] = INPUTS
    payload = (json.dumps(result, ensure_ascii=True, sort_keys=True, separators=(',', ':')) + '\n').encode()
    target = BASE / 'coverage_before_after_clock_v1.json'
    with target.open('xb') as stream:
        stream.write(payload)
    if target.read_bytes() != payload:
        raise ValueError('readback mismatch')
    print(json.dumps({'days': len(result['days']), 'bytes': len(payload),
                      'sha256': hashlib.sha256(payload).hexdigest(),
                      'annual_record_clock_upper_bounds': result['annual_record_clock_upper_bounds']}))


if __name__ == '__main__':
    main()
