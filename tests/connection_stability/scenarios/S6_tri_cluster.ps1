#requires -Version 5.1
[CmdletBinding()]
param(
    [int]$RecoveryTimeoutSeconds = 30
)

Set-StrictMode -Version 2.0
$ErrorActionPreference = "Stop"
. (Join-Path $PSScriptRoot "..\lib\measure.ps1")

$clusters = @("wm1", "wmsk1", "wm2")

Initialize-StabilityRun
try {
    Wait-OperatorStep -Message "S6 prep: Ensure all three clusters (wm1, wmsk1, wm2) are healthy. Press Enter to start."
    foreach ($cluster in $clusters) {
        Write-Host ("Ensuring session for {0}..." -f $cluster) -ForegroundColor Cyan
        Invoke-HpcHarness -Action ensure-session -Cluster $cluster
        if (-not (Get-SessionHealthy -Cluster $cluster)) {
            throw "Cluster $cluster is not healthy after ensure-session."
        }
    }
    Wait-OperatorStep -Message "S6: Toggle Anycast VPN with all three sessions active, then press Enter."
    foreach ($cluster in $clusters) {
        Invoke-HpcHarness -Action repair-routes -Cluster $cluster | Out-Null
    }

    $recoveries = @{}
    $allHealthy = $true
    foreach ($cluster in $clusters) {
        $recovery = Wait-SessionHealthy -Cluster $cluster -TimeoutSeconds $RecoveryTimeoutSeconds
        if ($recovery -lt 0) {
            Invoke-HpcHarness -Action ensure-session -Cluster $cluster
            $recovery = Wait-SessionHealthy -Cluster $cluster -TimeoutSeconds $RecoveryTimeoutSeconds
        }
        $recoveries[$cluster] = [math]::Max(0, $recovery)
        if (-not (Get-SessionHealthy -Cluster $cluster)) {
            $allHealthy = $false
        }
    }

    $maxRecovery = ($recoveries.Values | Measure-Object -Maximum).Maximum
    $report = @{
        scenario         = "S6"
        cluster          = "wm1,wmsk1,wm2"
        vpn_state        = "tri_cluster_hot_toggle"
        session_healthy  = $allHealthy
        recovery_seconds = $maxRecovery
        recoveries       = $recoveries
        o2_seconds       = 0
        o2a_seconds      = 0
        pass             = ($allHealthy -and ($maxRecovery -ge 0) -and ($maxRecovery -le $RecoveryTimeoutSeconds))
    }
    Write-StabilityReport -Report $report | Out-Null
    if (-not $report.pass) { exit 1 }
}
finally {
    Complete-StabilityRun
}
