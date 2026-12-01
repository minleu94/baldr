param([switch]$ConfirmRegistration)
$ErrorActionPreference = 'Stop'

$repoRoot = (Resolve-Path (Join-Path $PSScriptRoot '..\..')).Path
$scriptPath = Join-Path $PSScriptRoot 'capture_tier1_pit_snapshots.py'
$pythonw = Join-Path $repoRoot '.venv\Scripts\pythonw.exe'

if (-not (Test-Path -LiteralPath $scriptPath -PathType Leaf)) {
    throw "找不到快照腳本：$scriptPath"
}
if (-not (Test-Path -LiteralPath $pythonw -PathType Leaf)) {
    throw "找不到專案虛擬環境：$pythonw"
}

$taipei = [TimeZoneInfo]::FindSystemTimeZoneById('Taipei Standard Time')
$now = [TimeZoneInfo]::ConvertTime([DateTimeOffset]::UtcNow, $taipei)

function Get-Boundary([int]$Hour, [int]$Minute) {
    $t = $now.Date.AddHours($Hour).AddMinutes($Minute)
    if ($t -le $now.DateTime) { $t = $t.AddDays(1) }
    return $t.ToString("yyyy-MM-dd'T'HH:mm:ss", [Globalization.CultureInfo]::InvariantCulture) + '+08:00'
}

$specs = @(
    @{
        TaskName = 'Baldr-PIT-MOPS-First-Release-Daily'
        Description = 'Baldr Tier-1 PIT MOPS daily first-release revenue snapshot (candidate-only).'
        StartBoundary = (Get-Boundary 18 30)
        Arguments = ('"' + $scriptPath + '" --mode mops')
    },
    @{
        TaskName = 'Baldr-PIT-Credit-SBL-Daily'
        Description = 'Baldr Tier-1 PIT Credit and SBL short-sale OpenAPI snapshot (11680/11387/11632, candidate-only).'
        StartBoundary = (Get-Boundary 18 35)
        Arguments = ('"' + $scriptPath + '" --mode credit_sbl')
    },
    @{
        TaskName = 'Baldr-PIT-US-Close-Clock-Daily'
        Description = 'Baldr Tier-1 PIT US pre-open close clock snapshot before 08:00 Taipei (advisory-only).'
        StartBoundary = (Get-Boundary 7 40)
        Arguments = ('"' + $scriptPath + '" --mode us_clock')
    }
)

if (-not $ConfirmRegistration) {
    $plan = $specs | ForEach-Object {
        [pscustomobject]@{
            status = 'DRY_RUN_REGISTRATION_PLAN'
            task = $_.TaskName
            trigger_taipei = $_.StartBoundary
            arguments = $_.Arguments
        }
    }
    $plan | ConvertTo-Json -Depth 4
    exit 0
}

$sid = [Security.Principal.WindowsIdentity]::GetCurrent().User.Value
$cmd = [Security.SecurityElement]::Escape($pythonw)
$directory = [Security.SecurityElement]::Escape($repoRoot)

$registered = @()
foreach ($spec in $specs) {
    $taskName = $spec.TaskName
    if (Get-ScheduledTask -TaskName $taskName -ErrorAction SilentlyContinue) {
        throw "同名排程已存在，保留原註冊：$taskName"
    }
    $desc = [Security.SecurityElement]::Escape($spec.Description)
    $argv = [Security.SecurityElement]::Escape($spec.Arguments)
    $xml = @"
<?xml version="1.0" encoding="UTF-16"?>
<Task version="1.2" xmlns="http://schemas.microsoft.com/windows/2004/02/mit/task">
  <RegistrationInfo><Description>$desc</Description><URI>\$taskName</URI></RegistrationInfo>
  <Triggers>
    <CalendarTrigger><StartBoundary>$($spec.StartBoundary)</StartBoundary><Enabled>true</Enabled><ScheduleByDay><DaysInterval>1</DaysInterval></ScheduleByDay></CalendarTrigger>
  </Triggers>
  <Principals><Principal id="LocalUser"><UserId>$sid</UserId><LogonType>InteractiveToken</LogonType><RunLevel>LeastPrivilege</RunLevel></Principal></Principals>
  <Settings>
    <MultipleInstancesPolicy>IgnoreNew</MultipleInstancesPolicy><DisallowStartIfOnBatteries>false</DisallowStartIfOnBatteries>
    <StopIfGoingOnBatteries>false</StopIfGoingOnBatteries><StartWhenAvailable>false</StartWhenAvailable>
    <RunOnlyIfNetworkAvailable>false</RunOnlyIfNetworkAvailable><AllowHardTerminate>true</AllowHardTerminate>
    <WakeToRun>false</WakeToRun><Enabled>true</Enabled><ExecutionTimeLimit>PT5M</ExecutionTimeLimit>
  </Settings>
  <Actions Context="LocalUser"><Exec><Command>$cmd</Command><Arguments>$argv</Arguments><WorkingDirectory>$directory</WorkingDirectory></Exec></Actions>
</Task>
"@
    Register-ScheduledTask -TaskName $taskName -Xml $xml | Out-Null
    $task = Get-ScheduledTask -TaskName $taskName
    if ("$($task.State)" -notin @('Ready', 'Running')) {
        Disable-ScheduledTask -TaskName $taskName | Out-Null
        throw "排程註冊狀態異常：$taskName"
    }
    $registered += [pscustomobject]@{
        status = 'REGISTERED_AND_VERIFIED'
        task_name = $taskName
        trigger_taipei = $spec.StartBoundary
        state = "$($task.State)"
    }
}

$registered | ConvertTo-Json -Depth 4
