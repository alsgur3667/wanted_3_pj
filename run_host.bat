@echo off
cd /d %~dp0host
rem A new PC has no host\.venv yet. Say what to do instead of closing the window (#92)
if not exist .venv\Scripts\python.exe (
  echo host\.venv is missing. Run setup_host.bat once, fill host\.env, then run this again.
  pause
  exit /b 1
)
.venv\Scripts\python -m agent_host
if errorlevel 1 (echo Host stopped with an error. See the message above. & pause & exit /b 1)
