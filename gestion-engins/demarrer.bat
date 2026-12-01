@echo off
chcp 65001 >nul
cd /d "%~dp0"
title Gestion du parc - SERVEUR (ne pas fermer)
if not exist .venv\Scripts\python.exe (
  echo Le logiciel nest pas encore installe : lancez dabord installer.bat
  pause
  exit /b 1
)
.venv\Scripts\python manage.py serveur --port 8000
pause
