"""Resume observation of an existing owned Colab coverage session after local timeout."""
import argparse
import base64
from decimal import Decimal, ROUND_CEILING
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
from scripts.research.colab_budget import settle


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--session', required=True)
    parser.add_argument('--run-id', required=True)
    parser.add_argument('--balance-before', type=Decimal, required=True)
    args = parser.parse_args()
    if not re.fullmatch(r'baldr-v27-[0-9a-f]{10}', args.session) or not re.fullmatch(r'[a-z0-9-]+', args.run_id):
        raise ValueError('invalid identity')
    target = '/dev/shm/baldr-colab-run-' + secrets.token_hex(5)
    holder = subprocess.Popen(['wsl.exe', '--exec', 'bash', '-c', 'IFS= read -r line'],
                              stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                              creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
    try:
        install = subprocess.run(['wsl.exe', '--exec', '/home/archi/.local/bin/uv', 'pip', 'install',
            '--python', '/home/archi/.local/share/uv/tools/google-colab-cli/bin/python', '--target', target,
            '--no-deps', '--no-cache', 'google-colab-cli==0.8.1'], capture_output=True, timeout=60)
        if install.returncode or holder.poll() is not None:
            raise RuntimeError('isolated CLI setup failed')
        os.environ['BALDR_COLAB_CLI_RAM_MODULE'] = target
        before = args.balance_before  # recorded by original owner, not a new balance baseline
        try:
            for _ in range(30):
                code = b"""import json, pathlib, base64, hashlib
p=pathlib.Path('/content/v27/report.json.gz')
raw=p.read_bytes() if p.exists() else b''
print('BALDR_RECOVER='+json.dumps(dict(rc=training_proc_v27.poll(), tail=pathlib.Path('/content/v27/log').read_text()[-1200:], sha=hashlib.sha256(raw).hexdigest() if raw else None, data=base64.b64encode(raw).decode())))"""
                response = invoke(['exec', '--session', args.session, '--timeout', '60'], code, 75)
                matches = re.findall(r'BALDR_RECOVER=(\{[^\n]+\})', response)
                if len(matches) != 1:
                    raise RuntimeError('missing session response')
                result = json.loads(matches[0])
                print('remote_rc', result['rc'], 'tail', result['tail'], flush=True)
                if result['rc'] is None:
                    time.sleep(15)
                    continue
                if result['rc'] != 0:
                    raise RuntimeError('remote worker failed')
                raw = base64.b64decode(result['data'], validate=True)
                if hashlib.sha256(raw).hexdigest() != result['sha']:
                    raise ValueError('report hash mismatch')
                report = json.loads(gzip.decompress(raw))
                if (report.get('fit_count') != 0 or report.get('candidate_only') is not True
                        or report.get('formal_pit') is not False or report.get('promotion_eligible') is not False
                        or report.get('input_hashes_before') != report.get('input_hashes_after')):
                    raise ValueError('invalid coverage report')
                out = ROOT / 'output/tasks/colab-warmup-horizon-coverage-20261216/evidence' / args.run_id
                with (out / 'report.json.gz').open('xb') as stream:
                    stream.write(raw)
                print('report_sha256', result['sha'], 'report_bytes', len(raw), flush=True)
                break
            else:
                raise TimeoutError('remote worker still running')
        finally:
            invoke(['stop', '--session', args.session], timeout=40)
            after, _, active = usage()
            print('balance', before, after, 'active', active, flush=True)
            if active == 0 and after <= before:
                path = ROOT / 'output/tasks/colab-budget-20261215/budget.sqlite'
                with sqlite3.connect(path) as db:
                    settle(db, args.session, int(((before - after) * 100).to_integral_value(rounding=ROUND_CEILING)))
    finally:
        if holder.stdin:
            try:
                holder.stdin.write(b'done\n')
                holder.stdin.close()
            except (BrokenPipeError, OSError):
                pass
        holder.wait(timeout=15)


if __name__ == '__main__':
    main()
