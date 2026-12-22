"""以記憶體替身測試環境切換，絕不寫入 Windows User 環境。"""
import json
import os
from pathlib import Path
import shutil
import subprocess

import pytest


SCRIPT = Path(__file__).resolve().parents[1] / 'scripts/switch_gate7_environment.ps1'
NAMES = ('BALDR_ML_FORMAL_PORTFOLIO_LEDGER_PATH',
         'BALDR_ML_FORMAL_RULE_CHAMPION_HISTORY_PATH',
         'BALDR_ML_PIT_SECTOR_MEMBERSHIP_PATH')


@pytest.mark.parametrize('scenario', ['roundtrip', 'drift', 'strict_failure', 'future', 'duplicate'])
def test_switch_with_memory_environment(tmp_path, scenario):
    powershell = shutil.which('powershell') or shutil.which('pwsh')
    if not powershell:
        pytest.skip('需要 PowerShell')
    paths = {}
    for name in NAMES:
        path = tmp_path / (name + '.json')
        path.write_text('{}', encoding='utf-8')
        paths[name] = str(path)
    config = tmp_path / 'config.json'
    config.write_text(json.dumps({'activation_trading_day': '2999-01-01' if scenario == 'future' else '2000-01-01',
                                  'clock_id': 'fixture', 'clock_manifest_hash': 'sha256:' + 'a' * 64,
                                  'paths': paths}), encoding='utf-8')
    harness = tmp_path / 'harness.ps1'
    harness.write_text(r'''
param($ScriptPath, $ConfigPath, $Scenario)
$ErrorActionPreference = 'Stop'
. $ScriptPath
$script:Fake = @{}
foreach ($name in $script:Gate7Names) {
    $script:Fake["$name/User"] = "old-user-$name"
    $script:Fake["$name/Process"] = "old-process-$name"
}
function Get-Gate7EnvironmentValue($Name, $Scope) { return $script:Fake["$Name/$Scope"] }
function Set-Gate7EnvironmentValue($Name, $Scope, $Value) { $script:Fake["$Name/$Scope"] = $Value }
function Test-Gate7StrictInputs($ConfigPath) {
    if ($Scenario -eq 'strict_failure') { throw 'strict failed' }
}
function Assert-ExpectedFailure($Operation) {
    $failed = $false
    try { Invoke-Gate7EnvironmentSwitch $ConfigPath $Operation } catch { $failed = $true }
    if (-not $failed) { throw 'expected failure' }
}
if ($Scenario -in @('strict_failure', 'future')) {
    Assert-ExpectedFailure 'Apply'
    if (Test-Path -LiteralPath ($ConfigPath + '.environment-backup.json')) { throw 'unexpected backup' }
} else {
    Invoke-Gate7EnvironmentSwitch $ConfigPath 'Apply'
    if ($Scenario -eq 'duplicate') { Assert-ExpectedFailure 'Apply' }
    if ($Scenario -eq 'drift') {
        $script:Fake["$($script:Gate7Names[0])/User"] = 'external'
        Assert-ExpectedFailure 'Rollback'
        if ($script:Fake["$($script:Gate7Names[0])/User"] -ne 'external') { throw 'drift overwritten' }
    } else {
        Invoke-Gate7EnvironmentSwitch $ConfigPath 'Rollback'
        foreach ($name in $script:Gate7Names) {
            if ($script:Fake["$name/User"] -ne "old-user-$name" -or $script:Fake["$name/Process"] -ne "old-process-$name") {
                throw 'restore mismatch'
            }
        }
    }
}
''', encoding='utf-8')
    result = subprocess.run([powershell, '-NoProfile', '-NonInteractive', '-ExecutionPolicy', 'Bypass',
                             '-File', str(harness), str(SCRIPT), str(config), scenario],
                            env={key: value for key, value in os.environ.items() if key.upper() != "PSMODULEPATH"},
                            capture_output=True, text=True, timeout=30)
    assert result.returncode == 0, result.stdout + result.stderr


def test_hidden_launcher_cmd_exit_codes_and_config_validation(tmp_path):
    cmd_script = Path(__file__).resolve().parents[1] / "scripts/scheduled/run_gate7_route_b_start.cmd"
    assert cmd_script.is_file()
    base_env = {k: v for k, v in os.environ.items() if k not in {"GATE7_ROUTE_B_CONFIG", "GATE7_ROUTE_B_SPEC"}}

    # 1. 缺少 GATE7_ROUTE_B_CONFIG → exit 2
    r1 = subprocess.run(
        ["cmd.exe", "/d", "/c", str(cmd_script)],
        env=base_env, capture_output=True, text=True, timeout=15,
    )
    assert r1.returncode == 2
    assert "GATE7_ROUTE_B_CONFIG is not set" in (r1.stdout + r1.stderr)

    # 2. GATE7_ROUTE_B_CONFIG 指向不存在檔案 → exit 2
    env2 = dict(base_env, GATE7_ROUTE_B_CONFIG=str(tmp_path / "missing_switch.json"))
    r2 = subprocess.run(
        ["cmd.exe", "/d", "/c", str(cmd_script)],
        env=env2, capture_output=True, text=True, timeout=15,
    )
    assert r2.returncode == 2
    assert "file not found" in (r2.stdout + r2.stderr)

    # 3. GATE7_ROUTE_B_SPEC 指向不存在檔案 → exit 2
    existing_cfg = tmp_path / "switch.json"
    existing_cfg.write_text("{}", encoding="utf-8")
    env3 = dict(
        base_env,
        GATE7_ROUTE_B_CONFIG=str(existing_cfg),
        GATE7_ROUTE_B_SPEC=str(tmp_path / "missing_spec.json"),
    )
    r3 = subprocess.run(
        ["cmd.exe", "/d", "/c", str(cmd_script)],
        env=env3, capture_output=True, text=True, timeout=15,
    )
    assert r3.returncode == 2
    assert "GATE7_ROUTE_B_SPEC file not found" in (r3.stdout + r3.stderr)


def test_hidden_launcher_interruption_retry_and_receipts(tmp_path, monkeypatch):
    from scripts.scheduled import run_scheduled_cmd_hidden as hidden

    fake_script = tmp_path / "scripts/scheduled/fake_route_b.cmd"
    fake_script.parent.mkdir(parents=True, exist_ok=True)
    fake_script.write_text("@echo off\r\nexit /b 2\r\n", encoding="utf-8")
    monkeypatch.setattr(hidden, "ROOT", tmp_path)
    monkeypatch.setitem(hidden.TASK_SCRIPTS, "baldr-gate7-route-b-start", "fake_route_b.cmd")

    # 正常退出並保存獨立 started.json / terminal.json
    code = hidden.run_task("baldr-gate7-route-b-start")
    assert code == 2
    launch_dirs = list((tmp_path / "output/scheduled_launches/baldr-gate7-route-b-start").iterdir())
    assert len(launch_dirs) == 1
    terminal = json.loads((launch_dirs[0] / "terminal.json").read_text(encoding="utf-8"))
    assert terminal["status"] == "exited"
    assert terminal["exit_code"] == 2
    assert terminal["pipeline_success_claimed"] is False

    # 模擬中斷（KeyboardInterrupt）會終止子程序並寫入 launcher_failed，不殘留程序
    killed = {"flag": False}

    class _FakeChild:
        pid = 99999

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def wait(self):
            if not killed["flag"]:
                raise KeyboardInterrupt("simulated interrupt")
            return -1

        def kill(self):
            killed["flag"] = True

    monkeypatch.setattr(hidden.subprocess, "Popen", lambda *a, **kw: _FakeChild())
    code_interrupted = hidden.run_task("baldr-gate7-route-b-start")
    assert killed["flag"] is True
    assert code_interrupted == 2
    launch_dirs_after = sorted((tmp_path / "output/scheduled_launches/baldr-gate7-route-b-start").iterdir())
    assert len(launch_dirs_after) == 2
    terminal2 = json.loads((launch_dirs_after[-1] / "terminal.json").read_text(encoding="utf-8"))
    assert terminal2["status"] == "launcher_failed"
    assert terminal2["error_type"] == "KeyboardInterrupt"


def test_hidden_launcher_passes_route_b_files_only_to_child(tmp_path, monkeypatch):
    from scripts.scheduled import run_scheduled_cmd_hidden as hidden

    script = tmp_path / "scripts/scheduled/fake_route_b.cmd"
    script.parent.mkdir(parents=True)
    script.write_text(
        '@echo off\r\nif not exist "%GATE7_ROUTE_B_CONFIG%" exit /b 11\r\n'
        'if not exist "%GATE7_ROUTE_B_SPEC%" exit /b 12\r\nexit /b 0\r\n',
        encoding="ascii",
    )
    config = tmp_path / "switch.json"
    spec = tmp_path / "spec.json"
    config.touch()
    spec.touch()
    monkeypatch.setattr(hidden, "ROOT", tmp_path)
    monkeypatch.setitem(hidden.TASK_SCRIPTS, "baldr-gate7-route-b-start", script.name)
    monkeypatch.delenv("GATE7_ROUTE_B_CONFIG", raising=False)
    monkeypatch.delenv("GATE7_ROUTE_B_SPEC", raising=False)
    assert hidden.run_task("baldr-gate7-route-b-start", route_b_config=config, route_b_spec=spec) == 0
    assert "GATE7_ROUTE_B_CONFIG" not in hidden.os.environ
    assert "GATE7_ROUTE_B_SPEC" not in hidden.os.environ
