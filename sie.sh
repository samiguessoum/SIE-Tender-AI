#!/usr/bin/env bash
# SIE Tender Intelligence — exploitation sur un VPS (hébergement d'essai, à côté d'autres logiciels).
#
#   ./sie.sh installer            première installation (réglages, démarrage, compte administrateur)
#   ./sie.sh maj                  sauvegarde, git pull, reconstruction, redémarrage ; retour arrière si ça ne répond pas
#   ./sie.sh etat                 conteneurs, version, santé, place occupée, dernière sauvegarde
#   ./sie.sh journaux             journal de l'application en direct (Ctrl+C pour sortir)
#   ./sie.sh sauvegarder          base + fichiers dans ./sauvegardes (14 dernières gardées)
#   ./sie.sh restaurer <dossier>  remet une sauvegarde (la situation actuelle est sauvegardée avant)
#   ./sie.sh compte <identifiant> [admin|charge|lecture]   crée un compte ou change son mot de passe
#   ./sie.sh proxy                configuration à ajouter au proxy HTTPS du VPS
#   ./sie.sh demarrer | arreter   démarrage / arrêt propre
#   ./sie.sh tests                tests automatiques sur une base jetable
set -euo pipefail
cd "$(dirname "$(readlink -f "$0")")"

FICHIER_COMPOSE=docker-compose.vps.yml
VERSION_FICHIER=.sie_version
GARDER_SAUVEGARDES=14

rouge() { printf '\033[31m%s\033[0m\n' "$*"; }
vert() { printf '\033[32m%s\033[0m\n' "$*"; }
info() { printf '\033[36m→ %s\033[0m\n' "$*"; }
stop() { rouge "✗ $*"; exit 1; }

charger_env() {
  [ -f .env ] || stop "Fichier .env absent : lancez d'abord ./sie.sh installer"
  set -a; . ./.env; set +a
  SIE_PORT="${SIE_PORT:-8090}"; SIE_ECOUTE="${SIE_ECOUTE:-127.0.0.1}"
  export SIE_VERSION="${SIE_VERSION:-$(cat "$VERSION_FICHIER" 2>/dev/null || echo latest)}"
}
dc() { docker compose -f "$FICHIER_COMPOSE" --env-file .env "$@"; }

attendre_sante() {   # attend que l'application réponde (90 s au plus)
  for _ in $(seq 1 45); do
    if curl -fsS "http://${SIE_ECOUTE}:${SIE_PORT}/api/health" 2>/dev/null | grep -q '"postgresql"'; then return 0; fi
    sleep 2
  done
  return 1
}

prerequis() {
  command -v docker >/dev/null || stop "Docker n'est pas installé (https://docs.docker.com/engine/install/)"
  docker compose version >/dev/null 2>&1 || stop "Docker Compose v2 manquant (paquet docker-compose-plugin)"
  for c in git curl openssl; do command -v "$c" >/dev/null || stop "Commande manquante : $c"; done
  docker info >/dev/null 2>&1 || stop "Docker ne répond pas pour cet utilisateur (groupe docker ? sudo ?)"
}

port_libre() { ! ss -Htln 2>/dev/null | awk '{print $4}' | grep -qE "[:.]$1\$"; }

# ----------------------------------------------------------------------------------------------- installer
cmd_installer() {
  prerequis
  if [ -f .env ]; then
    info "Fichier .env déjà présent : réglages conservés."
  else
    read -rp "Nom de domaine de l'outil (ex. sie.mondomaine.fr) : " dom; [ -n "$dom" ] || stop "Nom de domaine obligatoire"
    port=8090; while ! port_libre "$port"; do port=$((port + 1)); done
    read -rp "Port interne de l'application [$port] : " p; port="${p:-$port}"
    port_libre "$port" || stop "Le port $port est déjà utilisé sur ce VPS"
    umask 077
    cat > .env <<EOF
# Réglages de SIE Tender AI sur ce VPS (créé par ./sie.sh installer le $(date +%F)). Ne pas publier ce fichier.
SIE_DOMAINE=$dom
# l'application n'écoute que sur cette adresse : 127.0.0.1 si le proxy tourne directement sur le VPS,
# 172.17.0.1 (passerelle Docker) si le proxy tourne lui-même dans Docker
SIE_ECOUTE=127.0.0.1
SIE_PORT=$port
SIE_DONNEES=./donnees
POSTGRES_PASSWORD=$(openssl rand -hex 24)
# Clé de l'API d'IA (rédaction du mémoire) : à renseigner soi-même, jamais dans le dépôt
OPENAI_API_KEY=
OPENAI_MODEL=
EOF
    chmod 600 .env
    vert "✓ .env créé (mot de passe de la base aléatoire)."
  fi
  charger_env
  mkdir -p "${SIE_DONNEES:-./donnees}/postgres" "${SIE_DONNEES:-./donnees}/fichiers" sauvegardes
  if [ "$(stat -c %u "${SIE_DONNEES:-./donnees}/fichiers")" != 1000 ]; then
    info "Droits du dossier des fichiers pour l'application (utilisateur 1000)"
    chown 1000:1000 "${SIE_DONNEES:-./donnees}/fichiers" 2>/dev/null || sudo chown 1000:1000 "${SIE_DONNEES:-./donnees}/fichiers"
  fi
  export SIE_VERSION="$(git rev-parse --short HEAD)"
  info "Construction et démarrage (version $SIE_VERSION)…"
  dc build app && dc up -d
  echo "$SIE_VERSION" > "$VERSION_FICHIER"
  attendre_sante || { dc logs --tail 60 app; stop "L'application ne répond pas : voir le journal ci-dessus"; }
  vert "✓ Application démarrée sur http://${SIE_ECOUTE}:${SIE_PORT} (accessible seulement depuis le VPS)."
  if ! dc exec -T db psql -U sie -d sie -tAc "SELECT 1 FROM comptes WHERE role='admin' AND actif=1 LIMIT 1" | grep -q 1; then
    echo; info "Création du premier compte administrateur"
    read -rp "Identifiant : " ident; read -rp "Nom affiché : " nom
    dc exec app python outils/compte_local.py "$ident" --role admin --nom "$nom"
  fi
  echo; cmd_proxy
  echo; info "Sauvegarde automatique chaque nuit à 3 h (à ajouter avec crontab -e) :"
  echo "  0 3 * * * $(pwd)/sie.sh sauvegarder >> $(pwd)/sauvegardes/journal.txt 2>&1"
}

# ----------------------------------------------------------------------------------------------- mise à jour
cmd_maj() {
  prerequis; charger_env
  git diff --quiet && git diff --cached --quiet || stop "Des fichiers du dépôt ont été modifiés sur le VPS (git status) : mise à jour annulée"
  avant="$(git rev-parse HEAD)"; version_avant="$SIE_VERSION"
  info "Recherche des nouveautés…"
  git fetch -q origin
  if [ "$(git rev-parse HEAD)" = "$(git rev-parse '@{u}')" ] && [ "${1:-}" != "--forcer" ]; then
    vert "✓ Déjà à jour ($(git log -1 --format='%h %s'))."; return 0
  fi
  git --no-pager log --oneline HEAD..'@{u}' | sed 's/^/   nouveau : /'
  info "Sauvegarde avant mise à jour…"
  cmd_sauvegarder
  git pull -q --ff-only || stop "git pull impossible (historique divergent) : rien n'a été changé"
  export SIE_VERSION="$(git rev-parse --short HEAD)"
  info "Construction de la version $SIE_VERSION…"
  if ! dc build app; then
    git reset -q --hard "$avant"; stop "La construction a échoué : le dépôt est revenu à la version précédente, l'application n'a pas été arrêtée"
  fi
  dc up -d
  if attendre_sante; then
    echo "$SIE_VERSION" > "$VERSION_FICHIER"
    vert "✓ Mise à jour faite : $(git log -1 --format='%h %s')"
    # on garde les 3 dernières versions de l'image pour pouvoir revenir en arrière rapidement
    docker image ls sie-tender --format '{{.Tag}}' | grep -vE "^(latest|tests|$SIE_VERSION|$version_avant)$" | tail -n +2 \
      | xargs -r -I{} docker image rm -f "sie-tender:{}" >/dev/null 2>&1 || true
  else
    rouge "✗ La nouvelle version ne répond pas. Retour à la version précédente ($version_avant)…"
    dc logs --tail 40 app || true
    git reset -q --hard "$avant"
    export SIE_VERSION="$version_avant"; dc up -d
    attendre_sante && vert "✓ Version précédente rétablie." || rouge "La version précédente ne répond pas non plus : ./sie.sh restaurer avec la sauvegarde d'avant mise à jour"
    exit 1
  fi
}

# ----------------------------------------------------------------------------------------------- état
cmd_etat() {
  charger_env
  dc ps
  echo; echo "Version   : $(git log -1 --format='%h — %s (%cd)' --date=format:'%d/%m/%Y %H:%M')"
  if curl -fsS "http://${SIE_ECOUTE}:${SIE_PORT}/api/health" >/dev/null 2>&1; then vert "Santé     : l'application répond"; else rouge "Santé     : l'application ne répond pas"; fi
  echo "Données   : $(du -sh "${SIE_DONNEES:-./donnees}" 2>/dev/null | cut -f1) ; disque libre : $(df -h . | awk 'NR==2{print $4}')"
  derniere="$(ls -1d sauvegardes/20* 2>/dev/null | tail -1)"
  echo "Sauvegarde: ${derniere:-aucune}"
}

cmd_journaux() { charger_env; dc logs -f --tail 200 app; }

# ----------------------------------------------------------------------------------------------- sauvegardes
cmd_sauvegarder() {
  charger_env
  d="sauvegardes/$(date +%F_%H%M)"; mkdir -p "$d"; chmod 700 sauvegardes "$d"
  dc exec -T db pg_dump -U sie -Fc sie > "$d/base.dump.tmp" && mv "$d/base.dump.tmp" "$d/base.dump"
  tar czf "$d/fichiers.tar.gz" -C "${SIE_DONNEES:-./donnees}" fichiers
  git rev-parse --short HEAD > "$d/version.txt"
  ls -1d sauvegardes/20* | head -n -"$GARDER_SAUVEGARDES" | xargs -r rm -rf
  vert "✓ Sauvegarde : $d ($(du -sh "$d" | cut -f1))"
}

cmd_restaurer() {
  charger_env
  d="${1:-}"; [ -n "$d" ] && [ -f "$d/base.dump" ] || { ls -1d sauvegardes/20* 2>/dev/null; stop "Indiquez un dossier de sauvegarde (liste ci-dessus)"; }
  rouge "La base et les fichiers actuels vont être remplacés par $d."
  read -rp "Tapez RESTAURER pour confirmer : " ok; [ "$ok" = RESTAURER ] || stop "Annulé"
  info "Sauvegarde de la situation actuelle d'abord…"; cmd_sauvegarder
  dc stop app
  dc exec -T db pg_restore -U sie -d sie --clean --if-exists --no-owner < "$d/base.dump"
  f="${SIE_DONNEES:-./donnees}/fichiers"
  mv "$f" "$f.avant_restauration_$(date +%F_%H%M)"; mkdir -p "$f"
  tar xzf "$d/fichiers.tar.gz" -C "${SIE_DONNEES:-./donnees}"
  chown -R 1000:1000 "$f" 2>/dev/null || sudo chown -R 1000:1000 "$f"
  dc start app
  attendre_sante && vert "✓ Restauration faite. Les anciens fichiers sont gardés à côté (.avant_restauration_…)." || stop "L'application ne répond pas après restauration"
}

cmd_compte() {
  charger_env
  [ -n "${1:-}" ] || stop "Usage : ./sie.sh compte <identifiant> [admin|charge|lecture]"
  read -rp "Nom affiché (laisser vide pour ne pas changer) : " nom
  dc exec app python outils/compte_local.py "$1" --role "${2:-charge}" ${nom:+--nom "$nom"}
}

# ----------------------------------------------------------------------------------------------- proxy
cmd_proxy() {
  charger_env
  cible="http://${SIE_ECOUTE}:${SIE_PORT}"
  proc="$(ss -Htlnp 2>/dev/null | awk '$4 ~ /:443$/' | grep -oE '"[^"]+"' | head -1 | tr -d '"' || true)"
  [ -z "$proc" ] && proc="$(sudo -n ss -Htlnp 2>/dev/null | awk '$4 ~ /:443$/' | grep -oE '"[^"]+"' | head -1 | tr -d '"' || true)"
  info "Proxy HTTPS détecté sur le port 443 : ${proc:-inconnu (lancer avec sudo pour le voir)}"
  echo "   DNS : un enregistrement A « ${SIE_DOMAINE} » vers l'adresse IP publique du VPS."
  echo "   Réglages communs : en-têtes Host, X-Forwarded-For, X-Forwarded-Proto ; envois jusqu'à 600 Mo ; délai 15 min."
  case "$proc" in
    nginx*)
      cat <<EOF

# /etc/nginx/sites-available/${SIE_DOMAINE}   puis : sudo ln -s ../sites-available/${SIE_DOMAINE} /etc/nginx/sites-enabled/
#                                                     sudo nginx -t && sudo systemctl reload nginx
#                                                     sudo certbot --nginx -d ${SIE_DOMAINE}      (certificat Let's Encrypt)
server {
    listen 80;
    server_name ${SIE_DOMAINE};
    client_max_body_size 600m;
    location / {
        proxy_pass ${cible};
        proxy_set_header Host \$host;
        proxy_set_header X-Forwarded-For \$proxy_add_x_forwarded_for;
        proxy_set_header X-Forwarded-Proto \$scheme;
        proxy_request_buffering off;
        proxy_read_timeout 900s;
        proxy_send_timeout 900s;
    }
}
EOF
      ;;
    caddy*)
      cat <<EOF

# À ajouter au Caddyfile du VPS, puis : sudo systemctl reload caddy   (certificat obtenu automatiquement)
${SIE_DOMAINE} {
    request_body {
        max_size 600MB
    }
    reverse_proxy ${cible} {
        transport http {
            read_timeout 15m
            write_timeout 15m
        }
    }
}
EOF
      ;;
    docker-proxy*|traefik*)
      cat <<EOF

Le proxy tourne lui-même dans Docker : il ne voit pas 127.0.0.1 du VPS.
  1. Dans .env, mettre SIE_ECOUTE=172.17.0.1 (passerelle Docker, non publique), puis ./sie.sh demarrer
  2. Faire pointer le proxy vers http://172.17.0.1:${SIE_PORT} pour l'hôte ${SIE_DOMAINE}
     - Traefik (fournisseur « file ») :
         http:
           routers:
             sie: { rule: "Host(\`${SIE_DOMAINE}\`)", entryPoints: [websecure], service: sie, tls: { certResolver: <votre résolveur> } }
           services:
             sie: { loadBalancer: { servers: [ { url: "http://172.17.0.1:${SIE_PORT}" } ] } }
     - nginx ou Caddy dans Docker : même bloc que ci-dessus avec cette adresse
       (ajouter au conteneur du proxy : extra_hosts: ["host.docker.internal:host-gateway"] si besoin).
EOF
      ;;
    *)
      echo "   Faire pointer ${SIE_DOMAINE} vers ${cible}, avec un certificat HTTPS (Let's Encrypt)."
      ;;
  esac
}

cmd_demarrer() { charger_env; dc up -d; attendre_sante && vert "✓ Démarrée." || stop "L'application ne répond pas : ./sie.sh journaux"; }
cmd_arreter() { charger_env; dc stop; vert "✓ Arrêtée (données conservées)."; }
cmd_tests() {
  r=0; docker compose -f docker-compose.tests.yml run --rm --build tests || r=$?
  docker compose -f docker-compose.tests.yml down >/dev/null 2>&1 || true
  return $r
}

case "${1:-aide}" in
  installer) cmd_installer ;;
  maj|mise-a-jour) shift; cmd_maj "$@" ;;
  etat) cmd_etat ;;
  journaux|logs) cmd_journaux ;;
  sauvegarder) cmd_sauvegarder ;;
  restaurer) shift; cmd_restaurer "$@" ;;
  compte) shift; cmd_compte "$@" ;;
  proxy) cmd_proxy ;;
  demarrer) cmd_demarrer ;;
  arreter) cmd_arreter ;;
  tests) cmd_tests ;;
  *) sed -n '2,13p' "$0" | sed 's/^# \{0,1\}//' ;;
esac
