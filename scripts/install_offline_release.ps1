param(
    [string]$TargetRoot = '',
    [string]$PythonExe = '',
    [string]$BootstrapUsername = '',
    [string]$BootstrapPassword = '',
    [string[]]$TrustedHost = @(),
    [string[]]$CorsOrigin = @()
)

$ErrorActionPreference = 'Stop'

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

$bundleRoot = Resolve-Path (Join-Path $PSScriptRoot '..')

if ([string]::IsNullOrWhiteSpace($TargetRoot)) {
    $TargetRoot = Join-Path $bundleRoot 'runtime'
}

if ([string]::IsNullOrWhiteSpace($PythonExe)) {
    $PythonExe = (Get-Command python).Source
}

New-Item -ItemType Directory -Path $TargetRoot -Force | Out-Null
Get-ChildItem -LiteralPath $bundleRoot | ForEach-Object {
    Copy-Item -LiteralPath $_.FullName -Destination $TargetRoot -Recurse -Force
}

Set-Location $TargetRoot

Invoke-ExternalStep -StepName 'Create virtual environment' -Command {
    & $PythonExe -m venv .venv
}
Invoke-ExternalStep -StepName 'Upgrade pip in offline runtime' -Command {
    & .\.venv\Scripts\python.exe -m pip install --upgrade pip
}
Invoke-ExternalStep -StepName 'Install offline runtime dependencies' -Command {
    & .\.venv\Scripts\python.exe -m pip install --no-index --find-links .\wheelhouse -r .\requirements.txt
}
if (-not [string]::IsNullOrWhiteSpace($BootstrapPassword)) {
    $resolvedBootstrapUsername = if ([string]::IsNullOrWhiteSpace($BootstrapUsername)) { 'admin' } else { $BootstrapUsername }
    $bootstrapArgs = @(
        '.\scripts\bootstrap_runtime_security.py',
        '--config-path',
        '.\config\system.json',
        '--credentials-output',
        '.\secrets\bootstrap-credentials.json',
        '--username',
        $resolvedBootstrapUsername,
        '--password',
        $BootstrapPassword
    )
    foreach ($host in $TrustedHost) {
        if (-not [string]::IsNullOrWhiteSpace($host)) {
            $bootstrapArgs += @('--trusted-host', $host)
        }
    }
    foreach ($origin in $CorsOrigin) {
        if (-not [string]::IsNullOrWhiteSpace($origin)) {
            $bootstrapArgs += @('--cors-origin', $origin)
        }
    }

    Invoke-ExternalStep -StepName 'Bootstrap offline runtime security' -Command {
        & .\.venv\Scripts\python.exe @bootstrapArgs
    }
}
Invoke-ExternalStep -StepName 'Run offline runtime preflight check' -Command {
    & .\.venv\Scripts\python.exe .\scripts\preflight_check.py
}
