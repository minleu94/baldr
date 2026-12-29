from __future__ import annotations

import os
from pathlib import Path
import subprocess
import sys
import json
import pytest
from scripts.inspect_scheduled_task_registration import EXPECTED_TASKS


ROOT = Path(__file__).resolve().parents[1]
SCHEDULED_DIR = ROOT / "scripts" / "scheduled"


TASK_NAMES = tuple(spec["name"] for spec in EXPECTED_TASKS)

WEEKLY_TASK_NAME = "baldr-v2-2-weekly-collection"


def test_register_cmd_routes_modes_without_a_duplicate_legacy_task_table() -> None:
    text = (SCHEDULED_DIR / "register_baldr_scheduled_tasks.cmd").read_text(encoding="utf-8")

    assert "register_baldr_scheduled_tasks.ps1" in text
    assert 'set "PS_MODE=Register"' in text
    assert 'set "PS_MODE=RegisterAll"' in text
    assert 'set "PS_MODE=WeeklyRegister"' in text
    assert "schtasks.exe /Create" not in text
    assert "04:20" not in text
    assert "Asia/Taipei 08:25 (+08:00)" not in text


def test_freshness_cmd_exposes_explicit_acl_safe_status_and_log_paths() -> None:
    text = (SCHEDULED_DIR / "run_daily_data_freshness_check.cmd").read_text(encoding="utf-8")

    assert "BALDR_FRESHNESS_STATUS_PATH" in text
    assert "BALDR_FRESHNESS_LOG_PATH" in text
    assert "--status-path" in text
    assert "--log-path" in text
    assert "OUTPUT_ROOT cannot block" in text


def test_register_powershell_uses_the_read_only_inventory_and_safe_com_updates() -> None:
    text = (SCHEDULED_DIR / "register_baldr_scheduled_tasks.ps1").read_text(encoding="utf-8")

    assert "--registration-plan-json" in text
    assert "RegisterTaskDefinition" in text
    assert "Invoke-Readback" in text
    assert "Test-Readback" in text
    assert "+08:00" in text
    assert "CreatePrincipalSid" in text
    assert "INTENTIONALLY_DISABLED_TASKS" not in text  # policy comes from the shared inventory
    assert "-Force" not in text
    assert "Set-Content" not in text
    assert "Register-ScheduledTask" not in text
    assert "WeeklyRegister" in text
    assert "RegisterAll" in text


def test_register_dryrun_plan_only_is_json_and_has_no_scheduler_side_effects() -> None:
    script = SCHEDULED_DIR / "register_baldr_scheduled_tasks.ps1"
    result = subprocess.run(
        [
            "powershell.exe", "-NoLogo", "-NoProfile", "-ExecutionPolicy", "Bypass",
            "-File", str(script), "-Mode", "DryRun", "-PlanOnly", "-RepoRoot", str(ROOT),
        ],
        cwd=ROOT,
        capture_output=True,
        check=False,
        text=True,
    )

    assert result.returncode == 0, result.stderr
    report = json.loads(result.stdout)
    assert report["status"] == "dry_run"
    assert report["writes_performed"] is False
    assert report["readback_performed"] is False
    assert len(report["tasks"]) == len(EXPECTED_TASKS) == 29
    assert any(item["name"] == WEEKLY_TASK_NAME and item["schedule"] == "WEEKLY SUN 18:00" for item in report["tasks"])
    assert {
        item["name"] for item in report["tasks"] if item["enabled_policy"] == "disabled"
    } == {
        "baldr-decision-evidence-capture-daily",
        "baldr-forward-outcomes-daily",
        "baldr-ml-direct-chain-maintainer",
        "baldr-credit-candidate-preopen-retry",
    }
    assert all(
        item["start_boundary"].endswith("+08:00")
        for item in report["tasks"] if "+08:00" in item["schedule"]
    )


def test_query_and_unregister_cmd_include_all_task_names() -> None:
    query_text = (SCHEDULED_DIR / "query_baldr_scheduled_tasks.cmd").read_text(encoding="utf-8")
    unregister_text = (SCHEDULED_DIR / "unregister_baldr_scheduled_tasks.cmd").read_text(encoding="utf-8")

    assert "inspect_scheduled_task_registration.py" in query_text
    assert "baldr-data-update-quick-daily" in unregister_text
    assert "baldr-decision-snapshot-only-daily" in unregister_text
    assert "baldr-ml-direct-chain-maintainer" in unregister_text
    assert WEEKLY_TASK_NAME in unregister_text
    assert "baldr-evidence-working-copy-smoke-manual" not in query_text
    assert "baldr-evidence-working-copy-smoke-manual" in unregister_text


@pytest.mark.parametrize("missing_task", [
    "baldr-ml-allocation-copilot-daily",
    "baldr-recommendation-calibration-learning-banktaiwan-shadow-daily",
])
def test_query_cmd_returns_nonzero_when_a_task_is_missing(tmp_path: Path, missing_task: str) -> None:
    fake_schtasks = tmp_path / "fake_schtasks.cmd"
    fake_schtasks.write_text(
        "\n".join(
            (
                "@echo off",
                f"echo %* | findstr /C:\"{missing_task}\" >nul",
                "if not errorlevel 1 exit /b 1",
                "exit /b 0",
            )
        ),
        encoding="utf-8",
    )
    env = os.environ.copy()
    env["BALDR_SCHTASKS_EXE"] = str(fake_schtasks)
    env["BALDR_COM_QUERY_PYTHON"] = str(tmp_path / "missing_python.exe")
    env["BALDR_PYTHON"] = sys.executable

    result = subprocess.run(
        [
            "cmd.exe",
            "/d",
            "/c",
            str(SCHEDULED_DIR / "query_baldr_scheduled_tasks.cmd"),
        ],
        cwd=ROOT,
        env=env,
        capture_output=True,
        check=False,
        text=True,
    )

    assert result.returncode == 1
    report = json.loads(result.stdout)
    assert report["confirmed_missing_count"] == 0
    assert report["unknown_count"] == 1
    missing = next(item for item in report["tasks"] if item["name"] == missing_task)
    assert missing["status"] == "unknown"
    assert "Task not found:" not in result.stdout


def test_query_cmd_returns_zero_when_all_tasks_exist(tmp_path: Path) -> None:
    fake_schtasks = tmp_path / "fake_schtasks.cmd"
    fake_schtasks.write_text("@echo off\nexit /b 0\n", encoding="utf-8")
    env = os.environ.copy()
    env["BALDR_SCHTASKS_EXE"] = str(fake_schtasks)
    env["BALDR_COM_QUERY_PYTHON"] = str(tmp_path / "missing_python.exe")
    env["BALDR_PYTHON"] = sys.executable

    result = subprocess.run(
        [
            "cmd.exe",
            "/d",
            "/c",
            str(SCHEDULED_DIR / "query_baldr_scheduled_tasks.cmd"),
        ],
        cwd=ROOT,
        env=env,
        capture_output=True,
        check=False,
        text=True,
    )

    assert result.returncode == 0, result.stdout + result.stderr
    report = json.loads(result.stdout)
    from scripts.inspect_scheduled_task_registration import EXPECTED_TASKS

    assert report["available_count"] == len(EXPECTED_TASKS)
    assert {task["name"] for task in report["tasks"]} == {task["name"] for task in EXPECTED_TASKS}
    assert report["all_available"] is True


def test_weekly_register_creates_only_the_sunday_sidecar_collection_task() -> None:
    text = (SCHEDULED_DIR / "register_baldr_scheduled_tasks.cmd").read_text(encoding="utf-8")
    ps_text = (SCHEDULED_DIR / "register_baldr_scheduled_tasks.ps1").read_text(encoding="utf-8")

    assert "weekly-register" in text
    assert 'WeeklyRegister' in text
    assert "WeeklyRegister" in ps_text
    assert "WEEKLY *" in ps_text
    plan = __import__("scripts.inspect_scheduled_task_registration", fromlist=["build_registration_plan"]).build_registration_plan()
    weekly = [item for item in plan["tasks"] if item["schedule"].startswith("WEEKLY ")]
    assert {item["name"] for item in weekly} == {
        WEEKLY_TASK_NAME,
        "baldr-ml-arena-odl-forward-capture",
    }


def test_weekly_task_is_queryable_and_unregistrable_without_daily_task_changes() -> None:
    query_text = (SCHEDULED_DIR / "query_baldr_scheduled_tasks.cmd").read_text(encoding="utf-8")
    unregister_text = (SCHEDULED_DIR / "unregister_baldr_scheduled_tasks.cmd").read_text(encoding="utf-8")

    from scripts.inspect_scheduled_task_registration import EXPECTED_TASKS

    assert WEEKLY_TASK_NAME in {item["name"] for item in EXPECTED_TASKS}
    assert "inspect_scheduled_task_registration.py" in query_text
    assert WEEKLY_TASK_NAME in unregister_text


def test_register_cmd_routes_all_supported_modes_to_the_safe_powershell_registrar() -> None:
    text = (SCHEDULED_DIR / "register_baldr_scheduled_tasks.cmd").read_text(encoding="utf-8")

    assert "register_baldr_scheduled_tasks.ps1" in text
    assert 'set "PS_MODE=Register"' in text
    assert 'set "PS_MODE=RegisterAll"' in text
    assert 'set "PS_MODE=WeeklyRegister"' in text
    assert "schtasks.exe /Create" not in text
    assert "-CreatePrincipalSid" in text


def test_register_dryrun_displays_the_weekly_sunday_task_definition() -> None:
    script = SCHEDULED_DIR / "register_baldr_scheduled_tasks.ps1"
    result = subprocess.run(
        [
            "powershell.exe", "-NoLogo", "-NoProfile", "-ExecutionPolicy", "Bypass",
            "-File", str(script), "-Mode", "DryRun", "-PlanOnly", "-RepoRoot", str(ROOT),
        ],
        cwd=ROOT,
        capture_output=True,
        check=False,
        text=True,
    )

    assert result.returncode == 0, result.stderr
    report = json.loads(result.stdout)
    weekly = next(item for item in report["tasks"] if item["name"] == WEEKLY_TASK_NAME)
    assert weekly["schedule"] == "WEEKLY SUN 18:00"
    assert report["writes_performed"] is False


def test_safe_registrar_uses_fixed_offset_and_readback_without_force_overwrite() -> None:
    cmd_text = (SCHEDULED_DIR / "register_baldr_scheduled_tasks.cmd").read_text(encoding="utf-8")
    ps_text = (SCHEDULED_DIR / "register_baldr_scheduled_tasks.ps1").read_text(encoding="utf-8")
    assert "RegisterTaskDefinition" in ps_text
    assert "Invoke-Readback $selectedNames" in ps_text
    assert "Test-Readback $postReadback $operations" in ps_text
    assert "+08:00" in ps_text
    assert "-Force" not in ps_text
    assert "schtasks.exe /Create" not in cmd_text


def test_weekly_collection_wrappers_bind_controller_and_current_writer_without_pit_promotion() -> None:
    cmd_text = (SCHEDULED_DIR / "run_v2_2_weekly_collection.cmd").read_text(encoding="utf-8")
    powershell_text = (SCHEDULED_DIR / "run_v2_2_weekly_collection.ps1").read_text(encoding="utf-8")

    assert "powershell.exe" not in cmd_text.lower()
    for text in (cmd_text, powershell_text):
        assert "weekly_collection_controller.py" in text
        assert "run_current_fundamentals_scheduled.py" in text
        assert "BALDR_ENABLE_CURRENT_FUNDAMENTAL_UPDATE" in text
        assert "--save-history" not in text
        assert "--confirm-action-items" not in text
