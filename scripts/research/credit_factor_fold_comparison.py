"""唯讀固定候選，在記憶體建立同池折次；不執行擬合或授資格。"""
from datetime import date
import gc
import hashlib
import json

from ml_module.research_exploratory_cv import prepare_fold
from scripts.research.audit_sleeve_replay_inputs import read_pinned
from scripts.research.build_universe_top300_diff import process_io
from scripts.research.credit_flow_fold_view import FACTOR, FACTOR_SHA, FLOW, FLOW_SHA, join_factor_day
from scripts.research.map_historical_chip_lags import CALENDAR, calendar_days


def main():
    before = process_io()
    base = read_pinned(FLOW, FLOW_SHA)
    factor = read_pinned(FACTOR, FACTOR_SHA)
    if (factor['metadata']['formal_pit'] is not False
            or factor['metadata']['training_authorized'] is not False
            or factor['metadata']['cloud_upload_authorized'] is not False):
        raise ValueError('factor scope mismatch')
    if len(base['days']) != len(factor['days']):
        raise ValueError('calendar length mismatch')
    sessions = calendar_days(CALENDAR.read_bytes())
    for batch, credit in zip(base['days'], factor['days'], strict=True):
        batch['rows'] = list(join_factor_day(batch, credit, sessions))
    del factor
    gc.collect()
    test = [date.fromisoformat(day['day']) for day in base['days'] if day['group'] == 'test']
    if not test or any(day.year != 2022 for day in test):
        raise ValueError('unexpected outer period')
    results = {}
    for lag in ('1', '2'):
        expected = None
        for mode in ('price', 'flow', 'flow_credit'):
            kwargs = {'require_credit_lag': lag}
            if mode == 'price':
                kwargs['require_flow_lag'] = lag
            else:
                kwargs['flow_lag'] = lag
            fold = prepare_fold(base, start=min(test), end=max(test), purge_sessions=20,
                                feature_mode=mode, **kwargs)
            identities = {}
            for name in ('train', 'predict'):
                digest = hashlib.sha256()
                for row in fold[name]:
                    digest.update((row['decision_at'].isoformat() + '\t' + row['symbol'] + '\n').encode())
                identities[name] = {'count': len(fold[name]), 'sha256': digest.hexdigest()}
            if expected is None:
                expected = identities
            elif identities != expected:
                raise ValueError('comparison pools differ')
            results[lag + ':' + mode] = {'identities': identities, 'counts': fold['counts'],
                                          'feature_names': fold['feature_names']}
            del fold
            gc.collect()
    after = process_io()
    print(json.dumps({'results': results, 'input_hashes': {'price_flow': FLOW_SHA, 'credit_factor': FACTOR_SHA},
        'process_logical_read_bytes': after[0]-before[0], 'process_logical_write_bytes': after[1]-before[1],
        'candidate_only': True, 'formal_pit': False, 'training_authorized': False,
        'cloud_upload_authorized': False, 'promotion_eligible': False}, sort_keys=True))


if __name__ == '__main__':
    main()
