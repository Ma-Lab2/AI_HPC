#requires -Version 5.1
[CmdletBinding()]
param(
    [Parameter(Mandatory = $true)]
    [ValidateSet("wm1", "wmsk1", "wm2")]
    [string]$Cluster,

    [int]$RecoveryTimeoutSeconds = 30
)

Set-StrictMode -Version 2.0
$ErrorActionPreference = "Stop"
. (Join-Path $PSScriptRoot "..\lib\measure.ps1")

Initialize-StabilityRun
try {
    Wait-OperatorStep -Message "S5 prep: Ensure VPN state is stable and session is healthy, then press Enter."
    Invoke-HpcHarness -Action connect -Cluster $Cluster
    if (-not (Get-SessionHealthy -Cluster $Cluster)) {
        throw "Session is not healthy before VPN toggle."
    }

    $popupBefore = Get-OtpPopupCount
    Wait-OperatorStep -Message "S5: Toggle Anycast VPN (ON<->OFF) while keeping campus WLAN, then press Enter."
    Invoke-HpcHarness -Action repair-routes -Cluster $Cluster | Out-Null
    $recovery = Wait-SessionHealthy -Cluster $Cluster -TimeoutSeconds $RecoveryTimeoutSeconds
    if ($recovery -lt 0) {
        Invoke-HpcHarness -Action ensure-session -Cluster $Cluster
        $recovery = Wait-SessionHealthy -Cluster $Cluster -TimeoutSeconds $RecoveryTimeoutSeconds
    }
    $popupAfter = Get-OtpPopupCount
    $newPopups = $popupAfter - $popupBefore
    $healthy = ($recovery -ge 0) -and (Get-SessionHealthy -Cluster $Cluster)
    $report = @{
        scenario         = "S5"
        cluster          = $Cluster
        vpn_state        = "hot_toggle"
        session_healthy  = $healthy
        otp_popup_count  = $newPopups
        recovery_seconds = [math]::Max(0, $recovery)
        o2_seconds       = 0
        o2a_seconds      = 0
        pass             = ($healthy -and ($newPopups -eq 0) -and ($recovery -ge 0) -and ($recovery -le $RecoveryTimeoutSeconds))
    }
    Write-StabilityReport -Report $report | Out-Null
    if (-not $report.pass) { exit 1 }
}
finally {
    Complete-StabilityRun
}
