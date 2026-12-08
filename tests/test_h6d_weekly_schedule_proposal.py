"""週資料包提案只供預覽，不改變既有排程清冊。"""
from __future__ import annotations

import json
from pathlib import Path
import subprocess

from scripts.inspect_scheduled_task_registration import EXPECTED_TASKS, build_h6d_colab_proposal
from scripts.scheduled.run_scheduled_cmd_hidden import TASK_SCRIPTS


ROOT = Path(__file__).resolve().parents[1]
TASK = "baldr-h6d-weekly-colab-bundle"


def test_proposal_is_separate_from_existing_registration_inventory() -> None:
    proposal = build_h6d_colab_proposal()["tasks"][0]
    assert TASK not in {item["name"] for item in EXPECTED_TASKS}
    assert proposal["name"] == TASK
    assert proposal["schedule"] == "WEEKLY SUN 19:00 +08:00"
    assert proposal["create_enabled"] is False
    assert proposal["action_mode"] == "hidden"
    assert TASK_SCRIPTS[TASK] == "run_weekly_colab_bundle.cmd"


def test_powershell_proposal_is_plan_only_and_never_registers() -> None:
    result = subprocess.run([
        "powershell.exe", "-NoLogo", "-NoProfile", "-ExecutionPolicy", "Bypass",
        "-File", str(ROOT / "scripts/scheduled/register_baldr_scheduled_tasks.ps1"),
        "-Mode", "ColabWeeklyPlan", "-RepoRoot", str(ROOT),
    ], cwd=ROOT, capture_output=True, text=True, check=False)
    assert result.returncode == 0, result.stderr
    report = json.loads(result.stdout)
    assert report["status"] == "dry_run"
    assert report["writes_performed"] is False
    assert report["readback_performed"] is False
    assert report["safe_to_apply"] is False
    assert len(report["tasks"]) == 1
    assert report["tasks"][0]["name"] == TASK
    assert report["tasks"][0]["operation"] == "proposed_only"
    assert report["tasks"][0]["target_enabled"] is False
    assert report["tasks"][0]["start_boundary"].endswith("T19:00:00+08:00")
