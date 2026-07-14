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
        "quota-json"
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

function Invoke-WslBash {
    param([Parameter(Mandatory = $true)][string]$Command)
    Write-Host ("+ wsl bash -lc {0}" -f $Command) -ForegroundColor DarkGray
    wsl.exe -- bash -lc $Command
    if ($LASTEXITCODE -ne 0) {
        throw "wsl command failed with exit code $LASTEXITCODE"
    }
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

function Get-HostSpec {
    param([Parameter(Mandatory = $true)][string]$Role)
    if ($Role -eq "Data") {
        return $DataSpec
    }
    if ($Role -eq "Login") {
        return $LoginSpec
    }
    throw "Unknown host role: $Role"
}

function Invoke-HpcSshCapture {
    param(
        [Parameter(Mandatory = $true)][string]$Spec,
        [Parameter(Mandatory = $true)][string]$RemoteCommand,
        [switch]$SkipPreflight
    )
    $command = "mkdir -p ~/.ssh/pku_hpc_cm && ssh $SshControlOptions $(Quote-Bash $Spec) $(Quote-Bash $RemoteCommand)"
    if ($SkipPreflight) {
        Write-Host ("+ wsl bash -lc {0}" -f $command) -ForegroundColor DarkGray
        $output = wsl.exe -- bash -lc $command 2>&1 | Out-String
        if ($LASTEXITCODE -ne 0) {
            throw "wsl command failed with exit code $LASTEXITCODE`n$output"
        }
        return $output
    }

    return Invoke-HpcTransportWithRetry -Spec $Spec -Transport {
        Write-Host ("+ wsl bash -lc {0}" -f $command) -ForegroundColor DarkGray
        $output = wsl.exe -- bash -lc $command 2>&1 | Out-String
        if ($LASTEXITCODE -ne 0) {
            throw "wsl command failed with exit code $LASTEXITCODE`n$output"
        }
        return $output
    }
}

$RepoRoot = Split-Path -Parent $PSScriptRoot

if ($PasswordOnlyActions -notcontains $Action) {
    if ([string]::IsNullOrWhiteSpace($Config)) {
        if ([string]::IsNullOrWhiteSpace($Cluster)) {
            throw "Action '$Action' requires -Cluster wm1|wmsk1|wm2."
        }
        $Config = Join-Path $RepoRoot ("configs\hpc_ai_config.{0}.json" -f $Cluster)
    }
    if (-not (Test-Path -LiteralPath $Config)) {
        throw "Config file not found: $Config"
    }

    $Cfg = Get-Content -LiteralPath $Config -Encoding UTF8 | ConvertFrom-Json
    $ClusterName = [string](Get-ConfigProperty $Cfg "cluster" "")
    $ControlPersist = [string](Get-ConfigProperty $Cfg "control_persist" "24h")
    $User = [string](Get-ConfigProperty $Cfg "user")
    $LoginHost = [string](Get-ConfigProperty $Cfg "login_host")
    $DataHost = [string](Get-ConfigProperty $Cfg "data_host")

    foreach ($required in @($User, $LoginHost, $DataHost)) {
        if ([string]::IsNullOrWhiteSpace($required)) {
            throw "Config is incomplete. Check $Config"
        }
    }

    if ($ControlPersist -notmatch "^[1-9][0-9]*[smhdw]$") {
        throw "Invalid control_persist '$ControlPersist'. Use an OpenSSH duration such as 24h."
    }

    $LoginSpec = "$User@$LoginHost"
    $DataSpec = "$User@$DataHost"

    $SessionLib = Join-Path $PSScriptRoot "hpc_session_lib.ps1"
    $RouteLib = Join-Path $PSScriptRoot "hpc_route_lib.ps1"
    . $SessionLib
    . $RouteLib
    Initialize-HpcSessionLib -ConfigPath $Config -ScriptsRoot $PSScriptRoot
    Initialize-HpcRouteLib -ConfigPath $Config
    $SshControlOptions = Get-HpcSshControlOptionsString
}

function Get-HostRoleFromSpec {
    param([Parameter(Mandatory = $true)][string]$Spec)
    if ($Spec -eq $DataSpec) {
        return "Data"
    }
    if ($Spec -eq $LoginSpec) {
        return "Login"
    }
    throw "Unknown SSH spec: $Spec"
}

function Test-HpcSessionReady {
    return (Test-HpcHostSessionReady -HostRole Data) -and (Test-HpcHostSessionReady -HostRole Login)
}

function Ensure-HpcHostSessionReady {
    param(
        [Parameter(Mandatory = $true)][string]$Spec,
        [switch]$ForceNetworkRepair
    )

    Sync-HpcPathCacheVpnFingerprint

  if (-not $ForceNetworkRepair -and (Test-HpcSessionPathCacheValid)) {
        if ((Test-HpcHostControlMaster -HostRole Data) -and (Test-HpcHostControlMaster -HostRole Login)) {
            return
        }
        Reset-HpcPathCaches
    }

    if (-not $ForceNetworkRepair) {
        $dataReady = Test-HpcHostSessionReady -HostRole Data
        $loginReady = Test-HpcHostSessionReady -HostRole Login
        if ($dataReady -and $loginReady) {
            Set-HpcSessionPathCacheValid
            Set-HpcNetworkPathCacheValid
            return
        }
    }
    else {
        Reset-HpcPathCaches
    }

    if (-not (Ensure-HpcNetworkPath -Quiet -AllowElevation -ConfigPath $Config)) {
        throw "HPC network path is unreachable. Run: .\scripts\hpc_wsl.ps1 -Cluster $ClusterName -Action connect"
    }

    $hostRole = Get-HostRoleFromSpec -Spec $Spec
    if (Test-HpcHostSessionReady -HostRole $hostRole) {
        if ((Test-HpcHostSessionReady -HostRole Data) -and (Test-HpcHostSessionReady -HostRole Login)) {
            Set-HpcSessionPathCacheValid
            Set-HpcNetworkPathCacheValid
        }
        return
    }

    $info = Get-HpcHostSessionInfo -HostRole $hostRole
    Write-Host ("SSH session for {0} is missing, stale, or fails remote probe." -f $info.Label) -ForegroundColor Yellow
    Invoke-HpcOpenSessionPopup
    if (-not (Test-HpcHostSessionReady -HostRole $hostRole)) {
        throw "SSH session for $($info.Label) is still not ready after OTP popup."
    }
    if ((Test-HpcHostSessionReady -HostRole Data) -and (Test-HpcHostSessionReady -HostRole Login)) {
        Set-HpcSessionPathCacheValid
        Set-HpcNetworkPathCacheValid
    }
}

function Invoke-HpcTransportWithRetry {
    param(
        [Parameter(Mandatory = $true)][scriptblock]$Transport,
        [Parameter(Mandatory = $true)][string]$Spec,
        [switch]$SkipPreflight
    )

    if (-not $SkipPreflight) {
        Ensure-HpcHostSessionReady -Spec $Spec
    }

    try {
        return & $Transport
    }
    catch {
        if ($SkipPreflight) {
            throw
        }
        Reset-HpcPathCaches
        Ensure-HpcHostSessionReady -Spec $Spec -ForceNetworkRepair
        return & $Transport
    }
}

function Invoke-HpcSsh {
    param(
        [Parameter(Mandatory = $true)][string]$Spec,
        [Parameter(Mandatory = $true)][string]$RemoteCommand,
        [switch]$SkipPreflight
    )
    $command = "mkdir -p ~/.ssh/pku_hpc_cm && ssh $SshControlOptions $(Quote-Bash $Spec) $(Quote-Bash $RemoteCommand)"
    if ($SkipPreflight) {
        Invoke-WslBash $command
        return
    }
    Invoke-HpcTransportWithRetry -Spec $Spec -Transport { Invoke-WslBash $command }
}

function Invoke-HpcScp {
    param(
        [Parameter(Mandatory = $true)][string]$Source,
        [Parameter(Mandatory = $true)][string]$Destination,
        [switch]$Recursive,
        [switch]$SkipPreflight
    )
    $recursiveArg = ""
    if ($Recursive) {
        $recursiveArg = "-r "
    }
    $command = "mkdir -p ~/.ssh/pku_hpc_cm && scp $SshControlOptions $recursiveArg$(Quote-Bash $Source) $(Quote-Bash $Destination)"
    if ($SkipPreflight) {
        Invoke-WslBash $command
        return
    }
    if ($Source -match "@") {
        $role = Get-HostRoleFromSpec -Spec (($Source -split ":")[0])
    }
    elseif ($Destination -match "@") {
        $role = Get-HostRoleFromSpec -Spec (($Destination -split ":")[0])
    }
    else {
        throw "Could not determine SSH host from scp source or destination."
    }
    $spec = (Get-HpcHostSessionInfo -HostRole $role).Spec
    Invoke-HpcTransportWithRetry -Spec $spec -Transport { Invoke-WslBash $command }
}

function Invoke-HpcOpenSessionHost {
    param(
        [Parameter(Mandatory = $true)]
        [ValidateSet("Data", "Login")]
        [string]$Role
    )
    $info = Get-HpcHostSessionInfo -HostRole $Role
    Invoke-WslBash "mkdir -p ~/.ssh/pku_hpc_cm"
    Remove-StaleControlSocket -Spec $info.Spec -HostName $info.HostName
    if (Test-Path -LiteralPath $CredentialPath -PathType Leaf) {
        Write-Host "Stored password enabled. Enter OTP when prompted for $($info.Label)."
        $probe = Get-HpcHostProbeMarker -HostRole $Role
        Invoke-HpcInteractiveMaster -Spec $info.Spec `
            -HostLabel $info.HostName `
            -ProbeMarker $probe.Marker `
            -ProbeHostToken $probe.ExpectedHostToken
    }
    else {
        Invoke-WslBash "ssh $SshControlOptions -MNf $(Quote-Bash $info.Spec)"
    }
}

function Invoke-HpcOpenSessionPopup {
    $popupScript = Join-Path $PSScriptRoot "hpc_otp_session_window.ps1"
    $popupBat = Join-Path $PSScriptRoot "hpc_otp_popup.bat"
    if (-not (Test-Path -LiteralPath $popupScript -PathType Leaf)) {
        throw "OTP popup script not found: $popupScript"
    }
    if (-not (Test-Path -LiteralPath $popupBat -PathType Leaf)) {
        throw "OTP popup launcher not found: $popupBat"
    }

    if ($env:HPC_STABILITY_RUN -eq "1") {
        $stabilityPath = Join-Path $CredentialDirectory "stability_run.json"
        $count = 0
        if (Test-Path -LiteralPath $stabilityPath) {
            try {
                $state = Get-Content -LiteralPath $stabilityPath -Raw -Encoding UTF8 | ConvertFrom-Json
                $count = [int]$state.otp_popup_count
            }
            catch {
                $count = 0
            }
        }
        @{ otp_popup_count = ($count + 1) } | ConvertTo-Json | Set-Content -LiteralPath $stabilityPath -Encoding UTF8
    }

    Write-Host "Opening OTP session window." -ForegroundColor Cyan
    Write-Host ("Saved portal password is used automatically. Enter OTP once for {0}, then once for {1}." -f $DataHost, $LoginHost) -ForegroundColor Cyan
    Write-Host "If no window appears, double-click:" -ForegroundColor Yellow
    Write-Host "  $popupBat" -ForegroundColor Yellow
    Write-Host ""

    $process = Start-Process -FilePath $popupBat `
        -ArgumentList $Config `
        -WorkingDirectory $RepoRoot `
        -WindowStyle Normal `
        -PassThru -Wait

    $exitCode = $process.ExitCode
    if ($exitCode -ne 0) {
        throw "OTP session window exited with code $exitCode. Both $DataHost and $LoginHost must be ready."
    }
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

    "doctor" {
        $mode = Get-ConfigProperty $Cfg "connection_mode" "wsl_ssh"
        $refreshed = Refresh-HpcEndpointCache
        Write-Host "Config: $Config"
        Write-Host "Cluster: $ClusterName"
        Write-Host "Mode: $mode"
        Write-Host "Login: $LoginSpec"
        Write-Host "Data:  $DataSpec"
        Write-Host ("Endpoint cache: {0}" -f $refreshed.CachePath)
        Write-Host ("Resolved IPs: login={0} data={1}" -f $refreshed.LoginIp, $refreshed.DataIp)
        Invoke-WslBash "printf 'WSL: '; uname -a; printf 'SSH: '; ssh -V 2>&1; getent hosts $(Quote-Bash $LoginHost); getent hosts $(Quote-Bash $DataHost)"
        Write-Host ""
        Show-HpcNetworkDiagnostics
    }

    "open-session" {
        Invoke-WslBash "mkdir -p ~/.ssh/pku_hpc_cm"
        Remove-StaleControlSocket -Spec $DataSpec -HostName $DataHost
        Remove-StaleControlSocket -Spec $LoginSpec -HostName $LoginHost
        if (-not (Test-HpcHostSessionReady -HostRole Data)) {
            Invoke-HpcOpenSessionHost -Role Data
        }
        if (-not (Test-HpcHostSessionReady -HostRole Login)) {
            Invoke-HpcOpenSessionHost -Role Login
        }
        Write-Host "SSH control sessions opened for $DataSpec and $LoginSpec."
    }

    "open-session-popup" {
        Invoke-HpcOpenSessionPopup
        Write-Host "SSH control sessions confirmed for $DataSpec and $LoginSpec."
    }

    "ensure-session" {
        Sync-HpcPathCacheVpnFingerprint
        if ((Test-HpcHostSessionReady -HostRole Data) -and (Test-HpcHostSessionReady -HostRole Login)) {
            Set-HpcSessionPathCacheValid
            Set-HpcNetworkPathCacheValid
            Write-Host "SSH sessions already ready for $DataSpec and $LoginSpec (ControlMaster + remote probe)."
        }
        else {
            if (-not (Ensure-HpcNetworkPath -AllowElevation -ConfigPath $Config)) {
                throw "HPC network path is unreachable. Run -Action repair-routes-elevated or -Action connect."
            }
            Write-Host "SSH sessions are missing, stale, or fail remote probe."
            Invoke-HpcOpenSessionPopup
            if (-not (Test-HpcSessionReady)) {
                throw "SSH sessions are still not ready after OTP popup."
            }
            Set-HpcSessionPathCacheValid
            Set-HpcNetworkPathCacheValid
            Write-Host "SSH sessions confirmed for $DataSpec and $LoginSpec."
        }
    }

    "connect" {
        Sync-HpcPathCacheVpnFingerprint
        if ((Test-HpcHostSessionReady -HostRole Data) -and (Test-HpcHostSessionReady -HostRole Login)) {
            Set-HpcSessionPathCacheValid
            Set-HpcNetworkPathCacheValid
            Write-Host "HPC connect: network and SSH sessions already ready."
        }
        else {
            if (-not (Ensure-HpcNetworkPath -AllowElevation -ConfigPath $Config)) {
                throw "HPC network path is unreachable after route repair."
            }
            Write-Host "HPC connect: network ready; opening OTP session window."
            Invoke-HpcOpenSessionPopup
            if (-not (Test-HpcSessionReady)) {
                throw "HPC connect failed: SSH sessions not ready after OTP popup."
            }
            Set-HpcSessionPathCacheValid
            Set-HpcNetworkPathCacheValid
            Write-Host "HPC connect: network and SSH sessions ready."
        }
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

    "session-status" {
        $status = Get-HpcSessionStatusMap
        foreach ($role in @("Data", "Login")) {
            $control = if ($role -eq "Data") { $status.DataControl } else { $status.LoginControl }
            $probe = if ($role -eq "Data") { $status.DataProbe } else { $status.LoginProbe }
            $ready = if ($role -eq "Data") { $status.Data } else { $status.Login }
            $label = if ($role -eq "Data") { "data" } else { "login" }
            $state = if ($ready) {
                "healthy"
            }
            elseif ($control -and -not $probe) {
                "stale"
            }
            else {
                "missing"
            }
            Write-Output ("{0}=control:{1} probe:{2} {3}" -f $label, ($(if ($control) { "ok" } else { "no" })), ($(if ($probe) { "ok" } else { "no" })), $state)
        }
        return
    }

    "probe-session" {
        $status = Get-HpcSessionStatusMap
        foreach ($role in @("Data", "Login")) {
            $info = Get-HpcHostSessionInfo -HostRole $role
            $control = if ($role -eq "Data") { $status.DataControl } else { $status.LoginControl }
            $probe = if ($role -eq "Data") { $status.DataProbe } else { $status.LoginProbe }
            $ready = if ($role -eq "Data") { $status.Data } else { $status.Login }
            Write-Host ("{0}: control={1} probe={2} ready={3}" -f $info.Label, $control, $probe, $ready)
        }
        return
    }

    "open-session-host" {
        if ([string]::IsNullOrWhiteSpace($HostRole)) {
            throw "Action 'open-session-host' requires -HostRole Data or Login."
        }
        Invoke-HpcOpenSessionHost -Role $HostRole
        if (-not (Test-HpcHostSessionReady -HostRole $HostRole)) {
            throw "SSH session is still not ready for host role '$HostRole'."
        }
        $info = Get-HpcHostSessionInfo -HostRole $HostRole
        Write-Host "SSH session confirmed for $($info.Spec)."
    }

    "check-session" {
        Invoke-WslBash "ssh $SshControlOptions -O check $(Quote-Bash $DataSpec); ssh $SshControlOptions -O check $(Quote-Bash $LoginSpec)"
        $status = Get-HpcSessionStatusMap
        Write-Host ("Remote probe data={0} login={1}" -f $status.DataProbe, $status.LoginProbe)
        if (-not ($status.Data -and $status.Login)) {
            throw "One or both hosts failed the strong readiness check."
        }
    }

    "close-session" {
        Invoke-WslBash "ssh $SshControlOptions -O exit $(Quote-Bash $DataSpec) || true; ssh $SshControlOptions -O exit $(Quote-Bash $LoginSpec) || true"
        Reset-HpcPathCaches
    }

    "upload" {
        if ([string]::IsNullOrWhiteSpace($LocalPath) -or [string]::IsNullOrWhiteSpace($RemotePath)) {
            throw "Action 'upload' requires -LocalPath and -RemotePath."
        }
        $role = if ([string]::IsNullOrWhiteSpace($HostRole)) { "Data" } else { $HostRole }
        $spec = Get-HostSpec -Role $role
        $localFull = [IO.Path]::GetFullPath($LocalPath)
        if (-not (Test-Path -LiteralPath $localFull)) {
            throw "Local path not found: $LocalPath"
        }
        $localWsl = Resolve-LocalPathWsl -Path $localFull
        $remote = $RemotePath.TrimEnd("/")
        $isDir = Test-Path -LiteralPath $localFull -PathType Container
        if ($isDir) {
            # scp -r dir to dest/ nests as dest/dir; upload to parent so remote leaf matches local leaf.
            $remoteParent = ($remote -replace "/[^/]+$", "")
            if ([string]::IsNullOrWhiteSpace($remoteParent)) {
                $remoteParent = "/"
            }
            $localLeaf = Split-Path -Leaf $localFull
            $remoteLeaf = Split-Path -Leaf $remote
            if ($localLeaf -ne $remoteLeaf) {
                throw ("Directory upload requires matching leaf names (local={0} remote={1})." -f $localLeaf, $remoteLeaf)
            }
            Invoke-HpcSsh -Spec $spec -RemoteCommand ("mkdir -p " + (Quote-Bash $remoteParent) + " && rm -rf " + (Quote-Bash $remote))
            Invoke-HpcScp -Source $localWsl -Destination ($spec + ":" + $remoteParent + "/") -Recursive
        }
        else {
            $remoteParent = ($remote -replace "/[^/]+$", "")
            if ([string]::IsNullOrWhiteSpace($remoteParent)) {
                $remoteParent = "/"
            }
            Invoke-HpcSsh -Spec $spec -RemoteCommand ("mkdir -p " + (Quote-Bash $remoteParent))
            Invoke-HpcScp -Source $localWsl -Destination ($spec + ":" + $remote)
        }
    }

    "download" {
        if ([string]::IsNullOrWhiteSpace($LocalPath) -or [string]::IsNullOrWhiteSpace($RemotePath)) {
            throw "Action 'download' requires -LocalPath and -RemotePath."
        }
        $role = if ([string]::IsNullOrWhiteSpace($HostRole)) { "Data" } else { $HostRole }
        $spec = Get-HostSpec -Role $role
        $localFull = [IO.Path]::GetFullPath($LocalPath)
        $localWsl = Resolve-LocalPathWsl -Path $localFull
        $remote = $RemotePath.TrimEnd("/")
        $localExistsAsDir = Test-Path -LiteralPath $localFull -PathType Container
        $localExistsAsFile = Test-Path -LiteralPath $localFull -PathType Leaf
        # Treat as file when: local already a file, or local does not exist and has an extension,
        # or remote path has a file extension. Otherwise treat as directory download.
        $remoteLeaf = Split-Path -Leaf $remote
        $remoteLooksLikeFile = $remoteLeaf -match '\.[A-Za-z0-9]+$'
        $localLooksLikeFile = ([IO.Path]::GetExtension($localFull) -ne "")
        $asFile = $localExistsAsFile -or ((-not $localExistsAsDir) -and ($localLooksLikeFile -or $remoteLooksLikeFile))
        if ($asFile) {
            $localParent = [IO.Path]::GetDirectoryName($localFull)
            $localParentWsl = Resolve-LocalPathWsl -Path $localParent
            Invoke-WslBash ("mkdir -p " + (Quote-Bash $localParentWsl))
            Invoke-HpcScp -Source ($spec + ":" + $remote) -Destination $localWsl
        }
        else {
            Invoke-WslBash ("mkdir -p " + (Quote-Bash $localWsl))
            Invoke-HpcScp -Source ($spec + ":" + $remote) -Destination ($localWsl + "/") -Recursive
        }
    }

    "run" {
        if ([string]::IsNullOrWhiteSpace($RemoteCommand)) {
            throw "Action 'run' requires -RemoteCommand."
        }
        $role = if ([string]::IsNullOrWhiteSpace($HostRole)) { "Login" } else { $HostRole }
        $spec = Get-HostSpec -Role $role
        $output = Invoke-HpcSshCapture -Spec $spec -RemoteCommand $RemoteCommand
        Write-Host $output
        Write-Output $output
    }

    "quota" {
        $quotaTool = [string](Get-ConfigProperty $Cfg "quota_tool" "")
        if ([string]::IsNullOrWhiteSpace($quotaTool)) {
            throw "Config has no quota_tool. Check $Config"
        }
        $clusterLabel = [string](Get-ConfigProperty $Cfg "cluster_label" $ClusterName)
        Write-Host ("Querying storage quota on {0} ({1}) via login node." -f $clusterLabel, $quotaTool) -ForegroundColor Cyan
        $output = Invoke-HpcSshCapture -Spec $LoginSpec -RemoteCommand $quotaTool
        Write-Host $output
        Write-Output $output
    }

    "quota-json" {
        $quotaTool = [string](Get-ConfigProperty $Cfg "quota_tool" "")
        if ([string]::IsNullOrWhiteSpace($quotaTool)) {
            throw "Config has no quota_tool. Check $Config"
        }
        $QuotaLib = Join-Path $PSScriptRoot "hpc_quota_lib.ps1"
        if (-not (Test-Path -LiteralPath $QuotaLib)) {
            throw "Quota parser not found: $QuotaLib"
        }
        . $QuotaLib
        try {
            $output = Invoke-HpcSshCapture -Spec $LoginSpec -RemoteCommand $quotaTool
            $payload = ConvertTo-HpcQuotaJson -Text $output -QueryCommand $quotaTool -Cluster $ClusterName
            $json = $payload | ConvertTo-Json -Depth 6 -Compress:$false
            Write-Output $json
        }
        catch {
            $errorPayload = [ordered]@{
                status        = "failed"
                cluster       = $ClusterName
                query_command = $quotaTool
                error         = $_.Exception.Message
            }
            Write-Output ($errorPayload | ConvertTo-Json -Depth 4 -Compress:$false)
            exit 1
        }
    }
}
