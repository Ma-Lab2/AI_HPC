#requires -Version 5.1
Set-StrictMode -Version 2.0

$script:MeasureRepoRoot = Split-Path -Parent (Split-Path -Parent (Split-Path -Parent $PSScriptRoot))
$script:MeasureResultsDir = Join-Path $script:MeasureRepoRoot "tests\connection_stability\results"
$script:MeasureWslTimingPath = "~/.local/share/AI_HPC/otp_timing.json"

function Quote-Bash {
    param([Parameter(Mandatory = $true)][string]$Value)
    $sq = [string][char]39
    $dq = [string][char]34
    $replacement = $sq + $dq + $sq + $dq + $sq
    return $sq + $Value.Replace($sq, $replacement) + $sq
}

function Convert-ToWslPath {
    param([Parameter(Mandatory = $true)][string]$WindowsPath)
    if ($WindowsPath -match "^/mnt/[a-z]/") {
        return $WindowsPath
    }
    $fullPath = [IO.Path]::GetFullPath($WindowsPath)
    if ($fullPath -notmatch "^([A-Za-z]):\\(.*)$") {
        throw "Only drive-letter Windows paths are supported for WSL conversion: $WindowsPath"
    }
    $drive = $Matches[1].ToLowerInvariant()
    $relative = $Matches[2].Replace("\", "/")
    return "/mnt/$drive/$relative"
}

function Resolve-WslRepoRoot {
    if (-not [string]::IsNullOrWhiteSpace($env:AI_HPC_ROOT)) {
        return $env:AI_HPC_ROOT
    }
    $wslPath = wsl.exe -- wslpath -u $script:MeasureRepoRoot 2>$null
    if ($LASTEXITCODE -eq 0 -and -not [string]::IsNullOrWhiteSpace($wslPath)) {
        return $wslPath.Trim()
    }
    throw "Set AI_HPC_ROOT to the WSL path of this repo, or run from a WSL-accessible Windows checkout."
}

function Initialize-StabilityRun {
    if (-not (Test-Path -LiteralPath $script:MeasureResultsDir)) {
        New-Item -ItemType Directory -Path $script:MeasureResultsDir -Force | Out-Null
    }
    wsl.exe -- bash -lc ("rm -f " + $script:MeasureWslTimingPath) | Out-Null
}

function Complete-StabilityRun {
}

function Invoke-HpcHarness {
    param(
        [Parameter(Mandatory = $true)][string]$Action,
        [Parameter(Mandatory = $true)][string]$Cluster,
        [hashtable]$Extra = @{}
    )
    $root = Resolve-WslRepoRoot
    $parts = @(
        "cd", (Quote-Bash $root), "&&",
        "./scripts/hpc.sh",
        "--cluster", (Quote-Bash $Cluster),
        "--action", (Quote-Bash $Action)
    )
    foreach ($key in ($Extra.Keys | Sort-Object)) {
        $value = [string]$Extra[$key]
        if ([string]::IsNullOrWhiteSpace($value)) {
            continue
        }
        if ($key -eq "local_path") {
            $value = Convert-ToWslPath -WindowsPath $value
        }
        $flag = "--{0}" -f ($key -replace '_', '-')
        $parts += $flag
        $parts += (Quote-Bash $value)
    }
    $command = ($parts -join " ")
    Write-Host ("+ wsl bash -lc {0}" -f $command) -ForegroundColor DarkGray
    $output = wsl.exe -- bash -lc $command 2>&1 | Out-String
    if ($LASTEXITCODE -ne 0) {
        throw "hpc.sh --action $Action failed (exit $LASTEXITCODE):`n$output"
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

function Read-WslOtpTimingEvents {
    $raw = wsl.exe -- bash -lc ("cat " + $script:MeasureWslTimingPath + " 2>/dev/null || true") 2>$null
    if ([string]::IsNullOrWhiteSpace($raw)) {
        return @()
    }
    try {
        $parsed = $raw | ConvertFrom-Json
        if ($parsed -is [System.Array]) {
            return @($parsed)
        }
        if ($parsed.events) {
            return @($parsed.events)
        }
        return @($parsed)
    }
    catch {
        return @()
    }
}

function Get-LatestO2Metrics {
    $events = @(Read-WslOtpTimingEvents)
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
