"""私人 Colab 的 V27 單折擬合與登錄驗證，純合成資料。"""
from __future__ import annotations

import argparse
import base64
from decimal import Decimal
import gzip
import hashlib
import json
import re
import secrets
import sqlite3
import subprocess

from ml_module.research_trial_registry import canonical_hash
from scripts.research.colab_budget import initialize, reserve, settle
from scripts.research.run_colab_incremental import ROOT, invoke, usage
from scripts.research.v27_trial_registration import plan, register_completed, register_planned, verify_planned


def digest(raw):
    return hashlib.sha256(raw).hexdigest()


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--run-id', required=True)
    args = parser.parse_args()
    if not re.fullmatch(r'[a-z0-9-]+', args.run_id):
        raise ValueError('invalid run id')
    dist = ROOT / 'colab_distribution'
    files = {'worker.py': (dist / 'v27_tree_worker.py').read_bytes(),
             'v27_fit_guard.py': (dist / 'v27_fit_guard.py').read_bytes(),
             'stage2_features.py': (dist / 'v27_synthetic_fixture.py').read_bytes(),
             'input_license_manifest.json': b'{"synthetic_only":true}'}
    hashes = {name: digest(value) for name, value in files.items()}
    planned = {key: {**spec, 'synthetic_only': True, 'experiment_role': 'guard_integration',
                     'selected_fold': '2022', 'fixture_sha256': hashes['stage2_features.py']}
               for key, spec in plan(files, report_only=False).items()}
    before, _, active = usage()
    if active or before < Decimal('1'):
        raise RuntimeError('busy or insufficient CU')
    session = 'baldr-v27-' + secrets.token_hex(5)
    registry = ROOT / 'output/tasks/p0-ml-research-20261215/master_trial_registry_v2.jsonl'
    budget = ROOT / 'output/tasks/colab-budget-20261215/budget.sqlite'
    with sqlite3.connect(budget) as db:
        initialize(db, 2500)
        reserve(db, session, 100)
        print('session', session, 'remaining_before', before, flush=True)
        try:
            if register_planned(registry, session, planned) != len(planned):
                raise ValueError('duplicate synthetic plan')
            verify_planned(registry, session, planned)
            proof = {'schema': 'baldr.v27.fit-plan.v1', 'session': session, 'family': 'v27_trees',
                     'worker_sha256': hashes['worker.py'], 'guard_sha256': hashes['v27_fit_guard.py'],
                     'registry_plan_sha256': canonical_hash(planned),
                     'plan_status': 'registered_not_proof_of_fit', 'fit_keys': sorted(planned)}
            encoded = {name: base64.b64encode(value).decode() for name, value in files.items()}
            packed = base64.b64encode(gzip.compress(json.dumps(encoded, sort_keys=True).encode(), mtime=0)).decode()
            invoke(['new', '--session', session, '--high-mem'], timeout=150)
            _, rate, active = usage()
            if active != 1 or rate / 2 > Decimal('1'):
                raise RuntimeError('CU projection or active sessions')
            verify_planned(registry, session, planned)
            code = f'packed={packed!r}\nhashes={hashes!r}\nproof={proof!r}\n' + """
import base64, gzip, hashlib, importlib.util, json, os, pathlib, sys
root=pathlib.Path('/content/baldr-v27-synthetic')
root.mkdir(exist_ok=True)
(root/'data').mkdir(exist_ok=True)
sources=json.loads(gzip.decompress(base64.b64decode(packed)))
assert set(sources)==set(hashes)
for name,value in sources.items():
    blob=base64.b64decode(value,validate=True)
    assert hashlib.sha256(blob).hexdigest()==hashes[name]
    (root/name).write_bytes(blob)
plan_path=root/'fit_plan.json'
plan_path.write_text(json.dumps(proof,sort_keys=True))
os.environ['BALDR_V27_PLAN_PATH']=str(plan_path)
os.environ['BALDR_V27_SESSION']=proof['session']
os.environ['OMP_NUM_THREADS']='2'
os.environ['OPENBLAS_NUM_THREADS']='1'
sys.path.insert(0,str(root))
spec=importlib.util.spec_from_file_location('v27_synthetic_worker',root/'worker.py')
worker=importlib.util.module_from_spec(spec)
spec.loader.exec_module(worker)
worker.FOLDS=(('2022','2022'),)
os.chdir(root)
worker.main()
report=(root/'report.json.gz').read_bytes()
print('BALDR_V27_SYNTHETIC='+json.dumps(dict(sha256=hashlib.sha256(report).hexdigest(),
      report=base64.b64encode(report).decode(),hashes=hashes,synthetic_only=True)))
"""
            response = invoke(['exec', '--session', session, '--timeout', '120'], code.encode(), timeout=135)
            matches = re.findall(r'BALDR_V27_SYNTHETIC=(\{[^\n]+\})', response)
            if len(matches) != 1:
                raise RuntimeError('missing synthetic receipt')
            result = json.loads(matches[0])
            report = base64.b64decode(result['report'], validate=True)
            if result['hashes'] != hashes or result['synthetic_only'] is not True or digest(report) != result['sha256']:
                raise ValueError('synthetic receipt mismatch')
            document = json.loads(gzip.decompress(report))
            if set(document.get('folds', {})) != {'2022'} or len(document['folds']['2022']['fits']) != 10:
                raise ValueError('unexpected synthetic fit count')
            # 保留獨立可重讀的報告與純合成程式；不保存市場資料。
            out = ROOT / 'output/tasks/p0-ml-research-20261215/v27_synthetic_reports' / session
            out.mkdir(parents=True, exist_ok=False)
            with (out / 'report.json.gz').open('xb') as stream:
                stream.write(report)
            for name, raw in files.items():
                with (out / name).open('xb') as stream:
                    stream.write(raw)
            manifest = {'schema': 'baldr.v27.synthetic-receipt.v1', 'session': session,
                        'synthetic_only': True, 'source_hashes': hashes,
                        'plan_sha256': proof['registry_plan_sha256'], 'report_sha256': result['sha256'],
                        'planned': len(planned), 'reported_fits': 10}
            with (out / 'receipt.json').open('x', encoding='utf8') as stream:
                json.dump(manifest, stream, sort_keys=True, separators=(',', ':'))
            if digest((out / 'report.json.gz').read_bytes()) != result['sha256']:
                raise ValueError('saved report hash mismatch')
            completed = register_completed(registry, session, planned, report, result['sha256'], report_only=False)
            if completed != 10:
                raise ValueError('synthetic fit registration incomplete')
            print(json.dumps({'session': session, 'synthetic_only': True, 'planned': len(planned),
                              'completed': completed, 'report_sha256': result['sha256'],
                              'hashes': hashes, 'receipt_dir': str(out.relative_to(ROOT)).replace('\\', '/'),
                              'formal_pit': False, 'promotion_eligible': False}), flush=True)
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
                print('remaining_after', after, 'active', active, flush=True)
                if active == 0:
                    if after <= before:
                        settle(db, session, int(((before-after)*100).to_integral_value(rounding='ROUND_CEILING')))
                    break


if __name__ == '__main__':
    main()
