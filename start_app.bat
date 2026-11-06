@echo off
rem The only file to open. First run installs and builds, later runs open the app right away.
rem The app starts the host itself and the host ends with the app.
setlocal
set "ROOT=%~dp0"
set "ROOT=%ROOT:~0,-1%"
for /f "usebackq delims=" %%A in (`powershell -NoProfile -ExecutionPolicy Bypass -File "%ROOT%\scripts\launcher_check.ps1" -Root "%ROOT%"`) do call :%%A || exit /b 1
exit /b 0

:setup
echo Installing what the host needs. The first time can take several minutes.
call "%ROOT%\setup_host.bat" /quiet
exit /b %errorlevel%

:build
echo Building the app because the code changed.
call "%ROOT%\run_app.bat"
exit /b %errorlevel%

:open
start "" "%ROOT%\app\build\windows\x64\runner\Release\agent_desktop.exe"
exit /b 0

:stop
echo The app is not built and Flutter was not found.
echo Install Flutter from https://docs.flutter.dev/get-started/install and open this file again.
pause
exit /b 1
