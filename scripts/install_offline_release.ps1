param(
    [string]$TargetRoot = '',
    [string]$PythonExe = '',
    [string]$BootstrapUsername = '',
    [string]$BootstrapPassword = '',
    [string[]]$TrustedHost = @(),
    [string[]]$CorsOrigin = @(),
    [switch]$InPlace,
    [switch]$SkipDependencyInstall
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

function Get-NormalizedFullPath {
    param(
        [string]$Path
    )

    return [System.IO.Path]::GetFullPath($Path).TrimEnd(
        [System.IO.Path]::DirectorySeparatorChar,
        [System.IO.Path]::AltDirectorySeparatorChar
    )
}

function Test-SameOrChildPath {
    param(
        [string]$Candidate,
        [string]$Parent
    )

    $candidateFullPath = Get-NormalizedFullPath $Candidate
    $parentFullPath = Get-NormalizedFullPath $Parent
    if ($candidateFullPath.Equals($parentFullPath, [System.StringComparison]::OrdinalIgnoreCase)) {
        return $true
    }

    return $candidateFullPath.StartsWith(
        $parentFullPath + [System.IO.Path]::DirectorySeparatorChar,
        [System.StringComparison]::OrdinalIgnoreCase
    )
}

function Test-SourceCheckoutRoot {
    param(
        [string]$Path
    )

    if (-not (Test-Path -LiteralPath $Path -PathType Container)) {
        return $false
    }
    if (Test-Path -LiteralPath (Join-Path $Path '.git')) {
        return $true
    }

    $markers = @('main.py', 'backend', 'frontend', 'scripts', 'tests')
    foreach ($marker in $markers) {
        if (-not (Test-Path -LiteralPath (Join-Path $Path $marker))) {
            return $false
        }
    }
    return $true
}

function Assert-SafeTargetRoot {
    param(
        [string]$TargetRoot,
        [string]$BundleRoot
    )

    $resolvedTargetRoot = Get-NormalizedFullPath $TargetRoot
    $resolvedBundleRoot = Get-NormalizedFullPath $BundleRoot
    $pathParts = $resolvedTargetRoot -split '[\\/]'

    if ($pathParts -contains '.git') {
        throw "Unsafe target root points inside Git metadata: $resolvedTargetRoot"
    }
    if (Test-SameOrChildPath -Candidate $resolvedBundleRoot -Parent $resolvedTargetRoot) {
        throw "Unsafe target root must not be the bundle root or a parent of the bundle root: $resolvedTargetRoot"
    }
    if (Test-SourceCheckoutRoot $resolvedTargetRoot) {
        throw "Unsafe target root looks like a source checkout: $resolvedTargetRoot"
    }

    return $resolvedTargetRoot
}

function Get-ConfigProperty {
    param(
        [object]$ConfigObject,
        [string]$PropertyName,
        $DefaultValue = $null
    )

    if ($null -eq $ConfigObject) {
        return $DefaultValue
    }

    $property = $ConfigObject.PSObject.Properties[$PropertyName]
    if ($null -eq $property) {
        return $DefaultValue
    }

    return $property.Value
}

function Convert-SecureStringToPlainText {
    param(
        [Security.SecureString]$SecureString
    )

    if ($null -eq $SecureString) {
        return ''
    }

    $bstr = [Runtime.InteropServices.Marshal]::SecureStringToBSTR($SecureString)
    try {
        return [Runtime.InteropServices.Marshal]::PtrToStringBSTR($bstr)
    }
    finally {
        if ($bstr -ne [IntPtr]::Zero) {
            [Runtime.InteropServices.Marshal]::ZeroFreeBSTR($bstr)
        }
    }
}

function Resolve-BootstrapCredentials {
    param(
        [string]$ConfigPath,
        [string]$BootstrapUsername,
        [string]$BootstrapPassword
    )

    $resolvedUsername = if ([string]::IsNullOrWhiteSpace($BootstrapUsername)) { 'admin' } else { $BootstrapUsername }
    if (-not [string]::IsNullOrWhiteSpace($BootstrapPassword)) {
        return @{
            Username = $resolvedUsername
            Password = $BootstrapPassword
        }
    }

    if (-not (Test-Path -LiteralPath $ConfigPath)) {
        return @{
            Username = $resolvedUsername
            Password = $BootstrapPassword
        }
    }

    $config = Get-Content -LiteralPath $ConfigPath -Encoding UTF8 -Raw | ConvertFrom-Json
    $authEnabled = [bool](Get-ConfigProperty -ConfigObject $config -PropertyName 'auth_enabled' -DefaultValue $false)
    $authPasswordHash = [string](Get-ConfigProperty -ConfigObject $config -PropertyName 'auth_password_hash' -DefaultValue '')
    $sessionSecret = [string](Get-ConfigProperty -ConfigObject $config -PropertyName 'session_secret' -DefaultValue '')
    $passwordConfigured = -not [string]::IsNullOrWhiteSpace($authPasswordHash)
    $sessionConfigured = -not [string]::IsNullOrWhiteSpace($sessionSecret) -and $sessionSecret -ne 'change-this-session-secret-before-delivery'
    if (-not $authEnabled -or ($passwordConfigured -and $sessionConfigured)) {
        return @{
            Username = $resolvedUsername
            Password = $BootstrapPassword
        }
    }

    $defaultUsername = [string](Get-ConfigProperty -ConfigObject $config -PropertyName 'auth_username' -DefaultValue 'admin')
    if ([string]::IsNullOrWhiteSpace($defaultUsername)) {
        $defaultUsername = 'admin'
    }
    if ([string]::IsNullOrWhiteSpace($BootstrapUsername)) {
        $usernameInput = Read-Host "Admin username [$defaultUsername]"
        $resolvedUsername = if ([string]::IsNullOrWhiteSpace($usernameInput)) { $defaultUsername } else { $usernameInput }
    }
    else {
        $resolvedUsername = $BootstrapUsername
    }

    Write-Host 'Authentication is enabled. Please set the admin password for this runtime.'
    Write-Host 'If the console stops at "Admin password:", it is waiting for your input.'
    Write-Host 'The password input will not be echoed on screen. Type the password and press Enter.'
    Write-Host 'The bootstrap credentials file will be created after initialization completes: .\secrets\bootstrap-credentials.json'
    $securePassword = Read-Host 'Admin password' -AsSecureString
    $resolvedPassword = Convert-SecureStringToPlainText -SecureString $securePassword
    if ([string]::IsNullOrWhiteSpace($resolvedPassword)) {
        throw 'Admin password cannot be empty.'
    }

    return @{
        Username = $resolvedUsername
        Password = $resolvedPassword
    }
}

$bundleRoot = (Resolve-Path (Join-Path $PSScriptRoot '..')).Path

if ($InPlace) {
    $TargetRoot = $bundleRoot
}
elseif ([string]::IsNullOrWhiteSpace($TargetRoot)) {
    $TargetRoot = Join-Path $bundleRoot 'runtime'
}

if (-not $InPlace) {
    $TargetRoot = Assert-SafeTargetRoot -TargetRoot $TargetRoot -BundleRoot $bundleRoot
    New-Item -ItemType Directory -Path $TargetRoot -Force | Out-Null
    Get-ChildItem -LiteralPath $bundleRoot | Where-Object {
        -not ((Get-NormalizedFullPath $_.FullName).Equals($TargetRoot, [System.StringComparison]::OrdinalIgnoreCase))
    } | ForEach-Object {
        Copy-Item -LiteralPath $_.FullName -Destination $TargetRoot -Recurse -Force
    }
}

Set-Location $TargetRoot

$configPath = Join-Path $TargetRoot 'config\system.json'
$bootstrapCredentials = Resolve-BootstrapCredentials -ConfigPath $configPath -BootstrapUsername $BootstrapUsername -BootstrapPassword $BootstrapPassword
$BootstrapUsername = $bootstrapCredentials.Username
$BootstrapPassword = $bootstrapCredentials.Password

if ([string]::IsNullOrWhiteSpace($PythonExe)) {
    $bundledPython = Join-Path $TargetRoot 'python-runtime\python.exe'
    if (Test-Path -LiteralPath $bundledPython) {
        $PythonExe = $bundledPython
    }
    else {
        $pythonCommand = Get-Command python -ErrorAction SilentlyContinue
        if ($null -eq $pythonCommand) {
            throw "Python runtime was not found. Install package is missing .\\python-runtime\\python.exe and no system python is available."
        }
        $PythonExe = $pythonCommand.Source
    }
}

$RuntimePythonExe = ''
if (-not $SkipDependencyInstall) {
    Invoke-ExternalStep -StepName 'Create virtual environment' -Command {
        & $PythonExe -m venv .venv
    }
    Invoke-ExternalStep -StepName 'Install offline runtime dependencies' -Command {
        & .\.venv\Scripts\python.exe -m pip install --no-index --find-links .\wheelhouse -r .\requirements.txt
    }
    $RuntimePythonExe = '.\.venv\Scripts\python.exe'
}

if ([string]::IsNullOrWhiteSpace($RuntimePythonExe)) {
    $bundledRuntimePython = Join-Path $TargetRoot 'python-runtime\python.exe'
    if (Test-Path -LiteralPath $bundledRuntimePython) {
        $RuntimePythonExe = $bundledRuntimePython
    }
    else {
        $RuntimePythonExe = $PythonExe
    }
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
        & $RuntimePythonExe @bootstrapArgs
    }
    Write-Host 'Bootstrap credentials file created: .\secrets\bootstrap-credentials.json'
}
Invoke-ExternalStep -StepName 'Run offline runtime preflight check' -Command {
    & $RuntimePythonExe .\scripts\preflight_check.py
}
