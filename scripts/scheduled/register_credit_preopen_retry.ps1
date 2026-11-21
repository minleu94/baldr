$ErrorActionPreference = 'Stop'
$taskName = 'baldr-credit-candidate-preopen-retry'
$repoRoot = (Resolve-Path -LiteralPath (Join-Path $PSScriptRoot '..\..')).Path
$pythonw = Join-Path $repoRoot '.venv\Scripts\pythonw.exe'
$launcher = Join-Path $PSScriptRoot 'run_scheduled_cmd_hidden.py'
$wrapper = Join-Path $PSScriptRoot 'run_credit_preopen_retry.cmd'
if ([TimeZoneInfo]::Local.Id -ne 'Pacific Standard Time') {
    throw '此註冊入口只支援 Pacific 主機；請重新設計時區觸發，不可猜測。'
}
foreach ($path in @($pythonw, $launcher, $wrapper)) {
    if (-not (Test-Path -LiteralPath $path -PathType Leaf)) { throw "必要檔案不存在：$path" }
}
if (Get-ScheduledTask -TaskName $taskName -ErrorAction SilentlyContinue) {
    throw '同名排程已存在；不覆蓋或變更既有設定。'
}
$arguments = '"' + $launcher + '" --task ' + $taskName
$action = New-ScheduledTaskAction -Execute $pythonw -Argument $arguments -WorkingDirectory $repoRoot
$trigger = New-ScheduledTaskTrigger -Daily -At '07:45'
$taipeiDate = [DateTimeOffset]::UtcNow.ToOffset([TimeSpan]::FromHours(8)).ToString('yyyy-MM-dd')
$trigger.StartBoundary = "${taipeiDate}T07:45:00+08:00"
$principal = New-ScheduledTaskPrincipal -UserId $env:USERNAME -LogonType Interactive -RunLevel Limited
$settings = New-ScheduledTaskSettingsSet -ExecutionTimeLimit (New-TimeSpan -Minutes 10) -MultipleInstances IgnoreNew
Register-ScheduledTask -TaskName $taskName -Action $action -Trigger $trigger -Principal $principal -Settings $settings -Description 'Only retry missing previous-session TWSE/TPEx credit candidate data; no formal DB or broker action.' | Out-Null
