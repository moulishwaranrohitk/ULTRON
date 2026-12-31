@echo off
rem ULTRON app launcher. Double-clicking a .bat always flashes a CMD
rem window for a split second - that flash is this file handing over
rem to the hidden launcher and closing immediately. Nothing stays
rem open: no launcher CMD, no backend CMD, no pip on normal launches.
rem For zero flash, use the Desktop ULTRON icon (create it once with
rem create-desktop-shortcut.bat); it starts the hidden launcher
rem directly without any CMD window at all.
setlocal
cd /d "%~dp0"
if exist "%~dp0scripts\launch-ultron-hidden.vbs" goto :launch
echo [ERROR] scripts\launch-ultron-hidden.vbs is missing.
echo Please re-extract the ULTRON zip over this folder, Sir.
echo Then double-click start-ultron-app.bat again.
pause
exit /b 1
:launch
start "" wscript.exe "%~dp0scripts\launch-ultron-hidden.vbs"
exit /b 0
