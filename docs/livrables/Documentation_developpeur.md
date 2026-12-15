# SIE Tender AI — Documentation développeur

Ce document s'adresse à la personne qui reprend le développement. Il décrit l'architecture, l'organisation du code, les données, la sécurité et la façon de tester et de livrer une modification. Pour l'utilisation, voir le [manuel utilisateur](Manuel_utilisateur.md) ; pour l'installation, le [guide de déploiement](../../deploiement/GUIDE_DEPLOIEMENT.md).

## 1. Vue d'ensemble

```text
Postes SIE (navigateur, VPN)
        │  HTTPS (Caddy en frontal sur le serveur)
        ▼
Application FastAPI (server.py) ── fichiers du DCE et pièces produites (SIE_DATA_DIR/files)
        │
        ├── Base de données : PostgreSQL 17 (serveur, Docker) ou SQLite (poste local)
        ├── Annuaire de SIE (LDAPS) pour la connexion par compte Windows
        └── Module unique vers l'IA de rédaction (redaction_ia.py, analyse_ia.py)
              → n'envoie que des extraits de texte, jamais de prix ni de pièce de candidature
              → à terme : moteur d'archives et rédaction de l'équipe 1, sur le même serveur
```

- **Back-end** : Python 3.11+, FastAPI / Uvicorn, un seul processus.
- **Front-end** : HTML, CSS et JavaScript sans framework ni étape de compilation (`static/`).
- **Base** : le même code tourne sur SQLite et PostgreSQL ; `bdd.py` choisit selon `SIE_DATABASE_URL` et adapte les requêtes.
- **Déploiement** : Docker Compose (application, PostgreSQL, Caddy), scripts de sauvegarde et de restauration.

## 2. Organisation du code

| Fichier | Rôle |
| --- | --- |
| `server.py` | Application FastAPI : création des tables, ~100 routes `/api/...`, contrôle d'accès, fichiers, exports |
| `bdd.py` | Connexion SQLite ou PostgreSQL, traduction des requêtes, transactions |
| `etat.py` | Découpage sans perte de l'état de l'interface en parties versionnées (une par consultation, plus les référentiels) |
| `authentification.py` | Modes de connexion (`ldap`, `locale`, `aucune`), 3 rôles, sessions, hachage scrypt des comptes locaux |
| `analyse_dce.py` | Classement des pièces, extraction des dates, visite, critères, lots, pénalités avec pièce et page |
| `analyse_ia.py` | Lecture approfondie optionnelle (CCTP, questions-réponses) par l'IA, avec contrôles anti-invention |
| `chiffrage.py` | Familles d'articles, formule de prix de SIE, coefficients par dossier et par article |
| `demandes_prix.py` | Demandes de prix aux fournisseurs (brouillon e-mail + tableau Excel sans prix SIE) |
| `devis_fournisseurs.py` | Lecture des devis Excel, Word, PDF ; rapprochement des lignes par similarité |
| `dpgf_acheteur.py` | Remplissage d'une copie de la DPGF de l'acheteur sans casser les formules |
| `planning.py` | Proposition de Gantt à partir du délai et du poids des familles ; export Excel |
| `memoire.py` | Plan du mémoire (critères, trame SIE, cadre de réponse), export Word, cadre rempli |
| `redaction_ia.py` | Recherche locale (BM25) dans le DCE et les anciens mémoires, appel à l'IA, garde-fous |
| `controle_final.py` | Contrôle de conformité du dossier contre le RC, dérogations justifiées |
| `static/*.js` | Écrans : `pages.js` (navigation), `integration.js` (dialogue avec l'API), un fichier par onglet |
| `outils/` | `compte_local.py` (comptes), `migrer_vers_postgres.py` (reprise SQLite), `vider_base_tests.py` |
| `deploiement/` | Guide d'installation, Caddyfile, `sauvegarde.sh`, `restaurer.sh`, hébergement d'essai (`VPS.md`) |
| `sie.sh` | Script d'exploitation : installer, mettre à jour avec retour arrière, état, sauvegardes, comptes |
| `tests/` | 144 cas pytest, simulateurs d'IA et d'annuaire, jeux de données fictifs (`tests/fixtures`) |

## 3. Données

Principales tables (créées au démarrage par `server.py`, mêmes noms sous SQLite et PostgreSQL) :

| Domaine | Tables |
| --- | --- |
| Consultations | `consultations`, `lots`, `decisions` (historique GO / NO GO) |
| Référentiels | `fournisseurs`, `contacts`, `utilisateurs`, `visiteurs`, `parametres` |
| Pièces et analyse | `documents`, `analyses`, `alertes`, `champs_valides`, `pieces_corrections`, `ia_analyses` |
| Chiffrage et achats | `articles`, `chiffrage_dossiers`, `demandes_prix`, `demandes_lignes`, `devis`, `devis_lignes`, `dpgf_saisies` |
| Planning et mémoire | `plannings`, `planning_taches`, `memoires`, `memoire_sections`, `memoire_blocs`, `ia_redactions` |
| Contrôle et suivi | `controle_derogations`, `journal`, `etat_global`, `sessions` |

**Enregistrement à plusieurs.** L'interface échange un état JSON avec le serveur. `etat.py` le découpe en parties (`c:<id>` par consultation, `f:`, `u:`, `v:` pour les référentiels) ; chaque partie porte un numéro de version. Un enregistrement qui part d'une version périmée est refusé (HTTP 409) : l'utilisateur est prévenu et rien n'est écrasé. `assembler(decomposer(etat)) == etat` est vérifié par les tests.

**Fichiers.** Les fichiers sont rangés sous `SIE_DATA_DIR/files/<consultation>/`. Les chemins enregistrés en base sont relatifs, ce qui permet de déplacer le dossier de données. La route `/api/integrite` liste les données orphelines ; `/api/integrite/corriger` ne corrige qu'après confirmation.

## 4. Sécurité et confidentialité

- **Contrôle d'accès** : un middleware vérifie la session sur chaque route ; `droit_requis('charge' | 'admin')` protège les écritures. Le rôle « lecture seule » est aussi verrouillé côté interface.
- **Connexion** : en mode `ldap`, le mot de passe Windows est seulement transmis à l'annuaire en LDAPS, jamais enregistré. Limitation des essais : 5 erreurs, puis blocage de 10 minutes.
- **IA** : toutes les demandes passent par `redaction_ia.py` / `analyse_ia.py`. Les pièces de prix (DPGF, devis, BPU) et de candidature (bilans, RIB, attestations) sont exclues avant envoi ; seuls des extraits courts partent. Les sorties sont contrôlées : sources citées `[S1]…`, chiffres absents des sources signalés, `[À COMPLÉTER]` à la place d'une information manquante.
- **Clé d'API** : jamais dans le dépôt, la base ou l'interface. Elle se place dans `~/SIE_data/ia.env` (poste) ou `.env` (serveur). Sans clé, l'outil fonctionne sans la rédaction IA.
- **Données de SIE** : `data/`, `exemples/`, `.env`, `donnees*/` sont exclus du dépôt (`.gitignore`).
- **En-têtes** : `SIE_HTTPS=1` active les en-têtes de sécurité (HSTS, cookie `Secure`) derrière Caddy.

## 5. Variables de configuration

| Variable | Rôle |
| --- | --- |
| `SIE_DATABASE_URL` | URL PostgreSQL ; absente = SQLite dans `SIE_DATA_DIR` |
| `SIE_DATA_DIR` | Dossier des données et fichiers |
| `SIE_AUTH` | `ldap`, `locale` ou `aucune` |
| `SIE_LDAP_URL`, `SIE_LDAP_DOMAINE`, `SIE_GROUPE_ADMIN`, `SIE_GROUPE_CHARGE`, `SIE_GROUPE_LECTURE` | Connexion par compte Windows |
| `SIE_HTTPS` | En-têtes de sécurité derrière HTTPS |
| `OPENAI_API_KEY`, `OPENAI_MODEL`, `OPENAI_BASE_URL` | IA de rédaction (facultatif) |

Le modèle complet est dans `.env.exemple`.

## 6. Tester

```bash
./sie.sh tests                                                     # sur PostgreSQL, base de test jetable
docker compose -f docker-compose.tests.yml run --rm --build tests  # équivalent sans le script
python -m pytest tests -q                                          # poste de développement, SQLite
```

Dernier passage : 140 réussis, 4 ignorés (3 utilisent de vrais dossiers de SIE, absents du dépôt par confidentialité ; 1 est propre à SQLite), 0 échec. L'IA et l'annuaire sont simulés : aucun appel externe pendant les tests. Le détail des cas et la recette fonctionnelle sont dans le [cahier de tests](Cahier_de_tests_et_de_validation.md).

## 7. Faire une modification

1. Écrire d'abord un test qui reproduit le besoin ou le défaut, dans le fichier `tests/test_<module>.py` correspondant.
2. Modifier le module métier (fichier `.py` à la racine), puis l'écran (`static/<onglet>.js`) si besoin. Après un changement de fichier statique, incrémenter le paramètre de version dans `static/index.html` pour vider le cache des navigateurs.
3. Lancer les tests, puis la recette de l'onglet concerné (section 2 du cahier de tests).
4. Livrer : `git push`, puis `./sie.sh maj` sur le serveur (mise à jour avec retour arrière automatique si le redémarrage échoue).

## 8. Pistes de reprise

| Piste | Où intervenir | Effort estimé |
| --- | --- | --- |
| Brancher le moteur d'archives et la rédaction de l'équipe 1 | Remplacer la destination dans `redaction_ia.py` | 1 à 2 jours |
| Lire les PDF scannés (OCR local, ex. ocrmypdf) | `analyse_dce.py`, extraction de texte | 2 à 3 jours |
| Reconnaître plus de formulations du RC (« Objet de la consultation », rubriques « 2.1 ») | Motifs dans `analyse_dce.py` et `memoire.py` | 1 à 2 jours |
| Écran de rapprochement manuel des lignes de devis | `devis_fournisseurs.py`, `static/prix.js` | 2 jours |
| Envoi direct des demandes de prix (Microsoft 365) | `demandes_prix.py` | 1 à 2 jours |
| Groupes Windows imbriqués | `authentification.py` (règle LDAP_MATCHING_RULE_IN_CHAIN) | 0,5 jour |
| Réécriture progressive de l'interface d'origine | `static/app.js`, `static/integration.js` | Au fil de l'eau |
