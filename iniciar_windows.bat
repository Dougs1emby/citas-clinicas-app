@echo off
cd /d "%~dp0"
py -m pip install -r requirements.txt
py iniciar_local.py
pause
