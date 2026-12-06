from django.contrib.auth import views as auth_views
from django.urls import path, re_path

from . import views
from .forms import ConnexionForm

urlpatterns = [
    path("", views.tableau_de_bord, name="tableau_de_bord"),
    path(
        "connexion/",
        auth_views.LoginView.as_view(template_name="parc/connexion.html", authentication_form=ConnexionForm),
        name="connexion",
    ),
    path("sante/", views.sante, name="sante"),
    path("deconnexion/", auth_views.LogoutView.as_view(), name="deconnexion"),
    path(
        "mot-de-passe/",
        auth_views.PasswordChangeView.as_view(template_name="parc/formulaire_mdp.html", success_url="/"),
        name="mot_de_passe",
    ),
    path("recherche/", views.recherche, name="recherche"),
    path("telephone/", views.connecter_telephone, name="connecter_telephone"),
    path("terrain/", views.terrain, name="terrain"),
    path("terrain/panne/", views.terrain_panne, name="terrain_panne"),
    path("terrain/photo/", views.terrain_photo, name="terrain_photo"),
    path("planning/", views.planning, name="planning"),
    path("historique/", views.historique, name="historique"),
    # Engins
    path("engins/", views.engin_liste, name="engin_liste"),
    path("engins/nouveau/", views.engin_creer, name="engin_creer"),
    path("engins/<int:pk>/", views.engin_detail, name="engin_detail"),
    path("engins/<int:pk>/modifier/", views.engin_modifier, name="engin_modifier"),
    path("engins/<int:pk>/supprimer/", views.engin_supprimer, name="engin_supprimer"),
    path("engins/<int:pk>/releve/", views.releve_ajouter, name="releve_ajouter"),
    path("releves/<int:pk>/supprimer/", views.releve_supprimer, name="releve_supprimer"),
    path("engins/<int:pk>/plans/nouveau/", views.plan_creer, name="plan_creer"),
    path("engins/<int:pk>/plans/modeles/", views.plan_appliquer_modeles, name="plan_appliquer_modeles"),
    path("plans/<int:pk>/modifier/", views.plan_modifier, name="plan_modifier"),
    path("plans/<int:pk>/supprimer/", views.plan_supprimer, name="plan_supprimer"),
    path("entretien/echeancier/", views.echeancier, name="echeancier"),
    # Interventions
    path("interventions/", views.intervention_liste, name="intervention_liste"),
    path("interventions/nouvelle/", views.intervention_creer, name="intervention_creer"),
    path("interventions/<int:pk>/", views.intervention_detail, name="intervention_detail"),
    path("interventions/<int:pk>/modifier/", views.intervention_modifier, name="intervention_modifier"),
    path("interventions/<int:pk>/demarrer/", views.intervention_demarrer, name="intervention_demarrer"),
    path("interventions/<int:pk>/terminer/", views.intervention_terminer, name="intervention_terminer"),
    path("interventions/<int:pk>/annuler/", views.intervention_annuler, name="intervention_annuler"),
    path("interventions/<int:pk>/supprimer/", views.intervention_supprimer, name="intervention_supprimer"),
    path("interventions/<int:pk>/imprimer/", views.intervention_imprimer, name="intervention_imprimer"),
    # Locations
    path("locations/", views.location_liste, name="location_liste"),
    path("locations/nouvelle/", views.location_creer, name="location_creer"),
    path("locations/<int:pk>/", views.location_detail, name="location_detail"),
    path("locations/<int:pk>/modifier/", views.location_modifier, name="location_modifier"),
    path("locations/<int:pk>/depart/", views.location_depart, name="location_depart"),
    path("locations/<int:pk>/retour/", views.location_retour, name="location_retour"),
    path("locations/<int:pk>/annuler/", views.location_annuler, name="location_annuler"),
    path("locations/<int:pk>/supprimer/", views.location_supprimer, name="location_supprimer"),
    path("locations/<int:pk>/imprimer/", views.location_imprimer, name="location_imprimer"),
    # Clients
    path("clients/", views.client_liste, name="client_liste"),
    path("clients/nouveau/", views.client_creer, name="client_creer"),
    path("clients/<int:pk>/", views.client_detail, name="client_detail"),
    path("clients/<int:pk>/modifier/", views.client_modifier, name="client_modifier"),
    path("clients/<int:pk>/supprimer/", views.client_supprimer, name="client_supprimer"),
    path("chantiers/nouveau/", views.chantier_creer, name="chantier_creer"),
    path("chantiers/<int:pk>/modifier/", views.chantier_modifier, name="chantier_modifier"),
    # Carburant
    path("carburant/", views.carburant_liste, name="carburant_liste"),
    path("carburant/nouveau/", views.carburant_creer, name="carburant_creer"),
    path("carburant/<int:pk>/modifier/", views.carburant_modifier, name="carburant_modifier"),
    path("carburant/<int:pk>/supprimer/", views.carburant_supprimer, name="carburant_supprimer"),
    # Documents
    path("documents/ajouter/<str:parent>/<int:pk>/", views.document_ajouter, name="document_ajouter"),
    path("documents/<int:pk>/supprimer/", views.document_supprimer, name="document_supprimer"),
    re_path(r"^fichiers/(?P<chemin>.+)$", views.fichier, name="fichier"),
    # Exports et paramètres
    path("exports/", views.exports, name="exports"),
    path("parametres/", views.parametres, name="parametres"),
    path("parametres/categories/nouvelle/", views.categorie_creer, name="categorie_creer"),
    path("parametres/categories/<int:pk>/", views.categorie_modifier, name="categorie_modifier"),
    path("parametres/categories/<int:pk>/supprimer/", views.categorie_supprimer, name="categorie_supprimer"),
    path("parametres/modeles/nouveau/", views.modele_creer, name="modele_creer"),
    path("parametres/modeles/<int:pk>/", views.modele_modifier, name="modele_modifier"),
    path("parametres/modeles/<int:pk>/supprimer/", views.modele_supprimer, name="modele_supprimer"),
    path("parametres/sauvegarde/", views.sauvegarde_telecharger, name="sauvegarde"),
]
