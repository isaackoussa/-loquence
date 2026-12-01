"""Modèle de données : parc d'engins, locations, entretiens, carburant, documents."""

import math
from datetime import date, timedelta
from decimal import Decimal, ROUND_HALF_UP

from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models
from django.urls import reverse
from django.utils import timezone

Montant = models.PositiveBigIntegerField  # montants en FCFA (pas de centimes)


def arrondi(valeur) -> int:
    return int(Decimal(valeur).quantize(Decimal("1"), rounding=ROUND_HALF_UP))


def aujourdhui() -> date:
    return timezone.localdate()


def prochain_numero(modele, prefixe: str, annee: int | None = None) -> str:
    annee = annee or aujourdhui().year
    debut = f"{prefixe}-{annee}-"
    dernier = (
        modele.objects.filter(numero__startswith=debut).order_by("-numero").values_list("numero", flat=True).first()
    )
    rang = int(dernier.rsplit("-", 1)[1]) + 1 if dernier else 1
    return f"{debut}{rang:04d}"


# --------------------------------------------------------------------------- #
# Paramètres
# --------------------------------------------------------------------------- #
class Parametres(models.Model):
    nom_entreprise = models.CharField("Nom de l'entreprise", max_length=200, default="Mon entreprise")
    adresse = models.TextField("Adresse", blank=True)
    telephone = models.CharField("Téléphone", max_length=60, blank=True)
    email = models.EmailField("E-mail", blank=True)
    ncc = models.CharField("N° compte contribuable (NCC)", max_length=60, blank=True)
    rccm = models.CharField("RCCM", max_length=60, blank=True)
    taux_tva = models.DecimalField("Taux de TVA (%)", max_digits=5, decimal_places=2, default=Decimal("18"))
    alerte_heures = models.PositiveIntegerField(
        "Alerte entretien : heures avant échéance", default=50
    )
    alerte_jours = models.PositiveIntegerField("Alerte : jours avant échéance", default=15)
    conditions_location = models.TextField(
        "Conditions générales de location (imprimées sur le bon)",
        blank=True,
        default=(
            "Le locataire est responsable de l'engin pendant toute la durée de la location. "
            "Tout dommage, perte ou vol constaté au retour sera facturé. "
            "Le carburant est à la charge du locataire sauf accord contraire. "
            "Les entretiens journaliers (graissage, niveaux) sont à la charge du conducteur."
        ),
    )

    class Meta:
        verbose_name = "paramètres"
        verbose_name_plural = "paramètres"

    def __str__(self):
        return self.nom_entreprise

    @classmethod
    def charger(cls) -> "Parametres":
        obj, _ = cls.objects.get_or_create(pk=1)
        return obj


# --------------------------------------------------------------------------- #
# Parc
# --------------------------------------------------------------------------- #
class Categorie(models.Model):
    nom = models.CharField("Nom", max_length=80, unique=True)
    description = models.TextField("Description", blank=True)

    class Meta:
        ordering = ["nom"]
        verbose_name = "catégorie"

    def __str__(self):
        return self.nom


class Engin(models.Model):
    class Statut(models.TextChoices):
        DISPONIBLE = "disponible", "Disponible"
        EN_LOCATION = "en_location", "En location"
        EN_ENTRETIEN = "en_entretien", "En entretien"
        EN_PANNE = "en_panne", "En panne"
        HORS_SERVICE = "hors_service", "Hors service"

    code = models.CharField("Code interne", max_length=30, unique=True, help_text="Exemple : PEL-001")
    categorie = models.ForeignKey(Categorie, on_delete=models.PROTECT, related_name="engins", verbose_name="Catégorie")
    marque = models.CharField("Marque", max_length=60, help_text="Caterpillar, Komatsu, Volvo, JCB…")
    modele = models.CharField("Modèle", max_length=80, help_text="Exemple : 320D, D6R, 950H")
    numero_serie = models.CharField("N° de série", max_length=80, blank=True)
    annee = models.PositiveSmallIntegerField("Année", null=True, blank=True)
    immatriculation = models.CharField("Immatriculation", max_length=40, blank=True)
    poids_tonnes = models.DecimalField("Poids (t)", max_digits=6, decimal_places=1, null=True, blank=True)
    date_acquisition = models.DateField("Date d'acquisition", null=True, blank=True)
    valeur_acquisition = Montant("Valeur d'acquisition (FCFA)", null=True, blank=True)
    tarif_heure = Montant("Tarif / heure (FCFA)", default=0)
    tarif_jour = Montant("Tarif / jour (FCFA)", default=0)
    tarif_semaine = Montant("Tarif / semaine (FCFA)", default=0)
    tarif_mois = Montant("Tarif / mois (FCFA)", default=0)
    compteur_heures = models.DecimalField(
        "Compteur horaire (h)", max_digits=10, decimal_places=1, default=Decimal("0")
    )
    emplacement = models.CharField("Emplacement / dépôt", max_length=120, blank=True)
    hors_service = models.BooleanField(
        "Hors service", default=False, help_text="Engin réformé, vendu ou durablement indisponible."
    )
    statut = models.CharField(max_length=20, choices=Statut.choices, default=Statut.DISPONIBLE, editable=False)
    photo = models.FileField("Photo", upload_to="engins/", blank=True)
    notes = models.TextField("Notes", blank=True)
    cree_le = models.DateTimeField(auto_now_add=True)
    modifie_le = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["code"]

    def __str__(self):
        return f"{self.code} – {self.marque} {self.modele}"

    def get_absolute_url(self):
        return reverse("engin_detail", args=[self.pk])

    def tarif_pour(self, mode: str) -> int:
        return {
            Location.Mode.HEURE: self.tarif_heure,
            Location.Mode.JOUR: self.tarif_jour,
            Location.Mode.SEMAINE: self.tarif_semaine,
            Location.Mode.MOIS: self.tarif_mois,
        }.get(mode, 0)

    def location_en_cours(self):
        return self.locations.filter(statut=Location.Statut.EN_COURS).select_related("client").first()


class ReleveHeures(models.Model):
    class Source(models.TextChoices):
        INITIAL = "initial", "Saisie initiale"
        MANUEL = "manuel", "Relevé manuel"
        DEPART = "depart", "Départ en location"
        RETOUR = "retour", "Retour de location"
        INTERVENTION = "intervention", "Intervention"
        CARBURANT = "carburant", "Plein de carburant"

    engin = models.ForeignKey(Engin, on_delete=models.CASCADE, related_name="releves")
    date = models.DateField("Date", default=aujourdhui)
    heures = models.DecimalField("Compteur (h)", max_digits=10, decimal_places=1)
    source = models.CharField("Origine", max_length=20, choices=Source.choices, default=Source.MANUEL)
    commentaire = models.CharField("Commentaire", max_length=200, blank=True)
    cree_par = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL)
    cree_le = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-date", "-heures", "-pk"]
        verbose_name = "relevé d'heures"
        verbose_name_plural = "relevés d'heures"

    def __str__(self):
        return f"{self.engin.code} : {self.heures} h le {self.date:%d/%m/%Y}"


# --------------------------------------------------------------------------- #
# Clients
# --------------------------------------------------------------------------- #
class Client(models.Model):
    class Type(models.TextChoices):
        ENTREPRISE = "entreprise", "Entreprise"
        PARTICULIER = "particulier", "Particulier"
        ADMINISTRATION = "administration", "Administration / État"

    nom = models.CharField("Nom / raison sociale", max_length=200)
    type = models.CharField("Type", max_length=20, choices=Type.choices, default=Type.ENTREPRISE)
    ncc = models.CharField("NCC", max_length=60, blank=True)
    rccm = models.CharField("RCCM", max_length=60, blank=True)
    contact = models.CharField("Personne à contacter", max_length=120, blank=True)
    telephone = models.CharField("Téléphone", max_length=60, blank=True)
    telephone2 = models.CharField("Autre téléphone", max_length=60, blank=True)
    email = models.EmailField("E-mail", blank=True)
    adresse = models.TextField("Adresse", blank=True)
    ville = models.CharField("Ville", max_length=80, blank=True)
    notes = models.TextField("Notes", blank=True)
    cree_le = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["nom"]

    def __str__(self):
        return self.nom

    def get_absolute_url(self):
        return reverse("client_detail", args=[self.pk])


class Chantier(models.Model):
    client = models.ForeignKey(Client, on_delete=models.CASCADE, related_name="chantiers")
    nom = models.CharField("Nom du chantier", max_length=200)
    ville = models.CharField("Ville / localité", max_length=80, blank=True)
    adresse = models.CharField("Adresse / localisation", max_length=250, blank=True)
    responsable = models.CharField("Responsable sur site", max_length=120, blank=True)
    telephone = models.CharField("Téléphone", max_length=60, blank=True)
    actif = models.BooleanField("Chantier actif", default=True)

    class Meta:
        ordering = ["nom"]

    def __str__(self):
        return f"{self.nom} ({self.ville})" if self.ville else self.nom


# --------------------------------------------------------------------------- #
# Locations
# --------------------------------------------------------------------------- #
class Location(models.Model):
    class Statut(models.TextChoices):
        RESERVEE = "reservee", "Réservée"
        EN_COURS = "en_cours", "En cours"
        TERMINEE = "terminee", "Terminée"
        ANNULEE = "annulee", "Annulée"

    class Mode(models.TextChoices):
        HEURE = "heure", "À l'heure (compteur)"
        JOUR = "jour", "À la journée"
        SEMAINE = "semaine", "À la semaine"
        MOIS = "mois", "Au mois"
        FORFAIT = "forfait", "Forfait"

    ACTIVES = (Statut.RESERVEE, Statut.EN_COURS)

    numero = models.CharField("N°", max_length=20, unique=True, editable=False)
    client = models.ForeignKey(Client, on_delete=models.PROTECT, related_name="locations")
    chantier = models.ForeignKey(
        Chantier, on_delete=models.SET_NULL, null=True, blank=True, related_name="locations"
    )
    engin = models.ForeignKey(Engin, on_delete=models.PROTECT, related_name="locations")
    statut = models.CharField("Statut", max_length=20, choices=Statut.choices, default=Statut.RESERVEE)
    date_debut = models.DateField("Date de début")
    date_fin_prevue = models.DateField("Date de fin prévue")
    date_retour = models.DateField("Date de retour effective", null=True, blank=True)
    mode_tarif = models.CharField("Mode de facturation", max_length=10, choices=Mode.choices, default=Mode.JOUR)
    prix_unitaire = Montant(
        "Prix unitaire (FCFA)", default=0, help_text="Laissez 0 pour reprendre le tarif de l'engin."
    )
    avec_chauffeur = models.BooleanField("Avec chauffeur / opérateur", default=False)
    chauffeur = models.CharField("Nom du chauffeur", max_length=120, blank=True)
    frais_chauffeur_jour = Montant("Frais de chauffeur / jour (FCFA)", default=0)
    frais_transport = Montant("Transport porte-engin (FCFA)", default=0)
    remise = Montant("Remise (FCFA)", default=0)
    soumis_tva = models.BooleanField("Soumis à la TVA", default=True)
    taux_tva = models.DecimalField("Taux de TVA (%)", max_digits=5, decimal_places=2, default=Decimal("18"))
    caution = Montant("Caution (FCFA)", default=0)
    montant_paye = Montant("Montant déjà payé (FCFA)", default=0)
    heures_depart = models.DecimalField("Compteur au départ (h)", max_digits=10, decimal_places=1, null=True, blank=True)
    heures_retour = models.DecimalField("Compteur au retour (h)", max_digits=10, decimal_places=1, null=True, blank=True)
    carburant_depart = models.PositiveSmallIntegerField("Carburant au départ (%)", null=True, blank=True)
    carburant_retour = models.PositiveSmallIntegerField("Carburant au retour (%)", null=True, blank=True)
    etat_depart = models.TextField("État de l'engin au départ", blank=True)
    etat_retour = models.TextField("État de l'engin au retour", blank=True)
    notes = models.TextField("Notes", blank=True)
    cree_par = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL)
    cree_le = models.DateTimeField(auto_now_add=True)
    modifie_le = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-date_debut", "-numero"]

    def __str__(self):
        return f"{self.numero} – {self.engin.code} – {self.client}"

    def get_absolute_url(self):
        return reverse("location_detail", args=[self.pk])

    # ---- Période --------------------------------------------------------- #
    @property
    def date_fin(self) -> date:
        return self.date_retour or self.date_fin_prevue

    @property
    def nb_jours(self) -> int:
        if not (self.date_debut and self.date_fin):
            return 0
        return max((self.date_fin - self.date_debut).days + 1, 1)

    @property
    def heures_utilisees(self) -> Decimal | None:
        if self.heures_depart is not None and self.heures_retour is not None:
            return self.heures_retour - self.heures_depart
        return None

    @property
    def en_retard(self) -> bool:
        return self.statut == self.Statut.EN_COURS and self.date_fin_prevue < aujourdhui()

    # ---- Montants -------------------------------------------------------- #
    @property
    def quantite_facturee(self) -> Decimal:
        jours = self.nb_jours
        if self.mode_tarif == self.Mode.HEURE:
            return self.heures_utilisees or Decimal("0")
        if self.mode_tarif == self.Mode.SEMAINE:
            return Decimal(math.ceil(jours / 7))
        if self.mode_tarif == self.Mode.MOIS:
            return Decimal(math.ceil(jours / 30))
        if self.mode_tarif == self.Mode.FORFAIT:
            return Decimal(1)
        return Decimal(jours)

    @property
    def unite(self) -> str:
        return {"heure": "h", "jour": "j", "semaine": "sem.", "mois": "mois", "forfait": "forfait"}[self.mode_tarif]

    @property
    def montant_location(self) -> int:
        return arrondi(self.quantite_facturee * self.prix_unitaire)

    @property
    def montant_chauffeur(self) -> int:
        return self.frais_chauffeur_jour * self.nb_jours if self.avec_chauffeur else 0

    @property
    def montant_ht(self) -> int:
        return max(self.montant_location + self.montant_chauffeur + self.frais_transport - self.remise, 0)

    @property
    def montant_tva(self) -> int:
        return arrondi(self.montant_ht * self.taux_tva / 100) if self.soumis_tva else 0

    @property
    def montant_ttc(self) -> int:
        return self.montant_ht + self.montant_tva

    @property
    def reste_a_payer(self) -> int:
        return max(self.montant_ttc - self.montant_paye, 0)

    def jours_dans_periode(self, debut: date, fin: date) -> int:
        d, f = max(self.date_debut, debut), min(self.date_fin, fin)
        return max((f - d).days + 1, 0)

    # ---- Validation ------------------------------------------------------ #
    def chevauchements(self):
        if not (self.engin_id and self.date_debut and self.date_fin):
            return Location.objects.none()
        qs = Location.objects.filter(engin_id=self.engin_id).exclude(statut=self.Statut.ANNULEE)
        if self.pk:
            qs = qs.exclude(pk=self.pk)
        resultats = []
        for autre in qs.filter(date_debut__lte=self.date_fin):
            # Remise d'un engin le même jour que son retour : autorisée.
            if max(self.date_debut, autre.date_debut) < min(self.date_fin, autre.date_fin):
                resultats.append(autre)
            elif self.date_debut == self.date_fin == autre.date_debut == autre.date_fin:
                resultats.append(autre)
        return resultats

    def clean(self):
        erreurs = {}
        if self.date_debut and self.date_fin_prevue and self.date_fin_prevue < self.date_debut:
            erreurs["date_fin_prevue"] = "La date de fin doit être postérieure à la date de début."
        if self.date_debut and self.date_retour and self.date_retour < self.date_debut:
            erreurs["date_retour"] = "La date de retour doit être postérieure à la date de début."
        if (
            self.heures_depart is not None
            and self.heures_retour is not None
            and self.heures_retour < self.heures_depart
        ):
            erreurs["heures_retour"] = "Le compteur au retour ne peut pas être inférieur au compteur au départ."
        for champ in ("carburant_depart", "carburant_retour"):
            valeur = getattr(self, champ)
            if valeur is not None and valeur > 100:
                erreurs[champ] = "Indiquez un pourcentage entre 0 et 100."
        if erreurs:
            raise ValidationError(erreurs)
        if self.statut != self.Statut.ANNULEE and self.engin_id:
            if self.engin.hors_service and self.statut in self.ACTIVES:
                raise ValidationError({"engin": "Cet engin est déclaré hors service."})
            conflits = self.chevauchements()
            if conflits:
                liste = ", ".join(
                    f"{c.numero} ({c.date_debut:%d/%m/%Y} → {c.date_fin:%d/%m/%Y})" for c in conflits
                )
                raise ValidationError({"engin": f"Cet engin est déjà réservé ou loué sur cette période : {liste}."})

    def save(self, *args, **kwargs):
        if not self.numero:
            self.numero = prochain_numero(Location, "LOC", (self.date_debut or aujourdhui()).year)
        if not self.prix_unitaire and self.engin_id:
            self.prix_unitaire = self.engin.tarif_pour(self.mode_tarif)
        super().save(*args, **kwargs)


# --------------------------------------------------------------------------- #
# Entretien
# --------------------------------------------------------------------------- #
class ModeleEntretien(models.Model):
    """Plan d'entretien type, appliqué automatiquement aux nouveaux engins."""

    categorie = models.ForeignKey(
        Categorie,
        on_delete=models.CASCADE,
        null=True,
        blank=True,
        related_name="modeles_entretien",
        verbose_name="Catégorie",
        help_text="Laissez vide pour l'appliquer à toutes les catégories.",
    )
    libelle = models.CharField("Opération", max_length=150)
    intervalle_heures = models.PositiveIntegerField("Toutes les … heures", null=True, blank=True)
    intervalle_jours = models.PositiveIntegerField("Tous les … jours", null=True, blank=True)

    class Meta:
        ordering = ["categorie__nom", "intervalle_heures", "libelle"]
        verbose_name = "modèle d'entretien"
        verbose_name_plural = "modèles d'entretien"

    def __str__(self):
        return self.libelle

    def clean(self):
        if not self.intervalle_heures and not self.intervalle_jours:
            raise ValidationError("Indiquez un intervalle en heures, en jours, ou les deux.")


class PlanEntretien(models.Model):
    class Etat(models.TextChoices):
        EN_RETARD = "en_retard", "En retard"
        BIENTOT = "bientot", "À prévoir"
        OK = "ok", "À jour"

    engin = models.ForeignKey(Engin, on_delete=models.CASCADE, related_name="plans")
    libelle = models.CharField("Opération", max_length=150, help_text="Exemple : Vidange moteur + filtre à huile")
    intervalle_heures = models.PositiveIntegerField("Toutes les … heures", null=True, blank=True)
    intervalle_jours = models.PositiveIntegerField("Tous les … jours", null=True, blank=True)
    derniere_heures = models.DecimalField(
        "Dernière réalisation : compteur (h)", max_digits=10, decimal_places=1, null=True, blank=True
    )
    derniere_date = models.DateField("Dernière réalisation : date", null=True, blank=True)
    actif = models.BooleanField("Actif", default=True)
    notes = models.TextField("Notes", blank=True)

    class Meta:
        ordering = ["engin__code", "intervalle_heures", "libelle"]
        verbose_name = "plan d'entretien"
        verbose_name_plural = "plans d'entretien"

    def __str__(self):
        return f"{self.libelle} ({self.periodicite})"

    def clean(self):
        if not self.intervalle_heures and not self.intervalle_jours:
            raise ValidationError("Indiquez un intervalle en heures, en jours, ou les deux.")

    @property
    def periodicite(self) -> str:
        morceaux = []
        if self.intervalle_heures:
            morceaux.append(f"{self.intervalle_heures} h")
        if self.intervalle_jours:
            morceaux.append(f"{self.intervalle_jours} j")
        return " / ".join(morceaux)

    @property
    def prochaine_heures(self) -> Decimal | None:
        if not self.intervalle_heures:
            return None
        return (self.derniere_heures or Decimal("0")) + self.intervalle_heures

    @property
    def heures_restantes(self) -> Decimal | None:
        if self.prochaine_heures is None:
            return None
        return self.prochaine_heures - self.engin.compteur_heures

    @property
    def prochaine_date(self) -> date | None:
        if not self.intervalle_jours:
            return None
        return (self.derniere_date or aujourdhui()) + timedelta(days=self.intervalle_jours)

    @property
    def jours_restants(self) -> int | None:
        if self.prochaine_date is None:
            return None
        return (self.prochaine_date - aujourdhui()).days

    def etat(self, parametres: Parametres | None = None) -> str:
        p = parametres or Parametres.charger()
        h, j = self.heures_restantes, self.jours_restants
        if (h is not None and h <= 0) or (j is not None and j < 0):
            return self.Etat.EN_RETARD
        if (h is not None and h <= p.alerte_heures) or (j is not None and j <= p.alerte_jours):
            return self.Etat.BIENTOT
        return self.Etat.OK

    def urgence(self, parametres: Parametres | None = None) -> float:
        """Valeur de tri : plus elle est petite, plus c'est urgent."""
        scores = []
        if self.heures_restantes is not None:
            scores.append(float(self.heures_restantes) / max(self.intervalle_heures, 1))
        if self.jours_restants is not None:
            scores.append(self.jours_restants / max(self.intervalle_jours, 1))
        return min(scores) if scores else 99


class Intervention(models.Model):
    class Type(models.TextChoices):
        ENTRETIEN = "entretien", "Entretien préventif"
        REPARATION = "reparation", "Réparation"
        PANNE = "panne", "Panne / dépannage"
        INSPECTION = "inspection", "Inspection / visite"
        PNEUS = "pneus", "Pneus / train de chenilles"
        CONTROLE = "controle", "Contrôle réglementaire"
        AUTRE = "autre", "Autre"

    class Statut(models.TextChoices):
        PLANIFIEE = "planifiee", "Planifiée"
        EN_COURS = "en_cours", "En cours"
        TERMINEE = "terminee", "Terminée"
        ANNULEE = "annulee", "Annulée"

    numero = models.CharField("N°", max_length=20, unique=True, editable=False)
    engin = models.ForeignKey(Engin, on_delete=models.PROTECT, related_name="interventions")
    type = models.CharField("Type", max_length=20, choices=Type.choices, default=Type.ENTRETIEN)
    statut = models.CharField("Statut", max_length=20, choices=Statut.choices, default=Statut.PLANIFIEE)
    titre = models.CharField("Objet", max_length=200, help_text="Exemple : Service 500 h, fuite vérin de flèche…")
    plans = models.ManyToManyField(
        PlanEntretien,
        blank=True,
        related_name="interventions",
        verbose_name="Opérations du plan d'entretien couvertes",
    )
    location = models.ForeignKey(
        Location,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="interventions",
        verbose_name="Survenue pendant la location",
    )
    date_prevue = models.DateField("Date prévue", default=aujourdhui)
    date_debut = models.DateField("Date de début", null=True, blank=True)
    date_fin = models.DateField("Date de fin", null=True, blank=True)
    compteur_heures = models.DecimalField("Compteur (h)", max_digits=10, decimal_places=1, null=True, blank=True)
    immobilise = models.BooleanField(
        "Engin immobilisé", default=True, help_text="L'engin n'est pas disponible pendant l'intervention."
    )
    lieu = models.CharField("Lieu", max_length=150, blank=True, help_text="Atelier, chantier…")
    intervenant = models.CharField("Mécanicien / prestataire", max_length=150, blank=True)
    externe = models.BooleanField("Réalisée par un prestataire externe", default=False)
    description = models.TextField("Constat / travaux demandés", blank=True)
    travaux = models.TextField("Travaux réalisés", blank=True)
    cout_main_oeuvre = Montant("Main-d'œuvre (FCFA)", default=0)
    cout_prestataire = Montant("Facture prestataire (FCFA)", default=0)
    autres_frais = Montant("Autres frais (FCFA)", default=0)
    cree_par = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL)
    cree_le = models.DateTimeField(auto_now_add=True)
    modifie_le = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-date_prevue", "-numero"]

    def __str__(self):
        return f"{self.numero} – {self.engin.code} – {self.titre}"

    def get_absolute_url(self):
        return reverse("intervention_detail", args=[self.pk])

    @property
    def date_reference(self) -> date:
        return self.date_fin or self.date_debut or self.date_prevue

    @property
    def cout_pieces(self) -> int:
        return sum(p.montant for p in self.pieces.all())

    @property
    def cout_total(self) -> int:
        return self.cout_pieces + self.cout_main_oeuvre + self.cout_prestataire + self.autres_frais

    @property
    def jours_immobilisation(self) -> int | None:
        if not self.immobilise or not self.date_debut:
            return None
        fin = self.date_fin or aujourdhui()
        return max((fin - self.date_debut).days + 1, 1)

    @property
    def en_retard(self) -> bool:
        return self.statut == self.Statut.PLANIFIEE and self.date_prevue < aujourdhui()

    def clean(self):
        if self.date_debut and self.date_fin and self.date_fin < self.date_debut:
            raise ValidationError({"date_fin": "La date de fin doit être postérieure à la date de début."})

    def save(self, *args, **kwargs):
        if not self.numero:
            self.numero = prochain_numero(Intervention, "INT", (self.date_prevue or aujourdhui()).year)
        super().save(*args, **kwargs)


class PieceUtilisee(models.Model):
    intervention = models.ForeignKey(Intervention, on_delete=models.CASCADE, related_name="pieces")
    reference = models.CharField("Référence", max_length=80, blank=True)
    designation = models.CharField("Désignation", max_length=200)
    quantite = models.DecimalField("Qté", max_digits=10, decimal_places=2, default=Decimal("1"))
    prix_unitaire = Montant("Prix unitaire (FCFA)", default=0)

    class Meta:
        verbose_name = "pièce utilisée"
        verbose_name_plural = "pièces utilisées"

    def __str__(self):
        return self.designation

    @property
    def montant(self) -> int:
        return arrondi(self.quantite * self.prix_unitaire)


# --------------------------------------------------------------------------- #
# Carburant
# --------------------------------------------------------------------------- #
class Carburant(models.Model):
    engin = models.ForeignKey(Engin, on_delete=models.PROTECT, related_name="pleins")
    date = models.DateField("Date", default=aujourdhui)
    litres = models.DecimalField("Litres", max_digits=10, decimal_places=2)
    prix_litre = Montant("Prix du litre (FCFA)", default=0)
    compteur_heures = models.DecimalField("Compteur (h)", max_digits=10, decimal_places=1, null=True, blank=True)
    fournisseur = models.CharField("Station / fournisseur", max_length=120, blank=True)
    location = models.ForeignKey(
        Location, on_delete=models.SET_NULL, null=True, blank=True, related_name="pleins",
        verbose_name="Location concernée",
    )
    a_charge_client = models.BooleanField("À la charge du client", default=False)
    notes = models.CharField("Notes", max_length=250, blank=True)
    cree_par = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL)
    cree_le = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-date", "-pk"]
        verbose_name = "plein de carburant"
        verbose_name_plural = "carburant"

    def __str__(self):
        return f"{self.engin.code} : {self.litres} L le {self.date:%d/%m/%Y}"

    @property
    def montant(self) -> int:
        return arrondi(self.litres * self.prix_litre)


# --------------------------------------------------------------------------- #
# Documents et photos
# --------------------------------------------------------------------------- #
class Document(models.Model):
    class Type(models.TextChoices):
        PHOTO = "photo", "Photo"
        ETAT_DES_LIEUX = "etat_des_lieux", "État des lieux"
        ASSURANCE = "assurance", "Assurance"
        CARTE_GRISE = "carte_grise", "Carte grise"
        VISITE = "visite", "Visite technique / contrôle"
        RAPPORT = "rapport", "Rapport d'intervention"
        FACTURE = "facture", "Facture"
        CONTRAT = "contrat", "Contrat / bon signé"
        MANUEL = "manuel", "Manuel / documentation"
        AUTRE = "autre", "Autre"

    titre = models.CharField("Titre", max_length=200)
    type = models.CharField("Type", max_length=20, choices=Type.choices, default=Type.AUTRE)
    fichier = models.FileField("Fichier", upload_to="documents/%Y/%m/")
    date_document = models.DateField("Date du document", null=True, blank=True, default=aujourdhui)
    date_expiration = models.DateField(
        "Date d'expiration", null=True, blank=True, help_text="Pour être alerté avant l'échéance (assurance…)."
    )
    engin = models.ForeignKey(Engin, on_delete=models.CASCADE, null=True, blank=True, related_name="documents")
    location = models.ForeignKey(Location, on_delete=models.CASCADE, null=True, blank=True, related_name="documents")
    intervention = models.ForeignKey(
        Intervention, on_delete=models.CASCADE, null=True, blank=True, related_name="documents"
    )
    notes = models.CharField("Notes", max_length=250, blank=True)
    cree_par = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL)
    cree_le = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-cree_le"]

    def __str__(self):
        return self.titre

    @property
    def est_image(self) -> bool:
        return self.fichier.name.lower().rsplit(".", 1)[-1] in {"jpg", "jpeg", "png", "gif", "webp"}

    @property
    def jours_avant_expiration(self) -> int | None:
        if not self.date_expiration:
            return None
        return (self.date_expiration - aujourdhui()).days

    @property
    def parent(self):
        return self.engin or self.location or self.intervention
