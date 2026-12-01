from django.contrib import admin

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
)


@admin.register(Engin)
class EnginAdmin(admin.ModelAdmin):
    list_display = ["code", "categorie", "marque", "modele", "numero_serie", "compteur_heures", "statut"]
    list_filter = ["statut", "categorie", "marque"]
    search_fields = ["code", "marque", "modele", "numero_serie"]


@admin.register(Location)
class LocationAdmin(admin.ModelAdmin):
    list_display = ["numero", "client", "engin", "date_debut", "date_fin_prevue", "date_retour", "statut"]
    list_filter = ["statut", "mode_tarif"]
    search_fields = ["numero", "client__nom", "engin__code"]


class PieceInline(admin.TabularInline):
    model = PieceUtilisee
    extra = 0


@admin.register(Intervention)
class InterventionAdmin(admin.ModelAdmin):
    list_display = ["numero", "engin", "type", "titre", "statut", "date_prevue", "date_fin"]
    list_filter = ["statut", "type"]
    search_fields = ["numero", "titre", "engin__code"]
    inlines = [PieceInline]


for modele in (Categorie, Client, Chantier, ModeleEntretien, PlanEntretien, ReleveHeures, Carburant, Document, Parametres):
    admin.site.register(modele)
