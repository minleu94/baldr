"""以逐日舊池候選建立信用餘額 20 交易日變化；不授訓練資格。"""
from collections import Counter, deque
from datetime import datetime, timezone
from decimal import Decimal, localcontext
import gc
import gzip
import hashlib
import io
import json

from scripts.research.audit_sleeve_replay_inputs import read_pinned
from scripts.research.build_universe_top300_diff import process_io
from scripts.research.credit_flow_fold_view import CREDIT, ROOT
from scripts.research.map_historical_chip_lags import CALENDAR, calendar_days

OUTPUT = ROOT / 'credit_factor_candidates_2018_2022_v1.json.gz'
FIELDS = ('margin_balance', 'short_balance')


def factor_row(current, earlier, *, day, previous_day, sessions):
    """嚴格位移 20 個共同交易日；缺歷史股票列和零分母不補值。"""
    if earlier is not None and current['symbol'] != earlier['symbol']:
        raise ValueError('symbol mismatch')
    index = sessions.index(day)
    if index < 22 or sessions[index-20] != previous_day:
        raise ValueError('invalid decision calendar window')
    result = {}
    for lag in ('1', '2'):
        now = current['lags'][lag]
        if now['source_day'] != sessions[index-int(lag)]:
            raise ValueError('current source day mismatch')
        old = earlier['lags'][lag] if earlier else None
        if old is not None and old['source_day'] != sessions[index-int(lag)-20]:
            raise ValueError('historical source day mismatch')
        values, excluded = {}, {}
        for field in FIELDS:
            name = field + '_change_20'
            current_value = now['fields'][field]
            previous_value = old['fields'][field] if old else None
            if (current_value['status'] != 'retrospective_candidate' or previous_value is None
                    or previous_value['status'] != 'retrospective_candidate'):
                excluded[name] = 'missing_candidate_or_prior_universe'
                continue
            numerator, denominator = current_value['value'], previous_value['value']
            if type(numerator) is not int or type(denominator) is not int or numerator < 0 or denominator <= 0:
                excluded[name] = 'invalid_or_zero_denominator'
                continue
            with localcontext() as ctx:
                ctx.prec = 34
                values[name] = str(Decimal(numerator) / Decimal(denominator) - 1)
        result[lag] = {'values': values, 'excluded': excluded,
                       'source_day': now['source_day'], 'prior_source_day': old['source_day'] if old else None}
    return {'symbol': current['symbol'], 'lags': result}


def main():
    before = process_io()
    sessions = calendar_days(CALENDAR.read_bytes())
    metadata = {'schema': 'baldr.p0.credit-factor-candidate.v1',
        'input_hashes': {name: digest for name, digest in CREDIT},
        'built_at_utc': datetime.now(timezone.utc).isoformat(),
        'candidate_only': True, 'formal_pit': False, 'training_authorized': False,
        'cloud_upload_authorized': False, 'promotion_eligible': False,
        'limitations': ['retrospective balance sources and observation clocks in hash-pinned input files',
            '20-session prior value requires the symbol in that earlier old Top-300 pool',
            'no corporate-action adjustment; identity, units, event continuity and rights unverified',
            'not confirmed as next-day prior balance and not qualified model input']}
    counts, seen, history = Counter(), set(), deque(maxlen=20)
    with OUTPUT.open('xb') as raw, gzip.GzipFile(fileobj=raw, mode='wb', mtime=0) as zipped, \
            io.TextIOWrapper(zipped, encoding='utf8', newline='') as stream:
        stream.write('{"metadata":' + json.dumps(metadata, sort_keys=True, separators=(',', ':')) + ',"days":[')
        day_count = 0
        for name, digest in CREDIT:
            document = read_pinned(ROOT / name, digest)
            if document['metadata']['formal_pit'] is not False or document['metadata']['training_authorized'] is not False:
                raise ValueError('source scope mismatch')
            document.pop('source_clocks')
            gc.collect()
            for batch in document['days']:
                day = batch['decision_at'][:10]
                if day in seen or day not in sessions or (history and day <= history[-1][0]):
                    raise ValueError('duplicate or unordered decision')
                seen.add(day)
                present = {row['symbol']: row for row in batch['rows']}
                if len(present) != len(batch['rows']) or len(present) != batch['universe']:
                    raise ValueError('invalid daily universe')
                prior_day, prior = history[0] if len(history) == 20 else (None, {})
                rows = []
                for row in batch['rows']:
                    if prior_day is None:
                        lags = {lag: {'values': {}, 'excluded': {field + '_change_20': 'insufficient_history'
                                  for field in FIELDS}, 'source_day': row['lags'][lag]['source_day'],
                                  'prior_source_day': None} for lag in ('1', '2')}
                        factor = {'symbol': row['symbol'], 'lags': lags}
                    else:
                        factor = factor_row(row, prior.get(row['symbol']), day=day,
                                            previous_day=prior_day, sessions=sessions)
                    rows.append(factor)
                    counts['stock_days'] += 1
                    for lag, item in factor['lags'].items():
                        counts.update('t' + lag + ':' + field + ':candidate' for field in item['values'])
                        counts.update('t' + lag + ':' + field + ':' + reason for field, reason in item['excluded'].items())
                stream.write((',' if day_count else '') + json.dumps({'day': day, 'rows': rows},
                                                                     sort_keys=True, separators=(',', ':')))
                day_count += 1
                history.append((day, present))
            del document
            gc.collect()
        stream.write(']}')
    digest = hashlib.sha256()
    with OUTPUT.open('rb') as raw:
        for chunk in iter(lambda: raw.read(1024 * 1024), b''):
            digest.update(chunk)
    after = process_io()
    print(json.dumps({'days': len(seen), 'counts': counts, 'bytes': OUTPUT.stat().st_size,
        'sha256': digest.hexdigest(), 'process_logical_read_bytes': after[0]-before[0],
        'process_logical_write_bytes': after[1]-before[1],
        'candidate_only': True, 'formal_pit': False, 'training_authorized': False}, sort_keys=True))


if __name__ == '__main__':
    main()
