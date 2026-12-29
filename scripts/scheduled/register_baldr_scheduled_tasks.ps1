param(
    [ValidateSet('DryRun', 'Register', 'WeeklyRegister', 'RegisterAll', 'ColabWeeklyPlan')]
    [string]$Mode = 'DryRun',
    [string]$RepoRoot = (Resolve-Path (Join-Path $PSScriptRoot "..\.." )).Path,
    [string]$CreatePrincipalSid = '',
    [switch]$PlanOnly
)

$ErrorActionPreference = 'Stop'
$RepoRoot = (Resolve-Path -LiteralPath $RepoRoot).Path
$Python = Join-Path $RepoRoot '.venv\Scripts\python.exe'
$Inspector = Join-Path $RepoRoot 'scripts\inspect_scheduled_task_registration.py'
$HiddenLauncher = Join-Path $RepoRoot 'scripts\scheduled\run_scheduled_cmd_hidden.py'
$Pythonw = Join-Path $RepoRoot '.venv\Scripts\pythonw.exe'

function Read-StaticPlan {
    if (-not (Test-Path -LiteralPath $Python -PathType Leaf) -or
        -not (Test-Path -LiteralPath $Inspector -PathType Leaf)) {
        throw 'Registrar plan preflight failed: repository Python or read-only inventory is missing.'
    }
    $planArgument = if ($Mode -eq 'ColabWeeklyPlan') { '--h6d-colab-proposal-json' } else { '--registration-plan-json' }
    $rendered = & $Python $Inspector $planArgument
    if ($LASTEXITCODE -ne 0) {
        throw 'Registrar plan export failed; no Scheduler changes were made.'
    }
    $plan = ($rendered -join [Environment]::NewLine) | ConvertFrom-Json
    if ($plan.schema_version -ne 'baldr-scheduled-task-registration-plan.v1' -or
        $plan.timezone -ne 'Asia/Taipei' -or $plan.fixed_offset -ne '+08:00' -or
        @($plan.tasks).Count -ne $(if ($Mode -eq 'ColabWeeklyPlan') { 1 } else { 29 })) {
        throw 'Registrar plan contract mismatch; no Scheduler changes were made.'
    }
    return $plan
}

function Get-SelectedPlan([object]$Plan, [string]$SelectedMode) {
    $tasks = @($Plan.tasks)
    if ($SelectedMode -eq 'WeeklyRegister') {
        return @($tasks | Where-Object { $_.schedule -like 'WEEKLY *' })
    }
    if ($SelectedMode -eq 'Register') {
        return @($tasks | Where-Object { $_.schedule -notlike 'WEEKLY *' })
    }
    return $tasks
}

function Get-StartBoundary([string]$Schedule) {
    if ($Schedule -match '^DAILY (?<time>\d{2}:\d{2})(?: (?<offset>[+-]\d{2}:\d{2}))?$') {
        $time = $Matches.time
        $offset = $Matches.offset
    } elseif ($Schedule -match '^WEEKLY (?<days>[A-Z,]+) (?<time>\d{2}:\d{2})(?: (?<offset>[+-]\d{2}:\d{2}))?$') {
        $time = $Matches.time
        $offset = $Matches.offset
    } else {
        throw "Unsupported schedule in static plan: $Schedule"
    }
    if ($offset) {
        if ($offset -ne '+08:00') {
            throw "Only the fixed Taipei +08:00 offset is supported: $Schedule"
        }
        $date = [DateTime]::UtcNow.AddHours(8).ToString('yyyy-MM-dd')
        return "${date}T${time}:00+08:00"
    }
    $date = (Get-Date).ToString('yyyy-MM-dd')
    return "${date}T${time}:00"
}

function Get-ActionPlan([object]$Task) {
    $wrapper = Join-Path $RepoRoot ([string]$Task.wrapper_path)
    if (-not (Test-Path -LiteralPath $wrapper -PathType Leaf)) {
        throw "Wrapper preflight failed for $($Task.name): expected repository wrapper is missing."
    }
    if ($Task.action_mode -eq 'hidden') {
        if (-not (Test-Path -LiteralPath $Pythonw -PathType Leaf) -or
            -not (Test-Path -LiteralPath $HiddenLauncher -PathType Leaf)) {
            throw "Hidden launcher preflight failed for $($Task.name)."
        }
        return [ordered]@{
            executable = $Pythonw
            arguments = ('"{0}" --task {1}' -f $HiddenLauncher, $Task.name)
            working_directory = $RepoRoot
        }
    }
    return [ordered]@{
        executable = 'cmd.exe'
        arguments = ('/c "{0}"' -f $wrapper)
        working_directory = $RepoRoot
    }
}

function Invoke-Readback([string[]]$TaskNames) {
    $arguments = @($Inspector, '--repo-root', $RepoRoot)
    foreach ($taskName in $TaskNames) {
        $arguments += @('--task-name', $taskName)
    }
    $rendered = & $Python @arguments
    $exitCode = $LASTEXITCODE
    if (-not $rendered) {
        throw "Read-only Scheduler readback returned no report (exit $exitCode)."
    }
    $report = ($rendered -join [Environment]::NewLine) | ConvertFrom-Json
    return $report
}

function Get-TaskOperation([object]$Task, [object]$Current) {
    $action = Get-ActionPlan $Task
    $startBoundary = Get-StartBoundary ([string]$Task.schedule)
    if ($PlanOnly) {
        $targetEnabled = if ($Task.enabled_policy -eq 'disabled') { $false } else { $null }
        $operation = if ($Mode -eq 'ColabWeeklyPlan') { 'proposed_only' } else { 'create_or_update' }
        $currentStatus = 'not_queried'
    } else {
        $currentStatus = [string]$Current.status
        if ($currentStatus -eq 'missing') {
            $operation = 'create'
            $targetEnabled = [bool]$Task.create_enabled
        } elseif ($currentStatus -eq 'available') {
            $operation = 'update'
            if ($Task.enabled_policy -eq 'disabled') {
                $targetEnabled = $false
            } elseif ($Current.enabled -is [bool]) {
                $targetEnabled = [bool]$Current.enabled
            } else {
                $targetEnabled = $null
            }
            $configurationMatches = (
                $Current.schedule_matches -eq $true -and
                $Current.action_matches_wrapper -eq $true -and
                $Current.working_directory_matches_repo_root -eq $true
            )
            if ($configurationMatches -and
                ($Task.enabled_policy -ne 'disabled' -or $Current.enabled -eq $false)) {
                $operation = 'unchanged'
            }
        } else {
            $operation = 'blocked_unknown'
            $targetEnabled = $null
        }
    }
    return [pscustomobject]@{
        name = [string]$Task.name
        schedule = [string]$Task.schedule
        wrapper_path = [string]$Task.wrapper_path
        action_mode = [string]$Task.action_mode
        action = $action
        enabled_policy = [string]$Task.enabled_policy
        operation = $operation
        current_status = $currentStatus
        current_enabled = if ($PlanOnly) { $null } else { $Current.enabled }
        target_enabled = $targetEnabled
        start_boundary = $startBoundary
    }
}

function Get-WeekdayMask([string]$Schedule) {
    if ($Schedule -notmatch '^WEEKLY (?<days>[A-Z,]+) ') {
        throw "Weekly task has invalid days: $Schedule"
    }
    $bits = @{ SUN = 1; MON = 2; TUE = 4; WED = 8; THU = 16; FRI = 32; SAT = 64 }
    $mask = 0
    foreach ($day in $Matches.days.Split(',')) {
        if (-not $bits.ContainsKey($day)) { throw "Unsupported weekday '$day' in $Schedule" }
        $mask = $mask -bor $bits[$day]
    }
    return $mask
}

function Remove-CollectionItems($Collection) {
    while ($Collection.Count -gt 0) { $Collection.Remove(1) }
}

function New-ManagedDefinition($Service, $ExistingTask, [object]$Operation) {
    if ($null -ne $ExistingTask) {
        $definition = $ExistingTask.Definition
        if ([int]$definition.Principal.LogonType -in @(1, 6)) {
            throw "Password-capable task '$($Operation.name)' cannot be safely updated without an owner supplied credential."
        }
    } else {
        $definition = $Service.NewTask(0)
        $definition.RegistrationInfo.Description = "Baldr scheduled wrapper: $($Operation.name)"
        $definition.Principal.UserId = $CreatePrincipalSid
        $definition.Principal.LogonType = 3
        $definition.Principal.RunLevel = 0
        $strictPreopenTasks = @(
            'baldr-paper-portfolio-daily',
            'baldr-ml-allocation-forward-daily',
            'baldr-pit-sector-membership-preopen-capture-daily',
            'baldr-paper-event-source-capture-retry-daily',
            'baldr-valuation-preopen-retry',
            'baldr-credit-candidate-preopen-retry'
        )
        $allowCatchUp = ($Operation.enabled_policy -ne 'disabled') -and ($Operation.name -notin $strictPreopenTasks)
        $sessionSourceRetry = $Operation.name -eq 'baldr-paper-event-source-capture-retry-daily'
        $allowBattery = $allowCatchUp -or $sessionSourceRetry
        $definition.Settings.AllowDemandStart = $true
        $definition.Settings.DisallowStartIfOnBatteries = (-not $allowBattery)
        $definition.Settings.StopIfGoingOnBatteries = (-not $allowBattery)
        $definition.Settings.StartWhenAvailable = $allowCatchUp
        $definition.Settings.MultipleInstances = 2
        $snapshotOnly = $Operation.name -eq 'baldr-decision-snapshot-only-daily'
        $definition.Settings.ExecutionTimeLimit = $(if ($sessionSourceRetry) { 'PT8M' } elseif ($snapshotOnly) { 'PT10M' } elseif ($Operation.name -in @('baldr-fundamental-recovery-daily','baldr-statement-direct-recovery-daily')) { 'PT1H' } else { 'PT2H' })
        $definition.Settings.RestartCount = $(if ($snapshotOnly) { 2 } else { 0 })
        $definition.Settings.RestartInterval = $(if ($snapshotOnly) { 'PT30M' } else { 'PT0S' })
    }

    Remove-CollectionItems $definition.Triggers
    Remove-CollectionItems $definition.Actions
    if ($Operation.schedule -like 'DAILY *') {
        $trigger = $definition.Triggers.Create(2)
        $trigger.DaysInterval = 1
    } else {
        $trigger = $definition.Triggers.Create(3)
        $trigger.DaysOfWeek = Get-WeekdayMask $Operation.schedule
        $trigger.WeeksInterval = 1
    }
    $trigger.StartBoundary = $Operation.start_boundary
    $trigger.Enabled = $true
    $trigger.RandomDelay = 'PT0S'

    $action = $definition.Actions.Create(0)
    $action.Id = 'BaldrCanonicalWrapper'
    $action.Path = $Operation.action.executable
    $action.Arguments = $Operation.action.arguments
    $action.WorkingDirectory = $Operation.action.working_directory
    return $definition
}

function Test-Readback([object]$Report, [object[]]$Operations) {
    if (-not $Report.configuration_ready) { return $false }
    $byName = @{}
    foreach ($item in $Report.tasks) { $byName[[string]$item.name] = $item }
    foreach ($operation in $Operations) {
        if (-not $byName.ContainsKey($operation.name)) { return $false }
        $actual = $byName[$operation.name]
        if ($actual.status -ne 'available' -or
            $actual.schedule_matches -ne $true -or
            $actual.action_matches_wrapper -ne $true -or
            $actual.working_directory_matches_repo_root -ne $true) { return $false }
        if ($null -ne $operation.target_enabled -and
            $actual.enabled -ne $operation.target_enabled) { return $false }
    }
    return $true
}

function Write-Json([object]$Value) {
    $Value | ConvertTo-Json -Depth 10
}

try {
    if ($Mode -eq 'ColabWeeklyPlan') { $PlanOnly = $true }
    if ($PlanOnly -and $Mode -ne 'DryRun') {
        if ($Mode -ne 'ColabWeeklyPlan') { throw '-PlanOnly is available only with -Mode DryRun.' }
    }
    $staticPlan = Read-StaticPlan
    $selected = @(Get-SelectedPlan $staticPlan $Mode)
    if ($selected.Count -eq 0) { throw "No tasks selected for mode '$Mode'." }
    $selectedNames = @($selected | ForEach-Object { [string]$_.name })

    $currentByName = @{}
    $readback = $null
    if (-not $PlanOnly) {
        $readback = Invoke-Readback $selectedNames
        foreach ($item in $readback.tasks) { $currentByName[[string]$item.name] = $item }
    }
    $operations = @(
        foreach ($task in $selected) {
            if ($PlanOnly) {
                Get-TaskOperation $task $null
            } elseif ($currentByName.ContainsKey([string]$task.name)) {
                Get-TaskOperation $task $currentByName[[string]$task.name]
            } else {
                Get-TaskOperation $task ([pscustomobject]@{ status = 'unknown' })
            }
        }
    )
    $unknown = @($operations | Where-Object { $_.operation -eq 'blocked_unknown' })
    $missing = @($operations | Where-Object { $_.operation -eq 'create' })
    $unqualifiedLocal = @($selected | Where-Object { $_.schedule -notmatch '\+08:00$' })
    $safeToApply = ($unknown.Count -eq 0 -and
        ($missing.Count -eq 0 -or $CreatePrincipalSid -match '^S-1-(?:\d+-){2,}\d+$'))
    if ($Mode -eq 'ColabWeeklyPlan') { $safeToApply = $false }
    if ($Mode -ne 'DryRun' -and $unqualifiedLocal.Count -gt 0 -and
        [TimeZoneInfo]::Local.Id -ne 'Pacific Standard Time') {
        $safeToApply = $false
    }

    if ($Mode -eq 'DryRun' -or $PlanOnly) {
        Write-Json ([ordered]@{
            status = 'dry_run'
            mode = $Mode
            writes_performed = $false
            readback_performed = (-not $PlanOnly)
            readback = $readback
            safe_to_apply = $safeToApply
            create_principal_required_for = @($missing | ForEach-Object { $_.name })
            tasks = $operations
        })
        return
    }

    if (-not $safeToApply) {
        throw 'Registration preflight blocked: unknown task readback, missing explicit create principal SID, or non-Pacific host for local-time tasks. No Scheduler changes were made.'
    }
    if ($unqualifiedLocal.Count -gt 0 -and [TimeZoneInfo]::Local.Id -ne 'Pacific Standard Time') {
        throw "Registration requires Pacific Standard Time for host-local tasks; detected '$([TimeZoneInfo]::Local.Id)'."
    }
    if ($CreatePrincipalSid -and $CreatePrincipalSid -notmatch '^S-1-(?:\d+-){2,}\d+$') {
        throw 'CreatePrincipalSid must be a numeric Windows SID.'
    }

    $service = New-Object -ComObject Schedule.Service
    $service.Connect()
    $folder = $service.GetFolder('\')
    $registeredTasks = @{}
    $collection = $folder.GetTasks(0)
    for ($index = 1; $index -le $collection.Count; $index++) {
        $currentTask = $collection.Item($index)
        $registeredTasks[[string]$currentTask.Name] = $currentTask
    }

    $definitions = @()
    foreach ($operation in $operations | Where-Object { $_.operation -in @('create', 'update') }) {
        $existing = if ($registeredTasks.ContainsKey($operation.name)) {
            $registeredTasks[$operation.name]
        } else { $null }
        $definition = New-ManagedDefinition $service $existing $operation
        $definitions += [pscustomobject]@{
            operation = $operation
            existing = $existing
            definition = $definition
        }
    }

    $registrationErrors = @()
    foreach ($entry in $definitions) {
        $operation = $entry.operation
        try {
            if ($null -eq $entry.existing) {
                $registered = $folder.RegisterTaskDefinition(
                    $operation.name, $entry.definition, 6,
                    $CreatePrincipalSid, $null, 3, $null
                )
            } else {
                $principal = $entry.definition.Principal
                $registered = $folder.RegisterTaskDefinition(
                    $operation.name, $entry.definition, 6,
                    $principal.UserId, $null, [int]$principal.LogonType, $null
                )
            }
            $registered.Enabled = [bool]$operation.target_enabled
        } catch {
            $registrationErrors += [pscustomobject]@{
                task = $operation.name
                error_type = $_.Exception.GetType().Name
            }
        }
    }

    $postReadback = Invoke-Readback $selectedNames
    $readbackPassed = (Test-Readback $postReadback $operations)
    $result = [ordered]@{
        status = if ($registrationErrors.Count -eq 0 -and $readbackPassed) { 'passed' } else { 'failed' }
        mode = $Mode
        writes_performed = ($definitions.Count -gt 0)
        registration_attempt_count = $definitions.Count
        registration_errors = $registrationErrors
        readback_performed = $true
        readback_passed = $readbackPassed
        readback = $postReadback
        tasks = $operations
    }
    Write-Json $result
    if ($registrationErrors.Count -gt 0 -or -not $readbackPassed) { exit 2 }
} catch {
    [Console]::Error.WriteLine("Baldr scheduled task registrar failed: {0}" -f $_.Exception.Message)
    exit 2
}
