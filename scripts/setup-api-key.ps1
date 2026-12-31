[CmdletBinding()]
param(
    [Parameter(Mandatory = $true)]
    [ValidateSet('gemini', 'openai', 'claude', 'openrouter', 'nvidia', 'agentring')]
    [string]$Provider
)

$ErrorActionPreference = 'Stop'

# Shared ULTRON API-key setup helper. The setup-*.bat files in the ULTRON
# folder call this script with one whitelisted provider name:
#   gemini     -> GEMINI_API_KEY     (setup-gemini.bat)
#   openai     -> OPENAI_API_KEY     (setup-openai.bat)
#   claude     -> ANTHROPIC_API_KEY  (setup-claude.bat)
#   openrouter -> OPENROUTER_API_KEY (setup-openrouter.bat)
#   nvidia     -> NVIDIA_API_KEY     (setup-nvidia.bat)
#   agentring  -> AGENTRING_API_KEY  (setup-agentring.bat, Call Me)
#
# The key is read with hidden input (SecureString), saved only in
# backend\.env on this PC, and never printed or logged.
#
# Testability: the two pure functions below (Format-UltronEnvValue and
# Merge-UltronEnvLines) contain all value formatting and .env merging
# logic, with no file or console access. Dot-sourcing this script with
# a provider, for example:
#   . .\scripts\setup-api-key.ps1 -Provider gemini
# defines the functions and returns before the interactive setup runs,
# so the merge logic can be unit-tested under PowerShell. The contract
# is also mirrored in scripts\test_setup_helpers.py.

function Get-UltronProviderConfig {
    param([string]$ProviderName)

    switch ($ProviderName) {
        'gemini' {
            return @{
                EnvName = 'GEMINI_API_KEY'
                BatName = 'setup-gemini.bat'
                SourceShort = 'AI Studio'
                Title = 'ULTRON - Gemini cloud Operator setup'
                Underline = '------------------------------------'
                Prompt = 'Paste your Gemini API key (hidden)'
                IntroLines = @(
                    'Gemini Premium and the Gemini API are separate, Sir.'
                    'Create a free API key in Google AI Studio with the same Google'
                    'account, then paste it here. The input is hidden.'
                    'Never paste the key into chat or screenshots.'
                )
                NextStepLines = @(
                    '  1. Close the ULTRON Backend window if it is open.'
                    '  2. Start ULTRON again with start-ultron-app.bat or the Desktop icon.'
                    '  3. Open Settings.'
                    '  4. Keep Chat provider on ULTRON Brain if you want private local chat.'
                    '  5. Set Operator provider to Google Gemini, then Save settings.'
                    '  6. Press Test Operator provider.'
                )
                PrivacyLines = @(
                    'Privacy: when Gemini is the Operator provider, each Operator'
                    'screenshot is sent to Google for planning. Switch Operator back'
                    'to ULTRON Brain in Settings when you want fully local vision.'
                )
            }
        }
        'openai' {
            return @{
                EnvName = 'OPENAI_API_KEY'
                BatName = 'setup-openai.bat'
                SourceShort = 'the OpenAI Platform'
                Title = 'ULTRON - OpenAI API setup'
                Underline = '-------------------------'
                Prompt = 'Paste your OpenAI API key (hidden)'
                IntroLines = @(
                    'ChatGPT Plus and the OpenAI API are separate, Sir.'
                    'ChatGPT Plus does NOT include API access. The API has its own'
                    'billing and costs money per use, so add API billing and a'
                    'spending limit first if you have not already.'
                    'Create a key at platform.openai.com, in the API keys page,'
                    'then paste it here. The input is hidden.'
                    'No-cost options: the Gemini free tier (setup-gemini.bat) or'
                    'the built-in local ULTRON Brain, which needs no key at all.'
                    'Never paste the key into chat or screenshots.'
                )
                NextStepLines = @(
                    '  1. Close the ULTRON Backend window if it is open.'
                    '  2. Start ULTRON again with start-ultron-app.bat or the Desktop icon.'
                    '  3. Open Settings.'
                    '  4. Set Chat provider to OpenAI for cloud chat, and/or Operator'
                    '     provider to OpenAI for cloud screen control. You can keep'
                    '     Chat on ULTRON Brain if you want private local chat.'
                    '  5. Press Save settings.'
                    '  6. Press Test Chat provider or Test Operator provider,'
                    '     matching what you set in step 4.'
                )
                PrivacyLines = @(
                    'Privacy: OpenAI sees the chat text you send it. When OpenAI is'
                    'the Operator provider, each Operator screenshot is sent to'
                    'OpenAI for planning. Switch back to ULTRON Brain in Settings'
                    'when you want fully local chat and vision.'
                )
            }
        }
        'claude' {
            return @{
                EnvName = 'ANTHROPIC_API_KEY'
                BatName = 'setup-claude.bat'
                SourceShort = 'the Anthropic Console'
                Title = 'ULTRON - Anthropic Claude API setup'
                Underline = '-----------------------------------'
                Prompt = 'Paste your Anthropic Claude API key (hidden)'
                IntroLines = @(
                    'Claude Pro and the Anthropic API are separate, Sir.'
                    'Claude Pro does NOT include API access. The API has its own'
                    'billing and costs money per use, so add API credits first'
                    'if you have not already.'
                    'Create a key at console.anthropic.com, in the API Keys page,'
                    'then paste it here. The input is hidden.'
                    'No-cost options: the Gemini free tier (setup-gemini.bat) or'
                    'the built-in local ULTRON Brain, which needs no key at all.'
                    'Never paste the key into chat or screenshots.'
                )
                NextStepLines = @(
                    '  1. Close the ULTRON Backend window if it is open.'
                    '  2. Start ULTRON again with start-ultron-app.bat or the Desktop icon.'
                    '  3. Open Settings.'
                    '  4. Set Chat provider to Anthropic Claude for cloud chat, and/or'
                    '     Operator provider to Anthropic Claude for cloud screen'
                    '     control. You can keep Chat on ULTRON Brain if you want'
                    '     private local chat.'
                    '  5. Press Save settings.'
                    '  6. Press Test Chat provider or Test Operator provider,'
                    '     matching what you set in step 4.'
                )
                PrivacyLines = @(
                    'Privacy: Anthropic sees the chat text you send it. When'
                    'Anthropic Claude is the Operator provider, each Operator'
                    'screenshot is sent to Anthropic for planning. Switch back to'
                    'ULTRON Brain in Settings when you want fully local chat and vision.'
                )
            }
        }
        'openrouter' {
            return @{
                EnvName = 'OPENROUTER_API_KEY'
                BatName = 'setup-openrouter.bat'
                SourceShort = 'OpenRouter'
                Title = 'ULTRON - OpenRouter API setup'
                Underline = '-----------------------------'
                Prompt = 'Paste your OpenRouter API key (hidden)'
                IntroLines = @(
                    'OpenRouter is pay-as-you-go, Sir.'
                    'ChatGPT Plus, Claude Pro and Gemini Premium subscriptions do'
                    'NOT pay for OpenRouter. Usage is charged to OpenRouter'
                    'credits and costs money, so add credits first if needed.'
                    'Create a key at openrouter.ai, in the Keys page, then paste'
                    'it here. The input is hidden.'
                    'No-cost options: the Gemini free tier (setup-gemini.bat) or'
                    'the built-in local ULTRON Brain, which needs no key at all.'
                    'Never paste the key into chat or screenshots.'
                )
                NextStepLines = @(
                    '  1. Close the ULTRON Backend window if it is open.'
                    '  2. Start ULTRON again with start-ultron-app.bat or the Desktop icon.'
                    '  3. Open Settings.'
                    '  4. Set Chat provider to OpenRouter for cloud chat, and/or'
                    '     Operator provider to OpenRouter for cloud screen control.'
                    '     You can keep Chat on ULTRON Brain if you want private'
                    '     local chat.'
                    '  5. Press Save settings.'
                    '  6. Press Test Chat provider or Test Operator provider,'
                    '     matching what you set in step 4.'
                )
                PrivacyLines = @(
                    'Privacy: OpenRouter sees the chat text you send it and routes'
                    'it to the model company you picked. When OpenRouter is the'
                    'Operator provider, each Operator screenshot is sent the same'
                    'way. Switch back to ULTRON Brain in Settings when you want'
                    'fully local chat and vision.'
                )
            }
        }
        'nvidia' {
            return @{
                EnvName = 'NVIDIA_API_KEY'
                BatName = 'setup-nvidia.bat'
                SourceShort = 'build.nvidia.com'
                Title = 'ULTRON - NVIDIA API setup'
                Underline = '-------------------------'
                Prompt = 'Paste your NVIDIA API key (hidden)'
                IntroLines = @(
                    'NVIDIA hosts models at build.nvidia.com, Sir.'
                    'Create an API key there, then paste it here.'
                    'The input is hidden. Default chat model:'
                    'nvidia/nemotron-3.5-lightning-30b-a3b. For Operator'
                    'vision, type an exact vision model ID from'
                    'build.nvidia.com into Settings Vision model.'
                    'No-cost options: the Gemini free tier (setup-gemini.bat)'
                    'or the built-in local ULTRON Brain, which needs no key at all.'
                    'Never paste the key into chat or screenshots.'
                )
                NextStepLines = @(
                    '  1. Close the ULTRON Backend window if it is open.'
                    '  2. Start ULTRON again with start-ultron-app.bat or the Desktop icon.'
                    '  3. Open Settings.'
                    '  4. Set Chat provider to NVIDIA for cloud chat, and/or Operator'
                    '     provider to NVIDIA for cloud screen control. You can keep'
                    '     Chat on ULTRON Brain if you want private local chat.'
                    '  5. Press Save settings.'
                    '  6. Press Test Chat provider or Test Operator provider,'
                    '     matching what you set in step 4.'
                )
                PrivacyLines = @(
                    'Privacy: NVIDIA sees the chat text you send it. When NVIDIA is'
                    'the Operator provider, each Operator screenshot is sent to'
                    'NVIDIA for planning. Switch back to ULTRON Brain in Settings'
                    'when you want fully local chat and vision.'
                )
            }
        }
        'agentring' {
            return @{
                EnvName = 'AGENTRING_API_KEY'
                BatName = 'setup-agentring.bat'
                SourceShort = 'agentring.io'
                Title = 'ULTRON - Call Me (agentring) setup'
                Underline = '----------------------------------'
                Prompt = 'Paste your agentring API key (hidden)'
                IntroLines = @(
                    'Call Me lets ULTRON phone and message you, Sir,'
                    'through agentring.io (free plan: 1 phone, 10 call'
                    'minutes/month, 100 messages/day). Create an API key'
                    'at agentring.io, then paste it here. Hidden input.'
                    'Auto-triggers stay OFF until you enable them.'
                    'Never paste the key into chat or screenshots.'
                )
                NextStepLines = @(
                    '  1. Close the ULTRON Backend window if it is open.'
                    '  2. Start ULTRON again with start-ultron-app.bat or the Desktop icon.'
                    '  3. Say "call me" in chat, or press the Call Me test'
                    '     message button in the HUD.'
                    '  4. Enable auto-triggers only if you want reminder or'
                    '     completion calls; quiet hours and a daily cap apply.'
                )
                PrivacyLines = @(
                    'Privacy: the call reason/context ULTRON sends goes to'
                    'agentring to place the call. ULTRON redacts secret-looking'
                    'text and never sends your memory or API keys.'
                )
            }
        }
    }
}

function Format-UltronEnvValue {
    # Pure: format an already-validated key as a dotenv value. Normal API
    # keys need no quoting. Quote any unusual future format so dotenv
    # reads it as one value. Callers must reject whitespace and single
    # quotes before calling this.
    param([string]$PlainKey)

    if ($PlainKey -match '^[A-Za-z0-9._\-]+$') {
        return $PlainKey
    }
    return "'" + $PlainKey + "'"
}

function Merge-UltronEnvLines {
    # Pure: return the new backend\.env lines with EnvName set to Value.
    # Contract:
    #   - every other line is preserved exactly, in order (comments,
    #     blank lines and other providers' keys included);
    #   - the first existing "EnvName=" line (optional leading spaces,
    #     optional spaces around "=") is replaced in place;
    #   - duplicate EnvName lines are dropped;
    #   - a commented-out "# EnvName=" line is not a setting: it is
    #     preserved and does not count as the existing line;
    #   - if no existing line is found, "EnvName=Value" is appended,
    #     preceded by a blank line unless the file is empty or already
    #     ends with a blank line.
    param(
        [AllowEmptyCollection()]
        [string[]]$Lines,
        [string]$EnvName,
        [string]$Value
    )

    $pattern = '^\s*' + [regex]::Escape($EnvName) + '\s*='
    $updated = New-Object System.Collections.Generic.List[string]
    $replaced = $false
    foreach ($line in $Lines) {
        if ($line -match $pattern) {
            if (-not $replaced) {
                $updated.Add("$EnvName=$Value")
                $replaced = $true
            }
            # Skip duplicate lines for this key; keep every other line.
        }
        else {
            $updated.Add($line)
        }
    }
    if (-not $replaced) {
        if ($updated.Count -gt 0 -and $updated[$updated.Count - 1] -ne '') {
            $updated.Add('')
        }
        $updated.Add("$EnvName=$Value")
    }
    return ,$updated.ToArray()
}

# Dot-sourcing (for tests) only defines the functions above; the
# interactive setup below runs only when this script is executed.
if ($MyInvocation.InvocationName -eq '.') {
    return
}

$config = Get-UltronProviderConfig -ProviderName $Provider

# ULTRON root is one folder above scripts\. All paths are derived from
# this script's own location, so nested folders with spaces, parentheses
# or commas in the path still work.
$root = Split-Path -Parent $PSScriptRoot
$backendDir = Join-Path $root 'backend'
$envPath = Join-Path $backendDir '.env'
$examplePath = Join-Path $backendDir '.env.example'

Write-Host ''
Write-Host $config.Title -ForegroundColor Cyan
Write-Host $config.Underline
foreach ($introLine in $config.IntroLines) {
    Write-Host $introLine
}
Write-Host ''

$secureKey = $null
$plainKey = $null
$value = $null
$bstr = [IntPtr]::Zero

try {
    if (-not (Test-Path -LiteralPath $backendDir -PathType Container)) {
        throw "The backend folder was not found next to $($config.BatName). Extract the full ULTRON zip first."
    }

    if (-not (Test-Path -LiteralPath $envPath -PathType Leaf)) {
        if (Test-Path -LiteralPath $examplePath -PathType Leaf) {
            Copy-Item -LiteralPath $examplePath -Destination $envPath
            Write-Host 'Created backend\.env from backend\.env.example.'
        }
        else {
            [System.IO.File]::WriteAllText(
                $envPath,
                "# ULTRON backend settings. API keys belong only in this file.`r`n",
                (New-Object System.Text.UTF8Encoding($false)))
            Write-Host 'Created a new backend\.env file.'
        }
    }

    $secureKey = Read-Host $config.Prompt -AsSecureString
    if ($null -eq $secureKey -or $secureKey.Length -eq 0) {
        throw 'No key was entered, so nothing was changed.'
    }

    $bstr = [System.Runtime.InteropServices.Marshal]::SecureStringToBSTR($secureKey)
    $plainKey = [System.Runtime.InteropServices.Marshal]::PtrToStringBSTR($bstr)
    if ([string]::IsNullOrWhiteSpace($plainKey)) {
        throw 'No key was entered, so nothing was changed.'
    }
    $plainKey = $plainKey.Trim()
    if ($plainKey -match '\s') {
        throw 'That text contains spaces, so it does not look like one API key. Nothing was changed.'
    }
    if ($plainKey.Contains("'")) {
        throw "That text contains a quote character, so ULTRON did not save it. Copy only the API key from $($config.SourceShort)."
    }

    # The key is never printed or logged; it only reaches the .env file.
    $value = Format-UltronEnvValue -PlainKey $plainKey
    $lines = [System.IO.File]::ReadAllLines($envPath)
    $updated = Merge-UltronEnvLines -Lines $lines -EnvName $config.EnvName -Value $value

    $utf8NoBom = New-Object System.Text.UTF8Encoding($false)
    $envText = ($updated -join "`r`n") + "`r`n"
    [System.IO.File]::WriteAllText($envPath, $envText, $utf8NoBom)
}
catch {
    Write-Host ''
    Write-Host "Setup did not finish: $($_.Exception.Message)" -ForegroundColor Red
    Write-Host "Your key was not printed. Fix the problem above and run $($config.BatName) again."
    exit 1
}
finally {
    if ($bstr -ne [IntPtr]::Zero) {
        [System.Runtime.InteropServices.Marshal]::ZeroFreeBSTR($bstr)
    }
    $plainKey = $null
    $value = $null
    if ($null -ne $secureKey) {
        $secureKey.Dispose()
    }
}

Write-Host ''
Write-Host "Done, Sir. $($config.EnvName) was saved in backend\.env." -ForegroundColor Green
Write-Host 'The key was not shown on screen or written to a log.'
Write-Host ''
Write-Host 'Next steps:'
foreach ($nextStepLine in $config.NextStepLines) {
    Write-Host $nextStepLine
}
Write-Host ''
foreach ($privacyLine in $config.PrivacyLines) {
    Write-Host $privacyLine
}
Write-Host ''

exit 0
