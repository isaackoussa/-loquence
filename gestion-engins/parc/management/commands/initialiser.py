"""Prépare une installation neuve : rôles, catégories et plans d'entretien types.

La commande peut être relancée sans risque : elle ne crée que ce qui manque.
"""

from django.contrib.auth.models import Group, Permission
from django.core.management.base import BaseCommand

from parc.models import Categorie, ModeleEntretien, Parametres

CATEGORIES = [
    "Pelle hydraulique sur chenilles",
    "Pelle hydraulique sur pneus",
    "Mini-pelle",
    "Chargeuse sur pneus",
    "Chargeuse-pelleteuse (tractopelle)",
    "Bulldozer",
    "Niveleuse",
    "Compacteur",
    "Tombereau / dumper",
    "Chariot télescopique",
    "Nacelle",
    "Grue",
    "Camion",
    "Groupe électrogène",
]

# Intervalles indicatifs : à adapter selon le manuel d'entretien de chaque constructeur.
MODELES = [
    ("Inspection générale (graissage, niveaux, fuites, usure)", None, 30),
    ("Vidange huile moteur + filtre à huile", 250, None),
    ("Filtres à carburant + séparateur d'eau", 500, None),
    ("Filtre à air (élément primaire)", 500, None),
    ("Huile et filtres hydrauliques", 2000, None),
    ("Huile de transmission / ponts / réducteurs", 1000, None),
    ("Liquide de refroidissement", 3000, 730),
    ("Contrôle général et sécurité (freins, éclairage, extincteur)", None, 180),
]

LECTURE = ["view"]
TOUT = ["view", "add", "change", "delete"]
SAISIE = ["view", "add", "change"]

ROLES = {
    "Gestionnaire": {"*": TOUT},
    "Commercial (locations)": {
        "*": LECTURE,
        "client": SAISIE, "chantier": SAISIE, "location": SAISIE, "document": SAISIE, "carburant": SAISIE,
    },
    "Atelier (entretien)": {
        "*": LECTURE,
        "intervention": SAISIE, "pieceutilisee": TOUT, "planentretien": SAISIE, "releveheures": SAISIE,
        "carburant": SAISIE, "document": SAISIE,
    },
    "Consultation": {"*": LECTURE},
    # Chauffeurs / opérateurs sur téléphone : pas d'accès aux clients, locations ni montants.
    "Terrain (chauffeurs)": {
        "*": [],
        "engin": LECTURE, "categorie": LECTURE, "planentretien": LECTURE,
        "releveheures": ["view", "add"], "carburant": ["view", "add"], "intervention": ["view", "add"],
        "document": ["view", "add"],
    },
}


class Command(BaseCommand):
    help = "Crée les rôles utilisateurs, les catégories d'engins et les plans d'entretien types."

    def handle(self, *args, **options):
        Parametres.charger()

        for nom in CATEGORIES:
            Categorie.objects.get_or_create(nom=nom)
        if not ModeleEntretien.objects.exists():
            for libelle, heures, jours in MODELES:
                ModeleEntretien.objects.create(libelle=libelle, intervalle_heures=heures, intervalle_jours=jours)

        perms = Permission.objects.filter(content_type__app_label="parc").select_related("content_type")
        for role, regles in ROLES.items():
            groupe, _ = Group.objects.get_or_create(name=role)
            choisies = []
            for perm in perms:
                action, _, modele = perm.codename.partition("_")
                actions = regles.get(modele, regles["*"])
                if modele == "parametres" and role != "Gestionnaire":
                    actions = LECTURE if regles["*"] else []
                if action in actions:
                    choisies.append(perm)
            groupe.permissions.set(choisies)

        if options["verbosity"]:
            self.stdout.write(self.style.SUCCESS("Initialisation terminée."))
