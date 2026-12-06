import calendar
from datetime import date, timedelta
from decimal import Decimal
from functools import wraps

from django.conf import settings
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.core.paginator import Paginator
from django.db import transaction
from django.db.models import Count, ProtectedError, Q, Sum
from django.http import FileResponse, Http404, HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.views.decorators.http import require_POST
from django.views.static import serve

from . import services
from .exports import generer_classeur
from .forms import (
    CarburantForm,
    CategorieForm,
    ChantierForm,
    ClientForm,
    DocumentForm,
    EnginForm,
    ExportForm,
    InterventionForm,
    LocationDepartForm,
    LocationForm,
    LocationRetourForm,
    ModeleEntretienForm,
    PanneRapideForm,
    ParametresForm,
    PhotoRapideForm,
    PieceFormSet,
    PlanEntretienForm,
    ReleveForm,
    TerminerInterventionForm,
    debut_du_mois,
)
from .models import (
    Carburant,
    Categorie,
    Chantier,
    Client,
    Document,
    Engin,
    Intervention,
    Location,
    ModeleEntretien,
    Parametres,
    PlanEntretien,
    ReleveHeures,
    aujourdhui,
)
from .reseau import adresses_locales
from .sauvegarde import creer_sauvegarde


# --------------------------------------------------------------------------- #
# Outils
# --------------------------------------------------------------------------- #
def permission(*perms):
    """Connexion obligatoire + permissions (droits par groupe d'utilisateurs)."""

    def decorateur(vue):
        @wraps(vue)
        @login_required
        def enveloppe(request, *args, **kwargs):
            if perms and not request.user.has_perms(perms):
                raise PermissionDenied
            return vue(request, *args, **kwargs)

        return enveloppe

    return decorateur


def paginer(request, queryset, par_page=50):
    return Paginator(queryset, par_page).get_page(request.GET.get("page"))


def formulaire(request, form, titre, retour, sous_titre="", multipart=False, **extra):
    return render(
        request,
        "parc/formulaire.html",
        {"form": form, "titre": titre, "retour": retour, "sous_titre": sous_titre, "multipart": multipart, **extra},
    )


def confirmer_suppression(request, objet, retour, succes, description=""):
    if request.method == "POST":
        try:
            objet.delete()
        except ProtectedError:
            messages.error(
                request,
                "Suppression impossible : cet élément est lié à un historique (locations, entretiens…). "
                "Pour un engin, cochez plutôt « Hors service ».",
            )
            return redirect(retour)
        messages.success(request, "Élément supprimé.")
        return redirect(succes)
    return render(request, "parc/confirmer.html", {"objet": objet, "retour": retour, "description": description})


def date_param(valeur, defaut):
    try:
        return date.fromisoformat(valeur)
    except (TypeError, ValueError):
        return defaut


def annoter_flotte(engins, plans_alerte=None):
    """Ajoute à chaque engin sa location en cours, son immobilisation et son alerte d'entretien."""
    engins = list(engins)
    ids = [e.pk for e in engins]
    locations = {
        l.engin_id: l
        for l in Location.objects.filter(engin_id__in=ids, statut=Location.Statut.EN_COURS).select_related("client", "chantier")
    }
    immobilisations = {}
    for i in Intervention.objects.filter(
        engin_id__in=ids, statut=Intervention.Statut.EN_COURS, immobilise=True
    ).order_by("-date_debut"):
        immobilisations[i.engin_id] = i
    if plans_alerte is None:
        plans_alerte = [
            pl for pl in services.plans_avec_etat(
                PlanEntretien.objects.filter(engin_id__in=ids, actif=True).select_related("engin"), Parametres.charger()
            ) if pl.etat_calcule != PlanEntretien.Etat.OK
        ]
    alertes = {}
    for pl in plans_alerte:
        actuel = alertes.get(pl.engin_id)
        if actuel is None or (pl.etat_calcule == PlanEntretien.Etat.EN_RETARD and actuel.etat_calcule != pl.etat_calcule):
            alertes[pl.engin_id] = pl
    for e in engins:
        e.loc = locations.get(e.pk)
        e.immobilisation = immobilisations.get(e.pk)
        e.alerte = alertes.get(e.pk)
    return engins


def calendrier_du_mois(param_mois, jour):
    """Grille du mois (lundi → dimanche) avec, pour chaque jour, les visites et les mouvements de location."""
    try:
        annee, mois = (int(x) for x in (param_mois or "").split("-"))
        debut = date(annee, mois, 1)
    except ValueError:
        debut = jour.replace(day=1)
    fin = debut.replace(day=calendar.monthrange(debut.year, debut.month)[1])
    premier = debut - timedelta(days=debut.weekday())
    dernier = fin + timedelta(days=6 - fin.weekday())

    visites, departs, retours = {}, {}, {}
    for i in Intervention.objects.exclude(statut=Intervention.Statut.ANNULEE).filter(
        Q(date_prevue__range=(premier, dernier)) | Q(date_debut__range=(premier, dernier))
    ).select_related("engin"):
        visites.setdefault(i.date_debut or i.date_prevue, []).append(i)
    for l in Location.objects.exclude(statut=Location.Statut.ANNULEE).filter(
        Q(date_debut__range=(premier, dernier)) | Q(date_retour__range=(premier, dernier))
        | Q(date_retour__isnull=True, date_fin_prevue__range=(premier, dernier))
    ).select_related("engin"):
        departs.setdefault(l.date_debut, []).append(l)
        retours.setdefault(l.date_fin, []).append(l)

    semaines, d = [], premier
    while d <= dernier:
        semaine = []
        for _ in range(7):
            v, dep, ret = visites.get(d, []), departs.get(d, []), retours.get(d, [])
            semaine.append({
                "date": d, "dans_mois": d.month == debut.month, "aujourdhui": d == jour,
                "visites": v, "departs": dep, "retours": ret, "libre": not (v or dep or ret),
                "resume": " · ".join(
                    [f"{e.engin.code} : {e.titre}" for e in v]
                    + [f"Départ {l.engin.code}" for l in dep] + [f"Retour {l.engin.code}" for l in ret]
                ),
            })
            d += timedelta(days=1)
        semaines.append(semaine)
    precedent = (debut - timedelta(days=1)).replace(day=1)
    return {
        "debut": debut, "semaines": semaines,
        "precedent": f"{precedent:%Y-%m}", "suivant": f"{fin + timedelta(days=1):%Y-%m}",
    }


@login_required
def historique(request):
    """Tout ce qui s'est passé : locations, retours, visites techniques et pannes, du plus récent au plus ancien."""
    au = date_param(request.GET.get("au"), aujourdhui())
    du = date_param(request.GET.get("du"), au - timedelta(days=90))
    genre = request.GET.get("genre", "")
    engin_id = request.GET.get("engin", "")
    voir_locations = request.user.has_perm("parc.view_location")

    evenements = []
    if genre in ("", "location") and voir_locations:
        locations = Location.objects.exclude(statut=Location.Statut.ANNULEE).filter(
            Q(date_debut__range=(du, au)) | Q(date_retour__range=(du, au))
        ).select_related("engin", "client", "chantier")
        if engin_id:
            locations = locations.filter(engin_id=engin_id)
        for l in locations:
            if du <= l.date_debut <= au and l.statut != Location.Statut.RESERVEE:
                evenements.append({"date": l.date_debut, "genre": "depart", "libelle": "Départ en location",
                                   "engin": l.engin, "texte": f"{l.client} – {l.chantier or 'sans chantier'}",
                                   "montant": None, "objet": l})
            if l.date_retour and du <= l.date_retour <= au:
                evenements.append({"date": l.date_retour, "genre": "retour", "libelle": "Retour de location",
                                   "engin": l.engin, "texte": f"{l.client} – {l.nb_jours} jours",
                                   "montant": l.montant_ttc, "objet": l})
    if genre in ("", "visite", "panne"):
        interventions = Intervention.objects.filter(statut=Intervention.Statut.TERMINEE, date_fin__range=(du, au))
        if genre == "panne":
            interventions = interventions.filter(type=Intervention.Type.PANNE)
        elif genre == "visite":
            interventions = interventions.exclude(type=Intervention.Type.PANNE)
        if engin_id:
            interventions = interventions.filter(engin_id=engin_id)
        for i in interventions.select_related("engin").prefetch_related("pieces"):
            panne = i.type == Intervention.Type.PANNE
            evenements.append({"date": i.date_fin, "genre": "panne" if panne else "visite",
                               "libelle": "Panne réparée" if panne else i.get_type_display(),
                               "engin": i.engin, "texte": i.titre, "montant": i.cout_total, "objet": i})
    evenements.sort(key=lambda e: (e["date"], e["genre"]), reverse=True)
    return render(request, "parc/historique.html", {
        "page": paginer(request, evenements, 60), "du": du, "au": au, "genre": genre,
        "engin_id": engin_id, "engins": Engin.objects.all(), "voir_locations": voir_locations,
    })


# --------------------------------------------------------------------------- #
# Tableau de bord
# --------------------------------------------------------------------------- #
@login_required
def tableau_de_bord(request):
    if not request.user.has_perm("parc.view_location"):
        return redirect("terrain")  # rôle « Terrain » : pas d'accès aux chiffres
    p = Parametres.charger()
    jour = aujourdhui()
    debut_mois = jour.replace(day=1)
    fin_mois = debut_mois.replace(day=calendar.monthrange(jour.year, jour.month)[1])

    statuts = dict(Engin.objects.values_list("statut").annotate(n=Count("pk")))
    total = sum(statuts.values())
    actifs = total - statuts.get(Engin.Statut.HORS_SERVICE, 0)
    compteurs = [
        (s, Engin.Statut(s).label, statuts.get(s, 0)) for s in Engin.Statut.values
    ]

    locations_en_cours = Location.objects.filter(statut=Location.Statut.EN_COURS).select_related("engin", "client", "chantier")
    en_retard = [l for l in locations_en_cours if l.en_retard]
    fin_proche = [
        l for l in locations_en_cours if not l.en_retard and l.date_fin_prevue <= jour + timedelta(days=7)
    ]
    departs = Location.objects.filter(
        statut=Location.Statut.RESERVEE, date_debut__lte=jour + timedelta(days=7)
    ).select_related("engin", "client").order_by("date_debut")

    plans = services.plans_avec_etat(
        PlanEntretien.objects.filter(actif=True, engin__hors_service=False).select_related("engin"), p
    )
    plans_alerte = [pl for pl in plans if pl.etat_calcule != PlanEntretien.Etat.OK]

    interventions_ouvertes = Intervention.objects.filter(
        statut__in=[Intervention.Statut.EN_COURS, Intervention.Statut.PLANIFIEE]
    ).select_related("engin").order_by("date_prevue")[:10]

    documents_expiration = Document.objects.filter(
        date_expiration__isnull=False, date_expiration__lte=jour + timedelta(days=30)
    ).select_related("engin").order_by("date_expiration")[:10]

    # Chiffres du mois (CA au prorata des jours loués dans le mois).
    locs_mois = Location.objects.exclude(statut__in=[Location.Statut.ANNULEE, Location.Statut.RESERVEE]).filter(
        date_debut__lte=fin_mois
    ).filter(Q(date_retour__gte=debut_mois) | Q(date_retour__isnull=True, date_fin_prevue__gte=debut_mois))
    ca_mois = sum(
        Decimal(l.montant_ht) * l.jours_dans_periode(debut_mois, fin_mois) / l.nb_jours for l in locs_mois
    )
    couts_mois = sum(
        i.cout_total
        for i in Intervention.objects.filter(statut=Intervention.Statut.TERMINEE, date_fin__range=(debut_mois, fin_mois))
        .prefetch_related("pieces")
    )
    carburant_mois = sum(
        c.montant for c in Carburant.objects.filter(date__range=(debut_mois, fin_mois), a_charge_client=False)
    )
    impayes = sum(
        l.reste_a_payer
        for l in Location.objects.filter(statut__in=[Location.Statut.EN_COURS, Location.Statut.TERMINEE])
    )

    # « À faire » : des phrases simples, seulement ce qui demande une action.
    pannes = list(Intervention.objects.filter(
        type=Intervention.Type.PANNE, statut__in=[Intervention.Statut.EN_COURS, Intervention.Statut.PLANIFIEE]
    ).select_related("engin"))
    plans_retard = [pl for pl in plans_alerte if pl.etat_calcule == PlanEntretien.Etat.EN_RETARD]
    plans_bientot = [pl for pl in plans_alerte if pl.etat_calcule == PlanEntretien.Etat.BIENTOT]
    departs_auj = [l for l in departs if l.date_debut <= jour]
    retours_auj = [l for l in fin_proche if l.date_fin_prevue == jour]
    non_payees = [
        l for l in Location.objects.filter(statut=Location.Statut.TERMINEE).select_related("engin") if l.reste_a_payer > 0
    ]
    taches = []

    def tache(niveau, elements, singulier, pluriel, lien):
        if elements:
            codes = sorted({getattr(e, "engin", e).code for e in elements})
            taches.append({
                "niveau": niveau, "nombre": len(elements), "texte": singulier if len(elements) == 1 else pluriel,
                # Trait d'union insécable : « CMP-002 » ne se coupe pas en fin de ligne.
                "detail": ", ".join(c.replace("-", "\u2011") for c in codes[:4]) + (" …" if len(codes) > 4 else ""),
                "lien": lien,
            })

    tache("rouge", en_retard, "engin n'est pas revenu à la date prévue", "engins ne sont pas revenus à la date prévue",
          reverse("location_liste") + "?statut=retard")
    tache("rouge", pannes, "engin est en panne", "engins sont en panne", reverse("intervention_liste") + "?type=panne")
    tache("rouge", plans_retard, "entretien est en retard", "entretiens sont en retard",
          reverse("echeancier") + "?etat=en_retard")
    tache("bleu", departs_auj, "engin doit partir aujourd'hui", "engins doivent partir aujourd'hui",
          reverse("location_liste") + "?statut=reservee")
    tache("bleu", retours_auj, "engin doit revenir aujourd'hui", "engins doivent revenir aujourd'hui",
          reverse("location_liste") + "?statut=en_cours")
    tache("orange", plans_bientot, "entretien est à prévoir bientôt", "entretiens sont à prévoir bientôt",
          reverse("echeancier") + "?etat=bientot")
    tache("orange", non_payees, "location terminée n'est pas entièrement payée",
          "locations terminées ne sont pas entièrement payées", reverse("location_liste") + "?impayes=1")

    calendrier = calendrier_du_mois(request.GET.get("mois"), jour)
    onglets = {
        "visites_a_venir": Intervention.objects.filter(statut=Intervention.Statut.PLANIFIEE).count(),
        "visites_en_cours": Intervention.objects.filter(statut=Intervention.Statut.EN_COURS).count(),
        "locations_en_cours": locations_en_cours.count(),
        "reservations": Location.objects.filter(statut=Location.Statut.RESERVEE).count(),
        "termine_ce_mois": Location.objects.filter(
            statut=Location.Statut.TERMINEE, date_retour__gte=debut_mois
        ).count() + Intervention.objects.filter(
            statut=Intervention.Statut.TERMINEE, date_fin__gte=debut_mois
        ).count(),
    }

    return render(
        request,
        "parc/tableau_de_bord.html",
        {
            "compteurs": compteurs,
            "total_engins": total,
            "taux_occupation": (statuts.get(Engin.Statut.EN_LOCATION, 0) / actifs) if actifs else 0,
            "locations_en_cours": locations_en_cours.count(),
            "en_retard": en_retard,
            "fin_proche": fin_proche,
            "departs": departs,
            "plans_alerte": plans_alerte[:12],
            "nb_plans_retard": sum(1 for pl in plans_alerte if pl.etat_calcule == PlanEntretien.Etat.EN_RETARD),
            "nb_plans_bientot": sum(1 for pl in plans_alerte if pl.etat_calcule == PlanEntretien.Etat.BIENTOT),
            "interventions_ouvertes": interventions_ouvertes,
            "documents_expiration": documents_expiration,
            "ca_mois": ca_mois,
            "couts_mois": couts_mois,
            "carburant_mois": carburant_mois,
            "impayes": impayes,
            "mois": debut_mois,
            "taches": taches,
            "calendrier": calendrier,
            "onglets": onglets,
            "disponibles": statuts.get(Engin.Statut.DISPONIBLE, 0),
            "loues": statuts.get(Engin.Statut.EN_LOCATION, 0),
            "immobilises": statuts.get(Engin.Statut.EN_PANNE, 0) + statuts.get(Engin.Statut.EN_ENTRETIEN, 0),
            "prenom": request.user.first_name or request.user.username,
        },
    )


@login_required
def recherche(request):
    q = request.GET.get("q", "").strip()
    resultats = {}
    if q:
        resultats = {
            "engins": Engin.objects.filter(
                Q(code__icontains=q) | Q(marque__icontains=q) | Q(modele__icontains=q)
                | Q(numero_serie__icontains=q) | Q(immatriculation__icontains=q)
            ).select_related("categorie")[:30],
            "clients": Client.objects.filter(
                Q(nom__icontains=q) | Q(contact__icontains=q) | Q(telephone__icontains=q) | Q(ville__icontains=q)
            )[:30],
            "locations": Location.objects.filter(
                Q(numero__icontains=q) | Q(client__nom__icontains=q) | Q(chantier__nom__icontains=q)
            ).select_related("engin", "client")[:30],
            "interventions": Intervention.objects.filter(
                Q(numero__icontains=q) | Q(titre__icontains=q) | Q(travaux__icontains=q) | Q(intervenant__icontains=q)
            ).select_related("engin")[:30],
        }
        total = sum(len(v) for v in resultats.values())
        if total == 1:
            seul = next(iter(v[0] for v in resultats.values() if len(v)))
            return redirect(seul.get_absolute_url())
    return render(request, "parc/recherche.html", {"q": q, "resultats": resultats})


# --------------------------------------------------------------------------- #
# Planning
# --------------------------------------------------------------------------- #
@login_required
def planning(request):
    jour = aujourdhui()
    try:
        annee, mois = (int(x) for x in request.GET.get("mois", "").split("-"))
        debut = date(annee, mois, 1)
    except ValueError:
        debut = jour.replace(day=1)
    nb = calendar.monthrange(debut.year, debut.month)[1]
    fin = debut.replace(day=nb)
    jours = [debut + timedelta(days=i) for i in range(nb)]

    engins = Engin.objects.filter(hors_service=False).select_related("categorie")
    categorie = request.GET.get("categorie")
    if categorie:
        engins = engins.filter(categorie_id=categorie)
    q = request.GET.get("q", "").strip()
    if q:
        engins = engins.filter(Q(code__icontains=q) | Q(modele__icontains=q) | Q(marque__icontains=q))

    locations = (
        Location.objects.exclude(statut=Location.Statut.ANNULEE)
        .filter(engin__in=engins, date_debut__lte=fin)
        .filter(
            Q(date_retour__gte=debut)
            | Q(date_retour__isnull=True, date_fin_prevue__gte=debut)
            | Q(statut=Location.Statut.EN_COURS)  # retour en retard : l'engin est toujours dehors
        )
        .select_related("client")
    )
    interventions = Intervention.objects.filter(engin__in=engins, immobilise=True).exclude(
        statut=Intervention.Statut.ANNULEE
    )

    occupation = {}
    for l in locations:
        fin_l = l.date_fin
        if l.statut == Location.Statut.EN_COURS and l.date_fin_prevue < jour:
            fin_l = jour  # location en retard : toujours sur le chantier
        d = max(l.date_debut, debut)
        while d <= min(fin_l, fin):
            occupation[(l.engin_id, d)] = {
                "classe": f"loc-{l.statut}" + (" loc-retard" if l.en_retard else ""),
                "titre": f"{l.numero} – {l.client.nom} ({l.date_debut:%d/%m} → {l.date_fin:%d/%m})",
                "url": l.get_absolute_url(),
                "debut": d == l.date_debut,
            }
            d += timedelta(days=1)
    for i in interventions:
        d1 = i.date_debut or i.date_prevue
        if i.statut == Intervention.Statut.TERMINEE:
            d2 = i.date_fin or d1
        elif i.statut == Intervention.Statut.EN_COURS:
            d2 = max(jour, d1)
        else:
            d2 = d1
        if d2 < debut or d1 > fin:
            continue
        d = max(d1, debut)
        while d <= min(d2, fin):
            occupation[(i.engin_id, d)] = {
                "classe": f"int-{i.type}" if i.type == Intervention.Type.PANNE else "int",
                "titre": f"{i.numero} – {i.titre} ({i.get_statut_display()})",
                "url": i.get_absolute_url(),
                "debut": d == d1,
            }
            d += timedelta(days=1)

    peut_creer = request.user.has_perm("parc.add_location")
    lignes = []
    for e in engins:
        cellules = []
        for d in jours:
            cellule = occupation.get((e.pk, d))
            if cellule is None and peut_creer and d >= jour:
                cellule = {"classe": "libre", "url": f"{reverse('location_creer')}?engin={e.pk}&debut={d.isoformat()}",
                           "titre": "Libre – cliquer pour réserver"}
            cellules.append((d, cellule))
        lignes.append((e, cellules))

    precedent = (debut - timedelta(days=1)).replace(day=1)
    suivant = fin + timedelta(days=1)
    return render(
        request,
        "parc/planning.html",
        {
            "jours": jours, "lignes": lignes, "debut": debut, "aujourdhui": jour,
            "precedent": f"{precedent:%Y-%m}", "suivant": f"{suivant:%Y-%m}",
            "categories": Categorie.objects.all(), "categorie": categorie, "q": q,
        },
    )


# --------------------------------------------------------------------------- #
# Engins
# --------------------------------------------------------------------------- #
@login_required
def engin_liste(request):
    engins = Engin.objects.select_related("categorie")
    q = request.GET.get("q", "").strip()
    if q:
        engins = engins.filter(
            Q(code__icontains=q) | Q(marque__icontains=q) | Q(modele__icontains=q)
            | Q(numero_serie__icontains=q) | Q(immatriculation__icontains=q) | Q(emplacement__icontains=q)
        )
    if request.GET.get("categorie"):
        engins = engins.filter(categorie_id=request.GET["categorie"])
    if request.GET.get("statut"):
        engins = engins.filter(statut=request.GET["statut"])
    elif not request.GET.get("tous"):
        engins = engins.exclude(statut=Engin.Statut.HORS_SERVICE)
    if request.GET.get("marque"):
        engins = engins.filter(marque__iexact=request.GET["marque"])
    page = paginer(request, engins, 60)
    page.object_list = annoter_flotte(page.object_list)
    return render(
        request,
        "parc/engin_liste.html",
        {
            "page": page,
            "categories": Categorie.objects.all(),
            "statuts": Engin.Statut.choices,
            "marques": Engin.objects.order_by("marque").values_list("marque", flat=True).distinct(),
            "q": q,
        },
    )


@login_required
def engin_detail(request, pk):
    engin = get_object_or_404(Engin.objects.select_related("categorie"), pk=pk)
    p = Parametres.charger()
    plans = services.plans_avec_etat(engin.plans.all(), p)
    interventions = engin.interventions.prefetch_related("pieces").order_by("-date_prevue")
    locations = engin.locations.select_related("client", "chantier")
    pleins = engin.pleins.all()

    debut_annee = aujourdhui().replace(month=1, day=1)
    locs_annee = [l for l in locations if l.statut != Location.Statut.ANNULEE and l.date_fin >= debut_annee]
    stats = {
        "ca_annee": sum(
            Decimal(l.montant_ht) * l.jours_dans_periode(debut_annee, aujourdhui()) / l.nb_jours for l in locs_annee
        ),
        "jours_loues_annee": sum(l.jours_dans_periode(debut_annee, aujourdhui()) for l in locs_annee),
        "jours_annee": (aujourdhui() - debut_annee).days + 1,
        "cout_entretien_total": sum(
            i.cout_total for i in interventions if i.statut == Intervention.Statut.TERMINEE
        ),
        "carburant_litres": pleins.aggregate(s=Sum("litres"))["s"] or 0,
        "nb_locations": len([l for l in locations if l.statut != Location.Statut.ANNULEE]),
    }
    stats["taux_annee"] = stats["jours_loues_annee"] / stats["jours_annee"]

    return render(
        request,
        "parc/engin_detail.html",
        {
            "engin": engin,
            "plans": plans,
            "interventions": interventions[:50],
            "locations": locations[:50],
            "releves": engin.releves.select_related("cree_par")[:30],
            "pleins": pleins[:30],
            "documents": engin.documents.all(),
            "location_en_cours": engin.location_en_cours(),
            "prochaines": engin.locations.filter(
                statut=Location.Statut.RESERVEE, date_debut__gte=aujourdhui()
            ).select_related("client").order_by("date_debut")[:5],
            "stats": stats,
            "onglet": request.GET.get("onglet", "resume"),
        },
    )


@permission("parc.add_engin")
def engin_creer(request):
    form = EnginForm(request.POST or None, request.FILES or None)
    if request.method == "POST" and form.is_valid():
        with transaction.atomic():
            engin = form.save()
            services.enregistrer_releve(
                engin, aujourdhui(), engin.compteur_heures, ReleveHeures.Source.INITIAL, "Mise en service dans le logiciel",
                request.user,
            )
            nb = services.appliquer_modeles(engin) if form.cleaned_data.get("appliquer_modeles") else 0
            services.actualiser_statut(engin)
        messages.success(request, f"Engin {engin.code} créé" + (f" avec {nb} plans d'entretien." if nb else "."))
        return redirect(engin)
    return formulaire(request, form, "Nouvel engin", reverse("engin_liste"), multipart=True)


@permission("parc.change_engin")
def engin_modifier(request, pk):
    engin = get_object_or_404(Engin, pk=pk)
    form = EnginForm(request.POST or None, request.FILES or None, instance=engin)
    if request.method == "POST" and form.is_valid():
        form.save()
        services.actualiser_statut(engin)
        messages.success(request, "Engin enregistré.")
        return redirect(engin)
    return formulaire(request, form, f"Modifier {engin.code}", engin.get_absolute_url(), multipart=True)


@permission("parc.delete_engin")
def engin_supprimer(request, pk):
    engin = get_object_or_404(Engin, pk=pk)
    return confirmer_suppression(
        request, engin, engin.get_absolute_url(), reverse("engin_liste"),
        "Les relevés, plans d'entretien et documents de l'engin seront aussi supprimés.",
    )


@permission("parc.add_releveheures")
def releve_ajouter(request, pk):
    engin = get_object_or_404(Engin, pk=pk)
    form = ReleveForm(request.POST or None, engin=engin)
    if request.method == "POST" and form.is_valid():
        services.enregistrer_releve(
            engin, form.cleaned_data["date"], form.cleaned_data["heures"], ReleveHeures.Source.MANUEL,
            form.cleaned_data["commentaire"], request.user,
        )
        messages.success(request, "Relevé enregistré.")
        if request.GET.get("retour") == "terrain":
            return redirect(f"{reverse('terrain')}?engin={engin.pk}")
        return redirect(f"{engin.get_absolute_url()}?onglet=heures")
    return formulaire(
        request, form, f"Relevé du compteur – {engin.code}", engin.get_absolute_url(),
        sous_titre=f"Compteur actuel : {engin.compteur_heures} h",
    )


@permission("parc.delete_releveheures")
def releve_supprimer(request, pk):
    releve = get_object_or_404(ReleveHeures, pk=pk)
    engin = releve.engin
    if request.method == "POST":
        releve.delete()
        # Le compteur repart du plus haut relevé restant.
        maxi = engin.releves.order_by("-heures").values_list("heures", flat=True).first()
        Engin.objects.filter(pk=engin.pk).update(compteur_heures=maxi or 0)
        messages.success(request, "Relevé supprimé, compteur recalculé.")
        return redirect(f"{engin.get_absolute_url()}?onglet=heures")
    return confirmer_suppression(request, releve, engin.get_absolute_url(), engin.get_absolute_url())


# --------------------------------------------------------------------------- #
# Plans d'entretien
# --------------------------------------------------------------------------- #
@login_required
def echeancier(request):
    p = Parametres.charger()
    plans = PlanEntretien.objects.filter(actif=True, engin__hors_service=False).select_related("engin", "engin__categorie")
    if request.GET.get("categorie"):
        plans = plans.filter(engin__categorie_id=request.GET["categorie"])
    if request.GET.get("q"):
        q = request.GET["q"]
        plans = plans.filter(Q(engin__code__icontains=q) | Q(libelle__icontains=q) | Q(engin__modele__icontains=q))
    plans = services.plans_avec_etat(plans, p)
    etat = request.GET.get("etat", "alertes")
    if etat == "alertes":
        plans = [pl for pl in plans if pl.etat_calcule != PlanEntretien.Etat.OK]
    elif etat in PlanEntretien.Etat.values:
        plans = [pl for pl in plans if pl.etat_calcule == etat]
    return render(
        request,
        "parc/echeancier.html",
        {"plans": plans, "etat": etat, "categories": Categorie.objects.all(), "etats": PlanEntretien.Etat.choices},
    )


@permission("parc.add_planentretien")
def plan_creer(request, pk):
    engin = get_object_or_404(Engin, pk=pk)
    form = PlanEntretienForm(
        request.POST or None,
        instance=PlanEntretien(engin=engin),
        initial={"derniere_heures": engin.compteur_heures, "derniere_date": aujourdhui()},
    )
    if request.method == "POST" and form.is_valid():
        form.save()
        messages.success(request, "Opération d'entretien ajoutée.")
        return redirect(f"{engin.get_absolute_url()}?onglet=entretien")
    return formulaire(
        request, form, f"Nouvelle opération d'entretien – {engin.code}", engin.get_absolute_url(),
        sous_titre="Exemple : « Vidange moteur » toutes les 250 h. Référez-vous au manuel d'entretien du constructeur.",
    )


@permission("parc.change_planentretien")
def plan_modifier(request, pk):
    plan = get_object_or_404(PlanEntretien.objects.select_related("engin"), pk=pk)
    form = PlanEntretienForm(request.POST or None, instance=plan)
    if request.method == "POST" and form.is_valid():
        form.save()
        messages.success(request, "Opération d'entretien enregistrée.")
        return redirect(f"{plan.engin.get_absolute_url()}?onglet=entretien")
    return formulaire(request, form, f"{plan.engin.code} – {plan.libelle}", plan.engin.get_absolute_url())


@permission("parc.delete_planentretien")
def plan_supprimer(request, pk):
    plan = get_object_or_404(PlanEntretien.objects.select_related("engin"), pk=pk)
    url = f"{plan.engin.get_absolute_url()}?onglet=entretien"
    return confirmer_suppression(request, plan, url, url)


@require_POST
@permission("parc.add_planentretien")
def plan_appliquer_modeles(request, pk):
    engin = get_object_or_404(Engin, pk=pk)
    nb = services.appliquer_modeles(engin)
    messages.success(request, f"{nb} opération(s) d'entretien ajoutée(s)." if nb else "Aucune nouvelle opération à ajouter.")
    return redirect(f"{engin.get_absolute_url()}?onglet=entretien")


# --------------------------------------------------------------------------- #
# Interventions (entretiens, réparations, pannes…)
# --------------------------------------------------------------------------- #
@login_required
def intervention_liste(request):
    interventions = Intervention.objects.select_related("engin").prefetch_related("pieces")
    q = request.GET.get("q", "").strip()
    if q:
        interventions = interventions.filter(
            Q(numero__icontains=q) | Q(titre__icontains=q) | Q(engin__code__icontains=q)
            | Q(intervenant__icontains=q) | Q(travaux__icontains=q)
        )
    for champ in ("statut", "type"):
        if request.GET.get(champ):
            interventions = interventions.filter(**{champ: request.GET[champ]})
    if request.GET.get("engin"):
        interventions = interventions.filter(engin_id=request.GET["engin"])
    du, au = date_param(request.GET.get("du"), None), date_param(request.GET.get("au"), None)
    if du:
        interventions = interventions.filter(date_prevue__gte=du)
    if au:
        interventions = interventions.filter(date_prevue__lte=au)
    return render(
        request,
        "parc/intervention_liste.html",
        {
            "page": paginer(request, interventions),
            "statuts": Intervention.Statut.choices,
            "types": Intervention.Type.choices,
            "q": q,
        },
    )


@login_required
def intervention_detail(request, pk):
    intervention = get_object_or_404(
        Intervention.objects.select_related("engin", "location__client", "cree_par").prefetch_related("pieces", "plans"),
        pk=pk,
    )
    return render(
        request, "parc/intervention_detail.html",
        {"i": intervention, "documents": intervention.documents.all()},
    )


def _intervention_formulaire(request, instance, titre, retour):
    initial = {}
    if not instance.pk:
        if request.GET.get("engin"):
            initial["engin"] = request.GET["engin"]
        if request.GET.get("plan"):
            plan = PlanEntretien.objects.filter(pk=request.GET["plan"]).select_related("engin").first()
            if plan:
                initial.update({"engin": plan.engin_id, "plans": [plan.pk], "titre": plan.libelle,
                                "type": Intervention.Type.ENTRETIEN})
        if request.GET.get("type") in Intervention.Type.values:
            initial["type"] = request.GET["type"]
        if request.GET.get("location"):
            loc = Location.objects.filter(pk=request.GET["location"]).first()
            if loc:
                initial.update({"engin": loc.engin_id, "location": loc.pk, "lieu": str(loc.chantier or "")})
    ancien_statut = instance.statut if instance.pk else None
    form = InterventionForm(request.POST or None, instance=instance, initial=initial)
    pieces = PieceFormSet(request.POST or None, instance=instance, prefix="pieces")
    if request.method == "POST" and form.is_valid() and pieces.is_valid():
        with transaction.atomic():
            intervention = form.save(commit=False)
            if not intervention.pk:
                intervention.cree_par = request.user
            intervention.save()
            form.save_m2m()
            pieces.instance = intervention
            pieces.save()
            if intervention.statut == Intervention.Statut.TERMINEE and ancien_statut != Intervention.Statut.TERMINEE:
                if not intervention.date_fin:
                    intervention.date_fin = aujourdhui()
                services.terminer_intervention(intervention, request.user)
            else:
                services.actualiser_statut(intervention.engin)
        messages.success(request, f"Intervention {intervention.numero} enregistrée.")
        return redirect(intervention)
    return render(
        request,
        "parc/intervention_formulaire.html",
        {"form": form, "pieces": pieces, "titre": titre, "retour": retour},
    )


@permission("parc.add_intervention")
def intervention_creer(request):
    return _intervention_formulaire(request, Intervention(), "Nouvelle intervention", reverse("intervention_liste"))


@permission("parc.change_intervention")
def intervention_modifier(request, pk):
    intervention = get_object_or_404(Intervention, pk=pk)
    return _intervention_formulaire(
        request, intervention, f"Modifier {intervention.numero}", intervention.get_absolute_url()
    )


@require_POST
@permission("parc.change_intervention")
def intervention_demarrer(request, pk):
    intervention = get_object_or_404(Intervention, pk=pk, statut=Intervention.Statut.PLANIFIEE)
    intervention.statut = Intervention.Statut.EN_COURS
    intervention.date_debut = intervention.date_debut or aujourdhui()
    intervention.save()
    services.actualiser_statut(intervention.engin)
    messages.success(request, "Intervention démarrée.")
    return redirect(intervention)


@permission("parc.change_intervention")
def intervention_terminer(request, pk):
    intervention = get_object_or_404(
        Intervention.objects.select_related("engin"), pk=pk,
        statut__in=[Intervention.Statut.PLANIFIEE, Intervention.Statut.EN_COURS],
    )
    form = TerminerInterventionForm(request.POST or None, instance=intervention)
    if request.method == "POST" and form.is_valid():
        services.terminer_intervention(form.save(commit=False), request.user)
        messages.success(request, "Intervention terminée. Les échéances d'entretien ont été mises à jour.")
        return redirect(intervention)
    return formulaire(
        request, form, f"Terminer {intervention.numero}", intervention.get_absolute_url(),
        sous_titre=f"{intervention.engin} – {intervention.titre}. Ajoutez les pièces via « Modifier » si besoin.",
    )


@require_POST
@permission("parc.change_intervention")
def intervention_annuler(request, pk):
    intervention = get_object_or_404(Intervention, pk=pk)
    if intervention.statut == Intervention.Statut.TERMINEE:
        messages.error(request, "Une intervention terminée ne peut pas être annulée.")
    else:
        intervention.statut = Intervention.Statut.ANNULEE
        intervention.save()
        services.actualiser_statut(intervention.engin)
        messages.success(request, "Intervention annulée.")
    return redirect(intervention)


@permission("parc.delete_intervention")
def intervention_supprimer(request, pk):
    intervention = get_object_or_404(Intervention, pk=pk)
    engin = intervention.engin
    if request.method == "POST":
        intervention.delete()
        services.actualiser_statut(engin)
        messages.success(request, "Intervention supprimée.")
        return redirect("intervention_liste")
    return confirmer_suppression(request, intervention, intervention.get_absolute_url(), reverse("intervention_liste"))


@login_required
def intervention_imprimer(request, pk):
    intervention = get_object_or_404(
        Intervention.objects.select_related("engin").prefetch_related("pieces", "plans"), pk=pk
    )
    return render(request, "parc/intervention_imprimer.html", {"i": intervention})


# --------------------------------------------------------------------------- #
# Locations
# --------------------------------------------------------------------------- #
@permission("parc.view_location")
def location_liste(request):
    locations = Location.objects.select_related("engin", "client", "chantier")
    q = request.GET.get("q", "").strip()
    if q:
        locations = locations.filter(
            Q(numero__icontains=q) | Q(client__nom__icontains=q) | Q(engin__code__icontains=q)
            | Q(chantier__nom__icontains=q) | Q(chauffeur__icontains=q)
        )
    statut = request.GET.get("statut", "")
    if statut == "actives":
        locations = locations.filter(statut__in=Location.ACTIVES)
    elif statut == "retard":
        locations = locations.filter(statut=Location.Statut.EN_COURS, date_fin_prevue__lt=aujourdhui())
    elif statut:
        locations = locations.filter(statut=statut)
    if request.GET.get("client"):
        locations = locations.filter(client_id=request.GET["client"])
    if request.GET.get("engin"):
        locations = locations.filter(engin_id=request.GET["engin"])
    du, au = date_param(request.GET.get("du"), None), date_param(request.GET.get("au"), None)
    if du:
        locations = locations.filter(Q(date_retour__gte=du) | Q(date_retour__isnull=True, date_fin_prevue__gte=du))
    if au:
        locations = locations.filter(date_debut__lte=au)
    if request.GET.get("impayes"):
        ids = [l.pk for l in locations.exclude(statut=Location.Statut.ANNULEE) if l.reste_a_payer > 0]
        locations = locations.filter(pk__in=ids)
    return render(
        request,
        "parc/location_liste.html",
        {"page": paginer(request, locations), "statuts": Location.Statut.choices, "statut": statut, "q": q},
    )


@permission("parc.view_location")
def location_detail(request, pk):
    location = get_object_or_404(
        Location.objects.select_related("engin", "client", "chantier", "cree_par"), pk=pk
    )
    return render(
        request,
        "parc/location_detail.html",
        {
            "l": location,
            "documents": location.documents.all(),
            "interventions": location.interventions.all(),
            "pleins": location.pleins.all(),
        },
    )


@permission("parc.add_location")
def location_creer(request):
    initial = {}
    for cle, champ in (("engin", "engin"), ("client", "client"), ("chantier", "chantier")):
        if request.GET.get(cle):
            initial[champ] = request.GET[cle]
    if request.GET.get("debut"):
        initial["date_debut"] = date_param(request.GET["debut"], aujourdhui())
    form = LocationForm(request.POST or None, initial=initial)
    if request.method == "POST" and form.is_valid():
        location = form.save(commit=False)
        location.cree_par = request.user
        location.save()
        messages.success(request, f"Location {location.numero} enregistrée (réservée).")
        return redirect(location)
    return render(request, "parc/location_formulaire.html", {"form": form, "titre": "Nouvelle location", "retour": reverse("location_liste")})


@permission("parc.change_location")
def location_modifier(request, pk):
    location = get_object_or_404(Location, pk=pk)
    form = LocationForm(request.POST or None, instance=location)
    if request.method == "POST" and form.is_valid():
        form.save()
        services.actualiser_statut(location.engin)
        messages.success(request, "Location enregistrée.")
        return redirect(location)
    return render(
        request, "parc/location_formulaire.html",
        {"form": form, "titre": f"Modifier {location.numero}", "retour": location.get_absolute_url()},
    )


@permission("parc.change_location")
def location_depart(request, pk):
    location = get_object_or_404(Location.objects.select_related("engin"), pk=pk, statut=Location.Statut.RESERVEE)
    form = LocationDepartForm(request.POST or None, instance=location)
    if request.method == "POST" and form.is_valid():
        location = form.save(commit=False)
        try:
            location.full_clean()
        except Exception as erreur:  # chevauchement après changement de date, engin hors service…
            messages.error(request, " ".join(sum(getattr(erreur, "message_dict", {"": [str(erreur)]}).values(), [])))
        else:
            if location.engin.statut in (Engin.Statut.EN_LOCATION, Engin.Statut.EN_PANNE, Engin.Statut.EN_ENTRETIEN):
                messages.warning(request, f"Attention : l'engin était marqué « {location.engin.get_statut_display()} ».")
            services.demarrer_location(location, request.user)
            messages.success(request, "Sortie enregistrée : la location est en cours.")
            return redirect(location)
    return formulaire(
        request, form, f"Sortie de l'engin – {location.numero}", location.get_absolute_url(),
        sous_titre=f"{location.engin} → {location.client}. Ajoutez ensuite les photos de l'état des lieux.",
    )


@permission("parc.change_location")
def location_retour(request, pk):
    location = get_object_or_404(Location.objects.select_related("engin"), pk=pk, statut=Location.Statut.EN_COURS)
    form = LocationRetourForm(request.POST or None, instance=location)
    if request.method == "POST" and form.is_valid():
        location = form.save(commit=False)
        services.cloturer_location(location, request.user)
        messages.success(
            request,
            f"Retour enregistré. Montant total : {location.montant_ttc:,} FCFA TTC.".replace(",", " "),
        )
        return redirect(location)
    return formulaire(
        request, form, f"Retour de l'engin – {location.numero}", location.get_absolute_url(),
        sous_titre=f"{location.engin} – compteur au départ : {location.heures_depart or '—'} h",
    )


@require_POST
@permission("parc.change_location")
def location_annuler(request, pk):
    location = get_object_or_404(Location, pk=pk, statut=Location.Statut.RESERVEE)
    location.statut = Location.Statut.ANNULEE
    location.save()
    messages.success(request, "Réservation annulée.")
    return redirect(location)


@permission("parc.delete_location")
def location_supprimer(request, pk):
    location = get_object_or_404(Location, pk=pk)
    engin = location.engin
    if request.method == "POST":
        location.delete()
        services.actualiser_statut(engin)
        messages.success(request, "Location supprimée.")
        return redirect("location_liste")
    return confirmer_suppression(request, location, location.get_absolute_url(), reverse("location_liste"))


@permission("parc.view_location")
def location_imprimer(request, pk):
    location = get_object_or_404(Location.objects.select_related("engin", "client", "chantier"), pk=pk)
    return render(request, "parc/location_imprimer.html", {"l": location})


# --------------------------------------------------------------------------- #
# Clients et chantiers
# --------------------------------------------------------------------------- #
@permission("parc.view_location")
def client_liste(request):
    clients = Client.objects.annotate(
        nb_locations=Count("locations", distinct=True),
        nb_en_cours=Count("locations", filter=Q(locations__statut=Location.Statut.EN_COURS), distinct=True),
    ).order_by("nom")
    q = request.GET.get("q", "").strip()
    if q:
        clients = clients.filter(
            Q(nom__icontains=q) | Q(contact__icontains=q) | Q(telephone__icontains=q) | Q(ville__icontains=q)
        )
    return render(request, "parc/client_liste.html", {"page": paginer(request, clients), "q": q})


@permission("parc.view_location")
def client_detail(request, pk):
    client = get_object_or_404(Client, pk=pk)
    locations = list(client.locations.select_related("engin", "chantier"))
    valides = [l for l in locations if l.statut != Location.Statut.ANNULEE]
    return render(
        request,
        "parc/client_detail.html",
        {
            "client": client,
            "locations": locations,
            "chantiers": client.chantiers.all(),
            "total_ttc": sum(l.montant_ttc for l in valides),
            "total_paye": sum(l.montant_paye for l in valides),
            "reste": sum(l.reste_a_payer for l in valides),
        },
    )


@permission("parc.add_client")
def client_creer(request):
    form = ClientForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        client = form.save()
        messages.success(request, "Client créé.")
        return redirect(client)
    return formulaire(request, form, "Nouveau client", reverse("client_liste"))


@permission("parc.change_client")
def client_modifier(request, pk):
    client = get_object_or_404(Client, pk=pk)
    form = ClientForm(request.POST or None, instance=client)
    if request.method == "POST" and form.is_valid():
        form.save()
        messages.success(request, "Client enregistré.")
        return redirect(client)
    return formulaire(request, form, f"Modifier {client.nom}", client.get_absolute_url())


@permission("parc.delete_client")
def client_supprimer(request, pk):
    client = get_object_or_404(Client, pk=pk)
    return confirmer_suppression(request, client, client.get_absolute_url(), reverse("client_liste"))


@permission("parc.add_chantier")
def chantier_creer(request):
    form = ChantierForm(request.POST or None, initial={"client": request.GET.get("client")})
    if request.method == "POST" and form.is_valid():
        chantier = form.save()
        messages.success(request, "Chantier ajouté.")
        return redirect(chantier.client)
    retour = reverse("client_detail", args=[request.GET["client"]]) if request.GET.get("client") else reverse("client_liste")
    return formulaire(request, form, "Nouveau chantier", retour)


@permission("parc.change_chantier")
def chantier_modifier(request, pk):
    chantier = get_object_or_404(Chantier, pk=pk)
    form = ChantierForm(request.POST or None, instance=chantier)
    if request.method == "POST" and form.is_valid():
        form.save()
        messages.success(request, "Chantier enregistré.")
        return redirect(chantier.client)
    return formulaire(request, form, f"Chantier {chantier.nom}", chantier.client.get_absolute_url())


# --------------------------------------------------------------------------- #
# Carburant
# --------------------------------------------------------------------------- #
@login_required
def carburant_liste(request):
    pleins = Carburant.objects.select_related("engin", "location")
    if request.GET.get("engin"):
        pleins = pleins.filter(engin_id=request.GET["engin"])
    du, au = date_param(request.GET.get("du"), None), date_param(request.GET.get("au"), None)
    if du:
        pleins = pleins.filter(date__gte=du)
    if au:
        pleins = pleins.filter(date__lte=au)
    totaux = pleins.aggregate(litres=Sum("litres"))
    montant = sum(p.montant for p in pleins)
    return render(
        request,
        "parc/carburant_liste.html",
        {"page": paginer(request, pleins), "engins": Engin.objects.all(), "litres": totaux["litres"] or 0, "montant": montant},
    )


@permission("parc.add_carburant")
def carburant_creer(request):
    form = CarburantForm(request.POST or None, initial={"engin": request.GET.get("engin")})
    if request.method == "POST" and form.is_valid():
        with transaction.atomic():
            plein = form.save(commit=False)
            plein.cree_par = request.user
            plein.save()
            if plein.compteur_heures is not None:
                services.enregistrer_releve(
                    plein.engin, plein.date, plein.compteur_heures, ReleveHeures.Source.CARBURANT,
                    f"Plein de {plein.litres} L", request.user,
                )
        messages.success(request, "Plein enregistré.")
        if request.GET.get("retour") == "terrain":
            return redirect(f"{reverse('terrain')}?engin={plein.engin_id}")
        return redirect("carburant_liste")
    return formulaire(request, form, "Nouveau plein de carburant", reverse("carburant_liste"))


@permission("parc.change_carburant")
def carburant_modifier(request, pk):
    plein = get_object_or_404(Carburant, pk=pk)
    form = CarburantForm(request.POST or None, instance=plein)
    if request.method == "POST" and form.is_valid():
        form.save()
        messages.success(request, "Plein enregistré.")
        return redirect("carburant_liste")
    return formulaire(request, form, "Modifier le plein", reverse("carburant_liste"))


@permission("parc.delete_carburant")
def carburant_supprimer(request, pk):
    plein = get_object_or_404(Carburant, pk=pk)
    return confirmer_suppression(request, plein, reverse("carburant_liste"), reverse("carburant_liste"))


# --------------------------------------------------------------------------- #
# Documents et fichiers
# --------------------------------------------------------------------------- #
PARENTS = {"engin": Engin, "location": Location, "intervention": Intervention}


@permission("parc.add_document")
def document_ajouter(request, parent, pk):
    if parent not in PARENTS:
        raise Http404
    objet = get_object_or_404(PARENTS[parent], pk=pk)
    retour = objet.get_absolute_url() + ("?onglet=documents" if parent == "engin" else "")
    form = DocumentForm(request.POST or None, request.FILES or None, initial={"type": request.GET.get("type")})
    if request.method == "POST" and form.is_valid():
        document = form.save(commit=False)
        setattr(document, parent, objet)
        document.cree_par = request.user
        document.save()
        messages.success(request, "Document ajouté.")
        return redirect(retour)
    return formulaire(
        request, form, f"Ajouter un document ou une photo – {objet}", retour, multipart=True,
        sous_titre="Sur téléphone, vous pouvez prendre la photo directement.",
    )


@permission("parc.delete_document")
def document_supprimer(request, pk):
    document = get_object_or_404(Document, pk=pk)
    retour = document.parent.get_absolute_url() if document.parent else reverse("tableau_de_bord")
    if request.method == "POST":
        document.fichier.delete(save=False)
    return confirmer_suppression(request, document, retour, retour)


@login_required
def fichier(request, chemin):
    """Les fichiers joints ne sont accessibles qu'aux utilisateurs connectés."""
    return serve(request, chemin, document_root=settings.MEDIA_ROOT)


# --------------------------------------------------------------------------- #
# Exports Excel
# --------------------------------------------------------------------------- #
@permission("parc.view_location")
def exports(request):
    jour = aujourdhui()
    if "date_debut" in request.GET:
        form = ExportForm(request.GET)
        if form.is_valid():
            d = form.cleaned_data
            fichier_xlsx = generer_classeur(d["date_debut"], d["date_fin"], d["feuilles"], d["engins"], d["client"])
            nom = f"export-parc_{d['date_debut']:%Y-%m-%d}_au_{d['date_fin']:%Y-%m-%d}.xlsx"
            return FileResponse(
                fichier_xlsx, as_attachment=True, filename=nom,
                # Indiqué explicitement : Windows ne connaît pas toujours le type .xlsx.
                content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            )
    else:
        form = ExportForm(initial={"date_debut": debut_du_mois(jour), "date_fin": jour})
    raccourcis = []
    debut_annee = jour.replace(month=1, day=1)
    mois_prec_fin = debut_du_mois(jour) - timedelta(days=1)
    for libelle, d1, d2 in (
        ("Ce mois-ci", debut_du_mois(jour), jour),
        ("Mois dernier", mois_prec_fin.replace(day=1), mois_prec_fin),
        ("30 derniers jours", jour - timedelta(days=29), jour),
        ("Trimestre en cours", date(jour.year, 3 * ((jour.month - 1) // 3) + 1, 1), jour),
        ("Depuis le 1er janvier", debut_annee, jour),
        ("Année dernière", date(jour.year - 1, 1, 1), date(jour.year - 1, 12, 31)),
    ):
        raccourcis.append((libelle, d1.isoformat(), d2.isoformat()))
    return render(request, "parc/exports.html", {"form": form, "raccourcis": raccourcis})


# --------------------------------------------------------------------------- #
# Paramètres
# --------------------------------------------------------------------------- #
@permission("parc.change_parametres")
def parametres(request):
    p = Parametres.charger()
    form = ParametresForm(request.POST or None, instance=p)
    if request.method == "POST" and form.is_valid():
        form.save()
        messages.success(request, "Paramètres enregistrés.")
        return redirect("parametres")
    return render(
        request,
        "parc/parametres.html",
        {
            "form": form,
            "categories": Categorie.objects.annotate(nb=Count("engins")),
            "modeles": ModeleEntretien.objects.select_related("categorie"),
            "sauvegardes": sorted(settings.SAUVEGARDES_DIR.glob("*.zip"), reverse=True)[:10]
            if settings.SAUVEGARDES_DIR.exists() else [],
        },
    )


@permission("parc.add_categorie")
def categorie_creer(request):
    form = CategorieForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        form.save()
        messages.success(request, "Catégorie ajoutée.")
        return redirect("parametres")
    return formulaire(request, form, "Nouvelle catégorie d'engins", reverse("parametres"))


@permission("parc.change_categorie")
def categorie_modifier(request, pk):
    categorie = get_object_or_404(Categorie, pk=pk)
    form = CategorieForm(request.POST or None, instance=categorie)
    if request.method == "POST" and form.is_valid():
        form.save()
        messages.success(request, "Catégorie enregistrée.")
        return redirect("parametres")
    return formulaire(request, form, f"Catégorie {categorie.nom}", reverse("parametres"))


@permission("parc.delete_categorie")
def categorie_supprimer(request, pk):
    categorie = get_object_or_404(Categorie, pk=pk)
    return confirmer_suppression(request, categorie, reverse("parametres"), reverse("parametres"))


@permission("parc.add_modeleentretien")
def modele_creer(request):
    form = ModeleEntretienForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        form.save()
        messages.success(request, "Modèle d'entretien ajouté.")
        return redirect("parametres")
    return formulaire(
        request, form, "Nouveau modèle d'entretien", reverse("parametres"),
        sous_titre="Il sera proposé automatiquement à chaque nouvel engin de la catégorie.",
    )


@permission("parc.change_modeleentretien")
def modele_modifier(request, pk):
    modele = get_object_or_404(ModeleEntretien, pk=pk)
    form = ModeleEntretienForm(request.POST or None, instance=modele)
    if request.method == "POST" and form.is_valid():
        form.save()
        messages.success(request, "Modèle d'entretien enregistré.")
        return redirect("parametres")
    return formulaire(request, form, f"Modèle : {modele.libelle}", reverse("parametres"))


@permission("parc.delete_modeleentretien")
def modele_supprimer(request, pk):
    modele = get_object_or_404(ModeleEntretien, pk=pk)
    return confirmer_suppression(request, modele, reverse("parametres"), reverse("parametres"))


@login_required
def sauvegarde_telecharger(request):
    if not request.user.is_superuser:
        raise PermissionDenied
    chemin = creer_sauvegarde()
    return FileResponse(open(chemin, "rb"), as_attachment=True, filename=chemin.name, content_type="application/zip")


# --------------------------------------------------------------------------- #
# Téléphones : connexion par QR code et mode terrain
# --------------------------------------------------------------------------- #
@login_required
def connecter_telephone(request):
    import segno
    from django.utils.safestring import mark_safe

    hote_actuel, _, port = request.get_host().partition(":")
    port = port or request.get_port()  # le port réellement utilisé par le navigateur
    suffixe = "" if str(port) == "80" else f":{port}"
    hotes = []
    if hote_actuel not in ("localhost", "127.0.0.1"):
        hotes.append(hote_actuel)
    hotes += [ip for ip in adresses_locales() if ip not in hotes]
    adresses = []
    for hote in hotes:
        url = f"http://{hote}{suffixe}/terrain/"
        qr = segno.make(url, error="m").svg_inline(scale=7, dark="#1f3a5f", border=2)
        adresses.append({"url": url, "qr": mark_safe(qr)})
    return render(request, "parc/connecter_telephone.html", {"adresses": adresses})


@login_required
def terrain(request):
    engin = None
    if request.GET.get("engin"):
        engin = Engin.objects.select_related("categorie").filter(pk=request.GET["engin"]).first()
    contexte = {"engin": engin}
    if engin:
        p = Parametres.charger()
        contexte.update({
            "location_en_cours": engin.location_en_cours(),
            "plans": [pl for pl in services.plans_avec_etat(engin.plans.filter(actif=True), p)
                      if pl.etat_calcule != PlanEntretien.Etat.OK][:5],
            "interventions": engin.interventions.filter(
                statut__in=[Intervention.Statut.PLANIFIEE, Intervention.Statut.EN_COURS]
            )[:5],
        })
    else:
        engins = Engin.objects.filter(hors_service=False).select_related("categorie")
        q = request.GET.get("q", "").strip()
        if q:
            engins = engins.filter(
                Q(code__icontains=q) | Q(marque__icontains=q) | Q(modele__icontains=q) | Q(numero_serie__icontains=q)
            )
        contexte.update({"engins": engins[:200], "q": q})
    return render(request, "parc/terrain.html", contexte)


@permission("parc.add_intervention")
def terrain_panne(request):
    form = PanneRapideForm(request.POST or None, request.FILES or None, initial={"engin": request.GET.get("engin")})
    if request.method == "POST" and form.is_valid():
        d = form.cleaned_data
        engin = d["engin"]
        location = engin.location_en_cours()
        with transaction.atomic():
            intervention = Intervention.objects.create(
                engin=engin, type=Intervention.Type.PANNE, titre=d["titre"], description=d["description"],
                statut=Intervention.Statut.EN_COURS if d["immobilise"] else Intervention.Statut.PLANIFIEE,
                immobilise=d["immobilise"], date_prevue=aujourdhui(),
                date_debut=aujourdhui() if d["immobilise"] else None, compteur_heures=d["compteur_heures"],
                location=location, lieu=str(location.chantier or location.client) if location else "",
                cree_par=request.user,
            )
            if d["compteur_heures"] is not None:
                services.enregistrer_releve(engin, aujourdhui(), d["compteur_heures"], ReleveHeures.Source.INTERVENTION,
                                            f"{intervention.numero} – panne signalée", request.user)
            if d["photo"]:
                Document.objects.create(titre=f"Panne : {d['titre']}"[:200], type=Document.Type.PHOTO, fichier=d["photo"],
                                        engin=engin, intervention=intervention, cree_par=request.user)
            services.actualiser_statut(engin)
        messages.success(request, f"Panne signalée ({intervention.numero}). L'atelier la voit tout de suite.")
        return redirect(f"{reverse('terrain')}?engin={engin.pk}")
    return render(request, "parc/terrain_formulaire.html", {"form": form, "titre": "Signaler une panne"})


@permission("parc.add_document")
def terrain_photo(request):
    form = PhotoRapideForm(request.POST or None, request.FILES or None, initial={"engin": request.GET.get("engin")})
    if request.method == "POST" and form.is_valid():
        d = form.cleaned_data
        engin = d["engin"]
        libelle = dict(PhotoRapideForm.TYPES)[d["type"]]
        Document.objects.create(
            titre=d["titre"] or f"{libelle} {aujourdhui():%d/%m/%Y}", type=d["type"], fichier=d["photo"], engin=engin,
            location=engin.location_en_cours(), cree_par=request.user,
        )
        messages.success(request, "Photo enregistrée sur le serveur.")
        return redirect(f"{reverse('terrain')}?engin={engin.pk}")
    return render(request, "parc/terrain_formulaire.html", {"form": form, "titre": "Ajouter une photo"})


def sante(request):
    """Vérification de l'hébergeur : le logiciel et la base répondent."""
    Parametres.charger()
    return HttpResponse("ok", content_type="text/plain")
