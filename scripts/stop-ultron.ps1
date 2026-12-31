# ULTRON stopper, called by stop-ultron.bat (visible on purpose:
# stopping is an explicit action and Sir should see what happened).
#
# Order:
#   1. PID files first - logs\backend.pid (hidden backend),
#      logs\pet.pid (desktop pet), logs\app.pid (app window shell).
#      A PID is only killed if it is still a python* process, so a
#      stale pid file can never kill an unrelated program that reused
#      the number. taskkill /T also ends child processes (for example
#      the Brain engine started by the backend).
#   2. Port sweep fallback for anything left listening on 8000
#      (backend), 5173 (Vite dev frontend), 8081 (Brain engine) -
#      for example a backend started by the old visible launcher,
#      which never wrote a pid file.
$ErrorActionPreference = 'Continue'

$Root = Split-Path -Parent $PSScriptRoot
$LogDir = Join-Path $Root 'logs'

function Stop-PidFileProcess {
    param([string]$Label, [string]$PidFile)
    if (-not (Test-Path -LiteralPath $PidFile)) {
        Write-Host ($Label + ': not running (no pid file).')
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
    if ($proc -and $proc.ProcessName -like 'python*') {
        Write-Host ($Label + ': stopping PID ' + $procId + ' (' + $proc.ProcessName + ') and its children...')
        & taskkill.exe /PID $procId /T /F 2>$null | Out-Null
        if ($LASTEXITCODE -ne 0) {
            Stop-Process -Id $procId -Force -ErrorAction SilentlyContinue
        }
    } elseif ($proc) {
        Write-Host ($Label + ': pid file pointed at ' + $proc.ProcessName +
                    ' (PID ' + $procId + '), not Python - leaving it alone.')
    } else {
        Write-Host ($Label + ': not running.')
    }
    Remove-Item -LiteralPath $PidFile -ErrorAction SilentlyContinue
}

Write-Host 'Stopping ULTRON by pid file...'
Stop-PidFileProcess 'Pet'     (Join-Path $LogDir 'pet.pid')
Stop-PidFileProcess 'App'     (Join-Path $LogDir 'app.pid')
Stop-PidFileProcess 'Backend' (Join-Path $LogDir 'backend.pid')
Write-Host ''

Write-Host 'Checking ports 8000 (backend), 5173 (dev frontend), 8081 (Brain engine)...'
foreach ($port in 8000, 5173, 8081) {
    $conns = Get-NetTCPConnection -LocalPort $port -State Listen -ErrorAction SilentlyContinue
    if (-not $conns) {
        Write-Host ('Port ' + $port + ': nothing was listening.')
        continue
    }
    $pids = $conns | Select-Object -ExpandProperty OwningProcess -Unique
    foreach ($procId in $pids) {
        if ($procId -le 0) { continue }
        $name = (Get-Process -Id $procId -ErrorAction SilentlyContinue).ProcessName
        Write-Host ('Port ' + $port + ': stopping ' + $name + ' - PID ' + $procId)
        & taskkill.exe /PID $procId /T /F 2>$null | Out-Null
        if ($LASTEXITCODE -ne 0) {
            Stop-Process -Id $procId -Force -ErrorAction SilentlyContinue
        }
    }
}

Write-Host ''
Write-Host 'Done. ULTRON pet, app shell, backend, dev frontend and Brain engine are stopped.'
Write-Host 'If an Edge app window is still open, close it by hand.'
Write-Host 'To start ULTRON again, double-click the Desktop ULTRON icon'
Write-Host 'or start-ultron-app.bat in this folder.'
