$ErrorActionPreference = 'Stop'

param(
    [switch]$SkipPreflight
)

$projectRoot = Resolve-Path (Join-Path $PSScriptRoot '..')
Set-Location $projectRoot

if (-not $SkipPreflight) {
    python .\scripts\preflight_check.py
}

$env:MONITOR_ALLOW_RELOAD = '0'
python .\main.py
