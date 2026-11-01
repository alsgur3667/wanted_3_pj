@echo off
rem Demo build: the same app with the demo panel on (DEMO_MODE), copied to app\build\demo so it stays apart
rem from the everyday app. Scripts: docs\demo\play\*.json (see docs\demo\README.md).
rem Flutter cannot read a project path with Korean letters (#179), so we build from a virtual drive (subst).
setlocal
set "ROOT=%~dp0"
set "ROOT=%ROOT:~0,-1%"
if "%DEMO_DRIVE%"=="" set "DEMO_DRIVE=Q:"
if not exist "%DEMO_DRIVE%\app\pubspec.yaml" (
  subst %DEMO_DRIVE% "%ROOT%"
  if errorlevel 1 (echo %DEMO_DRIVE% is in use. Set DEMO_DRIVE to a free letter, e.g. set DEMO_DRIVE=R: & pause & exit /b 1)
)
pushd %DEMO_DRIVE%\app
call flutter build windows --release --no-tree-shake-icons --dart-define=DEMO_MODE=true
if errorlevel 1 (
  echo Build failed. If the drive letter changed since the last build, run "flutter clean" in %DEMO_DRIVE%\app once.
  popd & pause & exit /b 1
)
popd
robocopy "%ROOT%\app\build\windows\x64\runner\Release" "%ROOT%\app\build\demo" /MIR /NFL /NDL /NJH /NJS /NP >nul
if errorlevel 8 (echo Copy failed & pause & exit /b 1)
start "" "%ROOT%\app\build\demo\agent_desktop.exe"
