#requires -Version 5.1
<#
.SYNOPSIS
  Pure connection smoke test (no Slurm).

  ensure-session -> upload probe file -> run echo -> download -> verify
#>
[CmdletBinding()]
param(
    [Parameter(Mandatory = $true)]
    [ValidateSet("wm1", "wmsk1", "wm2")]
    [string]$Cluster
)

Set-StrictMode -Version 2.0
$ErrorActionPreference = "Stop"

$SmokeRoot = $PSScriptRoot
$RepoRoot = Split-Path -Parent (Split-Path -Parent $SmokeRoot)
$ConfigPath = Join-Path $RepoRoot ("configs\hpc_ai_config.{0}.json" -f $Cluster)
$ResultsDir = Join-Path $SmokeRoot "results"
$LocalProbe = Join-Path $ResultsDir "probe_local.txt"
$RemoteProbe = "/tmp/ai_hpc_smoke_probe.txt"
$Downloaded = Join-Path $ResultsDir "probe_downloaded.txt"

. (Join-Path $RepoRoot "tests\connection_stability\lib\measure.ps1")

if (-not (Test-Path -LiteralPath $ConfigPath)) {
    $example = Join-Path $RepoRoot ("configs\hpc_ai_config.{0}.example.json" -f $Cluster)
    throw "Config file not found: $ConfigPath (copy and edit $example)"
}
$Cfg = Get-Content -LiteralPath $ConfigPath -Encoding UTF8 | ConvertFrom-Json
$User = [string]$Cfg.user
if ([string]::IsNullOrWhiteSpace($User)) {
    throw "Config missing user: $ConfigPath"
}

if (-not (Test-Path -LiteralPath $ResultsDir)) {
    New-Item -ItemType Directory -Path $ResultsDir -Force | Out-Null
}

$token = "ai_hpc_smoke_{0}_{1}" -f $Cluster, (Get-Date -Format "yyyyMMddHHmmss")
Set-Content -LiteralPath $LocalProbe -Value $token -Encoding UTF8 -NoNewline

Write-Host "=== connection_smoke ($Cluster) ===" -ForegroundColor Green

Invoke-HpcHarness -Action ensure-session -Cluster $Cluster
Invoke-HpcHarness -Action session-status -Cluster $Cluster

Invoke-HpcHarness -Action upload -Cluster $Cluster -Extra @{
    local_path  = $LocalProbe
    remote_path = $RemoteProbe
    host_role   = "Data"
}

$runOutput = Invoke-HpcHarness -Action run -Cluster $Cluster -Extra @{
    host_role      = "Data"
    remote_command = "cat $RemoteProbe && echo __hpc_smoke_ok__"
}
if ($runOutput -notmatch [regex]::Escape($token) -or $runOutput -notmatch "__hpc_smoke_ok__") {
    throw "Remote echo did not return expected probe token."
}

if (Test-Path -LiteralPath $Downloaded) {
    Remove-Item -LiteralPath $Downloaded -Force
}
Invoke-HpcHarness -Action download -Cluster $Cluster -Extra @{
    remote_path = $RemoteProbe
    local_path  = $Downloaded
    host_role   = "Data"
}
$downloadedText = Get-Content -LiteralPath $Downloaded -Raw -Encoding UTF8
if ($downloadedText -notmatch [regex]::Escape($token)) {
    throw "Downloaded probe file content mismatch."
}

Invoke-HpcHarness -Action run -Cluster $Cluster -Extra @{
    host_role      = "Data"
    remote_command = "rm -f $RemoteProbe"
}

Write-Host ""
Write-Host "connection_smoke OK for cluster $Cluster" -ForegroundColor Green
