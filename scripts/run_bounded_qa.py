"""共用受控 Windows Job Object 與工作區執行鎖的 Python 驗證執行器。

本工具將 `docs/agents/shared_context.md` 規定的 Windows Python 重型驗證規範
（8 GiB Job committed memory 上限、最多 12 個程序、啟動前至少 8 GiB 可用實體 RAM、
Job 上限讀回核驗、kill-on-close、同工作區執行鎖、自然排空與殘留程序檢查）
封裝為單一共用 CLI，避免在各任務目錄重複生成單次 `*_qa.py` 樣板腳本。

用法範例：
1. 單一 pytest 搭配前置 py_compile：
   .\.venv\Scripts\python.exe scripts\run_bounded_qa.py ^
     --output-dir output/tasks/<task_id>/qa_run ^
     --compile scripts/run_bounded_qa.py ^
     --name pytest --timeout 180 -- -m pytest tests/test_example.py -q -o addopts=

2. 多組驗證指令（依序執行，任一未自然排空即停止）：
   .\.venv\Scripts\python.exe scripts\run_bounded_qa.py ^
     --output-dir output/tasks/<task_id>/qa_run ^
     --case "compile::60::-m py_compile app_module/foo.py tests/test_foo.py" ^
     --case "pytest::240::-m pytest tests/test_foo.py -q -o addopts="
"""

from __future__ import annotations

import argparse
import ctypes
import hashlib
from datetime import datetime, timezone
import json
import msvcrt
import os
from pathlib import Path
import shlex
import subprocess
import sys
import time
from typing import Any

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from scripts import qa_run_research_journey_qt_subprocess as owned  # noqa: E402

JOB_MEMORY_LIMIT = 8 * 1024**3
ACTIVE_PROCESS_LIMIT = 12
JOB_LIMIT_FLAGS = 0x2000 | 0x8 | 0x200  # KILL_ON_JOB_CLOSE | ACTIVE_PROCESS | JOB_MEMORY


class _BasicLimit(ctypes.Structure):
    _fields_ = [
        ("PerProcessUserTimeLimit", ctypes.c_longlong),
        ("PerJobUserTimeLimit", ctypes.c_longlong),
        ("LimitFlags", ctypes.c_uint32),
        ("MinimumWorkingSetSize", ctypes.c_size_t),
        ("MaximumWorkingSetSize", ctypes.c_size_t),
        ("ActiveProcessLimit", ctypes.c_uint32),
        ("Affinity", ctypes.c_size_t),
        ("PriorityClass", ctypes.c_uint32),
        ("SchedulingClass", ctypes.c_uint32),
    ]


class _IoCounters(ctypes.Structure):
    _fields_ = [
        ("ReadOperationCount", ctypes.c_uint64),
        ("WriteOperationCount", ctypes.c_uint64),
        ("OtherOperationCount", ctypes.c_uint64),
        ("ReadTransferCount", ctypes.c_uint64),
        ("WriteTransferCount", ctypes.c_uint64),
        ("OtherTransferCount", ctypes.c_uint64),
    ]


class _ExtendedLimit(ctypes.Structure):
    _fields_ = [
        ("BasicLimitInformation", _BasicLimit),
        ("IoInfo", _IoCounters),
        ("ProcessMemoryLimit", ctypes.c_size_t),
        ("JobMemoryLimit", ctypes.c_size_t),
        ("PeakProcessMemoryUsed", ctypes.c_size_t),
        ("PeakJobMemoryUsed", ctypes.c_size_t),
    ]


class _JobAccounting(ctypes.Structure):
    _fields_ = [
        ("TotalUserTime", ctypes.c_longlong),
        ("TotalKernelTime", ctypes.c_longlong),
        ("ThisPeriodTotalUserTime", ctypes.c_longlong),
        ("ThisPeriodTotalKernelTime", ctypes.c_longlong),
        ("TotalPageFaultCount", ctypes.c_uint32),
        ("TotalProcesses", ctypes.c_uint32),
        ("ActiveProcesses", ctypes.c_uint32),
        ("TotalTerminatedProcesses", ctypes.c_uint32),
    ]


class _MemoryStatus(ctypes.Structure):
    _fields_ = [
        ("dwLength", ctypes.c_uint32),
        ("dwMemoryLoad", ctypes.c_uint32),
        ("ullTotalPhys", ctypes.c_ulonglong),
        ("ullAvailPhys", ctypes.c_ulonglong),
        ("ullTotalPageFile", ctypes.c_ulonglong),
        ("ullAvailPageFile", ctypes.c_ulonglong),
        ("ullTotalVirtual", ctypes.c_ulonglong),
        ("ullAvailVirtual", ctypes.c_ulonglong),
        ("ullAvailExtendedVirtual", ctypes.c_ulonglong),
    ]


def _free_ram() -> int:
    """回傳目前系統可用實體記憶體位元組數。"""
    status = _MemoryStatus()
    status.dwLength = ctypes.sizeof(status)
    if not ctypes.WinDLL("kernel32", use_last_error=True).GlobalMemoryStatusEx(
        ctypes.byref(status)
    ):
        raise ctypes.WinError(ctypes.get_last_error())
    return int(status.ullAvailPhys)


def _configure_job(tree: Any) -> dict[str, Any]:
    """設定並讀回核驗 Windows Job Object 的記憶體、程序數與 kill-on-close 上限。"""
    kernel = tree._kernel32
    handle = tree._job_handle
    info = _ExtendedLimit()
    info.BasicLimitInformation.LimitFlags = JOB_LIMIT_FLAGS
    info.BasicLimitInformation.ActiveProcessLimit = ACTIVE_PROCESS_LIMIT
    info.JobMemoryLimit = JOB_MEMORY_LIMIT
    if not kernel.SetInformationJobObject(
        handle, 9, ctypes.byref(info), ctypes.sizeof(info)
    ):
        raise ctypes.WinError(ctypes.get_last_error())
    kernel.QueryInformationJobObject.argtypes = [
        ctypes.c_void_p,
        ctypes.c_int,
        ctypes.c_void_p,
        ctypes.c_uint32,
        ctypes.POINTER(ctypes.c_uint32),
    ]
    kernel.QueryInformationJobObject.restype = ctypes.c_int
    readback = _ExtendedLimit()
    returned = ctypes.c_uint32()
    if not kernel.QueryInformationJobObject(
        handle,
        9,
        ctypes.byref(readback),
        ctypes.sizeof(readback),
        ctypes.byref(returned),
    ):
        raise ctypes.WinError(ctypes.get_last_error())
    flags = int(readback.BasicLimitInformation.LimitFlags)
    cap = int(readback.JobMemoryLimit)
    processes = int(readback.BasicLimitInformation.ActiveProcessLimit)
    expected = (
        (flags & JOB_LIMIT_FLAGS) == JOB_LIMIT_FLAGS
        and cap == JOB_MEMORY_LIMIT
        and processes == ACTIVE_PROCESS_LIMIT
    )
    if not expected:
        raise RuntimeError(
            f"Job limit readback mismatch: flags={flags:#x}, memory={cap}, processes={processes}"
        )
    return {
        "flags": flags,
        "job_memory_limit_bytes": cap,
        "active_process_limit": processes,
        "readback_ok": True,
    }


def _active_processes(tree: Any) -> int:
    info = _JobAccounting()
    returned = ctypes.c_uint32()
    if not tree._kernel32.QueryInformationJobObject(
        tree._job_handle,
        1,
        ctypes.byref(info),
        ctypes.sizeof(info),
        ctypes.byref(returned),
    ):
        raise ctypes.WinError(ctypes.get_last_error())
    return int(info.ActiveProcesses)


def _job_pids(tree: Any) -> list[int]:
    buffer = ctypes.create_string_buffer(8 + ctypes.sizeof(ctypes.c_size_t) * 64)
    returned = ctypes.c_uint32()
    if not tree._kernel32.QueryInformationJobObject(
        tree._job_handle, 3, buffer, len(buffer), ctypes.byref(returned)
    ):
        raise ctypes.WinError(ctypes.get_last_error())
    count = ctypes.c_uint32.from_buffer(buffer, 4).value
    pids = (ctypes.c_size_t * 64).from_buffer(buffer, 8)
    return [int(pids[index]) for index in range(min(count, 64))]


def _run_case(
    *,
    python_exe: str,
    out_dir: Path,
    name: str,
    args: list[str],
    timeout: int,
    tail_chars: int,
    extra_env: dict[str, str] | None = None,
) -> dict[str, Any]:
    """在單一受控 Job Object 中執行一組 Python 驗證命令並確認自然排空。"""
    free_before = _free_ram()
    if free_before < JOB_MEMORY_LIMIT:
        raise RuntimeError(f"Available RAM {free_before} is below required 8 GiB")
    log_path = out_dir / f"{name}.log"
    proc_path = out_dir / f"{name}.process.json"
    command = [python_exe, *args]
    env = os.environ.copy()
    if Path("C:/t").exists():
        env.update({"TEMP": "C:/t", "TMP": "C:/t"})
    env.update(
        {
            "QT_QPA_PLATFORM": "offscreen",
            "PYTHONIOENCODING": "utf-8",
            "BALDR_UPDATE_TAB_QA_LOG_DIR": str(out_dir / "update_tab"),
        }
    )
    if extra_env:
        env.update(extra_env)

    tree = owned._OwnedProcessTree()
    limits = _configure_job(tree)
    child = None
    code = None
    timed_out = False
    termination = None
    error = None
    active_before_close = None
    remaining_job_pids: list[int] = []
    close_error = None
    pid = None
    started = datetime.now(timezone.utc).isoformat()
    try:
        with log_path.open("wb") as log:
            child = owned._spawn_owned_child(
                command,
                cwd=PROJECT_ROOT,
                env=env,
                log_handle=log,
                owned_process_tree=tree,
            )
            pid = int(child.pid)
            try:
                code = child.wait(timeout=timeout)
            except subprocess.TimeoutExpired:
                timed_out = True
                code, termination = owned._terminate_owned_child(child, 5.0)
        drain_deadline = time.monotonic() + 10.0
        active_before_close = _active_processes(tree)
        while active_before_close and time.monotonic() < drain_deadline:
            time.sleep(0.1)
            active_before_close = _active_processes(tree)
        remaining_job_pids = _job_pids(tree) if active_before_close else []
        if active_before_close != 0:
            error = (
                f"Owned Job still has {active_before_close} active process(es) "
                f"after natural drain wait; pids={remaining_job_pids}"
            )
    except BaseException as exc:
        error = f"{type(exc).__name__}: {exc}"
    finally:
        if child is not None and child.poll() is None:
            code, termination = owned._terminate_owned_child(child, 5.0)
            error = error or "child required forced termination"
        try:
            tree.close()
        except BaseException as exc:
            close_error = f"{type(exc).__name__}: {exc}"
        if child is not None:
            try:
                child.close()
            except BaseException as exc:
                close_error = close_error or f"{type(exc).__name__}: {exc}"

    pid_running = owned._is_process_pid_running(pid) if pid is not None else None
    log_text = (
        log_path.read_text(encoding="utf-8", errors="replace")
        if log_path.exists()
        else ""
    )
    passed = (
        code == 0
        and not timed_out
        and not error
        and not close_error
        and active_before_close == 0
        and pid_running is not True
    )
    result = {
        "name": name,
        "command": command,
        "started_at": started,
        "ended_at": datetime.now(timezone.utc).isoformat(),
        "return_code": code,
        "timed_out": timed_out,
        "termination_action": termination,
        "error": error,
        "job_limits": limits,
        "available_ram_before_bytes": free_before,
        "active_processes_before_close": active_before_close,
        "remaining_job_pids_before_close": remaining_job_pids,
        "process_tree_closed": close_error is None,
        "process_close_error": close_error,
        "root_pid": pid,
        "root_running_after_close": pid_running,
        "log_path": str(log_path),
        "status": "pass" if passed else "fail",
    }
    proc_path.write_text(
        json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    print(
        f'[{result["status"].upper()}] {name} rc={code} active={active_before_close} close_error={close_error}',
        flush=True,
    )
    if log_text and tail_chars > 0:
        print(log_text[-tail_chars:], flush=True)
    return result


def _parse_case_spec(spec: str) -> tuple[str, list[str], int]:
    """解析 `name::timeout::args...` 格式的案例定義。"""
    parts = spec.split("::", 2)
    if len(parts) != 3:
        raise ValueError(
            f"無效的 --case 格式（預期 'name::timeout_sec::python_args'）：{spec}"
        )
    name, timeout_str, raw_args = parts
    return name.strip(), shlex.split(raw_args, posix=False), int(timeout_str.strip())


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="共用受控 Windows Job Object 的 Python 驗證執行器"
    )
    parser.add_argument("--task-id", help="將收據綁定本任務的 HEAD、檔案雜湊和原始 log")
    parser.add_argument(
        "--output-dir",
        default=os.environ.get("BALDR_QA_OUTPUT_ROOT"),
        help="輸出 log、process.json 與 summary.json 的目錄（亦可用 BALDR_QA_OUTPUT_ROOT 指定）",
    )
    parser.add_argument(
        "--compile",
        nargs="+",
        default=None,
        help="選填：先執行一組 -m py_compile 檢查的 Python 檔案清單",
    )
    parser.add_argument(
        "--case",
        action="append",
        default=[],
        help="可重複指定：'name::timeout_sec::python_args'",
    )
    parser.add_argument(
        "--name",
        default="main",
        help="搭配 `-- <python_args...>` 使用的單一案例名稱（預設 main）",
    )
    parser.add_argument(
        "--timeout",
        type=int,
        default=240,
        help="搭配 `-- <python_args...>` 使用的逾時秒數（預設 240）",
    )
    parser.add_argument(
        "--tail-chars",
        type=int,
        default=3000,
        help="每個案例印出 stdout/stderr 尾端的最大字元數（預設 3000）",
    )
    parser.add_argument(
        "--lock-path",
        default=None,
        help="選填：自訂工作區執行鎖檔案路徑（預設為 C:/t/technical_analysis_owned_python_validation.lock）",
    )
    parser.add_argument(
        "remainder",
        nargs=argparse.REMAINDER,
        help="以 `--` 開頭傳入單一 Python 驗證參數（例如 `-- -m pytest tests/test_x.py -q`）",
    )
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    args = parse_args(argv)

    out_dir_raw = args.output_dir
    if not out_dir_raw:
        stamp = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")
        out_dir = PROJECT_ROOT / "output" / "qa" / f"bounded_qa_{stamp}"
    else:
        out_dir = Path(out_dir_raw)
    if args.task_id:
        from scripts import agent_governance as governance
        from scripts import document_control as dc
        relative = out_dir.absolute().relative_to(PROJECT_ROOT).as_posix()
        dc._task_storage_path(PROJECT_ROOT, relative, task_id=args.task_id, evidence=True)
        if out_dir.exists():
            raise ValueError("綁定收據必須使用新的 evidence 子目錄")
    else:
        out_dir.mkdir(parents=True, exist_ok=True)

    python_exe = os.environ.get(
        "BALDR_QA_PYTHON", str(PROJECT_ROOT / ".venv" / "Scripts" / "python.exe")
    )

    commands: list[tuple[str, list[str], int]] = []
    if args.compile:
        commands.append(("compile", ["-m", "py_compile", *args.compile], 60))
    for spec in args.case:
        commands.append(_parse_case_spec(spec))

    rem = list(args.remainder or [])
    if rem and rem[0] == "--":
        rem = rem[1:]
    if rem:
        commands.append((args.name, rem, int(args.timeout)))

    only = set(filter(None, os.environ.get("BALDR_QA_ONLY", "").split(",")))
    if only:
        commands = [cmd for cmd in commands if cmd[0] in only]

    if not commands:
        raise SystemExit("未指定任何驗證命令（請提供 --compile、--case 或 `-- <python_args>`）")

    if args.lock_path:
        lock_path = Path(args.lock_path)
    else:
        lock_base = Path("C:/t") if Path("C:/t").exists() else Path(os.environ.get("TEMP", str(out_dir)))
        lock_path = lock_base / "technical_analysis_owned_python_validation.lock"
    lock_path.parent.mkdir(parents=True, exist_ok=True)

    if args.task_id:
        names = [name for name, _, _ in commands]
        if len(set(names)) != len(names) or not all(dc.TASK_ID_PATTERN.fullmatch(n) for n in names):
            raise ValueError("受控案例須使用唯一且安全的名稱")
    results: list[dict[str, Any]] = []
    with lock_path.open("a+b") as lock:
        if lock.seek(0, os.SEEK_END) == 0:
            lock.write(b"0")
            lock.flush()
        lock.seek(0)
        msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
        try:
            if args.task_id:
                before = governance.binding(PROJECT_ROOT, args.task_id)
                out_dir.mkdir(parents=True, exist_ok=False)
            for name, cmd_args, timeout in commands:
                result = _run_case(
                    python_exe=python_exe,
                    out_dir=out_dir,
                    name=name,
                    args=cmd_args,
                    timeout=timeout,
                    tail_chars=args.tail_chars,
                )
                results.append(result)
                if (
                    result["active_processes_before_close"] != 0
                    or result["process_close_error"]
                    or result["root_running_after_close"] is True
                ):
                    print(
                        "Stopping validation because the owned Job did not drain cleanly.",
                        flush=True,
                    )
                    break
        finally:
            lock.seek(0)
            msvcrt.locking(lock.fileno(), msvcrt.LK_UNLCK, 1)

    summary = {
        "schema_version": "baldr-owned-python-validation.v1",
        "run_id": out_dir.name,
        "limits": {
            "job_memory_limit_bytes": JOB_MEMORY_LIMIT,
            "active_process_limit": ACTIVE_PROCESS_LIMIT,
            "minimum_available_ram_bytes": JOB_MEMORY_LIMIT,
        },
        "results": results,
    }
    if args.task_id:
        after = governance.binding(PROJECT_ROOT, args.task_id)
        summary.update(source_before=before, source_after=after)
        for result in results:
            result["log_sha256"] = hashlib.sha256(Path(result["log_path"]).read_bytes()).hexdigest()
    (out_dir / "summary.json").write_text(
        json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    brief = [
        {
            k: r.get(k)
            for k in (
                "name",
                "status",
                "return_code",
                "active_processes_before_close",
                "error",
            )
        }
        for r in results
    ]
    print("SUMMARY=" + json.dumps(brief, ensure_ascii=False), flush=True)
    all_passed = bool(results) and all(r.get("status") == "pass" for r in results)
    return 0 if all_passed and (not args.task_id or before == after) else 1


if __name__ == "__main__":
    raise SystemExit(main())
