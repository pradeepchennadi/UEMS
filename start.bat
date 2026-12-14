@echo off
cd /d "%~dp0"
if not exist .venv ( py -m venv .venv || python -m venv .venv )
.venv\Scripts\python -m pip install -r requirements.txt || goto :fail
start "" http://localhost:8000
.venv\Scripts\python run.py
:fail
pause
