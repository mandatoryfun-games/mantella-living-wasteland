@echo off
rem Closes the Mantella server: stop.ps1 asks it to close, and closes it by force only when it does not.
rem A port other than 4999 (changed in the advanced settings) goes after the name: stop.bat 5000
setlocal
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0stop.ps1" %*
set "code=%errorlevel%"
pause
exit /b %code%
