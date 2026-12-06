"""Création d'un compte administrateur, en français, avec étoiles pendant la saisie du mot de passe.

    python manage.py creer_admin
"""

import getpass
import os
import sys

from django.contrib.auth import get_user_model
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError
from django.core.management.base import BaseCommand, CommandError
from django.core.validators import validate_email
from django.utils import translation


def saisir_masque(invite: str) -> str:
    """Saisie du mot de passe : affiche une étoile par caractère tapé (Windows)."""
    if os.name != "nt":
        return getpass.getpass(invite)
    import msvcrt

    sys.stdout.write(invite)
    sys.stdout.flush()
    caracteres = []
    while True:
        c = msvcrt.getwch()
        if c in ("\r", "\n"):
            sys.stdout.write("\n")
            return "".join(caracteres)
        if c == "\x03":  # Ctrl+C
            raise KeyboardInterrupt
        if c == "\x08":  # retour arrière
            if caracteres:
                caracteres.pop()
                sys.stdout.write("\b \b")
                sys.stdout.flush()
            continue
        if c in ("\x00", "\xe0"):  # flèches et touches spéciales : ignorées
            msvcrt.getwch()
            continue
        if c < " ":
            continue
        caracteres.append(c)
        sys.stdout.write("*")
        sys.stdout.flush()


class Command(BaseCommand):
    help = "Crée un compte administrateur (questions en français)."

    def handle(self, *args, **options):
        if not sys.stdin or not sys.stdin.isatty():
            raise CommandError("Cette commande doit être lancée dans une fenêtre de commande.")
        with translation.override("fr"):
            try:
                self.creer()
            except (KeyboardInterrupt, EOFError):
                self.stdout.write("\nCréation annulée.")

    def creer(self):
        Utilisateur = get_user_model()
        self.stdout.write(self.style.WARNING("\n=== Création du compte ADMINISTRATEUR ==="))

        while True:
            identifiant = input("Identifiant (ex. : isaac) : ").strip()
            if not identifiant:
                self.stdout.write(self.style.ERROR("  L'identifiant ne peut pas être vide."))
            elif " " in identifiant:
                self.stdout.write(self.style.ERROR("  Pas d'espace dans l'identifiant."))
            elif Utilisateur.objects.filter(username__iexact=identifiant).exists():
                self.stdout.write(self.style.ERROR("  Cet identifiant existe déjà, choisissez-en un autre."))
            else:
                break

        while True:
            email = input("Adresse e-mail (facultatif, appuyez sur Entrée pour passer) : ").strip().lower()
            if not email:
                break
            try:
                validate_email(email)
                break
            except ValidationError:
                self.stdout.write(self.style.ERROR("  Adresse invalide (exemple : nom@gmail.com). Entrée pour passer."))

        self.stdout.write(
            "\nMot de passe : au moins 8 caractères, pas uniquement des chiffres, pas trop simple.\n"
            "Une étoile * s'affiche pour chaque caractère tapé. Appuyez sur Entrée pour valider.\n"
        )
        while True:
            mdp = saisir_masque("Mot de passe : ")
            if not mdp:
                self.stdout.write(self.style.ERROR("  Rien n'a été tapé. Recommencez."))
                continue
            confirmation = saisir_masque("Retapez le même mot de passe : ")
            if mdp != confirmation:
                self.stdout.write(self.style.ERROR("  Les deux mots de passe sont différents. Recommencez."))
                continue
            try:
                validate_password(mdp, Utilisateur(username=identifiant, email=email))
            except ValidationError as erreurs:
                for message in erreurs.messages:
                    self.stdout.write(self.style.ERROR(f"  {message}"))
                continue
            break

        Utilisateur.objects.create_superuser(identifiant, email, mdp)
        self.stdout.write(self.style.SUCCESS(
            f"\nCompte administrateur « {identifiant} » créé. Notez bien votre mot de passe.\n"
        ))
