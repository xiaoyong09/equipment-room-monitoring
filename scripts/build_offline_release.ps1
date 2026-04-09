param(
    [string]$OutputRoot = '',
    [string]$PythonExe = '',
    [switch]$IncludeOnnxRequirements,
    [switch]$SkipArchive
)

$ErrorActionPreference = 'Stop'

$projectRoot = (Resolve-Path (Join-Path $PSScriptRoot '..')).Path
Set-Location $projectRoot

if ([string]::IsNullOrWhiteSpace($PythonExe)) {
    $venvPython = Join-Path $projectRoot '.venv\Scripts\python.exe'
    if (Test-Path $venvPython) {
        $PythonExe = $venvPython
    }
    else {
        $PythonExe = (Get-Command python).Source
    }
}

if ([string]::IsNullOrWhiteSpace($OutputRoot)) {
    $OutputRoot = Join-Path $projectRoot 'deploy\output'
}

$bundleJson = & $PythonExe .\scripts\build_offline_release.py --project-root $projectRoot --output-root $OutputRoot
$bundle = $bundleJson | ConvertFrom-Json
$bundleRoot = $bundle.bundle_root
$wheelhouse = Join-Path $bundleRoot 'wheelhouse'

& $PythonExe -m pip download -r (Join-Path $bundleRoot 'requirements.txt') -d $wheelhouse

if ($IncludeOnnxRequirements -and (Test-Path (Join-Path $bundleRoot 'requirements-onnx.txt'))) {
    & $PythonExe -m pip download -r (Join-Path $bundleRoot 'requirements-onnx.txt') -d $wheelhouse
}

if (-not $SkipArchive) {
    $archivePath = "$bundleRoot.zip"
    if (Test-Path $archivePath) {
        Remove-Item -LiteralPath $archivePath -Force
    }
    Compress-Archive -Path $bundleRoot -DestinationPath $archivePath
}

Write-Output $bundleJson
