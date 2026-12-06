param(
    [string]$RestoreRoot = '',
    [int]$Port = 8015,
    [int]$TimeoutSeconds = 120,
    [string]$AuthPassword = ''
)

$ErrorActionPreference = 'Stop'
[Console]::InputEncoding = [System.Text.Encoding]::UTF8
[Console]::OutputEncoding = [System.Text.Encoding]::UTF8
$OutputEncoding = [Console]::OutputEncoding
$env:PYTHONIOENCODING = 'utf-8'

function Resolve-PreferredPythonExe {
    param(
        [string]$ProjectRoot
    )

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

$projectRoot = (Resolve-Path (Join-Path $PSScriptRoot '..')).Path
Set-Location $projectRoot

if ([string]::IsNullOrWhiteSpace($RestoreRoot)) {
    $RestoreRoot = Join-Path $env:TEMP ("monitor-restored-smoke-" + (Get-Date -Format 'yyyyMMdd-HHmmss'))
}

$pythonExe = Resolve-PreferredPythonExe -ProjectRoot $projectRoot

$backup = $null
$restore = $null
$process = $null
$stdoutLog = Join-Path $RestoreRoot 'backend-stdout.log'
$stderrLog = Join-Path $RestoreRoot 'backend-stderr.log'

try {
    $backup = & $pythonExe .\scripts\backup_runtime_state.py --include-model --include-frontend | ConvertFrom-Json
    $restore = & $pythonExe .\scripts\restore_runtime_state.py $backup.backup_dir $RestoreRoot --overwrite | ConvertFrom-Json

    $configPath = $restore.restored_paths.config
    $frontendDist = $restore.restored_paths.frontend_dist
    $config = Get-Content -Path $configPath -Raw -Encoding UTF8 | ConvertFrom-Json

    $config.host = '127.0.0.1'
    $config.port = $Port
    $config.debug = $false
    $configJson = $config | ConvertTo-Json -Depth 12
    Set-Content -Path $configPath -Value $configJson -Encoding UTF8

    $appEntry = Join-Path $projectRoot 'main.py'
    $escapedConfigPath = $configPath.Replace("'", "''")
    $escapedFrontendDist = $frontendDist.Replace("'", "''")
    $escapedPythonExe = $pythonExe.Replace("'", "''")
    $escapedAppEntry = $appEntry.Replace("'", "''")
    $launcher = @"
`$env:MONITOR_CONFIG_PATH = '$escapedConfigPath'
`$env:MONITOR_FRONTEND_DIST = '$escapedFrontendDist'
`$env:MONITOR_ALLOW_RELOAD = '0'
& '$escapedPythonExe' '$escapedAppEntry'
"@

    $process = Start-Process `
        -FilePath powershell `
        -ArgumentList @('-NoProfile', '-ExecutionPolicy', 'Bypass', '-Command', $launcher) `
        -WorkingDirectory $projectRoot `
        -PassThru `
        -RedirectStandardOutput $stdoutLog `
        -RedirectStandardError $stderrLog

    $readyUrl = "http://127.0.0.1:$Port/api/health/ready"
    $healthUrl = "http://127.0.0.1:$Port/api/health"
    $rootUrl = "http://127.0.0.1:$Port/"
    $camerasUrl = "http://127.0.0.1:$Port/api/cameras"
    $readyBody = $null
    $deadline = (Get-Date).AddSeconds($TimeoutSeconds)

    while ((Get-Date) -lt $deadline) {
        if ($process.HasExited) {
            break
        }

        try {
            $readyBody = Invoke-RestMethod -Uri $readyUrl -TimeoutSec 5
            if ($readyBody.ready) {
                break
            }
        }
        catch {
        }

        Start-Sleep -Seconds 2
    }

    if ($process.HasExited) {
        throw "Restored runtime process exited before readiness. stderr: $(Get-Content -Path $stderrLog -Raw -ErrorAction SilentlyContinue)"
    }

    if (-not $readyBody -or -not $readyBody.ready) {
        throw "Restored runtime did not become ready within $TimeoutSeconds seconds."
    }

    $healthBody = Invoke-RestMethod -Uri $healthUrl -TimeoutSec 5
    $rootResponse = Invoke-WebRequest -Uri $rootUrl -TimeoutSec 5
    $rootServed = $rootResponse.StatusCode -eq 200 -and $rootResponse.Content -match '<html'

    $loginChecked = $false
    $protectedApiOk = $false
    if ($config.auth_enabled) {
        if ([string]::IsNullOrWhiteSpace($AuthPassword)) {
            throw 'Auth is enabled in the restored config, but -AuthPassword was not provided.'
        }

        $loginChecked = $true
        $loginPayload = @{
            username = $config.auth_username
            password = $AuthPassword
        } | ConvertTo-Json

        $loginBody = Invoke-RestMethod `
            -Uri "http://127.0.0.1:$Port/api/auth/login" `
            -Method Post `
            -ContentType 'application/json' `
            -Body $loginPayload `
            -SessionVariable monitorSession `
            -TimeoutSec 5

        $cameraBody = Invoke-RestMethod -Uri $camerasUrl -WebSession $monitorSession -TimeoutSec 5
        $protectedApiOk = $loginBody.authenticated -and $null -ne $cameraBody
    }

    [pscustomobject]@{
        backup_dir = $backup.backup_dir
        restore_root = $restore.restore_root
        config_path = $configPath
        frontend_dist = $frontendDist
        port = $Port
        ready = $readyBody.ready
        health_status = $healthBody.status
        root_served = $rootServed
        auth_checked = $loginChecked
        protected_api_ok = $protectedApiOk
        stdout_log = $stdoutLog
        stderr_log = $stderrLog
    } | ConvertTo-Json -Depth 4
}
finally {
    if ($process -and -not $process.HasExited) {
        Stop-Process -Id $process.Id -Force
        $process.WaitForExit()
    }
}
