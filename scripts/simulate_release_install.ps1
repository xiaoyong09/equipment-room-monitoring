param(
    [string]$ZipPath,
    [string]$AuthUsername = 'admin',
    [string]$AuthPassword = 'Monitor@123456',
    [int]$ReadyTimeoutSeconds = 120,
    [int]$Port = 8022
)

$ErrorActionPreference = 'Stop'

if (-not (Test-Path -LiteralPath $ZipPath)) {
    throw "Zip package not found: $ZipPath"
}

$zipFile = Get-Item -LiteralPath $ZipPath
$bundleName = [System.IO.Path]::GetFileNameWithoutExtension($zipFile.Name)
$simBaseRoot = Join-Path $env:TEMP 'monpkg'
New-Item -ItemType Directory -Path $simBaseRoot -Force | Out-Null
$simRoot = Join-Path $simBaseRoot ((Get-Date -Format 'yyMMddHHmmss') + '-' + ($Port))
New-Item -ItemType Directory -Path $simRoot -Force | Out-Null

& tar -xf $zipFile.FullName -C $simRoot
if ($LASTEXITCODE -ne 0) {
    throw "tar extraction failed with exit code $LASTEXITCODE"
}

$bundleRoot = Join-Path $simRoot $bundleName
if (-not (Test-Path -LiteralPath $bundleRoot)) {
    $runtimeAtRoot = Join-Path $simRoot 'runtime'
    if (Test-Path -LiteralPath $runtimeAtRoot) {
        $bundleRoot = $simRoot
    }
    else {
        throw "Expanded bundle root not found: $bundleRoot"
    }
}

Set-Location $bundleRoot
$env:MONITOR_PORT = [string]$Port

$scriptRoot = $null
$installArgs = @(
    '-NoProfile',
    '-ExecutionPolicy',
    'Bypass'
)

if (Test-Path -LiteralPath (Join-Path $bundleRoot 'runtime\scripts\install_offline_release.ps1')) {
    $scriptRoot = Join-Path $bundleRoot 'runtime\scripts'
    $installArgs += @(
        '-File',
        '.\runtime\scripts\install_offline_release.ps1',
        '-InPlace',
        '-SkipDependencyInstall',
        '-AllowReadinessWarnings',
        '-BootstrapUsername',
        $AuthUsername,
        '-BootstrapPassword',
        $AuthPassword
    )
}
elseif (Test-Path -LiteralPath (Join-Path $bundleRoot 'scripts\install_offline_release.ps1')) {
    $scriptRoot = Join-Path $bundleRoot 'scripts'
    $installArgs += @(
        '-File',
        '.\scripts\install_offline_release.ps1',
        '-AllowReadinessWarnings',
        '-BootstrapUsername',
        $AuthUsername,
        '-BootstrapPassword',
        $AuthPassword
    )
}
else {
    throw "install_offline_release.ps1 was not found in bundle: $bundleRoot"
}

& powershell @installArgs
if ($LASTEXITCODE -ne 0) {
    throw "install_offline_release.ps1 failed with exit code $LASTEXITCODE"
}

$stdoutLog = Join-Path $bundleRoot 'sim-backend-stdout.log'
$stderrLog = Join-Path $bundleRoot 'sim-backend-stderr.log'
$proc = Start-Process `
    -FilePath powershell `
    -ArgumentList @('-NoProfile', '-ExecutionPolicy', 'Bypass', '-File', (Join-Path $scriptRoot 'start_backend.ps1')) `
    -WorkingDirectory $bundleRoot `
    -RedirectStandardOutput $stdoutLog `
    -RedirectStandardError $stderrLog `
    -PassThru `
    -WindowStyle Hidden

try {
    & powershell -NoProfile -ExecutionPolicy Bypass -File (Join-Path $scriptRoot 'verify_runtime_ready.ps1') -BaseUrl ("http://127.0.0.1:{0}" -f $Port) -TimeoutSeconds $ReadyTimeoutSeconds
    if ($LASTEXITCODE -ne 0) {
        throw "verify_runtime_ready.ps1 failed with exit code $LASTEXITCODE"
    }

    $verifyOutputDir = Join-Path $bundleRoot 'site-acceptance-sim'
    & powershell -NoProfile -ExecutionPolicy Bypass -File (Join-Path $scriptRoot 'run_site_acceptance.ps1') -BaseUrl ("http://127.0.0.1:{0}" -f $Port) -AuthUsername $AuthUsername -AuthPassword $AuthPassword -OutputDir $verifyOutputDir -RunFieldE2E
    if ($LASTEXITCODE -ne 0) {
        throw "run_site_acceptance.ps1 failed with exit code $LASTEXITCODE"
    }

    $reportJson = Join-Path $verifyOutputDir 'site-acceptance-report.json'
    $reportMd = Join-Path $verifyOutputDir 'site-acceptance-report.md'
    $report = Get-Content -Path $reportJson -Raw -Encoding UTF8 | ConvertFrom-Json

    [pscustomobject]@{
        sim_root = $simRoot
        bundle_root = $bundleRoot
        ready = $true
        overall_status = $report.overall_status
        summary = $report.summary
        report_json = $reportJson
        report_md = $reportMd
        stdout_log = $stdoutLog
        stderr_log = $stderrLog
        port = $Port
    } | ConvertTo-Json -Depth 6
}
finally {
    if ($proc -and -not $proc.HasExited) {
        Stop-Process -Id $proc.Id -Force
    }
}
