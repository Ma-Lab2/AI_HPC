#requires -Version 5.1
Set-StrictMode -Version 2.0

$script:MeasureRepoRoot = Split-Path -Parent (Split-Path -Parent (Split-Path -Parent $PSScriptRoot))
$script:MeasureHarness = Join-Path $script:MeasureRepoRoot "scripts\hpc_wsl.ps1"
$script:MeasureSessionLib = Join-Path $script:MeasureRepoRoot "scripts\hpc_session_lib.ps1"
$script:MeasureResultsDir = Join-Path $script:MeasureRepoRoot "tests\connection_stability\results"
$script:MeasureStateDir = Join-Path $env:LOCALAPPDATA "AI_HPC"
$script:MeasureStabilityPath = Join-Path $script:MeasureStateDir "stability_run.json"

. $script:MeasureSessionLib

function Initialize-StabilityRun {
    if (-not (Test-Path -LiteralPath $script:MeasureStateDir)) {
        New-Item -ItemType Directory -Path $script:MeasureStateDir -Force | Out-Null
    }
    if (-not (Test-Path -LiteralPath $script:MeasureResultsDir)) {
        New-Item -ItemType Directory -Path $script:MeasureResultsDir -Force | Out-Null
    }
    Clear-HpcOtpTimingEvents
    $env:HPC_STABILITY_RUN = "1"
    @{ otp_popup_count = 0 } | ConvertTo-Json | Set-Content -LiteralPath $script:MeasureStabilityPath -Encoding UTF8
}

function Complete-StabilityRun {
    Remove-Item Env:HPC_STABILITY_RUN -ErrorAction SilentlyContinue
}

function Get-OtpPopupCount {
    if (-not (Test-Path -LiteralPath $script:MeasureStabilityPath)) {
        return 0
    }
    try {
        return [int]((Get-Content -LiteralPath $script:MeasureStabilityPath -Raw -Encoding UTF8 | ConvertFrom-Json).otp_popup_count)
    }
    catch {
        return 0
    }
}

function Invoke-HpcHarness {
    param(
        [Parameter(Mandatory = $true)][string]$Action,
        [Parameter(Mandatory = $true)][string]$Cluster,
        [hashtable]$Extra = @{}
    )
    $args = @{
        Action  = $Action
        Cluster = $Cluster
    }
    foreach ($key in $Extra.Keys) {
        $args[$key] = $Extra[$key]
    }
    $output = & $script:MeasureHarness @args 2>&1 | Out-String
    if ($LASTEXITCODE -ne 0) {
        throw "hpc_wsl.ps1 -Action $Action failed (exit $LASTEXITCODE):`n$output"
    }
    return $output
}

function Get-SessionHealthy {
    param([Parameter(Mandatory = $true)][string]$Cluster)
    $output = Invoke-HpcHarness -Action session-status -Cluster $Cluster
    $dataHealthy = $output -match "data=control:ok probe:ok healthy"
    $loginHealthy = $output -match "login=control:ok probe:ok healthy"
    return ($dataHealthy -and $loginHealthy)
}

function Wait-SessionHealthy {
    param(
        [Parameter(Mandatory = $true)][string]$Cluster,
        [int]$TimeoutSeconds = 30
    )
    $started = Get-Date
    while (((Get-Date) - $started).TotalSeconds -lt $TimeoutSeconds) {
        if (Get-SessionHealthy -Cluster $Cluster) {
            return [math]::Round(((Get-Date) - $started).TotalSeconds, 3)
        }
        Start-Sleep -Milliseconds 500
    }
    return -1
}

function Get-LatestO2Metrics {
    $events = @(Read-HpcOtpTimingEvents)
    $submitted = @($events | Where-Object { $_.event -eq "otp_submitted" })
    $feedback = @($events | Where-Object { $_.event -eq "otp_feedback" })
    $ready = @($events | Where-Object { $_.event -eq "host_ready" })

    $o2Seconds = 0.0
    $o2aSeconds = 0.0
    if ($ready.Count -gt 0) {
        $lastReady = $ready[-1]
        if ($lastReady.PSObject.Properties.Name -contains "o2_seconds") {
            $o2Seconds = [double]$lastReady.o2_seconds
        }
    }
    if ($submitted.Count -gt 0 -and $feedback.Count -gt 0) {
        $deltaMs = [int64]$feedback[-1].unix_ms - [int64]$submitted[-1].unix_ms
        $o2aSeconds = [math]::Max(0, $deltaMs / 1000.0)
    }
    return @{
        o2_seconds  = [math]::Round($o2Seconds, 3)
        o2a_seconds = [math]::Round($o2aSeconds, 3)
    }
}

function Write-StabilityReport {
    param([Parameter(Mandatory = $true)][hashtable]$Report)
    $timestamp = Get-Date -Format "yyyyMMdd_HHmmss"
    $scenario = [string]$Report.scenario
    $outPath = Join-Path $script:MeasureResultsDir ("{0}_{1}.json" -f $scenario, $timestamp)
    ($Report | ConvertTo-Json -Depth 6) | Set-Content -LiteralPath $outPath -Encoding UTF8
    Write-Host ""
    Write-Host ("Report: {0}" -f $outPath) -ForegroundColor Cyan
    if ($Report.pass) {
        Write-Host ("{0}: PASS" -f $scenario) -ForegroundColor Green
    }
    else {
        Write-Host ("{0}: FAIL" -f $scenario) -ForegroundColor Red
    }
    return $outPath
}

function Test-O2Thresholds {
    param([hashtable]$Metrics)
    $o2 = [double]$Metrics.o2_seconds
    $o2a = [double]$Metrics.o2a_seconds
    $o2Ok = ($o2 -eq 0) -or ($o2 -le 5)
    $o2aOk = ($o2a -eq 0) -or ($o2a -le 0.5)
    return ($o2Ok -and $o2aOk)
}

function Wait-OperatorStep {
    param([Parameter(Mandatory = $true)][string]$Message)
    Write-Host ""
    Write-Host $Message -ForegroundColor Yellow
    Read-Host "Press Enter when ready"
}
