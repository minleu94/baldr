"""獨立基本面恢復工作，限制啟動時段與各來源補試預算。"""

from __future__ import annotations

import argparse
from datetime import datetime, time, timezone
import json
from pathlib import Path
import subprocess
import sys
from uuid import uuid4
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parents[2]


def in_recovery_window(now: datetime) -> bool:
    clock = now.astimezone(ZoneInfo("Asia/Taipei")).time()
    return time(19, 0) <= clock < time(19, 15)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data-root", type=Path, required=True)
    parser.add_argument("--output-root", type=Path, required=True)
    parser.add_argument(
        "--confirm", choices=["append-verified-missing-fundamentals"], required=True
    )
    args = parser.parse_args(argv)
    now = datetime.now(timezone.utc)
    run = (
        args.output_root
        / "scheduled/fundamental_recovery_driver"
        / (now.strftime("%Y%m%dT%H%M%SZ") + "-" + uuid4().hex[:8])
    )
    run.mkdir(parents=True, exist_ok=False)
    stages = []
    receipt = {
        "schema_version": "scheduled-fundamental-recovery-driver.v1",
        "started_at": now.isoformat(),
        "stages": stages,
        "status": "running",
    }
    if not in_recovery_window(now):
        # Windows StartWhenAvailable 可能在 Quick／交易管線執行期間才補啟動；隔離到下一天。
        receipt.update(
            status="deferred_outside_safe_window",
            reason="next_daily_1900_taipei",
            completed_at=datetime.now(timezone.utc).isoformat(),
        )
        (run / "terminal.json").write_text(
            json.dumps(receipt, ensure_ascii=False, indent=2), encoding="utf-8"
        )
        return 0
    db = args.data_root / "sqlite/twstock.db"
    definitions = [
        (
            "monthly",
            "recover_monthly_fundamentals.py",
            [
                "--data-root",
                str(args.data_root),
                "--output-root",
                str(args.output_root),
                "--apply",
                "--confirm",
                args.confirm,
            ],
            1500,
        ),
        (
            "current_statements",
            "run_current_fundamentals_scheduled.py",
            [
                "--output-root",
                str(args.output_root),
                "--db-path",
                str(db),
                "--retry-if-needed",
            ],
            630,
        ),
        (
            "statement_announcements",
            "recover_statement_announcement_windows.py",
            ["--db-path", str(db)],
            840,
        ),
    ]
    for name, script, arguments, budget in definitions:
        command = [sys.executable, str(ROOT / "scripts/scheduled" / script), *arguments]
        log = run / (name + ".log")
        started = datetime.now(timezone.utc)
        with log.open("xb") as stream:
            try:
                result = subprocess.run(
                    command,
                    cwd=ROOT,
                    stdout=stream,
                    stderr=subprocess.STDOUT,
                    timeout=budget,
                    check=False,
                )
                exit_code = result.returncode
            except subprocess.TimeoutExpired:
                exit_code = 124
        stages.append(
            {
                "name": name,
                "started_at": started.isoformat(),
                "completed_at": datetime.now(timezone.utc).isoformat(),
                "exit_code": exit_code,
                "log": str(log),
                "timeout_seconds": budget,
            }
        )
    receipt.update(
        status="completed"
        if all(stage["exit_code"] == 0 for stage in stages)
        else "pending_recovery",
        completed_at=datetime.now(timezone.utc).isoformat(),
    )
    with (run / "terminal.json").open("x", encoding="utf-8") as stream:
        json.dump(receipt, stream, ensure_ascii=False, indent=2)
    print(
        json.dumps(
            {
                "receipt": str(run / "terminal.json"),
                "status": receipt["status"],
                "stages": stages,
            },
            ensure_ascii=True,
        )
    )
    return 0 if receipt["status"] == "completed" else 2


if __name__ == "__main__":
    raise SystemExit(main())
