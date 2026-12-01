from .models import Parametres


def entreprise(request):
    if not request.user.is_authenticated:
        return {}
    return {"parametres": Parametres.charger()}
