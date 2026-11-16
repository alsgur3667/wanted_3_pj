@echo off
rem Shared build launcher. Copied into the zip as the Korean-named start file.
rem Keep this file ASCII only: cmd reads batch files in the system code page, so Korean text here breaks.
rem All messages and steps are in app\launch.ps1.
setlocal
if not exist "%~dp0app\launch.ps1" (
  echo Extract the whole zip to a folder first, then open the start file inside that folder.
  echo  - Right-click the zip, choose "Extract All", then open the extracted folder.
  pause
  exit /b 1
)
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0app\launch.ps1" -Root "%~dp0."
if errorlevel 1 pause
exit /b 0
