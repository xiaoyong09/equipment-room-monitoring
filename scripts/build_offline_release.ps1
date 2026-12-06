param(
    [string]$OutputRoot = '',
    [string]$PythonExe = '',
    [string]$ConfigPath = '',
    [string]$VisualModelPackageRoot = '',
    [string]$VisualModelName = '',
    [ValidateSet('pilot', 'production')]
    [string]$VisualModelStage = 'production',
    [string]$VisualModelRegistryRoot = '',
    [switch]$IncludeOnnxRequirements,
    [switch]$SkipArchive
)

$ErrorActionPreference = 'Stop'

$projectRoot = (Resolve-Path (Join-Path $PSScriptRoot '..')).Path
Set-Location $projectRoot
if (-not [string]::IsNullOrWhiteSpace($ConfigPath)) {
    $env:MONITOR_CONFIG_PATH = $ConfigPath
}

function Invoke-ExternalStep {
    param(
        [scriptblock]$Command,
        [string]$StepName
    )

    & $Command
    if ($LASTEXITCODE -ne 0) {
        throw "$StepName failed with exit code $LASTEXITCODE."
    }
}

function Get-VisualModelActivationArgs {
    $activationArgs = @(
        '.\scripts\register_visual_model_package.py',
        '--package-root',
        $VisualModelPackageRoot,
        '--stage',
        $VisualModelStage,
        '--activate'
    )
    if (-not [string]::IsNullOrWhiteSpace($VisualModelName)) {
        $activationArgs += @('--model-name', $VisualModelName)
    }
    if (-not [string]::IsNullOrWhiteSpace($VisualModelRegistryRoot)) {
        $activationArgs += @('--registry-root', $VisualModelRegistryRoot)
    }
    if (-not [string]::IsNullOrWhiteSpace($ConfigPath)) {
        $activationArgs += @('--config', $ConfigPath)
    }
    return $activationArgs
}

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

if (-not [string]::IsNullOrWhiteSpace($VisualModelPackageRoot)) {
    Invoke-ExternalStep -StepName 'Activate visual model package' -Command {
        $activationArgs = Get-VisualModelActivationArgs
        & $PythonExe @activationArgs
    }
}

$buildArgs = @(
    '.\scripts\build_offline_release.py',
    '--project-root',
    $projectRoot,
    '--output-root',
    $OutputRoot
)
if (-not [string]::IsNullOrWhiteSpace($ConfigPath)) {
    $buildArgs += @('--config-path', $ConfigPath)
}
$bundleJson = (Invoke-ExternalStep -StepName 'Build offline release scaffold' -Command {
    & $PythonExe @buildArgs
}) -join [Environment]::NewLine
$bundle = $bundleJson | ConvertFrom-Json
$bundleRoot = $bundle.bundle_root
$wheelhouse = Join-Path $bundleRoot 'wheelhouse'
$downloadTempRoot = Join-Path $bundleRoot '.pip-temp'
New-Item -ItemType Directory -Path $downloadTempRoot -Force | Out-Null
$previousTemp = $env:TEMP
$previousTmp = $env:TMP

try {
    $env:TEMP = $downloadTempRoot
    $env:TMP = $downloadTempRoot

    Invoke-ExternalStep -StepName 'Download runtime dependencies' -Command {
        & $PythonExe -m pip download --no-cache-dir -r (Join-Path $bundleRoot 'requirements.txt') -d $wheelhouse
    }

    if ($IncludeOnnxRequirements -and (Test-Path (Join-Path $bundleRoot 'requirements-onnx.txt'))) {
        Invoke-ExternalStep -StepName 'Download ONNX runtime dependencies' -Command {
            & $PythonExe -m pip download --no-cache-dir -r (Join-Path $bundleRoot 'requirements-onnx.txt') -d $wheelhouse
        }
    }
}
finally {
    if ($null -ne $previousTemp) {
        $env:TEMP = $previousTemp
    }
    else {
        Remove-Item Env:TEMP -ErrorAction SilentlyContinue
    }
    if ($null -ne $previousTmp) {
        $env:TMP = $previousTmp
    }
    else {
        Remove-Item Env:TMP -ErrorAction SilentlyContinue
    }
    Remove-Item -LiteralPath $downloadTempRoot -Recurse -Force -ErrorAction SilentlyContinue
}

if (-not $SkipArchive) {
    $archivePath = "$bundleRoot.zip"
    if (Test-Path $archivePath) {
        Remove-Item -LiteralPath $archivePath -Force
    }
    Compress-Archive -Path $bundleRoot -DestinationPath $archivePath
}

Write-Output $bundleJson
