"""以記憶體中的隔離 CLI 測試短指令，不改全域安裝或傳送市場資料。"""
from decimal import Decimal
import re
import secrets
import sqlite3
import subprocess

from scripts.research.colab_budget import initialize, reserve, settle
from scripts.research.run_colab_incremental import ROOT, usage

def run_in_single_wsl(session):
    script = r'''set -eu
target="/dev/shm/$1"
python="/home/archi/.local/share/uv/tools/google-colab-cli/bin/python"
/home/archi/.local/bin/uv pip install --python "$python" --target "$target" --no-deps --no-cache google-colab-cli==0.8.1 >/dev/null
export PYTHONPATH="$target"
version=$("$python" -m colab_cli.cli version 2>&1)
case "$version" in *0.8.1*) ;; *) exit 23 ;; esac
echo isolated_cli_081
cleanup() { timeout 40 "$python" -m colab_cli.cli stop --session "$1" >/dev/null 2>&1 || true; }
trap 'cleanup "$1"' EXIT
timeout 150 "$python" -m colab_cli.cli new --session "$1" >/dev/null
printf "print('BALDR_VARIANT_OK')\n" | timeout 60 "$python" -m colab_cli.cli exec --session "$1" --timeout 40 | grep -q BALDR_VARIANT_OK
echo short_exec_ok
'''
    proc = subprocess.run(['wsl.exe', '--exec', 'bash', '-s', '--', session],
                          input=script.encode(), capture_output=True, timeout=240)
    if proc.returncode:
        message = (proc.stdout + proc.stderr).decode('utf8', errors='replace')
        kinds = re.findall(r'\b[A-Za-z]{1,38}(?:Error|Exception)\b', message)
        raise RuntimeError(f'isolated_cli_rc_{proc.returncode} error_types={kinds[-3:]}')
    return (proc.stdout + proc.stderr).decode('utf8', errors='replace')


def main() -> None:
    before, _, active = usage()
    if active or before < Decimal('1'):
        raise RuntimeError('busy or insufficient CU')
    session = 'baldr-variant-' + secrets.token_hex(5)
    print('session', session, 'cli 0.8.1', 'remaining_before', before, flush=True)
    with sqlite3.connect(ROOT / 'output/tasks/colab-budget-20261215/budget.sqlite') as db:
        initialize(db, 2500)
        reserve(db, session, 100)
        try:
            response = run_in_single_wsl(session)
            if 'isolated_cli_081' not in response or 'short_exec_ok' not in response:
                raise ValueError('missing short execution result')
            print('short_exec_ok', flush=True)
        finally:
            after, _, active = usage()
            print('remaining_after', after, 'active', active, flush=True)
            if active:
                raise RuntimeError('session release unverified')
            if after <= before:
                settle(db, session, int(((before - after) * 100).to_integral_value(rounding='ROUND_CEILING')))


if __name__ == '__main__':
    main()
