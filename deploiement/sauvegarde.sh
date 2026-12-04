#!/usr/bin/env bash
# Sauvegarde nocturne de SIE Tender Intelligence vers le NAS Synology.
#   - base PostgreSQL : un export pg_dump par jour, gardé 30 jours
#   - fichiers (DCE, devis, pièces) : copie incrémentale (rien n'est effacé sur le NAS)
# À lancer par cron sur la machine virtuelle, par exemple à 2 h :  0 2 * * * /srv/sie-tender/app/deploiement/sauvegarde.sh
set -euo pipefail
cd "$(dirname "$0")/.."
set -a; . ./.env; set +a
DONNEES="${SIE_DONNEES:-./donnees}"
CIBLE="${SIE_SAUVEGARDES:-/mnt/synology/sie-tender}"
JOUR="$(date +%F)"
mountpoint -q "$(dirname "$CIBLE")" || { echo "NAS non monté sur $(dirname "$CIBLE") : sauvegarde annulée" >&2; exit 1; }
mkdir -p "$CIBLE/base" "$CIBLE/fichiers"
docker compose exec -T db pg_dump -U sie -Fc sie > "$CIBLE/base/sie_$JOUR.dump.tmp"
mv "$CIBLE/base/sie_$JOUR.dump.tmp" "$CIBLE/base/sie_$JOUR.dump"
rsync -a "$DONNEES/fichiers/" "$CIBLE/fichiers/"
find "$CIBLE/base" -name 'sie_*.dump' -mtime +30 -delete
echo "$(date '+%F %T') sauvegarde OK : base $(du -h "$CIBLE/base/sie_$JOUR.dump" | cut -f1)" >> "$CIBLE/journal_sauvegardes.txt"
