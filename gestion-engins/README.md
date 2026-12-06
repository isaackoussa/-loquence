# Gestion du parc d'engins

Logiciel de gestion pour une entreprise de **location d'engins de chantier** (Caterpillar, Komatsu, Volvo, JCB…) :
suivi des **locations**, des **entretiens mécaniques** et réparations, du **compteur horaire**, du **carburant**,
des documents, avec **exports Excel** sur la période de votre choix.

- Fonctionne sur un **serveur local** : un PC du bureau fait office de serveur, les autres postes (PC, tablettes,
  téléphones connectés au Wi-Fi de l'entreprise) l'utilisent **dans leur navigateur**. Rien à installer sur les postes.
- **Aucune connexion Internet nécessaire** pour l'utiliser (seulement une fois, pour l'installation).
- Montants en **FCFA**, TVA à **18 %** (modifiable), en français. **Nombre d'engins illimité.**

---

## Fonctionnalités

| Module | Ce qu'il permet |
|---|---|
| **Tableau de bord** | Engins disponibles / loués / en entretien / en panne, taux d'occupation, retours en retard, entretiens à faire, chiffre d'affaires et coûts du mois, reste à encaisser. |
| **Planning** | Vue mois par mois de tous les engins : réservations, locations, entretiens, pannes. Un clic sur une case libre crée une réservation. |
| **Engins** | Fiche complète (marque, modèle, n° de série, tarifs heure/jour/semaine/mois, photo), historique des locations, interventions, compteur, carburant, documents, rentabilité. |
| **Locations** | Réservation → sortie (compteur, carburant, état des lieux, photos) → retour. Facturation à l'heure, à la journée, à la semaine, au mois ou au forfait, avec chauffeur, transport, remise, TVA, caution et paiements. **Impossible de louer deux fois le même engin sur la même période.** Bon de location imprimable / PDF. |
| **Entretiens et réparations** | Entretien préventif, réparation, panne, inspection, pneus et chenilles, contrôle réglementaire. Pièces utilisées, main-d'œuvre, prestataire, durée d'immobilisation. Fiche d'intervention imprimable. |
| **Échéancier d'entretien** | Plans par engin (ex. vidange toutes les 250 h, contrôle tous les 180 jours). Alerte automatique quand une échéance approche ou est dépassée ; remise à zéro quand l'intervention est terminée. |
| **Compteur horaire** | Historique des relevés (manuels, départ/retour de location, entretiens, pleins), avec contrôle de cohérence. |
| **Carburant** | Pleins par engin, coût, consommation, carburant à refacturer au client. |
| **Clients et chantiers** | Coordonnées, NCC/RCCM, chantiers, historique et impayés. |
| **Exports Excel** | Choix de la période (raccourcis : mois en cours, mois dernier, trimestre, année…) et des informations : synthèse par engin (utilisation, CA, coûts, marge), locations, entretiens, pièces, carburant, relevés, échéancier, engins, clients. |
| **Téléphones (mode terrain)** | Connexion par QR code, icône sur l'écran d'accueil, relevé de compteur, panne avec photo, photos d'état des lieux, carburant. |
| **Utilisateurs et droits** | Rôles : Gestionnaire (tout), Commercial (locations), Atelier (entretien), Terrain (chauffeurs), Consultation (lecture seule). |
| **Sauvegardes** | Automatique à chaque démarrage (30 dernières gardées) + bouton « Télécharger une sauvegarde ». |

---

## Installation par clé USB (recommandée : ni Python, ni Internet)

La **version portable** contient tout : un Python officiel « embarqué » (rien n'est installé dans Windows),
les composants et le programme. Windows 10 ou 11, 64 bits.

**Obtenir la version portable** (sur n'importe quel ordinateur relié à Internet) :
- sur GitHub, onglet **Actions** → « Version portable Windows » → dernière exécution réussie →
  fichier **GestionParc-portable-windows** en bas de la page ; elle y est construite et testée automatiquement
  sur Windows à chaque modification ;
- ou la fabriquer soi-même : `python outils/construire_portable.py` (résultat dans `dist/`).

**Installer sur le PC serveur** :
1. Décompressez le fichier sur la clé USB, puis copiez le dossier `GestionParc` sur le PC
   (par exemple `C:\GestionParc`). Évitez de travailler directement sur la clé.
2. Clic droit sur `OUVRIR-PARE-FEU.bat` → *Exécuter en tant qu'administrateur* (une fois).
3. Double-cliquez sur `DEMARRER.bat`. Au premier lancement, il demande de créer le **compte administrateur**,
   puis affiche l'adresse à taper sur les autres postes. Laissez la fenêtre ouverte.

Dans cette version, les fichiers s'appellent `DEMARRER.bat`, `SAUVEGARDER.bat`, `COMPTE-ADMINISTRATEUR.bat`
(compte oublié) et `OUVRIR-PARE-FEU.bat` ; les données sont dans `GestionParc\donnees`. Pour mettre à jour,
remplacez seulement les dossiers `programme` et `python`.

## Installation avec Python déjà installé (Windows)

Choisissez un PC qui reste **allumé pendant les heures de travail** et qui est branché au réseau de l'entreprise.

1. **Installer Python** (gratuit) : <https://www.python.org/downloads/> → version 3.12 ou plus récente.
   ⚠️ Pendant l'installation, **cochez « Add python.exe to PATH »**.
2. **Copier le dossier `gestion-engins`** sur le PC, par exemple dans `C:\GestionParc\`.
3. Double-cliquer sur **`installer.bat`** (connexion Internet nécessaire cette seule fois).
   À la fin, il vous demande de créer le **compte administrateur** (identifiant + mot de passe).
4. Faire un clic droit sur **`ouvrir-pare-feu.bat`** → *Exécuter en tant qu'administrateur*
   (autorise les autres postes à se connecter).
5. Double-cliquer sur **`demarrer.bat`**. La fenêtre affiche les adresses à utiliser, par exemple :

   ```
   Sur ce poste :            http://localhost:8000
   Depuis les autres postes : http://192.168.1.20:8000
   ```

   **Laissez cette fenêtre ouverte** : la fermer arrête le logiciel.

### Sur les autres postes

Ouvrez Chrome, Edge ou Firefox et tapez l'adresse affichée (ex. `http://192.168.1.20:8000`).
Ajoutez-la en favori ou créez un raccourci sur le bureau. Sur téléphone, « Ajouter à l'écran d'accueil ».

### Conseils importants

- **Adresse IP fixe** : demandez à votre informaticien (ou dans la box/routeur) de réserver une adresse IP fixe
  pour le PC serveur, sinon l'adresse peut changer après un redémarrage.
- **Démarrage automatique** : appuyez sur `Windows + R`, tapez `shell:startup`, et placez-y un raccourci vers
  `demarrer.bat`. Le logiciel démarrera avec Windows.
- **Onduleur** : les coupures de courant sont le principal risque pour un serveur local ; un petit onduleur
  protège le PC et la base de données.
- **Mise en veille** : désactivez la mise en veille du PC serveur (Paramètres → Alimentation).

---

## Réseau du bureau et téléphones

Le PC serveur garde **toutes les données**. Ordinateurs, tablettes et téléphones ne font qu'afficher le logiciel :
ce qui est saisi sur un téléphone (photo, panne, compteur, carburant) est enregistré immédiatement sur le PC.

**Le réseau** : il suffit d'un **routeur Wi-Fi** (une box Internet ou un simple routeur, même sans abonnement
Internet). Branchez le PC serveur au routeur, de préférence par câble, et connectez les téléphones à ce Wi-Fi.
Réservez une adresse IP fixe au PC serveur dans les réglages du routeur.

**Connecter un téléphone** : menu **Connecter un téléphone** du logiciel → scannez le QR code avec l'appareil
photo du téléphone → ajoutez l'icône à l'écran d'accueil (Android : menu ⋮ → « Ajouter à l'écran d'accueil » ;
iPhone : Partager → « Sur l'écran d'accueil »).

**Mode terrain** : un écran simplifié pour le téléphone. On choisit l'engin, puis on relève le compteur, on
signale une panne (avec photo), on prend des photos (état des lieux) ou on saisit un plein de carburant. Les
photos sont réduites automatiquement avant l'envoi. Les pannes apparaissent tout de suite à l'atelier et sur le
tableau de bord.

**Rôle « Terrain (chauffeurs) »** : pour les chauffeurs et opérateurs. Ils n'ont accès qu'au mode terrain et aux
fiches des engins, sans les clients, les locations ni les prix.

**Limite** : les téléphones doivent être sur le réseau du bureau. Un chantier éloigné, sans accès à ce réseau,
ne peut pas se connecter au serveur local. Il faudrait alors un accès à distance sécurisé (VPN) ou un
hébergement en ligne.

---

## Sauvegardes (à ne pas négliger)

Toutes les données sont dans le dossier **`donnees/`** :
`base.sqlite3` (la base), `fichiers/` (photos et documents), `sauvegardes/` (archives ZIP).

- Une sauvegarde est créée **automatiquement à chaque démarrage**.
- `sauvegarder.bat` crée une sauvegarde à la demande ; l'administrateur peut aussi en télécharger une depuis
  **Paramètres**.
- **Copiez régulièrement (au moins chaque semaine) une sauvegarde sur une clé USB ou un disque externe** gardé
  hors du bureau. Si le PC tombe en panne ou est volé, c'est votre seule copie.

**Restaurer** : arrêtez le serveur, décompressez la sauvegarde, remplacez `donnees/base.sqlite3` et
`donnees/fichiers/` par ceux de l'archive, puis relancez `demarrer.bat`.

---

## Premiers pas

1. **Paramètres** : nom de l'entreprise, adresse, NCC, RCCM, taux de TVA, conditions de location
   (imprimées sur le bon), seuils d'alerte d'entretien.
2. **Paramètres → Plans d'entretien types** : adaptez les intervalles au manuel d'entretien de vos engins
   (les valeurs fournies sont indicatives). Ils sont copiés automatiquement sur chaque nouvel engin.
3. **Engins → Nouvel engin** : saisissez votre parc avec le compteur horaire actuel.
4. **Utilisateurs et droits** (administrateur) : créez un compte par personne et attribuez un rôle (groupe).
5. **Clients**, puis **Locations**.

### Données de démonstration

Pour découvrir le logiciel sur une base **vide** (jamais sur la base réelle) :

```
.venv\Scripts\python manage.py donnees_demo
```

Cela crée 15 engins, 5 clients, ~150 locations et des entretiens fictifs. Identifiant `demo`, mot de passe
`demo-parc-2026`. Pour repartir de zéro ensuite, arrêtez le serveur et supprimez le dossier `donnees/`.

---

## Mise en ligne sur Internet (accès de partout)

Le même logiciel peut être hébergé en ligne : on s'y connecte alors depuis n'importe où (bureau, chantier,
maison) avec une adresse `https://…`, sans PC serveur au bureau. Il faut une connexion Internet pour l'utiliser.

**Avec Render (le plus simple, environ 7 $ par mois)** :
1. Créez un compte sur render.com et reliez-le à votre compte GitHub.
2. « New » → « Blueprint » → choisissez ce dépôt : Render lit le fichier `render.yaml`.
3. Renseignez l'**identifiant** et le **mot de passe** du premier administrateur quand Render les demande.
4. Validez : après quelques minutes, le logiciel est en ligne à une adresse du type
   `https://gestion-parc-xxxx.onrender.com`.
5. Facultatif : achetez un nom de domaine (ex. `parc.votre-entreprise.ci`), ajoutez-le dans Render
   (« Settings » → « Custom Domains ») et dans la variable `GESTION_ENGINS_DOMAINES`.

Les données (base, photos, sauvegardes) sont sur un disque permanent de 2 Go chez Render. Une sauvegarde est faite
à chaque redémarrage ; l'administrateur peut aussi en télécharger une depuis **Paramètres**.

**Sur un autre hébergeur** : le fichier `Dockerfile` permet d'installer le logiciel sur n'importe quel serveur.
Variables à définir : `GESTION_ENGINS_EN_LIGNE=1`, `GESTION_ENGINS_DOMAINES` (vos noms de domaine),
`GESTION_ENGINS_CLE` (une longue phrase secrète), `GESTION_ENGINS_ADMIN_IDENTIFIANT` et
`GESTION_ENGINS_ADMIN_MOT_DE_PASSE` (premier administrateur), et un volume pour `/donnees`.

**Sécurité en ligne** : HTTPS obligatoire, cookies protégés, blocage de 15 minutes après 5 mots de passe faux.
Donnez à chacun son propre compte et son rôle ; ne partagez pas le compte administrateur.

## Installation sur Linux (optionnel)

```bash
./installer.sh
./demarrer.sh          # ou PORT=80 ./demarrer.sh
```

## Mise à jour du logiciel

1. Faites une sauvegarde (`sauvegarder.bat`) et arrêtez le serveur.
2. Remplacez les fichiers du programme **sans toucher au dossier `donnees/`**.
3. Relancez `installer.bat` (il met à jour les composants et la base ; vous pouvez interrompre l'étape
   « compte administrateur » avec `Ctrl+C`), puis `demarrer.bat`.

## Pour les développeurs

- Python / Django 5.2, base SQLite (mode WAL pour plusieurs utilisateurs), serveur Waitress, openpyxl.
- Tests : `python manage.py test parc`
- Développement : `GESTION_ENGINS_DEBUG=1 python manage.py runserver`
- Dossier de données personnalisé : variable d'environnement `GESTION_ENGINS_DONNEES`.
