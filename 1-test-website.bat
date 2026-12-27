@echo off
cd /d "%~dp0server"
py -m pip install -r requirements.txt
set DEMO=1
set ADMIN_CODE=test123
py app.py
pause
