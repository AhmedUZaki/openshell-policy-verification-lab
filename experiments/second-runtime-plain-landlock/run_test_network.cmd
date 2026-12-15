@echo off
setlocal EnableExtensions
title O01 network extension: plain Landlock TCP port mediation (runs inside WSL)
cd /d "%~dp0"

echo ============================================================
echo  O01 network extension: plain Landlock TCP bind/connect
echo ============================================================
echo  Tests Landlock's port-based TCP mediation (ABI ^>= 4, kernel
echo  6.7+). Not a reproduction of OpenShell's destination-host
echo  tests (N01-N10) -- Landlock mediates by port, not by host.
echo  No root needed.
echo.

where wsl.exe >nul 2>nul
if errorlevel 1 (
  echo ERROR: wsl.exe not found. Install WSL2 first: wsl --install
  goto :end
)

set "DISTRO=%~1"
if defined DISTRO goto :settings_done
set /p "DISTRO=WSL distro name, empty = default distro []: "
:settings_done
set "WSLD="
if defined DISTRO set "WSLD=-d %DISTRO%"

for /f "delims=" %%t in ('powershell -NoProfile -Command "Get-Date -Format yyyyMMdd-HHmmss"') do set "STAMP=%%t"
set "OUTWIN=%~dp0results-network\run-%STAMP%"
mkdir "%OUTWIN%" 2>nul

for /f "delims=" %%p in ('wsl.exe %WSLD% wslpath -a "%~dp0landlock_network_case_study.py"') do set "PYL=%%p"
for /f "delims=" %%p in ('wsl.exe %WSLD% wslpath -a "%OUTWIN%"') do set "OUTL=%%p"
if not defined PYL (
  echo ERROR: could not translate paths with WSL. Is the distro name right? ^(wsl -l^)
  goto :end
)

echo Results folder : %OUTWIN%
echo.

wsl.exe %WSLD% --exec bash -c "tr -d '\r' < \"$0\" > /tmp/o01_net.py; python3 /tmp/o01_net.py --out \"$1\"; rc=$?; rm -f /tmp/o01_net.py; exit $rc" "%PYL%" "%OUTL%"
set "RC=%ERRORLEVEL%"

echo.
if "%RC%"=="0" (
  echo Done. Results: %OUTWIN%
) else (
  echo Finished with exit code %RC%. See the messages above.
)

:end
echo.
if not defined O01_NOPAUSE pause
endlocal
