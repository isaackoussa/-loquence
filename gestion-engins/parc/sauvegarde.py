"""Sauvegarde complète : base de données + fichiers joints, dans une archive ZIP."""

import sqlite3
import tempfile
import zipfile
from datetime import datetime
from pathlib import Path

from django.conf import settings
from django.db import connection


def creer_sauvegarde(conserver: int = 30) -> Path:
    dossier = Path(settings.SAUVEGARDES_DIR)
    dossier.mkdir(parents=True, exist_ok=True)
    horodatage = datetime.now().strftime("%Y-%m-%d_%H-%M-%S")
    archive = dossier / f"sauvegarde_{horodatage}.zip"

    with tempfile.TemporaryDirectory() as tmp:
        copie = Path(tmp) / "base.sqlite3"
        # Copie cohérente même si des utilisateurs travaillent pendant la sauvegarde.
        connection.ensure_connection()
        source = connection.connection
        destination = sqlite3.connect(copie)
        with destination:
            source.backup(destination)
        destination.close()

        with zipfile.ZipFile(archive, "w", zipfile.ZIP_DEFLATED) as zf:
            zf.write(copie, "base.sqlite3")
            medias = Path(settings.MEDIA_ROOT)
            if medias.exists():
                for fichier in medias.rglob("*"):
                    if fichier.is_file():
                        zf.write(fichier, Path("fichiers") / fichier.relative_to(medias))

    anciennes = sorted(dossier.glob("sauvegarde_*.zip"), reverse=True)
    for vieille in anciennes[conserver:]:
        vieille.unlink(missing_ok=True)
    return archive
