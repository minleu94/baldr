"""在既有 freshness 自然排程前補試當日 Quick Update 的 TPEx 缺日。"""
from __future__ import annotations

from datetime import datetime
import json
import os
from pathlib import Path
import subprocess
import sys
import time
from uuid import uuid4
from zoneinfo import ZoneInfo


def needs_retry(status: dict, target: str) -> bool:
    if status.get("status") != "passed_with_warnings":
        return False
    if str(status.get("end_date", "")).replace("-", "") != target:
        return False
    steps = [step for step in status.get("steps", [])
             if step.get("name") == "update_tpex_daily_prices"]
    return len(steps) == 1 and target in steps[0].get("result", {}).get("failed_dates", [])


def main() -> int:
    now = datetime.now(ZoneInfo("Asia/Taipei"))
    if not 21 <= now.hour < 23:
        return 0
    data = Path(os.environ.get("DATA_ROOT") or "F:/Min/Python/Project/FA_Data")
    output = Path(os.environ.get("OUTPUT_ROOT") or data / "output")
    path = output / "scheduled/data_update_quick/latest_status.json"
    try:
        original = path.read_bytes()
        status = json.loads(original)
    except (OSError, ValueError):
        return 0
    target = now.strftime("%Y%m%d")
    if not needs_retry(status, target):
        return 0
    # 使用原有 Quick producer、鎖與資料寫入契約，再由 freshness 重新驗證。
    script = Path(__file__).resolve().with_name("run_daily_data_update_quick.cmd")
    evidence = script.parents[2] / "output" / "scheduled_tpex_recovery" / target / uuid4().hex
    evidence.mkdir(parents=True, exist_ok=False)
    prior = evidence / "prior_quick.json"
    with prior.open("xb") as stream:
        stream.write(original)
    print(f"TPEx natural recovery: {target}", flush=True)
    env = dict(os.environ, BALDR_TPEX_RECOVERY_PRIOR_QUICK=str(prior))
    code = subprocess.run(["cmd.exe", "/d", "/c", str(script)], env=env, check=False).returncode
    with (evidence / "terminal.json").open("x", encoding="utf-8") as stream:
        json.dump({"exit_code": code, "completed_at": datetime.now(ZoneInfo("Asia/Taipei")).isoformat()}, stream)
    return code


def wait_for_recovery() -> int:
    now = datetime.now(ZoneInfo("Asia/Taipei"))
    root = Path(__file__).resolve().parents[2] / "output" / "scheduled_tpex_recovery" / now.strftime("%Y%m%d")
    deadline = time.monotonic() + 1800
    while any(not (path.parent / "terminal.json").is_file()
              for path in root.glob("*/prior_quick.json")):
        if time.monotonic() >= deadline or datetime.now(ZoneInfo("Asia/Taipei")).date() != now.date():
            return 2
        time.sleep(15)
    return 0


if __name__ == "__main__":
    raise SystemExit(wait_for_recovery() if sys.argv[1:] == ["--wait"] else main())
