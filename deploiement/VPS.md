# Hébergement d'essai sur un VPS

Pour la période de tests avec les équipes de SIE, avant l'installation sur leur serveur. L'outil tourne dans Docker
à côté des autres logiciels du VPS ; le proxy HTTPS déjà en place (ports 80/443) lui transmet le sous-domaine.
Connexion par comptes locaux (identifiant + mot de passe d'au moins 12 caractères), créés par un administrateur.

```
Internet ──HTTPS──> proxy du VPS (nginx / Caddy / Traefik) ──> 127.0.0.1:8090 ──> application ──> PostgreSQL (interne)
```

## Première installation (une fois)

1. **DNS** : chez le gestionnaire du domaine, un enregistrement `A` : le sous-domaine choisi (ex. `sie.mondomaine.fr`) → IP publique du VPS.
2. **Clé de déploiement** (lecture seule sur le dépôt privé), sur le VPS :
   ```bash
   ssh-keygen -t ed25519 -f ~/.ssh/sie_deploy -N "" -C "vps-sie-tender"
   cat ~/.ssh/sie_deploy.pub
   ```
   GitHub › dépôt SIE-Tender-AI › Settings › Deploy keys › Add deploy key : coller la clé, **sans** cocher
   « Allow write access ». Puis :
   ```bash
   printf 'Host github-sie\n  HostName github.com\n  User git\n  IdentityFile ~/.ssh/sie_deploy\n  IdentitiesOnly yes\n' >> ~/.ssh/config
   git clone github-sie:samiguessoum/SIE-Tender-AI.git ~/sie-tender && cd ~/sie-tender
   ```
3. **Installer** : `./sie.sh installer` (domaine, port interne libre, mot de passe de base aléatoire, démarrage,
   premier compte administrateur), puis ajouter au proxy la configuration affichée (`./sie.sh proxy` la réaffiche)
   et obtenir le certificat Let's Encrypt.
4. Ouvrir l'adresse `https://` du sous-domaine, se connecter, créer les comptes des testeurs dans Paramètres › Comptes.
5. Sauvegarde de nuit : `crontab -e` et la ligne affichée à la fin de l'installation.

## Au quotidien

| Besoin | Commande |
| --- | --- |
| Installer les nouveautés poussées sur GitHub | `./sie.sh maj` |
| Voir si tout va bien | `./sie.sh etat` |
| Suivre le journal | `./sie.sh journaux` |
| Sauvegarder maintenant | `./sie.sh sauvegarder` |
| Revenir à une sauvegarde | `./sie.sh restaurer sauvegardes/AAAA-MM-JJ_HHMM` |
| Créer un compte / changer un mot de passe | `./sie.sh compte j.dupont charge` |

`./sie.sh maj` sauvegarde d'abord, récupère les nouveautés, reconstruit et redémarre ; si la nouvelle version ne répond
pas, il remet la précédente tout seul. Le schéma de la base évolue automatiquement au démarrage : en cas de retour
arrière après un changement de schéma, la sauvegarde faite juste avant permet de tout remettre comme avant.

## Sécurité

- L'application n'écoute que sur 127.0.0.1 (ou la passerelle Docker si le proxy est dans Docker) : rien n'est
  joignable sans passer par le proxy HTTPS ; la base n'a aucun port ouvert.
- Cookies de session « Secure » et « HttpOnly », sessions de 10 h, 5 essais de connexion par 10 minutes,
  en-têtes de sécurité (HSTS, anti-iframe, nosniff).
- `.env` (mot de passe de la base, clé IA) et `sauvegardes/` sont lisibles par le seul propriétaire et jamais publiés.
- Pour la période d'essai : données de test uniquement (accord de SIE).
