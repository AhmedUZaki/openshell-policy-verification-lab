@echo off
setlocal EnableExtensions
title R02 non-overlay-mount test (runs inside WSL)
cd /d "%~dp0"

echo ============================================================
echo  R02: is the F3_3 bypass specific to overlayfs?
echo ============================================================
echo  Landlock-only test (no OpenShell, no Docker). Compares a
echo  bind mount (and a plain directory) against overlayfs, under
echo  the same read-only Landlock ruleset.
echo.

where wsl.exe >nul 2>nul
if errorlevel 1 (
  echo ERROR: wsl.exe not found. Install WSL2 first: wsl --install
  goto :end
)

set "RUNS=%~1"
set "DISTRO=%~2"
if defined RUNS goto :settings_done
set "RUNS=5"
set /p "RUNS=Repetitions [5]: "
if not defined RUNS set "RUNS=5"
set "DISTRO="
set /p "DISTRO=WSL distro name, empty = default distro []: "
:settings_done
set "WSLD="
if defined DISTRO set "WSLD=-d %DISTRO%"

for /f "delims=0123456789" %%a in ("%RUNS%") do (
  echo ERROR: repetitions must be a whole number, got "%RUNS%".
  goto :end
)

for /f "delims=" %%t in ('powershell -NoProfile -Command "Get-Date -Format yyyyMMdd-HHmmss"') do set "STAMP=%%t"
set "OUTWIN=%~dp0results\run-%STAMP%"
mkdir "%OUTWIN%" 2>nul

for /f "delims=" %%p in ('wsl.exe %WSLD% wslpath -a "%~dp0landlock_bind_mount_test.py"') do set "PYL=%%p"
for /f "delims=" %%p in ('wsl.exe %WSLD% wslpath -a "%OUTWIN%"') do set "OUTL=%%p"
if not defined PYL (
  echo ERROR: could not translate paths with WSL. Is the distro name right? ^(wsl -l^)
  goto :end
)

echo Repetitions    : %RUNS%
echo Results folder : %OUTWIN%
echo.

rem Copy the script to a temp file inside WSL (LF endings), run it as root, then remove it.
wsl.exe %WSLD% -u root --exec bash -c "tr -d '\r' < \"$0\" > /tmp/r02_test.py; python3 /tmp/r02_test.py --runs $1 --out \"$2\"; rc=$?; rm -f /tmp/r02_test.py; exit $rc" "%PYL%" "%RUNS%" "%OUTL%"
set "RC=%ERRORLEVEL%"

echo.
if "%RC%"=="0" (
  echo Done. Results: %OUTWIN%
) else (
  echo Finished with exit code %RC%. See the messages above.
)

:end
echo.
if not defined R02_NOPAUSE pause
endlocal
