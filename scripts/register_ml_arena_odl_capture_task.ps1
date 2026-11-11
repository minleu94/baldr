$ErrorActionPreference = "Stop"

$projectRoot = (Resolve-Path (Join-Path $PSScriptRoot "..")).Path
$pythonExe = Join-Path $projectRoot ".venv\Scripts\python.exe"
$pythonwExe = Join-Path $projectRoot ".venv\Scripts\pythonw.exe"
$hiddenLauncher = Join-Path $projectRoot "scripts\scheduled\run_scheduled_cmd_hidden.py"
$collector = Join-Path $projectRoot "scripts\capture_ml_arena_odl_candidates.py"
$outputRoot = "C:\Users\archi\.codex\visualizations\2026\11\05\01a1add3-5b4a-7d12-8860-b58d4d000980\baldr_odl_arena_candidate_capture"
$taskName = "Baldr-ML-Arena-ODL-Forward-Capture"

if (-not (Test-Path -LiteralPath $pythonExe -PathType Leaf)) {
    throw "Project virtual-environment Python was not found."
}
if (-not (Test-Path -LiteralPath $collector -PathType Leaf)) {
    throw "Official ODL collector was not found."
}
if (-not (Test-Path -LiteralPath $pythonwExe -PathType Leaf) -or
    -not (Test-Path -LiteralPath $hiddenLauncher -PathType Leaf) -or
    -not (Test-Path -LiteralPath (Join-Path $PSScriptRoot "scheduled\run_ml_arena_odl_forward_capture.cmd") -PathType Leaf)) {
    throw "Hidden launcher runtime or fixed CMD was not found."
}
if (Get-ScheduledTask -TaskName $taskName -ErrorAction SilentlyContinue) {
    throw "A task named '$taskName' already exists; refusing to replace it."
}

$preflightOutput = & $pythonExe $collector --output-root $outputRoot --preflight
if ($LASTEXITCODE -ne 0) {
    throw "Official ODL / output preflight failed; scheduled task was not created."
}

$taipeiTimeZone = [TimeZoneInfo]::FindSystemTimeZoneById("Taipei Standard Time")
$nowTaipei = [TimeZoneInfo]::ConvertTime([DateTimeOffset]::UtcNow, $taipeiTimeZone)
$startTaipei = [DateTime]::SpecifyKind($nowTaipei.Date.AddHours(17).AddMinutes(20), [DateTimeKind]::Unspecified)
if ($nowTaipei.DateTime -ge $startTaipei) {
    $startTaipei = $startTaipei.AddDays(1)
}
while ($startTaipei.DayOfWeek -in @([DayOfWeek]::Saturday, [DayOfWeek]::Sunday)) {
    $startTaipei = $startTaipei.AddDays(1)
}
$startBoundary = $startTaipei.ToString("yyyy-MM-dd'T'HH:mm:ss", [Globalization.CultureInfo]::InvariantCulture) + "+08:00"

$currentSid = [Security.Principal.WindowsIdentity]::GetCurrent().User.Value
$commandXml = [System.Security.SecurityElement]::Escape($pythonwExe)
$hiddenLauncherXml = [System.Security.SecurityElement]::Escape($hiddenLauncher)
$projectRootXml = [System.Security.SecurityElement]::Escape($projectRoot)
$sidXml = [System.Security.SecurityElement]::Escape($currentSid)

$taskXml = @"
<?xml version="1.0" encoding="UTF-16"?>
<Task version="1.2" xmlns="http://schemas.microsoft.com/windows/2004/02/mit/task">
  <RegistrationInfo>
    <Description>Local candidate-only capture of official TWSE open data for the fixed 20-symbol ML arena research cohort.</Description>
    <URI>\$taskName</URI>
  </RegistrationInfo>
  <Triggers>
    <CalendarTrigger>
      <StartBoundary>$startBoundary</StartBoundary>
      <Enabled>true</Enabled>
      <ScheduleByWeek>
        <DaysOfWeek>
          <Monday />
          <Tuesday />
          <Wednesday />
          <Thursday />
          <Friday />
        </DaysOfWeek>
        <WeeksInterval>1</WeeksInterval>
      </ScheduleByWeek>
    </CalendarTrigger>
  </Triggers>
  <Principals>
    <Principal id="Author">
      <UserId>$sidXml</UserId>
      <LogonType>InteractiveToken</LogonType>
      <RunLevel>LeastPrivilege</RunLevel>
    </Principal>
  </Principals>
  <Settings>
    <MultipleInstancesPolicy>IgnoreNew</MultipleInstancesPolicy>
    <DisallowStartIfOnBatteries>true</DisallowStartIfOnBatteries>
    <StopIfGoingOnBatteries>true</StopIfGoingOnBatteries>
    <AllowHardTerminate>true</AllowHardTerminate>
    <StartWhenAvailable>false</StartWhenAvailable>
    <RunOnlyIfNetworkAvailable>true</RunOnlyIfNetworkAvailable>
    <WakeToRun>false</WakeToRun>
    <Enabled>true</Enabled>
    <Hidden>false</Hidden>
    <ExecutionTimeLimit>PT5M</ExecutionTimeLimit>
  </Settings>
  <Actions Context="Author">
    <Exec>
      <Command>$commandXml</Command>
      <Arguments>"$hiddenLauncherXml" --task baldr-ml-arena-odl-forward-capture</Arguments>
      <WorkingDirectory>$projectRootXml</WorkingDirectory>
    </Exec>
  </Actions>
</Task>
"@

$createdByThisScript = $false
try {
    Register-ScheduledTask -TaskName $taskName -Xml $taskXml | Out-Null
    $createdByThisScript = $true

    [xml]$registeredXml = Export-ScheduledTask -TaskName $taskName
    $namespaces = New-Object System.Xml.XmlNamespaceManager($registeredXml.NameTable)
    $namespaces.AddNamespace("t", "http://schemas.microsoft.com/windows/2004/02/mit/task")
    $startNode = $registeredXml.SelectSingleNode("/t:Task/t:Triggers/t:CalendarTrigger/t:StartBoundary", $namespaces)
    $principalNode = $registeredXml.SelectSingleNode("/t:Task/t:Principals/t:Principal", $namespaces)
    $settingsNode = $registeredXml.SelectSingleNode("/t:Task/t:Settings", $namespaces)
    $commandNode = $registeredXml.SelectSingleNode("/t:Task/t:Actions/t:Exec/t:Command", $namespaces)
    $dayNodes = $registeredXml.SelectNodes("/t:Task/t:Triggers/t:CalendarTrigger/t:ScheduleByWeek/t:DaysOfWeek/*", $namespaces)
    $registeredStart = if ($startNode) { $startNode.InnerText } else { "" }
    $registeredLogon = if ($principalNode) { $principalNode.SelectSingleNode("t:LogonType", $namespaces).InnerText } else { "" }
    $registeredUser = if ($principalNode) { $principalNode.SelectSingleNode("t:UserId", $namespaces).InnerText } else { "" }
    $registeredRunLevel = if ($principalNode) { $principalNode.SelectSingleNode("t:RunLevel", $namespaces).InnerText } else { "" }
    $registeredSid = if ($registeredUser -match "^S-\d-") {
        $registeredUser
    }
    else {
        ([Security.Principal.NTAccount]$registeredUser).Translate([Security.Principal.SecurityIdentifier]).Value
    }
    $registeredDays = @($dayNodes | ForEach-Object { $_.LocalName } | Sort-Object)
    $expectedDays = @("Friday", "Monday", "Thursday", "Tuesday", "Wednesday")
    $multipleInstances = $settingsNode.SelectSingleNode("t:MultipleInstancesPolicy", $namespaces).InnerText
    $startWhenAvailable = $settingsNode.SelectSingleNode("t:StartWhenAvailable", $namespaces).InnerText
    $runOnlyIfNetwork = $settingsNode.SelectSingleNode("t:RunOnlyIfNetworkAvailable", $namespaces).InnerText
    $wakeToRun = $settingsNode.SelectSingleNode("t:WakeToRun", $namespaces).InnerText
    $executionLimit = $settingsNode.SelectSingleNode("t:ExecutionTimeLimit", $namespaces).InnerText
    $registeredArguments = $registeredXml.SelectSingleNode("/t:Task/t:Actions/t:Exec/t:Arguments", $namespaces).InnerText
    $registeredWorkingDirectory = $registeredXml.SelectSingleNode("/t:Task/t:Actions/t:Exec/t:WorkingDirectory", $namespaces).InnerText
    $registeredTask = Get-ScheduledTask -TaskName $taskName
    $objectRunLevel = $registeredTask.Principal.RunLevel
    $effectiveRunLevel = if ($registeredRunLevel -in @("LeastPrivilege", "HighestAvailable")) {
        $registeredRunLevel
    }
    elseif ($objectRunLevel -in @("Limited", "LeastPrivilege", "LUA", "0")) {
        "LeastPrivilege"
    }
    elseif ([string]::IsNullOrWhiteSpace($registeredRunLevel) -and [string]::IsNullOrWhiteSpace([string]$objectRunLevel)) {
        "LeastPrivilege (Task Scheduler default)"
    }
    else {
        [string]$objectRunLevel
    }
    $settingsStartWhenAvailable = [string]$registeredTask.Settings.StartWhenAvailable
    $settingsRunOnlyIfNetwork = [string]$registeredTask.Settings.RunOnlyIfNetworkAvailable
    $settingsWakeToRun = [string]$registeredTask.Settings.WakeToRun
    $settingsDisallowBattery = [string]$registeredTask.Settings.DisallowStartIfOnBatteries
    $settingsStopOnBattery = [string]$registeredTask.Settings.StopIfGoingOnBatteries
    $settingsLimit = [string]$registeredTask.Settings.ExecutionTimeLimit
    $executionLimitValid = $settingsLimit -in @("PT5M", "00:05:00", "0.00:05:00")
    $settingsValid = ([string]$registeredTask.Settings.MultipleInstances -eq "IgnoreNew") `
        -and $settingsStartWhenAvailable -notin @("true", "True", "1") `
        -and $settingsRunOnlyIfNetwork -in @("true", "True", "1") `
        -and $settingsWakeToRun -notin @("true", "True", "1") `
        -and $settingsDisallowBattery -in @("true", "True", "1") `
        -and $settingsStopOnBattery -in @("true", "True", "1") `
        -and $executionLimitValid
    if ($registeredStart -notmatch "(?:Z|[+-]\d{2}:\d{2})$") {
        throw "Registered task boundary has no explicit UTC offset: '$registeredStart'."
    }
    $registeredInstant = [DateTimeOffset]::Parse($registeredStart, [Globalization.CultureInfo]::InvariantCulture)
    $expectedInstant = [DateTimeOffset]::Parse($startBoundary, [Globalization.CultureInfo]::InvariantCulture)
    if ($registeredInstant.UtcDateTime -ne $expectedInstant.UtcDateTime) {
        throw "Registered task boundary '$registeredStart' is not the expected Taiwan instant '$startBoundary'."
    }
    if ($registeredLogon -ne "InteractiveToken" -or $registeredSid -ne $currentSid -or $effectiveRunLevel -notlike "LeastPrivilege*") {
        throw "Registered task principal was '$registeredUser'/'$registeredLogon'/'$effectiveRunLevel'; expected the current least-privilege interactive user."
    }
    $expectedArguments = "`"$hiddenLauncher`" --task baldr-ml-arena-odl-forward-capture"
    if ((Compare-Object $expectedDays $registeredDays).Count -ne 0 -or -not $settingsValid `
        -or $commandNode.InnerText -ne $pythonwExe `
        -or $registeredArguments.Trim() -ne $expectedArguments.Trim() `
        -or $registeredWorkingDirectory -ne $projectRoot) {
        $dayMismatch = ((Compare-Object $expectedDays $registeredDays).Count -ne 0)
        $commandMatches = $commandNode.InnerText -eq $pythonwExe
        $argumentsMatch = $registeredArguments.Trim() -eq $expectedArguments.Trim()
        $workingDirectoryMatches = $registeredWorkingDirectory -eq $projectRoot
        throw "Read-back mismatch: dayMismatch='$dayMismatch'; settingsValid='$settingsValid' ('$($registeredTask.Settings.MultipleInstances)/$settingsStartWhenAvailable/$settingsRunOnlyIfNetwork/$settingsWakeToRun/$settingsLimit'); commandMatches='$commandMatches'; argumentsMatch='$argumentsMatch'; workdirMatches='$workingDirectoryMatches'; arguments='$registeredArguments'; expected='$expectedArguments'."
    }

    $taskInfo = Get-ScheduledTaskInfo -TaskName $taskName
    $nextRunTaipei = [TimeZoneInfo]::ConvertTime($taskInfo.NextRunTime, $taipeiTimeZone)
    if ($nextRunTaipei.Ticks -ne $startTaipei.Ticks) {
        throw "Registered task next-run mismatch: raw='$($taskInfo.NextRunTime.ToString('o'))' kind='$($taskInfo.NextRunTime.Kind)'; converted='$($nextRunTaipei.ToString('o'))'; expected='$($startTaipei.ToString('o'))'."
    }

    [pscustomobject]@{
        TaskName = $taskName
        State = $registeredTask.State
        StartBoundaryTaipei = $startBoundary
        StoredStartBoundary = $registeredStart
        NextRunTaipei = $nextRunTaipei.ToString("yyyy-MM-dd HH:mm:ss") + " +08:00"
        LogonType = $registeredLogon
        PrincipalSid = $registeredUser
        RunLevel = $effectiveRunLevel
        Days = ($registeredDays -join ",")
        CatchUp = [bool]$registeredTask.Settings.StartWhenAvailable
        MultipleInstances = $registeredTask.Settings.MultipleInstances
        RunOnlyIfNetworkAvailable = [bool]$registeredTask.Settings.RunOnlyIfNetworkAvailable
        DisallowStartIfOnBatteries = [bool]$registeredTask.Settings.DisallowStartIfOnBatteries
        StopIfGoingOnBatteries = [bool]$registeredTask.Settings.StopIfGoingOnBatteries
        WakeToRun = [bool]$registeredTask.Settings.WakeToRun
        ExecutionTimeLimit = $registeredTask.Settings.ExecutionTimeLimit.ToString()
        NetworkPreflight = "passed"
    } | ConvertTo-Json -Depth 3
}
catch {
    if ($createdByThisScript) {
        Unregister-ScheduledTask -TaskName $taskName -Confirm:$false -ErrorAction SilentlyContinue
    }
    throw
}
