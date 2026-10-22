@echo off
cd /d %~dp0app
rem Build every time so the exe matches the current code (fast when nothing changed)
call flutter build windows --release
if errorlevel 1 (echo Build failed & pause & exit /b 1)
start "" build\windows\x64\runner\Release\agent_desktop.exe
