param(
    [switch]$SkipPreflight
)

$ErrorActionPreference = 'Stop'

$projectRoot = (Resolve-Path (Join-Path $PSScriptRoot '..')).Path
Set-Location $projectRoot

if (Test-Path (Join-Path $projectRoot '.venv\Scripts\python.exe')) {
    $pythonExe = Join-Path $projectRoot '.venv\Scripts\python.exe'
}
elseif (Test-Path (Join-Path $projectRoot 'python-runtime\python.exe')) {
    $pythonExe = Join-Path $projectRoot 'python-runtime\python.exe'
}
else {
    $pythonExe = (Get-Command python).Source
}

if (-not $SkipPreflight) {
    & $pythonExe .\scripts\preflight_check.py
    if ($LASTEXITCODE -ne 0) {
        throw "Preflight check failed with exit code $LASTEXITCODE."
    }
}

$env:MONITOR_ALLOW_RELOAD = '0'
$env:PYTHONNOUSERSITE = '1'
& $pythonExe .\main.py
