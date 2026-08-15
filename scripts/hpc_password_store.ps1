#requires -Version 5.1
# Portal password DPAPI adapter — single encryption format for WSL store/retrieve and residual set/status/clear.
Set-StrictMode -Version 2.0

$script:HpcCredentialDirectory = Join-Path $env:LOCALAPPDATA "AI_HPC"
$script:HpcPortalPasswordPath = Join-Path $script:HpcCredentialDirectory "hpc_password.dpapi"

function Get-HpcPortalPasswordPath {
    return $script:HpcPortalPasswordPath
}

function Test-HpcPortalPasswordConfigured {
    return Test-Path -LiteralPath $script:HpcPortalPasswordPath -PathType Leaf
}

function Set-HpcPortalPasswordPlain {
    param(
        [Parameter(Mandatory = $true)]
        [string]$PlainText
    )
    if ([string]::IsNullOrEmpty($PlainText)) {
        throw "empty password"
    }
    New-Item -ItemType Directory -Path $script:HpcCredentialDirectory -Force | Out-Null
    $secure = ConvertTo-SecureString -String $PlainText -AsPlainText -Force
    $encrypted = ConvertFrom-SecureString $secure
    Set-Content -LiteralPath $script:HpcPortalPasswordPath -Value $encrypted -Encoding ASCII
}

function Set-HpcPortalPasswordSecure {
    param(
        [Parameter(Mandatory = $true)]
        [SecureString]$SecurePassword
    )
    if ($null -eq $SecurePassword) {
        throw "empty password"
    }
    New-Item -ItemType Directory -Path $script:HpcCredentialDirectory -Force | Out-Null
    $encrypted = ConvertFrom-SecureString $SecurePassword
    Set-Content -LiteralPath $script:HpcPortalPasswordPath -Value $encrypted -Encoding ASCII
}

function Clear-HpcPortalPassword {
    if (Test-HpcPortalPasswordConfigured) {
        Remove-Item -LiteralPath $script:HpcPortalPasswordPath -Force
        return $true
    }
    return $false
}

function Get-HpcPortalPasswordPlain {
    if (-not (Test-HpcPortalPasswordConfigured)) {
        throw "DPAPI password missing."
    }
    $enc = (Get-Content -LiteralPath $script:HpcPortalPasswordPath -Raw -Encoding ASCII).Trim()
    $sec = ConvertTo-SecureString $enc
    $ptr = [Runtime.InteropServices.Marshal]::SecureStringToBSTR($sec)
    try {
        $plain = [Runtime.InteropServices.Marshal]::PtrToStringBSTR($ptr)
        [Console]::Out.Write($plain)
    } finally {
        [Runtime.InteropServices.Marshal]::ZeroFreeBSTR($ptr)
    }
}
