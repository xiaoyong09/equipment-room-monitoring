param(
    [switch]$IncludeOfflineBundle
)

$ErrorActionPreference = 'Stop'

$projectRoot = Resolve-Path (Join-Path $PSScriptRoot '..')
Set-Location $projectRoot

$env:PIP_DISABLE_PIP_VERSION_CHECK = '1'

python -m pip install -r requirements.txt
pytest -q

Push-Location (Join-Path $projectRoot 'frontend')
try {
    npm ci
    npm audit --audit-level=moderate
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
