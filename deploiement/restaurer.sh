#!/usr/bin/env bash
# Restauration de la base depuis un export pg_dump (les fichiers se recopient avec rsync depuis le NAS).
#   deploiement/restaurer.sh /mnt/synology/sie-tender/base/sie_2026-12-04.dump
set -euo pipefail
cd "$(dirname "$0")/.."
[ -f "${1:-}" ] || { echo "Usage : $0 <fichier .dump>"; exit 1; }
read -r -p "Remplacer TOUTE la base actuelle par $1 ? (oui/non) " r; [ "$r" = "oui" ] || exit 1
docker compose stop app
docker compose exec -T db pg_restore -U sie -d sie --clean --if-exists --no-owner < "$1"
docker compose start app
echo "Base restaurée. Vérifier : https://\$SIE_DOMAINE/api/health"
