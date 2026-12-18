[CmdletBinding()]
param([switch]$DryRun)
$ErrorActionPreference = 'Stop'
& (Join-Path $PSScriptRoot 'install.ps1') -Uninstall -DryRun:$DryRun
