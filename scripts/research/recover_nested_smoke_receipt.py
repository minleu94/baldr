"""Recover a completed synthetic Colab receipt from a retained runner log."""
import hashlib
import json
from pathlib import Path
import re

from ml_module.research_trial_registry import append_records, canonical_hash, make_record
from scripts.research.run_nested_colab_smoke import ROOT, validate_test_summary

LOG = ROOT / 'output/tasks/p0-ml-research-20261215/evidence/h20-nested-transfer-colab-v1/main.log'
REGISTRY = ROOT / 'output/tasks/p0-ml-research-20261215/master_trial_registry_v2.jsonl'
SESSION = 'baldr-nested-620cc54427'


def main():
    raw = LOG.read_bytes()
    results = [json.loads(line) for line in raw.decode('utf-8').splitlines()
               if line.startswith('{') and 'h20_receipt' in line]
    plans = [json.loads(line) for line in REGISTRY.read_text(encoding='utf8').splitlines()]
    plans = [item for item in plans if item.get('run_id') == SESSION
             and item.get('fit_key') == 'planned:synthetic-smoke']
    if len(results) != 1 or len(plans) != 1:
        raise ValueError('missing or ambiguous retained result or plan')
    result, plan = results[0], plans[0]
    hashes = plan['spec']['source_hashes']
    if result['rc'] != 0 or not validate_test_summary(result['stdout']) or result['hashes'] != hashes:
        raise ValueError('test result or source hashes mismatch')
    rows = []
    for key, run, outer, folds in (('receipt', SESSION, 'outer-1', 2),
                                   ('h20_receipt', SESSION + '-h20', 'h20-outer-1', None)):
        receipt = result[key]
        selected = receipt['selected_spec']
        if (selected not in ('hgb', 'lgbm') or not re.fullmatch('[0-9a-f]{64}', receipt['outer_sha256'])):
            raise ValueError('invalid frozen prediction receipt')
        if key == 'h20_receipt':
            folds = receipt['inner_folds']
            if (type(folds) is not int or folds < 2 or receipt['signals'] != 3 or receipt['filled'] != 3
                    or receipt['holding_sessions'] != 20 or receipt['synthetic_pbo_splits'] != 2):
                raise ValueError('invalid H20 receipt')
        elif (receipt['selection_metric'] != 'top_n_mean_target' or receipt['top_n'] != 1
              or receipt['sleeve_signal_count'] != 3 or receipt['sleeve_trade_count'] != 3
              or receipt['sleeve_hac_n'] != 26 or receipt['sleeve_dsr_n'] != 26
              or receipt['sleeve_candidate_only'] is not True):
            raise ValueError('invalid nested receipt')
        fits = {f'inner:{i}:{family}' for i in range(folds) for family in ('hgb', 'lgbm')}
        fits.add(f'outer:{selected}')
        expected = {f'{outer}:{status}:{fit}' for fit in fits for status in ('planned', 'fit_succeeded')}
        entries = receipt['rows']
        if (len(entries) != len(expected) or {item['fit_key'] for item in entries} != expected
                or any(item['run_id'] != run or item['spec']['input_hashes'] != hashes
                       or item['canonical_spec_hash'] != canonical_hash(item['spec']) for item in entries)):
            raise ValueError('fit receipts mismatch')
        rows.extend(entries)
    rows.append(make_record(run_id=SESSION, fit_key='completed:synthetic-smoke', spec=plan['spec'],
                            evidence={'retained_log_sha256': hashlib.sha256(raw).hexdigest()},
                            details={'status': 'test_passed_recovered_from_runner_log'}))
    count = append_records(REGISTRY, rows, required_existing=(plan,))
    print(json.dumps({'appended': count, 'fit_events': len(rows) - 1,
                      'log_sha256': hashlib.sha256(raw).hexdigest(), 'session': SESSION,
                      'scope': 'synthetic only; recovered after local summary check failed'}))


if __name__ == '__main__':
    main()
