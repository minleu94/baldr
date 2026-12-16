"""V27 固定六份研究資料，WSL tmpfs 傳輸，Colab 高記憶體 CPU 訓練。"""
from __future__ import annotations

import argparse
import base64
from decimal import Decimal
import gzip
import hashlib
import json
import os
from pathlib import Path
import re
import secrets
import sqlite3
import subprocess
import time

from scripts.research.run_colab_incremental import ROOT, invoke, usage
from scripts.research.colab_io import Meter

STAGE = ROOT / "output/tasks/ml-arena-stage2-20261123"
MANIFEST = "c0fdd66c87c454fc1f1d3e9d9037a89171c96172ecd2e214d23e558ad2499104"
SOURCES = {"stage2_features.py": "562b441973a729cc927f3fa6b2563884a045d327264fe7e5c69d058425120da0",
           "arena_v16_v20_engine_v2.py": "4d5aa3570eb3fb29a4156f3baada7612b38f96c45e5067b2c2cf222aca09d6e7"}
BRIDGE = """
import os, sys, subprocess, tempfile, pathlib
cli, session, op, remote, module = sys.argv[1:]
with tempfile.TemporaryDirectory(dir='/dev/shm') as folder:
    local = pathlib.Path(folder)/'blob'
    if op == 'upload':
        local.write_bytes(sys.stdin.buffer.read())
    paths = [str(local), remote] if op == 'upload' else [remote, str(local)]
    env = dict(os.environ)
    prefix = [cli]
    if module:
        env['PYTHONPATH'] = module
        prefix = ['/home/archi/.local/share/uv/tools/google-colab-cli/bin/python', '-m', 'colab_cli.cli']
    subprocess.run(['timeout','120',*prefix,op,'--session',session,*paths], env=env, stdout=sys.stderr, check=True)
    if op == 'download':
        sys.stdout.buffer.write(local.read_bytes())
"""


def digest(raw):
    return hashlib.sha256(raw).hexdigest()


def inputs():
    manifest = (STAGE / "preflight/input_license_manifest.json").read_bytes()
    if digest(manifest) != MANIFEST:
        raise ValueError("changed_manifest")
    spec = json.loads(manifest)
    if (not spec["remote_training_allowed"] or not spec["colab_upload_allowed"]
            or spec["training_boundary"]["final_holdout"] != "prohibited" or len(spec["inputs"]) != 6):
        raise ValueError("authorization")
    files = {"input_license_manifest.json": manifest,
             "worker.py": (ROOT/"colab_distribution/v27_tree_worker.py").read_bytes(),
             "v27_fit_guard.py": (ROOT/"colab_distribution/v27_fit_guard.py").read_bytes()}
    for name, expected in SOURCES.items():
        files[name] = (STAGE/"src"/name).read_bytes()
        if digest(files[name]) != expected:
            raise ValueError(name)
    for item in spec["inputs"]:
        path = ROOT/item["path"]
        raw = path.read_bytes()
        if digest(raw) != item["sha256"]:
            raise ValueError(path.name)
        files["data/"+path.name] = raw
    return files


def transfer(session, name, payload=None):
    op = "download" if payload is None else "upload"
    cli = os.environ.get("BALDR_COLAB_CLI", "/home/archi/.local/bin/colab")
    module = os.environ.get("BALDR_COLAB_CLI_RAM_MODULE", "")
    if module and not re.fullmatch(r"/dev/shm/baldr-colab-run-[0-9a-f]{10}", module):
        raise ValueError("invalid isolated CLI module path")
    proc = subprocess.run(["wsl.exe", "--exec", "python3", "-c", BRIDGE, cli, session, op,
                           "/content/"+name, module], input=payload or b"", capture_output=True, timeout=140)
    if proc.returncode:
        # 僅輸出固定錯誤類別；原始 stderr 可能包含路徑或其他敏感內容。
        detail = proc.stderr.decode('utf-8', errors='replace').lower()
        categories = []
        for token, label in (('certificate_verify_failed', 'certificate'), ('record_layer_failure', 'tls'),
                             ('sslerror', 'tls'), ('timed out', 'timeout'), ('timeout', 'timeout'),
                             ('too many assignments', 'capacity'), ('toomanyassignmentserror', 'capacity'),
                             ('connection', 'connection'), ('permission denied', 'permission')):
            if token in detail and label not in categories:
                categories.append(label)
        raise RuntimeError("transfer_"+op+"_"+str(proc.returncode)+" categories="+','.join(categories or ['unknown']))
    return proc.stdout


def _require_warmup_sources(files, *, report_only):
    """直接呼叫亦須核對實際程式，不能只相信 CLI 旗標。"""
    if report_only:
        from scripts.research.v27_trial_registration import HORIZON_WARMUP
        if digest(files.get('legacy.py', b'')) != HORIZON_WARMUP:
            raise ValueError('p0_unwarmed_horizon_source_blocked')
    else:
        from scripts.research.v27_warmup_source import transform
        canonical = (STAGE / 'src/stage2_features.py').read_bytes()
        local_root = Path(__file__).resolve().parents[2]
        required = {
            'stage2_features.py': transform(canonical),
            'research_causal_price_features.py': (local_root / 'ml_module/research_causal_price_features.py').read_bytes(),
            'causal_adjusted_prices.py': (local_root / 'colab_distribution/causal_adjusted_prices.py').read_bytes(),
        }
        if any(files.get(name) != raw for name, raw in required.items()):
            raise ValueError('p0_unwarmed_tree_source_blocked')


def trial(out, files, budget, *, report_only=False, budget_db=None, coverage_only=False):
    _require_warmup_sources(files, report_only=report_only)
    before, _, active = usage()
    if active or before < budget:
        raise RuntimeError("busy_or_insufficient_CU")
    session = "baldr-v27-"+secrets.token_hex(5)
    if budget_db is not None:
        from scripts.research.colab_budget import reserve
        reserve(budget_db, session, int((budget * 100).to_integral_value(rounding="ROUND_CEILING")))
    started = time.monotonic()
    launch_attempted = False
    print(session, "CU", before, flush=True)

    def retry(fn, *args):
        for i in range(4):
            if time.monotonic()-started > 1620:
                raise TimeoutError("trial_limit")
            try:
                return fn(*args)
            except (RuntimeError, subprocess.TimeoutExpired) as exc:
                if i == 3 or "CERTIFICATE_VERIFY_FAILED" in str(exc):
                    raise
                print("retry", fn.__name__, i+1, flush=True)
                time.sleep(4*(i+1))

    def cell(code):
        text = invoke(["exec", "--session", session, "--timeout", "60"], code.encode(), 75)
        result = re.findall(r"BALDR=(\{[^\n]+\})", text)
        if not result:
            raise RuntimeError("no_cell_response")
        return json.loads(result[-1])

    try:
        from scripts.research.v27_trial_registration import plan, register_completed, register_planned, verify_planned
        registry = ROOT / "output/tasks/p0-ml-research-20261215/master_trial_registry_v2.jsonl"
        planned = None
        if not coverage_only:
            planned = plan(files, report_only=report_only)
            registered = register_planned(registry, session, planned)
            if registered != len(planned):
                raise ValueError('trial identity already registered; use a new session')
            print("trial_plan_registered", registered, "planned_not_actual", flush=True)
        else:
            if not report_only:
                raise ValueError('coverage_requires_report_only')
            print('coverage_only no_fit', flush=True)
        launch_attempted = True
        invoke(["new", "--session", session, "--high-mem"], timeout=150)
        remaining, rate, active = retry(usage)
        print("hourly", rate, flush=True)
        if active != 1 or before-remaining+rate/2 > budget:
            raise RuntimeError("CU_projection")
        ready = retry(cell, """import os, sys, json, hashlib, pathlib, subprocess, lightgbm, sklearn
P=pathlib.Path
root=P('/content/v27')
root.mkdir(exist_ok=True)
(root/'data').mkdir(exist_ok=True)
def emit(**kw):
    print('BALDR='+json.dumps(kw))
emit(lgbm=lightgbm.__version__,sklearn=sklearn.__version__)""")
        print(ready, flush=True)
        parts = {}
        for name, raw in files.items():
            if len(raw) < 100000:
                continue
            paths = []
            for start in range(0, len(raw), 16*1024*1024):
                chunk = raw[start:start+16*1024*1024]
                label = digest(chunk)
                retry(transfer, session, label, chunk)
                print("uploaded", name, start, len(chunk), flush=True)
                paths.append(label)
            parts[name] = paths
        small = {name: value for name, value in files.items() if name not in parts}
        if planned is not None:
            verify_planned(registry, session, planned)
            from ml_module.research_trial_registry import canonical_hash
            proof = {'schema': 'baldr.v27.fit-plan.v1', 'session': session,
                     'family': 'v27_horizons' if report_only else 'v27_trees',
                     'worker_sha256': digest(files['worker.py']),
                     'guard_sha256': digest(files['v27_fit_guard.py']),
                     'registry_plan_sha256': canonical_hash(planned),
                     'plan_status': 'registered_not_proof_of_fit', 'fit_keys': sorted(planned)}
            plan_b64 = base64.b64encode(json.dumps(proof, sort_keys=True, separators=(',', ':')).encode()).decode()
        else:
            plan_b64 = ''
        hashes = {name: digest(value) for name, value in files.items()}
        packed = base64.b64encode(gzip.compress(json.dumps({name: base64.b64encode(value).decode('ascii')
                                                           for name, value in small.items()}).encode(), mtime=0)).decode('ascii')
        code = f"parts={parts!r}\npacked={packed!r}\nhashes={hashes!r}\nplan_b64={plan_b64!r}\nsession={session!r}\n" + """
import base64, gzip
small={name:base64.b64decode(value,validate=True) for name,value in json.loads(gzip.decompress(base64.b64decode(packed))).items()}
for name, paths in parts.items():
    with (root/name).open('wb') as f:
        for part in paths:
            b=(P('/content')/part).read_bytes()
            assert hashlib.sha256(b).hexdigest()==part
            f.write(b)
for name,b in small.items():
    (root/name).write_bytes(b)
for name,expected in hashes.items():
    assert hashlib.sha256((root/name).read_bytes()).hexdigest()==expected
if 'training_proc_v27' not in globals():
    env=dict(os.environ,OMP_NUM_THREADS='4',OPENBLAS_NUM_THREADS='1',MKL_NUM_THREADS='1')
    if plan_b64:
        plan_path=root/'fit_plan.json'
        plan_path.write_bytes(base64.b64decode(plan_b64,validate=True))
        env.update(BALDR_V27_PLAN_PATH=str(plan_path),BALDR_V27_SESSION=session)
    with (root/'log').open('wb') as log:
        training_proc_v27=subprocess.Popen([sys.executable,'-u','worker.py'],cwd=root,env=env,
            stdout=log,stderr=subprocess.STDOUT,stdin=subprocess.DEVNULL,start_new_session=True)
emit(pid=training_proc_v27.pid)
"""
        print(retry(cell, code), flush=True)
        while True:
            time.sleep(15)
            info = retry(cell, """emit(rc=training_proc_v27.poll(),tail=(root/'log').read_text()[-420:])""")
            print(info, flush=True)
            if info["rc"] is not None:
                if info["rc"]:
                    raise RuntimeError("worker_failed")
                break
        result = retry(cell, """emit(files={p.name:hashlib.sha256(p.read_bytes()).hexdigest()
    for p in root.iterdir() if p.suffix in ('.joblib','.gz')})""")["files"]
        expected = {"report.json.gz"} | {m+"_"+p+".joblib" for m in ("hgb","lgbm") for p in ("combined","full")}
        if report_only:
            expected = {"report.json.gz"}
        if set(result) != expected:
            raise ValueError("missing_results")
        for name in sorted(result, key=lambda n: n != "report.json.gz"):
            raw = retry(transfer, session, "v27/"+name)
            if digest(raw) != result[name]:
                raise ValueError("download_hash")
            with (out/name).open("xb") as f:
                f.write(raw)
            print("verified", name, len(raw), flush=True)
        (out/"hashes.json").write_text(json.dumps(dict(inputs=hashes, outputs=result), indent=2))
        if coverage_only:
            doc = json.loads(gzip.decompress((out/"report.json.gz").read_bytes()))
            if (doc.get('fit_count') != 0 or doc.get('candidate_only') is not True
                    or doc.get('formal_pit') is not False or doc.get('promotion_eligible') is not False
                    or doc.get('input_hashes_before') != doc.get('input_hashes_after')):
                raise ValueError('invalid coverage report')
        else:
            completed = register_completed(registry, session, planned, (out/"report.json.gz").read_bytes(),
                                           result["report.json.gz"], report_only=report_only)
            print("trial_report_registered", completed, flush=True)
    finally:
        for _ in range(3):
            if launch_attempted:
                try:
                    invoke(["stop", "--session", session], timeout=40)
                except (RuntimeError, subprocess.TimeoutExpired):
                    pass
            try:
                after, _, active = usage()
            except (RuntimeError, ValueError, subprocess.TimeoutExpired):
                continue
            print("remaining", after, "delta", before-after, "active", active, flush=True)
            if active == 0:
                if budget_db is not None and after <= before:
                    from scripts.research.colab_budget import settle
                    spent = int(((before-after)*100).to_integral_value(rounding="ROUND_CEILING"))
                    settle(budget_db, session, spent)
                break
        else:
            raise RuntimeError("verify_session_release")


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--private-v27", action="store_true")
    p.add_argument("--horizons", action="store_true")
    p.add_argument("--adjusted", action="store_true")
    p.add_argument("--warmup", action="store_true", help="隔離研究：還原價及七日缺價重暖機")
    p.add_argument("--coverage-only", action="store_true", help="只比較暖機前後資料覆蓋，不擬合")
    p.add_argument("--pending-evidence", action="store_true", help="保留每筆選中但缺失的出場槽位")
    p.add_argument("--max-cu", type=Decimal, required=True)
    p.add_argument("--run-id", required=True)
    p.add_argument("--disk", action="append")
    args = p.parse_args()
    if not re.fullmatch("[a-z0-9-]+", args.run_id) or not Decimal(0) < args.max_cu <= Decimal(3):
        raise ValueError("invalid_run_or_budget")
    if args.private_v27 and not args.warmup:
        raise ValueError("p0_legacy_unwarmed_execution_blocked")
    if args.coverage_only and not (args.horizons and args.warmup):
        raise ValueError("coverage_requires_warmup_horizons")
    if args.pending_evidence and (not (args.horizons and args.warmup) or args.coverage_only):
        raise ValueError("pending_requires_warmup_horizons")
    meter = Meter(args.disk) if args.disk else None
    start = meter.sample() if meter else None
    try:
        files = inputs()
        task = "colab-trees-20261214"
        if args.adjusted and (args.horizons or args.warmup):
            raise ValueError("incompatible_studies")
        if args.adjusted or (args.warmup and not args.horizons):
            if args.warmup:
                from scripts.research.v27_warmup_source import transform
                task = "colab-warmup-v27-20261215"
                files["research_causal_price_features.py"] = (ROOT/"ml_module/research_causal_price_features.py").read_bytes()
            else:
                from scripts.research.v27_adjusted_source import transform
                task = "colab-adjusted-v27-20261215"
            files["stage2_features.py"] = transform(files["stage2_features.py"])
            files["causal_adjusted_prices.py"] = (ROOT/"colab_distribution/causal_adjusted_prices.py").read_bytes()
        if args.horizons:
            task = "colab-warmup-horizons-20261216" if args.warmup else "colab-horizons-20261214"
            legacy = ROOT/"output/tasks/horizon-h180-h360-study-20261207/src/horizon_study_worker.py"
            from scripts.research.v27_horizon_source import transform
            files["legacy.py"] = transform(legacy.read_bytes(), warmup=args.warmup)
            files["v27_tree_worker.py"] = files["worker.py"]
            files["worker.py"] = (ROOT/"colab_distribution/v27_horizons.py").read_bytes()
            if args.pending_evidence:
                from scripts.research.v27_horizon_pending_source import transform as pending_transform
                task = "colab-warmup-horizon-pending-20261216"
                files["worker.py"] = pending_transform(files["worker.py"])
            if args.coverage_only:
                task = "colab-warmup-horizon-coverage-20261216"
                files["legacy_before.py"] = transform(legacy.read_bytes())
                files["worker.py"] = (ROOT/"colab_distribution/v27_horizon_coverage.py").read_bytes()
            print({name: digest(raw) for name, raw in files.items()}, flush=True)
        print("verified", len(files), sum(map(len, files.values())), digest(files["worker.py"]), flush=True)
        if args.private_v27:
            out = ROOT/"output/tasks"/task/"evidence"/args.run_id
            out.mkdir(parents=True, exist_ok=False)
            budget_path = ROOT/"output/tasks/colab-budget-20261215/budget.sqlite"
            budget_path.parent.mkdir(parents=True, exist_ok=True)
            from scripts.research.colab_budget import initialize
            with sqlite3.connect(budget_path) as budget_db:
                initialize(budget_db, 2500)
                trial(out, files, args.max_cu, report_only=args.horizons, budget_db=budget_db,
                      **({'coverage_only': True} if args.coverage_only else {}))
    finally:
        if meter:
            print(meter.delta(start))
            meter.close()


if __name__ == "__main__":
    main()
