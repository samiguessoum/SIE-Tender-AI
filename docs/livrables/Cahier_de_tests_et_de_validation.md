# SIE Tender AI — Cahier de tests et de validation

## Synthèse

SIE Tender AI a passé 140 tests automatiques sur 144 (4 ignorés volontairement, aucun échec) et 25 scénarios de recette fonctionnelle sur 32 ; les 7 autres sont partiels, échoués ou pas encore testables, et sont décrits en section 3 avec leur piste de résolution.

La validation s'est faite à trois niveaux :

| Niveau | Ce qui est vérifié | Où | Résultat |
| --- | --- | --- | --- |
| 1. Tests automatiques | Chaque fonction du serveur : lecture des pièces, calculs, enregistrement, droits | Base PostgreSQL de test jetable, à chaque modification du code | 140 réussis, 4 ignorés, 0 échec |
| 2. Recette fonctionnelle | Le parcours complet dans l'interface, onglet par onglet | Dossier fictif « Ville de Démoville » et copies des vrais dossiers de SIE | 25 réussis, 3 partiels, 4 échoués ou non testés |
| 3. Tests de prise en main | L'usage de bout en bout, l'équipe projet se mettant à la place d'un chargé d'affaires | Installation Docker et dossier fictif | 5 mises en situation réussies ; détail en section 4 |

Les 4 tests ignorés ne signalent aucun défaut : 3 utilisent de vrais dossiers de SIE, volontairement absents du dépôt pour des raisons de confidentialité, et passent sur le poste qui dispose de ces dossiers ; le 4e vérifie le fonctionnement sans PostgreSQL et ne s'exécute donc pas quand la base PostgreSQL est configurée.

## 1. Tests automatiques par module

144 cas (119 fonctions de test, dont certaines rejouées sur plusieurs jeux de données), dans le dossier `tests/` du dépôt. Dernier passage : 140 réussis, 4 ignorés, 0 échec, en 3 secondes, sur PostgreSQL 17.

| Fichier | Fonctions | Ce qui est vérifié |
| --- | --- | --- |
| `test_api.py` | 25 | Parcours complet par l'API : import et analyse du DCE, archives ZIP imbriquées, chiffrage depuis la DPGF, demandes de prix, devis et prix retenu, DPGF remplie, planning, mémoire, dossier à déposer, paramètres, sécurité des chemins de fichiers, protection contre la perte d'une consultation |
| `test_analyse_dce.py` | 20 | Classement des pièces, extraction des dates, visites, critères, lots et pénalités, citation de la source |
| `test_etat.py` | 16 | Enregistrement par consultation sans perte, deux postes simultanés, conflits, suppressions, historique des décisions, contrôle de la base, chemins de fichiers relatifs |
| `test_controle_final.py` | 8 | Contrôle de conformité du dossier contre le RC, dérogations justifiées |
| `test_analyse_ia.py` | 7 | Lecture du CCTP et des questions-réponses par l'IA : seuls les extraits du lot partent, sans aucun prix ; les éléments sans source sont écartés, les chiffres inventés signalés ; marque imposée ou « équivalent » admis |
| `test_authentification.py` | 7 | Mots de passe locaux, identifiants Windows, groupes vers rôles, limitation des essais, annuaire simulé |
| `test_dpgf_acheteur.py` | 7 | Lecture de la DPGF de l'acheteur et remplissage sans casser les formules |
| `test_chiffrage.py` | 6 | Familles d'articles, formule du prix de vente, coefficients par dossier et par article |
| `test_connexion_api.py` | 6 | Connexion, sessions, droits par rôle, coupure d'accès, refus des requêtes d'un autre site |
| `test_redaction_ia.py` | 6 | Rédaction du mémoire : recherche des extraits pertinents dans les anciens mémoires, seuls des extraits envoyés, garde-fous contre les chiffres et les sources inventés |
| `test_bdd.py` | 4 | Compatibilité SQLite et PostgreSQL des requêtes |
| `test_devis_fournisseurs.py` | 3 | Lecture des devis Excel, Word et PDF, rapprochement des lignes avec les articles |
| `test_memoire.py` | 3 | Plan par critères, export Word, remplissage du cadre de réponse |
| `test_planning.py` | 1 | Proposition du Gantt à partir du délai et du poids des familles |

Les tests n'appellent jamais une vraie IA ni un vrai annuaire : ces deux services sont simulés, ce qui rend les tests rapides et reproductibles.

## 2. Recette fonctionnelle, onglet par onglet

Scénarios joués dans l'interface, sur le dossier fictif « Ville de Démoville », sur l'essai Docker avec les données réelles de SIE (5 consultations, 1 617 documents, 785 articles chiffrés), et sur la version d'essai en ligne.

| N° | Domaine | Scénario | Résultat attendu | Résultat |
| --- | --- | --- | --- | --- |
| R01 | Connexion | Se connecter avec un compte local valide | Accès à l'outil, nom et rôle affichés | Réussi |
| R02 | Connexion | 5 mauvais mots de passe de suite | Refus, puis blocage de 10 minutes | Réussi |
| R03 | Connexion | Se connecter avec un compte en lecture seule et modifier un champ | Bandeau « Lecture seule », champs grisés, modification refusée par le serveur | Réussi |
| R04 | Connexion | Couper l'accès d'un compte connecté | Session fermée à l'action suivante | Réussi |
| R05 | Connexion | Se connecter avec un vrai compte Windows (annuaire de SIE) | Accès avec le rôle de son groupe Windows | Non testé : annuaire pas encore configuré |
| R06 | Consultations | Créer une consultation, la retrouver au tableau de bord | Consultation listée avec sa date de remise | Réussi |
| R07 | 1 — Pièces | Importer un DCE complet avec sous-dossiers et archives ZIP | Pièces extraites et classées (RC, CCAP, CCTP, DPGF, AE, cadre) | Réussi |
| R08 | 1 — Pièces | Importer un DCE incomplet | Pièces manquantes signalées | Réussi |
| R09 | 1 — Pièces | Importer un PDF scanné (sans texte) | Contenu lu | Échoué : signalé par une alerte, mais pas lu |
| R10 | 2 — Analyse | Analyser le DCE | Date limite, visite, critères, délai, pénalités extraits avec pièce et page | Réussi |
| R11 | 2 — Analyse | Lots listés dans un RC au format Word, suivis d'un titre d'article | Intitulé exact de chaque lot | Partiel : le dernier lot absorbe le titre qui le suit |
| R12 | 2 — Analyse | RC qui écrit « Objet de la consultation : … » | Objet extrait | Partiel : reconnu sous la forme « Objet du marché », pas sous celle-ci |
| R13 | 2 — Analyse | Valider une information, en corriger une autre | Valeurs conservées, même après une nouvelle analyse | Réussi |
| R14 | 3 — Fiche | Fiche pré-remplie, choix du lot, décision GO avec commentaire | Fiche complète, décision datée et historisée | Réussi |
| R15 | 4 — Chiffrage | Importer les articles depuis la DPGF du DCE | Articles repris et classés par famille | Réussi |
| R16 | 4 — Chiffrage | Changer le coefficient du dossier, puis celui d'un article | Prix de vente et total recalculés selon la formule de SIE | Réussi |
| R17 | 5 — Fournisseurs | Demande de prix pour une famille d'articles | E-mail en brouillon et tableau Excel sans aucun prix de SIE | Réussi |
| R18 | 6 — Prix | Importer des devis Excel, Word et PDF | Lignes lues et rapprochées des articles | Réussi |
| R19 | 6 — Prix | Retenir le moins cher | Prix retenus repris dans le chiffrage | Réussi |
| R20 | 7 — DPGF | Télécharger la DPGF remplie, forcer un prix | Fichier de l'acheteur rempli, formules intactes, prix forcé prioritaire | Réussi |
| R21 | 8 — Planning | Proposer, modifier puis exporter le planning | Gantt cohérent avec le délai, export Excel | Réussi |
| R22 | 9 — Mémoire | Plan par critères, rédaction, export Word | Une section par sous-critère, \[À COMPLÉTER\] surligné | Réussi |
| R23 | 9 — Mémoire | Remplir le cadre de réponse de l'acheteur | Chaque rubrique remplie, rien d'écrasé | Partiel : rubriques reconnues si écrites « Sous-critère n° 2.1 », pas « 2.1 » seul |
| R24 | 9 — Mémoire | Proposition de texte par l'IA | Texte sourcé, manques signalés, aucun prix envoyé | Réussi (IA classique) |
| R25 | 10 — Dossier | Contrôle de conformité et export du ZIP | Bloquants signalés, ZIP séparant pièces à déposer et travail interne | Réussi |
| R26 | Plusieurs postes | Deux postes modifient deux consultations différentes | Aucune modification perdue | Réussi |
| R27 | Plusieurs postes | Deux postes modifient la même consultation | Le second est prévenu, rien n'est écrasé | Réussi |
| R28 | Administration | Supprimer une consultation | Fiche, données de travail et fichiers effacés, trace au journal | Réussi |
| R29 | Administration | Contrôle de la base sur les données réelles | Données orphelines listées, corrigées seulement sur clic | Réussi (2 demandes de test détectées) |
| R30 | Installation | Reprendre la base locale dans PostgreSQL | Toutes les données reprises, à l'identique | Réussi (1 617 documents, 785 articles) |
| R31 | Installation | Sauvegarde de nuit puis restauration | Données et fichiers restaurés | Non testé en conditions réelles : à faire à l'installation sur le serveur |
| R32 | Fournisseurs | Envoyer la demande de prix depuis l'outil | E-mail envoyé directement | Non fait : brouillon Outlook, choix validé par SIE |

## 3. Tests échoués, limites et pistes de résolution

Chaque point ci-dessous a été constaté pendant la recette. Aucun ne bloque l'usage : l'outil signale ce qu'il n'a pas su lire, et l'utilisateur corrige à la main.

| Réf. | Limite constatée | Effet pour l'utilisateur | Piste de résolution | Effort estimé |
| --- | --- | --- | --- | --- |
| R09 | Les PDF scannés (images sans texte) ne sont pas lus | La pièce est signalée « à lire à la main » | Ajouter une reconnaissance de texte (OCR) locale, par exemple Tesseract via ocrmypdf, sans envoi externe | 2 à 3 jours |
| R11 | Dans un RC Word, l'intitulé du dernier lot absorbe le titre qui suit | Intitulé du lot à corriger dans l'analyse | Arrêter la lecture d'un intitulé au premier saut de ligne ou au premier titre du document | 0,5 jour |
| R12 | « Objet de la consultation : » n'est pas reconnu | Objet à saisir à la main | Ajouter les formulations courantes (objet de la consultation, objet de l'accord-cadre, désignation) et les tester sur d'autres RC | 0,5 jour |
| R23 | Rubriques du cadre de réponse reconnues seulement sous la forme « Sous-critère n° x.y » | Cadre rempli partiellement, le reste à copier depuis le mémoire Word | Reconnaître aussi les numéros « 2.1 » seuls et les titres de rubrique | 1 jour |
| — | Lignes de devis trop différentes des articles (similarité inférieure à 0,4) laissées sans correspondance | Rapprochement à faire à la main | Écran de rapprochement manuel avec suggestions, et mémorisation des correspondances par fournisseur | 2 jours |
| R05 | Connexion par compte Windows non testée sur l'annuaire réel | Comptes locaux utilisés en attendant | Configuration avec le prestataire informatique ; prise en charge des groupes imbriqués de l'annuaire | 0,5 jour avec le prestataire |
| R31 | Sauvegarde et restauration non testées en conditions réelles | Risque de découvrir un problème le jour d'une panne | Restaurer une sauvegarde sur un poste de test dès l'installation, puis une fois par trimestre | 0,5 jour |
| R32 | Pas d'envoi direct des e-mails aux fournisseurs | Un clic de plus dans Outlook | Brancher la messagerie Microsoft 365 si SIE le souhaite plus tard | 1 à 2 jours |
| — | L'IA de l'équipe 1 (recherche dans les anciens dossiers de SIE) n'est pas encore branchée | L'outil utilise une IA classique, seulement pour les écrits | Brancher le service de l'équipe 1 à la place du fournisseur d'IA actuel, sans changer les écrans | 1 à 2 jours |
| — | Une partie du code de l'interface date des premières versions | Maintenance plus lente pour le prochain développeur | Réécrire écran par écran, en gardant les tests automatiques comme filet de sécurité | Au fil de l'eau |

## 4. Tests de prise en main par l'équipe projet

En plus de la recette écran par écran, l'équipe s'est mise à la place des futurs utilisateurs : un chargé d'affaires qui prépare une offre, deux collègues qui travaillent en même temps, un administrateur qui gère les accès. Chaque mise en situation part de zéro et va jusqu'au résultat attendu.

| N° | Mise en situation | Données | Ce qui a été vérifié | Constat | Suite donnée |
| --- | --- | --- | --- | --- | --- |
| U1 | Préparer une offre complète, de la réception du DCE au ZIP à déposer | Dossier fictif « Ville de Démoville », 6 lots | Les 10 étapes s'enchaînent ; chaque document produit s'ouvre dans Word ou Excel | Réussi. 3 défauts de lecture du DCE relevés (R11, R12, R23) | Corrections chiffrées en section 3 ; parcours filmé pour la vidéo de démonstration |
| U2 | Retrouver son travail après le passage à la nouvelle base | Copie des 5 consultations de SIE (1 617 documents, 785 articles) | Tous les écrans s'affichent comme avant la migration, aucune donnée perdue | Réussi | Script de migration conservé pour l'installation chez SIE |
| U3 | Deux collègues sur l'outil en même temps | Deux navigateurs, deux comptes | Modifications sur deux consultations différentes conservées ; sur la même, le second est prévenu et rien n'est écrasé | Réussi | Aucune |
| U4 | Un administrateur gère les accès | Comptes administrateur, chargé d'affaires, lecture seule | Création des comptes, droits de chaque rôle, accès coupé immédiatement, blocage après 5 erreurs | Réussi | Menu du compte et onglet Comptes simplifiés |
| U5 | Faire le ménage dans la base | Copie de la base réelle | Le contrôle de la base trouve les données orphelines sans rien effacer seul | Réussi : 2 demandes de test retrouvées | Correction appliquée sur confirmation |

La même grille servira aux séances avec les chargés d'affaires de SIE, sur une version d'essai alimentée uniquement de données de test.

## 5. Rejouer les tests et reprendre le projet

Les tests automatiques se lancent en une commande, sur une base de test vide créée pour l'occasion, sans toucher aux données de SIE :

```
./sie.sh tests
```

ou, sans le script :

```
docker compose -f docker-compose.tests.yml run --rm --build tests
```

Sur un poste de développement sans Docker, `python -m pytest tests -q` lance les mêmes tests sur SQLite.

Pour un développeur qui reprend le projet :

- toute modification passe d'abord par les tests ; un correctif s'accompagne d'un test qui reproduit le problème ;
- les dossiers réels de SIE ne sont jamais ajoutés au dépôt ; les tests qui en ont besoin s'ignorent seuls quand ils sont absents ;
- l'IA et l'annuaire sont simulés dans les tests : aucun appel externe, aucun compte réel ;
- la recette fonctionnelle (section 2) est à rejouer avant chaque mise en service, en complétant la colonne Résultat.

Documents de référence dans le dépôt : `README.md` (présentation et lancement), `deploiement/GUIDE_DEPLOIEMENT.md` (installation sur le serveur de SIE), `deploiement/VPS.md` (version d'essai en ligne), et le manuel utilisateur.
