"""私有 Colab 上重建兩版價量覆蓋；不擬合模型、不下載逐列資料。"""
from decimal import Decimal, ROUND_CEILING
import hashlib
import json
import secrets
import sqlite3
import subprocess
import time

from scripts.research.colab_budget import initialize, reserve, settle
from scripts.research.run_colab_incremental import ROOT, invoke, usage
from scripts.research.run_v27_trees import digest, inputs, transfer
from scripts.research.v27_warmup_source import transform

OLD_SHA = 'd0f01ce9683c83d50043c01df980e241311f9f4e0a77150aa908dc26b3075506'
HISTORICAL_240_SHA = 'c3578a7c706ec200aa30e622c8d98377cbedf31d61e27494f9ef67ef68df1c92'


def historical_240_source(current: bytes) -> bytes:
    """從新增的成交量保守規則重建舊實驗來源；雜湊不符就拒絕。"""
    newer = ("            day_factor = action_factors.get(day, Decimal(1))\n"
             "            pending_factor *= day_factor\n"
             "            if day_factor != 1:\n"
             "                # 價格係數不區分換股與現金股利，股數單位不明時保守重暖機。\n"
             "                volumes = []\n").encode('utf8')
    older = b'            pending_factor *= action_factors.get(day, Decimal(1))\n'
    before = b"            if len(volumes) >= 20:\n                features['average_volume_20'] = sum(volumes[-20:]) / 20\n"
    after = b"                features['average_volume_20'] = sum(volumes[-20:]) / 20\n"
    if current.count(newer) != 1 or current.count(before) != 1:
        raise ValueError('無法重建歷史成交量規則')
    historical = current.replace(newer, older, 1).replace(before, after, 1)
    if hashlib.sha256(historical).hexdigest() != HISTORICAL_240_SHA:
        raise ValueError('歷史來源雜湊不符')
    return historical

WORKER = b'''
import gc, hashlib, json, os, subprocess, sys
from pathlib import Path
root = Path('/content/baldr-high240')
child = """import hashlib, json, numpy as np
from pathlib import Path
import stage2_features as sf
data=sf.build_dataset(Path('data'),Path('input_license_manifest.json'))
idx=sf.FEATURE_NAMES.index('distance_high_240')
days=data['days']
finite=np.isfinite(data['X'][:,idx])
summary={}
for name,lo,hi in [('2022','2022-01-01','2022-12-31'),('2023','2023-01-01','2023-12-31'),('2024','2024-01-01','2024-12-31'),('2025-26','2025-01-01','2026-10-05')]:
    mask=(days>=lo)&(days<=hi)
    summary[name]={'rows':int(mask.sum()),'finite':int((finite&mask).sum())}
identity=hashlib.sha256()
for day,symbol in zip(days,data['symbols'],strict=True):
    identity.update((str(day)+'|'+str(symbol)+'\\\\n').encode())
print('COVERAGE='+json.dumps({'shape':list(data['X'].shape),'identity_sha256':identity.hexdigest(),'folds':summary}))
"""
results={}
for mode in ('old61','new240'):
    (root/'research_causal_price_features.py').write_bytes((root/(mode+'.py')).read_bytes())
    env=dict(os.environ,PYTHONDONTWRITEBYTECODE='1',OMP_NUM_THREADS='4',OPENBLAS_NUM_THREADS='1',MKL_NUM_THREADS='1')
    proc=subprocess.run([sys.executable,'-c',child],cwd=root,env=env,capture_output=True,text=True,timeout=720)
    if proc.returncode:
        print('CHILD_FAILURE='+json.dumps({'mode':mode,'rc':proc.returncode,'tail':proc.stderr[-3000:]}),flush=True)
        raise SystemExit(1)
    matches=[line[9:] for line in proc.stdout.splitlines() if line.startswith('COVERAGE=')]
    if len(matches)!=1: raise ValueError('coverage response')
    results[mode]=json.loads(matches[0])
    gc.collect()
if results['old61']['identity_sha256'] != results['new240']['identity_sha256']:
    raise ValueError('candidate identity mismatch')
print('FINAL='+json.dumps(results),flush=True)
'''


def retry_safe(fn, *args, **kwargs):
    """只用於可重試的初始化、狀態讀取與內容定址上傳。"""
    for attempt in range(4):
        try:
            return fn(*args, **kwargs)
        except (RuntimeError, subprocess.TimeoutExpired):
            if attempt == 3:
                raise
            time.sleep(3 * (attempt + 1))


def main():
    files = inputs()
    files['stage2_features.py'] = transform(files['stage2_features.py'], legacy_volume=True)
    files['causal_adjusted_prices.py'] = (ROOT / 'colab_distribution/causal_adjusted_prices.py').read_bytes()
    new = historical_240_source((ROOT / 'ml_module/research_causal_price_features.py').read_bytes())
    old = new.replace(b'if n >= 240:', b'if n >= 61:', 1)
    if hashlib.sha256(old).hexdigest() != OLD_SHA or new.count(b'if n >= 240:') != 1:
        raise ValueError('feature source provenance mismatch')
    files['old61.py'], files['new240.py'], files['coverage_worker.py'] = old, new, WORKER
    files.pop('worker.py')
    hashes = {name: digest(raw) for name, raw in files.items()}
    session = 'baldr-high240-' + secrets.token_hex(5)
    before, _, active = usage()
    if active or before < Decimal(1):
        raise RuntimeError('busy or insufficient CU')
    budget_path = ROOT / 'output/tasks/colab-budget-20261215/budget.sqlite'
    with sqlite3.connect(budget_path) as db:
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
                       b"from pathlib import Path\nr=Path('/content/baldr-high240'); r.mkdir(exist_ok=True); (r/'data').mkdir(exist_ok=True)",
                       timeout=75)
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
r=pathlib.Path('/content/baldr-high240')
for name, labels in parts.items():
    with (r/name).open('wb') as f:
        for label in labels:
            raw=(pathlib.Path('/content')/label).read_bytes()
            assert hashlib.sha256(raw).hexdigest()==label
            f.write(raw)
    assert hashlib.sha256((r/name).read_bytes()).hexdigest()==hashes[name]
print('ASSEMBLY_COMPLETE', flush=True)
os.execv(sys.executable,[sys.executable,'-u','coverage_worker.py'])
'''
            code = f'assembly={assembly!r}\n' + '''
import pathlib, subprocess, sys
r=pathlib.Path('/content/baldr-high240')
if 'high240_proc' not in globals():
    (r/'assemble.py').write_text(assembly)
    with (r/'run.log').open('wb') as log:
        high240_proc=subprocess.Popen([sys.executable,'-u','assemble.py'],cwd=r,stdout=log,stderr=subprocess.STDOUT)
print('STARTED',high240_proc.pid)
'''
            retry_safe(invoke, ['exec', '--session', session, '--timeout', '60'], code.encode(), timeout=75)
            deadline = time.monotonic() + 1500
            while time.monotonic() < deadline:
                time.sleep(10)
                try:
                    reply = invoke(['exec', '--session', session, '--timeout', '60'],
                                   b"print('RESULT='+str(high240_proc.poll())); print((r/'run.log').read_text()[-5000:])",
                                   timeout=75)
                except (RuntimeError, subprocess.TimeoutExpired):
                    continue
                if 'RESULT=None' in reply:
                    continue
                if 'RESULT=0' not in reply:
                    raise RuntimeError('remote coverage failed: ' + reply[-1200:])
                lines = [line[6:] for line in reply.splitlines() if line.startswith('FINAL=')]
                if len(lines) != 1:
                    raise ValueError('missing coverage result')
                result = json.loads(lines[0])
                print(json.dumps({'session': session, 'input_hashes': hashes, 'result': result,
                                  'candidate_only': True, 'formal_pit': False,
                                  'promotion_eligible': False}, ensure_ascii=False), flush=True)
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
                settle(db, session, int(((before - after) * 100).to_integral_value(rounding=ROUND_CEILING)))


if __name__ == '__main__':
    main()
