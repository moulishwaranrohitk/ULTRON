# Extra ULTRON diagnose checks, called by diagnose-ultron.bat.
# Read-only: prints hidden-launcher state (pid files, pip stamps,
# shortcut target) and tails of the logs the hidden launcher writes.
$ErrorActionPreference = 'Continue'

$Root = Split-Path -Parent $PSScriptRoot
$LogDir = Join-Path $Root 'logs'
$VenvDir = Join-Path $Root 'backend\.venv'

function Show-PidStatus {
    param([string]$Label, [string]$PidFile)
    if (-not (Test-Path -LiteralPath $PidFile)) {
        Write-Host ($Label + ': no pid file (' + $PidFile + ')')
        return
    }
    $procId = 0
    try {
        $raw = (Get-Content -LiteralPath $PidFile -Raw -ErrorAction Stop).Trim()
        [void][int]::TryParse($raw, [ref]$procId)
    } catch { }
    $proc = $null
    if ($procId -gt 0) {
        $proc = Get-Process -Id $procId -ErrorAction SilentlyContinue
    }
    if ($proc) {
        Write-Host ($Label + ': PID ' + $procId + ' running (' + $proc.ProcessName + ')')
    } else {
        Write-Host ($Label + ': PID ' + $procId + ' in pid file but NOT running (stale)')
    }
}

function Show-StampStatus {
    param([string]$Label, [string]$StampFile, [string]$RequirementsFile)
    if (-not (Test-Path -LiteralPath $StampFile)) {
        Write-Host ($Label + ': no stamp - pip will run on next launch')
        return
    }
    try {
        $stamp = (Get-Content -LiteralPath $StampFile -Raw -ErrorAction Stop).Trim()
        $hash = (Get-FileHash -LiteralPath $RequirementsFile -Algorithm SHA256).Hash
        if ($stamp -eq $hash) {
            Write-Host ($Label + ': stamp matches requirements - pip is skipped')
        } else {
            Write-Host ($Label + ': stamp differs from requirements - pip will run on next launch')
        }
    } catch {
        Write-Host ($Label + ': could not check stamp - ' + $_.Exception.Message)
    }
}

function Show-LogTail {
    param([string]$Label, [string]$LogFile)
    Write-Host ''
    Write-Host ('----- last 30 lines of ' + $Label + ' -----')
    if (-not (Test-Path -LiteralPath $LogFile)) {
        Write-Host ('No log file yet at: ' + $LogFile)
        return
    }
    try {
        $tail = Get-Content -LiteralPath $LogFile -Tail 30 -ErrorAction Stop
        if ($tail) { $tail | ForEach-Object { Write-Host $_ } }
        else { Write-Host '(empty)' }
    } catch {
        Write-Host ('Could not read log: ' + $_.Exception.Message)
    }
}

Write-Host '------------------------------------------------------------'
Write-Host 'Hidden launcher state'
Write-Host '------------------------------------------------------------'
foreach ($rel in @('scripts\launch-ultron-hidden.vbs', 'scripts\launch-ultron.ps1',
                   'scripts\stop-ultron.ps1', 'start-ultron-app.bat')) {
    $full = Join-Path $Root $rel
    if (Test-Path -LiteralPath $full) {
        Write-Host ($rel + ': exists')
    } else {
        Write-Host ($rel + ': MISSING')
    }
}
Show-PidStatus 'Backend pid' (Join-Path $LogDir 'backend.pid')
Show-PidStatus 'Pet pid'     (Join-Path $LogDir 'pet.pid')
Show-PidStatus 'App pid'     (Join-Path $LogDir 'app.pid')
Show-StampStatus 'Backend pip stamp' `
    (Join-Path $VenvDir '.ultron-backend-requirements.sha256') `
    (Join-Path $Root 'backend\requirements.txt')
Show-StampStatus 'App pip stamp' `
    (Join-Path $VenvDir '.ultron-app-requirements.sha256') `
    (Join-Path $Root 'app\requirements-app.txt')
if (Test-Path -LiteralPath (Join-Path $LogDir '.app-deps-tried')) {
    Write-Host 'Legacy logs\.app-deps-tried flag exists - it is ignored now, safe to delete.'
}

try {
    $desktop = [Environment]::GetFolderPath('Desktop')
    $link = Join-Path $desktop 'ULTRON.lnk'
    if (Test-Path -LiteralPath $link) {
        $shell = New-Object -ComObject WScript.Shell
        $sc = $shell.CreateShortcut($link)
        Write-Host ('Desktop shortcut target: ' + $sc.TargetPath)
        Write-Host ('Desktop shortcut arguments: ' + $sc.Arguments)
        if ($sc.TargetPath -like '*wscript.exe') {
            Write-Host 'Desktop shortcut: hidden launch OK (no CMD window).'
        } else {
            Write-Host 'Desktop shortcut: OLD style - run create-desktop-shortcut.bat again for hidden launch.'
        }
    } else {
        Write-Host 'Desktop shortcut: not created yet - run create-desktop-shortcut.bat once.'
    }
} catch {
    Write-Host ('Desktop shortcut: could not check - ' + $_.Exception.Message)
}

Show-LogTail 'logs\launcher.log'    (Join-Path $LogDir 'launcher.log')
Show-LogTail 'logs\backend.err.log' (Join-Path $LogDir 'backend.err.log')
Show-LogTail 'logs\app.err.log'     (Join-Path $LogDir 'app.err.log')
Show-LogTail 'logs\pet.err.log'     (Join-Path $LogDir 'pet.err.log')
if (Test-Path -LiteralPath (Join-Path $LogDir 'launcher-error.txt')) {
    Show-LogTail 'logs\launcher-error.txt' (Join-Path $LogDir 'launcher-error.txt')
}
Write-Host ''
