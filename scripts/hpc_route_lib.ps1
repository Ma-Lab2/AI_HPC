#requires -Version 5.1
# VPN-agnostic SSH-banner reachability and Windows host-route repair for PKU HPC endpoints.
Set-StrictMode -Version 2.0

$script:HpcRouteInitialized = $false
$script:HpcRouteConfigPath = $null
$script:HpcCluster = $null
$script:HpcLoginIp = $null
$script:HpcDataIp = $null
$script:HpcLoginHost = $null
$script:HpcDataHost = $null
$script:HpcTcpPort = 22
$script:HpcTcpTimeoutSec = 5
$script:HpcBannerTimeoutSec = 5
$script:HpcCredentialDirectory = Join-Path $env:LOCALAPPDATA "AI_HPC"
$script:HpcPathCacheTtlSec = 180
$script:HpcNetworkPathCacheUntil = $null
$script:HpcSessionPathCacheUntil = $null
$script:HpcPathCacheVpnFingerprint = $null
$script:HpcPathCacheCluster = $null

function Get-HpcPathCacheFilePath {
    if (-not $script:HpcRouteInitialized) {
        throw "HPC route library is not initialized."
    }
    return Join-Path $script:HpcCredentialDirectory ("path_cache_{0}.json" -f $script:HpcCluster)
}

function Read-HpcPathCacheFile {
    $path = Get-HpcPathCacheFilePath
    if (-not (Test-Path -LiteralPath $path -PathType Leaf)) {
        return $null
    }
    try {
        return (Get-Content -LiteralPath $path -Encoding UTF8 | ConvertFrom-Json)
    }
    catch {
        return $null
    }
}

function Write-HpcPathCacheFile {
    param(
        [Nullable[datetime]]$NetworkValidUntil,
        [Nullable[datetime]]$SessionValidUntil,
        [string]$VpnFingerprint
    )
    New-Item -ItemType Directory -Path $script:HpcCredentialDirectory -Force | Out-Null
    $payload = @{
        cluster = $script:HpcCluster
        network_valid_until_utc = if ($NetworkValidUntil) { $NetworkValidUntil.ToUniversalTime().ToString("o") } else { "" }
        session_valid_until_utc = if ($SessionValidUntil) { $SessionValidUntil.ToUniversalTime().ToString("o") } else { "" }
        vpn_fingerprint = $VpnFingerprint
        updated_utc = (Get-Date).ToUniversalTime().ToString("o")
    } | ConvertTo-Json
    Set-Content -LiteralPath (Get-HpcPathCacheFilePath) -Value $payload -Encoding UTF8
}

function Import-HpcPathCachesFromFile {
    $obj = Read-HpcPathCacheFile
    if ($null -eq $obj) {
        return
    }
    $fp = [string]$obj.vpn_fingerprint
    if (-not [string]::IsNullOrWhiteSpace($fp)) {
        $script:HpcPathCacheVpnFingerprint = $fp
    }
    $networkUntil = [string]$obj.network_valid_until_utc
    if (-not [string]::IsNullOrWhiteSpace($networkUntil)) {
        $script:HpcNetworkPathCacheUntil = [datetime]::Parse($networkUntil, $null, [Globalization.DateTimeStyles]::RoundtripKind)
    }
    $sessionUntil = [string]$obj.session_valid_until_utc
    if (-not [string]::IsNullOrWhiteSpace($sessionUntil)) {
        $script:HpcSessionPathCacheUntil = [datetime]::Parse($sessionUntil, $null, [Globalization.DateTimeStyles]::RoundtripKind)
    }
}

function Save-HpcPathCachesToFile {
    Write-HpcPathCacheFile -NetworkValidUntil $script:HpcNetworkPathCacheUntil `
        -SessionValidUntil $script:HpcSessionPathCacheUntil `
        -VpnFingerprint $(if ($script:HpcPathCacheVpnFingerprint) { $script:HpcPathCacheVpnFingerprint } else { Get-HpcVpnAdapterFingerprint })
}

function Get-HpcEndpointCachePath {
    param([Parameter(Mandatory = $true)][string]$Cluster)
    return Join-Path $script:HpcCredentialDirectory ("endpoints_{0}.json" -f $Cluster)
}

function Read-HpcEndpointCache {
    param([Parameter(Mandatory = $true)][string]$Cluster)
    $path = Get-HpcEndpointCachePath -Cluster $Cluster
    if (-not (Test-Path -LiteralPath $path -PathType Leaf)) {
        return $null
    }
    try {
        $obj = Get-Content -LiteralPath $path -Encoding UTF8 | ConvertFrom-Json
        $loginIp = [string]$obj.login_ip
        $dataIp = [string]$obj.data_ip
        if ([string]::IsNullOrWhiteSpace($loginIp) -or [string]::IsNullOrWhiteSpace($dataIp)) {
            return $null
        }
        return @{
            login_ip = $loginIp
            data_ip = $dataIp
            login_host = [string]$obj.login_host
            data_host = [string]$obj.data_host
            updated_utc = [string]$obj.updated_utc
        }
    }
    catch {
        return $null
    }
}

function Write-HpcEndpointCache {
    param(
        [Parameter(Mandatory = $true)][string]$Cluster,
        [Parameter(Mandatory = $true)][string]$LoginHost,
        [Parameter(Mandatory = $true)][string]$DataHost,
        [Parameter(Mandatory = $true)][string]$LoginIp,
        [Parameter(Mandatory = $true)][string]$DataIp
    )
    New-Item -ItemType Directory -Path $script:HpcCredentialDirectory -Force | Out-Null
    $payload = @{
        cluster = $Cluster
        login_host = $LoginHost
        data_host = $DataHost
        login_ip = $LoginIp
        data_ip = $DataIp
        updated_utc = (Get-Date).ToUniversalTime().ToString("o")
    } | ConvertTo-Json
    Set-Content -LiteralPath (Get-HpcEndpointCachePath -Cluster $Cluster) -Value $payload -Encoding UTF8
}

function Resolve-HpcHostIp {
    param([Parameter(Mandatory = $true)][string]$HostName)
    if ([string]::IsNullOrWhiteSpace($HostName)) {
        return $null
    }
    $sq = [string][char]39
    $quotedHost = $sq + $HostName.Replace($sq, $sq + $sq + $sq) + $sq
    $command = 'getent hosts ' + $quotedHost + ' 2>/dev/null | awk ''{print $1; exit}'''
    $output = (wsl.exe -- bash -lc $command 2>&1 | Out-String).Trim()
    if ($LASTEXITCODE -ne 0 -or [string]::IsNullOrWhiteSpace($output)) {
        return $null
    }
    $ip = ($output -split '\s+')[0]
    if ($ip -match '^\d{1,3}(\.\d{1,3}){3}$' -or $ip -match '^[0-9a-fA-F:]+$') {
        return $ip
    }
    return $null
}

function Resolve-HpcEndpointIps {
    param(
        [Parameter(Mandatory = $true)][string]$LoginHost,
        [Parameter(Mandatory = $true)][string]$DataHost,
        [string]$FallbackLoginIp = "",
        [string]$FallbackDataIp = ""
    )
    $loginIp = Resolve-HpcHostIp -HostName $LoginHost
    $dataIp = Resolve-HpcHostIp -HostName $DataHost
    if ([string]::IsNullOrWhiteSpace($loginIp)) {
        $loginIp = $FallbackLoginIp
    }
    if ([string]::IsNullOrWhiteSpace($dataIp)) {
        $dataIp = $FallbackDataIp
    }
    return @{
        LoginIp = $loginIp
        DataIp = $dataIp
    }
}

function Initialize-HpcRouteLib {
    param(
        [Parameter(Mandatory = $true)][string]$ConfigPath
    )
    if ($script:HpcRouteInitialized -and $script:HpcRouteConfigPath -eq $ConfigPath) {
        return
    }
    if (-not (Test-Path -LiteralPath $ConfigPath -PathType Leaf)) {
        throw "Config file not found: $ConfigPath"
    }
    $cfg = Get-Content -LiteralPath $ConfigPath -Encoding UTF8 | ConvertFrom-Json

    function Get-Prop($Object, [string]$Name, $Default = $null) {
        if ($null -eq $Object) { return $Default }
        if ($Object.PSObject.Properties.Name -contains $Name) { return $Object.$Name }
        return $Default
    }

    $script:HpcRouteConfigPath = $ConfigPath
    $script:HpcLoginHost = [string](Get-Prop $cfg "login_host")
    $script:HpcDataHost = [string](Get-Prop $cfg "data_host")
    $script:HpcCluster = [string](Get-Prop $cfg "cluster" "wm2")
    $endpoints = Get-Prop $cfg "hpc_endpoints"
    $fallbackLoginIp = [string](Get-Prop $endpoints "login_ip" "")
    $fallbackDataIp = [string](Get-Prop $endpoints "data_ip" "")
    $script:HpcTcpPort = [int](Get-Prop $cfg "hpc_tcp_port" 22)
    $script:HpcTcpTimeoutSec = [int](Get-Prop $cfg "hpc_tcp_timeout_sec" 3)
    $script:HpcBannerTimeoutSec = [int](Get-Prop $cfg "hpc_banner_timeout_sec" 4)

    $cache = Read-HpcEndpointCache -Cluster $script:HpcCluster
    if ($null -ne $cache -and
        $cache.login_host -eq $script:HpcLoginHost -and
        $cache.data_host -eq $script:HpcDataHost) {
        $script:HpcLoginIp = $cache.login_ip
        $script:HpcDataIp = $cache.data_ip
    }
    else {
        $resolved = Resolve-HpcEndpointIps -LoginHost $script:HpcLoginHost -DataHost $script:HpcDataHost `
            -FallbackLoginIp $fallbackLoginIp -FallbackDataIp $fallbackDataIp
        $script:HpcLoginIp = $resolved.LoginIp
        $script:HpcDataIp = $resolved.DataIp
        if (-not [string]::IsNullOrWhiteSpace($script:HpcLoginIp) -and -not [string]::IsNullOrWhiteSpace($script:HpcDataIp)) {
            Write-HpcEndpointCache -Cluster $script:HpcCluster -LoginHost $script:HpcLoginHost `
                -DataHost $script:HpcDataHost -LoginIp $script:HpcLoginIp -DataIp $script:HpcDataIp
        }
    }

    if ([string]::IsNullOrWhiteSpace($script:HpcLoginIp) -or [string]::IsNullOrWhiteSpace($script:HpcDataIp)) {
        throw "Could not resolve HPC endpoint IPs for cluster '$($script:HpcCluster)'. Run -Action doctor or check DNS/VPN."
    }

    $script:HpcRouteInitialized = $true
    Import-HpcPathCachesFromFile
}

function Refresh-HpcEndpointCache {
    if (-not $script:HpcRouteInitialized) {
        throw "HPC route library is not initialized."
    }
    $cfg = Get-Content -LiteralPath $script:HpcRouteConfigPath -Encoding UTF8 | ConvertFrom-Json
    function Get-Prop($Object, [string]$Name, $Default = $null) {
        if ($null -eq $Object) { return $Default }
        if ($Object.PSObject.Properties.Name -contains $Name) { return $Object.$Name }
        return $Default
    }
    $endpoints = Get-Prop $cfg "hpc_endpoints"
    $resolved = Resolve-HpcEndpointIps -LoginHost $script:HpcLoginHost -DataHost $script:HpcDataHost `
        -FallbackLoginIp ([string](Get-Prop $endpoints "login_ip" "")) `
        -FallbackDataIp ([string](Get-Prop $endpoints "data_ip" ""))
    if (-not [string]::IsNullOrWhiteSpace($resolved.LoginIp) -and -not [string]::IsNullOrWhiteSpace($resolved.DataIp)) {
        $script:HpcLoginIp = $resolved.LoginIp
        $script:HpcDataIp = $resolved.DataIp
        Write-HpcEndpointCache -Cluster $script:HpcCluster -LoginHost $script:HpcLoginHost `
            -DataHost $script:HpcDataHost -LoginIp $script:HpcLoginIp -DataIp $script:HpcDataIp
    }
    return @{
        LoginIp = $script:HpcLoginIp
        DataIp = $script:HpcDataIp
        CachePath = (Get-HpcEndpointCachePath -Cluster $script:HpcCluster)
    }
}

function Get-HpcEndpointIpList {
    if (-not $script:HpcRouteInitialized) {
        throw "HPC route library is not initialized."
    }
    return @($script:HpcLoginIp, $script:HpcDataIp) | Where-Object { $_ -match '^\d{1,3}(\.\d{1,3}){3}$' }
}

function Get-HpcTcpProbeTarget {
    param(
        [Parameter(Mandatory = $true)][string]$Ip,
        [Parameter(Mandatory = $true)][string]$HostName
    )
    if ($Ip -match ':') {
        return $HostName
    }
    return $Ip
}

function Test-HpcTcpPort {
    param(
        [Parameter(Mandatory = $true)][string]$Ip,
        [int]$Port = 0,
        [int]$TimeoutSec = 0
    )
    if ($Port -le 0) { $Port = $script:HpcTcpPort }
    if ($TimeoutSec -le 0) { $TimeoutSec = $script:HpcTcpTimeoutSec }
    if ([string]::IsNullOrWhiteSpace($Ip)) {
        return $false
    }
    # Use TcpClient - silent and bounded. Do NOT use Test-NetConnection here:
    # it prints "Attempting TCP connect / Waiting for response" into the OTP popup
    # and can hang for a long time.
    $client = $null
    try {
        $client = New-Object System.Net.Sockets.TcpClient
        $async = $client.BeginConnect($Ip, $Port, $null, $null)
        $ok = $async.AsyncWaitHandle.WaitOne([TimeSpan]::FromSeconds($TimeoutSec), $false)
        if (-not $ok) {
            return $false
        }
        $client.EndConnect($async)
        return $client.Connected
    }
    catch {
        return $false
    }
    finally {
        if ($null -ne $client) {
            try { $client.Close() } catch { }
        }
    }
}

function Test-HpcSshBanner {
    param(
        [Parameter(Mandatory = $true)][string]$Ip,
        [int]$Port = 0,
        [int]$TimeoutSec = 0
    )
    if ($Port -le 0) { $Port = $script:HpcTcpPort }
    if ($TimeoutSec -le 0) { $TimeoutSec = $script:HpcBannerTimeoutSec }
    if ([string]::IsNullOrWhiteSpace($Ip)) {
        return $false
    }
    $client = $null
    try {
        $client = New-Object System.Net.Sockets.TcpClient
        $async = $client.BeginConnect($Ip, $Port, $null, $null)
        if (-not $async.AsyncWaitHandle.WaitOne([TimeSpan]::FromSeconds($TimeoutSec), $false)) {
            try { $client.Close() } catch { }
            return $false
        }
        $client.EndConnect($async)
        $stream = $client.GetStream()
        $stream.ReadTimeout = [Math]::Max(1000, $TimeoutSec * 1000)
        $buffer = New-Object byte[] 256
        $read = $stream.Read($buffer, 0, $buffer.Length)
        $client.Close()
        if ($read -le 0) {
            return $false
        }
        $text = [Text.Encoding]::ASCII.GetString($buffer, 0, $read)
        return ($text -match '(?m)^SSH-')
    }
    catch {
        return $false
    }
    finally {
        if ($null -ne $client) {
            try { $client.Close() } catch { }
        }
    }
}

function Test-HpcEndpointBanner {
    param(
        [Parameter(Mandatory = $true)][string]$Ip,
        [Parameter(Mandatory = $true)][string]$HostName
    )
    $targets = @()
    if (-not [string]::IsNullOrWhiteSpace($Ip) -and $Ip -notmatch ':') {
        $targets += $Ip
    }
    if (-not [string]::IsNullOrWhiteSpace($HostName)) {
        $targets += $HostName
    }
    foreach ($target in $targets) {
        if (Test-HpcSshBanner -Ip $target) {
            return $true
        }
    }
    return $false
}

function Get-HpcNetworkProbeMap {
    $loginTcp = Test-HpcTcpPort -Ip (Get-HpcTcpProbeTarget -Ip $script:HpcLoginIp -HostName $script:HpcLoginHost)
    $dataTcp = Test-HpcTcpPort -Ip (Get-HpcTcpProbeTarget -Ip $script:HpcDataIp -HostName $script:HpcDataHost)
    # Skip banner wait when TCP already fails (banner cannot succeed).
    $loginBanner = if ($loginTcp) {
        Test-HpcEndpointBanner -Ip $script:HpcLoginIp -HostName $script:HpcLoginHost
    } else { $false }
    $dataBanner = if ($dataTcp) {
        Test-HpcEndpointBanner -Ip $script:HpcDataIp -HostName $script:HpcDataHost
    } else { $false }
    return @{
        Cluster = $script:HpcCluster
        LoginIp = $script:HpcLoginIp
        DataIp = $script:HpcDataIp
        LoginHost = $script:HpcLoginHost
        DataHost = $script:HpcDataHost
        LoginTcp = $loginTcp
        DataTcp = $dataTcp
        LoginBanner = $loginBanner
        DataBanner = $dataBanner
        Ready = ($loginBanner -and $dataBanner)
        EndpointCache = (Get-HpcEndpointCachePath -Cluster $script:HpcCluster)
    }
}

function Get-HpcWindowsHostRoute {
    param([Parameter(Mandatory = $true)][string]$DestinationIp)
    $routes = @(Get-HpcAllWindowsHostRoutes -DestinationIp $DestinationIp)
    if ($routes.Count -eq 0) {
        return $null
    }
    return $routes[0]
}

function Get-HpcAllWindowsHostRoutes {
    param([Parameter(Mandatory = $true)][string]$DestinationIp)
    $found = @()
    $lines = route print -4 2>$null | Out-String
    foreach ($line in ($lines -split "`n")) {
        $trim = $line.Trim()
        if ($trim -match "^$([regex]::Escape($DestinationIp))\s+255\.255\.255\.255\s+(\S+)\s+(\d+)\s+(\d+)") {
            $found += @{
                Destination = $DestinationIp
                Gateway = $Matches[1]
                InterfaceMetric = $Matches[2]
                InterfaceIndex = [int]$Matches[3]
            }
        }
    }
    return @($found)
}

function Get-HpcVpnAdapterFingerprint {
    $parts = @()
    try {
        $adapters = Get-NetAdapter -ErrorAction SilentlyContinue |
            Where-Object { $_.Name -match '(?i)Anycast|TAP|WireGuard|Wintun|OpenVPN|vpn|Tailscale|ZeroTier|TUN' }
        foreach ($adapter in ($adapters | Sort-Object Name)) {
            $parts += ("{0}={1}" -f $adapter.Name, $adapter.Status)
        }
    }
    catch {
        # Ignore adapter enumeration failures.
    }
    if ($parts.Count -eq 0) {
        return "no-vpn"
    }
    return ($parts -join "|")
}

function Clear-HpcPathCaches {
    $script:HpcNetworkPathCacheUntil = $null
    $script:HpcSessionPathCacheUntil = $null
    if ($script:HpcRouteInitialized) {
        Write-HpcPathCacheFile -NetworkValidUntil $null -SessionValidUntil $null -VpnFingerprint ""
    }
}

function Sync-HpcPathCacheVpnFingerprint {
    Import-HpcPathCachesFromFile
    $fingerprint = Get-HpcVpnAdapterFingerprint
    if ($null -ne $script:HpcPathCacheVpnFingerprint -and $script:HpcPathCacheVpnFingerprint -ne $fingerprint) {
        Clear-HpcPathCaches
    }
    $script:HpcPathCacheVpnFingerprint = $fingerprint
}

function Set-HpcNetworkPathCacheValid {
    $script:HpcPathCacheVpnFingerprint = Get-HpcVpnAdapterFingerprint
    $script:HpcNetworkPathCacheUntil = (Get-Date).AddSeconds($script:HpcPathCacheTtlSec)
    Save-HpcPathCachesToFile
}

function Test-HpcNetworkPathCacheValid {
    if ($null -eq $script:HpcNetworkPathCacheUntil) {
        return $false
    }
    return (Get-Date) -lt $script:HpcNetworkPathCacheUntil
}

function Set-HpcSessionPathCacheValid {
    $script:HpcPathCacheVpnFingerprint = Get-HpcVpnAdapterFingerprint
    $script:HpcSessionPathCacheUntil = (Get-Date).AddSeconds($script:HpcPathCacheTtlSec)
    if ($null -eq $script:HpcNetworkPathCacheUntil -or (Get-Date) -ge $script:HpcNetworkPathCacheUntil) {
        $script:HpcNetworkPathCacheUntil = $script:HpcSessionPathCacheUntil
    }
    Save-HpcPathCachesToFile
}

function Test-HpcSessionPathCacheValid {
    if ($null -eq $script:HpcSessionPathCacheUntil) {
        return $false
    }
    return (Get-Date) -lt $script:HpcSessionPathCacheUntil
}

function Reset-HpcPathCaches {
    Clear-HpcPathCaches
    $script:HpcPathCacheVpnFingerprint = $null
}

function Get-HpcWindowsHostRoutesForEndpoints {
    # Emit each route as its own pipeline object so `@()` at call sites works
    # (avoid return-array / unary-comma nesting under StrictMode).
    foreach ($ip in @(Get-HpcEndpointIpList)) {
        foreach ($route in @(Get-HpcAllWindowsHostRoutes -DestinationIp $ip)) {
            Write-Output $route
        }
    }
}

function Test-HpcHostRoutesGatewayValid {
    $routes = @(Get-HpcWindowsHostRoutesForEndpoints)
    if ($routes.Count -eq 0) {
        return $true
    }
    $validGateways = @{}
    foreach ($candidate in (Get-HpcRouteCandidates)) {
        $validGateways[$candidate.Gateway] = $true
    }
    foreach ($route in $routes) {
        if (-not $validGateways.ContainsKey($route.Gateway)) {
            return $false
        }
    }
    return $true
}

function Clear-HpcStaleHostRoutesIfNeeded {
    $reasons = @()
    $routes = @(Get-HpcWindowsHostRoutesForEndpoints)
    $gatewaysValid = Test-HpcHostRoutesGatewayValid
    $probe = Get-HpcNetworkProbeMap

    if ($routes.Count -gt 0 -and -not $gatewaysValid) {
        $reasons += "host_route_gateway_not_in_candidates"
    }
    if (-not $probe.Ready) {
        $reasons += "banner_probe_failed"
    }
    if ($reasons.Count -eq 0) {
        return @{
            Stale = $false
            Cleared = @()
            NeedsElevation = $false
            Reasons = @()
            Probe = $probe
        }
    }

    $clearResult = Clear-HpcHostRoutes
    Start-Sleep -Milliseconds 200
    return @{
        Stale = $true
        Cleared = @($clearResult.Removed)
        NeedsElevation = [bool]$clearResult.NeedsElevation
        Reasons = $reasons
        Probe = (Get-HpcNetworkProbeMap)
    }
}

function Test-HpcProcessIsAdmin {
    $identity = [Security.Principal.WindowsIdentity]::GetCurrent()
    $principal = New-Object Security.Principal.WindowsPrincipal($identity)
    return $principal.IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)
}

function Test-HpcRouteNeedsElevation {
    param(
        [Parameter(Mandatory = $true)][int]$ExitCode,
        [string]$Message = ""
    )
    if ($ExitCode -eq 0) {
        return $false
    }
    if (Test-HpcProcessIsAdmin) {
        return $false
    }
    # Non-admin + failed route mutate => request UAC.
    # Do not match localized Chinese text here (console encoding garbles it).
    return $true
}

function Remove-HpcWindowsHostRoute {
    param([Parameter(Mandatory = $true)][string]$DestinationIp)
    # Windows can keep multiple /32s for the same destination (different gateways).
    # Delete until none remain.
    $removedAny = $false
    $needsElevation = $false
    for ($i = 0; $i -lt 8; $i++) {
        $existing = Get-HpcWindowsHostRoute -DestinationIp $DestinationIp
        if ($null -eq $existing) {
            break
        }
        $outFile = [IO.Path]::GetTempFileName()
        $errFile = [IO.Path]::GetTempFileName()
        try {
            $proc = Start-Process -FilePath "route.exe" -ArgumentList @("delete", $DestinationIp) -Wait -PassThru -NoNewWindow `
                -RedirectStandardOutput $outFile -RedirectStandardError $errFile
            $stderr = [string](Get-Content -LiteralPath $errFile -Raw -ErrorAction SilentlyContinue)
            $stdout = [string](Get-Content -LiteralPath $outFile -Raw -ErrorAction SilentlyContinue)
            $combined = (($stderr + " " + $stdout)).Trim()
            $exitCode = if ($null -ne $proc) { [int]$proc.ExitCode } else { -1 }
            if ($exitCode -eq 0) {
                $removedAny = $true
            }
            else {
                if (Test-HpcRouteNeedsElevation -ExitCode $exitCode -Message $combined) {
                    $needsElevation = $true
                }
                break
            }
        }
        finally {
            Remove-Item -LiteralPath $outFile, $errFile -Force -ErrorAction SilentlyContinue
        }
    }
    return @{
        Removed = $removedAny
        NeedsElevation = $needsElevation
    }
}

function Add-HpcWindowsHostRoute {
    param(
        [Parameter(Mandatory = $true)][string]$DestinationIp,
        [Parameter(Mandatory = $true)][string]$Gateway,
        [Parameter(Mandatory = $true)][int]$InterfaceIndex,
        [switch]$Persistent
    )
    $args = @("add", $DestinationIp, "mask", "255.255.255.255", $Gateway, "metric", "1", "if", "$InterfaceIndex")
    if ($Persistent) {
        $args = @("-p") + $args
    }
    $outFile = [IO.Path]::GetTempFileName()
    $errFile = [IO.Path]::GetTempFileName()
    try {
        $proc = Start-Process -FilePath "route.exe" -ArgumentList $args -Wait -PassThru -NoNewWindow `
            -RedirectStandardOutput $outFile -RedirectStandardError $errFile
        $stderr = [string](Get-Content -LiteralPath $errFile -Raw -ErrorAction SilentlyContinue)
        $stdout = [string](Get-Content -LiteralPath $outFile -Raw -ErrorAction SilentlyContinue)
        $combined = (($stderr + " " + $stdout)).Trim()
        $exitCode = if ($null -ne $proc) { [int]$proc.ExitCode } else { -1 }
        return @{
            Success = ($exitCode -eq 0)
            ExitCode = $exitCode
            NeedsElevation = (Test-HpcRouteNeedsElevation -ExitCode $exitCode -Message $combined)
            Message = $combined
        }
    }
    finally {
        Remove-Item -LiteralPath $outFile, $errFile -Force -ErrorAction SilentlyContinue
    }
}

function Get-HpcRouteCandidates {
    $seen = @{}
    $candidates = @()

    try {
        $configs = Get-NetIPConfiguration -ErrorAction SilentlyContinue |
            Where-Object { $null -ne $_.IPv4DefaultGateway -and $_.IPv4DefaultGateway.NextHop }
        foreach ($cfg in $configs) {
            $gw = [string]$cfg.IPv4DefaultGateway.NextHop
            $ifIdx = [int]$cfg.IPv4DefaultGateway.InterfaceIndex
            $alias = [string]$cfg.InterfaceAlias
            if ([string]::IsNullOrWhiteSpace($gw) -or $ifIdx -le 0) { continue }
            $key = "$gw|$ifIdx"
            if ($seen.ContainsKey($key)) { continue }
            $seen[$key] = $true
            # Classify by adapter name only - do not treat all 10.x gateways as VPN
            # (campus WLAN often uses 10.x and must stay preferred for HPC SSH).
            $isVpn = ($alias -match '(?i)Anycast|TAP|WireGuard|Wintun|OpenVPN|vpn|Tailscale|ZeroTier|TUN')
            $kind = if ($isVpn) { "vpn" } else { "default" }
            $candidates += [pscustomobject]@{
                Gateway = $gw
                InterfaceIndex = $ifIdx
                Label = $alias
                Kind = $kind
            }
        }
    }
    catch {
        # Fallback when Get-NetIPConfiguration is unavailable.
    }

    if ($candidates.Count -eq 0) {
        $routeText = route print -4 2>$null | Out-String
        if ($routeText -match "0\.0\.0\.0\s+0\.0\.0\.0\s+(\S+)\s+\d+\s+(\d+)") {
            $candidates += [pscustomobject]@{
                Gateway = $Matches[1]
                InterfaceIndex = [int]$Matches[2]
                Label = "default-route"
                Kind = "default"
            }
        }
    }

    # Prefer non-VPN (campus WLAN) first; still try VPN candidates for off-campus campus VPN.
    return @(
        $candidates | Sort-Object @{ Expression = { if ($_.Kind -eq "vpn") { 1 } else { 0 } } }, InterfaceIndex
    )
}

function Clear-HpcHostRoutes {
    $removed = @()
    $needsElevation = $false
    foreach ($ip in (Get-HpcEndpointIpList)) {
        $result = Remove-HpcWindowsHostRoute -DestinationIp $ip
        if ($result.Removed) {
            $removed += $ip
        }
        if ($result.NeedsElevation) {
            $needsElevation = $true
        }
    }
    return @{
        Removed = $removed
        NeedsElevation = $needsElevation
    }
}

function Repair-HpcNetworkPath {
    param([switch]$Persistent)

    # Entry validation: stale /32 gateway or banner failure => clear before trusting reachability.
    $entry = Clear-HpcStaleHostRoutesIfNeeded
    if ($entry.NeedsElevation) {
        return @{
            Success = $false
            Action = "needs_elevation_to_clear_stale_routes"
            Cleared = $entry.Cleared
            NeedsElevation = $true
            Probe = $entry.Probe
            Candidates = (Get-HpcRouteCandidates)
            RoutesApplied = @()
        }
    }

    $probe = $entry.Probe
    if ($probe.Ready) {
        $action = if ($entry.Stale) { "cleared_stale_host_routes" } else { "already_reachable" }
        return @{
            Success = $true
            Action = $action
            Cleared = $entry.Cleared
            Probe = $probe
            RoutesApplied = @()
            NeedsElevation = $false
        }
    }

    Refresh-HpcEndpointCache | Out-Null
    $probe = Get-HpcNetworkProbeMap
    if ($probe.Ready) {
        return @{
            Success = $true
            Action = "refreshed_endpoint_cache"
            Probe = $probe
            RoutesApplied = @()
            NeedsElevation = $false
        }
    }

    # Banner still failed (TCP may look ok under a bad VPN path). Clear any remaining /32s.
    $clearResult = Clear-HpcHostRoutes
    $needsElevation = [bool]$clearResult.NeedsElevation
    if ($needsElevation) {
        return @{
            Success = $false
            Action = "needs_elevation_to_clear_routes"
            Cleared = $clearResult.Removed
            NeedsElevation = $true
            Probe = Get-HpcNetworkProbeMap
            Candidates = (Get-HpcRouteCandidates)
            RoutesApplied = @()
        }
    }
    Start-Sleep -Milliseconds 300
    $probe = Get-HpcNetworkProbeMap
    if ($probe.Ready) {
        return @{
            Success = $true
            Action = "cleared_stale_host_routes"
            Cleared = $clearResult.Removed
            Probe = $probe
            RoutesApplied = @()
            NeedsElevation = $false
        }
    }

    $candidates = @(Get-HpcRouteCandidates)
    # On campus with WLAN + Anycast both up: only pin /32 via non-VPN gateways.
    # Trying Anycast /32 makes SSH worse (TCP ok, banner/kex reset). Off-campus
    # (no non-VPN gateway) falls through to VPN candidates.
    $nonVpn = @($candidates | Where-Object { $_.Kind -ne "vpn" })
    if ($nonVpn.Count -gt 0) {
        $candidates = $nonVpn
    }
    $routesApplied = @()
    foreach ($candidate in $candidates) {
        # Ensure only this candidate's /32s exist (avoid WLAN+VPN duplicates).
        $clearBefore = Clear-HpcHostRoutes
        if ($clearBefore.NeedsElevation) {
            $needsElevation = $true
            break
        }
        $batchOk = $true
        $routesApplied = @()
        foreach ($ip in (Get-HpcEndpointIpList)) {
            $add = Add-HpcWindowsHostRoute -DestinationIp $ip -Gateway $candidate.Gateway `
                -InterfaceIndex $candidate.InterfaceIndex -Persistent:$Persistent
            if ($add.NeedsElevation) { $needsElevation = $true }
            if (-not $add.Success) {
                $batchOk = $false
                break
            }
            $routesApplied += "$ip -> $($candidate.Gateway) if $($candidate.InterfaceIndex) ($($candidate.Label))"
        }
        if (-not $batchOk) {
            Clear-HpcHostRoutes | Out-Null
            if ($needsElevation) {
                break
            }
            continue
        }

        Start-Sleep -Milliseconds 200
        $probe = Get-HpcNetworkProbeMap
        if ($probe.Ready) {
            return @{
                Success = $true
                Action = "applied_host_routes"
                Via = $candidate
                Probe = $probe
                RoutesApplied = $routesApplied
                NeedsElevation = $false
            }
        }

        Clear-HpcHostRoutes | Out-Null
    }

    return @{
        Success = $false
        Action = "unreachable"
        NeedsElevation = $needsElevation
        Probe = Get-HpcNetworkProbeMap
        Candidates = @(Get-HpcRouteCandidates)
        RoutesApplied = @()
    }
}

function Show-HpcNetworkDiagnostics {
    param($RepairResult = $null)

    $probe = if ($null -ne $RepairResult -and $RepairResult.Probe) { $RepairResult.Probe } else { Get-HpcNetworkProbeMap }
    Write-Host ("HPC path probe (cluster={0}, port {1}, tcp/banner timeout {2}s/{3}s):" -f `
        $probe.Cluster, $script:HpcTcpPort, $script:HpcTcpTimeoutSec, $script:HpcBannerTimeoutSec)
    Write-Host ("  endpoint cache: {0}" -f $probe.EndpointCache)
    $loginTcp = if ($probe.LoginTcp) { "ok" } else { "fail" }
    $dataTcp = if ($probe.DataTcp) { "ok" } else { "fail" }
    $loginBanner = if ($probe.LoginBanner) { "ok" } else { "fail" }
    $dataBanner = if ($probe.DataBanner) { "ok" } else { "fail" }
    Write-Host ("  login {0} ({1}) -> tcp={2} banner={3}" -f $probe.LoginHost, $probe.LoginIp, $loginTcp, $loginBanner)
    Write-Host ("  data  {0} ({1}) -> tcp={2} banner={3}" -f $probe.DataHost, $probe.DataIp, $dataTcp, $dataBanner)

    foreach ($ip in (Get-HpcEndpointIpList)) {
        $route = Get-HpcWindowsHostRoute -DestinationIp $ip
        if ($null -ne $route) {
            Write-Host ("  host route {0} -> gw {1} if {2}" -f $ip, $route.Gateway, $route.InterfaceIndex)
        }
    }

    Write-Host "Route candidates:"
    foreach ($c in (Get-HpcRouteCandidates)) {
        Write-Host ("  [{0}] gw={1} if={2} ({3})" -f $c.Kind, $c.Gateway, $c.InterfaceIndex, $c.Label)
    }

    if ($null -ne $RepairResult) {
        Write-Host ("Repair action: {0}" -f $RepairResult.Action)
        if ($RepairResult.RoutesApplied -and $RepairResult.RoutesApplied.Count -gt 0) {
            Write-Host "Applied routes:"
            $RepairResult.RoutesApplied | ForEach-Object { Write-Host "  $_" }
        }
    }
}

function Get-HpcElevatedRepairStageDir {
    return Join-Path $script:HpcCredentialDirectory "elevated_repair"
}

function Assert-HpcNativeWindowsPath {
    param([Parameter(Mandatory = $true)][string]$Path)
    $full = [IO.Path]::GetFullPath($Path)
    if ($full -match '^\\\\') {
        throw "Elevated repair requires a native Windows path, not UNC: $full"
    }
}

function Stage-HpcElevatedRepairBundle {
    param(
        [Parameter(Mandatory = $true)][string]$ConfigPath,
        [Parameter(Mandatory = $true)][string]$ScriptsSourceDir
    )

    $stageDir = Get-HpcElevatedRepairStageDir
    New-Item -ItemType Directory -Path $stageDir -Force | Out-Null
    Assert-HpcNativeWindowsPath -Path $stageDir

    foreach ($name in @("hpc_repair_routes_elevated.ps1", "hpc_route_lib.ps1")) {
        $src = Join-Path $ScriptsSourceDir $name
        if (-not (Test-Path -LiteralPath $src -PathType Leaf)) {
            throw "Cannot stage elevated repair bundle: missing $name at $src"
        }
        Copy-Item -LiteralPath $src -Destination (Join-Path $stageDir $name) -Force
    }

    if (-not (Test-Path -LiteralPath $ConfigPath -PathType Leaf)) {
        throw "Cannot stage elevated repair bundle: config not found: $ConfigPath"
    }
    $configLeaf = Split-Path -Leaf $ConfigPath
    $stagedConfig = Join-Path $stageDir $configLeaf
    Copy-Item -LiteralPath $ConfigPath -Destination $stagedConfig -Force

    $helper = Join-Path $stageDir "hpc_repair_routes_elevated.ps1"
    return @{
        HelperPath = $helper
        ConfigPath = $stagedConfig
    }
}

function Invoke-HpcElevatedRouteRepair {
    param(
        [string]$ConfigPath,
        [switch]$Persistent
    )

    if ([string]::IsNullOrWhiteSpace($ConfigPath)) {
        throw "ConfigPath is required for elevated route repair."
    }
    $staged = Stage-HpcElevatedRepairBundle -ConfigPath $ConfigPath -ScriptsSourceDir $PSScriptRoot
    Write-Host "Requesting administrator approval to repair HPC host routes..." -ForegroundColor Yellow
    # Persistent /32s survive reboot/VPN flaps better than ephemeral ones.
    if (-not $PSBoundParameters.ContainsKey("Persistent")) {
        $Persistent = $true
    }
    $argList = @(
        "-NoProfile", "-ExecutionPolicy", "Bypass",
        "-File", $staged.HelperPath,
        "-Config", $staged.ConfigPath
    )
    if ($Persistent) {
        $argList += "-Persistent"
    }
    $proc = Start-Process -FilePath "powershell.exe" -Verb RunAs -Wait -PassThru -ArgumentList $argList
    return ($proc.ExitCode -eq 0)
}

function Ensure-HpcNetworkPath {
    param(
        [switch]$Quiet,
        [switch]$AllowElevation,
        [string]$ConfigPath = ""
    )

    Sync-HpcPathCacheVpnFingerprint
    if (Test-HpcNetworkPathCacheValid) {
        if (-not $Quiet) {
            Write-Host "HPC network path ready (cached SSH banner check)." -ForegroundColor DarkGray
        }
        return $true
    }

    if (-not $Quiet) {
        Write-Host "Checking HPC SSH path (silent TCP + banner probe)..." -ForegroundColor Cyan
    }
    $repair = Repair-HpcNetworkPath
    if ($repair.Success) {
        Set-HpcNetworkPathCacheValid
        if (-not $Quiet) {
            if ($repair.Action -eq "already_reachable") {
                Write-Host "HPC network path ready (SSH banner reachable on login and data)."
            }
            else {
                Write-Host ("HPC network path repaired ({0})." -f $repair.Action)
            }
        }
        return $true
    }

    if ($repair.NeedsElevation -and $AllowElevation) {
        if (-not $Quiet) {
            Write-Host "Host routes need administrator approval (UAC)..." -ForegroundColor Yellow
        }
        if (Invoke-HpcElevatedRouteRepair -ConfigPath $ConfigPath) {
            if (-not $Quiet) {
                Write-Host "Re-checking SSH banner after elevated route repair..." -ForegroundColor Cyan
            }
            $repair = Repair-HpcNetworkPath
            if ($repair.Success) {
                Set-HpcNetworkPathCacheValid
                if (-not $Quiet) {
                    Write-Host "HPC network path repaired after elevated route repair."
                }
                return $true
            }
        }
    }

    Reset-HpcPathCaches
    if (-not $Quiet) {
        Write-Host "HPC network path is not reachable after automatic route repair (SSH banner failed)." -ForegroundColor Red
        Show-HpcNetworkDiagnostics -RepairResult $repair
        Write-Host ""
        if ($repair.NeedsElevation) {
            Write-Host "Route repair requires administrator. Run:" -ForegroundColor Yellow
            Write-Host "  ./scripts/hpc.sh --cluster <cluster> --action repair-routes-elevated" -ForegroundColor Yellow
        }
        Write-Host "Tip: some VPNs accept TCP:22 but reset SSH. The harness will try campus gateways first." -ForegroundColor Yellow
        foreach ($c in $repair.Candidates) {
            foreach ($ip in (Get-HpcEndpointIpList)) {
                Write-Host ("  route -p add {0} mask 255.255.255.255 {1} metric 1 if {2}  # {3}" -f $ip, $c.Gateway, $c.InterfaceIndex, $c.Label) -ForegroundColor DarkYellow
            }
        }
    }
    return $false
}
