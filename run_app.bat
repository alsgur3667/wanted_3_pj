@echo off
cd /d %~dp0app
rem Build every time so the exe matches the current code (fast when nothing changed).
rem Keep all icons: the trimmed icon font was not refreshed on 10/23 and new icons went blank
call flutter build windows --release --no-tree-shake-icons
if errorlevel 1 (echo Build failed & pause & exit /b 1)
start "" build\windows\x64\runner\Release\agent_desktop.exe
