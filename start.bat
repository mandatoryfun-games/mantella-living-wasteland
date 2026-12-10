@echo off
rem Starts the Mantella server with its own Python, which setup.bat keeps in %LOCALAPPDATA%\Mantella\python, outside
rem the list's folder: an update of the list leaves it alone. Its settings and logs are in Documents\My Games\Mantella.
setlocal
cd /d "%~dp0"
if not defined MANTELLA_PYTHON set "MANTELLA_PYTHON=%LOCALAPPDATA%\Mantella\python"
if not exist "%MANTELLA_PYTHON%\python.exe" (
    echo Mantella is not set up yet: run setup.bat in this folder first.
    pause
    exit /b 1
)
rem an update of the list can bring other packages: they are installed once, before the server starts
fc /b requirements.txt "%MANTELLA_PYTHON%\mantella_requirements.txt" >nul 2>&1 || goto packages
fc /b constraints.txt "%MANTELLA_PYTHON%\mantella_constraints.txt" >nul 2>&1 || goto packages
goto run

:packages
echo This version of the list changed what the server needs: installing the server's packages first...
call "%~dp0setup.bat" /nostart
if errorlevel 1 exit /b 1

:run
"%MANTELLA_PYTHON%\python.exe" main.py
