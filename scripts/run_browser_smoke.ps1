param(
    [string]$BaseUrl = 'http://127.0.0.1:8000',
    [string]$AuthUsername = 'admin',
    [string]$AuthPassword = '',
    [string]$AuthPasswordEnv = 'BROWSER_SMOKE_PASSWORD',
    [string]$OutputDir = '',
    [string]$PythonExe = '',
    [int]$TimeoutMs = 20000,
    [int]$SettleMs = 1000,
    [switch]$SeedGateway,
    [switch]$NoHeadless,
    [switch]$DryRun
)

$ErrorActionPreference = 'Stop'
[Console]::InputEncoding = [System.Text.Encoding]::UTF8
[Console]::OutputEncoding = [System.Text.Encoding]::UTF8
$OutputEncoding = [Console]::OutputEncoding
$env:PYTHONIOENCODING = 'utf-8'

$projectRoot = (Resolve-Path (Join-Path $PSScriptRoot '..')).Path

function Resolve-PreferredPythonExe {
    param(
        [string]$ProjectRoot,
        [string]$RequestedPythonExe = ''
    )

    if (-not [string]::IsNullOrWhiteSpace($RequestedPythonExe)) {
        return $RequestedPythonExe
    }

    $candidates = @(
        (Join-Path $ProjectRoot '.venv\Scripts\python.exe'),
        (Join-Path $ProjectRoot 'python-runtime\python.exe')
    )

    foreach ($candidate in $candidates) {
        if (Test-Path -LiteralPath $candidate) {
            return $candidate
        }
    }

    return (Get-Command python).Source
}

if ([string]::IsNullOrWhiteSpace($PythonExe)) {
    $PythonExe = Resolve-PreferredPythonExe -ProjectRoot $projectRoot
}

if ([string]::IsNullOrWhiteSpace($OutputDir)) {
    $OutputDir = Join-Path $projectRoot ('deploy\output\browser-smoke-' + (Get-Date -Format 'yyyyMMdd-HHmmss'))
}

$scriptArg = 'scripts\browser_smoke_core_pages.py'
$arguments = @(
    $scriptArg,
    '--base-url', $BaseUrl,
    '--username', $AuthUsername,
    '--timeout-ms', [string]$TimeoutMs,
    '--settle-ms', [string]$SettleMs,
    '--output-report', $OutputDir
)

if (-not $NoHeadless) {
    $arguments += '--headless'
}
else {
    $arguments += '--no-headless'
}

if (-not [string]::IsNullOrWhiteSpace($AuthPassword)) {
    $arguments += @('--password', $AuthPassword)
}
elseif (-not [string]::IsNullOrWhiteSpace($AuthPasswordEnv)) {
    $arguments += @('--password-env', $AuthPasswordEnv)
}

if ($SeedGateway) {
    $arguments += '--seed-gateway'
}

if ($DryRun) {
    [pscustomobject]@{
        python = $PythonExe
        project_root = $projectRoot
        output_dir = $OutputDir
        output_dir_name = Split-Path -Path $OutputDir -Leaf
        arguments = $arguments
    } | ConvertTo-Json -Depth 6
    exit 0
}

New-Item -ItemType Directory -Path $OutputDir -Force | Out-Null

Push-Location $projectRoot
try {
    & $PythonExe @arguments
    exit $LASTEXITCODE
}
finally {
    Pop-Location
}
