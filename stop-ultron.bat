@echo off
setlocal
title ULTRON - Stop
cd /d "%~dp0"

echo ============================================================
echo   Stop ULTRON
echo ============================================================
echo.
echo   This stops the hidden ULTRON backend, the desktop pet and
echo   the app shell using their pid files in the logs folder:
echo     logs\backend.pid, logs\pet.pid, logs\app.pid
echo.
echo   Then, as a fallback, it stops whatever is still listening
echo   on port 8000 (backend), 5173 (dev frontend) and 8081
echo   (Brain engine).
echo.
echo   WARNING: if some other program is using port 8000, 5173 or
echo   8081, this will stop that program too.
echo   Nothing else on your PC is touched.
echo.
if exist "%~dp0scripts\stop-ultron.ps1" goto :stop
echo [ERROR] scripts\stop-ultron.ps1 is missing.
echo Please re-extract the ULTRON zip over this folder, Sir.
echo.
pause
exit /b 1
:stop
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0scripts\stop-ultron.ps1"
if errorlevel 1 goto :stop_failed
echo.
pause
exit /b 0

:stop_failed
echo.
echo [ERROR] The stop script did not run correctly.
echo.
echo   Photograph this window and send it for help.
echo   You can also run diagnose-ultron.bat to see what is running.
echo.
pause
exit /b 1
