"""私有 Colab 合成資料接線測試；不傳市場資料。"""
from __future__ import annotations

import argparse
import base64
from decimal import Decimal
import gzip
import hashlib
import json
from pathlib import Path
import re
import secrets
import sqlite3
import subprocess

from ml_module.research_trial_registry import append_records, canonical_hash, make_record
from scripts.research.colab_budget import initialize, reserve, settle
from scripts.research.run_colab_incremental import ROOT, invoke, usage
from scripts.research.run_v27_trees import transfer

FILES = ('feature_eligibility', 'pit_interval_qualification', 'research_feature_matrix_qualification',
         'research_outcome_labels', 'research_training_dataset', 'research_frozen_evaluation',
         'research_selected_evaluation', 'research_nested_selection', 'research_nested_registry',
         'research_trial_registry', 'research_nested_trees', 'research_capital_exchange',
         'research_exit_settlement', 'research_sleeve_backtest', 'research_frozen_sleeve_bridge',
         'research_daily_diagnostics', 'research_liquidity_slippage', 'research_capital_trade_reconciliation',
         'research_pit_coverage', 'research_coverage_upload', 'research_causal_price_features',
         'research_price_asof_assembly', 'research_nested_coverage_gate')


def pack_sources(sources: dict[str, bytes]) -> str:
    """壓縮純程式來源，逐檔雜湊仍於遠端重核。"""
    encoded = {name: base64.b64encode(raw).decode('ascii') for name, raw in sorted(sources.items())}
    payload = json.dumps(encoded, sort_keys=True, separators=(',', ':')).encode('ascii')
    return base64.b64encode(gzip.compress(payload, compresslevel=6, mtime=0)).decode('ascii')


def validate_test_summary(stdout: str) -> bool:
    """Accept added tests, but never accept skipped or incomplete remote runs."""
    summaries = re.findall(r'(?m)^([0-9]+) passed(?:, ([^\n]+))? in [^\n]+$', stdout)
    return (len(summaries) == 1 and int(summaries[0][0]) >= 63
            and (not summaries[0][1] or re.fullmatch(r'[0-9]+ warnings?', summaries[0][1]) is not None))


def persist_verified_result(registry, planned, rows, *, session, plan, digest, tests_passed):
    """先保存已核驗擬合，再依整體測試結果登錄狀態。"""
    append_records(registry, rows, required_existing=(planned,))
    if not tests_passed:
        failed = make_record(run_id=session, fit_key='audit:synthetic-smoke-failed', spec=plan,
                             evidence={'result_sha256': digest},
                             details={'status': 'test_failed_fit_receipts_recovered'})
        append_records(registry, [failed], required_existing=(planned,))
        raise RuntimeError('smoke tests failed or skipped')
    completed = make_record(run_id=session, fit_key='completed:synthetic-smoke', spec=plan,
                            evidence={'result_sha256': digest}, details={'status': 'test_passed'})
    append_records(registry, [completed], required_existing=(planned,))


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--run-id', required=True)
    args = parser.parse_args()
    if not re.fullmatch(r'[a-z0-9-]+', args.run_id):
        raise ValueError('invalid run identity')
    sources = {f'ml_module/{name}.py': (ROOT / f'ml_module/{name}.py').read_bytes() for name in FILES}
    sources['tests/test_research_nested_selection.py'] = (ROOT / 'tests/test_research_nested_selection.py').read_bytes()
    sources['tests/test_research_daily_diagnostics.py'] = (ROOT / 'tests/test_research_daily_diagnostics.py').read_bytes()
    sources['tests/test_research_liquidity_slippage.py'] = (ROOT / 'tests/test_research_liquidity_slippage.py').read_bytes()
    sources['tests/test_research_sleeve_backtest.py'] = (ROOT / 'tests/test_research_sleeve_backtest.py').read_bytes()
    sources['tests/test_research_h20_nested_sleeve.py'] = (ROOT / 'tests/test_research_h20_nested_sleeve.py').read_bytes()
    sources['tests/test_research_pit_coverage.py'] = (ROOT / 'tests/test_research_pit_coverage.py').read_bytes()
    sources['tests/test_research_price_asof_assembly.py'] = (ROOT / 'tests/test_research_price_asof_assembly.py').read_bytes()
    sources['tests/test_research_causal_price_features.py'] = (ROOT / 'tests/test_research_causal_price_features.py').read_bytes()
    sources['tests/test_colab_incremental.py'] = (ROOT / 'tests/test_colab_incremental.py').read_bytes()
    for name in ('test_research_feature_matrix_qualification', 'test_research_training_dataset',
                 'test_research_coverage_upload', 'test_research_nested_coverage_gate'):
        sources[f'tests/{name}.py'] = (ROOT / f'tests/{name}.py').read_bytes()
    for name in ('colab_qualified_upload', 'run_colab_incremental', 'run_v27_trees',
                 'colab_io', 'colab_shards', 'colab_budget'):
        sources[f'scripts/research/{name}.py'] = (ROOT / f'scripts/research/{name}.py').read_bytes()
    sources['colab_distribution/incremental_worker.py'] = (ROOT / 'colab_distribution/incremental_worker.py').read_bytes()
    hashes = {name: hashlib.sha256(raw).hexdigest() for name, raw in sources.items()}
    packed_sources = pack_sources(sources)
    registry = ROOT / 'output/tasks/p0-ml-research-20261215/master_trial_registry_v2.jsonl'
    session = 'baldr-nested-' + secrets.token_hex(5)
    before, _, active = usage()
    if active or before < Decimal('1'):
        raise RuntimeError('busy or insufficient CU')
    plan = {'family': 'nested-synthetic-smoke', 'source_hashes': hashes,
            'fits': ['hgb-only-inner-0', 'hgb-only-inner-1', 'hgb-only-outer', 'lgbm-adapter',
                     'both-hgb-inner-0', 'both-hgb-inner-1', 'both-lgbm-inner-0',
                     'both-lgbm-inner-1', 'both-selected-outer'],
            'synthetic_only': True, 'sleeve_horizon': 1, 'sleeve_cost_policy': 'zero_synthetic_only',
            'additional_sleeve_test': 'h20_two_candidates_nonzero_costs_cscv',
            'h20_nested_test': 'synthetic_h20_labels_hgb_lgbm_nested_sleeve_and_pbo',
            'liquidity_sensitivity_test': 'prior_turnover_clock_calendar_and_notional_bound',
            'exit_event_test': 'verify_before_settlement_or_blocking_entry',
            'added_coverage_test': 'zero_eligible_and_joint_mask_block',
            'added_price_asof_test': 'source_clock_and_warmup_candidates_only',
            'incremental_fit_test': 'plan_persistence_failure_blocks_fit_synthetic_only',
            'diagnostics': ['nav_reconciliation', 'hac', 'dsr_sensitivity', 'cscv_pbo']}
    planned = make_record(run_id=session, fit_key='planned:synthetic-smoke', spec=plan,
                          evidence={'source_hashes': hashes}, details={'status': 'planned_not_proof_of_fit'})
    append_records(registry, [planned])
    budget_path = ROOT / 'output/tasks/colab-budget-20261215/budget.sqlite'
    with sqlite3.connect(budget_path) as db:
        initialize(db, 2500)
        reserve(db, session, 100)
        print('session', session, 'remaining_before', before, flush=True)
        try:
            invoke(['new', '--session', session, '--high-mem'], timeout=150)
            _, rate, active = usage()
            if active != 1 or rate / 2 > Decimal('1'):
                raise RuntimeError('CU projection or active sessions')
            print('source_bytes', sum(map(len, sources.values())), 'compressed_base64_bytes', len(packed_sources), flush=True)
            packed_bytes = packed_sources.encode('ascii')
            packed_hash = hashlib.sha256(packed_bytes).hexdigest()
            transfer(session, packed_hash, packed_bytes)
            code = f'packed_hash={packed_hash!r}\nhashes={hashes!r}\nsession={session!r}\n' + '''
import base64, gzip, hashlib, json, os, pathlib, subprocess, sys
packed=pathlib.Path('/content', packed_hash).read_bytes()
assert hashlib.sha256(packed).hexdigest()==packed_hash
sources={name:base64.b64decode(raw, validate=True) for name, raw in json.loads(gzip.decompress(base64.b64decode(packed)) ).items()}
assert set(sources)==set(hashes)
root=pathlib.Path('/content/baldr-nested-smoke')
for name, raw in sources.items():
    assert hashlib.sha256(raw).hexdigest()==hashes[name]
    path=root/name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(raw)
(root/'ml_module/__init__.py').touch()
receipt=root/'nested_receipt.json'
h20_receipt=root/'h20_receipt.json'
standalone_receipt=root/'standalone_receipt.json'
env=dict(os.environ, PYTHONPATH=str(root), OMP_NUM_THREADS='4', OPENBLAS_NUM_THREADS='1', MKL_NUM_THREADS='1',
         BALDR_NESTED_RECEIPT_PATH=str(receipt), BALDR_NESTED_RUN_ID=session,
         BALDR_H20_RECEIPT_PATH=str(h20_receipt),
         BALDR_STANDALONE_RECEIPT_PATH=str(standalone_receipt),
         BALDR_NESTED_SOURCE_HASHES=json.dumps(hashes))
proc=subprocess.run([sys.executable,'-m','pytest','tests/test_research_nested_selection.py',
                     'tests/test_research_daily_diagnostics.py','tests/test_research_liquidity_slippage.py',
                     'tests/test_research_sleeve_backtest.py',
                     'tests/test_research_h20_nested_sleeve.py',
                     'tests/test_research_feature_matrix_qualification.py',
                     'tests/test_research_training_dataset.py',
                     'tests/test_research_coverage_upload.py',
                     'tests/test_research_nested_coverage_gate.py',
                     'tests/test_colab_incremental.py::test_fit_never_starts_if_remote_plan_cannot_be_saved',
                     'tests/test_research_pit_coverage.py','tests/test_research_price_asof_assembly.py',
                     'tests/test_research_causal_price_features.py',
                     '-q','-o','addopts='],
                    cwd=root, env=env, capture_output=True, text=True, timeout=120)
import lightgbm, sklearn
print('BALDR_NESTED='+json.dumps(dict(rc=proc.returncode, stdout=proc.stdout[-5000:],
    stderr=proc.stderr[-1000:], sklearn=sklearn.__version__, lightgbm=lightgbm.__version__, hashes=hashes,
    receipt=json.loads(receipt.read_text()) if receipt.exists() else None,
    h20_receipt=json.loads(h20_receipt.read_text()) if h20_receipt.exists() else None,
    standalone_receipt=json.loads(standalone_receipt.read_text()) if standalone_receipt.exists() else None)))
'''
            response = invoke(['exec', '--session', session, '--timeout', '150'], code.encode(), timeout=165)
            matches = re.findall(r'BALDR_NESTED=(\{[^\n]+\})', response)
            if len(matches) != 1:
                raise RuntimeError('missing smoke response')
            result = json.loads(matches[0])
            print(json.dumps(result, ensure_ascii=False), flush=True)
            if result['hashes'] != hashes:
                raise ValueError('remote source hashes mismatch')
            tests_passed = result['rc'] == 0 and validate_test_summary(result['stdout'])
            receipt = result['receipt']
            selected = receipt['selected_spec']
            if (selected not in ('hgb', 'lgbm') or not re.fullmatch('[0-9a-f]{64}', receipt['outer_sha256'])
                    or receipt['selection_metric'] != 'top_n_mean_target' or receipt['top_n'] != 1
                    or receipt['sleeve_signal_count'] != 3 or receipt['sleeve_trade_count'] != 3
                    or receipt['sleeve_hac_n'] != 26 or receipt['sleeve_dsr_n'] != 26
                    or receipt['sleeve_candidate_only'] is not True):
                raise ValueError('invalid nested result')
            fit_keys = {f'inner:{i}:{family}' for i in range(2) for family in ('hgb', 'lgbm')}
            fit_keys.add(f'outer:{selected}')
            expected = {f'outer-1:{status}:{key}' for key in fit_keys for status in ('planned', 'fit_succeeded')}
            rows = receipt['rows']
            if (len(rows) != len(expected) or {row['fit_key'] for row in rows} != expected
                    or any(row['run_id'] != session or row['spec']['input_hashes'] != hashes
                           or row['spec']['selection_metric'] != 'top_n_mean_target'
                           or row['spec']['top_n'] != 1 or row['spec']['mode'] != 'main'
                           or row['spec']['stress'] is not None
                           or row['canonical_spec_hash'] != canonical_hash(row['spec']) for row in rows)):
                raise ValueError('invalid nested fit receipts')
            hgb_rows = receipt['hgb_only_rows']
            hgb_keys = {f'inner:{i}:hgb' for i in range(2)} | {'outer:hgb'}
            hgb_expected = {f'outer-1:{status}:{key}' for key in hgb_keys
                            for status in ('planned', 'fit_succeeded')}
            if (len(hgb_rows) != len(hgb_expected) or {row['fit_key'] for row in hgb_rows} != hgb_expected
                    or any(row['run_id'] != session + '-hgb-only' or row['spec']['input_hashes'] != hashes
                           or row['canonical_spec_hash'] != canonical_hash(row['spec']) for row in hgb_rows)):
                raise ValueError('invalid HGB-only fit receipts')
            h20 = result['h20_receipt']
            if (not isinstance(h20, dict) or h20.get('selected_spec') not in ('hgb', 'lgbm')
                    or not re.fullmatch('[0-9a-f]{64}', h20.get('outer_sha256', ''))
                    or type(h20.get('inner_folds')) is not int or h20['inner_folds'] < 2
                    or h20.get('signals') != 3 or h20.get('filled') != 3 or h20.get('holding_sessions') != 20
                    or h20.get('synthetic_pbo_splits') != 2):
                raise ValueError('invalid h20 nested result')
            h20_keys = {f'inner:{i}:{family}' for i in range(h20['inner_folds']) for family in ('hgb', 'lgbm')}
            h20_keys.add(f"outer:{h20['selected_spec']}")
            expected_h20 = {f'h20-outer-1:{status}:{key}' for key in h20_keys
                            for status in ('planned', 'fit_succeeded')}
            h20_rows = h20['rows']
            if (len(h20_rows) != len(expected_h20) or {row['fit_key'] for row in h20_rows} != expected_h20
                    or any(row['run_id'] != session + '-h20' or row['spec']['input_hashes'] != hashes
                           or row['canonical_spec_hash'] != canonical_hash(row['spec']) for row in h20_rows)):
                raise ValueError('invalid h20 fit receipts')
            standalone = result['standalone_receipt']
            standalone_rows = standalone['rows'] if isinstance(standalone, dict) else []
            if (len(standalone_rows) != 2 or {row['fit_key'] for row in standalone_rows}
                    != {'standalone:planned:lgbm', 'standalone:fit_succeeded:lgbm'}
                    or any(row['run_id'] != session + '-standalone-lgbm' or row['spec']['input_hashes'] != hashes
                           or row['canonical_spec_hash'] != canonical_hash(row['spec']) for row in standalone_rows)):
                raise ValueError('invalid standalone LightGBM fit receipts')
            digest = hashlib.sha256(matches[0].encode()).hexdigest()
            persist_verified_result(registry, planned, rows + hgb_rows + h20_rows + standalone_rows,
                                    session=session, plan=plan, digest=digest, tests_passed=tests_passed)
        finally:
            for _ in range(3):
                try:
                    invoke(['stop', '--session', session], timeout=40)
                except (RuntimeError, subprocess.TimeoutExpired):
                    pass
                try:
                    after, _, active = usage()
                except (RuntimeError, ValueError, subprocess.TimeoutExpired):
                    continue
                print('remaining_after', after, 'delta', before-after, 'active', active, flush=True)
                if active == 0:
                    if after <= before:
                        settle(db, session, int(((before-after)*100).to_integral_value(rounding='ROUND_CEILING')))
                    break
            else:
                raise RuntimeError('verify session release')


if __name__ == '__main__':
    main()
