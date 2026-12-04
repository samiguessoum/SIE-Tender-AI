"""Remet à zéro la base PostgreSQL de TEST avant les tests (refuse toute base dont le nom n'est pas « tests »)."""
import os
import sys

url = os.environ.get('SIE_DATABASE_URL', '')
if not url.startswith(('postgres://', 'postgresql://')):
    sys.exit(0)
if not url.rstrip('/').endswith('/tests'):
    sys.exit('Refusé : ce script ne vide que la base nommée « tests ».')
import psycopg

with psycopg.connect(url, autocommit=True) as cx:
    cx.execute('DROP SCHEMA public CASCADE')
    cx.execute('CREATE SCHEMA public')
print('Base de test remise à zéro.')
