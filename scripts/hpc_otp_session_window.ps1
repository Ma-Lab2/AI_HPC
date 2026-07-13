#requires -Version 5.1
<#
.SYNOPSIS
  Visible popup window for HPC OTP entry.

  Uses locally saved portal password (DPAPI). OTP is entered once per host in
  this same window. The window closes automatically after both hosts pass
  ControlMaster and remote probe checks.
#>
[CmdletBinding()]
param(
    [string]$Config,

    [ValidateSet("wm1", "wmsk1", "wm2")]
    [string]$Cluster
)

Set-StrictMode -Version 2.0
$ErrorActionPreference = "Stop"
# Keep popup output ASCII-safe on Chinese Windows consoles (CP936).
try {
    [Console]::OutputEncoding = [System.Text.Encoding]::GetEncoding(936)
    $OutputEncoding = [Console]::OutputEncoding
} catch {
}

$ScriptDir = $PSScriptRoot
if ([string]::IsNullOrWhiteSpace($ScriptDir)) {
    $ScriptDir = Split-Path -Parent $MyInvocation.MyCommand.Path
}
if ([string]::IsNullOrWhiteSpace($ScriptDir)) {
    throw "Could not resolve script directory for hpc_otp_session_window.ps1"
}

$RepoRoot = Split-Path -Parent $ScriptDir
if ([string]::IsNullOrWhiteSpace($Config)) {
    if ([string]::IsNullOrWhiteSpace($Cluster)) {
        throw "Pass -Config or -Cluster wm1|wmsk1|wm2."
    }
    $Config = Join-Path $RepoRoot ("configs\hpc_ai_config.{0}.json" -f $Cluster)
}
$SessionLib = Join-Path $ScriptDir "hpc_session_lib.ps1"
$RouteLib = Join-Path $ScriptDir "hpc_route_lib.ps1"

Set-Location $RepoRoot
. $SessionLib
. $RouteLib
Initialize-HpcSessionLib -ConfigPath $Config -ScriptsRoot $ScriptDir
Initialize-HpcRouteLib -ConfigPath $Config

function Format-HostStatus {
    param(
        [Parameter(Mandatory = $true)][bool]$Ready,
        [Parameter(Mandatory = $true)][bool]$Control,
        [Parameter(Mandatory = $true)][bool]$Probe
    )
    if ($Ready) {
        return "connected (control + probe ok)"
    }
    if ($Control -and -not $Probe) {
        return "stale (control ok, probe failed)"
    }
    if (-not $Control -and $Probe) {
        return "inconsistent (probe ok, control missing)"
    }
    return "not connected"
}

function Show-SessionStatus {
    param($Status)
    $dataInfo = Get-HpcHostSessionInfo -HostRole Data
    $loginInfo = Get-HpcHostSessionInfo -HostRole Login
    Write-Host ""
    Write-Host "Current session status:" -ForegroundColor Cyan
    Write-Host ("  {0} : {1}" -f $dataInfo.HostName, (Format-HostStatus -Ready $Status.Data -Control $Status.DataControl -Probe $Status.DataProbe))
    Write-Host ("  {0} : {1}" -f $loginInfo.HostName, (Format-HostStatus -Ready $Status.Login -Control $Status.LoginControl -Probe $Status.LoginProbe))
    Write-Host ""
}

function Test-HpcPathFailureMessage {
    param([Parameter(Mandatory = $true)][string]$Message)
    return ($Message -match '(?i)Connection reset|kex_exchange|banner exchange|Connection timed out|Network is unreachable|No route to host|Connection refused|Could not resolve|Interactive SSH setup failed|exit code 255')
}

function Connect-HpcHostWithRetry {
    param(
        [Parameter(Mandatory = $true)]
        [ValidateSet("Data", "Login")]
        [string]$HostRole,
        [Parameter(Mandatory = $true)]
        [int]$StepNumber
    )

    $info = Get-HpcHostSessionInfo -HostRole $HostRole
    $label = $info.HostName
    $maxAttempts = 3

    for ($attempt = 1; $attempt -le $maxAttempts; $attempt++) {
        Write-Host ""
        Write-Host ("=== OTP step {0}/2: {1} (attempt {2}/{3}) ===" -f $StepNumber, $label, $attempt, $maxAttempts) -ForegroundColor Yellow
        Write-Host ""

        try {
            Connect-HpcSessionHost -HostRole $HostRole
            Write-Host ("Step {0}/2 complete: {1} is ready." -f $StepNumber, $label) -ForegroundColor Green
            return
        }
        catch {
            $msg = [string]$_.Exception.Message
            Write-Host ""
            Write-Host ("Connection to {0} failed: {1}" -f $label, $msg) -ForegroundColor Red
            Remove-StaleControlSocket -Spec $info.Spec -HostName $info.HostName

            $isPathFailure = Test-HpcPathFailureMessage -Message $msg
            if ($isPathFailure) {
                Write-Host "This looks like a network/VPN path problem (SSH did not reach OTP)." -ForegroundColor Yellow
                Write-Host "Repairing HPC network path before retry..."
                [void](Ensure-HpcNetworkPath -AllowElevation -ConfigPath $Config)
            }
            else {
                Write-Host "The password or OTP may have been accepted, but the follow-up remote probe did not pass."
                Write-Host "Wait for a fresh 6-digit OTP if the previous code may have expired."
                Write-Host "When SSH asks for 'Verification code:', type the new OTP and press Enter."
            }

            if ($attempt -ge $maxAttempts) {
                throw ("Failed to connect {0} after {1} attempts: {2}" -f $label, $maxAttempts, $msg)
            }
            Write-Host ("Retrying {0} ({1}/{2})..." -f $label, ($attempt + 1), $maxAttempts) -ForegroundColor Yellow
        }
    }
}

Write-Host ""
Write-Host "=== HPC OTP Session ===" -ForegroundColor Cyan
Write-Host ""
Show-HpcPasswordStatus
Write-Host ""
Write-Host "Password: automatic from local saved credentials (retries if server asks again)."
Write-Host ("OTP: enter once for {0}, then once for {1}." -f `
    (Get-HpcHostSessionInfo -HostRole Data).HostName, (Get-HpcHostSessionInfo -HostRole Login).HostName)
Write-Host "Look for SSH prompt 'Verification code:' in this window."
Write-Host ""

if (-not (Ensure-HpcNetworkPath -AllowElevation -ConfigPath $Config)) {
    Write-Host ""
    Write-Host "Network path to HPC is not reachable (SSH banner failed)." -ForegroundColor Red
    Write-Host "Close this window and run: .\scripts\hpc_wsl.ps1 -Action repair-routes-elevated" -ForegroundColor Red
    exit 2
}

# Fast sequential path: avoid re-probing both hosts between OTP steps.
$dataReady = Test-HpcHostSessionReady -HostRole Data
$loginReady = Test-HpcHostSessionReady -HostRole Login

if (-not $dataReady) {
    Connect-HpcHostWithRetry -HostRole Data -StepNumber 1
    $dataReady = $true
}

if (-not $loginReady) {
    Connect-HpcHostWithRetry -HostRole Login -StepNumber 2
    $loginReady = $true
}

Write-Host ""
Write-Host ("Both {0} and {1} are ready." -f `
    (Get-HpcHostSessionInfo -HostRole Data).HostName,
    (Get-HpcHostSessionInfo -HostRole Login).HostName) -ForegroundColor Green
Write-Host "Closing..." -ForegroundColor Green
Start-Sleep -Milliseconds 300
exit 0
