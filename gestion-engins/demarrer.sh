#!/usr/bin/env bash
cd "$(dirname "$0")"
exec .venv/bin/python manage.py serveur --port "${PORT:-8000}"
