@echo off
rem Demo host: opens the server tunnels that are not open yet, then starts the host with the chosen model.
rem   demo-host.bat            server model (team server Qwen), the default
rem   demo-host.bat gpt        GPT
rem   demo-host.bat auto       the models that work, in order: CLI, server, GPT
rem   demo-host.bat cli        Claude CLI logged in on this PC
rem This choice wins over the saved one for this run. Switch any time in the app: Model management (drop-down).
rem Needs LLM_SERVER_BASE_URL and LLM_GPT_API_KEY in host\.env (see host\.env.example and docs\demo\README.md).
setlocal
set "ROOT=%~dp0"
set "CHOICE=%~1"
if "%CHOICE%"=="" set "CHOICE=server"
if /i not "%CHOICE%"=="server" if /i not "%CHOICE%"=="gpt" if /i not "%CHOICE%"=="auto" if /i not "%CHOICE%"=="cli" (
  echo Unknown model "%CHOICE%". Use server, gpt, cli or auto.
  pause & exit /b 1
)

findstr /r /c:"^LLM_SERVER_BASE_URL=." /c:"^LLM_GPT_API_KEY=." "%ROOT%host\.env" >nul 2>&1
if errorlevel 1 (
  echo host\.env has no LLM_SERVER_BASE_URL or LLM_GPT_API_KEY, so the model cannot be switched.
  echo The host will use the OPENAI_* values as before. See host\.env.example.
)

rem Tunnels: gateway 8210 (model + call records), stt 8230 (meeting recordings), dashboard 8240
call :tunnel gateway 8210
call :tunnel stt 8230
call :tunnel dashboard 8240

echo Starting the host with model: %CHOICE%
set "LLM_FORCE=%CHOICE%"
call "%ROOT%run_host.bat"
exit /b %errorlevel%

:tunnel
netstat -ano | findstr /r /c:"127\.0\.0\.1:%2 .*LISTENING" >nul
if errorlevel 1 (
  echo Opening tunnel %1 on port %2 in a new window
  start "tunnel %1 (%2)" /d "%ROOT%" cmd /k python server/ops.py tunnel %1
) else (
  echo Tunnel %1 on port %2 is already open
)
exit /b 0
