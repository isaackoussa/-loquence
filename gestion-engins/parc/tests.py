from datetime import timedelta
from decimal import Decimal
from io import BytesIO

from django.contrib.auth.models import Group, User
from django.core.exceptions import ValidationError
from django.core.management import call_command
from django.test import TestCase
from django.urls import reverse
from openpyxl import load_workbook

from . import services
from .exports import generer_classeur
from .models import (
    Carburant,
    Categorie,
    Client,
    Engin,
    Intervention,
    Location,
    PieceUtilisee,
    PlanEntretien,
    ReleveHeures,
    aujourdhui,
)


class Base(TestCase):
    @classmethod
    def setUpTestData(cls):
        call_command("initialiser", verbosity=0)
        cls.jour = aujourdhui()
        cls.cat = Categorie.objects.get(nom="Bulldozer")
        cls.engin = Engin.objects.create(
            code="TEST-001", categorie=cls.cat, marque="Caterpillar", modele="D6R", compteur_heures=Decimal("1000"),
            tarif_jour=500_000, tarif_semaine=3_000_000, tarif_mois=11_000_000, tarif_heure=60_000,
        )
        ReleveHeures.objects.create(engin=cls.engin, date=cls.jour - timedelta(days=60), heures=Decimal("1000"),
                                    source=ReleveHeures.Source.INITIAL)
        cls.client_ = Client.objects.create(nom="Client test")
        cls.admin = User.objects.create_superuser("admin", password="motdepasse-123")
        cls.lecteur = User.objects.create_user("lecteur", password="motdepasse-123")
        cls.lecteur.groups.add(Group.objects.get(name="Consultation"))
        cls.atelier = User.objects.create_user("atelier", password="motdepasse-123")
        cls.atelier.groups.add(Group.objects.get(name="Atelier (entretien)"))

    def location(self, debut, fin, **kw):
        loc = Location(client=self.client_, engin=self.engin, date_debut=debut, date_fin_prevue=fin, **kw)
        loc.full_clean()
        loc.save()
        return loc


class MontantsTests(Base):
    def test_location_a_la_journee_avec_tva(self):
        loc = self.location(self.jour, self.jour + timedelta(days=4))
        self.assertEqual(loc.prix_unitaire, 500_000)  # repris du tarif de l'engin
        self.assertEqual(loc.nb_jours, 5)
        self.assertEqual(loc.montant_ht, 2_500_000)
        self.assertEqual(loc.montant_tva, 450_000)  # 18 %
        self.assertEqual(loc.montant_ttc, 2_950_000)

    def test_semaine_arrondie_au_dessus_chauffeur_transport_remise(self):
        loc = self.location(
            self.jour, self.jour + timedelta(days=9), mode_tarif=Location.Mode.SEMAINE, avec_chauffeur=True,
            frais_chauffeur_jour=20_000, frais_transport=150_000, remise=100_000, soumis_tva=False,
        )
        self.assertEqual(loc.quantite_facturee, 2)  # 10 jours = 2 semaines
        self.assertEqual(loc.montant_ht, 6_000_000 + 200_000 + 150_000 - 100_000)
        self.assertEqual(loc.montant_tva, 0)

    def test_facturation_horaire_selon_compteur(self):
        loc = self.location(self.jour, self.jour + timedelta(days=2), mode_tarif=Location.Mode.HEURE,
                            heures_depart=Decimal("1000"), heures_retour=Decimal("1024.5"), soumis_tva=False)
        self.assertEqual(loc.montant_ht, 1_470_000)

    def test_reste_a_payer(self):
        loc = self.location(self.jour, self.jour, montant_paye=100_000)
        self.assertEqual(loc.reste_a_payer, 590_000 - 100_000)


class DisponibiliteTests(Base):
    def test_chevauchement_refuse(self):
        self.location(self.jour, self.jour + timedelta(days=10))
        with self.assertRaises(ValidationError):
            self.location(self.jour + timedelta(days=5), self.jour + timedelta(days=12))

    def test_remise_le_jour_du_retour_autorisee(self):
        self.location(self.jour, self.jour + timedelta(days=10))
        self.location(self.jour + timedelta(days=10), self.jour + timedelta(days=15))

    def test_location_annulee_libere_l_engin(self):
        loc = self.location(self.jour, self.jour + timedelta(days=10))
        loc.statut = Location.Statut.ANNULEE
        loc.save()
        self.location(self.jour + timedelta(days=2), self.jour + timedelta(days=4))

    def test_engin_hors_service_non_louable(self):
        self.engin.hors_service = True
        self.engin.save()
        with self.assertRaises(ValidationError):
            self.location(self.jour, self.jour + timedelta(days=1))


class CycleDeVieTests(Base):
    def test_depart_et_retour_mettent_a_jour_statut_et_compteur(self):
        loc = self.location(self.jour - timedelta(days=3), self.jour + timedelta(days=3))
        loc.heures_depart = Decimal("1000")
        services.demarrer_location(loc)
        self.engin.refresh_from_db()
        self.assertEqual(self.engin.statut, Engin.Statut.EN_LOCATION)

        loc.date_retour, loc.heures_retour = self.jour, Decimal("1042")
        services.cloturer_location(loc)
        self.engin.refresh_from_db()
        self.assertEqual(self.engin.statut, Engin.Statut.DISPONIBLE)
        self.assertEqual(self.engin.compteur_heures, Decimal("1042"))

    def test_panne_immobilise_l_engin(self):
        i = Intervention.objects.create(engin=self.engin, type=Intervention.Type.PANNE, titre="Panne",
                                        statut=Intervention.Statut.EN_COURS, date_debut=self.jour)
        services.actualiser_statut(self.engin)
        self.assertEqual(self.engin.statut, Engin.Statut.EN_PANNE)
        i.date_fin = self.jour
        services.terminer_intervention(i)
        self.assertEqual(self.engin.statut, Engin.Statut.DISPONIBLE)

    def test_releve_incoherent_refuse(self):
        self.assertIsNotNone(services.verifier_releve(self.engin, self.jour, Decimal("900")))
        self.assertIsNone(services.verifier_releve(self.engin, self.jour, Decimal("1100")))


class EntretienTests(Base):
    def test_modeles_appliques_et_echeance(self):
        nb = services.appliquer_modeles(self.engin)
        self.assertGreater(nb, 3)
        vidange = self.engin.plans.get(intervalle_heures=250)
        self.assertEqual(vidange.prochaine_heures, Decimal("1250"))
        self.assertEqual(vidange.etat(), PlanEntretien.Etat.OK)

        services.enregistrer_releve(self.engin, self.jour, Decimal("1210"), ReleveHeures.Source.MANUEL)
        vidange.refresh_from_db()
        self.assertEqual(vidange.etat(), PlanEntretien.Etat.BIENTOT)  # 40 h restantes < seuil 50 h
        services.enregistrer_releve(self.engin, self.jour, Decimal("1260"), ReleveHeures.Source.MANUEL)
        vidange = PlanEntretien.objects.select_related("engin").get(pk=vidange.pk)
        self.assertEqual(vidange.etat(), PlanEntretien.Etat.EN_RETARD)

        # L'intervention terminée remet l'échéance à zéro.
        i = Intervention.objects.create(engin=self.engin, titre="Service 250 h", statut=Intervention.Statut.EN_COURS,
                                        date_debut=self.jour)
        i.plans.add(vidange)
        PieceUtilisee.objects.create(intervention=i, designation="Filtre", quantite=2, prix_unitaire=25_000)
        i.compteur_heures, i.date_fin, i.cout_main_oeuvre = Decimal("1265"), self.jour, 40_000
        services.terminer_intervention(i)
        vidange = PlanEntretien.objects.select_related("engin").get(pk=vidange.pk)
        self.assertEqual(vidange.prochaine_heures, Decimal("1515"))
        self.assertEqual(vidange.etat(), PlanEntretien.Etat.OK)
        self.assertEqual(i.cout_total, 90_000)

    def test_echeance_calendaire(self):
        plan = PlanEntretien.objects.create(engin=self.engin, libelle="Contrôle", intervalle_jours=30,
                                            derniere_date=self.jour - timedelta(days=40))
        self.assertEqual(plan.etat(), PlanEntretien.Etat.EN_RETARD)


class ExportTests(Base):
    def test_export_excel_periode(self):
        dans = self.location(self.jour - timedelta(days=10), self.jour - timedelta(days=1))
        self.location(self.jour + timedelta(days=60), self.jour + timedelta(days=70))  # hors période
        Carburant.objects.create(engin=self.engin, date=self.jour - timedelta(days=5), litres=Decimal("200"), prix_litre=715)
        fichier = generer_classeur(self.jour - timedelta(days=30), self.jour, ["synthese", "locations", "carburant", "echeancier"])
        classeur = load_workbook(BytesIO(fichier.getvalue()))
        self.assertEqual(classeur.sheetnames, ["Synthèse par engin", "Locations", "Carburant", "Échéancier entretien"])
        locs = classeur["Locations"]
        numeros = [c.value for c in locs["A"][4:] if c.value and c.value != "TOTAL"]
        self.assertEqual(numeros, [dans.numero])
        self.assertEqual(classeur["Carburant"]["F5"].value, 143_000)

    def test_vue_export_telecharge_un_fichier(self):
        self.client.force_login(self.lecteur)
        r = self.client.get(reverse("exports"), {
            "date_debut": (self.jour - timedelta(days=30)).isoformat(), "date_fin": self.jour.isoformat(),
            "feuilles": ["engins", "interventions"],
        })
        self.assertEqual(r.status_code, 200)
        self.assertIn("spreadsheetml", r["Content-Type"])


class VuesTests(Base):
    def test_connexion_obligatoire(self):
        r = self.client.get(reverse("tableau_de_bord"))
        self.assertEqual(r.status_code, 302)
        self.assertIn(reverse("connexion"), r["Location"])

    def test_toutes_les_pages_s_affichent(self):
        call_command("donnees_demo", "--forcer", verbosity=0)
        self.client.force_login(self.admin)
        loc = Location.objects.filter(statut=Location.Statut.EN_COURS).first()
        res = Location.objects.filter(statut=Location.Statut.RESERVEE).first()
        inter = Intervention.objects.exclude(statut=Intervention.Statut.TERMINEE).first()
        plan = PlanEntretien.objects.first()
        urls = [
            reverse("tableau_de_bord"), reverse("planning"), reverse("planning") + "?mois=2026-02",
            reverse("engin_liste"), reverse("engin_creer"), reverse("echeancier"), reverse("echeancier") + "?etat=tout",
            reverse("intervention_liste"), reverse("intervention_creer"), reverse("intervention_creer") + f"?plan={plan.pk}",
            reverse("location_liste") + "?impayes=1", reverse("location_creer"), reverse("client_liste"),
            reverse("carburant_liste"), reverse("carburant_creer"), reverse("exports"), reverse("parametres"),
            reverse("recherche") + "?q=Cat", reverse("location_detail", args=[loc.pk]), reverse("historique"),
            reverse("historique") + "?genre=panne", reverse("tableau_de_bord") + "?mois=2026-02",
            reverse("location_retour", args=[loc.pk]), reverse("location_imprimer", args=[loc.pk]),
            reverse("location_depart", args=[res.pk]), reverse("location_modifier", args=[loc.pk]),
            reverse("intervention_detail", args=[inter.pk]), reverse("intervention_terminer", args=[inter.pk]),
            reverse("intervention_modifier", args=[inter.pk]), reverse("intervention_imprimer", args=[inter.pk]),
            reverse("client_detail", args=[loc.client_id]), reverse("mot_de_passe"),
            reverse("document_ajouter", args=["engin", loc.engin_id]),
        ]
        for onglet in ["resume", "entretien", "interventions", "locations", "heures", "carburant", "documents"]:
            urls.append(reverse("engin_detail", args=[loc.engin_id]) + f"?onglet={onglet}")
        for url in urls:
            with self.subTest(url=url):
                self.assertEqual(self.client.get(url).status_code, 200)

    def test_parcours_complet_location(self):
        self.client.force_login(self.admin)
        r = self.client.post(reverse("location_creer"), {
            "client": self.client_.pk, "engin": self.engin.pk, "date_debut": self.jour.isoformat(),
            "date_fin_prevue": (self.jour + timedelta(days=6)).isoformat(), "mode_tarif": "jour", "prix_unitaire": 0,
            "frais_chauffeur_jour": 0, "frais_transport": 0, "remise": 0, "caution": 0, "montant_paye": 0,
            "soumis_tva": "on", "taux_tva": "18",
        })
        loc = Location.objects.get()
        self.assertRedirects(r, loc.get_absolute_url())
        r = self.client.post(reverse("location_depart", args=[loc.pk]), {
            "date_debut": self.jour.isoformat(), "heures_depart": "1000", "carburant_depart": "100", "etat_depart": "RAS",
        })
        self.assertRedirects(r, loc.get_absolute_url())
        self.engin.refresh_from_db()
        self.assertEqual(self.engin.statut, Engin.Statut.EN_LOCATION)
        r = self.client.post(reverse("location_retour", args=[loc.pk]), {
            "date_retour": (self.jour + timedelta(days=6)).isoformat(), "heures_retour": "1050", "montant_paye": "0",
        })
        self.assertRedirects(r, loc.get_absolute_url())
        loc.refresh_from_db()
        self.assertEqual(loc.statut, Location.Statut.TERMINEE)
        self.assertEqual(loc.montant_ttc, 7 * 500_000 * 118 // 100)

    def test_formulaire_refuse_location_qui_chevauche(self):
        self.location(self.jour, self.jour + timedelta(days=5))
        self.client.force_login(self.admin)
        r = self.client.post(reverse("location_creer"), {
            "client": self.client_.pk, "engin": self.engin.pk, "date_debut": (self.jour + timedelta(days=2)).isoformat(),
            "date_fin_prevue": (self.jour + timedelta(days=8)).isoformat(), "mode_tarif": "jour", "prix_unitaire": 0,
            "frais_chauffeur_jour": 0, "frais_transport": 0, "remise": 0, "caution": 0, "montant_paye": 0, "taux_tva": "18",
        })
        self.assertEqual(r.status_code, 200)
        self.assertContains(r, "déjà réservé ou loué")
        self.assertEqual(Location.objects.count(), 1)

    def test_droits_par_role(self):
        self.client.force_login(self.lecteur)
        self.assertEqual(self.client.get(reverse("engin_liste")).status_code, 200)
        self.assertEqual(self.client.get(reverse("location_creer")).status_code, 403)
        self.assertEqual(self.client.get(reverse("parametres")).status_code, 403)
        self.client.force_login(self.atelier)
        self.assertEqual(self.client.get(reverse("intervention_creer")).status_code, 200)
        self.assertEqual(self.client.get(reverse("location_creer")).status_code, 403)

    def test_intervention_avec_pieces(self):
        self.client.force_login(self.atelier)
        r = self.client.post(reverse("intervention_creer"), {
            "engin": self.engin.pk, "type": "reparation", "titre": "Flexible", "statut": "en_cours",
            "date_prevue": self.jour.isoformat(), "immobilise": "on", "cout_main_oeuvre": "30000",
            "cout_prestataire": "0", "autres_frais": "0",
            "pieces-TOTAL_FORMS": "1", "pieces-INITIAL_FORMS": "0", "pieces-MIN_NUM_FORMS": "0", "pieces-MAX_NUM_FORMS": "1000",
            "pieces-0-designation": "Flexible HP", "pieces-0-quantite": "1", "pieces-0-prix_unitaire": "85000",
        })
        i = Intervention.objects.get()
        self.assertRedirects(r, i.get_absolute_url())
        self.assertEqual(i.cout_total, 115_000)
        self.engin.refresh_from_db()
        self.assertEqual(self.engin.statut, Engin.Statut.EN_ENTRETIEN)


class TerrainTests(Base):
    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()
        cls.chauffeur = User.objects.create_user("chauffeur", password="motdepasse-123")
        cls.chauffeur.groups.add(Group.objects.get(name="Terrain (chauffeurs)"))

    def setUp(self):
        import tempfile
        from django.test import override_settings

        self._media = override_settings(MEDIA_ROOT=tempfile.mkdtemp())
        self._media.enable()
        self.addCleanup(self._media.disable)

    def test_role_terrain_sans_acces_aux_chiffres(self):
        self.client.force_login(self.chauffeur)
        self.assertRedirects(self.client.get(reverse("tableau_de_bord")), reverse("terrain"))
        for nom in ("location_liste", "client_liste", "exports", "location_creer"):
            self.assertEqual(self.client.get(reverse(nom)).status_code, 403, nom)
        r = self.client.get(reverse("engin_detail", args=[self.engin.pk]))
        self.assertNotContains(r, "Tarifs de location")
        self.assertEqual(self.client.get(reverse("terrain") + f"?engin={self.engin.pk}").status_code, 200)
        self.assertEqual(self.client.get(reverse("terrain") + "?q=TEST").status_code, 200)

    def test_signaler_une_panne_avec_photo(self):
        from django.core.files.uploadedfile import SimpleUploadedFile

        self.client.force_login(self.chauffeur)
        photo = SimpleUploadedFile("panne.jpg", b"\xff\xd8\xff\xe0fausse-image", content_type="image/jpeg")
        r = self.client.post(reverse("terrain_panne"), {
            "engin": self.engin.pk, "titre": "Fuite vérin", "immobilise": "on", "compteur_heures": "1012", "photo": photo,
        })
        self.assertRedirects(r, reverse("terrain") + f"?engin={self.engin.pk}")
        i = Intervention.objects.get()
        self.assertEqual((i.type, i.statut), (Intervention.Type.PANNE, Intervention.Statut.EN_COURS))
        self.assertEqual(i.documents.count(), 1)
        self.engin.refresh_from_db()
        self.assertEqual(self.engin.statut, Engin.Statut.EN_PANNE)
        self.assertEqual(self.engin.compteur_heures, Decimal("1012"))

    def test_photo_rattachee_a_la_location_en_cours(self):
        from django.core.files.uploadedfile import SimpleUploadedFile

        loc = self.location(self.jour, self.jour + timedelta(days=3), heures_depart=Decimal("1000"))
        services.demarrer_location(loc)
        self.client.force_login(self.chauffeur)
        photo = SimpleUploadedFile("godet.jpg", b"\xff\xd8\xff\xe0x", content_type="image/jpeg")
        self.client.post(reverse("terrain_photo"), {"engin": self.engin.pk, "type": "etat_des_lieux", "photo": photo})
        self.assertEqual(loc.documents.count(), 1)

    def test_page_qr_code(self):
        self.client.force_login(self.chauffeur)
        r = self.client.get(reverse("connecter_telephone"), HTTP_HOST="192.168.1.20:8000")
        self.assertContains(r, "http://192.168.1.20:8000/terrain/")
        self.assertContains(r, "<svg")


class CreerAdminTests(TestCase):
    def test_saisie_guidee_en_francais(self):
        from io import StringIO
        from unittest import mock

        from parc.management.commands import creer_admin

        reponses = iter(["isaac", " KOUSSA;COM", " Isaac@Gmail.com "])
        mots_de_passe = iter(["", "Chantier-2026!", "autre", "123", "123", "Chantier-2026!", "Chantier-2026!"])
        sortie = StringIO()
        with mock.patch("builtins.input", lambda _: next(reponses)), \
                mock.patch.object(creer_admin, "saisir_masque", lambda _: next(mots_de_passe)), \
                mock.patch("sys.stdin") as stdin:
            stdin.isatty.return_value = True
            call_command("creer_admin", stdout=sortie)
        texte = sortie.getvalue()
        self.assertIn("Adresse invalide", texte)
        self.assertIn("Rien n'a été tapé", texte)
        self.assertIn("sont différents", texte)
        self.assertIn("trop court", texte)  # message de Django, en français
        admin = User.objects.get(username="isaac")
        self.assertTrue(admin.is_superuser)
        self.assertEqual(admin.email, "isaac@gmail.com")
        self.assertTrue(admin.check_password("Chantier-2026!"))


class EnLigneTests(Base):
    def setUp(self):
        from django.core.cache import cache

        cache.clear()

    def test_verification_de_sante(self):
        r = self.client.get(reverse("sante"))
        self.assertEqual((r.status_code, r.content), (200, b"ok"))

    def test_blocage_apres_cinq_mots_de_passe_faux(self):
        for _ in range(5):
            r = self.client.post(reverse("connexion"), {"username": "admin", "password": "faux"})
            self.assertContains(r, "Identifiant ou mot de passe incorrect")
        r = self.client.post(reverse("connexion"), {"username": "admin", "password": "motdepasse-123"})
        self.assertContains(r, "Trop de tentatives")
        self.assertNotIn("_auth_user_id", self.client.session)

    def test_connexion_normale(self):
        r = self.client.post(reverse("connexion"), {"username": "admin", "password": "motdepasse-123"})
        self.assertRedirects(r, reverse("tableau_de_bord"))

    def test_admin_cree_depuis_les_variables(self):
        import os
        from unittest import mock

        User.objects.filter(is_superuser=True).delete()
        env = {"GESTION_ENGINS_ADMIN_IDENTIFIANT": "patron", "GESTION_ENGINS_ADMIN_MOT_DE_PASSE": "Chantier-2026!"}
        with mock.patch.dict(os.environ, env), mock.patch("waitress.serve"), \
                mock.patch("parc.management.commands.serveur.creer_sauvegarde"):
            call_command("serveur", "--sans-sauvegarde", stdout=__import__("io").StringIO())
        self.assertTrue(User.objects.get(username="patron").check_password("Chantier-2026!"))
