from decimal import Decimal

from django import template
from django.utils.html import format_html

register = template.Library()


def _milliers(valeur: int) -> str:
    return f"{valeur:,}".replace(",", " ")


@register.filter
def fcfa(valeur):
    """12500000 -> « 12 500 000 FCFA »."""
    if valeur in (None, ""):
        return "—"
    try:
        valeur = int(round(Decimal(valeur)))
    except Exception:
        return valeur
    return f"{_milliers(valeur)} FCFA"


@register.filter
def fcfa_court(valeur):
    """Version abrégée pour les indicateurs : 26 710 762 -> « 26,7 M FCFA »."""
    if valeur in (None, ""):
        return "—"
    valeur = int(round(Decimal(valeur)))
    for seuil, suffixe in ((1_000_000_000, "Md"), (1_000_000, "M")):
        if abs(valeur) >= seuil:
            texte = f"{valeur / seuil:.1f}".replace(".", ",").replace(",0", "")
            return f"{texte}\u00a0{suffixe}\u00a0FCFA"
    return fcfa(valeur)


@register.filter
def nombre(valeur, decimales=0):
    if valeur in (None, ""):
        return "—"
    try:
        valeur = Decimal(valeur)
    except Exception:
        return valeur
    decimales = int(decimales)
    if decimales == 0 or valeur == valeur.to_integral():
        return _milliers(int(round(valeur)))
    entier, _, frac = f"{valeur:.{decimales}f}".partition(".")
    return f"{_milliers(int(entier))},{frac}"


@register.filter
def heures(valeur):
    if valeur in (None, ""):
        return "—"
    return f"{nombre(valeur, 1)} h"


@register.filter
def pourcent(valeur):
    if valeur in (None, ""):
        return "—"
    return f"{round(float(valeur) * 100)} %"


@register.simple_tag
def badge(valeur, libelle):
    return format_html('<span class="badge badge-{}">{}</span>', valeur, libelle)


@register.simple_tag(takes_context=True)
def url_page(context, numero):
    """Conserve les filtres de la liste en changeant de page."""
    params = context["request"].GET.copy()
    params["page"] = numero
    return "?" + params.urlencode()


@register.filter
def attr(champ, valeur):
    """{{ form.champ|attr:"autofocus" }}"""
    cle, _, val = valeur.partition("=")
    return champ.as_widget(attrs={cle: val or True})
