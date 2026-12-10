@echo off
setlocal
cd /d "%~dp0"
if exist ".venv\Scripts\python.exe" goto deps
where py >nul 2>nul
if errorlevel 1 goto python
py -3.12 -m venv .venv
if not errorlevel 1 goto deps
py -3 -m venv .venv
if not errorlevel 1 goto deps
:python
python -m venv .venv
if errorlevel 1 goto fail
:deps
".venv\Scripts\python.exe" -c "import tkinter, PIL, pystray, keyring, dns, qrcode, openpyxl, reportlab" >nul 2>nul
if not errorlevel 1 exit /b 0
".venv\Scripts\python.exe" -m pip install -r requirements.txt
if errorlevel 1 goto fail
exit /b 0
:fail
echo Setup failed. Install Python 3.12 x64 from https://www.python.org/downloads/ and retry.
pause
exit /b 1
