param(
    [string]$ServiceName = 'monitoring-worker',
    [string]$DisplayName = 'Equipment Room Monitoring Worker',
    [string]$Description = 'Independent background task worker for the monitoring system',
    [string]$WinSWExePath,
    [string]$PythonExe = '',
    [string]$ConfigPath = '',
    [string]$NodeId = '',
    [double]$PollSeconds = 2,
    [int]$BatchSize = 1
)

$ErrorActionPreference = 'Stop'
$projectRoot = (Resolve-Path (Join-Path $PSScriptRoot '..')).Path
Set-Location $projectRoot

function Resolve-PreferredPythonExe {
    param([string]$ProjectRoot, [string]$RequestedPythonExe = '')
    if (-not [string]::IsNullOrWhiteSpace($RequestedPythonExe)) { return $RequestedPythonExe }
    $candidates = @(
        (Join-Path $ProjectRoot '.venv\Scripts\python.exe'),
        (Join-Path $ProjectRoot 'python-runtime\python.exe')
    )
    foreach ($candidate in $candidates) {
        if (Test-Path -LiteralPath $candidate) { return $candidate }
    }
    return (Get-Command python).Source
}

if ([string]::IsNullOrWhiteSpace($WinSWExePath)) {
    throw 'Please provide -WinSWExePath pointing to WinSW-x64.exe or an equivalent WinSW executable.'
}
if (-not (Test-Path -LiteralPath $WinSWExePath)) {
    throw "WinSW executable does not exist: $WinSWExePath"
}
if ([string]::IsNullOrWhiteSpace($PythonExe)) {
    $PythonExe = Resolve-PreferredPythonExe -ProjectRoot $projectRoot
}
if ([string]::IsNullOrWhiteSpace($ConfigPath)) {
    $ConfigPath = Join-Path $projectRoot 'config\system.json'
}
if ([string]::IsNullOrWhiteSpace($NodeId)) {
    $NodeId = $env:COMPUTERNAME
}
if ([string]::IsNullOrWhiteSpace($NodeId)) { $NodeId = 'worker-local' }
if ($PollSeconds -lt 0.1) { $PollSeconds = 0.1 }
if ($BatchSize -lt 1) { $BatchSize = 1 }
if ($BatchSize -gt 16) { $BatchSize = 16 }

$env:MONITOR_CONFIG_PATH = $ConfigPath
& $PythonExe .\scripts\preflight_check.py

$serviceExe = Join-Path $projectRoot "$ServiceName.exe"
$serviceXml = Join-Path $projectRoot "$ServiceName.xml"
$templatePath = Join-Path $projectRoot 'deploy\windows\monitoring-worker-service.xml.template'
$workerEntry = Join-Path $projectRoot 'scripts\run_background_worker.py'

$template = Get-Content $templatePath -Raw
$rendered = $template
$rendered = $rendered.Replace('__SERVICE_ID__', $ServiceName)
$rendered = $rendered.Replace('__SERVICE_NAME__', $DisplayName)
$rendered = $rendered.Replace('__SERVICE_DESCRIPTION__', $Description)
$rendered = $rendered.Replace('__PYTHON_EXE__', $PythonExe)
$rendered = $rendered.Replace('__WORKER_ENTRY__', $workerEntry)
$rendered = $rendered.Replace('__WORKING_DIR__', $projectRoot)
$rendered = $rendered.Replace('__CONFIG_PATH__', $ConfigPath)
$rendered = $rendered.Replace('__NODE_ID__', $NodeId)
$rendered = $rendered.Replace('__POLL_SECONDS__', ([string]$PollSeconds))
$rendered = $rendered.Replace('__BATCH_SIZE__', ([string]$BatchSize))

Copy-Item $WinSWExePath $serviceExe -Force
Set-Content -Path $serviceXml -Value $rendered -Encoding UTF8
& $serviceExe install
& $serviceExe start
