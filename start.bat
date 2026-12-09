@echo off
rem Starts the Mantella server with its own Python. Its settings and logs are in Documents\My Games\Mantella.
cd /d "%~dp0"
if not exist "%~dp0python\python.exe" (
    echo Mantella is not set up yet: run setup.bat in this folder first.
    pause
    exit /b 1
)
"%~dp0python\python.exe" main.py
