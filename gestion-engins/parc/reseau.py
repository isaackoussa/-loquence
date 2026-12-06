"""Adresses du serveur sur le réseau local (pour connecter les autres postes et les téléphones)."""

import socket


def adresses_locales() -> list[str]:
    adresses = set()
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.connect(("10.255.255.255", 1))  # aucune donnée envoyée : sert à trouver l'interface réseau
            adresses.add(s.getsockname()[0])
    except OSError:
        pass
    try:
        for info in socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET):
            adresses.add(info[4][0])
    except OSError:
        pass
    return sorted(a for a in adresses if not a.startswith(("127.", "169.254.")))
