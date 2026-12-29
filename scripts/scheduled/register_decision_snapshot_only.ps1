$ErrorActionPreference = 'Stop'
$taskName = 'baldr-decision-snapshot-only-daily'
$repoRoot = (Resolve-Path -LiteralPath (Join-Path $PSScriptRoot '..\..')).Path
$pythonw = Join-Path $repoRoot '.venv\Scripts\pythonw.exe'
$launcher = Join-Path $PSScriptRoot 'run_scheduled_cmd_hidden.py'
$wrapper = Join-Path $PSScriptRoot 'run_decision_snapshot_only.cmd'
foreach ($path in @($pythonw, $launcher, $wrapper)) {
    if (-not (Test-Path -LiteralPath $path -PathType Leaf)) { throw "必要檔案不存在：$path" }
}
if (Get-ScheduledTask -TaskName $taskName -ErrorAction SilentlyContinue) {
    throw '同名排程已存在，請先核對現有設定。'
}
$arguments = '"' + $launcher + '" --task ' + $taskName
$action = New-ScheduledTaskAction -Execute $pythonw -Argument $arguments -WorkingDirectory $repoRoot
$trigger = New-ScheduledTaskTrigger -Daily -At '22:30'
$taipeiDate = [DateTimeOffset]::UtcNow.ToOffset([TimeSpan]::FromHours(8)).ToString('yyyy-MM-dd')
$trigger.StartBoundary = "${taipeiDate}T22:30:00+08:00"
$principal = New-ScheduledTaskPrincipal -UserId $env:USERNAME -LogonType Interactive -RunLevel Limited
$settings = New-ScheduledTaskSettingsSet -ExecutionTimeLimit (New-TimeSpan -Minutes 10) -MultipleInstances IgnoreNew -StartWhenAvailable -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -RestartCount 2 -RestartInterval (New-TimeSpan -Minutes 30)
Register-ScheduledTask -TaskName $taskName -Action $action -Trigger $trigger -Principal $principal -Settings $settings -Description 'Daily research-only Decision Desk snapshot after Quick; no Evidence Event or broker action.' | Out-Null
