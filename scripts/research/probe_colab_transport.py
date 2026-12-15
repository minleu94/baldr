"""以短合成指令診斷 Colab 執行通道，不擬合、不上傳資料。"""
from decimal import Decimal
import secrets
import sqlite3
import subprocess

from scripts.research.run_colab_incremental import ROOT, invoke, usage
from scripts.research.colab_budget import initialize, reserve, settle


def main() -> None:
    before, _, active = usage()
    if active or before < Decimal('1'):
        raise RuntimeError('busy or insufficient CU')
    session = 'baldr-transport-' + secrets.token_hex(5)
    print('session', session, 'remaining_before', before, flush=True)
    with sqlite3.connect(ROOT / 'output/tasks/colab-budget-20261215/budget.sqlite') as db:
        initialize(db, 2500)
        reserve(db, session, 100)
        try:
            invoke(['new', '--session', session], timeout=150)
            code = '''import socket, ssl, sys
from urllib.parse import urlsplit
from colab_cli.state import StateStore
try:
    session = StateStore().get(sys.argv[1])
    host = urlsplit(session.url).hostname
    if not host or not host.endswith('.prod.r.colab.dev'):
        print('runtime_host_scope_unexpected')
        raise SystemExit(2)
    with socket.create_connection((host, 443), timeout=10) as raw:
        with ssl.create_default_context().wrap_socket(raw, server_hostname=host) as tls:
            print('runtime_tls', tls.version())
except Exception as exc:
    print('runtime_tls_error', type(exc).__name__)
    raise SystemExit(1)
'''
            process = subprocess.run(['wsl.exe', '--exec', '/home/archi/.local/share/uv/tools/google-colab-cli/bin/python',
                                      '-c', code, session], capture_output=True, timeout=25)
            print(process.stdout.decode('utf8', errors='replace').strip(), flush=True)
            if process.returncode:
                raise RuntimeError('runtime TLS handshake failed')
        finally:
            try:
                invoke(['stop', '--session', session], timeout=40)
            finally:
                after, _, remaining = usage()
                print('remaining_after', after, 'active', remaining, flush=True)
                if remaining:
                    raise RuntimeError('session release unverified')
                if after <= before:
                    settle(db, session, int(((before - after) * 100).to_integral_value(rounding='ROUND_CEILING')))


if __name__ == '__main__':
    main()
