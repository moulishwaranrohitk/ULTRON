@echo off
setlocal
title ULTRON - Desktop Shortcut
cd /d "%~dp0"
set "ULTRON_ROOT=%~dp0"

echo ============================================================
echo   Create the ULTRON Desktop shortcut
echo ============================================================
echo.
echo   This puts an ULTRON icon on your Desktop. Double-clicking
echo   it opens only the ULTRON app window and the desktop pet -
echo   no CMD window, no backend window, no installing/logging in.
echo   The shortcut starts the hidden launcher directly
echo   (wscript.exe + scripts\launch-ultron-hidden.vbs).
echo.
if exist "%ULTRON_ROOT%scripts\launch-ultron-hidden.vbs" goto :create
echo [ERROR] scripts\launch-ultron-hidden.vbs is missing.
echo Please re-extract the ULTRON zip over this folder, Sir.
echo Then double-click create-desktop-shortcut.bat again.
echo.
pause
exit /b 1
:create
powershell -NoProfile -ExecutionPolicy Bypass -Command "$root = $env:ULTRON_ROOT; $desktop = [Environment]::GetFolderPath('Desktop'); $link = Join-Path $desktop 'ULTRON.lnk'; $shell = New-Object -ComObject WScript.Shell; $sc = $shell.CreateShortcut($link); $sc.TargetPath = Join-Path $env:SystemRoot 'System32\wscript.exe'; $q = [char]34; $sc.Arguments = $q + (Join-Path $root 'scripts\launch-ultron-hidden.vbs') + $q; $sc.WorkingDirectory = $root; $sc.Description = 'ULTRON - personal AI assistant'; $icon = Join-Path $root 'app\ultron.ico'; if (Test-Path $icon) { $sc.IconLocation = $icon + ',0' }; $sc.Save(); Write-Host ('Shortcut created: ' + $link)"
if errorlevel 1 goto :failed
echo.
echo   Done, Sir. Look for the ULTRON icon on your Desktop.
echo   Double-click it: only the app window and pet open.
echo   If you move the ULTRON folder later, run this file again.
echo.
pause
exit /b 0

:failed
echo.
echo [ERROR] Could not create the Desktop shortcut.
echo   ULTRON still works: double-click start-ultron-app.bat
echo   in this folder. Photograph this window if you want help.
echo.
pause
exit /b 1
