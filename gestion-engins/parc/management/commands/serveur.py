"""Démarre le serveur pour tout le réseau local de l'entreprise.

    python manage.py serveur            (port 8000 par défaut)
    python manage.py serveur --port 80
"""

import socket
import sys

from django.core.management import call_command
from django.core.management.base import BaseCommand

from parc.sauvegarde import creer_sauvegarde


def adresses_locales():
    adresses = set()
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.connect(("10.255.255.255", 1))  # aucune donnée envoyée : sert à trouver l'interface réseau
            adresses.add(s.getsockname()[0])
    except OSError:
        pass
    try:
        for info in socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET):
            adresses.add(info[4][0])
    except OSError:
        pass
    return sorted(a for a in adresses if not a.startswith("127."))


class Command(BaseCommand):
    help = "Lance le logiciel sur le réseau local (accessible depuis les autres postes)."

    def add_arguments(self, parser):
        parser.add_argument("--port", type=int, default=8000)
        parser.add_argument("--sans-sauvegarde", action="store_true", help="Ne pas faire de sauvegarde au démarrage.")
        parser.add_argument("--threads", type=int, default=8)

    def handle(self, *args, **options):
        from waitress import serve

        from config.wsgi import application

        call_command("migrate", interactive=False, verbosity=0)
        call_command("initialiser", verbosity=0)
        call_command("collectstatic", interactive=False, verbosity=0)

        from django.contrib.auth import get_user_model

        if not get_user_model().objects.filter(is_superuser=True).exists():
            if sys.stdin and sys.stdin.isatty():
                self.stdout.write(self.style.WARNING(
                    "\nPremier lancement : créez le compte ADMINISTRATEUR "
                    "(identifiant et mot de passe d'au moins 8 caractères).\n"
                ))
                call_command("createsuperuser")
            else:
                self.stdout.write(self.style.WARNING(
                    "Aucun administrateur : lancez « python manage.py createsuperuser »."
                ))

        if not options["sans_sauvegarde"]:
            archive = creer_sauvegarde()
            self.stdout.write(f"Sauvegarde automatique : {archive}")

        port = options["port"]
        suffixe = "" if port == 80 else f":{port}"
        self.stdout.write("")
        self.stdout.write(self.style.SUCCESS("Le logiciel de gestion du parc est démarré."))
        self.stdout.write(f"  Sur ce poste :            http://localhost{suffixe}")
        for ip in adresses_locales():
            self.stdout.write(f"  Depuis les autres postes : http://{ip}{suffixe}")
        self.stdout.write("Laissez cette fenêtre ouverte. Fermez-la (ou Ctrl+C) pour arrêter le serveur.\n")
        serve(application, host="0.0.0.0", port=port, threads=options["threads"], max_request_body_size=30 * 1024 * 1024)
