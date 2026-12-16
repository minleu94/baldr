"""私人 Colab 上驗證 V27 計畫防呆，不傳市場資料或執行擬合。"""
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

from scripts.research.colab_budget import initialize, reserve, settle
from scripts.research.run_colab_incremental import ROOT, invoke, usage


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--run-id', required=True)
    args = parser.parse_args()
    if not re.fullmatch(r'[a-z0-9-]+', args.run_id):
        raise ValueError('invalid run id')
    names = ('v27_fit_guard.py', 'v27_tree_worker.py', 'v27_horizons.py')
    raw = {name: (ROOT / 'colab_distribution' / name).read_bytes() for name in names}
    hashes = {name: hashlib.sha256(value).hexdigest() for name, value in raw.items()}
    encoded = {name: base64.b64encode(value).decode() for name, value in raw.items()}
    packed = base64.b64encode(gzip.compress(json.dumps(encoded, sort_keys=True).encode(), mtime=0)).decode()
    before, _, active = usage()
    if active or before < Decimal('1'):
        raise RuntimeError('busy or insufficient CU')
    session = 'baldr-v27-' + secrets.token_hex(5)
    budget = ROOT / 'output/tasks/colab-budget-20261215/budget.sqlite'
    with sqlite3.connect(budget) as db:
        initialize(db, 2500)
        reserve(db, session, 100)
        print('session', session, 'remaining_before', before, flush=True)
        try:
            invoke(['new', '--session', session, '--high-mem'], timeout=150)
            _, rate, active = usage()
            if active != 1 or rate / 2 > Decimal('1'):
                raise RuntimeError('CU projection or active sessions')
            code = f'packed={packed!r}\nhashes={hashes!r}\nsession={session!r}\n' + """
import base64, gzip, hashlib, importlib, json, os, pathlib, sys
root=pathlib.Path('/content/baldr-v27-guard')
root.mkdir(exist_ok=True)
sources=json.loads(gzip.decompress(base64.b64decode(packed)))
assert set(sources)==set(hashes)
for name, value in sources.items():
    blob=base64.b64decode(value,validate=True)
    assert hashlib.sha256(blob).hexdigest()==hashes[name]
    (root/name).write_bytes(blob)
sys.path.insert(0,str(root))
guard=importlib.import_module('v27_fit_guard')
tree=importlib.import_module('v27_tree_worker')
horizons=importlib.import_module('v27_horizons')
os.environ.pop('BALDR_V27_PLAN_PATH',None)
os.environ.pop('BALDR_V27_SESSION',None)
rejected=[]
for name, entry in [('trees',tree.main),('horizons',horizons.run)]:
    try: entry()
    except ValueError as exc:
        assert str(exc)=='registered fit plan required'
        rejected.append(name)
    else: raise AssertionError('unregistered worker accepted')
folds=('2022','2023','2024','2025')
tree_keys=sorted(f'{f}:{m}_{p}' for f in folds for p in ('price','flow','quarter','combined','full') for m in ('hgb','lgbm'))
horizon_keys=sorted(f'{f}-H{h}:{m}' for f in folds for h in (5,10,20,60,120,180,240,360)
                    for m in ('hgb','lgbm','ridge')+(('core',) if h>=120 else ()))
os.environ['BALDR_V27_SESSION']=session
plan_path=root/'fit_plan.json'
os.environ['BALDR_V27_PLAN_PATH']=str(plan_path)
accepted={}
for family, worker, keys in [('v27_trees','v27_tree_worker.py',tree_keys),
                             ('v27_horizons','v27_horizons.py',horizon_keys)]:
    plan={'schema':'baldr.v27.fit-plan.v1','session':session,'family':family,
          'worker_sha256':hashes[worker],'guard_sha256':hashes['v27_fit_guard.py'],
          'registry_plan_sha256':'a'*64,'plan_status':'registered_not_proof_of_fit','fit_keys':keys}
    plan_path.write_text(json.dumps(plan))
    approved=guard.load_plan(str(root/worker),family)
    guard.require_fit(approved,keys[0])
    try: guard.require_fit(approved,'unregistered')
    except ValueError: pass
    else: raise AssertionError('unregistered key accepted')
    accepted[family]=len(approved)
print('BALDR_V27_GUARD='+json.dumps(dict(hashes=hashes,rejected=rejected,accepted=accepted,
                                          fit_count=0,synthetic_plan=True)))
"""
            response = invoke(['exec', '--session', session, '--timeout', '90'], code.encode(), timeout=105)
            matches = re.findall(r'BALDR_V27_GUARD=(\{[^\n]+\})', response)
            if len(matches) != 1:
                raise RuntimeError('missing guard receipt')
            result = json.loads(matches[0])
            if (result['hashes'] != hashes or result['rejected'] != ['trees', 'horizons']
                    or result['accepted'] != {'v27_trees': 40, 'v27_horizons': 112}
                    or result['fit_count'] != 0 or result['synthetic_plan'] is not True):
                raise ValueError('guard receipt mismatch')
            print(json.dumps(result), flush=True)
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
