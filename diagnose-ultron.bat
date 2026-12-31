@echo off
setlocal EnableDelayedExpansion
title ULTRON - Diagnose
cd /d "%~dp0"
set "ROOT=%~dp0"
set "LOGDIR=%ROOT%logs"
set "BACKEND_LOG=%LOGDIR%\backend.log"
set "FRONTEND_LOG=%LOGDIR%\frontend.log"
set "APP_LOG=%LOGDIR%\app.log"

echo ============================================================
echo   ULTRON Diagnose
echo ============================================================
echo   Folder: %ROOT%
echo   Date:   %DATE% %TIME%
echo.
echo   This checks everything and changes nothing.
echo   At the end, photograph this whole window and send it.
echo   You may need to scroll up to photograph all of it.
echo.

echo ------------------------------------------------------------
echo Python
echo ------------------------------------------------------------
where python >nul 2>nul
if errorlevel 1 goto :diag_no_python
echo Python found:
python --version
python -c "import sys; sys.exit(0 if sys.version_info>=(3,10) else 1)"
if errorlevel 1 goto :diag_old_python
echo Python version is 3.10 or newer: OK
goto :diag_python_done
:diag_no_python
echo Python: NOT FOUND on PATH
echo Install Python 3.11 or newer from https://www.python.org/downloads/
echo During install, tick "Add python.exe to PATH".
goto :diag_python_done
:diag_old_python
echo Python version check FAILED: older than 3.10, or the
echo Microsoft Store stub is answering instead of real Python.
:diag_python_done
echo.

echo ------------------------------------------------------------
echo Node.js and npm - optional, only for browser/dev mode
echo ------------------------------------------------------------
where node >nul 2>nul
if errorlevel 1 goto :diag_no_node
echo Node found:
node --version
goto :diag_node_done
:diag_no_node
echo Node: NOT FOUND on PATH - OK for app mode.
echo Node is only needed for start-ultron.bat browser/dev mode.
:diag_node_done
where npm >nul 2>nul
if errorlevel 1 goto :diag_no_npm
echo npm found:
call npm --version
goto :diag_npm_done
:diag_no_npm
echo npm: NOT FOUND on PATH - OK for app mode.
:diag_npm_done
echo.

echo ------------------------------------------------------------
echo ULTRON folders and files
echo ------------------------------------------------------------
if exist "%ROOT%backend\.venv\Scripts\python.exe" goto :diag_venv_yes
echo Backend venv: MISSING - backend\.venv\Scripts\python.exe not found
goto :diag_venv_done
:diag_venv_yes
echo Backend venv: exists
:diag_venv_done
if exist "%ROOT%backend\requirements.txt" goto :diag_req_yes
echo backend\requirements.txt: MISSING
goto :diag_req_done
:diag_req_yes
echo backend\requirements.txt: exists
:diag_req_done
if exist "%ROOT%frontend\node_modules" goto :diag_nm_yes
echo Frontend packages: not installed - OK for app mode, needed only for Vite dev.
goto :diag_nm_done
:diag_nm_yes
echo Frontend packages: frontend\node_modules exists
:diag_nm_done
if exist "%ROOT%frontend\dist\index.html" goto :diag_dist_yes
echo Built app HUD: MISSING - frontend\dist\index.html not found
goto :diag_dist_done
:diag_dist_yes
echo Built app HUD: frontend\dist\index.html exists
:diag_dist_done
if exist "%ROOT%app\ultron_app.py" goto :diag_app_yes
echo App shell: MISSING - app\ultron_app.py not found
goto :diag_app_done
:diag_app_yes
echo App shell: app\ultron_app.py exists
:diag_app_done
if exist "%ROOT%start-ultron-app.bat" goto :diag_launcher_yes
echo App launcher: MISSING - start-ultron-app.bat not found
goto :diag_launcher_done
:diag_launcher_yes
echo App launcher: start-ultron-app.bat exists
:diag_launcher_done
if exist "%ROOT%setup-gemini.bat" goto :diag_gemini_yes
echo Gemini setup helper: MISSING - setup-gemini.bat not found
goto :diag_gemini_done
:diag_gemini_yes
echo Gemini setup helper: setup-gemini.bat exists - key is never shown here
:diag_gemini_done
if exist "%ROOT%pet\wake_listener.ps1" goto :diag_wake_yes
echo Pet wake listener: MISSING - pet\wake_listener.ps1 not found
goto :diag_wake_done
:diag_wake_yes
echo Pet wake listener: pet\wake_listener.ps1 exists
:diag_wake_done
if not exist "%ROOT%backend\.venv\Scripts\python.exe" goto :diag_imports_done
"%ROOT%backend\.venv\Scripts\python.exe" -c "import edge_tts; print('edge-tts import: OK')" 2>nul
if errorlevel 1 echo edge-tts import: FAILED - neural voice unavailable, app fallback still works
"%ROOT%backend\.venv\Scripts\python.exe" -c "import webview; print('pywebview import: OK - native app window available')" 2>nul
if errorlevel 1 echo pywebview import: not available - Edge --app fallback will be used
:diag_imports_done
if exist "%ROOT%scripts\run-backend.bat" goto :diag_script_yes
echo scripts\run-backend.bat: MISSING
goto :diag_script_done
:diag_script_yes
echo scripts\run-backend.bat: exists
:diag_script_done
echo.

echo ------------------------------------------------------------
echo Backend health check - http://127.0.0.1:8000/api/health
echo ------------------------------------------------------------
powershell -NoProfile -Command "try { $r = Invoke-WebRequest -UseBasicParsing -Uri 'http://127.0.0.1:8000/api/health' -TimeoutSec 3; Write-Host ('Backend health: OK, HTTP ' + $r.StatusCode); Write-Host $r.Content } catch { Write-Host 'Backend health: FAILED - nothing answering on port 8000.' }"
echo.

echo ------------------------------------------------------------
echo App HUD check - http://127.0.0.1:8000/
echo ------------------------------------------------------------
powershell -NoProfile -Command "try { $r = Invoke-WebRequest -UseBasicParsing -Uri 'http://127.0.0.1:8000/' -TimeoutSec 3; Write-Host ('App HUD: OK, HTTP ' + $r.StatusCode) } catch { Write-Host 'App HUD: FAILED - backend not serving the built HUD on port 8000.' }"
echo.
echo ------------------------------------------------------------
echo Optional Vite dev frontend - http://127.0.0.1:5173
echo ------------------------------------------------------------
powershell -NoProfile -Command "try { $r = Invoke-WebRequest -UseBasicParsing -Uri 'http://127.0.0.1:5173/' -TimeoutSec 3; Write-Host ('Vite dev frontend: OK, HTTP ' + $r.StatusCode) } catch { Write-Host 'Vite dev frontend: not running - normal in app mode.' }"
echo.

echo ------------------------------------------------------------
echo Last 30 lines of logs\backend.log
echo ------------------------------------------------------------
call :show_log_tail "%BACKEND_LOG%"
echo.

echo ------------------------------------------------------------
echo Last 30 lines of logs\app.log
echo ------------------------------------------------------------
call :show_log_tail "%APP_LOG%"
echo.
echo ------------------------------------------------------------
echo Last 30 lines of logs\frontend.log - dev mode only
echo ------------------------------------------------------------
call :show_log_tail "%FRONTEND_LOG%"
echo.

echo ------------------------------------------------------------
echo Hidden launcher, pid files, pip stamps and launcher logs
echo ------------------------------------------------------------
if exist "%ROOT%scripts\diagnose-extra.ps1" goto :diag_extra_yes
echo scripts\diagnose-extra.ps1: MISSING
goto :diag_extra_done
:diag_extra_yes
powershell -NoProfile -ExecutionPolicy Bypass -File "%ROOT%scripts\diagnose-extra.ps1"
:diag_extra_done
echo.
echo ============================================================
echo   Diagnose finished.
echo.
echo   Photograph this whole window and send it.
echo   Scroll up first so the top part is included too.
echo ============================================================
echo.
pause
exit /b 0

:show_log_tail
rem First argument is the full path of the log file.
if exist "%~1" goto :show_log_tail_exists
echo No log file yet at: %~1
exit /b 0
:show_log_tail_exists
set "TAIL_LOG=%~1"
powershell -NoProfile -Command "Get-Content -LiteralPath $env:TAIL_LOG -Tail 30"
exit /b 0
