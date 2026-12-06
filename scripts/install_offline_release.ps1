param(
    [string]$TargetRoot = '',
    [string]$PythonExe = '',
    [string]$BootstrapUsername = '',
    [string]$BootstrapPassword = '',
    [string[]]$TrustedHost = @(),
    [string[]]$CorsOrigin = @(),
    [switch]$InPlace,
    [switch]$SkipDependencyInstall,
    [switch]$AllowReadinessWarnings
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

function Write-StepBanner {
    param(
        [int]$StepNumber,
        [int]$TotalSteps,
        [string]$Message
    )

    Write-Host ''
    Write-Host ("[{0}/{1}] {2}" -f $StepNumber, $TotalSteps, $Message)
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
        $usernameInput = Read-Host "管理员账号 [$defaultUsername]"
        $resolvedUsername = if ([string]::IsNullOrWhiteSpace($usernameInput)) { $defaultUsername } else { $usernameInput }
    }
    else {
        $resolvedUsername = $BootstrapUsername
    }

    Write-Host '已启用登录认证，请为当前运行环境设置管理员密码。'
    Write-Host '如果控制台停在“管理员密码”输入提示处，说明脚本正在等待输入。'
    Write-Host '输入密码时屏幕不会回显字符，输入完成后按回车即可。'
    Write-Host '初始化完成后会生成凭据文件：.\secrets\bootstrap-credentials.json'
    $securePassword = Read-Host '管理员密码' -AsSecureString
    $resolvedPassword = Convert-SecureStringToPlainText -SecureString $securePassword
    if ([string]::IsNullOrWhiteSpace($resolvedPassword)) {
        throw '管理员密码不能为空。'
    }

    return @{
        Username = $resolvedUsername
        Password = $resolvedPassword
    }
}

function Test-InstallOnlyReadinessIssue {
    param(
        [object]$Issue
    )

    $check = [string](Get-ConfigProperty -ConfigObject $Issue -PropertyName 'check' -DefaultValue '')
    return $check -eq 'fire_smoke_runtime_ready'
}

function Write-InstallOnlyReadinessWarning {
    param(
        [object[]]$Issues
    )

    Write-Warning 'Offline runtime initialization completed, but optional fire/smoke runtime readiness still needs operator action.'
    foreach ($issue in $Issues) {
        $message = [string](Get-ConfigProperty -ConfigObject $issue -PropertyName 'message' -DefaultValue '')
        if (-not [string]::IsNullOrWhiteSpace($message)) {
            Write-Warning $message
        }
    }
    Write-Warning 'Option 1: import and activate a fire/smoke model with scripts\register_visual_model_package.py, then run scripts\preflight_check.py again.'
    Write-Warning 'Option 2: disable fire/smoke detect types on cameras that are not part of this site test.'
}

function Invoke-OfflineRuntimePreflight {
    param(
        [string]$RuntimePythonExe,
        [switch]$AllowReadinessWarnings
    )

    $preflightOutputLines = & $RuntimePythonExe .\scripts\preflight_check.py 2>&1
    $preflightExitCode = $LASTEXITCODE
    $preflightOutput = ($preflightOutputLines | ForEach-Object { "$_" }) -join [Environment]::NewLine

    if ($preflightExitCode -eq 0) {
        if (-not [string]::IsNullOrWhiteSpace($preflightOutput)) {
            Write-Host $preflightOutput
        }
        return
    }

    if (-not $AllowReadinessWarnings) {
        if (-not [string]::IsNullOrWhiteSpace($preflightOutput)) {
            Write-Host $preflightOutput
        }
        throw "Run offline runtime preflight check failed with exit code $preflightExitCode."
    }

    try {
        $readiness = $preflightOutput | ConvertFrom-Json
    }
    catch {
        if (-not [string]::IsNullOrWhiteSpace($preflightOutput)) {
            Write-Host $preflightOutput
        }
        throw "Run offline runtime preflight check failed with exit code $preflightExitCode and did not return parseable JSON."
    }

    $rawIssues = Get-ConfigProperty -ConfigObject $readiness -PropertyName 'issues' -DefaultValue @()
    $issues = @($rawIssues | Where-Object { $null -ne $_ })
    $blockingIssues = @($issues | Where-Object { -not (Test-InstallOnlyReadinessIssue -Issue $_) })
    if ($issues.Count -gt 0 -and $blockingIssues.Count -eq 0) {
        Write-InstallOnlyReadinessWarning -Issues $issues
        $global:LASTEXITCODE = 0
        return
    }

    if (-not [string]::IsNullOrWhiteSpace($preflightOutput)) {
        Write-Host $preflightOutput
    }
    throw "Run offline runtime preflight check failed with exit code $preflightExitCode."
}

$bundleRoot = (Resolve-Path (Join-Path $PSScriptRoot '..')).Path

if ($InPlace) {
    $TargetRoot = $bundleRoot
}
elseif ([string]::IsNullOrWhiteSpace($TargetRoot)) {
    $TargetRoot = Join-Path $bundleRoot 'runtime'
}

if (-not $InPlace) {
    Write-StepBanner -StepNumber 1 -TotalSteps 6 -Message 'Prepare offline runtime files'
    $TargetRoot = Assert-SafeTargetRoot -TargetRoot $TargetRoot -BundleRoot $bundleRoot
    New-Item -ItemType Directory -Path $TargetRoot -Force | Out-Null
    Get-ChildItem -LiteralPath $bundleRoot | Where-Object {
        -not ((Get-NormalizedFullPath $_.FullName).Equals($TargetRoot, [System.StringComparison]::OrdinalIgnoreCase))
    } | ForEach-Object {
        Copy-Item -LiteralPath $_.FullName -Destination $TargetRoot -Recurse -Force
    }
}
else {
    Write-StepBanner -StepNumber 1 -TotalSteps 6 -Message 'Prepare offline runtime files'
    Write-Host 'Installing directly into the current bundle location.'
}

Set-Location $TargetRoot

$configPath = Join-Path $TargetRoot 'config\system.json'
$null = Write-StepBanner -StepNumber 2 -TotalSteps 6 -Message 'Resolve bootstrap credentials'
$bootstrapCredentials = Resolve-BootstrapCredentials -ConfigPath $configPath -BootstrapUsername $BootstrapUsername -BootstrapPassword $BootstrapPassword
$BootstrapUsername = $bootstrapCredentials.Username
$BootstrapPassword = $bootstrapCredentials.Password

$null = Write-StepBanner -StepNumber 3 -TotalSteps 6 -Message 'Resolve Python runtime'
if ([string]::IsNullOrWhiteSpace($PythonExe)) {
    $bundledPython = Join-Path $TargetRoot 'python-runtime\python.exe'
    if (Test-Path -LiteralPath $bundledPython) {
        $PythonExe = $bundledPython
        Write-Host "Using bundled Python runtime: $PythonExe"
    }
    else {
        $pythonCommand = Get-Command python -ErrorAction SilentlyContinue
        if ($null -eq $pythonCommand) {
            throw "Python runtime was not found. Install package is missing .\\python-runtime\\python.exe and no system python is available."
        }
        $PythonExe = $pythonCommand.Source
        Write-Host "Using system Python runtime: $PythonExe"
    }
}

$RuntimePythonExe = ''
if (-not $SkipDependencyInstall) {
    Write-StepBanner -StepNumber 4 -TotalSteps 6 -Message 'Install offline runtime dependencies'
    Invoke-ExternalStep -StepName 'Create virtual environment' -Command {
        & $PythonExe -m venv .venv
    }
    Invoke-ExternalStep -StepName 'Install offline runtime dependencies' -Command {
        & .\.venv\Scripts\python.exe -m pip install --no-index --find-links .\wheelhouse -r .\requirements.txt
    }
    $RuntimePythonExe = '.\.venv\Scripts\python.exe'
}
else {
    Write-StepBanner -StepNumber 4 -TotalSteps 6 -Message 'Install offline runtime dependencies'
    Write-Host 'Skipping dependency installation because -SkipDependencyInstall was provided.'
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
    Write-StepBanner -StepNumber 5 -TotalSteps 6 -Message 'Bootstrap offline runtime security'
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
    foreach ($trustedHost in $TrustedHost) {
        if (-not [string]::IsNullOrWhiteSpace($trustedHost)) {
            $bootstrapArgs += @('--trusted-host', $trustedHost)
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
    Write-Host '已生成凭据文件：.\secrets\bootstrap-credentials.json'
}
else {
    Write-StepBanner -StepNumber 5 -TotalSteps 6 -Message 'Bootstrap offline runtime security'
    Write-Host 'Skipping bootstrap security because no password was provided and the runtime is already initialized.'
}

Write-StepBanner -StepNumber 6 -TotalSteps 6 -Message 'Run offline runtime preflight check'
Invoke-OfflineRuntimePreflight -RuntimePythonExe $RuntimePythonExe -AllowReadinessWarnings:$AllowReadinessWarnings
