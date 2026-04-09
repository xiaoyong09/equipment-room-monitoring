param(
    [string]$RestoreRoot = ''
)

$ErrorActionPreference = 'Stop'

$projectRoot = Resolve-Path (Join-Path $PSScriptRoot '..')
Set-Location $projectRoot

if ([string]::IsNullOrWhiteSpace($RestoreRoot)) {
    $RestoreRoot = Join-Path $env:TEMP ("monitor-recovery-drill-" + (Get-Date -Format 'yyyyMMdd-HHmmss'))
}

$backup = python .\scripts\backup_runtime_state.py --include-model --include-frontend | ConvertFrom-Json
$restore = python .\scripts\restore_runtime_state.py $backup.backup_dir $RestoreRoot --overwrite | ConvertFrom-Json

$env:MONITOR_CONFIG_PATH = $restore.restored_paths.config
$env:MONITOR_FRONTEND_DIST = $restore.restored_paths.frontend_dist
$preflight = python .\scripts\preflight_check.py | ConvertFrom-Json

[pscustomobject]@{
    backup_dir = $backup.backup_dir
    restore_root = $restore.restore_root
    preflight_ready = $preflight.ready
    config_path = $restore.restored_paths.config
    frontend_dist = $restore.restored_paths.frontend_dist
} | ConvertTo-Json -Depth 4
