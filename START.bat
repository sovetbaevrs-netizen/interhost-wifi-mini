@echo off
setlocal
cd /d "%~dp0"
call SETUP.bat
if errorlevel 1 exit /b 1
start "INTERHOST Network Pro" ".venv\Scripts\pythonw.exe" "%~dp0mini.py"
