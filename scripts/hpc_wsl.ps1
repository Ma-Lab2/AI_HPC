#requires -Version 5.1
[CmdletBinding()]
param(
    [Parameter(Mandatory = $true)]
    [ValidateSet(
        "doctor",
        "set-password",
        "password-status",
        "clear-password",
        "open-session",
        "open-session-popup",
        "ensure-session",
        "connect",
        "probe-network",
        "repair-routes",
        "repair-routes-elevated",
        "session-status",
        "open-session-host",
        "check-session",
        "probe-session",
        "close-session",
        "upload",
        "download",
        "run",
        "quota",
        "quota-json",
        "transfer-apply"
    )]
    [string]$Action,

    [ValidateSet("wm1", "wmsk1", "wm2")]
    [string]$Cluster,

    [ValidateSet("Data", "Login")]
    [string]$HostRole,

    [string]$LocalPath,
    [string]$RemotePath,
    [string]$RemoteCommand,
    [string]$Config = ""
)

Set-StrictMode -Version 2.0
$ErrorActionPreference = "Stop"

$CredentialDirectory = Join-Path $env:LOCALAPPDATA "AI_HPC"
$CredentialPath = Join-Path $CredentialDirectory "hpc_password.dpapi"
$PasswordOnlyActions = @("set-password", "password-status", "clear-password")
$DeprecatedSessionActions = @{
    "connect"           = "ensure-session"
    "open-session"      = $null
    "open-session-popup" = $null
    "open-session-host" = $null
    "probe-session"     = $null
}
$WslOnlyActions = @("quota", "quota-json", "transfer-apply")

$RepoRoot = Split-Path -Parent $PSScriptRoot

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

function Quote-Bash {
    param([Parameter(Mandatory = $true)][string]$Value)
    $sq = [string][char]39
    $dq = [string][char]34
    $replacement = $sq + $dq + $sq + $dq + $sq
    return $sq + $Value.Replace($sq, $replacement) + $sq
}

function Convert-ToWslPath {
    param([Parameter(Mandatory = $true)][string]$WindowsPath)
    $fullPath = [IO.Path]::GetFullPath($WindowsPath)
    if ($fullPath -notmatch "^([A-Za-z]):\\(.*)$") {
        throw "Only drive-letter Windows paths are supported for WSL conversion: $WindowsPath"
    }
    $drive = $Matches[1].ToLowerInvariant()
    $relative = $Matches[2].Replace("\", "/")
    return "/mnt/$drive/$relative"
}

function Resolve-LocalPathWsl {
    param([Parameter(Mandatory = $true)][string]$Path)
    if ($Path -match "^/mnt/[a-z]/") {
        return $Path
    }
    return Convert-ToWslPath $Path
}

function Resolve-WslRepoRoot {
    if (-not [string]::IsNullOrWhiteSpace($env:AI_HPC_ROOT)) {
        return $env:AI_HPC_ROOT
    }
    $wslPath = wsl.exe -- wslpath -u $RepoRoot 2>$null
    if ($LASTEXITCODE -eq 0 -and -not [string]::IsNullOrWhiteSpace($wslPath)) {
        return $wslPath.Trim()
    }
    throw "Set AI_HPC_ROOT to the WSL path of this repo, or run from a WSL-accessible Windows checkout."
}

function Invoke-WslHpcSh {
    param(
        [Parameter(Mandatory = $true)][string]$WslAction,
        [Parameter(Mandatory = $true)][string]$WslCluster,
        [hashtable]$ExtraArgs = @{}
    )
    $root = Resolve-WslRepoRoot
    $parts = @(
        "cd", (Quote-Bash $root), "&&",
        "./scripts/hpc.sh",
        "--cluster", (Quote-Bash $WslCluster),
        "--action", (Quote-Bash $WslAction)
    )
    foreach ($key in ($ExtraArgs.Keys | Sort-Object)) {
        $value = [string]$ExtraArgs[$key]
        if ([string]::IsNullOrWhiteSpace($value)) {
            continue
        }
        $flag = "--{0}" -f ($key -replace '_', '-')
        $parts += $flag
        $parts += (Quote-Bash $value)
    }
    $command = ($parts -join " ")
    Write-Host ("+ wsl bash -lc {0}" -f $command) -ForegroundColor DarkGray
    wsl.exe -- bash -lc $command
    if ($LASTEXITCODE -ne 0) {
        throw "hpc.sh --action $WslAction failed with exit code $LASTEXITCODE"
    }
}

function Throw-DeprecatedAction {
    param([Parameter(Mandatory = $true)][string]$Name)
    $replacement = $DeprecatedSessionActions[$Name]
    if ($replacement) {
        throw ("Action '{0}' is deprecated. Use: .\scripts\hpc_wsl.ps1 -Cluster <cluster> -Action {1}" -f $Name, $replacement)
    }
    throw ("Action '{0}' is removed. Use WSL: ./scripts/hpc.sh --cluster <cluster> --action ensure-session" -f $Name)
}

if ($PasswordOnlyActions -notcontains $Action) {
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
        New-Item -ItemType Directory -Path $CredentialDirectory -Force | Out-Null
        $encrypted = ConvertFrom-SecureString $securePassword
        Set-Content -LiteralPath $CredentialPath -Value $encrypted -Encoding ASCII
        Write-Host "Encrypted HPC password stored for Windows user $env:USERNAME."
        Write-Host "Path: $CredentialPath"
    }

    "password-status" {
        if (Test-Path -LiteralPath $CredentialPath -PathType Leaf) {
            Write-Host "Encrypted HPC password: configured"
            Write-Host "Path: $CredentialPath"
        }
        else {
            Write-Host "Encrypted HPC password: not configured"
        }
    }

    "clear-password" {
        if (Test-Path -LiteralPath $CredentialPath -PathType Leaf) {
            Remove-Item -LiteralPath $CredentialPath -Force
            Write-Host "Encrypted HPC password removed."
        }
        else {
            Write-Host "No encrypted HPC password was configured."
        }
    }

    { $_ -in $DeprecatedSessionActions.Keys } {
        Throw-DeprecatedAction -Name $Action
    }

    { $_ -in $WslOnlyActions } {
        throw ("Action '{0}' is WSL-only. Use: ./scripts/hpc.sh --cluster {1} --action {0}" -f $Action, $ClusterName)
    }

    "probe-network" {
        $probe = Get-HpcNetworkProbeMap
        Show-HpcNetworkDiagnostics
        if (-not $probe.Ready) {
            throw "HPC SSH banner probe failed for one or both endpoints."
        }
    }

    "repair-routes" {
        $repair = Repair-HpcNetworkPath
        Show-HpcNetworkDiagnostics -RepairResult $repair
        if (-not $repair.Success) {
            if ($repair.NeedsElevation) {
                throw "Route add needs administrator. Run: .\scripts\hpc_wsl.ps1 -Cluster $ClusterName -Action repair-routes-elevated"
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

    "doctor" {
        Invoke-WslHpcSh -WslAction doctor -WslCluster $ClusterName
    }

    "ensure-session" {
        Invoke-WslHpcSh -WslAction ensure-session -WslCluster $ClusterName
    }

    "session-status" {
        Invoke-WslHpcSh -WslAction session-status -WslCluster $ClusterName
    }

    "close-session" {
        Invoke-WslHpcSh -WslAction close-session -WslCluster $ClusterName
    }

    "check-session" {
        Invoke-WslHpcSh -WslAction check-session -WslCluster $ClusterName
    }

    "upload" {
        if ([string]::IsNullOrWhiteSpace($LocalPath) -or [string]::IsNullOrWhiteSpace($RemotePath)) {
            throw "Action 'upload' requires -LocalPath and -RemotePath."
        }
        $role = if ([string]::IsNullOrWhiteSpace($HostRole)) { "Data" } else { $HostRole }
        $localWsl = Resolve-LocalPathWsl -Path ([IO.Path]::GetFullPath($LocalPath))
        $extra = @{
            local_path  = $localWsl
            remote_path = $RemotePath
            host_role   = $role
        }
        Invoke-WslHpcSh -WslAction upload -WslCluster $ClusterName -ExtraArgs $extra
    }

    "download" {
        if ([string]::IsNullOrWhiteSpace($LocalPath) -or [string]::IsNullOrWhiteSpace($RemotePath)) {
            throw "Action 'download' requires -LocalPath and -RemotePath."
        }
        $role = if ([string]::IsNullOrWhiteSpace($HostRole)) { "Data" } else { $HostRole }
        $localWsl = Resolve-LocalPathWsl -Path ([IO.Path]::GetFullPath($LocalPath))
        $extra = @{
            local_path  = $localWsl
            remote_path = $RemotePath
            host_role   = $role
        }
        Invoke-WslHpcSh -WslAction download -WslCluster $ClusterName -ExtraArgs $extra
    }

    "run" {
        if ([string]::IsNullOrWhiteSpace($RemoteCommand)) {
            throw "Action 'run' requires -RemoteCommand."
        }
        $role = if ([string]::IsNullOrWhiteSpace($HostRole)) { "Login" } else { $HostRole }
        $extra = @{
            remote_command = $RemoteCommand
            host_role      = $role
        }
        Invoke-WslHpcSh -WslAction run -WslCluster $ClusterName -ExtraArgs $extra
    }
}
