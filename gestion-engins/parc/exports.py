"""Export Excel des informations du parc sur une période choisie."""

from datetime import date
from decimal import Decimal
from io import BytesIO

from django.db.models import Q
from openpyxl import Workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter

from . import services
from .models import (
    Carburant,
    Client,
    Engin,
    Intervention,
    Location,
    Parametres,
    PlanEntretien,
    aujourdhui,
    ReleveHeures,
)

FCFA = '#,##0 "FCFA"'
ENTIER = "#,##0"
DECIMAL = "#,##0.0"
POURCENT = "0.0%"
DATE = "DD/MM/YYYY"

ENTETE_FOND = PatternFill("solid", fgColor="1F3A5F")
ENTETE_POLICE = Font(bold=True, color="FFFFFF")
TOTAL_FOND = PatternFill("solid", fgColor="FCE8B2")
TITRE_POLICE = Font(bold=True, size=14, color="1F3A5F")
BORDURE = Border(bottom=Side(style="thin", color="D0D7E2"))


class Feuille:
    """Petit utilitaire pour écrire un tableau propre dans une feuille."""

    def __init__(self, classeur, titre, sous_titre, colonnes):
        self.ws = classeur.create_sheet(titre[:31])
        self.colonnes = colonnes  # liste de (libellé, format, largeur)
        self.ws["A1"] = titre
        self.ws["A1"].font = TITRE_POLICE
        self.ws["A2"] = sous_titre
        self.ws["A2"].font = Font(italic=True, color="555555")
        self.ligne_entete = 4
        for i, (libelle, _fmt, largeur) in enumerate(colonnes, start=1):
            cellule = self.ws.cell(row=self.ligne_entete, column=i, value=libelle)
            cellule.fill = ENTETE_FOND
            cellule.font = ENTETE_POLICE
            cellule.alignment = Alignment(wrap_text=True, vertical="center")
            self.ws.column_dimensions[get_column_letter(i)].width = largeur
        self.ws.row_dimensions[self.ligne_entete].height = 32
        self.ligne = self.ligne_entete + 1

    def ajouter(self, valeurs):
        for i, valeur in enumerate(valeurs, start=1):
            if isinstance(valeur, Decimal):
                valeur = float(valeur)
            cellule = self.ws.cell(row=self.ligne, column=i, value=valeur)
            fmt = self.colonnes[i - 1][1]
            if fmt:
                cellule.number_format = fmt
            cellule.border = BORDURE
        self.ligne += 1

    def terminer(self, totaux: dict[int, str] | None = None):
        derniere = self.ligne - 1
        nb_col = len(self.colonnes)
        if derniere >= self.ligne_entete + 1:
            self.ws.auto_filter.ref = f"A{self.ligne_entete}:{get_column_letter(nb_col)}{derniere}"
            if totaux:
                self.ws.cell(row=self.ligne, column=1, value="TOTAL").font = Font(bold=True)
                for col in range(1, nb_col + 1):
                    self.ws.cell(row=self.ligne, column=col).fill = TOTAL_FOND
                for col, operation in totaux.items():
                    lettre = get_column_letter(col)
                    cellule = self.ws.cell(
                        row=self.ligne, column=col,
                        value=f"={operation}({lettre}{self.ligne_entete + 1}:{lettre}{derniere})",
                    )
                    cellule.font = Font(bold=True)
                    cellule.number_format = self.colonnes[col - 1][1] or ENTIER
        else:
            self.ws.cell(row=self.ligne, column=1, value="Aucune donnée sur cette période.").font = Font(
                italic=True, color="888888"
            )
        self.ws.freeze_panes = self.ws.cell(row=self.ligne_entete + 1, column=1)
        self.ws.sheet_view.zoomScale = 90
        self.ws.page_setup.orientation = "landscape"
        self.ws.page_setup.fitToWidth = 1
        self.ws.page_setup.fitToHeight = 0
        self.ws.sheet_properties.pageSetUpPr.fitToPage = True


def _periode(debut: date, fin: date) -> str:
    return f"Période du {debut:%d/%m/%Y} au {fin:%d/%m/%Y}"


def generer_classeur(debut: date, fin: date, feuilles, engins=None, client=None) -> BytesIO:
    parametres = Parametres.charger()
    jours_periode = (fin - debut).days + 1
    entete = f"{parametres.nom_entreprise} – {_periode(debut, fin)}"

    engins_qs = Engin.objects.select_related("categorie").order_by("code")
    if engins:
        engins_qs = engins_qs.filter(pk__in=[e.pk for e in engins])

    locations = (
        Location.objects.exclude(statut=Location.Statut.ANNULEE)
        .filter(engin__in=engins_qs, date_debut__lte=fin)
        .filter(Q(date_retour__gte=debut) | Q(date_retour__isnull=True, date_fin_prevue__gte=debut))
        .select_related("client", "chantier", "engin")
        .order_by("date_debut", "numero")
    )
    if client:
        locations = locations.filter(client=client)

    interventions = (
        Intervention.objects.exclude(statut=Intervention.Statut.ANNULEE)
        .filter(engin__in=engins_qs)
        .filter(
            Q(date_fin__range=(debut, fin))
            | Q(date_fin__isnull=True, date_debut__range=(debut, fin))
            | Q(date_fin__isnull=True, date_debut__isnull=True, date_prevue__range=(debut, fin))
        )
        .select_related("engin", "location__client")
        .prefetch_related("pieces", "plans")
        .order_by("date_prevue", "numero")
    )
    if client:
        interventions = interventions.filter(location__client=client)

    pleins = (
        Carburant.objects.filter(engin__in=engins_qs, date__range=(debut, fin))
        .select_related("engin", "location__client")
        .order_by("date", "pk")
    )
    if client:
        pleins = pleins.filter(location__client=client)

    classeur = Workbook()
    classeur.remove(classeur.active)

    # ------------------------------------------------------------------ #
    if "synthese" in feuilles:
        f = Feuille(
            classeur, "Synthèse par engin", entete,
            [
                ("Code", None, 12), ("Engin", None, 28), ("Catégorie", None, 18), ("Statut actuel", None, 14),
                ("Compteur actuel (h)", DECIMAL, 12), ("Heures travaillées (période)", DECIMAL, 13),
                ("Jours loués", ENTIER, 10), ("Taux d'utilisation", POURCENT, 11),
                ("CA location HT (prorata)", FCFA, 18), ("Coût entretien", FCFA, 16),
                ("Coût carburant (charge entreprise)", FCFA, 18), ("Marge brute", FCFA, 18),
                ("Jours d'immobilisation", ENTIER, 13), ("Nb interventions", ENTIER, 11),
            ],
        )
        for engin in engins_qs:
            locs = [l for l in locations if l.engin_id == engin.pk]
            jours_loues = 0
            ca = Decimal(0)
            for loc in locs:
                j = loc.jours_dans_periode(debut, fin)
                jours_loues += j
                ca += Decimal(loc.montant_ht) * j / loc.nb_jours
            jours_loues = min(jours_loues, jours_periode)
            inters = [i for i in interventions if i.engin_id == engin.pk]
            cout_entretien = sum(i.cout_total for i in inters)
            immobilisation = 0
            for i in inters:
                if i.immobilise and i.date_debut:
                    fin_i = min(i.date_fin or fin, fin)
                    immobilisation += max((fin_i - max(i.date_debut, debut)).days + 1, 0)
            cout_carburant = sum(p.montant for p in pleins if p.engin_id == engin.pk and not p.a_charge_client)
            releves = list(
                ReleveHeures.objects.filter(engin=engin, date__lte=fin).order_by("-date", "-heures").values_list(
                    "date", "heures"
                )
            )
            fin_h = releves[0][1] if releves else None
            avant = [h for d, h in releves if d < debut]
            debut_h = max(avant) if avant else (min(h for _d, h in releves) if releves else None)
            travaillees = (fin_h - debut_h) if fin_h is not None and debut_h is not None else 0
            f.ajouter([
                engin.code, f"{engin.marque} {engin.modele}", engin.categorie.nom, engin.get_statut_display(),
                engin.compteur_heures, travaillees, jours_loues, jours_loues / jours_periode,
                round(ca), cout_entretien, cout_carburant, round(ca) - cout_entretien - cout_carburant,
                min(immobilisation, jours_periode), len(inters),
            ])
        f.terminer({6: "SUM", 7: "SUM", 9: "SUM", 10: "SUM", 11: "SUM", 12: "SUM", 13: "SUM", 14: "SUM"})

    # ------------------------------------------------------------------ #
    if "locations" in feuilles:
        f = Feuille(
            classeur, "Locations", entete,
            [
                ("N°", None, 14), ("Statut", None, 11), ("Client", None, 26), ("Chantier", None, 22),
                ("Engin", None, 12), ("Désignation", None, 22), ("Début", DATE, 11), ("Fin prévue", DATE, 11),
                ("Retour", DATE, 11), ("Nb jours", ENTIER, 8), ("Jours dans la période", ENTIER, 10),
                ("Mode", None, 12), ("Qté facturée", DECIMAL, 9), ("Prix unitaire", FCFA, 14),
                ("Location", FCFA, 15), ("Chauffeur", FCFA, 13), ("Transport", FCFA, 13), ("Remise", FCFA, 12),
                ("Total HT", FCFA, 15), ("TVA", FCFA, 13), ("Total TTC", FCFA, 15), ("Payé", FCFA, 15),
                ("Reste à payer", FCFA, 15), ("Compteur départ", DECIMAL, 10), ("Compteur retour", DECIMAL, 10),
                ("Heures utilisées", DECIMAL, 10), ("Chauffeur", None, 16),
            ],
        )
        for l in locations:
            f.ajouter([
                l.numero, l.get_statut_display(), l.client.nom, str(l.chantier or ""), l.engin.code,
                f"{l.engin.marque} {l.engin.modele}", l.date_debut, l.date_fin_prevue, l.date_retour, l.nb_jours,
                l.jours_dans_periode(debut, fin), l.get_mode_tarif_display(), l.quantite_facturee, l.prix_unitaire,
                l.montant_location, l.montant_chauffeur, l.frais_transport, l.remise, l.montant_ht, l.montant_tva,
                l.montant_ttc, l.montant_paye, l.reste_a_payer, l.heures_depart, l.heures_retour,
                l.heures_utilisees, l.chauffeur,
            ])
        f.terminer({15: "SUM", 16: "SUM", 17: "SUM", 18: "SUM", 19: "SUM", 20: "SUM", 21: "SUM", 22: "SUM", 23: "SUM", 26: "SUM"})

    # ------------------------------------------------------------------ #
    if "interventions" in feuilles:
        f = Feuille(
            classeur, "Entretiens", entete,
            [
                ("N°", None, 14), ("Engin", None, 12), ("Désignation", None, 22), ("Type", None, 20),
                ("Objet", None, 30), ("Statut", None, 11), ("Date prévue", DATE, 11), ("Début", DATE, 11),
                ("Fin", DATE, 11), ("Compteur (h)", DECIMAL, 10), ("Jours d'immobilisation", ENTIER, 12),
                ("Mécanicien / prestataire", None, 20), ("Externe", None, 8), ("Opérations du plan", None, 30),
                ("Travaux réalisés", None, 40), ("Pièces", FCFA, 14), ("Main-d'œuvre", FCFA, 14),
                ("Prestataire", FCFA, 14), ("Autres frais", FCFA, 13), ("Coût total", FCFA, 15),
            ],
        )
        for i in interventions:
            f.ajouter([
                i.numero, i.engin.code, f"{i.engin.marque} {i.engin.modele}", i.get_type_display(), i.titre,
                i.get_statut_display(), i.date_prevue, i.date_debut, i.date_fin, i.compteur_heures,
                i.jours_immobilisation, i.intervenant, "Oui" if i.externe else "Non",
                ", ".join(p.libelle for p in i.plans.all()), i.travaux, i.cout_pieces, i.cout_main_oeuvre,
                i.cout_prestataire, i.autres_frais, i.cout_total,
            ])
        f.terminer({11: "SUM", 16: "SUM", 17: "SUM", 18: "SUM", 19: "SUM", 20: "SUM"})

    # ------------------------------------------------------------------ #
    if "pieces" in feuilles:
        f = Feuille(
            classeur, "Pièces utilisées", entete,
            [
                ("Date", DATE, 11), ("Intervention", None, 14), ("Engin", None, 12), ("Référence", None, 16),
                ("Désignation", None, 34), ("Quantité", DECIMAL, 9), ("Prix unitaire", FCFA, 14), ("Montant", FCFA, 15),
            ],
        )
        for i in interventions:
            for p in i.pieces.all():
                f.ajouter([
                    i.date_reference, i.numero, i.engin.code, p.reference, p.designation, p.quantite,
                    p.prix_unitaire, p.montant,
                ])
        f.terminer({6: "SUM", 8: "SUM"})

    # ------------------------------------------------------------------ #
    if "carburant" in feuilles:
        f = Feuille(
            classeur, "Carburant", entete,
            [
                ("Date", DATE, 11), ("Engin", None, 12), ("Désignation", None, 22), ("Litres", DECIMAL, 10),
                ("Prix du litre", FCFA, 12), ("Montant", FCFA, 15), ("Compteur (h)", DECIMAL, 10),
                ("Station / fournisseur", None, 20), ("Location", None, 14), ("Client", None, 22),
                ("À la charge du client", None, 10), ("Notes", None, 30),
            ],
        )
        for p in pleins:
            f.ajouter([
                p.date, p.engin.code, f"{p.engin.marque} {p.engin.modele}", p.litres, p.prix_litre, p.montant,
                p.compteur_heures, p.fournisseur, p.location.numero if p.location else "",
                p.location.client.nom if p.location else "", "Oui" if p.a_charge_client else "Non", p.notes,
            ])
        f.terminer({4: "SUM", 6: "SUM"})

    # ------------------------------------------------------------------ #
    if "releves" in feuilles:
        f = Feuille(
            classeur, "Relevés d'heures", entete,
            [("Date", DATE, 11), ("Engin", None, 12), ("Désignation", None, 24), ("Compteur (h)", DECIMAL, 12),
             ("Origine", None, 20), ("Commentaire", None, 40), ("Saisi par", None, 16)],
        )
        for r in (
            ReleveHeures.objects.filter(engin__in=engins_qs, date__range=(debut, fin))
            .select_related("engin", "cree_par").order_by("engin__code", "date", "heures")
        ):
            f.ajouter([
                r.date, r.engin.code, f"{r.engin.marque} {r.engin.modele}", r.heures, r.get_source_display(),
                r.commentaire, r.cree_par.get_username() if r.cree_par else "",
            ])
        f.terminer()

    # ------------------------------------------------------------------ #
    if "echeancier" in feuilles:
        f = Feuille(
            classeur, "Échéancier entretien", f"{parametres.nom_entreprise} – situation au {aujourdhui():%d/%m/%Y}",
            [
                ("Engin", None, 12), ("Désignation", None, 24), ("Opération", None, 34), ("Périodicité", None, 14),
                ("Compteur actuel (h)", DECIMAL, 12), ("Dernière fois (h)", DECIMAL, 12), ("Dernière fois (date)", DATE, 12),
                ("Prochaine échéance (h)", DECIMAL, 12), ("Heures restantes", DECIMAL, 11),
                ("Prochaine échéance (date)", DATE, 12), ("Jours restants", ENTIER, 10), ("État", None, 12),
            ],
        )
        plans = services.plans_avec_etat(
            PlanEntretien.objects.filter(engin__in=engins_qs.filter(hors_service=False), actif=True).select_related("engin"),
            parametres,
        )
        for p in plans:
            f.ajouter([
                p.engin.code, f"{p.engin.marque} {p.engin.modele}", p.libelle, p.periodicite, p.engin.compteur_heures,
                p.derniere_heures, p.derniere_date, p.prochaine_heures, p.heures_restantes, p.prochaine_date,
                p.jours_restants, PlanEntretien.Etat(p.etat_calcule).label,
            ])
        f.terminer()

    # ------------------------------------------------------------------ #
    if "engins" in feuilles:
        f = Feuille(
            classeur, "Engins", f"{parametres.nom_entreprise} – parc au {aujourdhui():%d/%m/%Y}",
            [
                ("Code", None, 12), ("Catégorie", None, 18), ("Marque", None, 14), ("Modèle", None, 14),
                ("N° de série", None, 18), ("Année", None, 7), ("Immatriculation", None, 14), ("Poids (t)", DECIMAL, 8),
                ("Compteur (h)", DECIMAL, 11), ("Statut", None, 13), ("Emplacement", None, 18),
                ("Date d'acquisition", DATE, 12), ("Valeur d'acquisition", FCFA, 16), ("Tarif heure", FCFA, 13),
                ("Tarif jour", FCFA, 13), ("Tarif semaine", FCFA, 14), ("Tarif mois", FCFA, 14),
            ],
        )
        for e in engins_qs:
            f.ajouter([
                e.code, e.categorie.nom, e.marque, e.modele, e.numero_serie, e.annee, e.immatriculation,
                e.poids_tonnes, e.compteur_heures, e.get_statut_display(), e.emplacement, e.date_acquisition,
                e.valeur_acquisition, e.tarif_heure, e.tarif_jour, e.tarif_semaine, e.tarif_mois,
            ])
        f.terminer({13: "SUM"})

    # ------------------------------------------------------------------ #
    if "clients" in feuilles:
        f = Feuille(
            classeur, "Clients", entete,
            [
                ("Client", None, 28), ("Type", None, 14), ("Contact", None, 18), ("Téléphone", None, 15),
                ("E-mail", None, 22), ("Ville", None, 14), ("NCC", None, 14), ("Locations (période)", ENTIER, 11),
                ("Total TTC (période)", FCFA, 16), ("Payé", FCFA, 15), ("Reste à payer", FCFA, 15),
            ],
        )
        clients = Client.objects.order_by("nom")
        if client:
            clients = clients.filter(pk=client.pk)
        for c in clients:
            locs = [l for l in locations if l.client_id == c.pk]
            f.ajouter([
                c.nom, c.get_type_display(), c.contact, c.telephone, c.email, c.ville, c.ncc, len(locs),
                sum(l.montant_ttc for l in locs), sum(l.montant_paye for l in locs), sum(l.reste_a_payer for l in locs),
            ])
        f.terminer({8: "SUM", 9: "SUM", 10: "SUM", 11: "SUM"})

    if not classeur.sheetnames:
        classeur.create_sheet("Vide")

    sortie = BytesIO()
    classeur.save(sortie)
    sortie.seek(0)
    return sortie
