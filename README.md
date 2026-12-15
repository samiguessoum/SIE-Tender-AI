# SIE Tender AI

**Outil d'aide à la réponse aux appels d'offres publics, développé pour SIE** (Services et Installations Électriques : courants forts, courants faibles, sécurité incendie).

Projet Commande Entreprise, IMT Atlantique, 2026. Équipe 2 : Sami Guessoum (chef d'équipe), Margaux Corfec, Léonard Poussier, Juliette Petit, Arthur Fuzzati. Projet mené avec l'équipe 1 (Baptiste Gauthier, Mohamed Aziz Elghali, Mohamed Lemine Eleye, Eya Mezghanni), qui fournit le moteur d'archives et la rédaction du mémoire.

SIE Tender AI couvre une consultation de bout en bout, en 10 onglets : dépôt du DCE, analyse des pièces avec leurs sources, fiche et décision GO / NO GO, chiffrage, consultation des fournisseurs, prix fournisseurs, DPGF de l'acheteur remplie, planning, mémoire technique et dossier à déposer. L'outil tourne sur le serveur de SIE ; l'IA ne sert qu'aux écrits et ne reçoit jamais de prix ni de pièce de candidature.

## Livrables de la recette

| Livrable | Où le trouver |
| --- | --- |
| Code source | Ce dépôt |
| Récapitulatif du rendu (PDF avec tous les liens) | [`docs/livrables/SIE_Tender_AI_Rendu_recette.pdf`](docs/livrables/SIE_Tender_AI_Rendu_recette.pdf) |
| Présentation de la soutenance (slides en PDF et texte de l'oral) | [`docs/livrables/soutenance/`](docs/livrables/soutenance/) |
| Vidéo de présentation de l'outil (3 min, données fictives) | [`docs/livrables/SIE_Tender_AI_video_demonstration.mp4`](docs/livrables/SIE_Tender_AI_video_demonstration.mp4) |
| Manuel utilisateur | [`docs/livrables/Manuel_utilisateur.md`](docs/livrables/Manuel_utilisateur.md) (et `.docx`) |
| Cahier de tests et de validation (réussis, échoués, pistes de résolution) | [`docs/livrables/Cahier_de_tests_et_de_validation.md`](docs/livrables/Cahier_de_tests_et_de_validation.md) (et `.docx`) |
| Documentation développeur | [`docs/livrables/Documentation_developpeur.md`](docs/livrables/Documentation_developpeur.md) |
| Guide d'installation sur le serveur de SIE (pour le prestataire) | [`deploiement/GUIDE_DEPLOIEMENT.md`](deploiement/GUIDE_DEPLOIEMENT.md) |
| Hébergement d'essai sur un serveur distant | [`deploiement/VPS.md`](deploiement/VPS.md) et [`sie.sh`](sie.sh) |
| Spécifications fonctionnelles et techniques | [`docs/`](docs/) |
| Recommandations et perspectives | Section « Limites et perspectives » ci-dessous, et section 3 du cahier de tests |

## Démarrer

**Sur un serveur (recommandé)** : Docker et PostgreSQL. Voir le [guide de déploiement](deploiement/GUIDE_DEPLOIEMENT.md).

```bash
cp .env.exemple .env          # à remplir (mots de passe, mode de connexion)
./sie.sh installer            # ou : docker compose up -d --build
./sie.sh compte               # créer un compte administrateur
```

**Sur un poste seul (essai)** : SQLite, sans connexion.

- macOS : double-cliquer sur `LANCER_MAC.command`.
- Windows : `INSTALLER_WINDOWS.bat`, puis `DEMARRER_WINDOWS.bat`.
- Linux / macOS en terminal : `./demarrer_linux_mac.sh`.

Puis ouvrir http://127.0.0.1:8000.

## Les 10 onglets

| Onglet | Ce qu'il fait | Technologie |
| --- | --- | --- |
| 1. Pièces du DCE | Dépôt du dossier complet (ZIP compris), classement des pièces, pièces manquantes | Algorithme + humain |
| 2. Analyse du DCE | Dates, visite, critères, pénalités, avec pièce et page ; validation ou correction | Algorithme + humain, IA en option |
| 3. Fiche & GO / NO GO | Fiche au modèle de SIE pré-remplie, choix des lots, décision datée et historisée | Algorithme + décision humaine |
| 4. Chiffrage & métrés | Articles de la DPGF par famille, formule de prix de SIE | Algorithme |
| 5. Consultation fournisseurs | Demande de prix en brouillon Outlook, tableau sans prix de SIE | Algorithme |
| 6. Prix fournisseurs | Lecture des devis Excel, Word, PDF, rapprochement, prix retenu | Algorithme + arbitrage humain |
| 7. DPGF | Copie remplie du fichier de l'acheteur, formules préservées | Algorithme |
| 8. Planning | Gantt proposé à partir du délai, contraintes relevées, export Excel | Algorithme, IA en option |
| 9. Mémoire technique | Plan sur les critères notés, brouillon cité, export Word, cadre de réponse rempli | IA (écrits) + relecture humaine |
| 10. Dossier & dépôt | Contrôle de conformité, ZIP « à déposer » / « travail interne » | Algorithme + validation humaine |

## Architecture

Python 3.11, FastAPI ; PostgreSQL 17 (serveur) ou SQLite (poste) ; interface HTML / JavaScript sans compilation ; Docker Compose avec Caddy en frontal HTTPS. Connexion par compte Windows (annuaire LDAPS) ou comptes locaux, 3 rôles (administrateur, chargé d'affaires, lecture seule), journal des actions, travail à plusieurs sans écrasement (une version par consultation), sauvegarde de nuit. Détails : [documentation développeur](docs/livrables/Documentation_developpeur.md).

## Rédaction assistée par IA

SIE a autorisé une IA externe **pour les écrits uniquement**. Toutes les demandes passent par un seul module (`redaction_ia.py`), qui :

- cherche localement les extraits utiles dans le DCE et les anciens mémoires ;
- n'envoie que ces extraits, **jamais** de prix, DPGF, devis, bilans ni pièces de candidature ;
- impose les sources `[S1]…` et `[À COMPLÉTER]` quand une information manque, et signale les chiffres absents des sources ;
- n'insère rien dans le mémoire sans action de l'utilisateur.

La clé n'est jamais versionnée ni stockée en base : `~/SIE_data/ia.env` (poste) ou `.env` (serveur). Sans clé, l'outil fonctionne sans la rédaction IA. Ce module est le point de branchement prévu pour le moteur d'archives de l'équipe 1.

## Tests

```bash
./sie.sh tests              # PostgreSQL, base de test jetable
python -m pytest tests -q   # poste de développement, SQLite
```

144 cas : 140 réussis, 4 ignorés volontairement, 0 échec. Recette fonctionnelle : 25 scénarios réussis sur 32. Détail dans le [cahier de tests](docs/livrables/Cahier_de_tests_et_de_validation.md).

## Limites et perspectives

Ce qui reste à faire, avec la piste de résolution :

- **Installation sur le serveur de SIE** : scripts prêts, à lancer avec le prestataire ; tester une restauration de sauvegarde dès l'installation.
- **Connexion par compte Windows** : prête, en attente du réglage de l'annuaire.
- **Branchement du moteur de l'équipe 1** : kit de raccordement reçu ; il suffit de changer la destination du module IA.
- **PDF scannés** : non lus aujourd'hui ; OCR local à ajouter (celui de l'équipe 1 peut être réutilisé).
- **Formulations du RC peu courantes** et **rapprochement manuel des lignes de devis** : améliorations ciblées, chiffrées dans le cahier de tests.
- **Envoi direct des demandes de prix** : brouillon Outlook aujourd'hui (choix validé par SIE) ; Microsoft 365 plus tard.
- **Mesurer le gain de temps** : recommandation d'un pilote sur une vraie affaire.

## Données et confidentialité

Les dossiers de SIE ne sont jamais versionnés : `data/`, `exemples/`, `.env` et les dossiers de données sont exclus par `.gitignore`. Les exemples de la vidéo et des tests sont fictifs.
