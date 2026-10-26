@echo off
cd /d %~dp0host
rem One-time setup on a new PC: create host\.venv, install requirements, copy .env.example (#92)
where uv >nul 2>nul
if errorlevel 1 (
  echo uv not found. Using python -m venv and pip.
  python -m venv .venv || (echo Python 3.11+ is needed. & pause & exit /b 1)
  .venv\Scripts\python -m pip install -r requirements.txt || (echo Install failed. & pause & exit /b 1)
) else (
  uv venv .venv --python 3.11 || (echo Could not create .venv. & pause & exit /b 1)
  uv pip install --python .venv\Scripts\python.exe -r requirements.txt || (echo Install failed. & pause & exit /b 1)
)
if not exist .env (
  copy .env.example .env >nul
  echo Created host\.env from .env.example. Fill in the model server values before running run_host.bat.
)
echo Done. Next: fill host\.env, then run run_host.bat
pause
