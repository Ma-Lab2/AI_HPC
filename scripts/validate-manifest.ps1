#requires -Version 5.1
<#
.SYNOPSIS
  Validate an hpc_transfer.toml against AI_HPC hpc_transfer.v1.

.EXAMPLE
  .\scripts\validate-manifest.ps1 -ManifestPath D:\code\Simulation\cases\_pilot\hpc_transfer.toml
#>
[CmdletBinding()]
param(
    [Parameter(Mandatory = $true)]
    [string]$ManifestPath,

    [string]$SchemaPath = ""
)

Set-StrictMode -Version 2.0
$ErrorActionPreference = "Stop"

$RepoRoot = Split-Path -Parent $PSScriptRoot
$PyScript = Join-Path $PSScriptRoot "validate_manifest.py"
if (-not (Test-Path -LiteralPath $PyScript)) {
    throw "Missing validator script: $PyScript"
}

$manifestFull = [IO.Path]::GetFullPath($ManifestPath)
if (-not (Test-Path -LiteralPath $manifestFull)) {
    throw "Manifest not found: $manifestFull"
}

if ([string]::IsNullOrWhiteSpace($SchemaPath)) {
    $SchemaPath = Join-Path $RepoRoot "schemas\hpc_transfer.v1.json"
}
$schemaFull = [IO.Path]::GetFullPath($SchemaPath)
if (-not (Test-Path -LiteralPath $schemaFull)) {
    throw "Schema not found: $schemaFull"
}

function Resolve-PythonExe {
    $py = Get-Command py -ErrorAction SilentlyContinue
    if ($py) {
        try {
            $exe = & py -3 -c "import sys; print(sys.executable)" 2>$null
            if ($LASTEXITCODE -eq 0 -and -not [string]::IsNullOrWhiteSpace($exe)) {
                return $exe.Trim()
            }
        }
        catch { }
    }
    foreach ($name in @("python", "python3")) {
        $cmd = Get-Command $name -ErrorAction SilentlyContinue
        if ($cmd) {
            return $cmd.Source
        }
    }
    return $null
}

$pythonExe = Resolve-PythonExe
if (-not $pythonExe) {
    Write-Error "No suitable Python found (need 3.11+ with tomllib, or tomli installed)."
    exit 2
}

$argList = @(
    $PyScript,
    $manifestFull,
    "--schema",
    $schemaFull
)

$p = Start-Process -FilePath $pythonExe -ArgumentList $argList -NoNewWindow -Wait -PassThru
$code = $p.ExitCode
if ($null -eq $code) {
    $code = 2
}
exit [int]$code
