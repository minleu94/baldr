"""接合逐股價量與法人雙延遲候選；只建立本機事後研究資料。"""
from collections import Counter
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation
import gc
import gzip
import hashlib
import io
import json

from scripts.research.audit_sleeve_replay_inputs import read_pinned
from scripts.research.build_h20_exploratory_fold_input import DESTINATION as BASE
from scripts.research.build_universe_top300_diff import process_io
from scripts.research.compare_flow_period_candidates import FIELDS

BASE_SHA = 'ba1e897ba0084324b3885412c54e402d5127e8c320e5e576247f58c5da2bd2f9'
ROOT = BASE.parent / 't86_period_candidates'
PERIODS = (
    ('2018-01-02', '2020-12-31', 't86-2018-2020-v1.json.gz', '95017233f85949c6edebc0eb42c2969b27012a238debee56527cb1320f78d82d', 'tpex-2018-2020-v1.json.gz', '91f017bb35e8e093635a191d4b6bb5eebb9a3e258e05f959b38f21593d9976c7'),
    ('2021-01-04', '2021-12-30', 't86-2021-v1.json.gz', 'a5273b58492d62a96112301825b799caace6d92122ec1f3aa69b3f3506718770', 'tpex-2021-v1.json.gz', '375754fbd8a4c701d31c28ec08d4a24c014e039ccc1bcd48c7175d1ff19263be'),
    ('2022-01-03', '2022-12-30', 't86-2022-v1.json.gz', 'fbd279f02f269e6db9b4ddc2fea8897402bcc23e5747b07cf4770cd6e98c88b9', 'tpex-2022-v1.json.gz', '89fe67e3e26517539d187ed54d73fa923454fd227437cb3793a06f8eb4e97ecc'),
)
OUTPUT = BASE.with_name('h20_flow_fold_input_2018_2022_v2.json.gz')


def validate_market(doc, market, source_sha):
    """只對已釘選的 2022 舊版 T86 結構接受其明示單市場契約。"""
    meta = doc['metadata']
    legacy_t86 = (market == 'twse' and source_sha == PERIODS[2][3]
                  and meta.get('schema') == 'baldr.t86.period_candidate.v2'
                  and meta.get('archive_sha256') == 'c2afa6c5346cb0ca408750ad86a69b9139c72e987def38d9ce3905e84dfef36a'
                  and meta.get('market_candidate') is None)
    if (not (meta.get('market_candidate') == market or legacy_t86)
            or meta.get('candidate_only') is not True or meta.get('formal_pit') is not False
            or meta.get('training_authorized') is not False):
        raise ValueError('flow scope mismatch')


def merge_row(base, listed, otc):
    """依欄位保留來源／缺失／衝突；兩市場均有值不擇一。"""
    if not (base['symbol'] == listed['symbol'] == otc['symbol']):
        raise ValueError('symbol mismatch')
    result = {}
    for lag in ('1', '2'):
        av, bv = listed['lags'][lag]['values'], otc['lags'][lag]['values']
        fields = {}
        for name in FIELDS:
            a, b = av.get(name), bv.get(name)
            if a is not None and b is not None:
                state, value = 'ambiguous', None
            elif a is not None:
                state, value = 'listed', a
            elif b is not None:
                state, value = 'otc', b
            else:
                state, value = 'missing', None
            if value is not None:
                try:
                    if not Decimal(value).is_finite():
                        raise ValueError('nonfinite value')
                except (InvalidOperation, TypeError):
                    raise ValueError('invalid value')
            fields[name] = {'value': value, 'source_state': state}
        result[lag] = fields
    return {**base, 'flow_lags': result}


def main():
    before = process_io()
    base = read_pinned(BASE, BASE_SHA)
    if base['metadata']['formal_pit'] is not False or base['metadata']['cloud_upload_authorized'] is not False:
        raise ValueError('invalid base scope')
    base_days = {item['day']: item for item in base['days']}
    if len(base_days) != len(base['days']):
        raise ValueError('duplicate base day')
    metadata = {'schema': 'baldr.p0.h20-flow-fold-input.v1', 'base_sha256': BASE_SHA,
        'periods': [{'first': p[0], 'last': p[1], 'listed_sha256': p[3], 'otc_sha256': p[5]} for p in PERIODS],
        'assembled_at_utc': datetime.now(timezone.utc).isoformat(),
        'candidate_only': True, 'formal_pit': False, 'training_authorized': False,
        'cloud_upload_authorized': False, 'promotion_eligible': False,
        'limitations': ['source clocks remain in hash-pinned source files; retrieval is retrospective',
                        'TWSE and TPEx have different provenance verification strength',
                        'identity, units, original versions and cloud rights not verified',
                        'candidate complete counts do not grant PIT or training eligibility',
                        'test rows contain no future target or outcome']}
    counts = Counter()
    seen_days = set()
    with OUTPUT.open('xb') as raw, gzip.GzipFile(fileobj=raw, mode='wb', mtime=0) as zipped, \
            io.TextIOWrapper(zipped, encoding='utf8', newline='') as stream:
        stream.write('{"metadata":' + json.dumps(metadata, sort_keys=True, separators=(',', ':')) + ',"days":[')
        day_index = 0
        for first, last, listed_path, listed_sha, otc_path, otc_sha in PERIODS:
            listed, otc = read_pinned(ROOT / listed_path, listed_sha), read_pinned(ROOT / otc_path, otc_sha)
            validate_market(listed, 'twse', listed_sha)
            validate_market(otc, 'tpex', otc_sha)
            if (listed['metadata']['prices_sha256'] != otc['metadata']['prices_sha256']
                    or listed['metadata']['calendar_sha256'] != otc['metadata']['calendar_sha256']):
                raise ValueError('source provenance mismatch')
            if len(listed['days']) != len(otc['days']):
                raise ValueError('flow dates mismatch')
            for ld, od in zip(listed['days'], otc['days'], strict=True):
                day = ld['decision_at'][:10]
                if (ld['decision_at'] != od['decision_at'] or day in seen_days or day not in base_days
                        or not first <= day <= last or len(ld['rows']) != len(od['rows'])
                        or len(ld['rows']) != len(base_days[day]['rows'])):
                    raise ValueError('daily coverage mismatch')
                seen_days.add(day)
                base_day = base_days[day]
                rows = [merge_row(b, l, o) for b, l, o in zip(base_day['rows'], ld['rows'], od['rows'], strict=True)]
                for row in rows:
                    counts[base_day['group'] + '_rows'] += 1
                    for lag, fields in row['flow_lags'].items():
                        complete = all(v['source_state'] in ('listed', 'otc') for v in fields.values())
                        if complete:
                            counts[base_day['group'] + '_flow_complete_t' + lag] += 1
                        base_ok = row['candidate_state'] in ('eligible_assumption', 'candidate')
                        if complete and base_ok:
                            counts[base_day['group'] + '_base_and_flow_complete_t' + lag] += 1
                        counts.update('t' + lag + ':' + name + ':' + value['source_state']
                                      for name, value in fields.items())
                stream.write((',' if day_index else '') + json.dumps(
                    {'day': day, 'group': base_day['group'], 'window_last': base_day['window_last'], 'rows': rows},
                    sort_keys=True, separators=(',', ':')))
                day_index += 1
            del listed, otc
            gc.collect()
        if seen_days != set(base_days):
            raise ValueError('base dates unmatched')
        stream.write(']}')
    digest = hashlib.sha256()
    with OUTPUT.open('rb') as raw:
        for chunk in iter(lambda: raw.read(1024 * 1024), b''):
            digest.update(chunk)
    after = process_io()
    print(json.dumps({'days': len(seen_days), 'counts': counts, 'bytes': OUTPUT.stat().st_size,
        'sha256': digest.hexdigest(), 'process_logical_read_bytes': after[0]-before[0],
        'process_logical_write_bytes': after[1]-before[1],
        'candidate_only': True, 'training_authorized': False, 'cloud_upload_authorized': False}, sort_keys=True))


if __name__ == '__main__':
    main()
