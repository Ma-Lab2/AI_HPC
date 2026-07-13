#requires -Version 5.1
[CmdletBinding()]
param(
    [Parameter(Mandatory = $true)]
    [ValidateSet("wm1", "wmsk1", "wm2")]
    [string]$Cluster
)

Set-StrictMode -Version 2.0
$ErrorActionPreference = "Stop"
. (Join-Path $PSScriptRoot "..\lib\measure.ps1")

Initialize-StabilityRun
try {
    Wait-OperatorStep -Message "S1: Ensure campus WLAN is active and Anycast VPN is OFF, then press Enter."
    Invoke-HpcHarness -Action connect -Cluster $Cluster
    $healthy = Get-SessionHealthy -Cluster $Cluster
    $metrics = Get-LatestO2Metrics
    $report = @{
        scenario         = "S1"
        cluster          = $Cluster
        vpn_state        = "campus_wlan_no_anycast"
        session_healthy  = $healthy
        otp_popup_count  = Get-OtpPopupCount
        recovery_seconds = 0
        o2_seconds       = $metrics.o2_seconds
        o2a_seconds      = $metrics.o2a_seconds
        pass             = ($healthy -and (Test-O2Thresholds -Metrics $metrics))
    }
    Write-StabilityReport -Report $report | Out-Null
    if (-not $report.pass) { exit 1 }
}
finally {
    Complete-StabilityRun
}
