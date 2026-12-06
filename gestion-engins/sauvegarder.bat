@echo off
chcp 65001 >nul
cd /d "%~dp0"
.venv\Scripts\python manage.py sauvegarder
explorer donnees\sauvegardes
pause
