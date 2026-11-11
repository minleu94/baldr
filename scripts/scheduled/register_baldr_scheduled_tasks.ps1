param(
    [ValidateSet('DryRun', 'Register', 'WeeklyRegister', 'RegisterAll')][string]$Mode = 'DryRun',
    [string]$RepoRoot = (Resolve-Path (Join-Path $PSScriptRoot "..\..")).Path,
    [string]$UpdateAt = "04:20",
    [string]$OfficialEventsAt = "04:50",
    [string]$FreshnessAt = "05:00",
    [string]$MLRawPitRefreshAt = "05:05",
    [string]$MLDirectChainMaintainerAt = "10:00",
    [string]$RecommendationAt = "05:10",
    [string]$EvidenceAt = "05:15",
    [string]$MLPromotionEvidenceAt = "05:17",
    [string]$MLPromotionAuthorityAt = "05:18",
    [string]$MLAllocationAt = "05:20",
    [string]$DecisionEvidenceAt = "05:25",
    [string]$ForwardOutcomeAt = "05:40",
    [string]$RecommendationCalibrationLearningAt = "05:45",
    # By default the dedicated updater installs a timezone-aware Taipei
    # 08:25 trigger. This legacy-named parameter remains an explicit custom
    # Windows-user-local HH:mm override for callers that request one.
    [string]$PaperPortfolioAt,
    [string]$PaperPortfolioExecutionTimeLimitOverride,
    # Paper EOD runs after the 04:20 update and 05:00 freshness receipt. The
    # adapter itself keeps the Taipei date/cutoff guard and bounded retry.
    [string]$PaperExecutionAt = "06:00",
    [string]$PitPreopenAt = "16:00",
    [string]$FormalPitSidecarAt = "18:00",
    # 21:25 Pacific maps to 12:25 Taipei in PDT and 13:25 in PST; both are
    # inside the 09:00-13:30 Taiwan Rule capture window.
    [string]$FormalInputAt = "21:25",
    [ValidateSet('Sunday', 'Monday', 'Tuesday', 'Wednesday', 'Thursday', 'Friday', 'Saturday')]
    [string]$WeeklyDay = "Sunday",
    [string]$WeeklyAt = "18:00"
)

$ErrorActionPreference = "Stop"

if (-not [string]::IsNullOrWhiteSpace($PaperPortfolioAt) -and
    $PaperPortfolioAt -notmatch '^([01][0-9]|2[0-3]):[0-5][0-9]$') {
    throw "PaperPortfolioAt is a custom Windows-user-local time and must use HH:mm."
}
if (-not [string]::IsNullOrWhiteSpace($PaperPortfolioExecutionTimeLimitOverride)) {
    try {
        if ([System.Xml.XmlConvert]::ToTimeSpan($PaperPortfolioExecutionTimeLimitOverride).TotalSeconds -le 0) {
            throw 'duration_must_be_positive'
        }
    }
    catch {
        throw "PaperPortfolioExecutionTimeLimitOverride must be a positive ISO-8601 duration."
    }
}

if ($Mode -ne 'DryRun') {
    $localTimeZone = [TimeZoneInfo]::Local.Id
    if ($localTimeZone -ne 'Pacific Standard Time') {
        throw "Registration blocked: Windows timezone must be Pacific Standard Time; detected '$localTimeZone'."
    }
}

function New-CmdAction([string]$ScriptPath) {
    $arguments = "/c `"$ScriptPath`""
    return New-ScheduledTaskAction -Execute "cmd.exe" -Argument $arguments
}

$hiddenTaskNames = @(
    "baldr-formal-pit-sidecar-postcutoff-daily",
    "baldr-formal-input-producer-daily",
    "baldr-v2-2-weekly-collection"
)
$hiddenLauncherPythonw = Join-Path $RepoRoot ".venv\Scripts\pythonw.exe"
$hiddenLauncherScript = Join-Path $RepoRoot "scripts\scheduled\run_scheduled_cmd_hidden.py"

function Get-HiddenActionText([string]$Name) {
    return "`"$hiddenLauncherScript`" --task $Name"
}

function New-HiddenScheduledAction([string]$Name) {
    $arguments = '"' + $hiddenLauncherScript + '" --task ' + $Name
    return New-ScheduledTaskAction -Execute $hiddenLauncherPythonw -Argument $arguments -WorkingDirectory $RepoRoot
}

function New-DailyTaskSpec(
    [string]$Name,
    [string]$Description,
    [string]$ScriptPath,
    [string]$At
) {
    $action = "cmd.exe /c `"$ScriptPath`""
    if ($Name -in $hiddenTaskNames) {
        $action = "$hiddenLauncherPythonw $(Get-HiddenActionText $Name)"
    }
    return [ordered]@{
        Name = $Name
        Description = $Description
        ScriptPath = $ScriptPath
        ScheduleType = "Daily"
        Schedule = "DAILY $At"
        At = $At
        DaysOfWeek = $null
        Action = $action
        Enabled = $true
    }
}

function New-WeeklyTaskSpec(
    [string]$Name,
    [string]$Description,
    [string]$ScriptPath,
    [string]$Day,
    [string]$At
) {
    $action = "cmd.exe /c `"$ScriptPath`""
    if ($Name -in $hiddenTaskNames) {
        $action = "$hiddenLauncherPythonw $(Get-HiddenActionText $Name)"
    }
    return [ordered]@{
        Name = $Name
        Description = $Description
        ScriptPath = $ScriptPath
        ScheduleType = "Weekly"
        Schedule = "WEEKLY $($Day.ToUpperInvariant()) $At"
        At = $At
        DaysOfWeek = $Day
        Action = $action
        Enabled = $true
    }
}

$updateScript = Join-Path $RepoRoot "scripts\scheduled\run_daily_data_update_quick.cmd"
$officialEventsScript = Join-Path $RepoRoot "scripts\scheduled\run_official_market_event_backfill.cmd"
$freshnessScript = Join-Path $RepoRoot "scripts\scheduled\run_daily_data_freshness_check.cmd"
$mlRawPitRefreshScript = Join-Path $RepoRoot "scripts\scheduled\run_ml_raw_pit_refresh.cmd"
$mlDirectChainMaintainerScript = Join-Path $RepoRoot "scripts\scheduled\run_ml_direct_chain_maintenance.cmd"
$recommendationScript = Join-Path $RepoRoot "scripts\scheduled\run_recommendation_snapshot.cmd"
$evidenceScript = Join-Path $RepoRoot "scripts\scheduled\run_evidence_pipeline_dry_run.cmd"
$mlPromotionEvidenceScript = Join-Path $RepoRoot "scripts\scheduled\run_ml_promotion_evidence.cmd"
$mlAllocationScript = Join-Path $RepoRoot "scripts\scheduled\run_ml_allocation_copilot.cmd"
$mlPromotionAuthorityScript = Join-Path $RepoRoot "scripts\scheduled\run_ml_promotion_authority.cmd"
$decisionEvidenceScript = Join-Path $RepoRoot "scripts\scheduled\run_decision_evidence_capture.cmd"
$forwardOutcomeScript = Join-Path $RepoRoot "scripts\scheduled\run_forward_outcomes_daily.cmd"
$recommendationCalibrationLearningScript = Join-Path $RepoRoot "scripts\scheduled\run_recommendation_calibration_learning.cmd"
$paperPortfolioScript = Join-Path $RepoRoot "scripts\scheduled\run_paper_portfolio_daily.cmd"
$paperPortfolioRegistrationScript = Join-Path $RepoRoot "scripts\scheduled\register_paper_portfolio_task.cmd"
$paperExecutionScript = Join-Path $RepoRoot "scripts\scheduled\run_paper_execution_daily_isolated.cmd"
$pitPreopenScript = Join-Path $RepoRoot "scripts\scheduled\run_pit_sector_membership_preopen_capture.cmd"
$formalPitSidecarScript = Join-Path $RepoRoot "scripts\scheduled\run_formal_pit_sidecar_postcutoff.cmd"
$formalInputScript = Join-Path $RepoRoot "scripts\scheduled\run_formal_input_producer_daily.cmd"
$pitRegistrationScript = Join-Path $RepoRoot "scripts\scheduled\register_pit_sector_handoff_tasks.cmd"
$weeklyScript = Join-Path $RepoRoot "scripts\scheduled\run_v2_2_weekly_collection.cmd"
# baldr-ml-allocation-forward-daily is intentionally not part of $dailyTasks.
# It is managed by the dedicated pinned UTF-16 XML plan and action
# scripts\scheduled\run_ml_allocation_forward_daily.cmd; generic aggregate
# registration must not replace its principal, battery policy, or release pin.
$forwardTaskName = "baldr-ml-allocation-forward-daily"
$forwardTaskScript = Join-Path $RepoRoot "scripts\scheduled\run_ml_allocation_forward_daily.cmd"

$paperPortfolioDisplayTime = if ([string]::IsNullOrWhiteSpace($PaperPortfolioAt)) { "08:25" } else { $PaperPortfolioAt }
$paperPortfolioDisplaySchedule = if ([string]::IsNullOrWhiteSpace($PaperPortfolioAt)) {
    "DAILY Asia/Taipei 08:25 (+08:00)"
} else {
    "DAILY custom user-local $PaperPortfolioAt"
}
$dailyTasks = @(
    (New-DailyTaskSpec "baldr-data-update-quick-daily" "Non-UI baldr quick market data update." $updateScript $UpdateAt),
    (New-DailyTaskSpec "baldr-official-market-events-daily" "Append-only official market event publication." $officialEventsScript $OfficialEventsAt),
    (New-DailyTaskSpec "baldr-data-freshness-check-daily" "Read-only baldr data freshness check." $freshnessScript $FreshnessAt),
    (New-DailyTaskSpec "baldr-ml-raw-pit-refresh-daily" "Automatic immutable full-market raw PIT publication after data freshness proof." $mlRawPitRefreshScript $MLRawPitRefreshAt),
    (New-DailyTaskSpec "baldr-ml-direct-chain-maintainer" "Automatic fail-closed Direct v4 to OOC v5 process-custody maintainer." $mlDirectChainMaintainerScript $MLDirectChainMaintainerAt),
    (New-DailyTaskSpec "baldr-recommendation-snapshot-daily" "Research-only baldr recommendation snapshot." $recommendationScript $RecommendationAt),
    (New-DailyTaskSpec "baldr-evidence-pipeline-dry-run-daily" "Dry-run baldr evidence pipeline report." $evidenceScript $EvidenceAt),
    (New-DailyTaskSpec "baldr-ml-promotion-evidence-daily" "Unsigned formal OOC/replay/shadow promotion evidence builder." $mlPromotionEvidenceScript $MLPromotionEvidenceAt),
    (New-DailyTaskSpec "baldr-ml-promotion-authority-daily" "Independent DPAPI-protected machine promotion authority for the next decision session." $mlPromotionAuthorityScript $MLPromotionAuthorityAt),
    (New-DailyTaskSpec "baldr-ml-allocation-copilot-daily" "Fail-closed baldr ML allocation co-pilot promotion evaluation." $mlAllocationScript $MLAllocationAt),
    (New-DailyTaskSpec "baldr-decision-evidence-capture-daily" "Idempotent Decision Desk snapshot and evidence event capture." $decisionEvidenceScript $DecisionEvidenceAt),
    (New-DailyTaskSpec "baldr-forward-outcomes-daily" "Bounded close-to-close forward research outcome writer." $forwardOutcomeScript $ForwardOutcomeAt),
    (New-DailyTaskSpec "baldr-recommendation-calibration-learning-daily" "Bounded daily recommendation calibration shadow loop after forward outcome source." $recommendationCalibrationLearningScript $RecommendationCalibrationLearningAt),
    (New-DailyTaskSpec "baldr-paper-execution-eod-replay-daily" "Delayed EOD Paper execution after same-day update/freshness proof; bounded same-source retry." $paperExecutionScript $PaperExecutionAt),
    (New-DailyTaskSpec "baldr-paper-portfolio-daily" "Taipei 08:25 wake-up; Taipei 08:30 guarded repository-only Paper valuation." $paperPortfolioScript $paperPortfolioDisplayTime),
    (New-DailyTaskSpec "baldr-pit-sector-membership-preopen-capture-daily" "Candidate-only official PIT sector membership capture before Taipei open." $pitPreopenScript $PitPreopenAt),
    (New-DailyTaskSpec "baldr-formal-pit-sidecar-postcutoff-daily" "Candidate-only PIT sidecar capture after Taipei cutoff." $formalPitSidecarScript $FormalPitSidecarAt),
    (New-DailyTaskSpec "baldr-formal-input-producer-daily" "Bounded machine Rule, causal Paper ledger, and current PIT input handoff with durable receipts." $formalInputScript $FormalInputAt)
)
$paperTaskSpec = $dailyTasks | Where-Object { $_.Name -eq "baldr-paper-portfolio-daily" } | Select-Object -First 1
$paperTaskSpec.Schedule = $paperPortfolioDisplaySchedule
$weeklyTasks = @(
    (New-WeeklyTaskSpec "baldr-v2-2-weekly-collection" "Append-only weekly evidence collection with automatic maturity revalidation." $weeklyScript $WeeklyDay $WeeklyAt)
)
$allTasks = @($dailyTasks) + @($weeklyTasks)

$selectedTasks = @(
    switch ($Mode) {
        "DryRun" { $allTasks }
        "Register" { $dailyTasks }
        "WeeklyRegister" { $weeklyTasks }
        "RegisterAll" { $allTasks }
    }
)

foreach ($task in $selectedTasks) {
    Write-Host "Task: $($task.Name)"
    Write-Host "  Schedule: $($task.Schedule)"
    Write-Host "  Action: $($task.Action)"
    Write-Host "  Description: $($task.Description)"
    Write-Host "  Enabled: $($task.Enabled)"
}
if (-not [string]::IsNullOrWhiteSpace($PaperPortfolioExecutionTimeLimitOverride)) {
    Write-Host "Paper Portfolio explicit ExecutionTimeLimit override: $PaperPortfolioExecutionTimeLimitOverride"
}

$missingScripts = @(
    $selectedTasks |
        Where-Object { -not (Test-Path -LiteralPath $_.ScriptPath -PathType Leaf) }
)
if ($missingScripts.Count -gt 0) {
    foreach ($task in $missingScripts) {
        Write-Host "Wrapper missing: $($task.ScriptPath)"
    }
    throw "Wrapper preflight failed. No scheduled task was registered."
}
$hiddenSelectedTasks = @($selectedTasks | Where-Object { $_.Name -in $hiddenTaskNames })
if ($hiddenSelectedTasks.Count -gt 0 -and
    (-not (Test-Path -LiteralPath $hiddenLauncherPythonw -PathType Leaf) -or
     -not (Test-Path -LiteralPath $hiddenLauncherScript -PathType Leaf))) {
    throw "Hidden launcher preflight failed. No scheduled task was registered."
}

Write-Host "Forward task: $forwardTaskName"
Write-Host "  Action: cmd.exe /c `"$forwardTaskScript`""
Write-Host "  Registration: dedicated pinned XML plan; aggregate path leaves it unchanged."

if ($Mode -eq "DryRun") {
    Write-Host "DryRun only. No scheduled task was registered. Use RegisterAll for the aggregate set; the forward task still requires its dedicated XML plan."
    return
}

$settings = New-ScheduledTaskSettingsSet -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -MultipleInstances IgnoreNew
$pitTasksRegistered = $false

foreach ($task in $selectedTasks) {
    if ($task.Name -in @(
        "baldr-pit-sector-membership-preopen-capture-daily",
        "baldr-formal-pit-sidecar-postcutoff-daily"
    )) {
        if (-not $pitTasksRegistered) {
            # The dedicated path distinguishes an existing task from a query
            # error and changes only the trigger/action, preserving principal
            # and host power settings just like the Paper Portfolio path.
            & $pitRegistrationScript register
            if ($LASTEXITCODE -ne 0) {
                throw "PIT handoff dedicated registration failed with exit code $LASTEXITCODE."
            }
            $pitTasksRegistered = $true
        }
        continue
    }
    if ($task.Name -eq "baldr-paper-portfolio-daily") {
        # The dedicated COM updater applies the timezone-aware default and
        # preserves the current principal/settings. A custom local time is
        # passed only when the caller explicitly supplies the legacy param.
        $paperRegistrationArgs = @('register')
        if (-not [string]::IsNullOrWhiteSpace($PaperPortfolioAt)) {
            $paperRegistrationArgs += $PaperPortfolioAt
        } elseif (-not [string]::IsNullOrWhiteSpace($PaperPortfolioExecutionTimeLimitOverride)) {
            $paperRegistrationArgs += ''
        }
        if (-not [string]::IsNullOrWhiteSpace($PaperPortfolioExecutionTimeLimitOverride)) {
            $paperRegistrationArgs += $PaperPortfolioExecutionTimeLimitOverride
        }
        & $paperPortfolioRegistrationScript @paperRegistrationArgs
        if ($LASTEXITCODE -ne 0) {
            throw "Paper Portfolio dedicated registration failed with exit code $LASTEXITCODE."
        }
        continue
    }
    if ($task.Name -eq "baldr-paper-execution-eod-replay-daily") {
        # Existing Paper EOD task is updated through its dedicated safe path;
        # it preserves identity/settings and also owns the dependency gate.
        & (Join-Path $RepoRoot "scripts\scheduled\register_paper_execution_task.cmd") register
        if ($LASTEXITCODE -ne 0) {
            throw "Paper EOD dedicated registration failed with exit code $LASTEXITCODE."
        }
        continue
    }
    $action = if ($task.Name -in $hiddenTaskNames) {
        New-HiddenScheduledAction $task.Name
    } else {
        New-CmdAction $task.ScriptPath
    }
    if ($task.ScheduleType -eq "Daily") {
        $trigger = New-ScheduledTaskTrigger -Daily -At $task.At
    } else {
        $trigger = New-ScheduledTaskTrigger -Weekly -WeeksInterval 1 -DaysOfWeek $task.DaysOfWeek -At $task.At
    }
    Register-ScheduledTask -TaskName $task.Name -Action $action -Trigger $trigger -Settings $settings -Description $task.Description -Force | Out-Null
    if (-not $task.Enabled) {
        Disable-ScheduledTask -TaskName $task.Name | Out-Null
    }
}

Write-Host "Registered $($selectedTasks.Count) scheduled task(s) in mode $Mode."
