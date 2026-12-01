@echo off
chcp 65001 >nul
cd /d "%~dp0"
echo.
echo === Installation du logiciel de gestion du parc dengins ===
echo.
set "PY="
where py >nul 2>nul
if not errorlevel 1 set "PY=py -3"
if not defined PY (
  where python >nul 2>nul
  if not errorlevel 1 set "PY=python"
)
if not defined PY (
  echo Python nest pas installe. Installez Python 3.12 ou plus recent depuis python.org
  echo en cochant la case "Add python.exe to PATH", puis relancez ce fichier.
  pause
  exit /b 1
)
echo 1/4 Creation de lenvironnement Python...
if not exist .venv %PY% -m venv .venv || goto erreur
echo 2/4 Installation des composants (connexion Internet necessaire cette fois-ci)...
.venv\Scripts\python -m pip install --upgrade pip >nul
.venv\Scripts\python -m pip install -r requirements.txt || goto erreur
echo 3/4 Preparation de la base de donnees...
.venv\Scripts\python manage.py migrate || goto erreur
.venv\Scripts\python manage.py initialiser || goto erreur
.venv\Scripts\python manage.py collectstatic --noinput -v0 || goto erreur
echo.
echo 4/4 Creation du compte ADMINISTRATEUR (choisissez un identifiant et un mot de passe solide)
.venv\Scripts\python manage.py createsuperuser || goto erreur
echo.
echo Installation terminee. Lancez maintenant "demarrer.bat".
pause
exit /b 0
:erreur
echo.
echo *** Une erreur est survenue. Notez le message ci-dessus. ***
pause
exit /b 1
