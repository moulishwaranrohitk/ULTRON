# ULTRON hidden launcher (v0.7.0).
#
# Normal launch opens ONLY the app window + desktop pet:
#   - no launcher CMD window stays open (started hidden via
#     scripts\launch-ultron-hidden.vbs, which the Desktop shortcut and
#     start-ultron-app.bat both use)
#   - no backend CMD window (backend runs hidden via pythonw,
#     output to logs\backend.log + logs\backend.err.log,
#     pid in logs\backend.pid)
#   - no pip install on every launch (installs happen only on first
#     run or when a requirements file changed; SHA256 stamps live in
#     backend\.venv so deleting the venv also clears the stamps)
#
# The ONLY time a window appears is:
#   - first run / requirements change: one visible install window that
#     closes itself when ULTRON is ready, or
#   - an error: logs\launcher-error.txt opens in Notepad with the
#     error and the tail of the relevant logs.
#
# Flags (only ever passed by our own .bat/.vbs files, never user input):
#   -Visible   run in a visible window (install progress / debugging)
#   -PetOnly   start only the desktop pet (pet\start-pet.bat)
param(
    [switch]$Visible,
    [switch]$PetOnly
)

$ErrorActionPreference = 'Continue'

$ScriptsDir = $PSScriptRoot
$Root       = Split-Path -Parent $ScriptsDir
$LogDir     = Join-Path $Root 'logs'
$BackendDir = Join-Path $Root 'backend'
$VenvDir    = Join-Path $BackendDir '.venv'
$VenvPython = Join-Path $VenvDir 'Scripts\python.exe'
$VenvPythonw = Join-Path $VenvDir 'Scripts\pythonw.exe'
$BackendReq = Join-Path $BackendDir 'requirements.txt'
$AppReq     = Join-Path $Root 'app\requirements-app.txt'
$AppScript  = Join-Path $Root 'app\ultron_app.py'
$PetScript  = Join-Path $Root 'pet\ultron_pet.py'
$BackendStamp = Join-Path $VenvDir '.ultron-backend-requirements.sha256'
$AppStamp     = Join-Path $VenvDir '.ultron-app-requirements.sha256'
$LauncherLog  = Join-Path $LogDir 'launcher.log'
$ErrorFile    = Join-Path $LogDir 'launcher-error.txt'
$BackendLog   = Join-Path $LogDir 'backend.log'
$BackendErrLog = Join-Path $LogDir 'backend.err.log'
$BackendPidFile = Join-Path $LogDir 'backend.pid'
$PetPidFile     = Join-Path $LogDir 'pet.pid'
$HealthUrl = 'http://127.0.0.1:8000/api/health'

$script:FailMessage = $null
$script:Mutex = $null
$script:MutexHeld = $false

function Write-Log {
    param([string]$Message)
    $line = '[{0}] {1}' -f (Get-Date -Format 'yyyy-MM-dd HH:mm:ss'), $Message
    # v0.7.0 fix: Add-Content failures are NON-terminating by default,
    # so the old try/catch never caught them and Sir saw a red
    # "Stream was not readable" error on a fresh install (log folder
    # missing, or launcher.log locked by another launch/antivirus).
    # -ErrorAction Stop makes the catch real; if the log is locked we
    # fall back to launcher-fallback.log and NEVER print a red error
    # for logging. Logging must never break the launch.
    try {
        if (-not (Test-Path -LiteralPath $LogDir)) {
            New-Item -ItemType Directory -Path $LogDir -Force -ErrorAction Stop | Out-Null
        }
        Add-Content -LiteralPath $LauncherLog -Value $line -Encoding UTF8 -ErrorAction Stop
    } catch {
        try {
            Add-Content -LiteralPath (Join-Path $LogDir 'launcher-fallback.log') -Value $line -Encoding UTF8 -ErrorAction Stop
        } catch { }
    }
    Write-Host $Message
}

function Fail {
    param([string]$Message)
    $script:FailMessage = $Message
    throw 'ULTRON_LAUNCH_FAILED'
}

function Test-BackendHealth {
    try {
        $r = Invoke-WebRequest -UseBasicParsing -Uri $HealthUrl -TimeoutSec 2
        return ($r.StatusCode -eq 200)
    } catch {
        return $false
    }
}

function Get-PidFileProcess {
    # Returns the live python process named by a pid file, or $null.
    # The python* name check guards against PID reuse: a stale pid file
    # pointing at some unrelated program is treated as "not running".
    param([string]$PidFile)
    try {
        if (-not (Test-Path -LiteralPath $PidFile)) { return $null }
        $raw = (Get-Content -LiteralPath $PidFile -Raw -ErrorAction Stop).Trim()
        $procId = 0
        if (-not [int]::TryParse($raw, [ref]$procId)) { return $null }
        if ($procId -le 0) { return $null }
        $proc = Get-Process -Id $procId -ErrorAction SilentlyContinue
        if ($proc -and $proc.ProcessName -like 'python*') { return $proc }
        return $null
    } catch {
        return $null
    }
}

function Get-FileSha256 {
    param([string]$Path)
    try {
        if (-not (Test-Path -LiteralPath $Path)) { return $null }
        return (Get-FileHash -LiteralPath $Path -Algorithm SHA256).Hash
    } catch {
        return $null
    }
}

function Test-StampMatches {
    param([string]$StampFile, [string]$RequirementsFile)
    try {
        if (-not (Test-Path -LiteralPath $StampFile)) { return $false }
        $stamp = (Get-Content -LiteralPath $StampFile -Raw -ErrorAction Stop).Trim()
        $hash = Get-FileSha256 $RequirementsFile
        if (-not $hash) { return $false }
        return ($stamp -eq $hash)
    } catch {
        return $false
    }
}

function Write-Stamp {
    param([string]$StampFile, [string]$RequirementsFile)
    $hash = Get-FileSha256 $RequirementsFile
    if ($hash) {
        try { Set-Content -LiteralPath $StampFile -Value $hash -Encoding ASCII -ErrorAction Stop } catch { }
    }
}

function Test-VenvImport {
    # True if the venv python can import the given module(s).
    # pythonw is preferred so no console window can flash.
    param([string]$ImportCode)
    $exe = $VenvPython
    if (Test-Path -LiteralPath $VenvPythonw) { $exe = $VenvPythonw }
    if (-not (Test-Path -LiteralPath $exe)) { return $false }
    & $exe -c $ImportCode 2>$null | Out-Null
    return ($LASTEXITCODE -eq 0)
}

function Get-PythonwOrPython {
    # Best interpreter for hidden GUI/background processes: venv first,
    # then PATH. Returns $null if none found.
    if (Test-Path -LiteralPath $VenvPythonw) { return $VenvPythonw }
    if (Test-Path -LiteralPath $VenvPython) { return $VenvPython }
    $cmd = Get-Command pythonw -ErrorAction SilentlyContinue
    if ($cmd) { return $cmd.Source }
    $cmd = Get-Command python -ErrorAction SilentlyContinue
    if ($cmd) { return $cmd.Source }
    return $null
}

function Start-HiddenPython {
    # Starts a python script hidden, returns the process or $null.
    param(
        [string]$Script,
        [string]$StdoutLog,
        [string]$StderrLog
    )
    $exe = Get-PythonwOrPython
    if (-not $exe) { return $null }
    $quotedScript = '"' + $Script + '"'
    try {
        $proc = Start-Process -FilePath $exe -ArgumentList @($quotedScript) `
            -WorkingDirectory $Root -WindowStyle Hidden `
            -RedirectStandardOutput $StdoutLog `
            -RedirectStandardError $StderrLog -PassThru
        return $proc
    } catch {
        Write-Log ('Could not start ' + $Script + ': ' + $_.Exception.Message)
        return $null
    }
}

function Ensure-Pet {
    param([switch]$Required)
    $existing = Get-PidFileProcess $PetPidFile
    if ($existing) {
        Write-Log ('Pet already running (PID ' + $existing.Id + '); not starting a second one.')
        return
    }
    $petLog = Join-Path $LogDir 'pet.log'
    $petErrLog = Join-Path $LogDir 'pet.err.log'
    $proc = Start-HiddenPython -Script $PetScript -StdoutLog $petLog -StderrLog $petErrLog
    if (-not $proc) {
        if ($Required) {
            Fail ('The ULTRON pet could not start because Python was not found.' + "`r`n" +
                  'Run start-ultron-app.bat once first - it sets Python up.' + "`r`n" +
                  'If that fails too, run diagnose-ultron.bat and photograph it.')
        }
        Write-Log 'Pet did not start (no Python found). ULTRON app window still opens.'
        return
    }
    # The pet writes logs\pet.pid itself too; writing the same PID here
    # closes the race where stop-ultron.bat runs before the pet does.
    try { Set-Content -LiteralPath $PetPidFile -Value $proc.Id -Encoding ASCII -ErrorAction Stop } catch { }
    Write-Log ('Pet started hidden (PID ' + $proc.Id + ').')
}

function Open-AppWindow {
    # The app shell has its own single-instance guard: if the window is
    # already open, this extra copy just focuses it and exits.
    $appOutLog = Join-Path $LogDir 'app-stdout.log'
    $appErrLog = Join-Path $LogDir 'app.err.log'
    $proc = Start-HiddenPython -Script $AppScript -StdoutLog $appOutLog -StderrLog $appErrLog
    if (-not $proc) {
        Fail ('The ULTRON app window could not start because Python was not found.' + "`r`n" +
              'Install Python 3.11 or newer from https://www.python.org/downloads/' + "`r`n" +
              'Tick "Add python.exe to PATH", then open ULTRON again.')
    }
    Write-Log ('App window launcher started (PID ' + $proc.Id + ').')
}

function Release-LauncherMutex {
    if ($script:MutexHeld -and $script:Mutex) {
        try { $script:Mutex.ReleaseMutex() } catch { }
        $script:MutexHeld = $false
    }
}

function Acquire-LauncherMutex {
    # One launcher at a time: a double double-click must not start two
    # backends racing for port 8000 or overwrite logs\backend.pid with
    # a dead PID. A second launch waits for the first to finish (first
    # run installs can take minutes), then sees the healthy backend
    # and simply focuses/opens the app.
    $script:Mutex = New-Object System.Threading.Mutex($false, 'Local\ULTRON-Launcher')
    $acquired = $false
    try {
        $acquired = $script:Mutex.WaitOne(600000)
    } catch [System.Threading.AbandonedMutexException] {
        $acquired = $true
    }
    $script:MutexHeld = $acquired
    return $acquired
}

function Install-IfNeeded {
    # Returns $true when an install step is needed. Pure check, no pip.
    $venvExists = Test-Path -LiteralPath $VenvPython
    if (-not $venvExists) { return $true }
    if (-not (Test-StampMatches $BackendStamp $BackendReq)) { return $true }
    if (-not (Test-VenvImport 'import uvicorn, fastapi')) { return $true }
    if (-not (Test-VenvImport 'import webview')) {
        if (-not (Test-StampMatches $AppStamp $AppReq)) { return $true }
    }
    return $false
}

function Invoke-Installs {
    # Runs in the visible window only (first run / requirements change).
    $venvExists = Test-Path -LiteralPath $VenvPython
    if (-not $venvExists) {
        Write-Log 'First run: setting ULTRON up. This window closes by itself when ready.'
        $pythonCmd = Get-Command python -ErrorAction SilentlyContinue
        if (-not $pythonCmd) {
            Fail ('Python was not found on this PC, Sir.' + "`r`n" +
                  '1. Install Python 3.11 or newer from https://www.python.org/downloads/' + "`r`n" +
                  '2. Tick "Add python.exe to PATH" on the first install screen.' + "`r`n" +
                  '3. Then open ULTRON again.')
        }
        & python -c 'import sys; sys.exit(0 if sys.version_info >= (3, 10) else 1)'
        if ($LASTEXITCODE -ne 0) {
            Fail ('Python was found but is older than 3.10, or the Microsoft Store' + "`r`n" +
                  'stub is answering instead of real Python.' + "`r`n" +
                  'Install Python 3.11 or newer from https://www.python.org/downloads/' + "`r`n" +
                  'Tick "Add python.exe to PATH", then open ULTRON again.')
        }
        Write-Log 'Creating backend\.venv ...'
        & python -m venv $VenvDir
        if ($LASTEXITCODE -ne 0 -or -not (Test-Path -LiteralPath $VenvPython)) {
            Fail ('Could not create backend\.venv.' + "`r`n" +
                  'Common causes: antivirus blocking, or the ULTRON folder is in a' + "`r`n" +
                  'place Windows will not let programs write to.' + "`r`n" +
                  'Run diagnose-ultron.bat and photograph the whole window.')
        }
    }

    $backendNeeded = $false
    if (-not (Test-StampMatches $BackendStamp $BackendReq)) { $backendNeeded = $true }
    elseif (-not (Test-VenvImport 'import uvicorn, fastapi')) { $backendNeeded = $true }
    if ($backendNeeded) {
        Write-Log 'Installing backend packages (only when they change)...'
        & $VenvPython -m pip install --disable-pip-version-check -r $BackendReq
        if ($LASTEXITCODE -ne 0) {
            # No stamp on failure: next launch must retry.
            Fail ('Installing backend packages failed.' + "`r`n" +
                  'Check your internet connection, then open ULTRON again.' + "`r`n" +
                  'If it fails again, run diagnose-ultron.bat and photograph it.')
        }
        Write-Stamp $BackendStamp $BackendReq
        Write-Log 'Backend packages OK. Future launches skip this step.'
    } else {
        Write-Log 'Backend packages already up to date; skipping pip.'
    }

    if (Test-VenvImport 'import webview') {
        Write-Stamp $AppStamp $AppReq
        Write-Log 'App-window package (pywebview) already installed; skipping pip.'
    } elseif (Test-StampMatches $AppStamp $AppReq) {
        Write-Log 'pywebview install was already tried for these requirements; using the Edge app-window fallback. Delete backend\.venv\.ultron-app-requirements.sha256 to retry.'
    } else {
        Write-Log 'Installing the app-window package (pywebview)...'
        & $VenvPython -m pip install --disable-pip-version-check -r $AppReq
        # Stamp after any attempt so a broken pywebview install is not
        # retried on every launch; the Edge --app fallback still works.
        Write-Stamp $AppStamp $AppReq
        if ($LASTEXITCODE -ne 0) {
            Write-Log 'pywebview install failed; ULTRON will open as an Edge app window instead.'
        } else {
            Write-Log 'App-window package OK.'
        }
    }
}

function Start-BackendHidden {
    # Caller has already confirmed the backend is not healthy.
    $existing = Get-PidFileProcess $BackendPidFile
    if ($existing) {
        # A backend process exists but is not answering yet: it may
        # still be starting. Wait for it instead of starting a second
        # one that would die on the port conflict.
        Write-Log ('Backend process exists (PID ' + $existing.Id + ') but is not answering yet; waiting...')
        for ($i = 0; $i -lt 20; $i++) {
            Start-Sleep -Seconds 1
            if (Test-BackendHealth) {
                Write-Log 'Backend is answering now.'
                return
            }
            $still = Get-Process -Id $existing.Id -ErrorAction SilentlyContinue
            if (-not $still) { break }
        }
        $still = Get-Process -Id $existing.Id -ErrorAction SilentlyContinue
        if ($still) {
            Fail ('The ULTRON backend process (PID ' + $existing.Id + ') is running' + "`r`n" +
                  'but not answering on http://127.0.0.1:8000.' + "`r`n" +
                  'Double-click stop-ultron.bat, then open ULTRON again.' + "`r`n" +
                  'If it keeps happening, run diagnose-ultron.bat and photograph it.')
        }
        Write-Log 'Previous backend process exited; starting a fresh one.'
    }

    $exe = $VenvPython
    if (Test-Path -LiteralPath $VenvPythonw) { $exe = $VenvPythonw }
    if (-not (Test-Path -LiteralPath $exe)) {
        Fail ('Backend Python was not found at backend\.venv.' + "`r`n" +
              'Open ULTRON from the Desktop icon or start-ultron-app.bat so' + "`r`n" +
              'setup can run. If it keeps failing, run diagnose-ultron.bat.')
    }

    # Keep the previous run's logs for diagnosis; redirect truncates.
    try {
        if (Test-Path -LiteralPath $BackendLog) {
            Move-Item -LiteralPath $BackendLog -Destination (Join-Path $LogDir 'backend.prev.log') -Force -ErrorAction Stop
        }
    } catch { }
    try {
        if (Test-Path -LiteralPath $BackendErrLog) {
            Move-Item -LiteralPath $BackendErrLog -Destination (Join-Path $LogDir 'backend.prev.err.log') -Force -ErrorAction Stop
        }
    } catch { }

    Write-Log 'Starting backend hidden (no CMD window)...'
    $proc = $null
    try {
        $proc = Start-Process -FilePath $exe `
            -ArgumentList @('-m', 'uvicorn', 'app.main:app', '--host', '127.0.0.1', '--port', '8000') `
            -WorkingDirectory $BackendDir -WindowStyle Hidden `
            -RedirectStandardOutput $BackendLog `
            -RedirectStandardError $BackendErrLog -PassThru
    } catch {
        Fail ('Windows could not start the ULTRON backend: ' + $_.Exception.Message + "`r`n" +
              'Run diagnose-ultron.bat and photograph the whole window.')
    }
    try { Set-Content -LiteralPath $BackendPidFile -Value $proc.Id -Encoding ASCII -ErrorAction Stop } catch { }
    Write-Log ('Backend started hidden (PID ' + $proc.Id + '), logs in logs\backend.log and logs\backend.err.log.')

    for ($i = 0; $i -lt 60; $i++) {
        if (Test-BackendHealth) {
            Write-Log 'Backend is answering.'
            return
        }
        $proc.Refresh()
        if ($proc.HasExited) {
            Fail ('The ULTRON backend stopped while starting (exit code ' + $proc.ExitCode + ').' + "`r`n" +
                  'The end of its log is included below.' + "`r`n" +
                  'Common cause: another program is using port 8000 -' + "`r`n" +
                  'double-click stop-ultron.bat, then open ULTRON again.')
        }
        Start-Sleep -Seconds 1
    }
    try { Stop-Process -Id $proc.Id -Force -ErrorAction SilentlyContinue } catch { }
    Fail ('The ULTRON backend did not answer within 60 seconds, so it was stopped.' + "`r`n" +
          'Run diagnose-ultron.bat and photograph the whole window.')
}

function Invoke-Main {
    if (-not (Test-Path -LiteralPath $LogDir)) {
        New-Item -ItemType Directory -Path $LogDir -Force | Out-Null
    }
    # Keep launcher.log from growing forever.
    try {
        if ((Test-Path -LiteralPath $LauncherLog) -and
            (Get-Item -LiteralPath $LauncherLog).Length -gt 1048576) {
            Move-Item -LiteralPath $LauncherLog -Destination (Join-Path $LogDir 'launcher.prev.log') -Force
        }
    } catch { }

    Write-Log ('ULTRON launch started (Visible=' + $Visible + ', PetOnly=' + $PetOnly + ', folder=' + $Root + ').')

    if (-not (Acquire-LauncherMutex)) {
        if (Test-BackendHealth) {
            Write-Log 'Another launch is still running but the backend is healthy; opening app/pet.'
            Ensure-Pet
            Open-AppWindow
            return
        }
        Fail ('Another ULTRON launch has been running for over 10 minutes.' + "`r`n" +
              'If an install window is open, let it finish.' + "`r`n" +
              'Otherwise double-click stop-ultron.bat, then open ULTRON again.')
    }

    if ($PetOnly) {
        Ensure-Pet -Required
        Write-Log 'Pet-only launch done.'
        return
    }

    if (Test-BackendHealth) {
        # Fast path: no Python check, no pip, no second backend.
        Write-Log 'Backend already healthy; skipping install and backend start.'
        Ensure-Pet
        Open-AppWindow
        Write-Log 'ULTRON is ready, Sir.'
        return
    }

    if (Install-IfNeeded) {
        if (-not $Visible) {
            # First run / requirements changed: show ONE install window.
            # Release the mutex first so the visible copy can proceed.
            Write-Log 'Install needed; opening the one-time visible setup window.'
            Release-LauncherMutex
            $quotedSelf = '"' + $PSCommandPath + '"'
            Start-Process -FilePath 'powershell.exe' -WindowStyle Normal -ArgumentList @(
                '-NoProfile', '-ExecutionPolicy', 'Bypass', '-File', $quotedSelf, '-Visible')
            return
        }
        Invoke-Installs
    } else {
        Write-Log 'Packages up to date; skipping pip.'
    }

    if (Test-BackendHealth) {
        Write-Log 'Backend became healthy during setup; not starting a second one.'
    } else {
        Start-BackendHidden
    }
    Ensure-Pet
    Open-AppWindow
    Write-Log 'ULTRON is ready, Sir.'
    if ($Visible) {
        Write-Host ''
        Write-Host 'ULTRON IS READY, SIR'
        Write-Host 'The app window and pet are opening. This setup window'
        Write-Host 'closes by itself now - normal launches show no window.'
        Start-Sleep -Seconds 2
    }
}

function Show-Failure {
    param([string]$Message)
    $lines = @()
    $lines += 'ULTRON could not start, Sir.'
    $lines += ''
    $lines += $Message
    $lines += ''
    $lines += 'Photograph this window and send it for help.'
    $lines += 'You can also double-click diagnose-ultron.bat in the ULTRON folder.'
    foreach ($logFile in @($BackendErrLog, $BackendLog, $LauncherLog)) {
        $lines += ''
        $lines += ('----- last 40 lines of ' + $logFile + ' -----')
        try {
            if (Test-Path -LiteralPath $logFile) {
                $tail = Get-Content -LiteralPath $logFile -Tail 40 -ErrorAction Stop
                if ($tail) { $lines += $tail } else { $lines += '(empty)' }
            } else {
                $lines += '(no log file yet)'
            }
        } catch {
            $lines += '(could not read log)'
        }
    }
    try {
        if (-not (Test-Path -LiteralPath $LogDir)) {
            New-Item -ItemType Directory -Path $LogDir -Force | Out-Null
        }
        try { Set-Content -LiteralPath $ErrorFile -Value $lines -Encoding UTF8 -ErrorAction Stop } catch { }
    } catch { }

    if ($Visible) {
        Write-Host ''
        foreach ($line in $lines) { Write-Host $line }
        Write-Host ''
        [void](Read-Host 'Press Enter to close this window')
    } else {
        # The only visible window on a normal launch: the error report.
        try {
            Start-Process -FilePath 'notepad.exe' -ArgumentList @('"' + $ErrorFile + '"')
        } catch {
            try {
                Start-Process -FilePath 'powershell.exe' -WindowStyle Normal -ArgumentList @(
                    '-NoProfile', '-ExecutionPolicy', 'Bypass', '-File',
                    ('"' + $PSCommandPath + '"'), '-Visible')
            } catch { }
        }
    }
}

$exitCode = 0
try {
    Invoke-Main
} catch {
    if ($_.Exception.Message -eq 'ULTRON_LAUNCH_FAILED' -and $script:FailMessage) {
        Show-Failure $script:FailMessage
    } else {
        Show-Failure ('Unexpected launcher error: ' + $_.Exception.Message)
    }
    $exitCode = 1
} finally {
    Release-LauncherMutex
    if ($script:Mutex) {
        try { $script:Mutex.Dispose() } catch { }
    }
}
exit $exitCode
