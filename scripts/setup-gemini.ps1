[CmdletBinding()]
param()

# Legacy Gemini entry point, kept so setup-gemini.bat works exactly as
# before. All setup logic now lives in the shared setup-api-key.ps1,
# which reproduces the Gemini prompts, messages and next steps
# unchanged and also serves OpenAI, Claude and OpenRouter.
# The shared script ends with exit 0 or exit 1, which also ends this
# PowerShell process with the same code setup-gemini.bat expects.

$ErrorActionPreference = 'Stop'

& (Join-Path $PSScriptRoot 'setup-api-key.ps1') -Provider gemini
