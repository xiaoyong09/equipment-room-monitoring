param(
    [switch]$IncludeOfflineBundle,
    [string]$VisualModelPackageRoot = '',
    [string]$VisualModelName = '',
    [ValidateSet('pilot', 'production')]
    [string]$VisualModelStage = 'production',
    [string]$VisualModelRegistryRoot = '',
    [string]$ConfigPath = '',
    [switch]$SkipProductionReleaseCheck
)

$ErrorActionPreference = 'Stop'

$projectRoot = Resolve-Path (Join-Path $PSScriptRoot '..')
Set-Location $projectRoot

$env:PIP_DISABLE_PIP_VERSION_CHECK = '1'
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

function Invoke-ExternalRoiServiceComparison {
    param(
        [string]$ServiceUrl
    )

    if ([string]::IsNullOrWhiteSpace($ServiceUrl)) {
        return
    }

    Invoke-ExternalStep -StepName 'Run external ROI service comparison' -Command {
        $compareArgs = @(
            '.\scripts\compare_external_roi_service.py',
            '--service-url',
            $ServiceUrl
        )
        python @compareArgs
    }
}

function Invoke-PostgresqlRuntimeSmoke {
    if ([string]::IsNullOrWhiteSpace($ConfigPath) -and -not (Test-Path (Join-Path $projectRoot 'config\system.json'))) {
        return
    }

    $runtimeConfigPath = if (-not [string]::IsNullOrWhiteSpace($ConfigPath)) { $ConfigPath } else { Join-Path $projectRoot 'config\system.json' }
    if (-not (Test-Path $runtimeConfigPath)) {
        return
    }

    $runtimeConfig = Get-Content -Raw -Path $runtimeConfigPath | ConvertFrom-Json
    if (($runtimeConfig.database_backend | ForEach-Object { "$_" }) -ne 'postgresql') {
        return
    }

    $smokeArgs = @(
        '.\scripts\smoke_postgresql_runtime.py',
        '--database-url',
        $runtimeConfig.database_url,
        '--output-dir',
        (Join-Path $projectRoot 'logs\postgresql-runtime-smoke')
    )
    Invoke-ExternalStep -StepName 'Run PostgreSQL runtime smoke' -Command {
        python @smokeArgs
    }
}

Invoke-ExternalStep -StepName 'Install Python dependencies' -Command {
    python -m pip install -r requirements.txt
}
Invoke-ExternalStep -StepName 'Run backend tests' -Command {
    pytest -q
}

Push-Location (Join-Path $projectRoot 'frontend')
try {
    Invoke-ExternalStep -StepName 'Install frontend dependencies' -Command {
        npm ci
    }
    Invoke-ExternalStep -StepName 'Run frontend audit' -Command {
        npm audit --audit-level=moderate
    }
    Invoke-ExternalStep -StepName 'Run frontend lint' -Command {
        npm run lint
    }
    Invoke-ExternalStep -StepName 'Run frontend unit tests' -Command {
        npm run test:unit
    }
    Invoke-ExternalStep -StepName 'Build frontend' -Command {
        npm run build
    }
}
finally {
    Pop-Location
}

if (-not [string]::IsNullOrWhiteSpace($VisualModelPackageRoot)) {
    Invoke-ExternalStep -StepName 'Activate visual model package' -Command {
        $activationArgs = Get-VisualModelActivationArgs
        python @activationArgs
    }
}

Invoke-ExternalStep -StepName 'Run delivery preflight check' -Command {
    python .\scripts\preflight_check.py
}

Invoke-PostgresqlRuntimeSmoke

if (-not $SkipProductionReleaseCheck) {
    Invoke-ExternalRoiServiceComparison -ServiceUrl $env:ROI_RECOGNITION_SERVICE_URL
    Invoke-ExternalStep -StepName 'Run production release readiness check' -Command {
        $releaseCheckArgs = @(
            '.\scripts\verify_production_release.py'
            '--require-alarm-evidence'
            '--evidence-pack-dir',
            (Join-Path $projectRoot 'logs\production-release-evidence')
        )
        if (-not [string]::IsNullOrWhiteSpace($VisualModelRegistryRoot)) {
            $releaseCheckArgs += @('--registry-root', $VisualModelRegistryRoot)
        }
        if (-not [string]::IsNullOrWhiteSpace($ConfigPath)) {
            $releaseCheckArgs += @('--config', $ConfigPath)
        }
        python @releaseCheckArgs
    }
}

if ($IncludeOfflineBundle) {
    Invoke-ExternalStep -StepName 'Build offline release bundle' -Command {
        $offlineArgs = @()
        if (-not [string]::IsNullOrWhiteSpace($ConfigPath)) {
            $offlineArgs += @('-ConfigPath', $ConfigPath)
        }
        .\scripts\build_offline_release.ps1 @offlineArgs
    }
}
