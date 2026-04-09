param(
    [string]$ServiceName = 'monitoring-service'
)

$ErrorActionPreference = 'Stop'

$projectRoot = (Resolve-Path (Join-Path $PSScriptRoot '..')).Path
Set-Location $projectRoot

$serviceExe = Join-Path $projectRoot "$ServiceName.exe"

if (-not (Test-Path $serviceExe)) {
    throw "Service wrapper executable was not found: $serviceExe"
}

try {
    & $serviceExe stop
}
catch {
}

& $serviceExe uninstall
