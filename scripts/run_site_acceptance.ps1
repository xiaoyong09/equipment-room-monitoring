param(
    [string]$BaseUrl = 'http://127.0.0.1:8000',
    [string]$AuthUsername = '',
    [string]$AuthPassword = '',
    [string]$OutputDir = '',
    [string]$PythonExe = '',
    [string]$RoiReplayManifest = '',
    [string]$WinSWExePath = '',
    [switch]$RunRestoreSmoke,
    [switch]$RunVoiceTest,
    [switch]$RunFieldE2E,
    [switch]$SkipRoiReplay,
    [switch]$SkipPreflight,
    [int]$SubprocessTimeoutSeconds = 300,
    [int]$WebSocketTimeoutSeconds = 15,
    [int]$SmokePort = 8015,
    [int]$WinSWPort = 8016
)

$ErrorActionPreference = 'Stop'
[Console]::InputEncoding = [System.Text.Encoding]::UTF8
[Console]::OutputEncoding = [System.Text.Encoding]::UTF8
$OutputEncoding = [Console]::OutputEncoding
$env:PYTHONIOENCODING = 'utf-8'

function Resolve-PreferredPythonExe {
    param(
        [string]$ProjectRoot,
        [string]$RequestedPythonExe = ''
    )

    if (-not [string]::IsNullOrWhiteSpace($RequestedPythonExe)) {
        return $RequestedPythonExe
    }

    $candidates = @(
        (Join-Path $ProjectRoot '.venv\Scripts\python.exe'),
        (Join-Path $ProjectRoot 'python-runtime\python.exe')
    )

    foreach ($candidate in $candidates) {
        if (Test-Path -LiteralPath $candidate) {
            return $candidate
        }
    }

    return (Get-Command python).Source
}

function Add-ReportCheck {
    param(
        [pscustomobject]$Report,
        [string]$Id,
        [string]$Category,
        [string]$Status,
        [string]$Summary,
        [string]$Detail = ''
    )

    $item = [pscustomobject]@{
        id = $Id
        category = $Category
        status = $Status
        summary = $Summary
        detail = $Detail
    }

    $Report.checks = @($Report.checks) + $item
}

function Update-ReportSummary {
    param([pscustomobject]$Report)

    $statusList = @()
    $statusList += @($Report.checks | ForEach-Object { $_.status })
    $statusList += @($Report.manual_items | ForEach-Object { $_.status })

    $summary = @{
        pass = (@($statusList | Where-Object { $_ -eq 'pass' })).Count
        fail = (@($statusList | Where-Object { $_ -eq 'fail' })).Count
        warn = (@($statusList | Where-Object { $_ -eq 'warn' })).Count
        manual_pending = (@($statusList | Where-Object { $_ -eq 'manual_pending' })).Count
        skip = (@($statusList | Where-Object { $_ -eq 'skip' })).Count
    }

    $Report.summary = [pscustomobject]$summary
    if ($summary.fail -gt 0) {
        $Report.overall_status = 'fail'
    }
    elseif ($summary.warn -gt 0) {
        $Report.overall_status = 'warn'
    }
    elseif ($summary.manual_pending -gt 0) {
        $Report.overall_status = 'manual_pending'
    }
    else {
        $Report.overall_status = 'pass'
    }
}

function Save-Report {
    param(
        [pscustomobject]$Report,
        [string]$JsonPath,
        [string]$PythonExe,
        [string]$ProjectRoot
    )

    $Report | ConvertTo-Json -Depth 12 | Set-Content -Path $JsonPath -Encoding UTF8
    Push-Location $ProjectRoot
    try {
        & $PythonExe '.\scripts\site_acceptance.py' '--render-only' $JsonPath | Out-Null
    }
    finally {
        Pop-Location
    }
}

function Invoke-PowerShellScriptStep {
    param(
        [string]$ProjectRoot,
        [string]$ScriptPath,
        [string[]]$Arguments,
        [int]$TimeoutSeconds = 300
    )

    $stdoutLog = Join-Path $env:TEMP ("codex-step-" + [Guid]::NewGuid().ToString() + ".out.log")
    $stderrLog = Join-Path $env:TEMP ("codex-step-" + [Guid]::NewGuid().ToString() + ".err.log")
    $argList = @('-NoProfile', '-ExecutionPolicy', 'Bypass', '-File', $ScriptPath) + $Arguments

    try {
        $process = Start-Process `
            -FilePath powershell `
            -ArgumentList $argList `
            -WorkingDirectory $ProjectRoot `
            -PassThru `
            -RedirectStandardOutput $stdoutLog `
            -RedirectStandardError $stderrLog

        if (-not $process.WaitForExit($TimeoutSeconds * 1000)) {
            Stop-Process -Id $process.Id -Force
            $process.WaitForExit()
            return [pscustomobject]@{
                exit_code = 124
                output = "Timed out after $TimeoutSeconds seconds."
            }
        }

        $combined = @()
        if (Test-Path $stdoutLog) {
            $combined += Get-Content -Path $stdoutLog -Raw -Encoding UTF8
        }
        if (Test-Path $stderrLog) {
            $combined += Get-Content -Path $stderrLog -Raw -Encoding UTF8
        }

        return [pscustomobject]@{
            exit_code = $process.ExitCode
            output = (($combined -join [Environment]::NewLine).Trim())
        }
    }
    finally {
        foreach ($path in @($stdoutLog, $stderrLog)) {
            if (Test-Path $path) {
                Remove-Item -LiteralPath $path -Force -ErrorAction SilentlyContinue
            }
        }
    }
}

function Convert-ToWebSocketUrl {
    param([string]$Url)

    if ($Url.StartsWith('https://')) {
        return 'wss://' + $Url.Substring(8).TrimEnd('/') + '/ws'
    }
    return 'ws://' + $Url.Substring($Url.IndexOf('://') + 3).TrimEnd('/') + '/ws'
}

function Get-CookieHeader {
    param(
        [string]$BaseUrl,
        [string]$Username,
        [string]$Password
    )

    if ([string]::IsNullOrWhiteSpace($Username) -or [string]::IsNullOrWhiteSpace($Password)) {
        return ''
    }

    $session = New-Object Microsoft.PowerShell.Commands.WebRequestSession
    $loginBody = @{
        username = $Username
        password = $Password
    } | ConvertTo-Json

    Invoke-WebRequest `
        -Uri ($BaseUrl.TrimEnd('/') + '/api/auth/login') `
        -Method Post `
        -ContentType 'application/json' `
        -Body $loginBody `
        -WebSession $session `
        -TimeoutSec 10 | Out-Null

    $uri = [Uri]$BaseUrl
    $cookies = $session.Cookies.GetCookies($uri)
    if (-not $cookies -or $cookies.Count -eq 0) {
        return ''
    }

    return (($cookies | ForEach-Object { '{0}={1}' -f $_.Name, $_.Value }) -join '; ')
}

function Test-WebSocketPing {
    param(
        [string]$WebSocketUrl,
        [string]$CookieHeader = '',
        [int]$TimeoutSeconds = 15
    )

    $client = [System.Net.WebSockets.ClientWebSocket]::new()
    $cts = [System.Threading.CancellationTokenSource]::new([TimeSpan]::FromSeconds($TimeoutSeconds))

    if (-not [string]::IsNullOrWhiteSpace($CookieHeader)) {
        $client.Options.SetRequestHeader('Cookie', $CookieHeader)
    }

    try {
        $client.ConnectAsync([Uri]$WebSocketUrl, $cts.Token).GetAwaiter().GetResult()
        $payload = [System.Text.Encoding]::UTF8.GetBytes('ping')
        $segment = [System.ArraySegment[byte]]::new($payload)
        $client.SendAsync($segment, [System.Net.WebSockets.WebSocketMessageType]::Text, $true, $cts.Token).GetAwaiter().GetResult()

        $buffer = New-Object byte[] 4096
        $receive = $client.ReceiveAsync([System.ArraySegment[byte]]::new($buffer), $cts.Token).GetAwaiter().GetResult()
        $message = [System.Text.Encoding]::UTF8.GetString($buffer, 0, $receive.Count)
        $success = $message -match '"type"\s*:\s*"pong"'

        return [pscustomobject]@{
            status = $(if ($success) { 'pass' } else { 'fail' })
            summary = $(if ($success) { 'WebSocket ping/pong check passed.' } else { 'WebSocket payload did not match expected pong message.' })
            detail = $message
        }
    }
    catch {
        return [pscustomobject]@{
            status = 'fail'
            summary = 'WebSocket validation failed.'
            detail = $_.Exception.Message
        }
    }
    finally {
        try {
            if ($client.State -eq [System.Net.WebSockets.WebSocketState]::Open) {
                $client.CloseAsync([System.Net.WebSockets.WebSocketCloseStatus]::NormalClosure, 'done', [System.Threading.CancellationToken]::None).GetAwaiter().GetResult()
            }
        }
        catch {
        }
        $client.Dispose()
        $cts.Dispose()
    }
}

$projectRoot = (Resolve-Path (Join-Path $PSScriptRoot '..')).Path
Set-Location $projectRoot

if ([string]::IsNullOrWhiteSpace($PythonExe)) {
    $PythonExe = Resolve-PreferredPythonExe -ProjectRoot $projectRoot
}

if ([string]::IsNullOrWhiteSpace($OutputDir)) {
    $OutputDir = Join-Path $projectRoot ('deploy\output\site-acceptance-' + (Get-Date -Format 'yyyyMMdd-HHmmss'))
}
New-Item -ItemType Directory -Path $OutputDir -Force | Out-Null

if ([string]::IsNullOrWhiteSpace($RoiReplayManifest)) {
    $RoiReplayManifest = Join-Path $projectRoot 'samples\field-roi\manifest.json'
}
$roiReplayOutputDir = Join-Path $projectRoot 'logs\roi-sample-replay'

$configPath = if ($env:MONITOR_CONFIG_PATH) { $env:MONITOR_CONFIG_PATH } else { Join-Path $projectRoot 'config\system.json' }
$config = $null
if (Test-Path $configPath) {
    $config = Get-Content -Path $configPath -Raw -Encoding UTF8 | ConvertFrom-Json
}
if ([string]::IsNullOrWhiteSpace($AuthUsername) -and $config -and $config.auth_username) {
    $AuthUsername = [string]$config.auth_username
}

$roiReplayRefresh = [pscustomobject]@{
    status = 'skip'
    summary = 'ROI replay refresh was skipped.'
    detail = ''
}
if ($SkipRoiReplay) {
    $roiReplayRefresh = [pscustomobject]@{
        status = 'skip'
        summary = 'ROI replay refresh skipped by request.'
        detail = ''
    }
}
elseif (-not (Test-Path $RoiReplayManifest)) {
    $roiReplayRefresh = [pscustomobject]@{
        status = 'skip'
        summary = 'ROI replay manifest not found; skipped ROI replay refresh.'
        detail = $RoiReplayManifest
    }
}
else {
    $roiReplayArgs = @('.\scripts\replay_roi_samples.py', '--manifest', $RoiReplayManifest, '--output-dir', $roiReplayOutputDir)
    $roiReplayRaw = & $PythonExe @roiReplayArgs 2>&1
    $roiReplayExit = $LASTEXITCODE
    $roiReplayText = ($roiReplayRaw | Out-String).Trim()
    $roiReplayRefresh = [pscustomobject]@{
        status = $(if ($roiReplayExit -eq 0) { 'pass' } else { 'warn' })
        summary = $(if ($roiReplayExit -eq 0) { 'ROI replay evidence refreshed.' } else { 'ROI replay refresh did not fully succeed.' })
        detail = $roiReplayText
    }
}

$preflightJsonPath = Join-Path $OutputDir 'preflight.json'
$preflight = $null
if (-not $SkipPreflight) {
    $preflightRaw = & $PythonExe '.\scripts\preflight_check.py' 2>&1
    $preflightText = ($preflightRaw | Out-String).Trim()
    if ($preflightText) {
        Set-Content -Path $preflightJsonPath -Value $preflightText -Encoding UTF8
        try {
            $preflight = $preflightText | ConvertFrom-Json
        }
        catch {
        }
    }
}

$runnerArgs = @('.\scripts\site_acceptance.py', '--base-url', $BaseUrl, '--output-dir', $OutputDir)
if (-not [string]::IsNullOrWhiteSpace($AuthUsername)) {
    $runnerArgs += @('--username', $AuthUsername)
}
if (-not [string]::IsNullOrWhiteSpace($AuthPassword)) {
    $runnerArgs += @('--password', $AuthPassword)
}
if ($RunVoiceTest) {
    $runnerArgs += '--run-voice-test'
}
if ($RunFieldE2E) {
    $runnerArgs += '--run-field-e2e'
}

$runnerRaw = & $PythonExe @runnerArgs 2>&1
$runnerText = ($runnerRaw | Out-String).Trim()
if (-not $runnerText) {
    throw 'site_acceptance.py did not emit a report summary.'
}
$runnerOutput = $runnerText | ConvertFrom-Json
$reportJsonPath = $runnerOutput.json_path
if (-not (Test-Path $reportJsonPath)) {
    throw "Acceptance report JSON was not created: $reportJsonPath"
}

$report = Get-Content -Path $reportJsonPath -Raw -Encoding UTF8 | ConvertFrom-Json
Add-ReportCheck -Report $report -Id 'visual.roi_replay_refresh' -Category 'visual' -Status $roiReplayRefresh.status -Summary $roiReplayRefresh.summary -Detail $roiReplayRefresh.detail

if (-not $SkipPreflight) {
    $preflightStatus = if ($preflight -and $preflight.ready) { 'pass' } else { 'fail' }
    $preflightDetail = if ($preflight) { ($preflight | ConvertTo-Json -Depth 8) } else { 'Could not parse preflight output.' }
    $preflightSummary = if ($preflightStatus -eq 'pass') { 'Preflight check passed.' } else { 'Preflight check failed.' }
    Add-ReportCheck -Report $report -Id 'system.preflight' -Category 'system' -Status $preflightStatus -Summary $preflightSummary -Detail $preflightDetail
}

$cookieHeader = ''
if ($report.auth_enabled -and -not [string]::IsNullOrWhiteSpace($AuthPassword)) {
    try {
        $cookieHeader = Get-CookieHeader -BaseUrl $BaseUrl -Username $AuthUsername -Password $AuthPassword
    }
    catch {
        $cookieHeader = ''
    }
}

$webSocketUrl = Convert-ToWebSocketUrl -Url $BaseUrl
$webSocketCheck = Test-WebSocketPing -WebSocketUrl $webSocketUrl -CookieHeader $cookieHeader -TimeoutSeconds $WebSocketTimeoutSeconds
Add-ReportCheck -Report $report -Id 'realtime.websocket' -Category 'realtime' -Status $webSocketCheck.status -Summary $webSocketCheck.summary -Detail $webSocketCheck.detail

if (-not [string]::IsNullOrWhiteSpace($WinSWExePath)) {
    $winswResult = Invoke-PowerShellScriptStep -ProjectRoot $projectRoot -ScriptPath (Join-Path $projectRoot 'scripts\validate_winsw_install.ps1') -Arguments @('-WinSWExePath', $WinSWExePath, '-AuthPassword', $AuthPassword, '-Port', $WinSWPort) -TimeoutSeconds $SubprocessTimeoutSeconds
    $winswStatus = if ($winswResult.exit_code -eq 0) { 'pass' } else { 'fail' }
    try {
        $winswJson = $winswResult.output | ConvertFrom-Json
        if ($winswJson.ready -and $winswJson.post_restart_ready -and $winswJson.root_served) {
            $winswStatus = 'pass'
        }
    }
    catch {
    }
    $winswSummary = if ($winswStatus -eq 'pass') { 'WinSW validation passed.' } else { 'WinSW validation failed.' }
    Add-ReportCheck -Report $report -Id 'system.winsw' -Category 'system' -Status $winswStatus -Summary $winswSummary -Detail $winswResult.output
}
else {
    Add-ReportCheck -Report $report -Id 'system.winsw' -Category 'system' -Status 'skip' -Summary 'WinSW executable not provided; skipped WinSW validation.' -Detail ''
}

if ($RunRestoreSmoke) {
    $smokeResult = Invoke-PowerShellScriptStep -ProjectRoot $projectRoot -ScriptPath (Join-Path $projectRoot 'scripts\smoke_restored_runtime.ps1') -Arguments @('-AuthPassword', $AuthPassword, '-Port', $SmokePort) -TimeoutSeconds $SubprocessTimeoutSeconds
    $smokeStatus = if ($smokeResult.exit_code -eq 0) { 'pass' } else { 'fail' }
    try {
        $smokeJson = $smokeResult.output | ConvertFrom-Json
        if ($smokeJson.ready -and $smokeJson.root_served -and ($smokeJson.health_status -eq 'healthy')) {
            $smokeStatus = 'pass'
        }
    }
    catch {
    }
    $smokeSummary = if ($smokeStatus -eq 'pass') { 'Restored-runtime smoke test passed.' } else { 'Restored-runtime smoke test failed.' }
    Add-ReportCheck -Report $report -Id 'system.restore_smoke' -Category 'system' -Status $smokeStatus -Summary $smokeSummary -Detail $smokeResult.output
}
else {
    Add-ReportCheck -Report $report -Id 'system.restore_smoke' -Category 'system' -Status 'skip' -Summary 'Restore smoke test not requested.' -Detail ''
}

Update-ReportSummary -Report $report
Save-Report -Report $report -JsonPath $reportJsonPath -PythonExe $PythonExe -ProjectRoot $projectRoot

[pscustomobject]@{
    overall_status = $report.overall_status
    summary = $report.summary
    json_path = $reportJsonPath
    markdown_path = [System.IO.Path]::ChangeExtension($reportJsonPath, '.md')
} | ConvertTo-Json -Depth 6
