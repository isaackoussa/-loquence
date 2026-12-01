"""Remplit une base VIDE avec des données fictives pour découvrir le logiciel.

    python manage.py donnees_demo

À ne pas utiliser sur la base de production : la commande refuse de s'exécuter
s'il existe déjà des engins.
"""

import random
from datetime import timedelta
from decimal import Decimal

from django.contrib.auth.models import Group, User
from django.core.management import call_command
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from parc import services
from parc.models import (
    Carburant,
    Categorie,
    Chantier,
    Client,
    Engin,
    Intervention,
    Location,
    PieceUtilisee,
    ReleveHeures,
    aujourdhui,
)

ENGINS = [
    # code, catégorie, marque, modèle, année, compteur, tarif jour
    ("PEL-001", "Pelle hydraulique sur chenilles", "Caterpillar", "320D2", 2018, 7420, 450_000),
    ("PEL-002", "Pelle hydraulique sur chenilles", "Caterpillar", "336D", 2016, 11850, 650_000),
    ("PEL-003", "Pelle hydraulique sur chenilles", "Komatsu", "PC210-10", 2020, 4310, 430_000),
    ("CHG-001", "Chargeuse sur pneus", "Caterpillar", "950H", 2015, 13240, 380_000),
    ("CHG-002", "Chargeuse sur pneus", "Volvo", "L120H", 2019, 6120, 400_000),
    ("BUL-001", "Bulldozer", "Caterpillar", "D6R", 2014, 15480, 600_000),
    ("BUL-002", "Bulldozer", "Komatsu", "D65EX", 2017, 9870, 580_000),
    ("NIV-001", "Niveleuse", "Caterpillar", "140K", 2017, 8650, 500_000),
    ("CMP-001", "Compacteur", "Caterpillar", "CS56B", 2019, 3980, 250_000),
    ("CMP-002", "Compacteur", "Bomag", "BW 213", 2016, 7210, 230_000),
    ("TOM-001", "Tombereau / dumper", "Volvo", "A30G", 2018, 9120, 520_000),
    ("TPL-001", "Chargeuse-pelleteuse (tractopelle)", "JCB", "3CX", 2021, 2240, 180_000),
    ("TPL-002", "Chargeuse-pelleteuse (tractopelle)", "Caterpillar", "432F", 2019, 4560, 190_000),
    ("CTL-001", "Chariot télescopique", "Manitou", "MT 1840", 2020, 3120, 160_000),
    ("GE-001", "Groupe électrogène", "Caterpillar", "C9 250 kVA", 2018, 14200, 90_000),
]

CLIENTS = [
    ("Bâtir Lagunes SARL (démo)", "Abidjan", "M. Kouadio", "07 00 00 00 01"),
    ("Routes et Ouvrages du Sud (démo)", "San-Pédro", "Mme Traoré", "07 00 00 00 02"),
    ("Génie Civil Bandama (démo)", "Yamoussoukro", "M. Yao", "05 00 00 00 03"),
    ("Carrières du Nord (démo)", "Korhogo", "M. Coulibaly", "01 00 00 00 04"),
    ("Aménagement Vallée (démo)", "Bouaké", "Mme Konan", "07 00 00 00 05"),
]

CHANTIERS = [
    ("Voirie Cocody – lot 3", "Abidjan"),
    ("Route côtière PK 12-28", "San-Pédro"),
    ("Lotissement Morofé", "Yamoussoukro"),
    ("Carrière de granite", "Korhogo"),
    ("Plateforme logistique", "Bouaké"),
]


class Command(BaseCommand):
    help = "Crée des données fictives de démonstration (base vide uniquement)."

    def add_arguments(self, parser):
        parser.add_argument("--forcer", action="store_true", help="Ajouter même si des engins existent déjà.")

    @transaction.atomic
    def handle(self, *args, **options):
        if Engin.objects.exists() and not options["forcer"]:
            raise CommandError("La base contient déjà des engins : données de démonstration non ajoutées.")
        call_command("initialiser", verbosity=0)
        rnd = random.Random(42)
        jour = aujourdhui()

        if not User.objects.filter(username="demo").exists():
            u = User.objects.create_user("demo", password="demo-parc-2026", first_name="Utilisateur", last_name="Démo")
            u.groups.add(Group.objects.get(name="Gestionnaire"))

        engins = []
        for code, cat, marque, modele, annee, compteur, tarif in ENGINS:
            depuis = jour - timedelta(days=200)
            e = Engin.objects.create(
                code=code, categorie=Categorie.objects.get(nom=cat), marque=marque, modele=modele, annee=annee,
                numero_serie=f"{marque[:3].upper()}{rnd.randint(100000, 999999)}",
                compteur_heures=Decimal(compteur - 900), tarif_jour=tarif, tarif_heure=round(tarif / 8, -3),
                tarif_semaine=tarif * 6, tarif_mois=tarif * 22, emplacement="Dépôt Yopougon",
                valeur_acquisition=tarif * 400, date_acquisition=depuis.replace(year=annee),
            )
            ReleveHeures.objects.create(engin=e, date=depuis, heures=e.compteur_heures, source=ReleveHeures.Source.INITIAL)
            services.appliquer_modeles(e)
            engins.append(e)

        clients = []
        for (nom, ville, contact, tel), (chantier, ville_ch) in zip(CLIENTS, CHANTIERS):
            c = Client.objects.create(nom=nom, ville=ville, contact=contact, telephone=tel)
            Chantier.objects.create(client=c, nom=chantier, ville=ville_ch, responsable=contact, telephone=tel)
            clients.append(c)

        # Locations : historique sur ~6 mois, quelques-unes en cours et à venir.
        for e in engins:
            d = jour - timedelta(days=rnd.randint(170, 190))
            heures = e.compteur_heures
            while d < jour + timedelta(days=30):
                duree = rnd.choice([5, 7, 10, 14, 21, 30])
                client = rnd.choice(clients)
                fin = d + timedelta(days=duree - 1)
                loc = Location(
                    client=client, chantier=client.chantiers.first(), engin=e, date_debut=d, date_fin_prevue=fin,
                    mode_tarif=rnd.choice([Location.Mode.JOUR, Location.Mode.JOUR, Location.Mode.SEMAINE, Location.Mode.MOIS]),
                    avec_chauffeur=rnd.random() < 0.5, frais_chauffeur_jour=25_000, frais_transport=rnd.choice([0, 150_000, 250_000]),
                )
                if fin < jour:
                    utilisees = Decimal(duree * rnd.randint(5, 9))
                    loc.heures_depart, loc.heures_retour = heures, heures + utilisees
                    loc.date_retour = fin
                    loc.carburant_depart, loc.carburant_retour = 100, rnd.choice([25, 50, 75])
                    loc.statut = Location.Statut.TERMINEE
                    loc.save()
                    loc.montant_paye = loc.montant_ttc if rnd.random() < 0.75 else loc.montant_ttc // 2
                    loc.save()
                    ReleveHeures.objects.create(engin=e, date=d, heures=heures, source=ReleveHeures.Source.DEPART,
                                                commentaire=f"Départ {loc.numero}")
                    heures += utilisees
                    ReleveHeures.objects.create(engin=e, date=fin, heures=heures, source=ReleveHeures.Source.RETOUR,
                                                commentaire=f"Retour {loc.numero}")
                    Carburant.objects.create(engin=e, date=d + timedelta(days=1), litres=Decimal(rnd.randint(150, 400)),
                                             prix_litre=715, location=loc, fournisseur="Station Yopougon")
                elif d <= jour:
                    if e.code in ("BUL-001",):  # une location en retard pour la démo
                        loc.date_fin_prevue = jour - timedelta(days=2)
                    loc.heures_depart = heures
                    loc.carburant_depart = 100
                    loc.etat_depart = "Bon état général. Godet légèrement usé."
                    loc.statut = Location.Statut.EN_COURS
                    loc.save()
                    ReleveHeures.objects.create(engin=e, date=d, heures=heures, source=ReleveHeures.Source.DEPART,
                                                commentaire=f"Départ {loc.numero}")
                else:
                    loc.save()  # réservation à venir
                d = fin + timedelta(days=rnd.randint(1, 12))
            services.recalculer_compteur(e)

        # Interventions terminées + quelques ouvertes.
        mecaniciens = ["Atelier – K. Bamba", "Atelier – S. Ouattara", "Prestataire Tracto-Services (démo)"]
        for e in engins:
            for n in range(rnd.randint(1, 3)):
                fin = jour - timedelta(days=rnd.randint(5, 170))
                i = Intervention.objects.create(
                    engin=e, type=rnd.choice([Intervention.Type.ENTRETIEN, Intervention.Type.ENTRETIEN, Intervention.Type.REPARATION]),
                    titre=rnd.choice(["Service 250 h", "Service 500 h", "Remplacement flexible hydraulique", "Réparation démarreur"]),
                    statut=Intervention.Statut.TERMINEE, date_prevue=fin - timedelta(days=1), date_debut=fin - timedelta(days=1),
                    date_fin=fin, intervenant=rnd.choice(mecaniciens), cout_main_oeuvre=rnd.choice([40_000, 60_000, 90_000]),
                    travaux="Travaux réalisés conformément à la demande. Essais OK.",
                )
                PieceUtilisee.objects.create(intervention=i, reference="1R-0750", designation="Filtre à carburant", quantite=2, prix_unitaire=28_500)
                PieceUtilisee.objects.create(intervention=i, reference="1R-1808", designation="Filtre à huile", quantite=1, prix_unitaire=24_000)
                PieceUtilisee.objects.create(intervention=i, designation="Huile moteur 15W40 (L)", quantite=30, prix_unitaire=3_200)
            services.actualiser_statut(e)

        # Échéances d'entretien variées : la plupart à jour, quelques-unes à prévoir ou en retard.
        for e in engins:
            e.refresh_from_db()
            for plan in e.plans.all():
                if plan.intervalle_heures:
                    plan.derniere_heures = e.compteur_heures - Decimal(rnd.randint(0, int(plan.intervalle_heures * 1.08)))
                if plan.intervalle_jours:
                    plan.derniere_date = jour - timedelta(days=rnd.randint(0, int(plan.intervalle_jours * 1.05)))
                plan.save()

        panne = next((e for e in engins if e.statut == Engin.Statut.DISPONIBLE), None)
        if panne:
            Intervention.objects.create(
                engin=panne, type=Intervention.Type.PANNE, titre="Fuite huile vérin de levage", statut=Intervention.Statut.EN_COURS,
                date_prevue=jour - timedelta(days=1), date_debut=jour - timedelta(days=1), intervenant="Atelier – K. Bamba",
                description="Fuite importante constatée sur le vérin de levage gauche.",
            )
            services.actualiser_statut(panne)
        Intervention.objects.create(
            engin=engins[7], type=Intervention.Type.ENTRETIEN, titre="Service 1000 h", statut=Intervention.Statut.PLANIFIEE,
            date_prevue=jour + timedelta(days=3), immobilise=True,
        )
        self.stdout.write(self.style.SUCCESS(
            f"Données de démonstration créées : {Engin.objects.count()} engins, {Location.objects.count()} locations, "
            f"{Intervention.objects.count()} interventions. Utilisateur : demo / demo-parc-2026"
        ))
