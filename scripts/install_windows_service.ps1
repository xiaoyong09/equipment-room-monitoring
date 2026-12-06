param(
    [string]$ServiceName = 'monitoring-service',
    [string]$DisplayName = 'Equipment Room Monitoring',
    [string]$Description = 'Formal delivery backend service for the monitoring system',
    [string]$WinSWExePath,
    [string]$PythonExe = '',
    [string]$ConfigPath = '',
    [string]$FrontendDist = ''
)

$ErrorActionPreference = 'Stop'

$projectRoot = (Resolve-Path (Join-Path $PSScriptRoot '..')).Path
Set-Location $projectRoot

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

if ([string]::IsNullOrWhiteSpace($WinSWExePath)) {
    throw 'Please provide -WinSWExePath pointing to WinSW-x64.exe or an equivalent WinSW executable.'
}

if (-not (Test-Path $WinSWExePath)) {
    throw "WinSW executable does not exist: $WinSWExePath"
}

if ([string]::IsNullOrWhiteSpace($PythonExe)) {
    $PythonExe = Resolve-PreferredPythonExe -ProjectRoot $projectRoot
}

if ([string]::IsNullOrWhiteSpace($ConfigPath)) {
    $ConfigPath = Join-Path $projectRoot 'config\system.json'
}

if ([string]::IsNullOrWhiteSpace($FrontendDist)) {
    $FrontendDist = Join-Path $projectRoot 'frontend\dist'
}

$env:MONITOR_CONFIG_PATH = $ConfigPath
$env:MONITOR_FRONTEND_DIST = $FrontendDist
& $PythonExe .\scripts\preflight_check.py

$serviceExe = Join-Path $projectRoot "$ServiceName.exe"
$serviceXml = Join-Path $projectRoot "$ServiceName.xml"
$templatePath = Join-Path $projectRoot 'deploy\windows\monitoring-service.xml.template'
$appEntry = Join-Path $projectRoot 'main.py'

$template = Get-Content $templatePath -Raw
$rendered = $template
$rendered = $rendered.Replace('__SERVICE_ID__', $ServiceName)
$rendered = $rendered.Replace('__SERVICE_NAME__', $DisplayName)
$rendered = $rendered.Replace('__SERVICE_DESCRIPTION__', $Description)
$rendered = $rendered.Replace('__PYTHON_EXE__', $PythonExe)
$rendered = $rendered.Replace('__APP_ENTRY__', $appEntry)
$rendered = $rendered.Replace('__WORKING_DIR__', $projectRoot)
$rendered = $rendered.Replace('__CONFIG_PATH__', $ConfigPath)
$rendered = $rendered.Replace('__FRONTEND_DIST__', $FrontendDist)

Copy-Item $WinSWExePath $serviceExe -Force
Set-Content -Path $serviceXml -Value $rendered -Encoding UTF8

& $serviceExe install
& $serviceExe start
