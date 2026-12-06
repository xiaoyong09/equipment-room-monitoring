param(
    [string]$ServiceName = 'monitoring-worker'
)

$ErrorActionPreference = 'Stop'
$projectRoot = (Resolve-Path (Join-Path $PSScriptRoot '..')).Path
Set-Location $projectRoot
$serviceExe = Join-Path $projectRoot "$ServiceName.exe"

if (-not (Test-Path -LiteralPath $serviceExe)) {
    throw "Worker service wrapper executable was not found: $serviceExe"
}
try { & $serviceExe stop } catch { }
& $serviceExe uninstall
