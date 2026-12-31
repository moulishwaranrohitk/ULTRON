@echo off
setlocal EnableDelayedExpansion
title ULTRON Launcher
cd /d "%~dp0"
set "ROOT=%~dp0"
set "PY=%ROOT%backend\.venv\Scripts\python.exe"
set "LOGDIR=%ROOT%logs"
set "BACKEND_LOG=%LOGDIR%\backend.log"
set "FRONTEND_LOG=%LOGDIR%\frontend.log"
if not exist "%LOGDIR%" mkdir "%LOGDIR%"
if not exist "%LOGDIR%" goto :logdir_failed

echo ============================================================
echo   ULTRON v0.5.1 - Browser launcher
echo   Folder: %ROOT%
echo ============================================================
echo.
echo This window checks everything step by step.
echo If something fails, this window stays open and tells you why.
echo.

rem ------------------------------------------------------------
rem Step 1: Python must exist and be version 3.10 or newer
rem ------------------------------------------------------------
echo [1/6] Checking Python...
where python >nul 2>nul
if errorlevel 1 goto :no_python
python -c "import sys; sys.exit(0 if sys.version_info>=(3,10) else 1)"
if errorlevel 1 goto :old_python
echo       Python found:
python --version
if errorlevel 1 goto :old_python
echo.

rem ------------------------------------------------------------
rem Step 2: Node.js and npm must exist
rem ------------------------------------------------------------
echo [2/6] Checking Node.js and npm...
where node >nul 2>nul
if errorlevel 1 goto :no_node
where npm >nul 2>nul
if errorlevel 1 goto :no_node
echo       Node found:
node --version
if errorlevel 1 goto :no_node
echo       npm found:
call npm --version
if errorlevel 1 goto :no_node
echo.

rem ------------------------------------------------------------
rem Step 3: Backend virtual environment + Python packages.
rem Pip runs only on first run or when backend\requirements.txt
rem changed (SHA256 stamp in backend\.venv, same stamp the hidden
rem app launcher uses). Normal launches skip pip completely.
rem ------------------------------------------------------------
echo [3/6] Checking backend Python environment...
if exist "%PY%" goto :venv_ok
echo       First run: creating backend\.venv ...
python -m venv "%ROOT%backend\.venv"
if errorlevel 1 goto :venv_failed
if not exist "%PY%" goto :venv_failed
echo       Virtual environment created.
:venv_ok
set "REQ_FILE=%ROOT%backend\requirements.txt"
set "STAMP_FILE=%ROOT%backend\.venv\.ultron-backend-requirements.sha256"
powershell -NoProfile -ExecutionPolicy Bypass -Command "try { $stamp = (Get-Content -LiteralPath $env:STAMP_FILE -Raw -ErrorAction Stop).Trim(); $hash = (Get-FileHash -LiteralPath $env:REQ_FILE -Algorithm SHA256).Hash; if ($stamp -eq $hash) { exit 0 } else { exit 1 } } catch { exit 1 }" >nul 2>nul
if errorlevel 1 goto :pip_install
echo       Backend packages already up to date - skipping pip.
goto :pip_done
:pip_install
echo       Installing backend packages - first run can take a few minutes...
"%PY%" -m pip install --disable-pip-version-check -r "%ROOT%backend\requirements.txt"
if errorlevel 1 goto :pip_failed
powershell -NoProfile -ExecutionPolicy Bypass -Command "try { $hash = (Get-FileHash -LiteralPath $env:REQ_FILE -Algorithm SHA256).Hash; Set-Content -LiteralPath $env:STAMP_FILE -Value $hash -Encoding ASCII } catch { }" >nul 2>nul
echo       Backend packages OK.
:pip_done
echo.

rem ------------------------------------------------------------
rem Step 4: Frontend packages, first run only
rem ------------------------------------------------------------
echo [4/6] Checking frontend packages...
if exist "%ROOT%frontend\node_modules" goto :frontend_deps_ok
echo       First run: installing frontend packages - can take a few minutes...
pushd "%ROOT%frontend"
if errorlevel 1 goto :frontend_deps_failed
call npm install
set "NPM_EXIT=!ERRORLEVEL!"
popd
if not "!NPM_EXIT!"=="0" goto :frontend_deps_failed
echo       Frontend packages installed.
goto :frontend_deps_done
:frontend_deps_ok
echo       Frontend packages already installed.
:frontend_deps_done
echo.

rem ------------------------------------------------------------
rem Step 5: Backend on port 8000.
rem The browser is NOT opened until the backend answers its
rem health check. This is the fix for "Backend offline".
rem ------------------------------------------------------------
echo [5/6] Checking backend on http://127.0.0.1:8000 ...
call :check_url "http://127.0.0.1:8000/api/health"
if errorlevel 1 goto :backend_start
echo       Backend already running. Not starting a second one.
goto :backend_ready
:backend_start
echo       Backend is not running yet. Starting it in its own window...
start "ULTRON Backend" cmd /k call scripts\run-backend.bat
if errorlevel 1 goto :backend_start_failed
echo       Waiting for backend to answer - checking every second, up to 60 tries...
call :wait_for_url "http://127.0.0.1:8000/api/health" "Backend"
if errorlevel 1 goto :backend_timeout
:backend_ready
echo       Backend is answering: http://127.0.0.1:8000/api/health
echo.

rem ------------------------------------------------------------
rem Step 6: Frontend on port 5173
rem ------------------------------------------------------------
echo [6/6] Checking frontend on http://127.0.0.1:5173 ...
call :check_url "http://127.0.0.1:5173/"
if errorlevel 1 goto :frontend_start
echo       Frontend already running. Not starting a second one.
goto :frontend_ready
:frontend_start
echo       Frontend is not running yet. Starting it in its own window...
start "ULTRON Frontend" cmd /k call scripts\run-frontend.bat
if errorlevel 1 goto :frontend_start_failed
echo       Waiting for frontend to answer - checking every second, up to 60 tries...
call :wait_for_url "http://127.0.0.1:5173/" "Frontend"
if errorlevel 1 goto :frontend_timeout
:frontend_ready
echo       Frontend is answering: http://127.0.0.1:5173
echo.

rem ------------------------------------------------------------
rem Both are up. Only now open the browser.
rem ------------------------------------------------------------
echo ============================================================
echo   ULTRON IS READY, SIR
echo ============================================================
echo.
echo   Browser:         http://127.0.0.1:5173
echo   Backend health:  http://127.0.0.1:8000/api/health
echo.
echo   Keep the ULTRON Backend and ULTRON Frontend windows open.
echo   Closing the BROWSER is fine - the pet stays on screen.
echo   To stop ULTRON: close those two windows,
echo   or double-click stop-ultron.bat in this folder.
echo.
echo   App mode is preferred now: start-ultron-app.bat
echo   opens ULTRON as a desktop app window, not a browser tab.
echo   This browser launcher still works as a fallback.
echo.
echo   First time? Open the ULTRON Brain page, press Download
echo   on Qwen2.5-VL 3B, then Start. No Ollama, no API key.
echo   Then test AI Chat and the Operator screenshot.
echo.
echo   Starting the ULTRON desktop pet...
echo   The pet stays on screen even after you close the browser.
echo   Click it to give a command. Right-click it to quit the pet.
call pet\start-pet.bat
if errorlevel 1 echo   Pet did not start - double-click pet\start-pet.bat to try again.
echo.
echo   Opening your browser now...
start "" "http://127.0.0.1:5173"
echo.
echo   This launcher window can be closed now.
echo   The Backend and Frontend windows must stay open.
echo.
pause
exit /b 0

rem ============================================================
rem Error stops. Each one explains, then pauses so you can
rem read it and photograph it. Nothing fails silently.
rem ============================================================

:logdir_failed
echo.
echo [ERROR] Could not create the logs folder:
echo   %LOGDIR%
echo.
echo   ULTRON should live in Documents\ULTRON where Windows
echo   lets programs write files. Move the ULTRON folder there,
echo   then double-click start-ultron.bat again.
echo.
pause
exit /b 1

:no_python
echo.
echo [ERROR] Python was not found on this PC.
echo.
echo   1. Install Python 3.11 or newer from:
echo      https://www.python.org/downloads/
echo   2. During install, tick "Add python.exe to PATH".
echo      This tick box is on the first install screen.
echo   3. Then double-click start-ultron.bat again.
echo.
pause
exit /b 1

:old_python
echo.
echo [ERROR] Python was found, but it did not run correctly,
echo         or it is older than version 3.10.
echo.
echo   If Windows opened the Microsoft Store just now, Python is
echo   not really installed. Install Python 3.11 or newer from:
echo   https://www.python.org/downloads/
echo   During install, tick "Add python.exe to PATH".
echo   Then double-click start-ultron.bat again.
echo.
pause
exit /b 1

:no_node
echo.
echo [ERROR] Node.js or npm was not found on this PC.
echo.
echo   1. Install Node.js LTS from:
echo      https://nodejs.org/
echo   2. Close this window.
echo   3. Double-click start-ultron.bat again.
echo.
pause
exit /b 1

:venv_failed
echo.
echo [ERROR] Could not create the backend Python environment
echo         at backend\.venv
echo.
echo   Read the error text above this message.
echo   Common causes: antivirus blocking, or the ULTRON folder
echo   is in a place Windows will not let programs write to.
echo   ULTRON should live in Documents\ULTRON
echo.
echo   Photograph this whole window and send it for help.
echo.
pause
exit /b 1

:pip_failed
echo.
echo [ERROR] Installing backend Python packages failed.
echo.
echo   Read the error text above this message.
echo   Common causes: no internet connection, antivirus or
echo   firewall blocking pip, or Python is too old.
echo   Check your internet, then double-click start-ultron.bat again.
echo.
echo   If it fails again, photograph this whole window and send it.
echo.
pause
exit /b 1

:frontend_deps_failed
echo.
echo [ERROR] Installing frontend packages with npm failed.
echo.
echo   Read the error text above this message.
echo   Common causes: no internet connection, or antivirus
echo   blocking npm. Check your internet, then try again.
echo.
echo   If it fails again, photograph this whole window and send it.
echo.
pause
exit /b 1

:backend_start_failed
echo.
echo [ERROR] Windows could not open the ULTRON Backend window.
echo.
echo   Check that this file exists:
echo   %ROOT%scripts\run-backend.bat
echo.
echo   Photograph this whole window and send it for help.
echo.
pause
exit /b 1

:frontend_start_failed
echo.
echo [ERROR] Windows could not open the ULTRON Frontend window.
echo.
echo   Check that this file exists:
echo   %ROOT%scripts\run-frontend.bat
echo.
echo   Photograph this whole window and send it for help.
echo.
pause
exit /b 1

:backend_timeout
echo.
echo [ERROR] The backend did not answer after 60 tries.
echo         ULTRON was NOT opened in the browser, on purpose,
echo         so you do not get a broken "Backend offline" page.
echo.
echo   Last lines of logs\backend.log:
echo   ----------------------------------------------------------
call :show_log_tail "%BACKEND_LOG%"
echo   ----------------------------------------------------------
echo.
echo   Common causes:
echo   - Another program is already using port 8000.
echo     Double-click stop-ultron.bat, then start again.
echo   - Antivirus or firewall blocked Python.
echo   - A Python package failed to install or import.
echo.
echo   Next step: double-click diagnose-ultron.bat and
echo   photograph that whole window. Also photograph this window.
echo.
pause
exit /b 1

:frontend_timeout
echo.
echo [ERROR] The frontend did not answer after 60 tries.
echo         The backend IS running, but the web page is not.
echo.
echo   Last lines of logs\frontend.log:
echo   ----------------------------------------------------------
call :show_log_tail "%FRONTEND_LOG%"
echo   ----------------------------------------------------------
echo.
echo   Common causes:
echo   - Another program is already using port 5173.
echo     Double-click stop-ultron.bat, then start again.
echo   - Frontend packages are incomplete. Delete the folder
echo     frontend\node_modules and run start-ultron.bat again.
echo.
echo   Next step: double-click diagnose-ultron.bat and
echo   photograph that whole window. Also photograph this window.
echo.
pause
exit /b 1

rem ============================================================
rem Helpers
rem ============================================================

:check_url
rem Returns 0 if the URL answers with a success status, else 1.
powershell -NoProfile -Command "try { Invoke-WebRequest -UseBasicParsing -Uri '%~1' -TimeoutSec 2 | Out-Null; exit 0 } catch { exit 1 }" >nul 2>nul
if errorlevel 1 exit /b 1
exit /b 0

:wait_for_url
rem First argument is the URL, second is the display name.
rem Polls about once per second, 60 tries.
set "WAIT_URL=%~1"
set "WAIT_NAME=%~2"
set "WAIT_OK="
for /L %%I in (1,1,60) do (
    if not defined WAIT_OK (
        call :check_url "!WAIT_URL!"
        if not errorlevel 1 set "WAIT_OK=1"
        if not defined WAIT_OK echo       Waiting for !WAIT_NAME! ... attempt %%I of 60
        if not defined WAIT_OK ping -n 2 -w 1000 127.0.0.1 >nul
    )
)
if defined WAIT_OK exit /b 0
exit /b 1

:show_log_tail
rem First argument is the full path of the log file.
rem Prints the last 30 lines of that log.
if exist "%~1" goto :show_log_tail_exists
echo   No log file yet at: %~1
exit /b 0
:show_log_tail_exists
set "TAIL_LOG=%~1"
powershell -NoProfile -Command "Get-Content -LiteralPath $env:TAIL_LOG -Tail 30"
exit /b 0
