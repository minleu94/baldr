"""以無命令視窗的子程序執行固定 Baldr Task，保存獨立啟動／結束證據。

Windows Task 以 pythonw.exe 呼叫本檔；原 CMD、觸發時間、權限與 child
行為保留。這份收據只證明程序退出，不授予資料、模型或整鏈成功資格。
"""
from __future__ import annotations

import argparse
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import subprocess
from uuid import uuid4

ROOT = Path(__file__).resolve().parents[2]
TASK_SCRIPTS = {
    "baldr-decision-snapshot-only-daily": "run_decision_snapshot_only.cmd",
    "baldr-data-update-quick-daily": "run_daily_data_update_quick.cmd",
    "baldr-official-market-events-daily": "run_official_market_event_backfill.cmd",
    "baldr-data-freshness-check-daily": "run_daily_data_freshness_check.cmd",
    "baldr-ml-raw-pit-refresh-daily": "run_ml_raw_pit_refresh.cmd",
    "baldr-recommendation-snapshot-daily": "run_recommendation_snapshot.cmd",
    "baldr-evidence-pipeline-dry-run-daily": "run_evidence_pipeline_dry_run.cmd",
    "baldr-recommendation-calibration-learning-daily": "run_recommendation_calibration_learning.cmd",
    "baldr-recommendation-calibration-learning-banktaiwan-shadow-daily": "run_banktaiwan_recommendation_learning_daily.cmd",
    "baldr-paper-execution-eod-replay-daily": "run_paper_execution_daily_isolated.cmd",
    "baldr-ml-direct-chain-maintainer": "run_ml_direct_chain_maintenance.cmd",
    "baldr-paper-portfolio-daily": "run_paper_portfolio_daily.cmd",
    "baldr-pit-sector-membership-preopen-capture-daily": "run_pit_sector_membership_preopen_capture.cmd",
    "baldr-ml-allocation-forward-daily": "run_ml_allocation_forward_daily.cmd",
    "baldr-formal-pit-sidecar-postcutoff-daily": "run_formal_pit_sidecar_postcutoff.cmd",
    "baldr-paper-event-source-capture-retry-daily": "run_paper_event_source_capture_retry.cmd",
    "baldr-formal-input-producer-daily": "run_formal_input_producer_daily.cmd",
    "baldr-v2-2-weekly-collection": "run_v2_2_weekly_collection.cmd",
    "baldr-fundamental-recovery-daily": "run_fundamental_recovery.cmd",
    "baldr-statement-direct-recovery-daily": "run_statement_direct_recovery.cmd",
    "baldr-ml-arena-odl-forward-capture": "run_ml_arena_odl_forward_capture.cmd",
    "baldr-credit-candidate-preopen-retry": "run_credit_preopen_retry.cmd",
    "baldr-valuation-preopen-retry": "run_valuation_preopen_retry.cmd",
    "baldr-h6d-daily-screener-daily": "run_h6d_daily_screener.cmd",
    "baldr-h6d-weekly-colab-bundle": "run_weekly_colab_bundle.cmd",
    "baldr-gate7-route-b-start": "run_gate7_route_b_start.cmd",
}


def run_task(
    task: str, *, route_b_config: Path | None = None, route_b_spec: Path | None = None,
) -> int:
    env = None
    if task == "baldr-data-freshness-check-daily":
        env = dict(os.environ, BALDR_SCHEDULED_TPEX_RECOVERY="1")
    if task == "baldr-recommendation-snapshot-daily":
        env = dict(os.environ, BALDR_WAIT_TPEX_RECOVERY="1")
    if route_b_config is not None or route_b_spec is not None:
        if task != "baldr-gate7-route-b-start" or route_b_config is None or route_b_spec is None:
            raise ValueError("Route B 設定與規格須成對提供給 Route B Task")
        config = route_b_config.resolve(strict=True)
        spec = route_b_spec.resolve(strict=True)
        if not config.is_file() or not spec.is_file():
            raise ValueError("Route B 設定與規格須為檔案")
        env = dict(os.environ, GATE7_ROUTE_B_CONFIG=str(config), GATE7_ROUTE_B_SPEC=str(spec))
    script = ROOT / "scripts" / "scheduled" / TASK_SCRIPTS[task]
    if not script.is_file() or script.is_symlink():
        raise ValueError("固定 Task CMD 不存在或不是一般檔案")
    now = datetime.now(timezone.utc)
    run_root = ROOT / "output" / "scheduled_launches" / task / (now.strftime("%Y%m%dT%H%M%S%fZ") + "-" + uuid4().hex[:8])
    run_root.mkdir(parents=True, exist_ok=False)
    receipt = {
        "schema_version": "scheduled-hidden-launch.v1", "task": task,
        "script_path": str(script), "started_at": now.isoformat(),
        "launcher_pid": os.getpid(), "child_pid": None,
        "status": "running", "exit_code": None,
        "pipeline_success_claimed": False,
    }
    with (run_root / "started.json").open("x", encoding="utf-8") as stream:
        json.dump(receipt, stream, ensure_ascii=False, indent=2)
    returncode = 2
    try:
        command = [os.environ.get("COMSPEC", "cmd.exe"), "/d", "/c", str(script)]
        with (run_root / "stdout.bin").open("xb") as stdout, (run_root / "stderr.bin").open("xb") as stderr:
            with subprocess.Popen(
                command, cwd=ROOT, stdout=stdout, stderr=stderr,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
                env=env,
            ) as child:
                receipt["child_pid"] = child.pid
                try:
                    returncode = child.wait()
                except BaseException:
                    child.kill()
                    child.wait()
                    raise
        receipt["status"] = "exited"
    except BaseException as error:
        receipt.update(status="launcher_failed", error_type=type(error).__name__, error=str(error)[:500])
    finally:
        receipt.update(exit_code=returncode, completed_at=datetime.now(timezone.utc).isoformat())
        with (run_root / "terminal.json").open("x", encoding="utf-8") as stream:
            json.dump(receipt, stream, ensure_ascii=False, indent=2)
    return returncode


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--task", required=True, choices=tuple(TASK_SCRIPTS))
    parser.add_argument("--route-b-config", type=Path)
    parser.add_argument("--route-b-spec", type=Path)
    args = parser.parse_args()
    try:
        return run_task(args.task, route_b_config=args.route_b_config, route_b_spec=args.route_b_spec)
    except (OSError, ValueError) as error:
        parser.exit(2, f"{error}\n")


if __name__ == "__main__":
    raise SystemExit(main())
