@echo off
setlocal
cd /d "%~dp0"
py -3 -m app.server
if errorlevel 1 pause
