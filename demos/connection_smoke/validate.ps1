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
$Harness = Join-Path $RepoRoot "scripts\hpc_wsl.ps1"
$ConfigPath = Join-Path $RepoRoot ("configs\hpc_ai_config.{0}.json" -f $Cluster)
$ResultsDir = Join-Path $SmokeRoot "results"
$LocalProbe = Join-Path $ResultsDir "probe_local.txt"
$RemoteProbe = "/tmp/ai_hpc_smoke_probe.txt"
$Downloaded = Join-Path $ResultsDir "probe_downloaded.txt"

if (-not (Test-Path -LiteralPath $ConfigPath)) {
    $example = Join-Path $RepoRoot ("configs\hpc_ai_config.{0}.example.json" -f $Cluster)
    throw "Config file not found: $ConfigPath (copy and edit $example)"
}
$Cfg = Get-Content -LiteralPath $ConfigPath -Encoding UTF8 | ConvertFrom-Json
$User = [string]$Cfg.user
if ([string]::IsNullOrWhiteSpace($User)) {
    throw "Config missing user: $ConfigPath"
}

$ClusterMeta = @{
    wm1 = @{ RemoteHome = "/gpfs/share/home/$User" }
    wmsk1 = @{ RemoteHome = "/gpfs/share/home/$User" }
    wm2 = @{ RemoteHome = "/lustre/home/$User" }
}

function Invoke-Harness {
    param(
        [Parameter(Mandatory = $true)][string]$HarnessAction,
        [hashtable]$Extra = @{}
    )
    $harnessArgs = @{
        Action  = $HarnessAction
        Cluster = $Cluster
    }
    foreach ($key in $Extra.Keys) {
        $harnessArgs[$key] = $Extra[$key]
    }
    $argPreview = ($harnessArgs.GetEnumerator() | ForEach-Object { "-$($_.Key) $($_.Value)" }) -join " "
    Write-Host ""
    Write-Host ("> .\scripts\hpc_wsl.ps1 {0}" -f $argPreview) -ForegroundColor Cyan
    $output = & $Harness @harnessArgs 2>&1 | Out-String
    if ($LASTEXITCODE -ne 0) {
        throw "hpc_wsl.ps1 -Action $HarnessAction failed with exit code $LASTEXITCODE`n$output"
    }
    return $output
}

if (-not (Test-Path -LiteralPath $ResultsDir)) {
    New-Item -ItemType Directory -Path $ResultsDir -Force | Out-Null
}

$token = "ai_hpc_smoke_{0}_{1}" -f $Cluster, (Get-Date -Format "yyyyMMddHHmmss")
Set-Content -LiteralPath $LocalProbe -Value $token -Encoding UTF8 -NoNewline

Write-Host "=== connection_smoke ($Cluster) ===" -ForegroundColor Green

Invoke-Harness -HarnessAction ensure-session
Invoke-Harness -HarnessAction session-status

Invoke-Harness -HarnessAction upload -Extra @{
    LocalPath  = $LocalProbe
    RemotePath = $RemoteProbe
    HostRole   = "Data"
}

$runOutput = Invoke-Harness -HarnessAction run -Extra @{
    HostRole      = "Data"
    RemoteCommand = "cat $RemoteProbe && echo __hpc_smoke_ok__"
}
if ($runOutput -notmatch [regex]::Escape($token) -or $runOutput -notmatch "__hpc_smoke_ok__") {
    throw "Remote echo did not return expected probe token."
}

if (Test-Path -LiteralPath $Downloaded) {
    Remove-Item -LiteralPath $Downloaded -Force
}
Invoke-Harness -HarnessAction download -Extra @{
    RemotePath = $RemoteProbe
    LocalPath  = $Downloaded
    HostRole   = "Data"
}
$downloadedText = Get-Content -LiteralPath $Downloaded -Raw -Encoding UTF8
if ($downloadedText -notmatch [regex]::Escape($token)) {
    throw "Downloaded probe file content mismatch."
}

Invoke-Harness -HarnessAction run -Extra @{
    HostRole      = "Data"
    RemoteCommand = "rm -f $RemoteProbe"
}

Write-Host ""
Write-Host "connection_smoke OK for cluster $Cluster" -ForegroundColor Green
