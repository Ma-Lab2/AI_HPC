#requires -Version 5.1
[CmdletBinding()]
param(
    [ValidateSet("wm1", "wmsk1", "wm2")]
    [string]$Cluster = "wm2",

    [ValidateSet("core", "full")]
    [string]$Phase = "core"
)

Set-StrictMode -Version 2.0
$ErrorActionPreference = "Stop"

$ScenarioDir = Join-Path $PSScriptRoot "scenarios"
$failures = @()

Write-Host "=== connection_stability matrix (phase=$Phase, cluster=$Cluster) ===" -ForegroundColor Green

$coreScenarios = @(
    @{ Id = "S1"; Script = "S1_campus_no_vpn.ps1"; ClusterArg = $true }
    @{ Id = "S2"; Script = "S2_campus_anycast_vpn.ps1"; ClusterArg = $true }
    @{ Id = "S5"; Script = "S5_vpn_hot_toggle.ps1"; ClusterArg = $true }
)
$fullScenarios = $coreScenarios + @(
    @{ Id = "S6"; Script = "S6_tri_cluster.ps1"; ClusterArg = $false }
)

$selected = if ($Phase -eq "full") { $fullScenarios } else { $coreScenarios }

foreach ($item in $selected) {
    $scriptPath = Join-Path $ScenarioDir $item.Script
    Write-Host ""
    Write-Host ("--- Running {0} ---" -f $item.Id) -ForegroundColor Cyan
    try {
        if ($item.ClusterArg -eq $false) {
            & $scriptPath
        }
        else {
            & $scriptPath -Cluster $Cluster
        }
        if ($LASTEXITCODE -ne 0) {
            $failures += $item.Id
        }
    }
    catch {
        Write-Host $_.Exception.Message -ForegroundColor Red
        $failures += $item.Id
    }
}

Write-Host ""
if ($failures.Count -eq 0) {
    Write-Host "All scenarios passed." -ForegroundColor Green
    exit 0
}

Write-Host ("Failed scenarios: {0}" -f ($failures -join ", ")) -ForegroundColor Red
exit 1
