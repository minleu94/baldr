param(
    [string]$Config,
    [ValidateSet('Start', 'Apply', 'Rollback')][string]$Action
)

$ErrorActionPreference = 'Stop'
$script:Gate7Names = @(
    'BALDR_ML_FORMAL_PORTFOLIO_LEDGER_PATH',
    'BALDR_ML_FORMAL_RULE_CHAMPION_HISTORY_PATH',
    'BALDR_ML_PIT_SECTOR_MEMBERSHIP_PATH'
)
$script:Gate7Root = Split-Path -Parent $PSScriptRoot

function Get-Gate7EnvironmentValue([string]$Name, [string]$Scope) {
    return [Environment]::GetEnvironmentVariable($Name, $Scope)
}

function Set-Gate7EnvironmentValue([string]$Name, [string]$Scope, $Value) {
    [Environment]::SetEnvironmentVariable($Name, $Value, $Scope)
}

function Get-Gate7ConfigDigest([string]$Path) {
    $hash = [Security.Cryptography.SHA256]::Create()
    try {
        return [BitConverter]::ToString($hash.ComputeHash([IO.File]::ReadAllBytes($Path))).Replace('-', '')
    } finally { $hash.Dispose() }
}

function Invoke-Gate7Bounded([string[]]$Command, [int]$Timeout = 120) {
    $python = Join-Path $script:Gate7Root '.venv/Scripts/python.exe'
    if (-not (Test-Path -LiteralPath $python -PathType Leaf)) { throw '找不到受控 Python。' }
    $out = 'output/tasks/gate7-closure-20261218/route-b/qa-switch-' + [guid]::NewGuid().ToString('N')
    & $python scripts/run_bounded_qa.py --output-dir $out --timeout $Timeout '--' @Command
    if ($LASTEXITCODE -ne 0) { throw '受控輸入檢查未通過。' }
}

function Test-Gate7StrictInputs([string]$ConfigPath) {
    $cmd = @('-m','scripts.gate7_route_b','--check-inputs',$ConfigPath)
    if ($env:GATE7_ROUTE_B_SPEC) { $cmd += @('--spec', $env:GATE7_ROUTE_B_SPEC) }
    Invoke-Gate7Bounded -Command $cmd
}

function Invoke-Gate7EnvironmentSwitch([string]$ConfigPath, [string]$Operation) {
    if ($Operation -notin @('Apply', 'Rollback')) { throw '無效操作。' }
    $resolved = (Resolve-Path -LiteralPath $ConfigPath).Path
    $configHash = Get-Gate7ConfigDigest $resolved
    $settings = Get-Content -LiteralPath $resolved -Raw -Encoding UTF8 | ConvertFrom-Json
    $backupPath = $resolved + '.environment-backup.json'
    $names = @($settings.paths.PSObject.Properties.Name)
    if ($names.Count -ne 3 -or @(Compare-Object ($script:Gate7Names | Sort-Object) ($names | Sort-Object)).Count -ne 0) {
        throw '設定必須恰好包含三項指定環境變數。'
    }
    if (-not $settings.clock_id -or -not $settings.clock_manifest_hash) { throw '缺少時鐘身分。' }
    foreach ($name in $script:Gate7Names) {
        $path = [string]$settings.paths.$name
        if (-not [IO.Path]::IsPathRooted($path) -or -not (Test-Path -LiteralPath $path -PathType Leaf)) {
            if ($Operation -eq 'Apply') { throw "來源檔案不存在或路徑不是絕對路徑：$name" }
        }
    }
    if ($Operation -eq 'Apply') {
        $activation = [datetime]::ParseExact([string]$settings.activation_trading_day, 'yyyy-MM-dd', [Globalization.CultureInfo]::InvariantCulture).Date
        $taipei = [TimeZoneInfo]::ConvertTimeFromUtc([datetime]::UtcNow, [TimeZoneInfo]::FindSystemTimeZoneById('Taipei Standard Time')).Date
        if ($taipei -lt $activation) { throw '尚未到啟用交易日。' }
        # 嚴格檢查負責三份來源的時鐘、雜湊與交易日契約。
        $previousLocation = Get-Location
        try {
            Set-Location -LiteralPath $script:Gate7Root
            Test-Gate7StrictInputs $resolved
        } finally { Set-Location -LiteralPath $previousLocation.Path }
        if ((Get-Gate7ConfigDigest $resolved) -ne $configHash) { throw '檢查期間設定已變更。' }
        $entries = @{}
        foreach ($name in $script:Gate7Names) {
            $entries[$name] = @{
                User = Get-Gate7EnvironmentValue $name 'User'
                Process = Get-Gate7EnvironmentValue $name 'Process'
                Target = [string]$settings.paths.$name
            }
        }
        $backup = @{ schema = 'gate7-environment-backup.v1'; config_hash = $configHash; entries = $entries }
        $bytes = [Text.Encoding]::UTF8.GetBytes(($backup | ConvertTo-Json -Depth 8))
        # CreateNew 防止覆蓋既有復原資料。
        $stream = [IO.File]::Open($backupPath, [IO.FileMode]::CreateNew, [IO.FileAccess]::Write, [IO.FileShare]::None)
        try { $stream.Write($bytes, 0, $bytes.Length); $stream.Flush() } finally { $stream.Dispose() }
        $written = @()
        try {
            foreach ($name in $script:Gate7Names) {
                foreach ($scope in @('User', 'Process')) {
                    if ((Get-Gate7EnvironmentValue $name $scope) -cne $entries[$name][$scope]) { throw "環境已變更：$name / $scope" }
                    Set-Gate7EnvironmentValue $name $scope $entries[$name].Target
                    $written += @{ Name = $name; Scope = $scope }
                }
            }
        } catch {
            foreach ($entry in $written) {
                if ((Get-Gate7EnvironmentValue $entry.Name $entry.Scope) -ceq $entries[$entry.Name].Target) {
                    Set-Gate7EnvironmentValue $entry.Name $entry.Scope $entries[$entry.Name][$entry.Scope]
                }
            }
            throw
        }
    } else {
        $backup = Get-Content -LiteralPath $backupPath -Raw -Encoding UTF8 | ConvertFrom-Json
        if ($backup.schema -ne 'gate7-environment-backup.v1' -or $backup.config_hash -ne $configHash) { throw '備份與設定不符。' }
        # 任何一項已被其他程序修改時，停止整批回滾。
        foreach ($name in $script:Gate7Names) {
            $entry = $backup.entries.$name
            if (-not $entry -or $entry.Target -cne [string]$settings.paths.$name) { throw '備份內容不符。' }
            foreach ($scope in @('User', 'Process')) {
                if ((Get-Gate7EnvironmentValue $name $scope) -cne $entry.Target) { throw "偵測到環境變更，停止回滾：$name / $scope" }
            }
        }
        foreach ($name in $script:Gate7Names) {
            foreach ($scope in @('User', 'Process')) {
                if ((Get-Gate7EnvironmentValue $name $scope) -cne $backup.entries.$name.Target) { throw "回滾期間環境已變更：$name / $scope" }
                Set-Gate7EnvironmentValue $name $scope $backup.entries.$name.$scope
            }
        }
    }
}

if ($MyInvocation.InvocationName -ne '.') {
    if (-not $Config -or -not $Action) { throw '需要 -Config 與 -Action。' }
    $resolvedConfig = (Resolve-Path -LiteralPath $Config).Path
    Push-Location -LiteralPath $script:Gate7Root
    try {
        if ($Action -eq 'Start') {
            $produceCmd = @('-m','scripts.gate7_route_b','--produce',$resolvedConfig)
            if ($env:GATE7_ROUTE_B_SPEC) { $produceCmd += @('--spec', $env:GATE7_ROUTE_B_SPEC) }
            Invoke-Gate7Bounded -Command $produceCmd -Timeout 3600
            $Action = 'Apply'
        }
        Invoke-Gate7EnvironmentSwitch $resolvedConfig $Action
        if ($Action -eq 'Apply') {
            try {
                Invoke-Gate7Bounded -Command @('scripts/inspect_prospective_activation_environment.py','--planned-config',$resolvedConfig,'--require-switched')
            } catch {
                Invoke-Gate7EnvironmentSwitch $resolvedConfig 'Rollback'
                throw
            }
        }
    } finally { Pop-Location }
    Write-Output "Gate 7 $Action 完成。"
}
