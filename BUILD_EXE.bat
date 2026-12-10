@echo off
setlocal
cd /d "%~dp0"
call SETUP.bat
if errorlevel 1 exit /b 1
".venv\Scripts\python.exe" -m pip install -r requirements-build.txt
if errorlevel 1 goto fail
".venv\Scripts\python.exe" -m unittest discover -v
if errorlevel 1 goto fail
".venv\Scripts\python.exe" -m PyInstaller --noconfirm --clean --onefile --windowed --name INTERHOST_Network_Pro --icon wifi.ico --hidden-import pystray._win32 --hidden-import keyring.backends.Windows --collect-submodules keyring.backends --collect-data keyring --collect-submodules dns --hidden-import speedtest --copy-metadata speedtest-cli mini.py
if errorlevel 1 goto fail
if not exist "dist\INTERHOST_Network_Pro.exe" goto fail
echo.
echo EXE: %CD%\dist\INTERHOST_Network_Pro.exe
explorer "%CD%\dist"
pause
exit /b 0
:fail
echo Build failed. Check the error messages above.
pause
exit /b 1
