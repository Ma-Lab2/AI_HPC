#requires -Version 5.1
[CmdletBinding()]
param(
    [Parameter(Mandatory = $true)]
    [ValidateSet(
        "set-password",
        "password-status",
        "clear-password",
        "repair-routes",
        "repair-routes-elevated"
    )]
    [string]$Action,

    [ValidateSet("wm1", "wmsk1", "wm2")]
    [string]$Cluster,

    [string]$Config = ""
)

Set-StrictMode -Version 2.0
$ErrorActionPreference = "Stop"

$PasswordOnlyActions = @("set-password", "password-status", "clear-password")
$RouteActions = @("repair-routes", "repair-routes-elevated")

$RepoRoot = Split-Path -Parent $PSScriptRoot
$PasswordStoreLib = Join-Path $PSScriptRoot "hpc_password_store.ps1"

function Get-ConfigProperty {
    param(
        [Parameter(Mandatory = $true)]$Object,
        [Parameter(Mandatory = $true)][string]$Name,
        $Default = $null
    )
    if ($Object.PSObject.Properties.Name -contains $Name) {
        return $Object.$Name
    }
    return $Default
}

if ($PasswordOnlyActions -contains $Action) {
    . $PasswordStoreLib
}

if ($RouteActions -contains $Action) {
    if ([string]::IsNullOrWhiteSpace($Cluster)) {
        throw "Action '$Action' requires -Cluster wm1|wmsk1|wm2."
    }
    if ([string]::IsNullOrWhiteSpace($Config)) {
        $Config = Join-Path $RepoRoot ("configs\hpc_ai_config.{0}.json" -f $Cluster)
    }
    if (-not (Test-Path -LiteralPath $Config)) {
        $example = Join-Path $RepoRoot ("configs\hpc_ai_config.{0}.example.json" -f $Cluster)
        throw "Config file not found: $Config (copy and edit $example)"
    }

    $Cfg = Get-Content -LiteralPath $Config -Encoding UTF8 | ConvertFrom-Json
    $ClusterName = [string](Get-ConfigProperty $Cfg "cluster" $Cluster)

    $RouteLib = Join-Path $PSScriptRoot "hpc_route_lib.ps1"
    . $RouteLib
    Initialize-HpcRouteLib -ConfigPath $Config
}

switch ($Action) {
    "set-password" {
        if (-not [Environment]::UserInteractive) {
            throw "set-password must run in an interactive PowerShell window."
        }
        $securePassword = Read-Host "HPC portal password (stored with Windows DPAPI for this user only)" -AsSecureString
        Set-HpcPortalPasswordSecure -SecurePassword $securePassword
        $credentialPath = Get-HpcPortalPasswordPath
        Write-Host "Encrypted HPC password stored for Windows user $env:USERNAME."
        Write-Host "Path: $credentialPath"
    }

    "password-status" {
        $credentialPath = Get-HpcPortalPasswordPath
        if (Test-HpcPortalPasswordConfigured) {
            Write-Host "Encrypted HPC password: configured"
            Write-Host "Path: $credentialPath"
        }
        else {
            Write-Host "Encrypted HPC password: not configured"
        }
    }

    "clear-password" {
        if (Clear-HpcPortalPassword) {
            Write-Host "Encrypted HPC password removed."
        }
        else {
            Write-Host "No encrypted HPC password was configured."
        }
    }

    "repair-routes" {
        $repair = Repair-HpcNetworkPath
        if ($env:HPC_REPAIR_MACHINE_READABLE -eq '1') {
            if ($repair.NeedsElevation) {
                Write-Output 'HPC_REPAIR_NEEDS_ELEVATION=1'
                exit 1
            }
            if (-not $repair.Success) {
                exit 1
            }
            exit 0
        }
        Show-HpcNetworkDiagnostics -RepairResult $repair
        if (-not $repair.Success) {
            if ($repair.NeedsElevation) {
                throw "Route add needs administrator. Run: ./scripts/hpc.sh --cluster $ClusterName --action repair-routes-elevated"
            }
            throw "HPC route repair failed; SSH banner still unreachable on login/data."
        }
    }

    "repair-routes-elevated" {
        if (-not (Invoke-HpcElevatedRouteRepair -ConfigPath $Config -Persistent)) {
            throw "Elevated route repair failed or was cancelled."
        }
        $probe = Get-HpcNetworkProbeMap
        Show-HpcNetworkDiagnostics
        if (-not $probe.Ready) {
            throw "Elevated route repair completed but SSH banner probe still fails."
        }
        Write-Host "Elevated route repair OK; HPC endpoints reachable via SSH banner."
    }
}
