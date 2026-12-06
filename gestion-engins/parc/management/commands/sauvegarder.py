from django.core.management.base import BaseCommand

from parc.sauvegarde import creer_sauvegarde


class Command(BaseCommand):
    help = "Crée une sauvegarde (base de données + fichiers joints) dans donnees/sauvegardes/."

    def add_arguments(self, parser):
        parser.add_argument("--conserver", type=int, default=30, help="Nombre de sauvegardes à garder.")

    def handle(self, *args, **options):
        archive = creer_sauvegarde(options["conserver"])
        self.stdout.write(self.style.SUCCESS(f"Sauvegarde créée : {archive}"))
