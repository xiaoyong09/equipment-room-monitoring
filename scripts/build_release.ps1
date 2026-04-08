$ErrorActionPreference = 'Stop'

$projectRoot = Resolve-Path (Join-Path $PSScriptRoot '..')
Set-Location $projectRoot

python -m pip install -r requirements.txt
pytest -q

Push-Location (Join-Path $projectRoot 'frontend')
try {
    npm ci
    npm run lint
    npm run build
}
finally {
    Pop-Location
}

python .\scripts\preflight_check.py
