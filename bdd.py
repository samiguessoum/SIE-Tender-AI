"""Accès à la base : SQLite (poste local, tests) ou PostgreSQL (serveur), avec le même code d'appel.

Le reste de l'application écrit son SQL une seule fois, dans la syntaxe SQLite (« ? » pour les paramètres) ;
avec PostgreSQL ce module le traduit : paramètres « %s », INSERT OR IGNORE -> ON CONFLICT DO NOTHING,
clés AUTOINCREMENT -> BIGSERIAL, REAL -> DOUBLE PRECISION, « IS NOT ? » -> IS DISTINCT FROM, et lastrowid via
RETURNING id. Les lignes lues s'utilisent comme avant : ligne['colonne'], ligne[0], dict(ligne).

Choix du moteur : variable d'environnement SIE_DATABASE_URL (postgresql://utilisateur:motdepasse@hote:5432/base) ;
absente, la base est le fichier SQLite du dossier de données.
"""
from __future__ import annotations

import os
import re
import sqlite3
import threading
from pathlib import Path

URL = os.environ.get('SIE_DATABASE_URL', '').strip()
POSTGRES = URL.startswith(('postgres://', 'postgresql://'))
MOTEUR = 'postgresql' if POSTGRES else 'sqlite'
ERREURS = (sqlite3.Error,)

# --------------------------------------------------------------------------------------------- traduction SQL
_TABLES_SERIAL: set[str] = set()       # tables dont la clé « id » est générée (renseigné à la création)
_CACHE: dict[str, str] = {}


def traduire(sql: str) -> str:
    """SQL écrit pour SQLite -> SQL PostgreSQL (mis en cache)."""
    t = _CACHE.get(sql)
    if t is not None:
        return t
    s = sql
    m = re.match(r'\s*CREATE TABLE IF NOT EXISTS (\w+)\s*\(\s*id INTEGER PRIMARY KEY AUTOINCREMENT', s, re.I)
    if m:
        _TABLES_SERIAL.add(m[1].lower())
    s = re.sub(r'INTEGER PRIMARY KEY AUTOINCREMENT', 'BIGSERIAL PRIMARY KEY', s, flags=re.I)
    s = re.sub(r'\bREAL\b', 'DOUBLE PRECISION', s)
    ignore = bool(re.match(r'\s*INSERT OR IGNORE INTO', s, re.I))
    if ignore:
        s = re.sub(r'INSERT OR IGNORE INTO', 'INSERT INTO', s, count=1, flags=re.I) + ' ON CONFLICT DO NOTHING'
    s = re.sub(r'\bIS NOT \?', 'IS DISTINCT FROM ?', s)
    s = s.replace('%', '%%').replace('?', '%s')
    _CACHE[sql] = s
    return s


def _table_insert(sql: str) -> str | None:
    m = re.match(r'\s*INSERT(?: OR IGNORE)? INTO (\w+)', sql, re.I)
    return m[1].lower() if m else None


# --------------------------------------------------------------------------------------------- lignes
class Ligne:
    """Ligne lue : accès par nom ou par position, dict(ligne), comme sqlite3.Row."""
    __slots__ = ('_noms', '_valeurs')

    def __init__(self, noms, valeurs):
        self._noms, self._valeurs = noms, tuple(valeurs)

    def keys(self):
        return list(self._noms)

    def __getitem__(self, k):
        if isinstance(k, (int, slice)):
            return self._valeurs[k]
        try:
            return self._valeurs[self._noms.index(k)]
        except ValueError:
            raise IndexError(f'Colonne inconnue : {k}') from None

    def __iter__(self):
        return iter(self._valeurs)

    def __len__(self):
        return len(self._valeurs)

    def __repr__(self):
        return f'Ligne({dict(zip(self._noms, self._valeurs))})'


def _fabrique_lignes(curseur):
    noms = [c.name for c in curseur.description] if curseur.description else []
    return lambda valeurs: Ligne(noms, valeurs)


# --------------------------------------------------------------------------------------------- PostgreSQL
class _CurseurPG:
    def __init__(self, cur, lastrowid=None):
        self._cur, self.lastrowid = cur, lastrowid

    @property
    def rowcount(self):
        return self._cur.rowcount

    def fetchone(self):
        return self._cur.fetchone() if self._cur.description else None

    def fetchall(self):
        return self._cur.fetchall() if self._cur.description else []

    def __iter__(self):
        return iter(self.fetchall())


class ConnexionPG:
    """Même usage que la connexion SQLite de l'application : « with db() as cx: cx.execute(...) »."""

    def __init__(self, pool):
        self._pool = pool
        self._cx = pool.getconn()

    def execute(self, sql, params=()):
        table = _table_insert(sql)
        t = traduire(sql)
        retour = table in _TABLES_SERIAL and 'RETURNING' not in t.upper()
        if not params:
            t = t.replace('%%', '%')          # sans paramètres, psycopg ne remplace rien : pas d'échappement des %
        cur = self._cx.cursor(row_factory=_fabrique_lignes)
        cur.execute(t + (' RETURNING id' if retour else ''), tuple(params) if params else None)
        lastrowid = None
        if retour:
            r = cur.fetchone()
            lastrowid = r[0] if r else None
        return _CurseurPG(cur, lastrowid)

    def executemany(self, sql, seq):
        cur = self._cx.cursor()
        cur.executemany(traduire(sql), [tuple(p) for p in seq])
        return _CurseurPG(cur)

    def colonnes(self, table: str) -> set[str]:
        cur = self._cx.cursor()
        cur.execute('SELECT column_name FROM information_schema.columns WHERE table_schema = current_schema() AND table_name = %s', (table.lower(),))
        return {r[0] for r in cur.fetchall()}

    def commit(self):
        self._cx.commit()

    def close(self):
        if self._cx is not None:
            self._pool.putconn(self._cx)
            self._cx = None

    def __enter__(self):
        return self

    def __exit__(self, typ, exc, tb):
        try:
            if typ is None:
                self._cx.commit()
            else:
                self._cx.rollback()
        finally:
            self.close()
        return False


_POOL = None
_POOL_LOCK = threading.Lock()


def _configurer(cx):
    """Entiers et booléens envoyés « sans type » : PostgreSQL les lit comme un littéral écrit dans la requête,
    comme SQLite (un 1 dans une colonne texte, un booléen dans une colonne entière 0/1)."""
    from psycopg.adapt import Dumper

    class EntierLibre(Dumper):
        oid = 0

        def dump(self, obj):
            return str(int(obj)).encode()

    cx.adapters.register_dumper(bool, EntierLibre)
    cx.adapters.register_dumper(int, EntierLibre)
    try:                                   # textes « sans type » aussi (comportement par défaut, rendu explicite)
        from psycopg.types.string import StrDumperUnknown
        cx.adapters.register_dumper(str, StrDumperUnknown)
    except ImportError:
        pass


def _pool():
    global _POOL, ERREURS
    if _POOL is None:
        with _POOL_LOCK:
            if _POOL is None:
                import psycopg
                from psycopg_pool import ConnectionPool
                ERREURS = (sqlite3.Error, psycopg.Error)
                _POOL = ConnectionPool(URL, min_size=1, max_size=int(os.environ.get('SIE_DB_CONNEXIONS', '10')), open=True,
                                       kwargs={'autocommit': False}, configure=_configurer)
    return _POOL


# --------------------------------------------------------------------------------------------- SQLite
class ConnexionSQLite(sqlite3.Connection):
    """« with db() as cx » valide la transaction PUIS ferme la connexion (sinon chaque import garde des
    descripteurs ouverts et un gros DCE épuise la limite du système : « Too many open files »)."""

    def colonnes(self, table: str) -> set[str]:
        return {r[1] for r in self.execute(f'PRAGMA table_info({table})')}

    def __exit__(self, *exc):
        try:
            return super().__exit__(*exc)
        finally:
            self.close()


def connexion(fichier_sqlite: Path):
    if POSTGRES:
        return ConnexionPG(_pool())
    cx = sqlite3.connect(fichier_sqlite, check_same_thread=False, factory=ConnexionSQLite)
    cx.row_factory = sqlite3.Row
    cx.execute('PRAGMA journal_mode=WAL')
    cx.execute('PRAGMA busy_timeout=4000')
    return cx


def description() -> str:
    """Moteur et emplacement, sans le mot de passe."""
    if POSTGRES:
        return 'PostgreSQL ' + re.sub(r'//[^@/]*@', '//', URL)
    return 'SQLite'
