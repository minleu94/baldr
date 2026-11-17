"""在 8 GiB／12 程序 Windows Job 中編譯並執行 baldr-arena-next-data-packs-20261111 建置與驗證腳本。"""

from __future__ import annotations

import argparse
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import sys
from typing import Any


ROOT = Path(__file__).resolve().parents[2]
TASK_ID = "baldr-arena-next-data-packs-20261111"
TASK_EVIDENCE = (ROOT / "output" / "tasks" / TASK_ID / "evidence").resolve()
GLOBAL_HEAVY_LOCK = (ROOT / "output" / ".ml_heavy_chain.lock").resolve()
sys.path.insert(0, str(ROOT / "scripts"))
from qa_run_research_journey_qt_subprocess import (  # noqa: E402
    _OwnedProcessTree,
    _SingleQtProcessLock,
    _WindowsOwnedProcess,
    _is_process_pid_running,
)


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="受控執行後續工作流資料包建置與驗證腳本")
    parser.add_argument("--script", required=True, help="repo 內 scripts/research 腳本")
    parser.add_argument("--receipt", required=True, help="output/tasks/<task_id>/evidence 收據路徑")
    parser.add_argument("--log", required=True, help="output/tasks/<task_id>/evidence 執行記錄路徑")
    parser.add_argument("--timeout-seconds", type=int, default=600)
    parser.add_argument("script_args", nargs=argparse.REMAINDER, help="可選：透過 `-- <args...>` 傳入目標腳本參數")
    return parser.parse_args()


def _within(path: Path, root: Path) -> bool:
    try:
        path.relative_to(root)
        return True
    except ValueError:
        return False


def _run_child(
    command: list[str],
    log: Any,
    tree: _OwnedProcessTree,
    timeout_seconds: int,
) -> tuple[int, int]:
    process = _WindowsOwnedProcess.create(
        command,
        cwd=ROOT,
        env=os.environ.copy(),
        log_handle=log,
        owned_process_tree=tree,
    )
    pid = process.pid
    try:
        try:
            return process.wait(timeout_seconds), pid
        except TimeoutError:
            process.terminate()
            try:
                return process.wait(10), pid
            except TimeoutError as exc:
                raise TimeoutError(f"owned child timed out and did not exit: pid={pid}") from exc
    finally:
        process.close()


def main() -> int:
    args = parse_args()
    script = Path(args.script).expanduser().resolve()
    receipt_path = Path(args.receipt).expanduser().resolve()
    log_path = Path(args.log).expanduser().resolve()
    task_lock_path = TASK_EVIDENCE / "arena_python_job.lock"
    extra_args = list(args.script_args)
    if extra_args and extra_args[0] == "--":
        extra_args = extra_args[1:]

    if os.name != "nt":
        raise RuntimeError("此受控 runner 僅支援 Windows Job Object")
    if not script.is_file() or not _within(script, ROOT / "scripts" / "research"):
        raise ValueError("目標腳本必須是 repo scripts/research 內的現有檔案")
    if not _within(receipt_path, TASK_EVIDENCE) or not _within(log_path, TASK_EVIDENCE):
        raise ValueError(f"收據與 log 必須寫入 {TASK_EVIDENCE}")
    if args.timeout_seconds < 1:
        raise ValueError("timeout 必須大於零")

    python = sys.executable
    commands = [
        [python, "-m", "py_compile", str(Path(__file__).resolve())],
        [python, "-m", "py_compile", str(script)],
        [python, "-u", str(script), *extra_args],
    ]
    receipt: dict[str, Any] = {
        "task_id": TASK_ID,
        "started_at_utc": datetime.now(timezone.utc).isoformat(),
        "script": str(script),
        "script_args": extra_args,
        "commands": commands,
        "cwd": str(ROOT),
        "timeout_seconds_per_command": args.timeout_seconds,
        "global_lock_path": str(GLOBAL_HEAVY_LOCK),
        "task_lock_path": str(task_lock_path),
        "status": "starting",
        "child_pids": [],
        "forced_cleanup": False,
    }
    tree: _OwnedProcessTree | None = None
    locks_released = False
    exit_codes: list[int] = []
    try:
        receipt_path.parent.mkdir(parents=True, exist_ok=True)
        log_path.parent.mkdir(parents=True, exist_ok=True)
        with _SingleQtProcessLock(GLOBAL_HEAVY_LOCK), _SingleQtProcessLock(task_lock_path):
            with log_path.open("wb") as log:
                tree = _OwnedProcessTree()
                receipt["resource_limits_before_start"] = dict(tree.resource_limits)
                limits = tree.resource_limits
                if not limits.get("readback_verified"):
                    raise RuntimeError("Windows Job 限額 readback 未通過")
                if limits.get("max_job_committed_memory_bytes") != 8 * 1024**3:
                    raise RuntimeError("Job committed-memory limit is not 8 GiB")
                if limits.get("max_job_process_count") != 12:
                    raise RuntimeError("Job process-count limit is not 12")
                if limits.get("available_physical_memory_before_start_bytes", 0) < 8 * 1024**3:
                    raise RuntimeError("啟動前可用實體 RAM 不足 8 GiB")
                for index, command in enumerate(commands, start=1):
                    log.write((f"\n=== controlled step {index}: {command!r} ===\n").encode("utf-8"))
                    log.flush()
                    code, pid = _run_child(command, log, tree, args.timeout_seconds)
                    receipt["child_pids"].append(pid)
                    exit_codes.append(code)
                    if code != 0:
                        raise RuntimeError(f"controlled step {index} exited with {code}")
                tree.capture_resource_usage()
                receipt["resource_limits_after_run"] = dict(tree.resource_limits)
                tree.close()
                tree = None
                receipt["owned_handles_closed"] = True
                receipt["child_pid_running_after_close"] = {
                    str(pid): _is_process_pid_running(pid) for pid in receipt["child_pids"]
                }
                receipt["child_processes_absent_after_close"] = all(
                    state is False for state in receipt["child_pid_running_after_close"].values()
                )
            locks_released = True
        receipt["locks_released"] = locks_released
        receipt["exit_codes"] = exit_codes
        receipt["status"] = (
            "passed"
            if all(code == 0 for code in exit_codes)
            and receipt.get("child_processes_absent_after_close")
            else "failed"
        )
    except BaseException as exc:
        receipt["status"] = "runner_error"
        receipt["error"] = f"{type(exc).__name__}: {exc}"
        if tree is not None:
            try:
                receipt["resource_limits_on_error"] = dict(tree.resource_limits)
                tree.close()
                receipt["owned_handles_closed"] = True
            except BaseException as close_exc:
                receipt["job_close_error"] = f"{type(close_exc).__name__}: {close_exc}"
    receipt["ended_at_utc"] = datetime.now(timezone.utc).isoformat()
    receipt_path.write_text(json.dumps(receipt, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(receipt, ensure_ascii=False, indent=2))
    return 0 if receipt.get("status") == "passed" else 1


if __name__ == "__main__":
    raise SystemExit(main())
