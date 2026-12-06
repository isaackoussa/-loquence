from datetime import date

from django import forms
from django.contrib.auth.forms import AuthenticationForm
from django.core.cache import cache
from django.core.exceptions import ValidationError
from django.forms import inlineformset_factory

from . import services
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
    PieceUtilisee,
    PlanEntretien,
    ReleveHeures,
    aujourdhui,
)


class DateInput(forms.DateInput):
    input_type = "date"

    def __init__(self, **kwargs):
        super().__init__(format="%Y-%m-%d", **kwargs)


class FormulaireBase(forms.ModelForm):
    """Applique les widgets communs (dates natives, zones de texte compactes)."""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for champ in self.fields.values():
            if isinstance(champ, forms.DateField):
                champ.widget = DateInput()
            elif isinstance(champ.widget, forms.Textarea):
                champ.widget.attrs.setdefault("rows", 3)
            if isinstance(champ, forms.DecimalField):
                champ.widget.attrs.setdefault("step", "any")


class EnginForm(FormulaireBase):
    appliquer_modeles = forms.BooleanField(
        label="Créer automatiquement les plans d'entretien types",
        required=False,
        initial=True,
    )

    class Meta:
        model = Engin
        fields = [
            "code", "categorie", "marque", "modele", "numero_serie", "annee", "immatriculation",
            "poids_tonnes", "compteur_heures", "emplacement", "date_acquisition", "valeur_acquisition",
            "tarif_heure", "tarif_jour", "tarif_semaine", "tarif_mois", "hors_service", "photo", "notes",
        ]
        labels = {"compteur_heures": "Compteur horaire actuel (h)"}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        if self.instance.pk:
            # Le compteur évolue ensuite par les relevés d'heures (historique conservé).
            del self.fields["compteur_heures"]
            del self.fields["appliquer_modeles"]


class ReleveForm(FormulaireBase):
    class Meta:
        model = ReleveHeures
        fields = ["date", "heures", "commentaire"]

    def __init__(self, *args, engin=None, **kwargs):
        self.engin = engin
        super().__init__(*args, **kwargs)

    def clean(self):
        donnees = super().clean()
        erreur = services.verifier_releve(self.engin, donnees.get("date"), donnees.get("heures"))
        if erreur:
            self.add_error("heures", erreur)
        return donnees


class PlanEntretienForm(FormulaireBase):
    class Meta:
        model = PlanEntretien
        fields = ["libelle", "intervalle_heures", "intervalle_jours", "derniere_heures", "derniere_date", "actif", "notes"]


class ModeleEntretienForm(FormulaireBase):
    class Meta:
        model = ModeleEntretien
        fields = ["categorie", "libelle", "intervalle_heures", "intervalle_jours"]


class CategorieForm(FormulaireBase):
    class Meta:
        model = Categorie
        fields = ["nom", "description"]


class ClientForm(FormulaireBase):
    class Meta:
        model = Client
        fields = [
            "nom", "type", "contact", "telephone", "telephone2", "email", "ville", "adresse", "ncc", "rccm", "notes",
        ]


class ChantierForm(FormulaireBase):
    class Meta:
        model = Chantier
        fields = ["client", "nom", "ville", "adresse", "responsable", "telephone", "actif"]


class LocationForm(FormulaireBase):
    class Meta:
        model = Location
        fields = [
            "client", "chantier", "engin", "date_debut", "date_fin_prevue", "mode_tarif", "prix_unitaire",
            "avec_chauffeur", "chauffeur", "frais_chauffeur_jour", "frais_transport", "remise", "caution",
            "montant_paye", "soumis_tva", "taux_tva", "notes",
        ]

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["engin"].queryset = Engin.objects.filter(hors_service=False).select_related("categorie")
        self.fields["chantier"].queryset = Chantier.objects.select_related("client").filter(actif=True)
        if not self.instance.pk:
            self.fields["taux_tva"].initial = Parametres.charger().taux_tva
            self.fields["date_debut"].initial = aujourdhui()
        if self.instance.pk and self.instance.statut == Location.Statut.TERMINEE:
            self.fields["date_retour"] = forms.DateField(
                label="Date de retour effective", widget=DateInput(), initial=self.instance.date_retour
            )

    def clean(self):
        donnees = super().clean()
        chantier, client = donnees.get("chantier"), donnees.get("client")
        if chantier and client and chantier.client_id != client.pk:
            self.add_error("chantier", "Ce chantier appartient à un autre client.")
        return donnees

    def save(self, commit=True):
        if "date_retour" in self.cleaned_data:
            self.instance.date_retour = self.cleaned_data["date_retour"]
        return super().save(commit)


class LocationDepartForm(FormulaireBase):
    class Meta:
        model = Location
        fields = ["date_debut", "heures_depart", "carburant_depart", "chauffeur", "etat_depart"]
        labels = {"date_debut": "Date de sortie"}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["heures_depart"].required = True
        if self.instance.heures_depart is None:
            self.initial["heures_depart"] = self.instance.engin.compteur_heures
        self.initial.setdefault("date_debut", aujourdhui())
        self.fields["etat_depart"].widget.attrs["placeholder"] = (
            "Rayures, état des godets/chenilles, pneus, vitres, fuites éventuelles…"
        )

    def clean(self):
        donnees = super().clean()
        erreur = services.verifier_releve(self.instance.engin, donnees.get("date_debut"), donnees.get("heures_depart"))
        if erreur:
            self.add_error("heures_depart", erreur)
        if donnees.get("date_debut") and donnees["date_debut"] > self.instance.date_fin_prevue:
            self.add_error("date_debut", "La sortie ne peut pas être après la date de fin prévue.")
        return donnees


class LocationRetourForm(FormulaireBase):
    class Meta:
        model = Location
        fields = ["date_retour", "heures_retour", "carburant_retour", "etat_retour", "montant_paye"]

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["date_retour"].required = True
        self.fields["heures_retour"].required = True
        self.initial.setdefault("date_retour", aujourdhui())
        self.fields["etat_retour"].widget.attrs["placeholder"] = "Dommages constatés, pièces manquantes, propreté…"

    def clean(self):
        donnees = super().clean()
        erreur = services.verifier_releve(self.instance.engin, donnees.get("date_retour"), donnees.get("heures_retour"))
        if erreur:
            self.add_error("heures_retour", erreur)
        return donnees


class InterventionForm(FormulaireBase):
    class Meta:
        model = Intervention
        fields = [
            "engin", "type", "titre", "statut", "plans", "location", "date_prevue", "date_debut", "date_fin",
            "compteur_heures", "immobilise", "lieu", "intervenant", "externe", "description", "travaux",
            "cout_main_oeuvre", "cout_prestataire", "autres_frais",
        ]
        widgets = {"plans": forms.CheckboxSelectMultiple}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        engin_id = self.data.get("engin") or self.initial.get("engin") or self.instance.engin_id
        if isinstance(engin_id, Engin):
            engin_id = engin_id.pk
        self.fields["plans"].queryset = PlanEntretien.objects.filter(engin_id=engin_id or 0, actif=True)
        self.fields["plans"].help_text = (
            "Les opérations cochées seront remises à zéro quand l'intervention sera terminée."
            if engin_id
            else "Choisissez d'abord l'engin et enregistrez pour voir ses opérations d'entretien."
        )
        self.fields["location"].queryset = Location.objects.filter(engin_id=engin_id or 0).select_related("client")
        self.fields["location"].required = False
        if not self.instance.pk:
            self.fields["statut"].choices = [
                c for c in Intervention.Statut.choices if c[0] != Intervention.Statut.TERMINEE
            ]

    def clean(self):
        donnees = super().clean()
        statut = donnees.get("statut")
        if statut == Intervention.Statut.EN_COURS and not donnees.get("date_debut"):
            donnees["date_debut"] = aujourdhui()
            self.instance.date_debut = donnees["date_debut"]
        engin = donnees.get("engin")
        if engin and donnees.get("compteur_heures") is not None and statut != Intervention.Statut.TERMINEE:
            erreur = services.verifier_releve(
                engin, donnees.get("date_debut") or donnees.get("date_prevue") or aujourdhui(),
                donnees["compteur_heures"],
            )
            if erreur:
                self.add_error("compteur_heures", erreur)
        return donnees


class TerminerInterventionForm(FormulaireBase):
    class Meta:
        model = Intervention
        fields = ["date_fin", "compteur_heures", "travaux", "intervenant", "cout_main_oeuvre", "cout_prestataire", "autres_frais"]

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["date_fin"].required = True
        self.initial.setdefault("date_fin", aujourdhui())
        if self.instance.compteur_heures is None:
            self.initial["compteur_heures"] = self.instance.engin.compteur_heures

    def clean(self):
        donnees = super().clean()
        debut = self.instance.date_debut
        if debut and donnees.get("date_fin") and donnees["date_fin"] < debut:
            self.add_error("date_fin", "La date de fin doit être postérieure à la date de début.")
        erreur = services.verifier_releve(self.instance.engin, donnees.get("date_fin"), donnees.get("compteur_heures"))
        if erreur:
            self.add_error("compteur_heures", erreur)
        return donnees


PieceFormSet = inlineformset_factory(
    Intervention,
    PieceUtilisee,
    fields=["reference", "designation", "quantite", "prix_unitaire"],
    extra=3,
    can_delete=True,
    widgets={"quantite": forms.NumberInput(attrs={"step": "any"})},
)


class CarburantForm(FormulaireBase):
    class Meta:
        model = Carburant
        fields = ["engin", "date", "litres", "prix_litre", "compteur_heures", "fournisseur", "location", "a_charge_client", "notes"]

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["location"].queryset = Location.objects.filter(
            statut__in=[Location.Statut.EN_COURS, Location.Statut.TERMINEE]
        ).select_related("engin", "client")[:300]

    def clean(self):
        donnees = super().clean()
        engin, location = donnees.get("engin"), donnees.get("location")
        if location and engin and location.engin_id != engin.pk:
            self.add_error("location", "Cette location concerne un autre engin.")
        if engin and donnees.get("compteur_heures") is not None and not self.instance.pk:
            erreur = services.verifier_releve(engin, donnees.get("date"), donnees["compteur_heures"])
            if erreur:
                self.add_error("compteur_heures", erreur)
        return donnees


class DocumentForm(FormulaireBase):
    class Meta:
        model = Document
        fields = ["titre", "type", "fichier", "date_document", "date_expiration", "notes"]
        widgets = {"fichier": forms.ClearableFileInput(attrs={"data-reduire": "1"})}


class ParametresForm(FormulaireBase):
    class Meta:
        model = Parametres
        fields = "__all__"


class ExportForm(forms.Form):
    FEUILLES = [
        ("synthese", "Synthèse par engin (utilisation, chiffre d'affaires, coûts)"),
        ("locations", "Locations"),
        ("interventions", "Entretiens et interventions"),
        ("pieces", "Pièces utilisées"),
        ("carburant", "Carburant"),
        ("releves", "Relevés d'heures"),
        ("echeancier", "Échéancier d'entretien (situation actuelle)"),
        ("engins", "Liste des engins"),
        ("clients", "Clients (avec chiffre d'affaires de la période)"),
    ]
    date_debut = forms.DateField(label="Du", widget=DateInput())
    date_fin = forms.DateField(label="Au", widget=DateInput())
    feuilles = forms.MultipleChoiceField(
        label="Informations à exporter",
        choices=FEUILLES,
        widget=forms.CheckboxSelectMultiple,
        initial=[c[0] for c in FEUILLES],
    )
    engins = forms.ModelMultipleChoiceField(
        label="Limiter à certains engins (facultatif)",
        queryset=Engin.objects.all(),
        required=False,
        widget=forms.SelectMultiple(attrs={"size": 6}),
    )
    client = forms.ModelChoiceField(label="Limiter à un client (facultatif)", queryset=Client.objects.all(), required=False)

    def clean(self):
        donnees = super().clean()
        debut, fin = donnees.get("date_debut"), donnees.get("date_fin")
        if debut and fin and fin < debut:
            self.add_error("date_fin", "La date de fin doit être postérieure à la date de début.")
        return donnees


def debut_du_mois(jour: date | None = None) -> date:
    jour = jour or aujourdhui()
    return jour.replace(day=1)


# --------------------------------------------------------------------------- #
# Mode terrain (téléphones)
# --------------------------------------------------------------------------- #
class PhotoInput(forms.ClearableFileInput):
    """Sur téléphone, ouvre directement l'appareil photo."""

    def __init__(self, **kwargs):
        super().__init__(attrs={"accept": "image/*", "capture": "environment", "data-reduire": "1"})


class PanneRapideForm(forms.Form):
    engin = forms.ModelChoiceField(label="Engin", queryset=Engin.objects.filter(hors_service=False))
    titre = forms.CharField(label="Que se passe-t-il ?", max_length=200,
                            widget=forms.TextInput(attrs={"placeholder": "Ex. : fuite hydraulique, ne démarre pas…"}))
    description = forms.CharField(label="Détails (facultatif)", required=False, widget=forms.Textarea(attrs={"rows": 3}))
    immobilise = forms.BooleanField(label="L'engin est arrêté (ne peut plus travailler)", required=False, initial=True)
    compteur_heures = forms.DecimalField(label="Compteur (h) (facultatif)", required=False, max_digits=10,
                                         decimal_places=1, widget=forms.NumberInput(attrs={"step": "any", "inputmode": "decimal"}))
    photo = forms.FileField(label="Photo (facultatif)", required=False, widget=PhotoInput())

    def clean(self):
        donnees = super().clean()
        engin = donnees.get("engin")
        if engin and donnees.get("compteur_heures") is not None:
            erreur = services.verifier_releve(engin, aujourdhui(), donnees["compteur_heures"])
            if erreur:
                self.add_error("compteur_heures", erreur)
        return donnees


class PhotoRapideForm(forms.Form):
    TYPES = [(Document.Type.PHOTO, "Photo"), (Document.Type.ETAT_DES_LIEUX, "État des lieux"),
             (Document.Type.CONTRAT, "Bon signé / document"), (Document.Type.FACTURE, "Facture / reçu")]
    engin = forms.ModelChoiceField(label="Engin", queryset=Engin.objects.all())
    type = forms.ChoiceField(label="Type", choices=TYPES)
    titre = forms.CharField(label="Légende", max_length=200, required=False,
                            widget=forms.TextInput(attrs={"placeholder": "Ex. : godet, chenille gauche…"}))
    photo = forms.FileField(label="Photo", widget=PhotoInput())


class ConnexionForm(AuthenticationForm):
    """Connexion avec blocage temporaire après plusieurs mots de passe faux."""

    MAX_PAR_POSTE = 5
    MAX_PAR_IDENTIFIANT = 20
    DUREE = 15 * 60

    def _cles(self):
        meta = self.request.META if self.request else {}
        ip = meta.get("HTTP_X_FORWARDED_FOR", "").split(",")[0].strip() or meta.get("REMOTE_ADDR", "")
        nom = (self.data.get("username") or "").strip().lower()
        return f"connexion:{ip}:{nom}", f"connexion:{nom}"

    def clean(self):
        cle_poste, cle_nom = self._cles()
        if cache.get(cle_poste, 0) >= self.MAX_PAR_POSTE or cache.get(cle_nom, 0) >= self.MAX_PAR_IDENTIFIANT:
            raise ValidationError(
                "Trop de tentatives de connexion. Attendez 15 minutes puis réessayez.", code="bloque"
            )
        try:
            return super().clean()
        except ValidationError:
            for cle in (cle_poste, cle_nom):
                cache.set(cle, cache.get(cle, 0) + 1, self.DUREE)
            raise
