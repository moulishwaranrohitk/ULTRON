# ULTRON wake-phrase listener (Windows System.Speech, grammar-limited).
#
# Privacy by design: this recognises ONLY the fixed wake phrases below
# using a grammar - it does not transcribe general speech, stores no
# audio, and sends nothing anywhere. Events go to stdout for the pet
# (one flushed line each) and, with timestamps, to logs\wake.log:
#   READY:<culture>|<recognizer name>   listening now
#   WAKE:hey:<phrase>:<confidence>      "hey ultron" family heard
#   WAKE:home:<phrase>:<confidence>     "daddy is home" heard
#   LOW:<phrase>:<confidence>           grammar match, confidence low
#   ERROR:<CODE>:<message>              fatal, then exits non-zero
#   TIMEOUT                             -Test mode, nothing heard
#   INFO:<message>                      diagnostics (pet logs it)
#
# Why this version exists: the old listener used the DEFAULT speech
# recogniser (which may not be English at all), a 0.55 confidence
# floor, and no "hey ultra" mishearing variant - so "Hey Ultron"
# (a coined word recognisers hear as "ultra") failed silently, with
# no log to diagnose it. Now an installed ENGLISH recogniser is
# chosen explicitly (en-IN first), the grammar culture matches it,
# variants are in the grammar, and every start/ready/wake/error/exit
# is logged. Confidence floor is 0.40: the grammar is a closed set
# of ~10 phrases, so a false positive only opens the command box,
# while 0.55 rejected genuine accented/coined-word wake calls.
#
# Requirements: a microphone (Windows mic privacy permission allowed
# for desktop apps) and an English speech recogniser installed in
# Windows Settings > Time & language > Speech. Started/stopped only
# by the pet (menu toggle off by default, or "Wake test"). Fixed
# script - no user text is ever interpolated into it.
param(
    [switch]$Test,
    [int]$ParentPid = 0,
    [int]$TestSeconds = 90
)
$ErrorActionPreference = 'Stop'
$script:ExitCode = 0
$script:Engine = $null

# logs\wake.log relative to the ULTRON root (parent of pet\).
$rootDir = Split-Path -Parent $PSScriptRoot
if (-not $rootDir) { $rootDir = (Get-Location).Path }
$script:LogPath = Join-Path $rootDir 'logs\wake.log'

function Write-WakeLog {
    param([string]$Event, [string]$Detail = '')
    try {
        $dir = Split-Path -Parent $script:LogPath
        if (-not (Test-Path -LiteralPath $dir)) {
            New-Item -ItemType Directory -Path $dir -Force | Out-Null
        }
        $stamp = (Get-Date).ToString('yyyy-MM-ddTHH:mm:sszzz')
        $clean = ($Detail -replace '\s+', ' ').Trim()
        if ($clean.Length -gt 500) { $clean = $clean.Substring(0, 500) }
        $line = "$stamp $Event"
        if ($clean) { $line = "$line $clean" }
        Add-Content -LiteralPath $script:LogPath -Value $line `
            -Encoding UTF8 -ErrorAction Stop
    } catch {
        # Logging must never kill the listener.
    }
}

function Send-Line {
    param([string]$Line)
    [Console]::Out.WriteLine($Line)
    [Console]::Out.Flush()
}

function Fail {
    param([string]$Code, [string]$Message)
    $clean = ($Message -replace '\s+', ' ').Trim()
    Write-WakeLog 'listener-error' "code=$Code $clean"
    Send-Line "ERROR:${Code}:$clean"
    $script:ExitCode = 1
    exit 1
}

try {
    try { [Console]::OutputEncoding = [System.Text.Encoding]::UTF8 } catch {}
    Write-WakeLog 'listener-start' `
        "pid=$PID test=$Test parentPid=$ParentPid"

    try {
        Add-Type -AssemblyName System.Speech
    } catch {
        Fail 'ASSEMBLY_MISSING' `
            "System.Speech assembly unavailable: $($_.Exception.Message)"
    }

    # --- Choose an installed ENGLISH recogniser explicitly. ---------
    # The parameterless SpeechRecognitionEngine constructor silently
    # uses the Windows default recogniser, which may be another
    # language (or missing) - English grammar phrases then never
    # match, with no error. That was the silent-failure mode.
    $installed = @(
        [System.Speech.Recognition.SpeechRecognitionEngine]::InstalledRecognizers()
    )
    $cultures = @($installed | ForEach-Object { $_.Culture.Name })
    Send-Line ("INFO:installed-recognizers=" + ($cultures -join ','))
    Write-WakeLog 'listener-recognizers' ($cultures -join ',')
    if ($installed.Count -eq 0) {
        Fail 'NO_RECOGNIZER' `
            'No speech recogniser is installed in Windows. Install an English recogniser in Settings > Time & language > Speech.'
    }
    $english = @($installed | Where-Object {
        $_.Culture.TwoLetterISOLanguageName -eq 'en'
    })
    if ($english.Count -eq 0) {
        Fail 'NO_ENGLISH_RECOGNIZER' `
            ("No English speech recogniser is installed (found: " +
             ($cultures -join ', ') +
             '). Install English in Settings > Time & language > Speech.')
    }
    $preference = @('en-IN', 'en-US', 'en-GB', 'en-AU', 'en-CA')
    $recognizer = $null
    foreach ($name in $preference) {
        $match = @($english | Where-Object { $_.Culture.Name -eq $name })
        if ($match.Count -gt 0) { $recognizer = $match[0]; break }
    }
    if ($null -eq $recognizer) { $recognizer = $english[0] }
    $cultureName = $recognizer.Culture.Name
    $recognizerName = ($recognizer.Name -replace '[|\r\n:]', '-')

    # --- Grammar: wake phrases + mishearing variants. ----------------
    # Mirror of backend/app/core/wake.py WAKE_PHRASES. "hey ultra" is
    # deliberate: recognisers hear the coined word "Ultron" as
    # "ultra". "daddy's home" (apostrophe form) is what the grammar
    # engine expects; "daddys home" covers the no-apostrophe hearing.
    $choices = New-Object System.Speech.Recognition.Choices
    $choices.Add(@(
        'hey ultron',
        'hey ultra',
        'hey ultron wake up',
        'hey ultra wake up',
        'ultron wake up',
        'ultra wake up',
        'wake up ultron',
        'wake up ultra',
        'daddy is home',
        'daddy''s home',
        'daddys home'
    ))
    $builder = New-Object System.Speech.Recognition.GrammarBuilder
    # Grammar culture MUST match the recogniser culture, otherwise
    # LoadGrammar throws or matching silently degrades.
    $builder.Culture = $recognizer.Culture
    $builder.Append($choices)
    $grammar = New-Object System.Speech.Recognition.Grammar($builder)

    $script:Engine = New-Object `
        System.Speech.Recognition.SpeechRecognitionEngine `
        -ArgumentList $recognizer
    $engine = $script:Engine
    try {
        $engine.LoadGrammar($grammar)
    } catch {
        Fail 'GRAMMAR_FAILED' `
            "Could not load wake grammar for ${cultureName}: $($_.Exception.Message)"
    }
    try {
        $engine.SetInputToDefaultAudioDevice()
    } catch {
        Fail 'MIC_UNAVAILABLE' `
            ("Default microphone unavailable (check mic privacy " +
             "permission for desktop apps): $($_.Exception.Message)")
    }
    # Snappier phrase-end detection; best-effort only.
    try {
        $engine.EndSilenceTimeoutAmbiguous = `
            [TimeSpan]::FromMilliseconds(600)
    } catch {}
    try {
        $engine.BabbleTimeout = [TimeSpan]::FromSeconds(2)
    } catch {}

    Write-WakeLog 'listener-ready' "$cultureName|$recognizerName"
    Send-Line "READY:$cultureName|$recognizerName"

    $deadline = (Get-Date).AddSeconds($TestSeconds)
    $consecutiveErrors = 0
    while ($true) {
        # Never orphan: if the pet died, exit with it.
        if ($ParentPid -gt 0 -and
            -not (Get-Process -Id $ParentPid -ErrorAction SilentlyContinue)) {
            Write-WakeLog 'listener-exit' 'reason=parent-gone'
            break
        }
        if ($Test -and (Get-Date) -ge $deadline) {
            Write-WakeLog 'listener-test-timeout' "seconds=$TestSeconds"
            Send-Line 'TIMEOUT'
            $script:ExitCode = 2
            break
        }
        $result = $null
        try {
            # Bounded wait so parent/test-deadline checks stay live;
            # a timeout returns $null, it is not an error.
            $result = $engine.Recognize([TimeSpan]::FromSeconds(5))
            $consecutiveErrors = 0
        } catch {
            $consecutiveErrors += 1
            Write-WakeLog 'listener-recognize-error' `
                "count=$consecutiveErrors $($_.Exception.Message)"
            if ($consecutiveErrors -ge 5) {
                Fail 'RECOGNIZER_FAILED' `
                    "Recogniser kept failing: $($_.Exception.Message)"
            }
            Start-Sleep -Milliseconds 500
            continue
        }
        if ($null -eq $result) { continue }
        $text = $result.Text.ToLowerInvariant()
        $confidence = $result.Confidence.ToString(
            '0.00', [System.Globalization.CultureInfo]::InvariantCulture)
        if ($result.Confidence -ge 0.40) {
            $kind = 'hey'
            if ($text -like '*daddy*home*') { $kind = 'home' }
            Write-WakeLog 'listener-wake' `
                "kind=$kind phrase=$text confidence=$confidence"
            Send-Line "WAKE:${kind}:${text}:${confidence}"
            if ($Test) { break }
        } elseif ($result.Confidence -ge 0.15) {
            # Near miss: logged (and shown in Wake test) so a too-quiet
            # or misheard wake call is diagnosable instead of silent.
            Write-WakeLog 'listener-low-confidence' `
                "phrase=$text confidence=$confidence"
            Send-Line "LOW:${text}:${confidence}"
        }
    }
} catch {
    # Fail() exits directly; anything reaching here is unexpected.
    $message = ($_.Exception.Message -replace '\s+', ' ').Trim()
    Write-WakeLog 'listener-error' "code=UNEXPECTED $message"
    try { Send-Line "ERROR:UNEXPECTED:$message" } catch {}
    $script:ExitCode = 1
} finally {
    if ($null -ne $script:Engine) {
        try { $script:Engine.Dispose() } catch {}
    }
    Write-WakeLog 'listener-exit' "code=$script:ExitCode test=$Test"
}
exit $script:ExitCode
