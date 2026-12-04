# SIE Tender Intelligence — installation sur le serveur de SIE

Guide pour le prestataire informatique. L'application tourne dans une **machine virtuelle Linux sur le serveur
Windows de SIE** (Lenovo ThinkSystem ST250 V2, Windows Server 2025 Standard), avec Docker : une base PostgreSQL,
l'application et un serveur HTTPS (Caddy). Elle n'est accessible que depuis le réseau de SIE et par son VPN.

```
Postes SIE / VPN ──HTTPS──> Caddy ──> application (Python) ──> PostgreSQL
                                          │
                                          └── fichiers (DCE, devis, pièces)   ──sauvegarde nocturne──> NAS Synology
```

## 1. Machine virtuelle (Hyper-V)

| Réglage | Valeur |
| --- | --- |
| Génération | 2, démarrage sécurisé « Autorité de certification UEFI Microsoft » |
| Système | Ubuntu Server 24.04 LTS |
| Processeurs | 4 virtuels |
| Mémoire | 16 Go, mémoire dynamique désactivée |
| Disque | 250 Go (VHDX dynamique) sur le volume RAID SAS |
| Réseau | commutateur externe, adresse IP fixe |

La licence Windows Server 2025 Standard couvre 2 machines virtuelles.

Dans le DNS de l'Active Directory, créer un enregistrement A : `sie-tender.<domaine interne>` → IP de la VM.

## 2. Système et Docker

```bash
sudo apt update && sudo apt -y upgrade
sudo apt -y install unattended-upgrades rsync cifs-utils git
# Docker Engine (dépôt officiel)
curl -fsSL https://get.docker.com | sudo sh
sudo usermod -aG docker $USER      # se reconnecter ensuite
# Pare-feu : HTTPS pour le réseau SIE et le VPN, SSH pour l'administration
sudo ufw allow from <réseau SIE>/24 to any port 80,443 proto tcp
sudo ufw allow from <réseau VPN> to any port 80,443 proto tcp
sudo ufw allow from <poste d'administration> to any port 22 proto tcp
sudo ufw enable
```

Ne jamais publier les ports 80/443 de cette machine sur Internet : l'accès à distance passe par le VPN de SIE.

## 3. Application

```bash
sudo mkdir -p /srv/sie-tender && sudo chown $USER /srv/sie-tender
git clone <dépôt privé> /srv/sie-tender/app        # ou copie d'une archive fournie
cd /srv/sie-tender/app
cp .env.exemple .env && chmod 600 .env
nano .env        # SIE_DOMAINE, POSTGRES_PASSWORD (openssl rand -base64 32), SIE_DONNEES=/srv/sie-tender/donnees, clé IA
mkdir -p /srv/sie-tender/donnees/fichiers && sudo chown 1000:1000 /srv/sie-tender/donnees/fichiers   # l'application tourne sous l'utilisateur 1000
docker compose up -d --build
docker compose ps                                   # db, app et caddy « healthy » / « running »
curl -k https://sie-tender.<domaine>/api/health     # « base » doit valoir « postgresql »
```

Vérification complète (base de test jetable, sans toucher aux données) :

```bash
docker compose -f docker-compose.tests.yml run --rm --build tests && docker compose -f docker-compose.tests.yml down
```

## 4. Certificat HTTPS

Caddy crée sa propre autorité de certification (`tls internal`). Pour que les navigateurs l'acceptent sans alerte,
au choix :

- déployer par GPO le certificat racine `/srv/sie-tender/donnees/caddy/pki/authorities/local/root.crt` dans
  « Autorités de certification racines de confiance » des postes ;
- ou émettre un certificat avec l'autorité de certification Active Directory, le copier dans
  `/srv/sie-tender/donnees/caddy/certs/` et remplacer `tls internal` dans `deploiement/Caddyfile` par
  `tls /data/certs/sie-tender.crt /data/certs/sie-tender.key`.

## 5. Reprise des données du poste actuel (Mac)

Sur le Mac, fermer l'application, puis copier sur la VM le dossier `~/SIE_data` (base `sie.db` + dossier `files`) :

```bash
# sur la VM
mkdir -p /srv/sie-tender/donnees/fichiers
rsync -a <mac>:SIE_data/files/ /srv/sie-tender/donnees/fichiers/files/
mkdir -p /tmp/import && scp '<mac>:SIE_data/sie.db*' /tmp/import/       # la base ET son journal sie.db-wal
cd /srv/sie-tender/app
docker compose run --rm -v /tmp/import:/import:ro app python outils/migrer_vers_postgres.py /import/sie.db
docker compose restart app       # recalcule les chemins des fichiers
```

La clé IA ne se copie pas depuis le Mac : elle va dans `.env` (`OPENAI_API_KEY`).

## 6. Sauvegardes (NAS Synology)

1. Sur le Synology, créer un dossier partagé `sie-tender` et un compte dédié avec droits d'écriture.
2. Sur la VM, monter le partage :
   ```bash
   sudo mkdir -p /mnt/synology
   printf 'username=<compte>\npassword=<mot de passe>\n' | sudo tee /root/.synology && sudo chmod 600 /root/.synology
   echo '//<ip synology>/sie-tender /mnt/synology cifs credentials=/root/.synology,uid=1000,gid=1000,iocharset=utf8,_netdev 0 0' | sudo tee -a /etc/fstab
   sudo mount -a
   ```
3. Planifier la sauvegarde nocturne (`crontab -e`) :
   ```
   0 2 * * * SIE_SAUVEGARDES=/mnt/synology/backups /srv/sie-tender/app/deploiement/sauvegarde.sh >> /var/log/sie-sauvegarde.log 2>&1
   ```
   Elle exporte la base (30 jours gardés) et copie les fichiers.
4. Copie hors des locaux : tâche Hyper Backup du Synology (disque USB rangé ailleurs, ou stockage cloud chiffré),
   au moins une fois par semaine.
5. Une fois par mois, tester une restauration sur une VM de test : `deploiement/restaurer.sh <fichier .dump>`.

## 7. Mises à jour de l'application

```bash
# 1. point de contrôle Hyper-V de la VM (retour arrière en une minute)
cd /srv/sie-tender/app
git pull
docker compose up -d --build
docker compose -f docker-compose.tests.yml run --rm --build tests && docker compose -f docker-compose.tests.yml down
curl -k https://sie-tender.<domaine>/api/health
```

Le schéma de la base est mis à jour automatiquement par l'application au démarrage.

## 8. Exploitation

| Besoin | Commande |
| --- | --- |
| État des services | `docker compose ps` |
| Journal de l'application | `docker compose logs -f app` |
| Redémarrer | `docker compose restart app` |
| Espace disque | `df -h /srv` |
| Sauvegarde ponctuelle | `deploiement/sauvegarde.sh` |

## 9. Connexion avec les comptes Windows (Active Directory)

Chaque personne se connecte avec son identifiant et son mot de passe Windows. Le serveur les vérifie auprès d'un
contrôleur de domaine en **LDAPS** (port 636, chiffré) ; le mot de passe n'est jamais enregistré. Aucun compte de service
n'est nécessaire : c'est le compte de la personne qui lit sa propre fiche dans l'annuaire.

**À faire par le prestataire informatique**

1. Créer trois groupes de sécurité (noms modifiables dans `.env`) et y placer les personnes :
   | Groupe | Rôle dans l'outil |
   | --- | --- |
   | `SIE-Tender-Admin` | Administrateur : paramètres, comptes, suppressions, sauvegardes, restauration |
   | `SIE-Tender-Charge` | Chargé d'affaires : prépare les réponses (tout sauf ce qui précède) |
   | `SIE-Tender-Lecture` | Lecture seule : consulte sans rien modifier |
   Une personne dans aucun de ces groupes n'a pas accès. Si elle est dans plusieurs, le rôle le plus élevé l'emporte.
   Seule l'appartenance **directe** compte (pas les groupes imbriqués).
2. Vérifier que LDAPS est actif sur au moins un contrôleur de domaine et que la VM le joint :
   `openssl s_client -connect dc1.sie.local:636 -brief </dev/null`
3. Exporter le certificat de l'autorité de certification qui a signé celui du contrôleur (format PEM, Base-64) et le
   déposer dans `/srv/sie-tender/donnees/certificats/ca-sie.pem`.
4. Renseigner dans `.env` : `SIE_AUTH=ldap`, `SIE_LDAP_URL`, `SIE_LDAP_DOMAINE`, `SIE_LDAP_BASE`, `SIE_LDAP_CA`
   (voir `.env.exemple`), puis `docker compose up -d`.

**Vérifier** : se connecter sur `https://<SIE_DOMAINE>` avec un compte de chaque groupe. Les refus et les erreurs de
l'annuaire sont visibles dans le journal : `docker compose logs app` et Paramètres › Système › Comptes.

**Couper un accès** : retirer la personne des groupes (effet à sa prochaine connexion), ou, immédiatement,
Paramètres › Système › Comptes › « Couper l'accès ». Une session dure 10 heures.

**Essai sans annuaire** (`SIE_AUTH=locale`) : créer le premier administrateur avec
`docker compose exec app python outils/compte_local.py <identifiant> --role admin --nom "Prénom Nom"` ;
les autres comptes se créent ensuite dans Paramètres › Système › Comptes.
