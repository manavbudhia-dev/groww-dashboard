@echo off
cd /d "%~dp0"
if not exist venv py -3 -m venv venv || python -m venv venv
venv\Scripts\python -m pip install -q -r requirements.txt
if errorlevel 1 (echo Install nahi hua. & pause & exit /b 1)
venv\Scripts\python app.py
pause
