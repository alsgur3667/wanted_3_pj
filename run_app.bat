@echo off
rem Everyday app: builds if needed, then opens it. The app starts the host itself (app\lib\host\host_supervisor.dart).
rem Flutter cannot read a project path with Korean letters (#179), so we build from a virtual drive (subst).
setlocal
set "ROOT=%~dp0"
set "ROOT=%ROOT:~0,-1%"
if "%DEMO_DRIVE%"=="" set "DEMO_DRIVE=Q:"
if not exist "%DEMO_DRIVE%\app\pubspec.yaml" (
  subst %DEMO_DRIVE% "%ROOT%"
  if errorlevel 1 (echo %DEMO_DRIVE% is in use. Set DEMO_DRIVE to a free letter, e.g. set DEMO_DRIVE=R: & pause & exit /b 1)
)
rem The letter may already point to another checkout. Building that one would then open this folder's old exe.
set "MARK=.drive-check-%RANDOM%%RANDOM%"
type nul > "%ROOT%\%MARK%"
if not exist "%DEMO_DRIVE%\%MARK%" (
  del "%ROOT%\%MARK%"
  echo %DEMO_DRIVE% points to another folder. Set DEMO_DRIVE to a free letter, e.g. set DEMO_DRIVE=R:
  pause
  exit /b 1
)
del "%ROOT%\%MARK%"
pushd %DEMO_DRIVE%\app
rem Build every time so the exe matches the current code (fast when nothing changed).
rem Keep all icons: the trimmed icon font was not refreshed on 10/23 and new icons went blank
call flutter build windows --release --no-tree-shake-icons
if errorlevel 1 (
  echo Build failed. If the drive letter changed since the last build, run "flutter clean" in %DEMO_DRIVE%\app once.
  popd & pause & exit /b 1
)
popd
start "" "%ROOT%\app\build\windows\x64\runner\Release\agent_desktop.exe"
