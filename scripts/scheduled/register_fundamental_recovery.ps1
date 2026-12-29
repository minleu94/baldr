param([switch]$PlanOnly,[ValidateSet('MonthlyAndSources','DirectStatements')][string]$Kind='MonthlyAndSources')
$ErrorActionPreference = 'Stop'
$taskName = if ($Kind -eq 'DirectStatements') { 'baldr-statement-direct-recovery-daily' } else { 'baldr-fundamental-recovery-daily' }
$startTime = if ($Kind -eq 'DirectStatements') { '15:30' } else { '19:00' }
$repoRoot = (Resolve-Path -LiteralPath (Join-Path $PSScriptRoot '..\..')).Path
$pythonw = Join-Path $repoRoot '.venv\Scripts\pythonw.exe'
$launcher = Join-Path $PSScriptRoot 'run_scheduled_cmd_hidden.py'
$wrapper = Join-Path $PSScriptRoot $(if ($Kind -eq 'DirectStatements') { 'run_statement_direct_recovery.cmd' } else { 'run_fundamental_recovery.cmd' })
if ([TimeZoneInfo]::Local.Id -ne 'Pacific Standard Time') {
    throw '此註冊入口需要 Pacific 主機，以固定台北 +08:00 明確設定觸發時間。'
}
foreach ($path in @($pythonw,$launcher,$wrapper)) {
    if (-not (Test-Path -LiteralPath $path -PathType Leaf)) { throw "必要檔案不存在：$path" }
}
if (Get-ScheduledTask -TaskName $taskName -ErrorAction SilentlyContinue) {
    throw '同名排程已存在；不覆蓋既有排程。'
}
$arguments = '"' + $launcher + '" --task ' + $taskName
$taipeiDate = [DateTimeOffset]::UtcNow.ToOffset([TimeSpan]::FromHours(8)).ToString('yyyy-MM-dd')
$boundary = "${taipeiDate}T${startTime}:00+08:00"
$plan = [ordered]@{ TaskName=$taskName; Execute=$pythonw; Arguments=$arguments; WorkingDirectory=$repoRoot; StartBoundary=$boundary; StartWhenAvailable=$true; ExecutionTimeLimit='PT1H'; MultipleInstances='IgnoreNew'; User=$env:USERNAME; LogonType='Interactive'; RunLevel='Limited' }
if ($PlanOnly) { $plan | ConvertTo-Json; exit 0 }
$action = New-ScheduledTaskAction -Execute $pythonw -Argument $arguments -WorkingDirectory $repoRoot
$trigger = New-ScheduledTaskTrigger -Daily -At $startTime
$trigger.StartBoundary = $boundary
$principal = New-ScheduledTaskPrincipal -UserId $env:USERNAME -LogonType Interactive -RunLevel Limited
$settings = New-ScheduledTaskSettingsSet -ExecutionTimeLimit (New-TimeSpan -Hours 1) -MultipleInstances IgnoreNew -StartWhenAvailable -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries
Register-ScheduledTask -TaskName $taskName -Action $action -Trigger $trigger -Principal $principal -Settings $settings -Description 'Recover verified missing monthly fundamentals and retry quarterly source windows; no historical PIT promotion without numeric version proof.' | Out-Null
Get-ScheduledTask -TaskName $taskName | Select-Object TaskName,State,@{n='StartBoundary';e={$_.Triggers[0].StartBoundary}},@{n='StartWhenAvailable';e={$_.Settings.StartWhenAvailable}},@{n='ExecutionTimeLimit';e={$_.Settings.ExecutionTimeLimit}} | ConvertTo-Json
