"""記憶體內對齊價量／法人與信用候選，不建立重複大檔或授 PIT。"""
from collections import Counter
from decimal import Decimal, InvalidOperation
import gc
import json

from ml_module.research_exploratory_cv import FLOW_FEATURES
from scripts.research.audit_sleeve_replay_inputs import read_pinned
from scripts.research.build_credit_period_candidates import ROOT
from scripts.research.build_h20_flow_fold_input import OUTPUT as FLOW
from scripts.research.build_universe_top300_diff import process_io
from scripts.research.map_historical_chip_lags import CALENDAR, calendar_days

FLOW_SHA = '0e0fc844484e1988a0d775000a46d1a6a54a928285f3eb2e0694ca126425449f'
CREDIT = (('credit_period_candidates_2018_2021_v1.json.gz', '3df7d62280f4403688694380613d7f36317bb764e4a21d949700535654aec4b6'),
          ('credit_period_candidates_2022_v1.json.gz', '854322b0efbda9f9a17e50307c3954df3457035dc465f27c06eb8c855567a24e'))
FACTOR = ROOT / 'credit_factor_candidates_2018_2022_v1.json.gz'
FACTOR_SHA = '8a5988e118251245633c429484cc5ce701d84159968fd4eb491331d159b5c44d'


def join_factor_day(base, factor, sessions):
    """依固定順序接合信用變化候選，保留所有原分母。"""
    day = base['day']
    if factor['day'] != day or len(base['rows']) != len(factor['rows']):
        raise ValueError('factor day or universe mismatch')
    idx = sessions.index(day)
    if idx < 2:
        raise ValueError('insufficient calendar')
    for x, y in zip(base['rows'], factor['rows'], strict=True):
        if x['symbol'] != y['symbol']:
            raise ValueError('factor symbol mismatch')
        for lag in ('1', '2'):
            item = y['lags'][lag]
            if item['source_day'] != sessions[idx-int(lag)]:
                raise ValueError('factor source date mismatch')
            previous = item['prior_source_day']
            if previous is not None and (idx < int(lag) + 20 or previous != sessions[idx-int(lag)-20]):
                raise ValueError('factor prior source date mismatch')
            if item['values'] and previous is None:
                raise ValueError('factor values lack prior source')
        yield {**x, 'credit_factor_lags': y['lags']}


def join_day(base, credit, sessions):
    """對齊原分母及交易日延遲，不因結果缺值刪除預測列。"""
    day = base['day']
    if credit['decision_at'][:10] != day or len(base['rows']) != len(credit['rows']):
        raise ValueError('day or universe mismatch')
    idx = sessions.index(day)
    if idx < 2:
        raise ValueError('insufficient calendar')
    for x, y in zip(base['rows'], credit['rows'], strict=True):
        if x['symbol'] != y['symbol']:
            raise ValueError('symbol mismatch')
        for lag in ('1', '2'):
            if y['lags'][lag]['source_day'] != sessions[idx-int(lag)]:
                raise ValueError('credit source date mismatch')
        yield {**x, 'credit_lags': y['lags']}


def flow_complete(row, lag):
    try:
        fields = row['flow_lags'][lag]
        states = {fields[name]['source_state'] for name in FLOW_FEATURES}
        return (len(states) == 1 and states <= {'listed', 'otc'}
                and all(Decimal(fields[name]['value']).is_finite() for name in FLOW_FEATURES))
    except (KeyError, TypeError, InvalidOperation, ValueError):
        return False


def credit_complete(row, lag):
    try:
        fields = row['credit_lags'][lag]['fields']
        return all(fields[name]['status'] == 'retrospective_candidate' and type(fields[name]['value']) is int
                   for name in ('margin_balance', 'short_balance'))
    except (KeyError, TypeError):
        return False


def main():
    before = process_io()
    flow = read_pinned(FLOW, FLOW_SHA)
    if flow['metadata']['formal_pit'] is not False or flow['metadata']['cloud_upload_authorized'] is not False:
        raise ValueError('flow scope mismatch')
    base = {item['day']: item for item in flow['days']}
    if len(base) != len(flow['days']):
        raise ValueError('duplicate flow day')
    sessions = calendar_days(CALENDAR.read_bytes())
    seen, counts = set(), Counter()
    for name, digest in CREDIT:
        credit = read_pinned(ROOT / name, digest)
        if credit['metadata']['formal_pit'] is not False or credit['metadata']['training_authorized'] is not False:
            raise ValueError('credit scope mismatch')
        # 上游分區保留原始來源時鐘；此視圖以 hash 固定來源，不重複複製。
        credit.pop('source_clocks')
        gc.collect()
        for batch in credit['days']:
            day = batch['decision_at'][:10]
            if day in seen or day not in base:
                raise ValueError('duplicate or missing day')
            seen.add(day)
            group = base[day]['group']
            for row in join_day(base[day], batch, sessions):
                if group == 'test' and ('target' in row or 'assumed_label_maturity_at' in row):
                    raise ValueError('future test outcome')
                counts[group + '_rows'] += 1
                base_ok = row['candidate_state'] == ('eligible_assumption' if group == 'train' else 'candidate')
                for lag in ('1', '2'):
                    if base_ok and flow_complete(row, lag) and credit_complete(row, lag):
                        counts[group + '_price_flow_credit_candidate_t' + lag] += 1
        del credit
        gc.collect()
    if seen != set(base):
        raise ValueError('unmatched calendar')
    after = process_io()
    print(json.dumps({'days': len(seen), 'counts': counts,
        'input_hashes': {'price_flow': FLOW_SHA, **{name: digest for name, digest in CREDIT}},
        'process_logical_read_bytes': after[0]-before[0], 'process_logical_write_bytes': after[1]-before[1],
        'candidate_only': True, 'formal_pit': False, 'training_authorized': False,
        'cloud_upload_authorized': False, 'limitations': ['credit source version, market identity and units unverified',
        'retrospective balances do not establish prior-day official publication or historical PIT',
        'raw balances only; no credit-derived model features or training performed']}, sort_keys=True))


if __name__ == '__main__':
    main()
