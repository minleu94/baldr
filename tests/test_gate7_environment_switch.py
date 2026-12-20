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
