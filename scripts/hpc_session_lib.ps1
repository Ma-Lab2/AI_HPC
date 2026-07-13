#requires -Version 5.1
Set-StrictMode -Version 2.0

$script:HpcSessionInitialized = $false
$script:HpcScriptsRoot = $null
$script:HpcCredentialPath = Join-Path $env:LOCALAPPDATA "AI_HPC\hpc_password.dpapi"

function Get-HpcLocalStateDirectory {
    $dir = Join-Path $env:LOCALAPPDATA "AI_HPC"
    if (-not (Test-Path -LiteralPath $dir)) {
        New-Item -ItemType Directory -Path $dir -Force | Out-Null
    }
    return $dir
}

function Get-HpcOtpTimingPath {
    return Join-Path (Get-HpcLocalStateDirectory) "otp_timing.json"
}

function Read-HpcOtpTimingEvents {
    $path = Get-HpcOtpTimingPath
    if (-not (Test-Path -LiteralPath $path)) {
        return @()
    }
    try {
        $raw = Get-Content -LiteralPath $path -Raw -Encoding UTF8
        $parsed = $raw | ConvertFrom-Json
        if ($parsed -is [System.Array]) {
            return @($parsed)
        }
        if ($parsed.events) {
            return @($parsed.events)
        }
        return @($parsed)
    }
    catch {
        return @()
    }
}

function Write-HpcOtpTimingEvent {
    param(
        [Parameter(Mandatory = $true)][string]$Event,
        [string]$HostLabel = "",
        [double]$O2Seconds = 0
    )
    $path = Get-HpcOtpTimingPath
    $events = @(Read-HpcOtpTimingEvents)
    $entry = @{
        event    = $Event
        unix_ms  = [int64]([DateTimeOffset]::UtcNow.ToUnixTimeMilliseconds())
    }
    if (-not [string]::IsNullOrWhiteSpace($HostLabel)) {
        $entry.host = $HostLabel
    }
    if ($O2Seconds -gt 0) {
        $entry.o2_seconds = [math]::Round($O2Seconds, 3)
    }
    $events += [pscustomobject]$entry
    ($events | ConvertTo-Json -Depth 4) | Set-Content -LiteralPath $path -Encoding UTF8
}

function Clear-HpcOtpTimingEvents {
    $path = Get-HpcOtpTimingPath
    if (Test-Path -LiteralPath $path) {
        Remove-Item -LiteralPath $path -Force
    }
}

function Initialize-HpcSessionLib {
    param(
        [Parameter(Mandatory = $true)][string]$ConfigPath,
        [Parameter(Mandatory = $true)][string]$ScriptsRoot
    )

    if ($script:HpcSessionInitialized) {
        return
    }

    if (-not (Test-Path -LiteralPath $ConfigPath -PathType Leaf)) {
        throw "Config file not found: $ConfigPath"
    }

    $cfg = Get-Content -LiteralPath $ConfigPath -Encoding UTF8 | ConvertFrom-Json

    function Get-Prop($Object, [string]$Name, $Default = $null) {
        if ($Object.PSObject.Properties.Name -contains $Name) { return $Object.$Name }
        return $Default
    }

    $controlPersist = [string](Get-Prop $cfg "control_persist" "24h")
    if ($controlPersist -notmatch "^[1-9][0-9]*[smhdw]$") {
        throw "Invalid control_persist '$controlPersist'."
    }

    $user = [string](Get-Prop $cfg "user")
    $loginHost = [string](Get-Prop $cfg "login_host")
    $dataHost = [string](Get-Prop $cfg "data_host")
    $cluster = [string](Get-Prop $cfg "cluster" "")
    foreach ($required in @($user, $loginHost, $dataHost)) {
        if ([string]::IsNullOrWhiteSpace($required)) {
            throw "Config is incomplete: $ConfigPath"
        }
    }

    $dataToken = [string](Get-Prop $cfg "data_probe_token" "")
    $loginToken = [string](Get-Prop $cfg "login_probe_token" "")
    if ([string]::IsNullOrWhiteSpace($dataToken)) {
        if ($dataHost -match '^([^.]+)\.') { $dataToken = $Matches[1] } else { $dataToken = $dataHost }
    }
    if ([string]::IsNullOrWhiteSpace($loginToken)) {
        if ($loginHost -match '^([^.]+)\.') { $loginToken = $Matches[1] } else { $loginToken = $loginHost }
    }

    $script:HpcScriptsRoot = $ScriptsRoot
    $script:HpcControlPersist = $controlPersist
    $script:HpcUser = $user
    $script:HpcCluster = $cluster
    $script:HpcLoginHost = $loginHost
    $script:HpcDataHost = $dataHost
    $script:HpcDataProbeToken = $dataToken
    $script:HpcLoginProbeToken = $loginToken
    $script:HpcLoginSpec = "$user@$loginHost"
    $script:HpcDataSpec = "$user@$dataHost"
    $script:HpcSshControlOptions = "-o PreferredAuthentications=keyboard-interactive,password -o PubkeyAuthentication=no -o ControlMaster=auto -o ControlPersist=$controlPersist -o ControlPath=~/.ssh/pku_hpc_cm/%r@%h:%p -o ServerAliveInterval=60 -o ServerAliveCountMax=3 -o TCPKeepAlive=yes"
    $script:HpcSessionInitialized = $true
}

function Get-HpcSshControlOptionsString {
    if (-not $script:HpcSessionInitialized) {
        throw "HPC session library is not initialized."
    }
    return $script:HpcSshControlOptions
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
        throw "Only drive-letter Windows paths are supported: $WindowsPath"
    }
    return "/mnt/$($Matches[1].ToLowerInvariant())/$($Matches[2].Replace('\', '/'))"
}

function Invoke-WslQuiet {
    param([Parameter(Mandatory = $true)][string]$Command)
    wsl.exe -- bash -lc $Command
    if ($LASTEXITCODE -ne 0) {
        throw "wsl command failed with exit code $LASTEXITCODE"
    }
}

function Get-StoredPasswordPlaintext {
    if (-not (Test-Path -LiteralPath $script:HpcCredentialPath -PathType Leaf)) {
        throw "Stored HPC password not found. Run hpc_wsl.ps1 -Action set-password first."
    }
    $encrypted = (Get-Content -LiteralPath $script:HpcCredentialPath -Raw -Encoding ASCII).Trim()
    $secure = ConvertTo-SecureString $encrypted
    $pointer = [Runtime.InteropServices.Marshal]::SecureStringToBSTR($secure)
    try {
        return [Runtime.InteropServices.Marshal]::PtrToStringBSTR($pointer)
    }
    finally {
        [Runtime.InteropServices.Marshal]::ZeroFreeBSTR($pointer)
    }
}

function Get-HpcHostSessionInfo {
    param(
        [Parameter(Mandatory = $true)]
        [ValidateSet("Data", "Login")]
        [string]$HostRole
    )
    if ($HostRole -eq "Data") {
        return @{
            Role = "Data"
            Spec = $script:HpcDataSpec
            HostName = $script:HpcDataHost
            Label = "$($script:HpcDataHost) (upload/download)"
        }
    }
    return @{
        Role = "Login"
        Spec = $script:HpcLoginSpec
        HostName = $script:HpcLoginHost
        Label = "$($script:HpcLoginHost) (Slurm control)"
    }
}

function Test-HpcHostControlMaster {
    param(
        [Parameter(Mandatory = $true)]
        [ValidateSet("Data", "Login")]
        [string]$HostRole
    )
    $info = Get-HpcHostSessionInfo -HostRole $HostRole
    wsl.exe -- bash -lc ("mkdir -p ~/.ssh/pku_hpc_cm && ssh $script:HpcSshControlOptions -O check " + (Quote-Bash $info.Spec) + " >/dev/null 2>&1")
    return ($LASTEXITCODE -eq 0)
}

function Test-HpcHostSessionHealthy {
    param(
        [Parameter(Mandatory = $true)]
        [ValidateSet("Data", "Login")]
        [string]$HostRole
    )
    return (Test-HpcHostControlMaster -HostRole $HostRole)
}

function Get-HpcHostProbeMarker {
    param(
        [Parameter(Mandatory = $true)]
        [ValidateSet("Data", "Login")]
        [string]$HostRole
    )
    if ($HostRole -eq "Data") {
        return @{
            Marker = "__hpc_probe_ok__"
            ExpectedHostToken = $script:HpcDataProbeToken
        }
    }
    return @{
        Marker = "__hpc_probe_ok__"
        ExpectedHostToken = $script:HpcLoginProbeToken
    }
}

function Test-HpcHostRemoteProbe {
    param(
        [Parameter(Mandatory = $true)]
        [ValidateSet("Data", "Login")]
        [string]$HostRole,
        [int]$Attempts = 2,
        [int]$DelaySeconds = 1,
        [switch]$SkipControlCheck,
        [int]$SshTimeoutSec = 12
    )
    if (-not $SkipControlCheck) {
        if (-not (Test-HpcHostControlMaster -HostRole $HostRole)) {
            return $false
        }
    }
    if ($Attempts -lt 1) {
        $Attempts = 1
    }
    if ($DelaySeconds -lt 0) {
        $DelaySeconds = 0
    }
    if ($SshTimeoutSec -lt 1) {
        $SshTimeoutSec = 5
    }
    $info = Get-HpcHostSessionInfo -HostRole $HostRole
    $probe = Get-HpcHostProbeMarker -HostRole $HostRole
    $remoteCmd = "echo $($probe.Marker); hostname"

    for ($attempt = 1; $attempt -le $Attempts; $attempt++) {
        $command = "mkdir -p ~/.ssh/pku_hpc_cm && timeout $SshTimeoutSec ssh $script:HpcSshControlOptions $(Quote-Bash $info.Spec) $(Quote-Bash $remoteCmd) 2>/dev/null"
        $output = (wsl.exe -- bash -lc $command 2>&1 | Out-String).Trim()
        if (($LASTEXITCODE -eq 0) -and
            ($output -match [regex]::Escape($probe.Marker)) -and
            ($output -match $probe.ExpectedHostToken)) {
            return $true
        }
        if ($attempt -lt $Attempts -and $DelaySeconds -gt 0) {
            Start-Sleep -Seconds $DelaySeconds
        }
    }
    return $false
}

function Test-HpcHostSessionReady {
    param(
        [Parameter(Mandatory = $true)]
        [ValidateSet("Data", "Login")]
        [string]$HostRole
    )
    if (-not (Test-HpcHostControlMaster -HostRole $HostRole)) {
        return $false
    }
    if (Test-HpcHostRemoteProbe -HostRole $HostRole -SkipControlCheck -Attempts 1 -DelaySeconds 0 -SshTimeoutSec 5) {
        return $true
    }
    # Brief retry for transient probe flakes (common right after OTP / VPN path settle).
    Start-Sleep -Milliseconds 200
    return (Test-HpcHostRemoteProbe -HostRole $HostRole -SkipControlCheck -Attempts 1 -DelaySeconds 0 -SshTimeoutSec 5)
}

function Get-HpcSessionStatusMap {
    $dataControl = Test-HpcHostControlMaster -HostRole Data
    $loginControl = Test-HpcHostControlMaster -HostRole Login
    $dataProbe = if ($dataControl) { Test-HpcHostRemoteProbe -HostRole Data -SkipControlCheck -Attempts 1 -DelaySeconds 0 -SshTimeoutSec 5 } else { $false }
    $loginProbe = if ($loginControl) { Test-HpcHostRemoteProbe -HostRole Login -SkipControlCheck -Attempts 1 -DelaySeconds 0 -SshTimeoutSec 5 } else { $false }
    return @{
        Data = ($dataControl -and $dataProbe)
        Login = ($loginControl -and $loginProbe)
        DataControl = $dataControl
        LoginControl = $loginControl
        DataProbe = $dataProbe
        LoginProbe = $loginProbe
    }
}

function Remove-StaleControlSocket {
    param(
        [Parameter(Mandatory = $true)][string]$Spec,
        [Parameter(Mandatory = $true)][string]$HostName
    )
    $socket = "~/.ssh/pku_hpc_cm/$script:HpcUser@${HostName}:22"
    $command = "if [ -S $socket ]; then timeout 5 ssh $script:HpcSshControlOptions -O check $(Quote-Bash $Spec) >/dev/null 2>&1 || rm -f -- $socket; fi"
    Invoke-WslQuiet $command
}

function Invoke-HpcInteractiveMaster {
    param([Parameter(Mandatory = $true)][string]$Spec)

    $helper = Convert-ToWslPath (Join-Path $script:HpcScriptsRoot "hpc_ssh_interactive.py")
    $plainPassword = Get-StoredPasswordPlaintext
    $oldPassword = $env:HPC_SSH_PASSWORD
    $oldWslEnv = $env:WSLENV
    $oldTimingPath = $env:HPC_OTP_TIMING_PATH
    $timingPath = Get-HpcOtpTimingPath
    try {
        $env:HPC_OTP_TIMING_PATH = (Convert-ToWslPath $timingPath)
        $env:HPC_SSH_PASSWORD = $plainPassword
        $entries = @($oldWslEnv -split ":" | Where-Object { -not [string]::IsNullOrWhiteSpace($_) })
        if ($entries -notcontains "HPC_SSH_PASSWORD") { $entries += "HPC_SSH_PASSWORD" }
        $env:WSLENV = $entries -join ":"
        & wsl.exe -- python3 $helper --spec $Spec --control-path "~/.ssh/pku_hpc_cm/%r@%h:%p" --persist $script:HpcControlPersist
        if ($LASTEXITCODE -ne 0) {
            throw "Interactive SSH setup failed for $Spec with exit code $LASTEXITCODE"
        }
    }
    finally {
        $plainPassword = $null
        if ($null -eq $oldPassword) { Remove-Item Env:HPC_SSH_PASSWORD -ErrorAction SilentlyContinue }
        else { $env:HPC_SSH_PASSWORD = $oldPassword }
        if ($null -eq $oldWslEnv) { Remove-Item Env:WSLENV -ErrorAction SilentlyContinue }
        else { $env:WSLENV = $oldWslEnv }
        if ($null -eq $oldTimingPath) { Remove-Item Env:HPC_OTP_TIMING_PATH -ErrorAction SilentlyContinue }
        else { $env:HPC_OTP_TIMING_PATH = $oldTimingPath }
    }
}

function Connect-HpcSessionHost {
    param(
        [Parameter(Mandatory = $true)]
        [ValidateSet("Data", "Login")]
        [string]$HostRole
    )

    $info = Get-HpcHostSessionInfo -HostRole $HostRole
    Invoke-WslQuiet "mkdir -p ~/.ssh/pku_hpc_cm"
    Remove-StaleControlSocket -Spec $info.Spec -HostName $info.HostName

    Write-Host ""
    Write-Host ">>> SSH is connecting to $($info.Spec)" -ForegroundColor Yellow
    Write-Host ">>> Portal password: filled automatically" -ForegroundColor Yellow
    Write-Host ">>> When you see 'Verification code:', type the 6-digit OTP and press Enter" -ForegroundColor Yellow
    Write-Host ""

    if (Test-Path -LiteralPath $script:HpcCredentialPath -PathType Leaf) {
        Invoke-HpcInteractiveMaster -Spec $info.Spec
    }
    else {
        Invoke-WslQuiet "ssh $script:HpcSshControlOptions -MNf $(Quote-Bash $info.Spec)"
    }

    # Fast path after OTP: one WSL round-trip (control check + remote probe).
    Write-Host ">>> OTP accepted - verifying ControlMaster + probe..." -ForegroundColor Cyan
    $probe = Get-HpcHostProbeMarker -HostRole $HostRole
    $remoteCmd = "echo $($probe.Marker); hostname"
    $verifyCmd = "mkdir -p ~/.ssh/pku_hpc_cm && " +
        "ssh $script:HpcSshControlOptions -O check $(Quote-Bash $info.Spec) >/dev/null 2>&1 && " +
        "timeout 5 ssh $script:HpcSshControlOptions $(Quote-Bash $info.Spec) $(Quote-Bash $remoteCmd) 2>/dev/null"
    $output = (wsl.exe -- bash -lc $verifyCmd 2>&1 | Out-String).Trim()
    if (($LASTEXITCODE -ne 0) -or
        ($output -notmatch [regex]::Escape($probe.Marker)) -or
        ($output -notmatch $probe.ExpectedHostToken)) {
        # One short retry: ControlMaster sometimes needs a beat to settle.
        Start-Sleep -Milliseconds 150
        $output = (wsl.exe -- bash -lc $verifyCmd 2>&1 | Out-String).Trim()
        if (($LASTEXITCODE -ne 0) -or
            ($output -notmatch [regex]::Escape($probe.Marker)) -or
            ($output -notmatch $probe.ExpectedHostToken)) {
            throw "Session is not ready for $($info.Label). ControlMaster or remote probe failed."
        }
    }

    $readyMs = [DateTimeOffset]::UtcNow.ToUnixTimeMilliseconds()
    $submitted = @(Read-HpcOtpTimingEvents | Where-Object { $_.event -eq "otp_submitted" })
    if ($submitted.Count -gt 0) {
        $lastSubmitted = $submitted[-1]
        $o2Seconds = ($readyMs - [int64]$lastSubmitted.unix_ms) / 1000.0
        Write-HpcOtpTimingEvent -Event "host_ready" -HostLabel $info.HostName -O2Seconds $o2Seconds
    }
}

function Show-HpcPasswordStatus {
    if (Test-Path -LiteralPath $script:HpcCredentialPath -PathType Leaf) {
        Write-Host "Encrypted HPC password: configured"
        Write-Host "Path: $script:HpcCredentialPath"
    }
    else {
        Write-Host "Encrypted HPC password: not configured"
    }
}
