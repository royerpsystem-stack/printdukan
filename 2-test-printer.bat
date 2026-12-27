@echo off
cd /d "%~dp0agent"
py -m pip install requests
py agent.py test
pause
