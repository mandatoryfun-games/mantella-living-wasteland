@echo off
rem Mantella server, first-time setup. Run once, from this folder; run again to repair.
rem  1. A private Python (the python.org NuGet package: the full Python, nothing registered with Windows) in
rem     %LOCALAPPDATA%\Mantella\python: outside the list's folder, so an update of the list leaves it alone
rem  2. The server's packages (requirements.txt) into that Python
rem  3. The server is started and the Setup page opened: everything else is set there
setlocal
cd /d "%~dp0"

set "PY_VERSION=3.11.9"
set "PY_SHA256=9283876d58c017e0e846f95b490da3bca0fc0a6ee1134b2870677cfb7eec3c67"
set "PY_URL=https://api.nuget.org/v3-flatcontainer/python/%PY_VERSION%/python.%PY_VERSION%.nupkg"
if not defined MANTELLA_PYTHON set "MANTELLA_PYTHON=%LOCALAPPDATA%\Mantella\python"
set "PY=%MANTELLA_PYTHON%\python.exe"

if exist "%PY%" (
    echo Python %PY_VERSION% is already in %MANTELLA_PYTHON%
    goto packages
)

echo Downloading Python %PY_VERSION% from python.org's NuGet package...
powershell -NoProfile -ExecutionPolicy Bypass -Command ^
  "$ErrorActionPreference = 'Stop';" ^
  "$zip = Join-Path $env:TEMP 'mantella_python.zip';" ^
  "Invoke-WebRequest -UseBasicParsing -Uri '%PY_URL%' -OutFile $zip;" ^
  "$hash = (Get-FileHash -Algorithm SHA256 $zip).Hash.ToLower();" ^
  "if ($hash -ne '%PY_SHA256%') { Remove-Item $zip; throw ('The download is not the expected file (SHA-256 ' + $hash + ')') }" ^
  "$unpacked = Join-Path $env:TEMP 'mantella_python';" ^
  "if (Test-Path $unpacked) { Remove-Item -Recurse -Force $unpacked }" ^
  "Expand-Archive -Path $zip -DestinationPath $unpacked;" ^
  "New-Item -ItemType Directory -Force (Split-Path $env:MANTELLA_PYTHON) | Out-Null;" ^
  "Move-Item (Join-Path $unpacked 'tools') $env:MANTELLA_PYTHON;" ^
  "Remove-Item -Recurse -Force $unpacked; Remove-Item $zip"
if errorlevel 1 (
    echo.
    echo Python could not be set up. Check the internet connection and run setup.bat again.
    pause
    exit /b 1
)

:packages
echo Installing the server's packages. The first time this downloads about 1 GB and takes several minutes...
"%PY%" -m pip install --disable-pip-version-check --no-warn-script-location -r requirements.txt -c constraints.txt
if errorlevel 1 (
    echo.
    echo The packages could not be installed. Check the internet connection and run setup.bat again.
    pause
    exit /b 1
)

rem what was installed, so start.bat sees when an update of the list brings other packages
copy /y requirements.txt "%MANTELLA_PYTHON%\mantella_requirements.txt" >nul
copy /y constraints.txt "%MANTELLA_PYTHON%\mantella_constraints.txt" >nul

echo.
echo Setup is done. From now on, start the server with start.bat.
rem /nostart: set up only (a trial run of this file starts no server and opens no page)
if /i "%~1"=="/nostart" exit /b 0
echo The server starts in its own window; the Setup page opens in your browser once it answers.
start "Mantella server" "%~dp0start.bat"
powershell -NoProfile -ExecutionPolicy Bypass -Command ^
  "$url = 'http://localhost:4999/setup';" ^
  "for ($i = 0; $i -lt 90; $i++) { try { Invoke-WebRequest -UseBasicParsing -TimeoutSec 2 $url | Out-Null; break } catch { Start-Sleep 2 } }" ^
  "Start-Process $url"
