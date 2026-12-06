param(
    [string]$ProjectRoot = '',
    [string]$PythonExe = '',
    [string]$Dist = '',
    [string]$Source = ''
)

$ErrorActionPreference = 'Stop'
[Console]::InputEncoding = [System.Text.Encoding]::UTF8
[Console]::OutputEncoding = [System.Text.Encoding]::UTF8
$OutputEncoding = [Console]::OutputEncoding
$env:PYTHONIOENCODING = 'utf-8'

if ([string]::IsNullOrWhiteSpace($ProjectRoot)) {
    $ProjectRoot = (Resolve-Path (Join-Path $PSScriptRoot '..')).Path
}
else {
    $ProjectRoot = (Resolve-Path -LiteralPath $ProjectRoot).Path
}

function Resolve-PreferredPythonExe {
    param(
        [string]$Root,
        [string]$RequestedPythonExe = ''
    )

    if (-not [string]::IsNullOrWhiteSpace($RequestedPythonExe)) {
        return $RequestedPythonExe
    }

    $candidates = @(
        (Join-Path $Root '.venv\Scripts\python.exe'),
        (Join-Path $Root 'python-runtime\python.exe'),
        (Join-Path $Root '.ocr-venv\Scripts\python.exe')
    )

    foreach ($candidate in $candidates) {
        if (Test-Path -LiteralPath $candidate) {
            return (Resolve-Path -LiteralPath $candidate).Path
        }
    }

    $pythonCommand = Get-Command python -ErrorAction Stop
    return $pythonCommand.Source
}

if ([string]::IsNullOrWhiteSpace($Dist)) {
    $Dist = '.\frontend\dist'
}
if ([string]::IsNullOrWhiteSpace($Source)) {
    $Source = '.\frontend\src'
}

$resolvedPythonExe = Resolve-PreferredPythonExe -Root $ProjectRoot -RequestedPythonExe $PythonExe

Push-Location $ProjectRoot
try {
    & $resolvedPythonExe '.\scripts\write_frontend_build_manifest.py' '--dist' $Dist '--source' $Source
    exit $LASTEXITCODE
}
finally {
    Pop-Location
}
