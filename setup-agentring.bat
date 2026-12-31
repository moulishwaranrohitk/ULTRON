@echo off
setlocal
title ULTRON - Call Me (agentring) setup
cd /d "%~dp0"
if errorlevel 1 goto :cd_failed

echo ============================================================
echo   ULTRON - Call Me (agentring) setup
echo ============================================================
echo.
echo   This opens a hidden-input prompt for your agentring key.
echo   The key is saved only in backend\.env on this PC.
echo   Do not paste the key into chat or screenshots.
echo.
echo   Get a key: go to agentring.io, sign in, and create
echo   an API key for Call Me. Free plan: 1 phone,
echo   10 call minutes/month, 100 messages/day.
echo   Auto-triggers stay OFF until you enable them in ULTRON.

powershell.exe -NoProfile -ExecutionPolicy Bypass -File "scripts\setup-agentring.ps1"
set "EXIT_CODE=%ERRORLEVEL%"

echo.
if "%EXIT_CODE%"=="0" goto :done
echo Setup did not finish. Read the message above, Sir.
echo If PowerShell was not found, photograph this window for help.
goto :end

:done
echo Call Me (agentring) setup finished. Follow the restart and Settings steps above.

:end
echo.
pause
exit /b %EXIT_CODE%

:cd_failed
echo [ERROR] Could not open the ULTRON folder.
echo Photograph this window and send it for help.
pause
exit /b 1
