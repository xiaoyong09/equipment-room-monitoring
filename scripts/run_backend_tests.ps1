[CmdletBinding()]
param(
    [Parameter(ValueFromRemainingArguments = $true)]
    [string[]]$PytestArgs
)

$ErrorActionPreference = "Stop"

$ScriptRoot = Split-Path -Parent $MyInvocation.MyCommand.Path
$ProjectRoot = Split-Path -Parent $ScriptRoot
$TempRoot = Join-Path $ProjectRoot ".pytest_tmp"
$PytestTempRoot = Join-Path $TempRoot "pytest"

New-Item -ItemType Directory -Force -Path $TempRoot | Out-Null
New-Item -ItemType Directory -Force -Path $PytestTempRoot | Out-Null

$env:TMP = $TempRoot
$env:TEMP = $TempRoot
$env:PYTEST_DEBUG_TEMPROOT = $PytestTempRoot
$env:PIP_DISABLE_PIP_VERSION_CHECK = "1"

if (-not $PytestArgs -or $PytestArgs.Count -eq 0) {
    $PytestArgs = @("-q")
}

Push-Location $ProjectRoot
try {
    & pytest @PytestArgs
    exit $LASTEXITCODE
}
finally {
    Pop-Location
}
