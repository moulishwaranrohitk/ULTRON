@echo off
rem ULTRON desktop pet starter. Safe to double-click any time.
rem Hands over to the hidden launcher (-PetOnly) and closes at once,
rem so no CMD window stays open. If the pet is already running
rem (logs\pet.pid), the launcher does nothing - no duplicate pets.
rem Relative paths only: folder names with brackets/commas/spaces
rem broke absolute-path spawning before.
setlocal
cd /d "%~dp0.."
if exist "%~dp0..\scripts\launch-ultron-hidden.vbs" goto :launch
echo [ERROR] scripts\launch-ultron-hidden.vbs is missing.
echo Please re-extract the ULTRON zip over this folder, Sir.
pause
exit /b 1
:launch
start "" wscript.exe "%~dp0..\scripts\launch-ultron-hidden.vbs" -PetOnly
exit /b 0
