#requires -Version 5.1
Set-StrictMode -Version 2.0

function Convert-HpcHumanSizeToBytes {
    param([Parameter(Mandatory = $true)][string]$Token)

    $value = $Token.Trim()
    if (-not $value -or $value -eq "-") {
        return 0
    }
    if ($value -match '^([0-9]*\.?[0-9]+)\s*([KMGTkmgt]?)(?:i?B|bytes?)?$') {
        $number = [double]$Matches[1]
        $suffix = $Matches[2].ToUpper()
        $multipliers = @{
            ""  = 1
            "K" = 1024
            "M" = [math]::Pow(1024, 2)
            "G" = [math]::Pow(1024, 3)
            "T" = [math]::Pow(1024, 4)
            "P" = [math]::Pow(1024, 5)
            "E" = [math]::Pow(1024, 6)
        }
        if (-not $multipliers.ContainsKey($suffix)) {
            return [int64]$number
        }
        return [int64][math]::Round($number * $multipliers[$suffix])
    }
    return [int64][double]$value
}

function Convert-HpcBytesToHuman {
    param([Parameter(Mandatory = $true)][int64]$NumBytes)

    $units = @("B", "KB", "MB", "GB", "TB")
    $value = [double]$NumBytes
    foreach ($unit in $units) {
        if ($value -lt 1024.0 -or $unit -eq $units[-1]) {
            return ("{0:N2} {1}" -f $value, $unit)
        }
        $value /= 1024.0
    }
    return ("{0:N2} TB" -f $value)
}

function New-HpcQuotaPayload {
    param(
        [Parameter(Mandatory = $true)][string]$Filesystem,
        [Parameter(Mandatory = $true)][string]$UsedHuman,
        [Parameter(Mandatory = $true)][string]$LimitHuman,
        [Parameter(Mandatory = $true)][string]$QueryCommand,
        [string]$Cluster = "",
        [string]$Format = ""
    )

    $usedBytes = Convert-HpcHumanSizeToBytes -Token $UsedHuman
    $limitBytes = Convert-HpcHumanSizeToBytes -Token $LimitHuman
    $freeBytes = if ($limitBytes -gt 0) { [int64]([math]::Max($limitBytes - $usedBytes, 0)) } else { $null }
    $usedPercent = if ($limitBytes -gt 0) { [math]::Round(100.0 * $usedBytes / $limitBytes, 2) } else { $null }

    return [ordered]@{
        status        = "ok"
        cluster       = $Cluster
        query_command = $QueryCommand
        format        = $Format
        filesystem    = $Filesystem
        used_bytes    = $usedBytes
        limit_bytes   = $limitBytes
        free_bytes    = $freeBytes
        used_human    = $UsedHuman
        limit_human   = $LimitHuman
        free_human    = if ($null -ne $freeBytes) { Convert-HpcBytesToHuman -NumBytes $freeBytes } else { $null }
        used_percent  = $usedPercent
    }
}

function Parse-LustreQuotaOutput {
    param(
        [Parameter(Mandatory = $true)][string]$Text,
        [Parameter(Mandatory = $true)][string]$QueryCommand,
        [string]$Cluster = ""
    )

    foreach ($line in ($Text -split "`r?`n")) {
        $stripped = $line.Trim()
        if (-not $stripped.StartsWith("/lustre")) {
            continue
        }
        $parts = $stripped -split '\s+'
        if ($parts.Count -lt 4) {
            continue
        }
        return New-HpcQuotaPayload -Filesystem $parts[0] -UsedHuman $parts[1] -LimitHuman $parts[3] `
            -QueryCommand $QueryCommand -Cluster $Cluster -Format "lustre"
    }
    return $null
}

function Parse-GpfsQuotaOutput {
    param(
        [Parameter(Mandatory = $true)][string]$Text,
        [Parameter(Mandatory = $true)][string]$QueryCommand,
        [string]$Cluster = ""
    )

    foreach ($line in ($Text -split "`r?`n")) {
        $stripped = $line.Trim()
        if (-not $stripped -or $stripped.StartsWith("Filesystem") -or $stripped.StartsWith("Block Limits")) {
            continue
        }
        $parts = $stripped -split '\s+'
        if ($parts.Count -lt 6) {
            continue
        }
        if ($parts[2] -ne "USR") {
            continue
        }
        return New-HpcQuotaPayload -Filesystem $parts[0] -UsedHuman $parts[3] -LimitHuman $parts[4] `
            -QueryCommand $QueryCommand -Cluster $Cluster -Format "gpfs"
    }
    return $null
}

function ConvertTo-HpcQuotaJson {
    param(
        [Parameter(Mandatory = $true)][string]$Text,
        [Parameter(Mandatory = $true)][string]$QueryCommand,
        [string]$Cluster = ""
    )

    $lustre = Parse-LustreQuotaOutput -Text $Text -QueryCommand $QueryCommand -Cluster $Cluster
    if ($null -ne $lustre) {
        return $lustre
    }

    $gpfs = Parse-GpfsQuotaOutput -Text $Text -QueryCommand $QueryCommand -Cluster $Cluster
    if ($null -ne $gpfs) {
        return $gpfs
    }

    return [ordered]@{
        status        = "parse_failed"
        cluster       = $Cluster
        query_command = $QueryCommand
        raw_output    = $Text.Trim()
    }
}
