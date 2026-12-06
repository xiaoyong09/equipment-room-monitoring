param(
    [string]$BaseUrl = 'http://127.0.0.1:8000',
    [int]$TimeoutSeconds = 120,
    [int]$IntervalSeconds = 2
)

$ErrorActionPreference = 'Stop'
[Console]::InputEncoding = [System.Text.Encoding]::UTF8
[Console]::OutputEncoding = [System.Text.Encoding]::UTF8
$OutputEncoding = [Console]::OutputEncoding
$env:PYTHONIOENCODING = 'utf-8'

if ($IntervalSeconds -lt 1) {
    throw 'IntervalSeconds must be at least 1.'
}

$readyUrl = ($BaseUrl.TrimEnd('/')) + '/api/health/ready'
$deadline = (Get-Date).AddSeconds($TimeoutSeconds)
$lastResponse = $null
$lastError = ''

while ((Get-Date) -lt $deadline) {
    try {
        $lastResponse = Invoke-RestMethod -Uri $readyUrl -TimeoutSec 5
        if ($lastResponse.ready) {
            $lastResponse | ConvertTo-Json -Depth 6
            exit 0
        }
    }
    catch {
        $lastError = $_.Exception.Message
    }

    Start-Sleep -Seconds $IntervalSeconds
}

if ($null -ne $lastResponse) {
    $lastResponse | ConvertTo-Json -Depth 6
    throw "Runtime did not become ready within $TimeoutSeconds seconds: $readyUrl"
}

if (-not [string]::IsNullOrWhiteSpace($lastError)) {
    throw "Runtime did not become ready within $TimeoutSeconds seconds: $readyUrl`nLast error: $lastError"
}

throw "Runtime did not become ready within $TimeoutSeconds seconds: $readyUrl"
