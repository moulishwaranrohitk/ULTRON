@echo off
setlocal EnableDelayedExpansion
title ULTRON Backend DEV MODE - keep this window open
rem This file lives in ULTRON\scripts, so the ULTRON folder is one level up.
set "ROOT=%~dp0..\"
set "LOGDIR=%ROOT%logs"
set "BACKEND_LOG=%LOGDIR%\backend.log"
set "PY=%ROOT%backend\.venv\Scripts\python.exe"
if not exist "%LOGDIR%" mkdir "%LOGDIR%"

echo ============================================================
echo   ULTRON Backend - DEV MODE (visible window)
echo ============================================================
echo.
echo   Normal ULTRON launches keep the backend hidden with no
echo   window at all. This visible window is only for the
echo   start-ultron.bat browser/dev launcher and debugging.
echo.
echo   Address:  http://127.0.0.1:8000
echo   Health:   http://127.0.0.1:8000/api/health
echo   Log file: %BACKEND_LOG%
echo.
echo   The backend writes its messages into the log file,
echo   so this window stays quiet while it runs. That is normal.
echo.
echo   KEEP THIS WINDOW OPEN while you use ULTRON.
echo   To stop the backend, close this window.
echo.

if exist "%PY%" goto :python_ok
echo [ERROR] Backend Python was not found at:
echo   %PY%
echo.
echo   Do not start this file directly the first time.
echo   Double-click start-ultron.bat in the ULTRON folder instead.
echo   It creates the Python environment for you.
echo.
pause
exit /b 1

:python_ok
powershell -NoProfile -Command "try { $r = Invoke-WebRequest -UseBasicParsing -Uri 'http://127.0.0.1:8000/api/health' -TimeoutSec 2; if ($r.StatusCode -eq 200) { exit 0 } else { exit 1 } } catch { exit 1 }" >nul 2>nul
if errorlevel 1 goto :backend_not_running
echo [NOTE] A backend is already answering on http://127.0.0.1:8000
echo   It is probably the hidden backend from a normal ULTRON launch.
echo   Not starting a second one. To stop it, double-click
echo   stop-ultron.bat in the ULTRON folder.
echo.
pause
exit /b 0
:backend_not_running
cd /d "%ROOT%backend"
if errorlevel 1 goto :cd_failed
echo ===== Backend start %DATE% %TIME% ===== >> "%BACKEND_LOG%"
"%PY%" -m uvicorn app.main:app --host 127.0.0.1 --port 8000 >> "%BACKEND_LOG%" 2>&1
set "EXIT_CODE=!ERRORLEVEL!"
echo.
echo ============================================================
echo   Backend stopped. Exit code: !EXIT_CODE!
echo ============================================================
echo.
echo   Last lines of the backend log:
echo   ----------------------------------------------------------
powershell -NoProfile -Command "Get-Content -LiteralPath $env:BACKEND_LOG -Tail 30"
echo   ----------------------------------------------------------
echo.
echo   If you did not close it yourself, photograph this window
echo   and also run diagnose-ultron.bat in the ULTRON folder.
echo.
pause
exit /b !EXIT_CODE!

:cd_failed
echo [ERROR] Could not open the backend folder:
echo   %ROOT%backend
echo.
echo   Photograph this window and send it for help.
echo.
pause
exit /b 1
