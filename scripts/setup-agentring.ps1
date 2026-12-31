[CmdletBinding()]
param()

# Call Me (agentring) entry point. All setup logic lives in the shared
# setup-api-key.ps1 (hidden input, .env merge, no key echo).

$ErrorActionPreference = 'Stop'

& (Join-Path $PSScriptRoot 'setup-api-key.ps1') -Provider agentring
