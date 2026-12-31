@echo off
setlocal
title ULTRON - OpenAI setup
cd /d "%~dp0"
if errorlevel 1 goto :cd_failed

echo ============================================================
echo   ULTRON - OpenAI API setup
echo ============================================================
echo.
echo   This opens a hidden-input prompt for your OpenAI API key.
echo   The key is saved only in backend\.env on this PC.
echo   Do not paste the key into chat or screenshots.
echo.
echo   Get a key: go to platform.openai.com, open API keys,
echo   then Create new secret key. Copy it at once - OpenAI
echo   shows it only one time.
echo.
echo   Important, Sir: ChatGPT Plus is NOT API access. The
echo   OpenAI API has separate billing and costs money per
echo   use. Add API billing and a spending limit first.
echo.
echo   No-cost options: the Gemini free tier via
echo   setup-gemini.bat, or the built-in local ULTRON Brain,
echo   which needs no key at all.
echo.

powershell.exe -NoProfile -ExecutionPolicy Bypass -File "scripts\setup-api-key.ps1" -Provider openai
set "EXIT_CODE=%ERRORLEVEL%"

echo.
if "%EXIT_CODE%"=="0" goto :done
echo Setup did not finish. Read the message above, Sir.
echo If PowerShell was not found, photograph this window for help.
goto :end

:done
echo OpenAI setup finished. Follow the restart and Settings steps above.

:end
echo.
pause
exit /b %EXIT_CODE%

:cd_failed
echo [ERROR] Could not open the ULTRON folder.
echo Photograph this window and send it for help.
pause
exit /b 1
