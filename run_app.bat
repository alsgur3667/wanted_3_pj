@echo off
cd /d %~dp0app
if not exist build\windows\x64\runner\Release\agent_desktop.exe flutter build windows --release
start "" build\windows\x64\runner\Release\agent_desktop.exe
