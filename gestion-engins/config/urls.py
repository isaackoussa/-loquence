from django.conf import settings
from django.contrib import admin
from django.urls import include, path, re_path
from django.views.static import serve

admin.site.site_header = "Gestion du parc – administration"
admin.site.site_title = "Administration"
admin.site.index_title = "Utilisateurs et données"

urlpatterns = [
    path("admin/", admin.site.urls),
    # Fichiers statiques servis directement (serveur local, pas de serveur web séparé).
    re_path(r"^static/(?P<path>.*)$", serve, {"document_root": settings.STATIC_ROOT}),
    path("", include("parc.urls")),
]
