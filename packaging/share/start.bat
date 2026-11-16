@echo off
rem Shared build launcher. Copied into the zip as the Korean-named start file.
rem Keep this file ASCII only: cmd reads batch files in the system code page, so Korean text here breaks.
rem All messages and steps are in app\launch.ps1.
setlocal
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0app\launch.ps1" -Root "%~dp0."
if errorlevel 1 pause
exit /b 0
