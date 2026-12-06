param(
    [string]$ServiceName = 'monitoring-service-validation',
    [string]$WinSWExePath = '',
    [string]$RestoreRoot = '',
    [int]$Port = 8016,
    [int]$TimeoutSeconds = 120,
    [string]$AuthPassword = ''
)

$ErrorActionPreference = 'Stop'
$WarningPreference = 'SilentlyContinue'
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

function Wait-ServiceState {
    param(
        [string]$Name,
        [string]$DesiredStatus,
        [int]$Seconds
    )

    $deadline = (Get-Date).AddSeconds($Seconds)
    while ((Get-Date) -lt $deadline) {
        $service = Get-Service -Name $Name -ErrorAction SilentlyContinue
        if ($service -and $service.Status.ToString() -eq $DesiredStatus) {
            return $service
        }
        Start-Sleep -Seconds 2
    }

    throw "Service '$Name' did not reach state '$DesiredStatus' within $Seconds seconds."
}

function Wait-HttpReady {
    param(
        [string]$Url,
        [int]$Seconds
    )

    $deadline = (Get-Date).AddSeconds($Seconds)
    while ((Get-Date) -lt $deadline) {
        try {
            $response = Invoke-RestMethod -Uri $Url -TimeoutSec 5
            if ($response.ready) {
                return $response
            }
        }
        catch {
        }

        Start-Sleep -Seconds 2
    }

    throw "Endpoint did not become ready within $Seconds seconds: $Url"
}

$projectRoot = (Resolve-Path (Join-Path $PSScriptRoot '..')).Path
Set-Location $projectRoot

if ([string]::IsNullOrWhiteSpace($WinSWExePath)) {
    throw 'Please provide -WinSWExePath pointing to an official WinSW executable.'
}

if (-not (Test-Path $WinSWExePath)) {
    throw "WinSW executable does not exist: $WinSWExePath"
}

if ([string]::IsNullOrWhiteSpace($RestoreRoot)) {
    $RestoreRoot = Join-Path $env:TEMP ("monitor-winsw-validation-" + (Get-Date -Format 'yyyyMMdd-HHmmss'))
}

$serviceExe = Join-Path $projectRoot "$ServiceName.exe"
$serviceXml = Join-Path $projectRoot "$ServiceName.xml"
$serviceErrLog = Join-Path $projectRoot "$ServiceName.err.log"
$serviceOutLog = Join-Path $projectRoot "$ServiceName.out.log"
$serviceWrapperLog = Join-Path $projectRoot "$ServiceName.wrapper.log"
$backup = $null
$restore = $null
$configPath = $null
$frontendDist = $null
$result = $null
$pythonExe = Resolve-PreferredPythonExe -ProjectRoot $projectRoot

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

    powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\install_windows_service.ps1 `
        -ServiceName $ServiceName `
        -DisplayName $ServiceName `
        -Description 'WinSW validation service for formal delivery smoke test' `
        -WinSWExePath $WinSWExePath `
        -ConfigPath $configPath `
        -FrontendDist $frontendDist | Out-Null

    $service = Wait-ServiceState -Name $ServiceName -DesiredStatus 'Running' -Seconds $TimeoutSeconds
    $readyUrl = "http://127.0.0.1:$Port/api/health/ready"
    $healthUrl = "http://127.0.0.1:$Port/api/health"
    $rootUrl = "http://127.0.0.1:$Port/"
    $camerasUrl = "http://127.0.0.1:$Port/api/cameras"

    $readyBody = Wait-HttpReady -Url $readyUrl -Seconds $TimeoutSeconds
    $healthBody = Invoke-RestMethod -Uri $healthUrl -TimeoutSec 5
    $rootResponse = Invoke-WebRequest -Uri $rootUrl -TimeoutSec 5
    $rootServed = $rootResponse.StatusCode -eq 200 -and $rootResponse.Content -match '<html'

    $authChecked = $false
    $protectedApiOk = $false
    if ($config.auth_enabled) {
        if ([string]::IsNullOrWhiteSpace($AuthPassword)) {
            throw 'Auth is enabled in the restored config, but -AuthPassword was not provided.'
        }

        $authChecked = $true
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

    Stop-Service -Name $ServiceName -ErrorAction Stop
    Wait-ServiceState -Name $ServiceName -DesiredStatus 'Stopped' -Seconds 60 | Out-Null

    Start-Service -Name $ServiceName -ErrorAction Stop
    Wait-ServiceState -Name $ServiceName -DesiredStatus 'Running' -Seconds 60 | Out-Null
    $postRestartReady = Wait-HttpReady -Url $readyUrl -Seconds $TimeoutSeconds

    $result = [pscustomobject]@{
        backup_dir = $backup.backup_dir
        restore_root = $restore.restore_root
        config_path = $configPath
        frontend_dist = $frontendDist
        service_name = $ServiceName
        service_status = $service.Status.ToString()
        port = $Port
        ready = $readyBody.ready
        post_restart_ready = $postRestartReady.ready
        health_status = $healthBody.status
        root_served = $rootServed
        auth_checked = $authChecked
        protected_api_ok = $protectedApiOk
        winsw_exe = (Resolve-Path $WinSWExePath).Path
        post_uninstall_checked = $false
        service_removed = $false
    }
}
finally {
    if (Test-Path $serviceExe) {
        try {
            powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\uninstall_windows_service.ps1 -ServiceName $ServiceName | Out-Null
        }
        catch {
        }
        Start-Sleep -Seconds 2
    }

    if (Test-Path $serviceExe) {
        for ($attempt = 0; $attempt -lt 5; $attempt++) {
            try {
                Remove-Item -LiteralPath $serviceExe -Force
                break
            }
            catch {
                Start-Sleep -Seconds 2
            }
        }
    }

    if (Test-Path $serviceXml) {
        for ($attempt = 0; $attempt -lt 5; $attempt++) {
            try {
                Remove-Item -LiteralPath $serviceXml -Force
                break
            }
            catch {
                Start-Sleep -Seconds 2
            }
        }
    }

    foreach ($logPath in @($serviceErrLog, $serviceOutLog, $serviceWrapperLog)) {
        if (Test-Path $logPath) {
            for ($attempt = 0; $attempt -lt 5; $attempt++) {
                try {
                    Remove-Item -LiteralPath $logPath -Force
                    break
                }
                catch {
                    Start-Sleep -Seconds 2
                }
            }
        }
    }

    if ($result) {
        $remainingService = Get-Service -Name $ServiceName -ErrorAction SilentlyContinue
        $result.post_uninstall_checked = $true
        $result.service_removed = $null -eq $remainingService
    }
}

if ($result) {
    $result | ConvertTo-Json -Depth 4
}
