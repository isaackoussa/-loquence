#!/usr/bin/env python3
"""Construit la version portable Windows du logiciel (à copier sur une clé USB).

Le dossier produit contient TOUT ce qu'il faut : un Python « embarqué » officiel
(aucune installation, rien dans le registre Windows), les composants (Django,
Waitress, openpyxl…) et le programme. Sur le PC cible, il suffit de copier le
dossier et de double-cliquer sur DEMARRER.bat : pas besoin d'Internet ni de Python.

Utilisation (sur un ordinateur relié à Internet, avec Python 3) :

    python outils/construire_portable.py
    python outils/construire_portable.py --python 3.12.10 --sortie dist

Résultat : dist/GestionParc/ et dist/GestionParc-portable-windows.zip
"""

import argparse
import shutil
import subprocess
import sys
import urllib.request
import zipfile
from pathlib import Path

RACINE = Path(__file__).resolve().parent.parent
PYTHON_PAR_DEFAUT = "3.12.10"
URL_PYTHON = "https://www.python.org/ftp/python/{v}/python-{v}-embed-amd64.zip"
# tzdata est indispensable sous Windows (fuseaux horaires) ; ajouté explicitement
# car pip n'évalue pas les marqueurs « sys_platform » pour une autre plateforme.
COMPOSANTS_SUPPLEMENTAIRES = ["tzdata"]

A_EXCLURE = [
    ".venv", "donnees", "staticfiles", "dist", "outils", "__pycache__", "*.pyc",
    "*.bat", "*.sh", ".gitignore",
]


def bat(lignes):
    """Fichier .bat : fins de ligne Windows, texte ASCII pour éviter les soucis d'encodage."""
    return "\r\n".join(lignes) + "\r\n"


DEMARRER = bat([
    "@echo off",
    'cd /d "%~dp0programme"',
    'set "GESTION_ENGINS_DONNEES=%~dp0donnees"',
    "title Gestion du parc - SERVEUR (ne pas fermer cette fenetre)",
    'if not exist "%~dp0python\\python.exe" (',
    "  echo Dossier incomplet : le sous-dossier python est introuvable.",
    "  pause",
    "  exit /b 1",
    ")",
    '"%~dp0python\\python.exe" manage.py serveur --port 8000',
    "pause",
])

SAUVEGARDER = bat([
    "@echo off",
    'cd /d "%~dp0programme"',
    'set "GESTION_ENGINS_DONNEES=%~dp0donnees"',
    '"%~dp0python\\python.exe" manage.py sauvegarder',
    'explorer "%~dp0donnees\\sauvegardes"',
    "pause",
])

COMPTE_ADMIN = bat([
    "@echo off",
    "rem Cree un compte administrateur supplementaire (ou en cas d'oubli du mot de passe).",
    'cd /d "%~dp0programme"',
    'set "GESTION_ENGINS_DONNEES=%~dp0donnees"',
    '"%~dp0python\\python.exe" manage.py migrate -v0',
    '"%~dp0python\\python.exe" manage.py createsuperuser',
    "pause",
])

PARE_FEU = bat([
    "@echo off",
    "rem A lancer UNE fois : clic droit > Executer en tant qu'administrateur.",
    "rem Autorise les autres ordinateurs et telephones du reseau local (port 8000).",
    'netsh advfirewall firewall add rule name="Gestion du parc (port 8000)" dir=in action=allow protocol=TCP localport=8000 profile=private,domain',
    "pause",
])

LISEZ_MOI = """GESTION DU PARC D'ENGINS - VERSION PORTABLE (cle USB)
=====================================================

Aucune installation n'est necessaire : ni Python, ni Internet.
Windows 10 ou 11, 64 bits.

INSTALLATION SUR LE PC SERVEUR
1. Copiez tout le dossier "GestionParc" de la cle USB vers le disque du PC,
   par exemple C:\\GestionParc   (evitez de travailler directement sur la cle :
   les donnees y seraient stockees et une cle se perd ou s'abime facilement).
2. Clic droit sur OUVRIR-PARE-FEU.bat > "Executer en tant qu'administrateur"
   (une seule fois). Si Windows demande d'autoriser "python", cliquez "Autoriser".
3. Double-cliquez sur DEMARRER.bat.
   Au premier lancement, il vous demande de creer le compte ADMINISTRATEUR
   (identifiant, e-mail facultatif, mot de passe).
4. La fenetre affiche les adresses, par exemple :
      Sur ce poste :            http://localhost:8000
      Depuis les autres postes : http://192.168.1.20:8000
   LAISSEZ CETTE FENETRE OUVERTE : la fermer arrete le logiciel.

SUR LES AUTRES ORDINATEURS, TABLETTES ET TELEPHONES
Connectes au meme reseau (cable ou Wi-Fi du bureau), ouvrez le navigateur et
tapez l'adresse affichee. Sur telephone : menu du navigateur > "Ajouter a
l'ecran d'accueil" pour avoir une icone comme une application.

DONNEES ET SAUVEGARDES
- Toutes les donnees sont dans le dossier "donnees" (cree au premier lancement).
- Une sauvegarde est faite a chaque demarrage (donnees\\sauvegardes).
- SAUVEGARDER.bat cree une sauvegarde a la demande.
- COPIEZ CHAQUE SEMAINE une sauvegarde sur une cle USB ou un disque externe.

DEMARRAGE AUTOMATIQUE AVEC WINDOWS
Touches Windows + R, tapez  shell:startup  puis Entree, et placez dans ce
dossier un raccourci vers DEMARRER.bat.

MISE A JOUR DU LOGICIEL
Fermez la fenetre du serveur, faites une sauvegarde, puis remplacez les
dossiers "programme" et "python" par ceux de la nouvelle version.
NE TOUCHEZ PAS au dossier "donnees". Relancez DEMARRER.bat.

COMPTE ADMINISTRATEUR OUBLIE
Lancez COMPTE-ADMINISTRATEUR.bat pour creer un nouveau compte administrateur.
"""


def telecharger(url: str, destination: Path) -> Path:
    destination.parent.mkdir(parents=True, exist_ok=True)
    if destination.exists():
        print(f"  déjà téléchargé : {destination.name}")
        return destination
    print(f"  téléchargement de {url}")
    with urllib.request.urlopen(url) as reponse, open(destination, "wb") as f:
        shutil.copyfileobj(reponse, f)
    return destination


def construire(version: str, sortie: Path, python_zip: Path | None) -> Path:
    majeur_mineur = "".join(version.split(".")[:2])  # 3.12.10 -> 312
    dossier = sortie / "GestionParc"
    if dossier.exists():
        shutil.rmtree(dossier)
    dossier.mkdir(parents=True)

    print("1/5 Python embarqué")
    archive = python_zip or telecharger(URL_PYTHON.format(v=version), sortie / "cache" / f"python-{version}-embed-amd64.zip")
    with zipfile.ZipFile(archive) as zf:
        zf.extractall(dossier / "python")
    # Chemins de recherche des modules (relatifs au dossier python).
    pth = dossier / "python" / f"python{majeur_mineur}._pth"
    pth.write_text(
        f"python{majeur_mineur}.zip\r\n.\r\nLib\\site-packages\r\n..\\programme\r\n", encoding="utf-8"
    )

    print("2/5 Composants (Django, Waitress, openpyxl, tzdata)")
    subprocess.run(
        [
            sys.executable, "-m", "pip", "install", "--quiet", "--disable-pip-version-check",
            "--target", str(dossier / "python" / "Lib" / "site-packages"),
            "--platform", "win_amd64", "--python-version", version.rsplit(".", 1)[0],
            "--implementation", "cp", "--only-binary=:all:",
            "-r", str(RACINE / "requirements.txt"), *COMPOSANTS_SUPPLEMENTAIRES,
        ],
        check=True,
    )

    print("3/5 Programme")
    shutil.copytree(RACINE, dossier / "programme", ignore=shutil.ignore_patterns(*A_EXCLURE))

    print("4/5 Fichiers de lancement")
    for nom, contenu in {
        "DEMARRER.bat": DEMARRER,
        "SAUVEGARDER.bat": SAUVEGARDER,
        "COMPTE-ADMINISTRATEUR.bat": COMPTE_ADMIN,
        "OUVRIR-PARE-FEU.bat": PARE_FEU,
    }.items():
        (dossier / nom).write_bytes(contenu.encode("ascii"))
    (dossier / "LISEZ-MOI.txt").write_bytes(LISEZ_MOI.replace("\n", "\r\n").encode("ascii"))

    print("5/5 Archive ZIP")
    zip_final = sortie / "GestionParc-portable-windows.zip"
    zip_final.unlink(missing_ok=True)
    with zipfile.ZipFile(zip_final, "w", zipfile.ZIP_DEFLATED) as zf:
        for fichier in sorted(dossier.rglob("*")):
            if fichier.is_file():
                zf.write(fichier, Path("GestionParc") / fichier.relative_to(dossier))
    taille = zip_final.stat().st_size / 1024 / 1024
    print(f"\nTerminé : {zip_final} ({taille:.0f} Mo)")
    return zip_final


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--python", default=PYTHON_PAR_DEFAUT, help="Version de Python embarqué (Windows 64 bits).")
    parser.add_argument("--sortie", type=Path, default=RACINE / "dist", help="Dossier de sortie.")
    parser.add_argument("--python-zip", type=Path, help="Archive python-X.Y.Z-embed-amd64.zip déjà téléchargée.")
    args = parser.parse_args()
    construire(args.python, args.sortie.resolve(), args.python_zip)


if __name__ == "__main__":
    main()
