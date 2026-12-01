#!/usr/bin/env bash
# Installation sur un serveur Linux (Ubuntu, Debian…).
set -euo pipefail
cd "$(dirname "$0")"
python3 -m venv .venv
.venv/bin/pip install --upgrade pip >/dev/null
.venv/bin/pip install -r requirements.txt
.venv/bin/python manage.py migrate
.venv/bin/python manage.py initialiser
.venv/bin/python manage.py collectstatic --noinput -v0
echo "Création du compte administrateur :"
.venv/bin/python manage.py createsuperuser
echo "Installation terminée. Lancez ./demarrer.sh"
