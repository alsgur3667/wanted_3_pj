@echo off
rem One file to open the app: uses the built exe, and builds it only the first time. The app starts the host itself.
set "EXE=%~dp0app\build\windows\x64\runner\Release\agent_desktop.exe"
if exist "%EXE%" (
  start "" "%EXE%"
) else (
  call "%~dp0run_app.bat"
)
