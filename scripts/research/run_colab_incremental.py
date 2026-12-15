"""Windows + WSL Colab CLI。預設只預檢，明確要求才啟動私有 CPU 工作階段。"""
from __future__ import annotations

import argparse
import base64
from datetime import date
from decimal import Decimal
import json
import os
from pathlib import Path
import re
import secrets
import sqlite3
import subprocess
import time

from colab_distribution.incremental_worker import chain_ids, encode, load, save, sha
from scripts.research.colab_io import Meter
from scripts.research.colab_shards import ROOT, WORKER, inventory, project
from ml_module.research_trial_registry import append_records, make_record

REGISTRY = ROOT / 'output/tasks/p0-ml-research-20261215/master_trial_registry_v2.jsonl'


def invoke(args, source=None, timeout=60):
    cli = os.environ.get("BALDR_COLAB_CLI", "/home/archi/.local/bin/colab")
    module_path = os.environ.get("BALDR_COLAB_CLI_RAM_MODULE")
    if module_path:
        if not re.fullmatch(r"/dev/shm/baldr-colab-run-[0-9a-f]{10}", module_path):
            raise ValueError("invalid isolated CLI module path")
        prefix = ["wsl.exe", "--exec", "env", "PYTHONPATH=" + module_path,
                  "/home/archi/.local/share/uv/tools/google-colab-cli/bin/python", "-m", "colab_cli.cli"]
    else:
        prefix = ["wsl.exe", "--exec", cli]
    # exec 直接讀取 stdin，行情不經命令列或本機同步目錄。
    # timeout 在 WSL 端執行，避免留下超時的遠端呼叫程序。
    proc = subprocess.run(["wsl.exe", "--exec", "timeout", "--kill-after=5", str(timeout),
                           *prefix[2:], *args],
                          input=source or b"", capture_output=True, timeout=timeout+15)
    if proc.returncode:
        # 不輸出遠端 traceback 可能夾帶的分片內容或 OAuth 資訊。
        errors = (proc.stdout + proc.stderr).decode("utf-8", errors="replace")
        kinds = re.findall(r"\b[A-Za-z]{1,38}(?:Error|Exception)\b", errors)
        tls = re.findall(r"\[SSL: ([A-Z_0-9]+)\]", errors)
        hints = [k for k in ("not found", "No input", "not running", "timeout", "not ready",
                              "future imports", "connection", "session expired", "disconnected",
                              "unauthorized", "invalid_plan", "resume_version_or_prefix_mismatch")
                 if k in errors]
        raise RuntimeError(f"colab_{args[0]}_rc_{proc.returncode} {kinds[-3:]} {tls[-1:]} {hints}")
    return proc.stdout.decode("utf-8", errors="replace")


def usage():
    out = invoke(["usage"], timeout=30)
    def field(label):
        match = re.search(re.escape(label)+r":\s*([0-9]+(?:\.[0-9]+)?)", out)
        if not match:
            raise ValueError("unrecognized_usage")
        return match[1]
    return Decimal(field("Current balance")), Decimal(field("Usage rate")), int(field("Active assignments"))


def remote(session, plan, action, payloads, resume):
    spec = encode([plan, action, {k: base64.b64encode(v).decode() for k, v in payloads.items()}, resume])
    code = WORKER.read_bytes() + b"\nimport base64\nrequest = json.loads(" + repr(spec).encode() + b")\n"
    code += b"""
params, op, packed, aggregate = request
answer = run('/content/baldr_incremental_v1', params, op,
             {k: base64.b64decode(v) for k,v in packed.items()}, aggregate)
print('BALDR_REPLY='+encode(answer).decode(), flush=True)
del request, packed, aggregate, answer
"""
    out = invoke(["exec", "--session", session, "--timeout", "90"], code, 105)
    matches = re.findall(r"BALDR_REPLY=(\{[^\n]+\})", out)
    if len(matches) != 1:
        raise ValueError("missing_remote_receipt")
    return json.loads(matches[0]), len(code)


def previous(cache, plan):
    for n in range(len(plan["items"]), 0, -1):
        prior = dict(plan, items=plan["items"][:n])
        path = cache / sha(encode(prior))
        if path.exists():
            saved = load(path)
            check(prior, saved)
            return n, saved
    return 0, None


def check(plan, reply):
    if (reply["plan_sha256"] != sha(encode(plan)) or reply["candidate_only"] is not True
            or reply["formal_pit"] is not False or reply["promotion_eligible"] is not False
            or reply["run_id"] != chain_ids(plan, reply["python"])[-1]
            or reply["resume"]["prefix"] != reply["run_id"]
            or reply["processed_days"] + reply["reused_days"] != len(plan["items"])
            or reply["resume"]["model"] != reply["model"]):
        raise ValueError("invalid_remote_result")
    events = reply.get('fit_events')
    if not isinstance(events, list) or len(events) % 2:
        raise ValueError('invalid_fit_events')
    mature = reply['resume'].get('mature')
    if (type(mature) is not int or mature < 0 or type(reply['processed_days']) is not int
            or len(events) // 2 != min(reply['processed_days'], max(0, mature - plan['minimum']))):
        raise ValueError('invalid_fit_events')
    ids = set()
    chains = chain_ids(plan, reply['python'])
    event_count = len(events) // 2
    expected_prefixes = chains[-event_count:] if event_count else []
    day_by_prefix = dict(zip(chains, (item[0] for item in plan['items']), strict=True))
    for planned, done, expected_prefix in zip(events[::2], events[1::2], expected_prefixes, strict=True):
        attempt, spec = planned.get('attempt'), planned.get('spec')
        if (not isinstance(attempt, str) or not re.fullmatch('[0-9a-f]{32}', attempt) or attempt in ids
                or planned.get('status') != 'planned' or done.get('status') != 'fit_succeeded'
                or done.get('attempt') != attempt or done.get('spec') != spec or not isinstance(spec, dict)
                or spec.get('family') != 'incremental_ridge_closed_form' or spec.get('policy') != plan['policy']
                or spec.get('chain_prefix') != expected_prefix or spec.get('python') != reply['python']
                or spec.get('decision_day') != day_by_prefix[expected_prefix]
                or spec.get('minimum') != plan['minimum']
                or type(spec.get('fit_rows')) is not int or spec['fit_rows'] < 1
                or type(spec.get('mature_days')) is not int or spec['mature_days'] < plan['minimum']
                or not re.fullmatch('[0-9a-f]{64}', spec.get('stats_sha256', ''))
                or not re.fullmatch('[0-9a-f]{64}', done.get('model_sha256', ''))):
            raise ValueError('invalid_fit_events')
        ids.add(attempt)


def register_incremental_fits(session, reply, planned):
    records = []
    for event in reply['fit_events']:
        records.append(make_record(run_id=session, fit_key=event['status'] + ':' + event['attempt'],
            spec=event['spec'], evidence={'chain_prefix': event['spec']['chain_prefix'],
            'remote_event_status': event['status'], 'model_sha256': event.get('model_sha256')},
            details={'status': event['status'], 'source': 'remote_report_not_independent_timestamp'}))
    return append_records(REGISTRY, records, required_existing=(planned,))


def sync(plan, catalog, secret, call, resume=None):
    uploaded = rows = sent = 0
    probe, size = call(plan, "probe", {}, resume)
    sent += size
    missing = probe["missing"]
    allowed = {key for _, key in plan["items"]}
    if len(missing) != len(set(missing)) or not set(missing) <= allowed:
        raise ValueError("unexpected_remote_request")
    for offset in range(0, len(missing), 4):
        batch = {}
        for key in missing[offset:offset+4]:
            blob, count, _ = project(*catalog[key], secret)
            uploaded += len(blob)
            rows += count
            batch[key] = blob
        reply, size = call(plan, "put", batch, None)
        sent += size
        if reply["accepted"] != sorted(batch):
            raise ValueError("incomplete_upload")
    reply, size = call(plan, "train", {}, resume)
    check(plan, reply)
    return reply, dict(shards=len(missing), rows=rows, payload_bytes=uploaded, request_bytes=sent+size)


def execute(args, secret):
    plan, catalog = inventory(args.start, args.end, secret, args.minimum)
    cache = args.state / "receipts"
    n, prior = previous(cache, plan)
    count = len(catalog)
    expected = None
    if args.verify_resume:
        if n != count or not args.run or args.verify_increment:
            raise ValueError("resume_verification_needs_existing_result")
        expected = prior
        n, prior = previous(cache, dict(plan, items=plan["items"][:-1]))
        if not prior:
            raise ValueError("missing_shorter_prefix")
    print(json.dumps(dict(window=[str(args.start), str(args.end)], days=count, prior_days=n,
                          plan=sha(encode(plan)), minimum=args.minimum)), flush=True)
    if args.audit_manifest:
        print(json.dumps(dict(manifest=plan, source_hashes=[source[1] for _, source in catalog.values()])))
    if n == count or count < args.minimum+2 or not args.run:
        print("already_complete" if n == count else "insufficient_window" if count < args.minimum+2 else "preview")
        return
    if not args.authorized_prices or not Decimal(0) < args.max_cu <= Decimal(1):
        raise ValueError("price_authorization_and_trial_budget_required")
    meter = Meter(args.disk) if args.disk else None
    initial = meter.sample() if meter else None
    session = "baldr-inc-" + secrets.token_hex(6)
    balance, _, active = usage()
    if active or balance < args.max_cu:
        raise RuntimeError("busy_or_insufficient_balance")
    from scripts.research.colab_budget import initialize, reserve, settle
    budget_path = ROOT/"output/tasks/colab-budget-20261215/budget.sqlite"
    budget_path.parent.mkdir(parents=True, exist_ok=True)
    budget_db = sqlite3.connect(budget_path)
    try:
        initialize(budget_db, 2500)
        reserve(budget_db, session, int((args.max_cu*100).to_integral_value(rounding="ROUND_CEILING")))
    except BaseException:
        budget_db.close()
        if meter:
            meter.close()
        raise
    started = time.monotonic()
    print("session="+session, flush=True)
    try:
        planned = make_record(run_id=session, fit_key='planned:incremental-run',
            spec={'plan_sha256': sha(encode(plan)), 'policy': plan['policy'],
                  'worker_sha256': sha(WORKER.read_bytes()), 'minimum': plan['minimum']},
            evidence={'plan_sha256': sha(encode(plan))}, details={'status': 'planned_not_proof_of_fit'})
        append_records(REGISTRY, [planned])
        invoke(["new", "--session", session], timeout=120)
        remaining, rate, active = usage()
        if active != 1 or balance-remaining + rate / 6 > args.max_cu:
            raise RuntimeError("runtime_budget_check")
        def call(*params):
            for attempt in range(3):
                if time.monotonic() - started > 455:
                    raise TimeoutError("trial_deadline")
                try:
                    return remote(session, *params)
                except RuntimeError as exc:
                    transient = any(k in str(exc) for k in ("SSLError", "ConnectionError", "timeout"))
                    if not transient or attempt == 2 or "CERTIFICATE_VERIFY_FAILED" in str(exc):
                        raise
                    print(f"retry={attempt+1} operation={params[1]} {exc}", flush=True)
                    time.sleep(4 * (attempt+1))
        def process(current, resume=None):
            reply, totals = sync(current, catalog, secret, call, resume)
            register_incremental_fits(session, reply, planned)
            print(json.dumps(dict(totals, **{k: v for k, v in reply.items() if k not in ("resume", "fit_events")},
                                  reported_fit_events=len(reply['fit_events']))), flush=True)
            path = cache / reply["plan_sha256"]
            if not path.exists():
                save(path, reply)
            return reply
        # 長窗口定期取回小型聚合狀態，VM 中斷後不必從第一天重送。
        if not args.verify_resume:
            while count - n > 16:
                n += 16
                prior = process(dict(plan, items=plan["items"][:n]), prior["resume"] if prior else None)
        if args.verify_increment and not prior and count >= args.minimum+3:
            prior = process(dict(plan, items=plan["items"][:-1]))
        reply = process(plan, prior["resume"] if prior else None)
        if expected and (reply["resume"] != expected["resume"]
                         or reply["prediction_hash"] != expected["prediction_hash"]
                         or reply["processed_days"] != count-n):
            raise ValueError("cold_resume_mismatch")
        if args.verify_increment:
            again = process(plan)
            if again["processed_days"] or again["prediction_hash"] != reply["prediction_hash"]:
                raise ValueError("idempotence_failure")
    finally:
        active, after = None, None
        for _ in range(3):
            try:
                invoke(["stop", "--session", session], timeout=40)
            except (RuntimeError, subprocess.TimeoutExpired):
                pass
            try:
                after, _, active = usage()
            except (RuntimeError, ValueError, subprocess.TimeoutExpired):
                continue
            if active == 0:
                break
            time.sleep(3)
        print(json.dumps(dict(active_after=active, balance_before=str(balance), balance_after=str(after),
                              cu_delta=str(balance-after) if after is not None else None,
                              io=meter.delta(initial) if meter else None)), flush=True)
        if meter:
            meter.close()
        try:
            if active == 0 and after is not None and after <= balance:
                spent = int(((balance-after)*100).to_integral_value(rounding="ROUND_CEILING"))
                settle(budget_db, session, spent)
        finally:
            budget_db.close()
        if active != 0:
            raise RuntimeError("session_release_unconfirmed")


def main():
    import win32crypt
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--start", type=date.fromisoformat, required=True)
    parser.add_argument("--end", type=date.fromisoformat, required=True)
    parser.add_argument("--minimum", type=int, required=True)
    parser.add_argument("--run", action="store_true")
    parser.add_argument("--authorized-prices", action="store_true")
    parser.add_argument("--max-cu", type=Decimal, default=Decimal(0))
    parser.add_argument("--verify-increment", action="store_true")
    parser.add_argument("--verify-resume", action="store_true")
    parser.add_argument("--audit-manifest", action="store_true")
    parser.add_argument("--disk", action="append")
    args = parser.parse_args()
    args.state = ROOT / "output/colab_incremental"
    keyfile = args.state / "identity.dpapi"
    if args.run and args.authorized_prices and not keyfile.exists():
        args.state.mkdir(parents=True, exist_ok=True)
        protected = win32crypt.CryptProtectData(secrets.token_bytes(32), "Baldr Colab", None, None, None, 1)
        with keyfile.open("xb") as stream:
            stream.write(protected)
    secret = win32crypt.CryptUnprotectData(keyfile.read_bytes(), None, None, None, 1)[1] if keyfile.exists() else bytes(32)
    execute(args, secret)


if __name__ == "__main__":
    main()
