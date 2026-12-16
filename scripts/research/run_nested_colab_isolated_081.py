"""在 WSL RAM 暫存官方 CLI 0.8.1，呼叫既有登錄與預算受控驗證。"""
import os
import argparse
import secrets
import subprocess
import sys


def main() -> None:
    parser = argparse.ArgumentParser()
    group = parser.add_mutually_exclusive_group()
    group.add_argument('--horizon-coverage', action='store_true')
    group.add_argument('--horizon-fit', action='store_true')
    group.add_argument('--horizon-pending', action='store_true')
    group.add_argument('--v27-guard', action='store_true')
    group.add_argument('--v27-synthetic-fit', action='store_true')
    parser.add_argument('--run-id', default='h20-nested-pbo-isolated-081')
    args = parser.parse_args()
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
        env = dict(os.environ, BALDR_COLAB_CLI_RAM_MODULE=target)
        print('isolated_cli=0.8.1 ram_only=true', flush=True)
        if args.horizon_coverage or args.horizon_fit or args.horizon_pending:
            command = [sys.executable, '-m', 'scripts.research.run_v27_trees', '--private-v27',
                       '--horizons', '--warmup', '--max-cu', '2', '--run-id', args.run_id]
            if args.horizon_coverage:
                command.append('--coverage-only')
            if args.horizon_pending:
                command.append('--pending-evidence')
        elif args.v27_guard:
            command = [sys.executable, '-m', 'scripts.research.run_v27_guard_colab_smoke', '--run-id', args.run_id]
        elif args.v27_synthetic_fit:
            command = [sys.executable, '-m', 'scripts.research.run_v27_synthetic_colab', '--run-id', args.run_id]
        else:
            command = [sys.executable, '-m', 'scripts.research.run_nested_colab_smoke', '--run-id', args.run_id]
        result = subprocess.run(command, env=env, timeout=2100 if args.horizon_coverage or args.horizon_fit or args.horizon_pending else 480)
        if result.returncode:
            raise RuntimeError(f'isolated nested runner failed rc={result.returncode}')
    finally:
        if holder.stdin is not None:
            try:
                holder.stdin.write(b'done\n')
                holder.stdin.flush()
                holder.stdin.close()
            except (BrokenPipeError, OSError):
                pass
        holder.wait(timeout=15)


if __name__ == '__main__':
    main()
