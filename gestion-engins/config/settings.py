"""Configuration du logiciel de gestion de parc d'engins.

Les données (base, fichiers joints, sauvegardes) sont stockées dans le dossier
``donnees/`` à côté du programme, ou dans le dossier indiqué par la variable
d'environnement ``GESTION_ENGINS_DONNEES``.
"""

import os
import secrets
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = Path(os.environ.get("GESTION_ENGINS_DONNEES", BASE_DIR / "donnees"))
DATA_DIR.mkdir(parents=True, exist_ok=True)


def _cle_secrete() -> str:
    """Génère la clé secrète au premier lancement puis la réutilise."""
    fichier = DATA_DIR / "cle_secrete.txt"
    if fichier.exists():
        return fichier.read_text(encoding="utf-8").strip()
    cle = secrets.token_urlsafe(50)
    fichier.write_text(cle, encoding="utf-8")
    return cle


SECRET_KEY = os.environ.get("GESTION_ENGINS_CLE") or _cle_secrete()
DEBUG = os.environ.get("GESTION_ENGINS_DEBUG") == "1"

# Serveur local partagé sur le réseau de l'entreprise : on accepte l'accès
# par l'adresse IP du poste serveur ou par son nom. En ligne, l'hébergeur ne
# transmet que les requêtes adressées à ses propres noms de domaine.
ALLOWED_HOSTS = ["*"]

# --------------------------------------------------------------------------- #
# Version en ligne (hébergement sur Internet) : GESTION_ENGINS_EN_LIGNE=1
# --------------------------------------------------------------------------- #
EN_LIGNE = os.environ.get("GESTION_ENGINS_EN_LIGNE") == "1"
if EN_LIGNE:
    _domaines = [d.strip() for d in os.environ.get("GESTION_ENGINS_DOMAINES", "").split(",") if d.strip()]
    if os.environ.get("RENDER_EXTERNAL_HOSTNAME"):
        _domaines.append(os.environ["RENDER_EXTERNAL_HOSTNAME"])
    CSRF_TRUSTED_ORIGINS = [f"https://{d}" for d in _domaines]
    SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")
    SECURE_SSL_REDIRECT = True
    SECURE_REDIRECT_EXEMPT = [r"^sante/$"]  # vérification de l'hébergeur
    SESSION_COOKIE_SECURE = True
    CSRF_COOKIE_SECURE = True
    SECURE_HSTS_SECONDS = 60 * 60 * 24 * 30
    SECURE_REFERRER_POLICY = "same-origin"

INSTALLED_APPS = [
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "parc",
]

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
]

ROOT_URLCONF = "config.urls"

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [],
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
                "parc.context_processors.entreprise",
            ],
        },
    },
]

WSGI_APPLICATION = "config.wsgi.application"

DATABASES = {
    "default": {
        "ENGINE": "django.db.backends.sqlite3",
        "NAME": DATA_DIR / "base.sqlite3",
        "OPTIONS": {
            # Plusieurs utilisateurs en même temps : mode WAL + écritures sérialisées.
            "init_command": "PRAGMA journal_mode=WAL; PRAGMA synchronous=NORMAL;",
            "transaction_mode": "IMMEDIATE",
            "timeout": 20,
        },
    }
}

AUTH_PASSWORD_VALIDATORS = [
    {"NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator"},
    {"NAME": "django.contrib.auth.password_validation.MinimumLengthValidator", "OPTIONS": {"min_length": 8}},
    {"NAME": "django.contrib.auth.password_validation.CommonPasswordValidator"},
]

LANGUAGE_CODE = "fr"
TIME_ZONE = "Africa/Abidjan"
USE_I18N = True
USE_TZ = True

STATIC_URL = "/static/"
STATIC_ROOT = BASE_DIR / "staticfiles"
MEDIA_URL = "/fichiers/"
MEDIA_ROOT = DATA_DIR / "fichiers"
SAUVEGARDES_DIR = DATA_DIR / "sauvegardes"

DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

LOGIN_URL = "connexion"
LOGIN_REDIRECT_URL = "tableau_de_bord"
LOGOUT_REDIRECT_URL = "connexion"
SESSION_COOKIE_AGE = 60 * 60 * 12  # 12 heures

FILE_UPLOAD_MAX_MEMORY_SIZE = 5 * 1024 * 1024
DATA_UPLOAD_MAX_MEMORY_SIZE = 25 * 1024 * 1024
