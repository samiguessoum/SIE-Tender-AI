import os
import sqlite3
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import bdd


def test_traduction_vers_postgresql():
    t = bdd.traduire
    assert t('CREATE TABLE IF NOT EXISTS essai (id INTEGER PRIMARY KEY AUTOINCREMENT, prix REAL)') == \
        'CREATE TABLE IF NOT EXISTS essai (id BIGSERIAL PRIMARY KEY, prix DOUBLE PRECISION)'
    assert 'essai' in bdd._TABLES_SERIAL
    assert t('INSERT OR IGNORE INTO l(a,b) VALUES (?,?)') == 'INSERT INTO l(a,b) VALUES (%s,%s) ON CONFLICT DO NOTHING'
    assert t("SELECT * FROM parametres WHERE cle LIKE 'x.%' AND id IS NOT ?") == \
        "SELECT * FROM parametres WHERE cle LIKE 'x.%%' AND id IS DISTINCT FROM %s"


def test_ligne_comme_sqlite_row():
    r = bdd.Ligne(['id', 'nom'], (3, 'SIE'))
    assert r['nom'] == 'SIE' and r[0] == 3 and dict(r) == {'id': 3, 'nom': 'SIE'} and list(r) == [3, 'SIE'] and r.keys() == ['id', 'nom']


def test_connexion_sqlite(tmp_path):
    if bdd.POSTGRES:
        pytest.skip('base PostgreSQL configurée')
    with bdd.connexion(tmp_path / 'b.db') as cx:
        cx.execute('CREATE TABLE t (id INTEGER PRIMARY KEY AUTOINCREMENT, nom TEXT)')
        assert cx.execute('INSERT INTO t(nom) VALUES (?)', ('a',)).lastrowid == 1
        assert cx.colonnes('t') == {'id', 'nom'}
    with bdd.connexion(tmp_path / 'b.db') as cx:
        assert cx.execute('SELECT nom FROM t').fetchone()['nom'] == 'a'


@pytest.mark.skipif(not bdd.POSTGRES, reason='SIE_DATABASE_URL non définie : test PostgreSQL ignoré')
def test_connexion_postgresql():
    with bdd.connexion(None) as cx:
        cx.execute('DROP TABLE IF EXISTS essai_bdd')
        cx.execute('CREATE TABLE IF NOT EXISTS essai_bdd (id INTEGER PRIMARY KEY AUTOINCREMENT, nom TEXT, n INTEGER, ok INTEGER)')
        assert cx.execute('INSERT INTO essai_bdd(nom,n,ok) VALUES (?,?,?)', ('a', 5, True)).lastrowid == 1
        cx.execute('INSERT INTO essai_bdd(nom,n,ok) VALUES (?,?,?)', (7, '8', False))      # typage souple comme SQLite
        assert [dict(r) for r in cx.execute('SELECT nom, n, ok FROM essai_bdd ORDER BY id')] == [{'nom': 'a', 'n': 5, 'ok': 1}, {'nom': '7', 'n': 8, 'ok': 0}]
        assert cx.execute("SELECT COUNT(*) FROM essai_bdd WHERE nom LIKE 'a%'").fetchone()[0] == 1
        assert cx.colonnes('essai_bdd') == {'id', 'nom', 'n', 'ok'}
        cx.execute('DROP TABLE essai_bdd')
