@echo off
setlocal
cd /d "%~dp0"
py -3 -m app.main --legacy
if errorlevel 1 pause

