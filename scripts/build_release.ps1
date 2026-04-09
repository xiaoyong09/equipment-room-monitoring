param(
    [switch]$IncludeOfflineBundle
)

$ErrorActionPreference = 'Stop'

$projectRoot = Resolve-Path (Join-Path $PSScriptRoot '..')
Set-Location $projectRoot

python -m pip install -r requirements.txt
pytest -q

Push-Location (Join-Path $projectRoot 'frontend')
try {
    npm ci
    npm run lint
    npm run test:unit
    npm run build
}
finally {
    Pop-Location
}

python .\scripts\preflight_check.py

if ($IncludeOfflineBundle) {
    .\scripts\build_offline_release.ps1
}
