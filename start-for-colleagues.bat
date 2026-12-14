@echo off
cd /d "%~dp0"
if not exist .venv ( py -m venv .venv || python -m venv .venv )
.venv\Scripts\python -m pip install -r requirements.txt || goto :fail
set /p DEMO_ACCESS_CODE=Choose an access code for your colleagues: 
set HOST=0.0.0.0
echo.
echo Colleagues on the same Wi-Fi open  http://YOUR-IPv4-ADDRESS:8000
ipconfig | findstr IPv4
echo.
.venv\Scripts\python run.py
:fail
pause
