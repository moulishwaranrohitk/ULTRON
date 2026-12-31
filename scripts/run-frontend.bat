@echo off
setlocal EnableDelayedExpansion
title ULTRON Frontend - keep this window open
rem This file lives in ULTRON\scripts, so the ULTRON folder is one level up.
set "ROOT=%~dp0..\"
set "LOGDIR=%ROOT%logs"
set "FRONTEND_LOG=%LOGDIR%\frontend.log"
if not exist "%LOGDIR%" mkdir "%LOGDIR%"

echo ============================================================
echo   ULTRON Frontend
echo ============================================================
echo.
echo   Address:  http://127.0.0.1:5173
echo   Log file: %FRONTEND_LOG%
echo.
echo   The frontend writes its messages into the log file,
echo   so this window stays quiet while it runs. That is normal.
echo.
echo   KEEP THIS WINDOW OPEN while you use ULTRON.
echo   To stop the frontend, close this window.
echo.

where npm >nul 2>nul
if errorlevel 1 goto :no_npm
if exist "%ROOT%frontend\node_modules" goto :deps_ok
echo [ERROR] Frontend packages are not installed yet.
echo   The folder frontend\node_modules is missing.
echo.
echo   Do not start this file directly the first time.
echo   Double-click start-ultron.bat in the ULTRON folder instead.
echo   It installs the packages for you.
echo.
pause
exit /b 1

:deps_ok
cd /d "%ROOT%frontend"
if errorlevel 1 goto :cd_failed
echo ===== Frontend start %DATE% %TIME% ===== >> "%FRONTEND_LOG%"
call npm run dev >> "%FRONTEND_LOG%" 2>&1
set "EXIT_CODE=!ERRORLEVEL!"
echo.
echo ============================================================
echo   Frontend stopped. Exit code: !EXIT_CODE!
echo ============================================================
echo.
echo   Last lines of the frontend log:
echo   ----------------------------------------------------------
powershell -NoProfile -Command "Get-Content -LiteralPath $env:FRONTEND_LOG -Tail 30"
echo   ----------------------------------------------------------
echo.
echo   If you did not close it yourself, photograph this window
echo   and also run diagnose-ultron.bat in the ULTRON folder.
echo.
pause
exit /b !EXIT_CODE!

:no_npm
echo [ERROR] npm was not found on this PC.
echo.
echo   Install Node.js LTS from https://nodejs.org/
echo   Then double-click start-ultron.bat in the ULTRON folder.
echo.
pause
exit /b 1

:cd_failed
echo [ERROR] Could not open the frontend folder:
echo   %ROOT%frontend
echo.
echo   Photograph this window and send it for help.
echo.
pause
exit /b 1
