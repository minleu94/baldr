"""在私人 Colab 比較舊／新版成交股數覆蓋；不擬合、不取回逐列資料。"""
from decimal import Decimal, ROUND_CEILING
import hashlib
import json
import secrets
import sqlite3
import subprocess
import time

from scripts.research.colab_budget import initialize, reserve, settle
from scripts.research.run_colab_high240_coverage import historical_240_source, retry_safe
from scripts.research.run_colab_incremental import ROOT, invoke, usage
from scripts.research.run_v27_trees import digest, inputs, transfer
from scripts.research.v27_warmup_source import transform

WORKER = b'''
import gc, hashlib, json, os, subprocess, sys
from pathlib import Path
root=Path('/content/baldr-volume')
child="""import hashlib, json, numpy as np
from pathlib import Path
import stage2_features as sf
data=sf.build_dataset(Path('data'),Path('input_license_manifest.json'))
days=data['days']; valid=np.isfinite(data['avgvol20']); out={}
for name,lo,hi in [('2022','2022-01-01','2022-12-31'),('2023','2023-01-01','2023-12-31'),('2024','2024-01-01','2024-12-31'),('2025-26','2025-01-01','2026-10-05')]:
    mask=(days>=lo)&(days<=hi)
    out[name]={'rows':int(mask.sum()),'finite':int((valid&mask).sum())}
identity=hashlib.sha256()
for day,symbol in zip(days,data['symbols'],strict=True):
    identity.update((str(day)+'|'+str(symbol)+'\\\\n').encode())
print('COVERAGE='+json.dumps({'shape':list(data['X'].shape),'identity_sha256':identity.hexdigest(),'folds':out}))
"""
results={}
for mode in ('old','new'):
    (root/'stage2_features.py').write_bytes((root/(mode+'_stage.py')).read_bytes())
    (root/'research_causal_price_features.py').write_bytes((root/(mode+'_features.py')).read_bytes())
    env=dict(os.environ,PYTHONDONTWRITEBYTECODE='1',OMP_NUM_THREADS='4',OPENBLAS_NUM_THREADS='1',MKL_NUM_THREADS='1')
    p=subprocess.run([sys.executable,'-c',child],cwd=root,env=env,capture_output=True,text=True,timeout=720)
    if p.returncode:
        print('CHILD_FAILURE='+json.dumps({'mode':mode,'rc':p.returncode,'tail':p.stderr[-3000:]}),flush=True)
        raise SystemExit(1)
    matches=[line[9:] for line in p.stdout.splitlines() if line.startswith('COVERAGE=')]
    if len(matches)!=1: raise ValueError('coverage response')
    results[mode]=json.loads(matches[0]); gc.collect()
if results['old']['identity_sha256'] != results['new']['identity_sha256']:
    raise ValueError('candidate identity mismatch')
print('FINAL='+json.dumps(results),flush=True)
'''


def main():
    files = inputs()
    original = files.pop('stage2_features.py')
    current = (ROOT / 'ml_module/research_causal_price_features.py').read_bytes()
    old = historical_240_source(current)
    files.update({'old_stage.py': transform(original, legacy_volume=True), 'new_stage.py': transform(original),
                  'old_features.py': old, 'new_features.py': current, 'coverage_worker.py': WORKER,
                  'causal_adjusted_prices.py': (ROOT / 'colab_distribution/causal_adjusted_prices.py').read_bytes()})
    files.pop('worker.py')
    hashes = {name: digest(raw) for name, raw in files.items()}
    session = 'baldr-volume-' + secrets.token_hex(5)
    before, _, active = usage()
    if active or before < Decimal(1):
        raise RuntimeError('busy or insufficient CU')
    with sqlite3.connect(ROOT / 'output/tasks/colab-budget-20261215/budget.sqlite') as db:
        initialize(db, 2500)
        reserve(db, session, 100)
        attempted = False
        try:
            print('session', session, 'remaining_before', before, flush=True)
            attempted = True
            invoke(['new', '--session', session, '--high-mem'], timeout=150)
            _, rate, active = usage()
            if active != 1 or rate / 2 > Decimal(1):
                raise RuntimeError('CU projection')
            retry_safe(invoke, ['exec', '--session', session, '--timeout', '60'],
                       b"from pathlib import Path\nr=Path('/content/baldr-volume'); r.mkdir(exist_ok=True); (r/'data').mkdir(exist_ok=True)", timeout=75)
            parts = {}
            for name, raw in files.items():
                parts[name] = []
                for offset in range(0, len(raw), 16 * 1024 * 1024):
                    chunk = raw[offset:offset + 16 * 1024 * 1024]
                    label = digest(chunk)
                    retry_safe(transfer, session, label, chunk)
                    parts[name].append(label)
                print('uploaded', name, len(raw), flush=True)
            assembly = f'parts={parts!r}\nhashes={hashes!r}\n' + '''
import hashlib, os, pathlib, sys
r=pathlib.Path('/content/baldr-volume')
for name, labels in parts.items():
    with (r/name).open('wb') as f:
        for label in labels:
            raw=(pathlib.Path('/content')/label).read_bytes()
            assert hashlib.sha256(raw).hexdigest()==label
            f.write(raw)
    assert hashlib.sha256((r/name).read_bytes()).hexdigest()==hashes[name]
print('ASSEMBLY_COMPLETE',flush=True)
os.execv(sys.executable,[sys.executable,'-u','coverage_worker.py'])
'''
            code = f'assembly={assembly!r}\n' + '''
import pathlib, subprocess, sys
r=pathlib.Path('/content/baldr-volume')
if 'volume_proc' not in globals():
    (r/'assemble.py').write_text(assembly)
    with (r/'run.log').open('wb') as log:
        volume_proc=subprocess.Popen([sys.executable,'-u','assemble.py'],cwd=r,stdout=log,stderr=subprocess.STDOUT)
print('STARTED',volume_proc.pid)
'''
            retry_safe(invoke, ['exec', '--session', session, '--timeout', '60'], code.encode(), timeout=75)
            deadline = time.monotonic() + 1500
            while time.monotonic() < deadline:
                time.sleep(10)
                try:
                    reply = invoke(['exec', '--session', session, '--timeout', '60'],
                                   b"print('RESULT='+str(volume_proc.poll())); print((r/'run.log').read_text()[-5000:])", timeout=75)
                except (RuntimeError, subprocess.TimeoutExpired):
                    continue
                if 'RESULT=None' in reply:
                    continue
                if 'RESULT=0' not in reply:
                    raise RuntimeError('remote coverage failed: ' + reply[-1200:])
                lines = [line[6:] for line in reply.splitlines() if line.startswith('FINAL=')]
                if len(lines) != 1:
                    raise ValueError('missing coverage result')
                print(json.dumps({'session': session, 'input_hashes': hashes, 'result': json.loads(lines[0]),
                                  'candidate_only': True, 'formal_pit': False, 'promotion_eligible': False},
                                 ensure_ascii=False), flush=True)
                break
            else:
                raise TimeoutError('coverage deadline')
        finally:
            if attempted:
                invoke(['stop', '--session', session], timeout=40)
            after, _, active = usage()
            print('remaining_after', after, 'active', active, flush=True)
            if active != 0:
                raise RuntimeError('verify session release')
            if after <= before:
                settle(db, session, int(((before-after)*100).to_integral_value(rounding=ROUND_CEILING)))


if __name__ == '__main__':
    main()
