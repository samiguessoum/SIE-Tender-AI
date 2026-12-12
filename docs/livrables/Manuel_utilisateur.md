# SIE Tender AI — Manuel utilisateur

Ce manuel explique comment préparer une réponse à un appel d'offres avec SIE Tender AI, de la réception du DCE au dépôt de l'offre.

## 1. Prise en main

**Se connecter.** Ouvrez l'adresse de l'outil dans votre navigateur (Chrome, Edge ou Firefox), au bureau ou par le VPN. Saisissez votre identifiant et votre mot de passe Windows. Une session dure 10 heures ; pour la fermer, cliquez sur vos initiales en haut à droite, puis sur « Se déconnecter ».

**L'écran.**

- À gauche, le menu : Tableau de bord, Consultations, puis les 10 étapes de la consultation ouverte, et Paramètres.
- En haut de chaque étape, la consultation ouverte (menu déroulant pour en changer), sa date de remise, et les 10 pastilles d'étapes : verte quand l'étape est terminée, orange quand elle est en cours.
- En haut à droite, l'indicateur « Enregistré » et vos initiales.

**L'enregistrement est automatique.** Il n'y a pas de bouton « Enregistrer » : chaque modification est enregistrée en quelques instants. Plusieurs personnes peuvent travailler en même temps. Si quelqu'un modifie la même consultation que vous au même moment, un message vous prévient et l'écran se recharge sur la version à jour.

**Les rôles.**

| Rôle | Ce qu'il permet |
| --- | --- |
| Lecture seule | Tout consulter et télécharger, sans rien modifier (un bandeau le rappelle, les champs sont grisés) |
| Chargé d'affaires | Préparer les réponses : toutes les étapes, les fournisseurs |
| Administrateur | En plus : paramètres, comptes, suppression d'une consultation, restauration, sauvegardes, contrôle de la base |

Votre rôle dépend du groupe Windows dans lequel le service informatique vous a placé.

## 2. Créer une consultation et suivre le tableau de bord

**Créer une consultation.**

1. Menu **Consultations**, bouton **＋ Nouvelle consultation**.
2. Saisissez la référence de l'acheteur (elle sert d'identifiant, par exemple MX25-132), l'intitulé, l'acheteur et la date limite de remise.
3. Cliquez sur **Ouvrir le dossier** : vous arrivez à l'étape 1, Pièces du DCE.

Le montant estimé et le statut se complètent ensuite dans la fiche de la consultation. L'intitulé, l'acheteur et la date se rempliront aussi depuis l'analyse du DCE.

**Le tableau de bord** montre en un coup d'œil :

- le nombre de consultations en préparation, les remises dans les 7 jours, les alertes du DCE ouvertes et les offres déposées (gagnées, perdues) ;
- la liste des consultations en préparation, triée par date de remise. Un clic sur une ligne ouvre la consultation à sa prochaine étape à faire.

Après la date de remise, indiquez le résultat directement dans la liste : Déposée, Gagnée, Perdue ou Abandonnée. Les consultations terminées passent dans la partie repliée « Déposées, terminées ou NO GO ».

**Supprimer une consultation** (administrateur) : bouton **Supprimer** dans Consultations, puis recopiez la référence pour confirmer. Tout est effacé définitivement : fiche, chiffrage, devis, planning, mémoire et fichiers. Seule la trace de la suppression reste dans le journal.

## 3. Comprendre le dossier : étapes 1 à 3

### Étape 1 — Pièces du DCE

1. Cliquez sur **Choisir un dossier complet** et sélectionnez le dossier du DCE tel que téléchargé, sous-dossiers compris (ou **Choisir des fichiers** pour quelques pièces).
2. Si le DCE contient des archives ZIP, cliquez sur **Extraire les archives**.
3. La carte **Pièces attendues** indique ce qui est présent (RC, CCAP, CCTP, DPGF, acte d'engagement, cadre de réponse…) et ce qui manque.
4. Cliquez sur **Analyser le DCE**.

Les PDF, Word et Excel sont lus. Les plans et les archives sont conservés sans être lus. Un PDF scanné, sans texte, est signalé par une alerte : lisez-le à la main. Si une pièce est mal reconnue, corrigez son type dans la liste.

### Étape 2 — Analyse du DCE

L'outil lit les pièces dans un ordre de priorité (questions-réponses, RC, CCAP, cadre de réponse, CCTP) et range les résultats en onglets : Synthèse, Critères & pièces exigées, Alertes, Clauses du CCAP, Questions-réponses, Lot.

- Chaque information affiche sa **source** (pièce et page). Cliquez dessus pour ouvrir la pièce à cet endroit.
- Cliquez sur **✓** pour valider une information, sur **✎** pour la corriger. Les informations validées servent ensuite partout (fiche, contrôle final).
- Les **alertes** (visite obligatoire, pièce illisible, clause particulière) se traitent une par une : à vérifier, traitée, sans objet.
- Si le DCE change (nouvelle pièce, réponses aux questions), cliquez sur **Relancer l'analyse**.

Pour aller plus loin, les boutons d'IA lisent le CCTP du lot retenu ou résument les questions-réponses. Leurs résultats sont des propositions à vérifier.

### Étape 3 — Fiche & GO / NO GO

La fiche de renseignement, au modèle de SIE, est pré-remplie depuis l'analyse : référence, objet, lieu, acheteur, maître d'œuvre, date limite, visite, contacts.

1. Relisez la carte **Éléments pour décider** : délai restant, visite, lots, qualifications demandées.
2. Dans la liste des lots, cochez le ou les lots auxquels SIE répond. Les étapes suivantes travaillent lot par lot.
3. Choisissez **GO** ou **NO GO** et ajoutez un commentaire. La décision est datée, signée et conservée dans l'historique.

L'outil n'a pas d'avis sur la décision : il rassemble les éléments, la décision revient au décideur. **Imprimer / PDF** produit la fiche pour une réunion.

## 4. Chiffrer : étapes 4 à 7

### Étape 4 — Chiffrage & métrés

Chaque article de la DPGF de l'acheteur devient une ligne de chiffrage, classée par famille (éclairage, distribution, courants faibles, sécurité incendie…).

1. Si le tableau est vide, importez les articles depuis la DPGF du DCE.
2. Dans **Paramètres de prix**, laissez le coefficient et le taux horaire vides pour reprendre ceux des Paramètres, ou saisissez des valeurs propres à ce dossier.
3. Pour chaque article, saisissez la quantité SIE (votre métré), les heures de main-d'œuvre par unité et le prix fournisseur. Un coefficient saisi sur une ligne prime sur celui du dossier.
4. Cochez les lignes vérifiées.

Le prix de vente se calcule tout seul : **prix fournisseur × (1 + coefficient) + heures × taux horaire**. Le total du lot se met à jour à chaque saisie. Les prix fournisseurs retenus à l'étape 6 arrivent ici automatiquement.

### Étape 5 — Consultation fournisseurs

1. Dans **Nouvelle demande de prix**, cochez les articles à faire chiffrer : une famille entière d'un clic, ou article par article en dépliant la famille.
2. Choisissez le fournisseur (enregistré dans Paramètres › Fournisseurs) et son contact, puis la date de réponse souhaitée.
3. Relisez le message proposé. Il est modifiable, et son modèle se règle dans Paramètres › Règles et modèles.
4. Cliquez sur **Brouillon** : l'e-mail s'ouvre dans Outlook avec le tableau Excel en pièce jointe. Envoyez-le depuis Outlook.

Le tableau Excel ne contient ni vos prix ni vos coefficients, seulement les articles et les quantités à chiffrer.

### Étape 6 — Prix fournisseurs

1. Importez chaque devis reçu (Excel, Word ou PDF), en le rattachant à sa demande.
2. Vérifiez les lignes lues : chaque ligne du devis est rapprochée d'un article. Corrigez un rapprochement douteux, puis validez avec **✓**.
3. Dans **Comparatif et prix retenu**, comparez les fournisseurs article par article (filtre « Plusieurs offres » pour ne voir que les articles en concurrence). Cliquez sur un prix pour le retenir, ou sur **Retenir le moins cher** pour tout le lot.

Le prix retenu remplace le prix fournisseur dans le chiffrage. Un prix saisi à la main n'est jamais écrasé sans confirmation.

### Étape 7 — DPGF

La DPGF est le fichier de prix remis à l'acheteur. Chaque poste reprend la quantité et le prix unitaire de vente du chiffrage.

1. Vérifiez le compteur de postes complets et les postes signalés.
2. Si besoin, forcez une quantité ou un prix sur une ligne, par exemple après une négociation. La valeur forcée prime sur le chiffrage.
3. Cliquez sur **Télécharger la DPGF remplie**.

Le fichier produit est une copie du fichier de l'acheteur, formules et mise en forme comprises : le fichier d'origine n'est jamais modifié. Ouvrez-le dans Excel pour un dernier contrôle avant le dépôt.

## 5. Planifier, rédiger, déposer : étapes 8 à 10

### Étape 8 — Planning

1. Dans **Paramètres**, vérifiez le délai lu dans le DCE, la durée totale en semaines, la date de démarrage prévue et l'effectif moyen.
2. Cliquez sur **Nouvelle proposition** : l'outil répartit les tâches en trois blocs (préparation, travaux, réception), en donnant aux travaux une durée proportionnelle au poids de chaque famille dans le chiffrage.
3. Si besoin, demandez à l'IA de relever les contraintes de délai écrites dans les pièces (périodes interdites, phasage, site occupé).
4. Ajustez chaque tâche : nom, semaine de début, durée. Les flèches changent l'ordre, ◆ marque un jalon, ✕ supprime une tâche, **＋ Tâche** en ajoute une.
5. Validez le planning, puis cliquez sur **Exporter en Excel** pour obtenir le Gantt au format des plannings de SIE.

### Étape 9 — Mémoire technique

**Construire le plan.** Le plan se construit à partir des critères notés du RC, avec une section par sous-critère et son poids. Il peut aussi suivre la trame SIE, ou le plan imposé par le cadre de réponse de l'acheteur.

**Rédiger une section.** Ouvrez-la, puis au choix :

- écrivez directement ;
- insérez un **contenu SIE réutilisable** (présentation de l'entreprise, moyens, qualité, sécurité) ;
- cliquez sur **Proposer un texte (IA)** : l'IA rédige une proposition à partir du DCE et des anciens mémoires de SIE.

Relisez toujours une proposition de l'IA. Ce que l'IA ne peut pas savoir est marqué **\[À COMPLÉTER\]** et surligné en jaune dans le Word : complétez-le ou supprimez-le. Changez ensuite le statut de la section (à rédiger, rédigée, validée). Le compteur indique les sections rédigées et validées, et le volume estimé en pages, à comparer à la limite du RC.

**Remplir le cadre de réponse.** Si l'acheteur impose un cadre de réponse, la carte **Cadre de réponse de l'acheteur** associe chaque rubrique à une section du mémoire. **Cadre rempli (Word)** produit une copie du cadre avec vos textes et l'identité de SIE ; le cadre d'origine n'est pas modifié. Le mémoire complet s'exporte aussi en Word, avec page de garde et planning.

L'onglet **Bibliothèque des anciens mémoires** contient les mémoires de SIE qui servent d'exemples à l'IA ; ajoutez-y les mémoires des affaires gagnées.

### Étape 10 — Dossier & dépôt

1. Vérifiez la carte **Pièces produites par l'outil** : DPGF remplie, cadre de réponse rempli, mémoire, planning. Chacune est « Prête » ou « À revoir », avec un lien vers son étape.
2. Parcourez le **contrôle de conformité** : chaque pièce et chaque exigence du RC est vérifiée. Si un point est volontairement écarté, justifiez-le.
3. Faites valider le dossier sur les plans technique, financier et administratif.
4. Cliquez sur **Exporter le dossier à déposer (ZIP)**.

Le ZIP sépare ce qui part chez l'acheteur (dossier « 1\_A\_DEPOSER ») de ce qui reste chez SIE (« 2\_TRAVAIL\_INTERNE »), avec une note de lecture. Le dépôt sur la plateforme de l'acheteur se fait ensuite à la main, par la personne habilitée.

## 6. Paramètres et administration

Le menu **Paramètres** regroupe ce qui sert à toutes les consultations.

| Onglet | Ce qu'on y fait | Qui |
| --- | --- | --- |
| Fournisseurs | Fiches fournisseurs (nom, spécialités, contacts avec e-mail), export Excel de la liste | Chargés d'affaires |
| Équipe SIE, Visites de site | Personnes de SIE et personnes disponibles pour les visites | Chargés d'affaires |
| Entreprise | Identité de SIE recopiée dans les documents : raison sociale, adresse, SIRET, contact, pied de page | Administrateurs |
| Règles et modèles | Coefficient et taux horaire par défaut, familles d'articles et mots qui les reconnaissent, modèle du message aux fournisseurs | Administrateurs |
| Import / export | Sauvegarde téléchargeable, export et import des paramètres | Administrateurs |
| Comptes | Personnes ayant accès, rôle, dernière connexion ; couper ou rétablir un accès | Administrateurs |
| Système | Contrôle de la base, historique des versions et restauration | Administrateurs |

**Donner ou retirer un accès.** L'accès se règle par les groupes Windows (SIE-Tender-Admin, SIE-Tender-Charge, SIE-Tender-Lecture) : demandez-le au service informatique. Pour couper un accès immédiatement, sans toucher au compte Windows, utilisez **Couper l'accès** dans Paramètres › Comptes. La personne est déconnectée aussitôt.

**Contrôle de la base** (Paramètres › Système). Il signale les données restées d'une consultation supprimée, les données rattachées à un lot absent de la fiche, les demandes ou devis sans fiche fournisseur, et les fichiers manquants. Rien n'est corrigé sans votre clic et votre confirmation.

**Revenir en arrière.** L'historique des versions (Paramètres › Système) permet de restaurer l'état de l'outil à un moment précis, par exemple après une fausse manipulation. En cas de panne du serveur, le service informatique restaure la sauvegarde de la nuit, conservée 30 jours sur le NAS.

## 7. Bonnes pratiques et questions fréquentes

**Bonnes pratiques**

- Déposez le DCE complet dès sa réception, puis relancez l'analyse à chaque nouvelle pièce ou réponse aux questions.
- Validez les informations clés de l'analyse (date limite, visite, critères) : elles alimentent la fiche et le contrôle final.
- Ne déposez jamais une DPGF ou un mémoire sans l'avoir ouvert et relu dans Excel ou Word.
- Ajoutez les mémoires des affaires gagnées à la bibliothèque : les propositions de l'IA s'améliorent avec eux.
- Gardez les fiches fournisseurs à jour (contacts, e-mails) : les demandes de prix s'en servent.

**Questions fréquentes**

**Une information de l'analyse est fausse.** Cliquez sur sa source pour vérifier dans la pièce, puis sur ✎ pour la corriger. La valeur corrigée est conservée même si l'analyse est relancée.

**Une pièce n'est pas lue.** C'est probablement un PDF scanné, sans texte : une alerte le signale. Lisez-le à la main et reportez les informations utiles dans l'analyse.

**Le devis d'un fournisseur est mal rapproché.** Corrigez l'article associé à la ligne dans la vérification du devis, avant de retenir les prix.

**Le message « Modification simultanée » est apparu.** Quelqu'un a modifié la même consultation en même temps que vous. Vos dernières modifications sur cette consultation n'ont pas été enregistrées, le reste l'a été. L'écran affiche la version à jour : refaites votre modification.

**Le message « Session expirée » est apparu.** Votre session de 10 heures est terminée : reconnectez-vous.

**Je ne peux rien modifier.** Votre compte est en lecture seule (un bandeau l'indique). Demandez un accès chargé d'affaires à un administrateur.

**Que part-il vers l'IA ?** Uniquement des extraits de texte nécessaires aux écrits : passages du DCE et de vos anciens mémoires. Jamais vos prix, vos devis, la DPGF ni les pièces de candidature.

**L'outil ne répond plus.** Rechargez la page. Si le problème continue, prévenez le service informatique : il peut vérifier l'état de l'outil et le redémarrer en une commande.
