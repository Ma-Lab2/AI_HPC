#requires -Version 5.1
# Run elevated (UAC) to repair HPC host routes using SSH-banner readiness.
# Staged under %LOCALAPPDATA%\AI_HPC\elevated_repair before UAC; do not read the repo via UNC.
param(
    [string]$Config,

    [ValidateSet("wm1", "wmsk1", "wm2")]
    [string]$Cluster,

    [switch]$Persistent
)

$ErrorActionPreference = "Stop"
$ScriptDir = $PSScriptRoot
if ([string]::IsNullOrWhiteSpace($ScriptDir)) {
    $ScriptDir = Split-Path -Parent $MyInvocation.MyCommand.Path
}
$RepoRoot = Split-Path -Parent $ScriptDir
if ([string]::IsNullOrWhiteSpace($Config)) {
    if ([string]::IsNullOrWhiteSpace($Cluster)) {
        Write-Error "Pass -Config or -Cluster wm1|wmsk1|wm2."
        exit 1
    }
    $Config = Join-Path $RepoRoot ("configs\hpc_ai_config.{0}.json" -f $Cluster)
}

$isAdmin = ([Security.Principal.WindowsPrincipal][Security.Principal.WindowsIdentity]::GetCurrent()).IsInRole(
    [Security.Principal.WindowsBuiltInRole]::Administrator)
if (-not $isAdmin) {
    Write-Error "This script must run as Administrator."
    exit 1
}

. (Join-Path $ScriptDir "hpc_route_lib.ps1")
Initialize-HpcRouteLib -ConfigPath $Config

$repair = Repair-HpcNetworkPath -Persistent:$Persistent
if ($repair.Success) {
    Write-Host "Elevated route repair succeeded ($($repair.Action))."
    exit 0
}

Write-Host "Elevated route repair failed." -ForegroundColor Red
Show-HpcNetworkDiagnostics -RepairResult $repair
exit 1
