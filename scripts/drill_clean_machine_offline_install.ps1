param(
    [string]$BundleArchive = '',
    [string]$BundleRoot = '',
    [string]$DrillRoot = '',
    [string]$BootstrapUsername = 'admin',
    [string]$BootstrapPassword = 'Monitor@123456',
    [switch]$KeepDrillRoot
)

$ErrorActionPreference = 'Stop'

if ([string]::IsNullOrWhiteSpace($DrillRoot)) {
    $DrillRoot = Join-Path $env:TEMP ("monitor-clean-machine-drill-" + (Get-Date -Format 'yyyyMMdd-HHmmss'))
}

New-Item -ItemType Directory -Path $DrillRoot -Force | Out-Null
$expandedRoot = Join-Path $DrillRoot 'bundle'
$installRoot = Join-Path $DrillRoot 'installed-runtime'

try {
    if (-not [string]::IsNullOrWhiteSpace($BundleArchive)) {
        if (-not (Test-Path -LiteralPath $BundleArchive)) {
            throw "Bundle archive does not exist: $BundleArchive"
        }
        Expand-Archive -LiteralPath $BundleArchive -DestinationPath $expandedRoot -Force
        $bundleCandidates = Get-ChildItem -LiteralPath $expandedRoot -Directory
        if ($bundleCandidates.Count -eq 1) {
            $BundleRoot = $bundleCandidates[0].FullName
        }
        else {
            $BundleRoot = $expandedRoot
        }
    }

    if ([string]::IsNullOrWhiteSpace($BundleRoot)) {
        throw 'Provide -BundleArchive or -BundleRoot.'
    }
    if (-not (Test-Path -LiteralPath $BundleRoot -PathType Container)) {
        throw "Bundle root does not exist: $BundleRoot"
    }

    powershell -NoProfile -ExecutionPolicy Bypass -File (Join-Path $BundleRoot 'scripts\install_offline_release.ps1') `
        -TargetRoot $installRoot `
        -BootstrapUsername $BootstrapUsername `
        -BootstrapPassword $BootstrapPassword `
        -SkipDependencyInstall | Out-Null

    $preflightOutput = python (Join-Path $installRoot 'scripts\preflight_check.py') | ConvertFrom-Json

    $result = [pscustomobject]@{
        clean_machine_simulated = $true
        bundle_root = (Resolve-Path $BundleRoot).Path
        drill_root = (Resolve-Path $DrillRoot).Path
        install_root = (Resolve-Path $installRoot).Path
        preflight_ready = [bool]$preflightOutput.ready
        preflight = $preflightOutput
    }

    $result | ConvertTo-Json -Depth 8
}
finally {
    if (-not $KeepDrillRoot -and (Test-Path -LiteralPath $DrillRoot)) {
        Remove-Item -LiteralPath $DrillRoot -Recurse -Force
    }
}
