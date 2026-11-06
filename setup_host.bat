@echo off
rem Install what the host needs (#92). start_app.bat calls this with /quiet, so it does not stop to wait on success.
cd /d %~dp0host
where uv >nul 2>nul
if errorlevel 1 (
  echo uv not found. Using python -m venv and pip.
  if not exist .venv\Scripts\python.exe (
    python -m venv .venv || (echo Python 3.11+ is needed. & pause & exit /b 1)
  )
  .venv\Scripts\python -m pip install -r requirements.txt || (echo Install failed. & pause & exit /b 1)
) else (
  if not exist .venv\Scripts\python.exe (
    uv venv .venv --python 3.11 || (echo Could not create .venv. & pause & exit /b 1)
  )
  uv pip install --python .venv\Scripts\python.exe -r requirements.txt || (echo Install failed. & pause & exit /b 1)
)
type nul > .venv\.requirements-installed
if not exist .env (
  copy .env.example .env >nul
  echo Created host\.env from .env.example. Fill it in only when you use a model server instead of your Claude login.
)
echo Done.
if /i not "%~1"=="/quiet" pause
exit /b 0
