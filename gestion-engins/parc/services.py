"""Règles métier partagées : statut des engins, compteur horaire, plans d'entretien."""

from datetime import date
from decimal import Decimal

from django.db import transaction
from django.db.models import Max

from .models import (
    Engin,
    Intervention,
    Location,
    ModeleEntretien,
    PlanEntretien,
    ReleveHeures,
    aujourdhui,
)


def calculer_statut(engin: Engin) -> str:
    if engin.hors_service:
        return Engin.Statut.HORS_SERVICE
    immobilisations = engin.interventions.filter(statut=Intervention.Statut.EN_COURS, immobilise=True)
    if immobilisations.filter(type=Intervention.Type.PANNE).exists():
        return Engin.Statut.EN_PANNE
    if immobilisations.exists():
        return Engin.Statut.EN_ENTRETIEN
    if engin.locations.filter(statut=Location.Statut.EN_COURS).exists():
        return Engin.Statut.EN_LOCATION
    return Engin.Statut.DISPONIBLE


def actualiser_statut(engin: Engin) -> str:
    statut = calculer_statut(engin)
    if statut != engin.statut:
        engin.statut = statut
        Engin.objects.filter(pk=engin.pk).update(statut=statut)
    return statut


# --------------------------------------------------------------------------- #
# Compteur horaire
# --------------------------------------------------------------------------- #
def recalculer_compteur(engin: Engin) -> Decimal:
    maxi = engin.releves.aggregate(m=Max("heures"))["m"]
    if maxi is not None and maxi != engin.compteur_heures:
        engin.compteur_heures = maxi
        Engin.objects.filter(pk=engin.pk).update(compteur_heures=maxi)
    return engin.compteur_heures


def verifier_releve(engin: Engin, jour: date, heures: Decimal, exclure_pk=None) -> str | None:
    """Renvoie un message d'erreur si le relevé est incohérent avec l'historique."""
    if heures is None:
        return None
    if heures < 0:
        return "Le compteur ne peut pas être négatif."
    releves = engin.releves.all()
    if exclure_pk:
        releves = releves.exclude(pk=exclure_pk)
    avant = releves.filter(date__lte=jour).aggregate(m=Max("heures"))["m"]
    if avant is not None and heures < avant:
        return f"Valeur trop faible : le compteur était déjà à {avant} h à cette date ou avant."
    apres = releves.filter(date__gt=jour).order_by("heures").values_list("heures", flat=True).first()
    if apres is not None and heures > apres:
        return f"Valeur trop élevée : un relevé plus récent indique {apres} h."
    return None


def enregistrer_releve(engin, jour, heures, source, commentaire="", utilisateur=None):
    if heures is None:
        return None
    releve = ReleveHeures.objects.create(
        engin=engin,
        date=jour or aujourdhui(),
        heures=heures,
        source=source,
        commentaire=commentaire[:200],
        cree_par=utilisateur if utilisateur and utilisateur.is_authenticated else None,
    )
    recalculer_compteur(engin)
    return releve


# --------------------------------------------------------------------------- #
# Plans d'entretien
# --------------------------------------------------------------------------- #
def appliquer_modeles(engin: Engin) -> int:
    modeles = ModeleEntretien.objects.filter(categorie__isnull=True) | ModeleEntretien.objects.filter(
        categorie=engin.categorie
    )
    existants = set(engin.plans.values_list("libelle", flat=True))
    crees = 0
    for modele in modeles:
        if modele.libelle in existants:
            continue
        PlanEntretien.objects.create(
            engin=engin,
            libelle=modele.libelle,
            intervalle_heures=modele.intervalle_heures,
            intervalle_jours=modele.intervalle_jours,
            derniere_heures=engin.compteur_heures,
            derniere_date=aujourdhui(),
        )
        crees += 1
    return crees


def plans_avec_etat(plans, parametres):
    """Annote chaque plan avec son état et le trie du plus urgent au moins urgent."""
    resultat = []
    for plan in plans:
        plan.etat_calcule = plan.etat(parametres)
        plan.etat_libelle = PlanEntretien.Etat(plan.etat_calcule).label
        plan.score_urgence = plan.urgence(parametres)
        resultat.append(plan)
    resultat.sort(key=lambda p: p.score_urgence)
    return resultat


# --------------------------------------------------------------------------- #
# Cycle de vie
# --------------------------------------------------------------------------- #
@transaction.atomic
def demarrer_location(location: Location, utilisateur=None):
    location.statut = Location.Statut.EN_COURS
    location.save()
    enregistrer_releve(
        location.engin, location.date_debut, location.heures_depart, ReleveHeures.Source.DEPART,
        f"Départ {location.numero}", utilisateur,
    )
    actualiser_statut(location.engin)


@transaction.atomic
def cloturer_location(location: Location, utilisateur=None):
    location.statut = Location.Statut.TERMINEE
    location.save()
    enregistrer_releve(
        location.engin, location.date_retour, location.heures_retour, ReleveHeures.Source.RETOUR,
        f"Retour {location.numero}", utilisateur,
    )
    actualiser_statut(location.engin)


@transaction.atomic
def terminer_intervention(intervention: Intervention, utilisateur=None):
    intervention.statut = Intervention.Statut.TERMINEE
    if not intervention.date_debut:
        intervention.date_debut = intervention.date_fin or aujourdhui()
    intervention.save()
    engin = intervention.engin
    if intervention.compteur_heures is not None:
        enregistrer_releve(
            engin, intervention.date_fin, intervention.compteur_heures, ReleveHeures.Source.INTERVENTION,
            f"{intervention.numero} – {intervention.titre}", utilisateur,
        )
    heures = intervention.compteur_heures if intervention.compteur_heures is not None else engin.compteur_heures
    for plan in intervention.plans.all():
        plan.derniere_heures = heures
        plan.derniere_date = intervention.date_fin or aujourdhui()
        plan.save(update_fields=["derniere_heures", "derniere_date"])
    actualiser_statut(engin)
