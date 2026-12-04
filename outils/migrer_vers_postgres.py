"""Copie une base SQLite de SIE Tender Intelligence (sie.db) dans la base PostgreSQL du serveur.

Usage (fermer d'abord l'application locale ; la base PostgreSQL doit être vide) :
    docker compose run --rm -v ~/SIE_data:/import:ro app python outils/migrer_vers_postgres.py /import/sie.db

Le dossier entier est monté en lecture seule : le script copie sie.db ET son journal (sie.db-wal), qui contient
les dernières modifications, puis lit cette copie.

- Le schéma PostgreSQL est créé par l'application elle-même (mêmes tables que SQLite).
- Les tables PostgreSQL doivent être vides ; --remplacer les vide d'abord.
- Les liens orphelins hérités de SQLite (lignes de demande ou de devis vers un article supprimé) sont nettoyés.
- Les chemins des fichiers sont recalculés au démarrage suivant de l'application, une fois le dossier files/ copié.
"""
import os
import sqlite3
import sys
from pathlib import Path

if len(sys.argv) < 2 or not Path(sys.argv[1]).is_file():
    sys.exit(__doc__)
SOURCE = Path(sys.argv[1])
REMPLACER = '--remplacer' in sys.argv
if not os.environ.get('SIE_DATABASE_URL', '').startswith(('postgres://', 'postgresql://')):
    sys.exit('SIE_DATABASE_URL doit désigner la base PostgreSQL.')

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import server  # noqa: E402  (crée le schéma PostgreSQL)
import bdd  # noqa: E402

import shutil, tempfile  # noqa: E402
copie = Path(tempfile.mkdtemp()) / 'sie.db'
for suffixe in ('', '-wal', '-shm'):
    if (SOURCE.parent / (SOURCE.name + suffixe)).exists():
        shutil.copy2(SOURCE.parent / (SOURCE.name + suffixe), copie.parent / (copie.name + suffixe))
src = sqlite3.connect(copie)
src.row_factory = sqlite3.Row
tables = [r[0] for r in src.execute("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%' ORDER BY name")]

with bdd.connexion(None) as cx:
    occupees = [t for t in tables if t in {x[0] for x in cx.execute(
        "SELECT table_name FROM information_schema.tables WHERE table_schema = current_schema()")} and cx.execute(f'SELECT COUNT(*) FROM {t}').fetchone()[0]]
    if occupees and not REMPLACER:
        sys.exit('La base PostgreSQL contient déjà des données (' + ', '.join(occupees) + '). Relancer avec --remplacer pour les écraser.')
    cx.execute('SET session_replication_role = replica')          # charge sans contrôler l'ordre des clés étrangères
    total = 0
    for t in tables:
        cols_pg = cx.colonnes(t)
        if not cols_pg:
            print(f'  {t} : absente de PostgreSQL, ignorée')
            continue
        if REMPLACER:
            cx.execute(f'DELETE FROM {t}')
        lignes = src.execute(f'SELECT * FROM {t}').fetchall()
        if not lignes:
            continue
        cols = [c for c in lignes[0].keys() if c in cols_pg]
        sql = f"INSERT INTO {t}({','.join(cols)}) VALUES ({','.join('?' * len(cols))})"
        cx.executemany(sql, [tuple(r[c] for c in cols) for r in lignes])
        if 'id' in cols:
            cx.execute(f"SELECT setval(pg_get_serial_sequence('{t}', 'id'), (SELECT MAX(id) FROM {t}))" if cx.execute(
                f"SELECT pg_get_serial_sequence('{t}', 'id')").fetchone()[0] else 'SELECT 1')
        total += len(lignes)
        print(f'  {t} : {len(lignes)} ligne(s)')
    cx.execute('SET session_replication_role = DEFAULT')
    # Base SQLite à l'ancien format (état d'un bloc dans app_state) : l'application le répartit dans ses tables
    if 'app_state' in tables:
        ancien = src.execute('SELECT payload, updated FROM app_state WHERE id=1').fetchone()
        if ancien:
            server._absorber_ancien_etat(cx, ancien['payload'], ancien['updated'])
            print('  app_state : réparti dans consultations, lots, fournisseurs… et archivé dans l’historique')
    server._relier_fournisseurs(cx)
    n1 = cx.execute('DELETE FROM demandes_lignes WHERE article_id NOT IN (SELECT id FROM articles) OR demande_id NOT IN (SELECT id FROM demandes_prix)').rowcount
    n2 = cx.execute('UPDATE devis_lignes SET article_id = NULL WHERE article_id IS NOT NULL AND article_id NOT IN (SELECT id FROM articles)').rowcount
    n3 = cx.execute('DELETE FROM devis_lignes WHERE devis_id NOT IN (SELECT id FROM devis)').rowcount
print(f'Migration terminée : {total} ligne(s) copiée(s) ; liens orphelins nettoyés : {n1 + n2 + n3}.')
