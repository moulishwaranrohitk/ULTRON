@echo off
setlocal
title ULTRON - NVIDIA API setup
cd /d "%~dp0"
if errorlevel 1 goto :cd_failed

echo ============================================================
echo   ULTRON - NVIDIA API setup
echo ============================================================
echo.
echo   This opens a hidden-input prompt for your NVIDIA key.
echo   The key is saved only in backend\.env on this PC.
echo   Do not paste the key into chat or screenshots.
echo.
echo   Get a key: go to build.nvidia.com, sign in, open
echo   API Keys, then create a key. Copy it at once.
echo   Default model: nvidia/nemotron-3.5-lightning-30b-a3b.
echo   For Operator vision, type an exact vision model ID
echo   from build.nvidia.com into Settings Vision model.
echo.
echo   No-cost options: the Gemini free tier via
echo   setup-gemini.bat, or the built-in local ULTRON Brain,
echo   which needs no key at all.

powershell.exe -NoProfile -ExecutionPolicy Bypass -File "scripts\setup-nvidia.ps1"
set "EXIT_CODE=%ERRORLEVEL%"

echo.
if "%EXIT_CODE%"=="0" goto :done
echo Setup did not finish. Read the message above, Sir.
echo If PowerShell was not found, photograph this window for help.
goto :end

:done
echo NVIDIA API setup finished. Follow the restart and Settings steps above.

:end
echo.
pause
exit /b %EXIT_CODE%

:cd_failed
echo [ERROR] Could not open the ULTRON folder.
echo Photograph this window and send it for help.
pause
exit /b 1
