"""Serveur local SIE Tender Intelligence. Ne pas exposer sur Internet sans authentification."""
from __future__ import annotations

import asyncio
import contextvars
import csv
import hashlib
import io
import json
import os
import re
import shutil
import sqlite3
import subprocess
import tempfile
import threading
import uuid
import zipfile
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import quote

import fitz
from docx import Document
from fastapi import FastAPI, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse, JSONResponse, RedirectResponse, Response, StreamingResponse
from fastapi.staticfiles import StaticFiles
from starlette.background import BackgroundTask
from openpyxl import load_workbook
from openpyxl.styles import Font, PatternFill, Alignment

import analyse_dce
import questions_moa
import equipe
import dpgf_acheteur
import controle_final
import redaction_ia
import analyse_ia
import demandes_prix
import devis_fournisseurs
import planning
import memoire
import chiffrage
import bdd
import etat as etat_app
import authentification as auth

ROOT = Path(__file__).resolve().parent
DATA = Path(os.environ.get('SIE_DATA_DIR', ROOT / 'data')).resolve()
FILES = DATA / 'files'
TEMP = DATA / '.pending'
for path in (DATA, FILES, TEMP):
    path.mkdir(parents=True, exist_ok=True)
DB = DATA / 'sie.db'
LOCK = threading.RLock()
app = FastAPI(title='SIE Tender Intelligence (prototype local)', version='1.0')
MODE_AUTH = auth.mode(bdd.POSTGRES)
# Personne connectée pour la requête en cours : {'identifiant', 'nom', 'role'} (vide en mode sans connexion)
UTILISATEUR = contextvars.ContextVar('utilisateur', default={'identifiant': '', 'nom': '', 'role': 'admin'})


def auteur():
    return UTILISATEUR.get().get('identifiant') or ''


analyse_dce.RACINE_FICHIERS = FILES


def _chemin(doc) -> Path:
    """Emplacement réel d'un fichier importé (documents.storepath est relatif au dossier des fichiers)."""
    return analyse_dce.chemin_fichier(doc)


def db():
    # SQLite (poste local, tests) ou PostgreSQL (serveur) selon SIE_DATABASE_URL : voir bdd.py
    return bdd.connexion(DB)


def _relever_limite_fichiers():
    try:
        import resource
        souple, dure = resource.getrlimit(resource.RLIMIT_NOFILE)
        cible = 4096 if dure == resource.RLIM_INFINITY else min(4096, dure)
        if souple < cible:
            resource.setrlimit(resource.RLIMIT_NOFILE, (cible, dure))
    except Exception:
        pass


_relever_limite_fichiers()


def setup():
    with db() as cx:
        cx.execute('CREATE TABLE IF NOT EXISTS app_state_historique (id INTEGER PRIMARY KEY AUTOINCREMENT, payload TEXT NOT NULL, updated TEXT NOT NULL)')
        cx.execute('''CREATE TABLE IF NOT EXISTS documents (
            id TEXT PRIMARY KEY, consultation TEXT NOT NULL, category TEXT NOT NULL,
            relpath TEXT NOT NULL, filename TEXT NOT NULL, storepath TEXT NOT NULL,
            size INTEGER NOT NULL, sha256 TEXT NOT NULL, created TEXT NOT NULL,
            document_type TEXT NOT NULL DEFAULT '')''')
        cx.execute('CREATE INDEX IF NOT EXISTS idx_documents_consultation ON documents(consultation)')
        # Résultats d'analyse du DCE (historisés : on garde chaque passage)
        cx.execute('CREATE TABLE IF NOT EXISTS analyses (id INTEGER PRIMARY KEY AUTOINCREMENT, consultation TEXT NOT NULL, '
                   'created TEXT NOT NULL, resultat TEXT NOT NULL)')
        cx.execute('CREATE INDEX IF NOT EXISTS idx_analyses_consultation ON analyses(consultation)')
        # Registre des alertes / exigences sourcées, avec suivi humain (statut, responsable)
        cx.execute("CREATE TABLE IF NOT EXISTS alertes (id INTEGER PRIMARY KEY AUTOINCREMENT, consultation TEXT NOT NULL, "
                   "cle TEXT NOT NULL, categorie TEXT, priorite TEXT, titre TEXT NOT NULL, detail TEXT, source TEXT, page INTEGER, "
                   "lots TEXT, statut TEXT NOT NULL DEFAULT 'À vérifier', responsable TEXT NOT NULL DEFAULT '', "
                   "note TEXT NOT NULL DEFAULT '', origine TEXT NOT NULL DEFAULT 'analyse', created TEXT NOT NULL, "
                   "updated TEXT NOT NULL, UNIQUE(consultation, cle))")
        # Journal des actions (traçabilité demandée par les spécifications)
        cx.execute('CREATE TABLE IF NOT EXISTS journal (id INTEGER PRIMARY KEY AUTOINCREMENT, ts TEXT NOT NULL, '
                   'consultation TEXT, action TEXT NOT NULL, detail TEXT)')
        cx.execute('CREATE INDEX IF NOT EXISTS idx_journal_consultation ON journal(consultation)')
        # Quantités et prix saisis pour la DPGF de l'acheteur (une ligne du classeur = un poste)
        cx.execute('CREATE TABLE IF NOT EXISTS dpgf_saisies (consultation TEXT NOT NULL, doc_id TEXT NOT NULL, ligne INTEGER NOT NULL, '
                   'qte REAL, pu REAL, origine_qte TEXT NOT NULL DEFAULT \'\', origine_pu TEXT NOT NULL DEFAULT \'\', '
                   'updated TEXT NOT NULL, PRIMARY KEY (consultation, doc_id, ligne))')
        # Dérogations formalisées du contrôle final (un point levé = une justification et un auteur)
        cx.execute('CREATE TABLE IF NOT EXISTS controle_derogations (consultation TEXT NOT NULL, code TEXT NOT NULL, '
                   'justification TEXT NOT NULL, auteur TEXT NOT NULL DEFAULT \'\', created TEXT NOT NULL, PRIMARY KEY (consultation, code))')
        # Informations de l'analyse corrigées ou validées à la main (la valeur lue dans le DCE reste dans le résultat brut)
        cx.execute('CREATE TABLE IF NOT EXISTS champs_valides (consultation TEXT NOT NULL, champ TEXT NOT NULL, valeur TEXT, '
                   'verifie INTEGER NOT NULL DEFAULT 0, auteur TEXT NOT NULL DEFAULT \'\', updated TEXT NOT NULL, PRIMARY KEY (consultation, champ))')
        # Lectures IA du DCE (fiche du lot, consignes du mémoire, Q/R) : résultat vérifié, mis en cache par empreinte des extraits
        cx.execute('CREATE TABLE IF NOT EXISTS ia_analyses (id INTEGER PRIMARY KEY AUTOINCREMENT, consultation TEXT NOT NULL, tache TEXT NOT NULL, '
                   'lot TEXT NOT NULL DEFAULT \'\', empreinte TEXT NOT NULL, resultat TEXT NOT NULL, created TEXT NOT NULL)')
        # Chiffrage : une ligne par article d'un lot (issue de la DPGF de l'acheteur, d'un métré importé ou saisie)
        cx.execute('CREATE TABLE IF NOT EXISTS articles (id INTEGER PRIMARY KEY AUTOINCREMENT, consultation TEXT NOT NULL, lot TEXT NOT NULL DEFAULT \'\', '
                   'ordre REAL NOT NULL DEFAULT 0, section TEXT NOT NULL DEFAULT \'\', numero TEXT NOT NULL DEFAULT \'\', designation TEXT NOT NULL, '
                   'unite TEXT NOT NULL DEFAULT \'\', qte_dce REAL, qte_sie REAL, famille TEXT NOT NULL DEFAULT \'Divers\', '
                   'origine TEXT NOT NULL DEFAULT \'saisie\', source_doc TEXT, source_row INTEGER, source_relpath TEXT, '
                   'prix_fournisseur REAL, fournisseur TEXT, heures REAL, coef REAL, commentaire TEXT NOT NULL DEFAULT \'\', '
                   'valide INTEGER NOT NULL DEFAULT 0, updated TEXT NOT NULL)')
        cx.execute('CREATE INDEX IF NOT EXISTS articles_consultation ON articles(consultation, lot, ordre)')
        # Paramètres de SIE (valeurs par défaut) et réglages propres à chaque dossier
        cx.execute('CREATE TABLE IF NOT EXISTS parametres (cle TEXT PRIMARY KEY, valeur TEXT)')
        cx.execute('CREATE TABLE IF NOT EXISTS chiffrage_dossiers (consultation TEXT PRIMARY KEY, coef REAL, taux_horaire REAL, updated TEXT NOT NULL)')
        # Demandes de prix aux fournisseurs : une demande = un fournisseur + une sélection d'articles du chiffrage
        cx.execute('CREATE TABLE IF NOT EXISTS demandes_prix (id INTEGER PRIMARY KEY AUTOINCREMENT, consultation TEXT NOT NULL, lot TEXT NOT NULL DEFAULT \'\', '
                   'fournisseur_id TEXT NOT NULL DEFAULT \'\', fournisseur TEXT NOT NULL, contact TEXT NOT NULL DEFAULT \'\', email TEXT NOT NULL DEFAULT \'\', '
                   'copie TEXT NOT NULL DEFAULT \'\', objet TEXT NOT NULL DEFAULT \'\', message TEXT NOT NULL DEFAULT \'\', echeance TEXT NOT NULL DEFAULT \'\', '
                   'statut TEXT NOT NULL DEFAULT \'brouillon\', mode_envoi TEXT NOT NULL DEFAULT \'\', envoyee TEXT, created TEXT NOT NULL, updated TEXT NOT NULL)')
        cx.execute('CREATE INDEX IF NOT EXISTS demandes_consultation ON demandes_prix(consultation, lot)')
        cx.execute('CREATE TABLE IF NOT EXISTS demandes_lignes (demande_id INTEGER NOT NULL REFERENCES demandes_prix(id) ON DELETE CASCADE, '
                   'article_id INTEGER NOT NULL REFERENCES articles(id) ON DELETE CASCADE, PRIMARY KEY (demande_id, article_id))')
        # Devis reçus des fournisseurs : une ligne lue = un prix, rattachée (ou non) à un article du chiffrage
        cx.execute('CREATE TABLE IF NOT EXISTS devis (id INTEGER PRIMARY KEY AUTOINCREMENT, consultation TEXT NOT NULL, lot TEXT NOT NULL DEFAULT \'\', '
                   'demande_id INTEGER, fournisseur TEXT NOT NULL, doc_id TEXT, fichier TEXT NOT NULL DEFAULT \'\', created TEXT NOT NULL)')
        cx.execute('CREATE TABLE IF NOT EXISTS devis_lignes (id INTEGER PRIMARY KEY AUTOINCREMENT, devis_id INTEGER NOT NULL REFERENCES devis(id) ON DELETE CASCADE, '
                   'article_id INTEGER REFERENCES articles(id) ON DELETE SET NULL, rang INTEGER, designation TEXT NOT NULL, quantite REAL, unite TEXT NOT NULL DEFAULT \'\', '
                   'pu REAL, marque TEXT NOT NULL DEFAULT \'\', delai TEXT NOT NULL DEFAULT \'\', remarque TEXT NOT NULL DEFAULT \'\', score REAL, '
                   'rattachement TEXT NOT NULL DEFAULT \'auto\')')
        cx.execute('CREATE INDEX IF NOT EXISTS devis_consultation ON devis(consultation, lot)')
        # Planning prévisionnel par lot : paramètres et tâches (semaine de début, durée en semaines)
        cx.execute('CREATE TABLE IF NOT EXISTS plannings (consultation TEXT NOT NULL, lot TEXT NOT NULL DEFAULT \'\', date_debut TEXT NOT NULL DEFAULT \'\', '
                   'duree INTEGER, effectif REAL, base TEXT NOT NULL DEFAULT \'\', valide INTEGER NOT NULL DEFAULT 0, updated TEXT NOT NULL, '
                   'PRIMARY KEY (consultation, lot))')
        cx.execute('CREATE TABLE IF NOT EXISTS planning_taches (id INTEGER PRIMARY KEY AUTOINCREMENT, consultation TEXT NOT NULL, lot TEXT NOT NULL DEFAULT \'\', '
                   'ordre INTEGER NOT NULL, bloc TEXT NOT NULL, nom TEXT NOT NULL, debut INTEGER NOT NULL, duree INTEGER NOT NULL, jalon INTEGER NOT NULL DEFAULT 0)')
        cx.execute('CREATE INDEX IF NOT EXISTS planning_taches_lot ON planning_taches(consultation, lot, ordre)')
        # Mémoire technique par lot : sections (plan tiré du DCE) et contenus SIE réutilisables
        cx.execute('CREATE TABLE IF NOT EXISTS memoires (consultation TEXT NOT NULL, lot TEXT NOT NULL DEFAULT \'\', source_plan TEXT NOT NULL DEFAULT \'\', '
                   'statut TEXT NOT NULL DEFAULT \'Brouillon\', responsable TEXT NOT NULL DEFAULT \'\', pages_max INTEGER, updated TEXT NOT NULL, '
                   'PRIMARY KEY (consultation, lot))')
        cx.execute('CREATE TABLE IF NOT EXISTS memoire_sections (id INTEGER PRIMARY KEY AUTOINCREMENT, consultation TEXT NOT NULL, lot TEXT NOT NULL DEFAULT \'\', '
                   'ordre INTEGER NOT NULL, titre TEXT NOT NULL, cle TEXT NOT NULL DEFAULT \'\', critere TEXT NOT NULL DEFAULT \'\', poids REAL, '
                   'aide TEXT NOT NULL DEFAULT \'\', contenu TEXT NOT NULL DEFAULT \'\', statut TEXT NOT NULL DEFAULT \'a_rediger\', updated TEXT NOT NULL)')
        cx.execute('CREATE INDEX IF NOT EXISTS memoire_sections_lot ON memoire_sections(consultation, lot, ordre)')
        cx.execute('CREATE TABLE IF NOT EXISTS memoire_blocs (id INTEGER PRIMARY KEY AUTOINCREMENT, cle TEXT NOT NULL DEFAULT \'\', titre TEXT NOT NULL, '
                   'contenu TEXT NOT NULL DEFAULT \'\', updated TEXT NOT NULL)')
        # V3 : responsable (collaborateur de l'équipe projet) et sources de chaque tâche ; hypothèses de la proposition IA
        # V3 : une information complétée par l'IA puis acceptée garde sa source (pièce et page)
        if 'source' not in cx.colonnes('champs_valides'):
            cx.execute("ALTER TABLE champs_valides ADD COLUMN source TEXT NOT NULL DEFAULT ''")
            cx.execute('ALTER TABLE champs_valides ADD COLUMN page INTEGER')
            cx.execute("ALTER TABLE champs_valides ADD COLUMN origine TEXT NOT NULL DEFAULT ''")
        if 'responsable' not in cx.colonnes('planning_taches'):
            cx.execute('ALTER TABLE planning_taches ADD COLUMN responsable INTEGER')
            cx.execute("ALTER TABLE planning_taches ADD COLUMN sources TEXT NOT NULL DEFAULT '[]'")
        if 'ia' not in cx.colonnes('plannings'):
            cx.execute("ALTER TABLE plannings ADD COLUMN ia TEXT NOT NULL DEFAULT ''")
        # prix retenu : ligne de devis d'où vient le prix fournisseur de l'article (vide = saisi à la main)
        if 'prix_ligne' not in cx.colonnes('articles'):
            cx.execute('ALTER TABLE articles ADD COLUMN prix_ligne INTEGER')
        # Corrections manuelles du classement des pièces du DCE (type et/ou lot), réappliquées à chaque analyse
        cx.execute('CREATE TABLE IF NOT EXISTS pieces_corrections (consultation TEXT NOT NULL, relpath TEXT NOT NULL, type TEXT, lot TEXT, '
                   'auteur TEXT NOT NULL DEFAULT \'\', created TEXT NOT NULL, PRIMARY KEY (consultation, relpath))')
        # Questions à la maîtrise d'ouvrage (proposées par règles ou ajoutées par SIE, validées puis transmises à la main)
        cx.execute('CREATE TABLE IF NOT EXISTS questions_moa (id INTEGER PRIMARY KEY AUTOINCREMENT, consultation TEXT NOT NULL, '
                   'cle TEXT NOT NULL DEFAULT \'\', lot TEXT NOT NULL DEFAULT \'\', source TEXT NOT NULL DEFAULT \'\', page INTEGER, '
                   'probleme TEXT NOT NULL DEFAULT \'\', formulation TEXT NOT NULL, priorite TEXT NOT NULL DEFAULT \'moyenne\', '
                   'statut TEXT NOT NULL DEFAULT \'Proposée\', reponse TEXT NOT NULL DEFAULT \'\', date_reponse TEXT NOT NULL DEFAULT \'\', '
                   'origine TEXT NOT NULL DEFAULT \'auto\', modifie INTEGER NOT NULL DEFAULT 0, ordre INTEGER NOT NULL DEFAULT 0, '
                   'created TEXT NOT NULL, updated TEXT NOT NULL)')
        cx.execute('CREATE INDEX IF NOT EXISTS questions_moa_consultation ON questions_moa(consultation, ordre, id)')
        # Collaborateurs de SIE (import du fichier Excel tenu par SIE) et équipe projet nominative par consultation et par lot
        cx.execute('CREATE TABLE IF NOT EXISTS collaborateurs (id INTEGER PRIMARY KEY AUTOINCREMENT, matricule TEXT NOT NULL DEFAULT \'\', '
                   'nom TEXT NOT NULL, prenom TEXT NOT NULL DEFAULT \'\', fonction TEXT NOT NULL DEFAULT \'\', habilitations TEXT NOT NULL DEFAULT \'\', '
                   'qualifications TEXT NOT NULL DEFAULT \'\', experience TEXT NOT NULL DEFAULT \'\', specialites TEXT NOT NULL DEFAULT \'\', '
                   'references_chantiers TEXT NOT NULL DEFAULT \'\', telephone TEXT NOT NULL DEFAULT \'\', email TEXT NOT NULL DEFAULT \'\', '
                   'actif INTEGER NOT NULL DEFAULT 1, updated TEXT NOT NULL)')
        cx.execute('CREATE TABLE IF NOT EXISTS equipe_postes (id INTEGER PRIMARY KEY AUTOINCREMENT, consultation TEXT NOT NULL, lot TEXT NOT NULL DEFAULT \'\', '
                   'ordre INTEGER NOT NULL DEFAULT 0, fonction TEXT NOT NULL, phases TEXT NOT NULL DEFAULT \'[]\', responsabilites TEXT NOT NULL DEFAULT \'\', '
                   'qualifications TEXT NOT NULL DEFAULT \'[]\', justification TEXT NOT NULL DEFAULT \'\', sources TEXT NOT NULL DEFAULT \'[]\', '
                   'collaborateur_id INTEGER, confirme INTEGER NOT NULL DEFAULT 0, origine TEXT NOT NULL DEFAULT \'auto\', updated TEXT NOT NULL)')
        cx.execute('CREATE INDEX IF NOT EXISTS equipe_postes_lot ON equipe_postes(consultation, lot, ordre)')
        cx.execute('CREATE TABLE IF NOT EXISTS equipe_analyses (consultation TEXT NOT NULL, lot TEXT NOT NULL DEFAULT \'\', resultat TEXT NOT NULL, '
                   'updated TEXT NOT NULL, PRIMARY KEY (consultation, lot))')
        # Brouillons produits par l'IA (historique ; le mémoire n'est modifié que sur action de l'utilisateur)
        cx.execute('CREATE TABLE IF NOT EXISTS ia_redactions (id INTEGER PRIMARY KEY AUTOINCREMENT, consultation TEXT NOT NULL, '
                   'critere TEXT NOT NULL, lot TEXT NOT NULL DEFAULT \'\', texte TEXT NOT NULL, resultat TEXT NOT NULL, '
                   'modele TEXT NOT NULL, created TEXT NOT NULL)')
        # État de l'application décomposé : une ligne par consultation (verrouillage et versions par consultation),
        # ses lots et l'historique des décisions GO / NO GO ; le reste (référentiels, interface) dans etat_global.
        cx.execute('CREATE TABLE IF NOT EXISTS consultations (id TEXT PRIMARY KEY, ordre INTEGER NOT NULL, intitule TEXT, acheteur TEXT, '
                   'date_limite TEXT, lot_libelle TEXT, statut TEXT, montant REAL, avancement INTEGER, decision TEXT, '
                   'cas_autres TEXT NOT NULL, fiche TEXT, fiche_lots INTEGER NOT NULL DEFAULT 0, contexte TEXT, donnees TEXT NOT NULL, '
                   'version INTEGER NOT NULL, empreinte TEXT NOT NULL, cree TEXT NOT NULL, maj TEXT NOT NULL)')
        cx.execute('CREATE TABLE IF NOT EXISTS lots (id INTEGER PRIMARY KEY AUTOINCREMENT, '
                   'consultation TEXT NOT NULL REFERENCES consultations(id) ON DELETE CASCADE, ordre INTEGER NOT NULL, '
                   'numero TEXT, code TEXT, intitule TEXT, retenu INTEGER, autres TEXT NOT NULL)')
        cx.execute('CREATE INDEX IF NOT EXISTS idx_lots_consultation ON lots(consultation, ordre)')
        cx.execute('CREATE TABLE IF NOT EXISTS decisions (id INTEGER PRIMARY KEY AUTOINCREMENT, '
                   'consultation TEXT NOT NULL REFERENCES consultations(id) ON DELETE CASCADE, decision TEXT NOT NULL, '
                   'commentaire TEXT NOT NULL DEFAULT \'\', created TEXT NOT NULL)')
        cx.execute('CREATE INDEX IF NOT EXISTS idx_decisions_consultation ON decisions(consultation)')
        # Référentiels partagés : fournisseurs (et leurs contacts), équipe SIE, personnes pour les visites
        for spec in etat_app.LISTES.values():
            cx.execute(f"CREATE TABLE IF NOT EXISTS {spec['table']} (id TEXT PRIMARY KEY, ordre INTEGER NOT NULL, "
                       + ''.join(f'{c} TEXT, ' for c in spec['champs'].values())
                       + 'autres TEXT NOT NULL, enfants_table INTEGER NOT NULL DEFAULT 0, version INTEGER NOT NULL, '
                         'empreinte TEXT NOT NULL, cree TEXT NOT NULL, maj TEXT NOT NULL)')
            en = spec.get('enfants')
            if en:
                cx.execute(f"CREATE TABLE IF NOT EXISTS {en['table']} (id INTEGER PRIMARY KEY AUTOINCREMENT, "
                           f"{en['parent']} TEXT NOT NULL REFERENCES {spec['table']}(id) ON DELETE CASCADE, ordre INTEGER NOT NULL, "
                           + ''.join(f'{c} TEXT, ' for c in en['champs'].values()) + 'autres TEXT NOT NULL)')
                cx.execute(f"CREATE INDEX IF NOT EXISTS idx_{en['table']} ON {en['table']}({en['parent']}, ordre)")
        # fournisseur des devis : lien vers la fiche fournisseur (le nom reste, tel qu'au moment de l'import)
        if 'fournisseur_id' not in cx.colonnes('devis'):
            cx.execute("ALTER TABLE devis ADD COLUMN fournisseur_id TEXT")
        cx.execute('CREATE TABLE IF NOT EXISTS etat_global (cle TEXT PRIMARY KEY, contenu TEXT NOT NULL, version INTEGER NOT NULL, '
                   'empreinte TEXT NOT NULL, maj TEXT NOT NULL)')
        cx.execute('CREATE TABLE IF NOT EXISTS etat_versions (id INTEGER PRIMARY KEY AUTOINCREMENT, partie TEXT NOT NULL, '
                   'version INTEGER NOT NULL, empreinte TEXT NOT NULL, contenu TEXT NOT NULL, maj TEXT NOT NULL)')
        cx.execute('CREATE INDEX IF NOT EXISTS idx_etat_versions ON etat_versions(partie, version)')
        # Comptes et sessions (connexion) ; le journal, les décisions et les versions notent leur auteur
        cx.execute('CREATE TABLE IF NOT EXISTS comptes (identifiant TEXT PRIMARY KEY, nom TEXT NOT NULL DEFAULT \'\', '
                   'email TEXT NOT NULL DEFAULT \'\', role TEXT NOT NULL, source TEXT NOT NULL, mot_de_passe TEXT, '
                   'actif INTEGER NOT NULL DEFAULT 1, cree TEXT NOT NULL, derniere_connexion TEXT)')
        cx.execute('CREATE TABLE IF NOT EXISTS sessions (empreinte TEXT PRIMARY KEY, identifiant TEXT NOT NULL, nom TEXT NOT NULL, '
                   'role TEXT NOT NULL, cree TEXT NOT NULL, expire REAL NOT NULL, ip TEXT NOT NULL DEFAULT \'\')')
        for table in ('journal', 'decisions', 'etat_versions'):
            if 'auteur' not in cx.colonnes(table):
                cx.execute(f"ALTER TABLE {table} ADD COLUMN auteur TEXT NOT NULL DEFAULT ''")
        # Chemins des fichiers enregistrés relativement au dossier des fichiers (« <consultation>/<id> ») : la base
        # reste valable si le dossier de données change de place (autre poste, serveur, sauvegarde restaurée).
        # Les anciens chemins absolus sont convertis quand le fichier est bien à sa place attendue.
        for row in cx.execute('SELECT id, consultation, storepath FROM documents').fetchall():
            relatif = f'{row[1]}/{row[0]}'
            if row[2] != relatif and Path(row[2]).is_absolute() and (FILES / relatif).exists():
                cx.execute('UPDATE documents SET storepath=? WHERE id=?', (relatif, row[0]))
setup()


def journaliser(consultation, action: str, detail=''):
    try:
        with LOCK, db() as cx:
            cx.execute('INSERT INTO journal(ts,consultation,action,detail,auteur) VALUES (?,?,?,?,?)',
                       (timestamp(), consultation, action, detail if isinstance(detail, str) else json.dumps(detail, ensure_ascii=False), auteur()))
    except bdd.ERREURS:
        pass


def safe_id(value: str):
    if not re.fullmatch(r'[a-zA-Z0-9][a-zA-Z0-9_.-]{0,95}', value):
        raise HTTPException(400, 'Identifiant de consultation invalide')
    return value


def safe_relpath(value: str):
    parts = [p.strip() for p in value.replace('\\', '/').split('/') if p.strip()]
    if not parts or any(p in ('.','..') or '\x00' in p or ':' in p for p in parts):
        raise HTTPException(400, 'Chemin de fichier invalide')
    cleaned = [re.sub(r'[<>:"|?*\x00-\x1f]', '_', p)[:180] for p in parts]
    return '/'.join(cleaned)[:1000]


def safe_category(value: str):
    if value not in ('dce', 'reponse', 'devis', 'memoire', 'metres', 'autre'):
        raise HTTPException(400, 'Catégorie invalide')
    return value


def timestamp():
    return datetime.now(timezone.utc).isoformat(timespec='seconds')


def record_document(consultation: str, category: str, relative_path: str, path: Path, doc_type: str = ''):
    doc_id = uuid.uuid4().hex
    targetdir = FILES / consultation
    targetdir.mkdir(parents=True, exist_ok=True)
    target = targetdir / doc_id
    checksum = hashlib.sha256()
    with path.open('rb') as reader, target.open('wb') as writer:
        while chunk := reader.read(1024 * 1024):
            checksum.update(chunk)
            writer.write(chunk)
    size = target.stat().st_size
    row = (doc_id, consultation, category, relative_path, Path(relative_path).name, f'{consultation}/{doc_id}', size, checksum.hexdigest(), timestamp(), doc_type[:100])
    with LOCK, db() as cx:
        cx.execute('INSERT INTO documents VALUES (?,?,?,?,?,?,?,?,?,?)', row)
    return {'id':doc_id,'consultation':consultation,'category':category,'relpath':relative_path,'filename':Path(relative_path).name,'size':size,'sha256':checksum.hexdigest(),'created':row[-2],'document_type':doc_type}


def row_public(row):
    return {k: row[k] for k in row.keys() if k != 'storepath'}


def get_doc(consultation, doc_id):
    safe_id(consultation)
    if not re.fullmatch(r'[a-f0-9]{32}', doc_id):
        raise HTTPException(404, 'Fichier introuvable')
    with db() as cx:
        row = cx.execute('SELECT * FROM documents WHERE consultation=? AND id=?', (consultation, doc_id)).fetchone()
    if row is None:
        raise HTTPException(404, 'Fichier introuvable')
    return row


def _etat_charger(cx):
    """Assemble l'état des écrans à partir des tables. Renvoie (état ou None, versions par partie)."""
    glob = {r['cle']: r for r in cx.execute("SELECT cle, contenu, version FROM etat_global WHERE cle IN ('referentiels','interface')").fetchall()}
    rows = cx.execute('SELECT * FROM consultations ORDER BY ordre, id').fetchall()
    if not glob and not rows:
        return None, {}
    lots = {}
    for l in cx.execute('SELECT * FROM lots ORDER BY consultation, ordre').fetchall():
        lots.setdefault(l['consultation'], []).append(l)
    parties = {r['id']: etat_app.depuis_ligne(r['id'], r, lots.get(r['id'], [])) for r in rows}
    versions = {'c:' + r['id']: r['version'] for r in rows}
    elements = {}
    for prefixe, spec in etat_app.LISTES.items():
        enfants = {}
        en = spec.get('enfants')
        if en:
            for x in cx.execute(f"SELECT * FROM {en['table']} ORDER BY {en['parent']}, ordre").fetchall():
                enfants.setdefault(x[en['parent']], []).append(x)
        for r in cx.execute(f"SELECT * FROM {spec['table']} ORDER BY ordre, id").fetchall():
            cle = prefixe + ':' + r['id']
            elements[cle] = etat_app.element_depuis_ligne(prefixe, r['id'], r, enfants.get(r['id'], []))
            versions[cle] = r['version']
    ref = json.loads(glob['referentiels']['contenu']) if 'referentiels' in glob else {}
    cle_itf = _cle_interface()
    if cle_itf not in glob:
        glob.update({r['cle']: r for r in cx.execute('SELECT cle, contenu, version FROM etat_global WHERE cle=?', (cle_itf,)).fetchall()})
    itf = json.loads(glob[cle_itf]['contenu']) if cle_itf in glob else json.loads(glob['interface']['contenu']) if 'interface' in glob else {}
    if 'referentiels' in glob:
        versions['referentiels'] = glob['referentiels']['version']
    return etat_app.assembler(parties, etat_app.assembler_listes(elements, ref), itf), versions


def _cle_interface():
    # Écran ouvert, consultation sélectionnée, filtres : propres à chaque personne connectée
    return 'interface:' + auteur() if auteur() else 'interface'


def get_state():
    with db() as cx:
        return _etat_charger(cx)[0]


def _version_suivante(cx, partie):
    row = cx.execute('SELECT MAX(version) AS v FROM etat_versions WHERE partie=?', (partie,)).fetchone()
    return (row['v'] or 0) + 1


def _empreinte_version(cx, partie, version):
    row = cx.execute('SELECT empreinte FROM etat_versions WHERE partie=? AND version=?', (partie, version)).fetchone()
    return row['empreinte'] if row else None


def _archiver_version(cx, partie, version, contenu, maintenant):
    cx.execute('INSERT INTO etat_versions(partie,version,empreinte,contenu,maj,auteur) VALUES(?,?,?,?,?,?)',
               (partie, version, etat_app.empreinte(contenu), etat_app.canon(contenu), maintenant, auteur()))
    cx.execute('DELETE FROM etat_versions WHERE partie=? AND version<=?', (partie, version - 50))


def _versions_actuelles(cx):
    """{clé de partie: ligne (ordre, version, empreinte)} pour les consultations et les listes de référentiels."""
    actuelles = {'c:' + r['id']: r for r in cx.execute('SELECT id, ordre, version, empreinte FROM consultations').fetchall()}
    for prefixe, spec in etat_app.LISTES.items():
        for r in cx.execute(f"SELECT id, ordre, version, empreinte FROM {spec['table']}").fetchall():
            actuelles[prefixe + ':' + r['id']] = r
    return actuelles


def _ecrire_element(cx, prefixe, xid, element, ordre, version, empreinte, maintenant, existe):
    spec = etat_app.LISTES[prefixe]
    ligne, enfants = etat_app.element_vers_ligne(prefixe, element)
    cols = list(spec['champs'].values()) + ['autres', 'enfants_table']
    valeurs = [ligne[c] for c in cols]
    if existe:
        cx.execute(f"UPDATE {spec['table']} SET " + ', '.join(c + '=?' for c in cols) + ', ordre=?, version=?, empreinte=?, maj=? WHERE id=?',
                   valeurs + [ordre, version, empreinte, maintenant, xid])
    else:
        cx.execute(f"INSERT INTO {spec['table']}(id," + ','.join(cols) + ',ordre,version,empreinte,cree,maj) VALUES('
                   + ','.join(['?'] * (len(cols) + 6)) + ')', [xid] + valeurs + [ordre, version, empreinte, maintenant, maintenant])
    en = spec.get('enfants')
    if en:
        cx.execute(f"DELETE FROM {en['table']} WHERE {en['parent']}=?", (xid,))
        ccols = list(en['champs'].values())
        cx.executemany(f"INSERT INTO {en['table']}({en['parent']},ordre," + ','.join(ccols) + ',autres) VALUES('
                       + ','.join(['?'] * (len(ccols) + 3)) + ')',
                       [[xid, x['ordre']] + [x[c] for c in ccols] + [x['autres']] for x in enfants])


def _ecrire_lots(cx, cid, lots):
    """Met à jour les lots d'une consultation en gardant leur identifiant : un lot est reconnu par son code
    (« 3 », « ML1 »…), sinon par sa position. Les données de travail désignent un lot par ce code."""
    existants = cx.execute('SELECT id, ordre, code FROM lots WHERE consultation=?', (cid,)).fetchall()
    codes = [l['code'] for l in lots if l['code']]
    par_code = {r['code']: r['id'] for r in existants if r['code'] and codes.count(r['code']) == 1}
    par_ordre = {r['ordre']: r['id'] for r in existants}
    gardes = set()
    for l in lots:
        lid = par_code.get(l['code']) if l['code'] and codes.count(l['code']) == 1 else None
        if lid is None or lid in gardes:
            lid = par_ordre.get(l['ordre'])
            if lid in gardes or (lid is not None and any(r['id'] == lid and r['code'] and r['code'] != l['code'] and r['code'] in codes
                                                          for r in existants)):
                lid = None
        if lid is None:
            cx.execute('INSERT INTO lots(consultation,ordre,numero,code,intitule,retenu,autres) VALUES(?,?,?,?,?,?,?)',
                       (cid, l['ordre'], l['numero'], l['code'], l['intitule'], l['retenu'], l['autres']))
            lid = cx.execute('SELECT MAX(id) AS i FROM lots WHERE consultation=?', (cid,)).fetchone()['i']
        else:
            cx.execute('UPDATE lots SET ordre=?, numero=?, code=?, intitule=?, retenu=?, autres=? WHERE id=?',
                       (l['ordre'], l['numero'], l['code'], l['intitule'], l['retenu'], l['autres'], lid))
        gardes.add(lid)
    for r in existants:
        if r['id'] not in gardes:
            cx.execute('DELETE FROM lots WHERE id=?', (r['id'],))


def _ecrire_consultation(cx, cid, partie, ordre, version, empreinte, maintenant, existe):
    ligne, lots, decision = etat_app.vers_ligne(partie)
    cols = ['intitule', 'acheteur', 'date_limite', 'lot_libelle', 'statut', 'montant', 'avancement', 'decision',
            'cas_autres', 'fiche', 'fiche_lots', 'contexte', 'donnees']
    valeurs = [ligne[c] for c in cols]
    if existe:
        cx.execute('UPDATE consultations SET ' + ', '.join(c + '=?' for c in cols) + ', ordre=?, version=?, empreinte=?, maj=? WHERE id=?',
                   valeurs + [ordre, version, empreinte, maintenant, cid])
    else:
        cx.execute('INSERT INTO consultations(id,' + ','.join(cols) + ',ordre,version,empreinte,cree,maj) VALUES('
                   + ','.join(['?'] * (len(cols) + 6)) + ')', [cid] + valeurs + [ordre, version, empreinte, maintenant, maintenant])
    _ecrire_lots(cx, cid, lots)
    if decision is not None:
        derniere = cx.execute('SELECT decision, commentaire FROM decisions WHERE consultation=? ORDER BY id DESC LIMIT 1', (cid,)).fetchone()
        if (derniere is None and (decision['decision'] or decision['commentaire'])) or \
                (derniere is not None and (derniere['decision'], derniere['commentaire']) != (decision['decision'], decision['commentaire'])):
            cx.execute('INSERT INTO decisions(consultation,decision,commentaire,created,auteur) VALUES(?,?,?,?,?)',
                       (cid, decision['decision'], decision['commentaire'], maintenant, auteur()))


def _supprimer_partie(cx, cle):
    prefixe, xid = cle.split(':', 1)
    if prefixe == 'c':
        cx.execute('DELETE FROM lots WHERE consultation=?', (xid,))
        cx.execute('DELETE FROM decisions WHERE consultation=?', (xid,))
        cx.execute('DELETE FROM consultations WHERE id=?', (xid,))
        return
    spec = etat_app.LISTES[prefixe]
    if spec.get('enfants'):
        cx.execute(f"DELETE FROM {spec['enfants']['table']} WHERE {spec['enfants']['parent']}=?", (xid,))
    cx.execute(f"DELETE FROM {spec['table']} WHERE id=?", (xid,))


def _etat_enregistrer(cx, nouvel, base=None, confirme=False, historiser=True):
    """Enregistre l'état envoyé par un écran, partie par partie : chaque consultation, chaque fournisseur, chaque
    membre de l'équipe, chaque personne pour les visites, et le reste des référentiels.

    base : versions des parties telles que l'écran les a chargées ({'c:<id>': n, 'f:<id>': n, 'referentiels': n}).
    Sans base (ancien écran, restauration, migration), tout ce qui diffère est écrit.
    Avec base, une partie n'est écrite que si l'écran l'a modifiée ; si un autre poste l'a modifiée entre-temps,
    elle est signalée en conflit et laissée telle quelle. Les autres parties ne sont jamais écrasées."""
    consultations, referentiels, interface = etat_app.decomposer(nouvel)
    elements, referentiels = etat_app.decomposer_listes(referentiels)
    parties = {'c:' + cid: p for cid, p in consultations.items()}
    parties.update(elements)
    actuelles = _versions_actuelles(cx)
    cle_itf = _cle_interface()
    glob = {r['cle']: r for r in cx.execute('SELECT cle, version, empreinte FROM etat_global WHERE cle IN (?,?)', ('referentiels', cle_itf)).fetchall()}
    conflits, ecrire, supprimer = [], {}, []

    def decider(cle, contenu, actuelle):
        e = etat_app.empreinte(contenu)
        if actuelle is not None and actuelle['empreinte'] == e:
            return False
        if base is None:
            return True
        b = base.get(cle)
        if actuelle is None:
            if b is None:
                return True                                  # créée sur ce poste
            if _empreinte_version(cx, cle, b) == e:
                return False                                 # supprimée ailleurs, pas modifiée ici
        else:
            if b == actuelle['version']:
                return True
            if b is not None and _empreinte_version(cx, cle, b) == e:
                return False                                 # modifiée ailleurs, pas ici
        conflits.append(cle)
        return False

    for cle, contenu in parties.items():
        if decider(cle, contenu, actuelles.get(cle)):
            ecrire[cle] = contenu
    for cle, a in actuelles.items():
        if cle in parties:
            continue
        if base is None or base.get(cle) == a['version']:
            supprimer.append(cle)
        elif cle in base:
            conflits.append(cle)
    ecrire_ref = decider('referentiels', referentiels, glob.get('referentiels'))

    supprimees = [c[2:] for c in supprimer if c.startswith('c:')]
    if supprimees and not confirme:
        # Garde-fou : un état qui fait disparaître une consultation ayant des fichiers est refusé
        # (cas d'une page chargée pendant que le serveur était arrêté), sauf suppression confirmée.
        avec_fichiers = [c for c in supprimees if cx.execute('SELECT 1 FROM documents WHERE consultation=? LIMIT 1', (c,)).fetchone()]
        if avec_fichiers:
            raise HTTPException(409, 'Enregistrement refusé : il ferait disparaître la ou les consultations '
                                + ', '.join(avec_fichiers) + '. Rechargez la page.')

    maintenant = timestamp()
    if historiser and (ecrire or supprimer or ecrire_ref):
        ancien, _ = _etat_charger(cx)
        if ancien is not None:
            cx.execute('INSERT INTO app_state_historique(payload,updated) VALUES(?,?)', (json.dumps(ancien, ensure_ascii=False), maintenant))
            cx.execute('DELETE FROM app_state_historique WHERE id NOT IN (SELECT id FROM app_state_historique ORDER BY id DESC LIMIT 200)')

    # ordre d'affichage : celui de l'écran pour une écriture complète, sinon les nouveautés vont en fin de liste
    rang, ordre_max = {}, {}
    for cle in parties:
        p = cle.split(':', 1)[0]
        rang[cle] = sum(1 for k in rang if k.split(':', 1)[0] == p)
    for cle, a in actuelles.items():
        p = cle.split(':', 1)[0]
        ordre_max[p] = max(ordre_max.get(p, -1), a['ordre'])
    for cle, contenu in ecrire.items():
        prefixe, xid = cle.split(':', 1)
        existe = cle in actuelles
        if base is None:
            ordre = rang[cle]
        elif existe:
            ordre = actuelles[cle]['ordre']
        else:
            ordre_max[prefixe] = ordre_max.get(prefixe, -1) + 1
            ordre = ordre_max[prefixe]
        version = _version_suivante(cx, cle)
        e = etat_app.empreinte(contenu)
        if prefixe == 'c':
            _ecrire_consultation(cx, xid, contenu, ordre, version, e, maintenant, existe)
        else:
            _ecrire_element(cx, prefixe, xid, contenu, ordre, version, e, maintenant, existe)
        _archiver_version(cx, cle, version, contenu, maintenant)
    for cle in supprimer:
        _supprimer_partie(cx, cle)
    for cle, contenu, versionner in (('referentiels', referentiels, ecrire_ref), (cle_itf, interface, None)):
        actuelle = glob.get(cle)
        e = etat_app.empreinte(contenu)
        if versionner is False or (actuelle is not None and actuelle['empreinte'] == e):
            continue
        version = _version_suivante(cx, cle) if versionner else (actuelle['version'] + 1 if actuelle else 1)
        cx.execute('INSERT INTO etat_global(cle,contenu,version,empreinte,maj) VALUES(?,?,?,?,?) ON CONFLICT(cle) DO UPDATE SET '
                   'contenu=excluded.contenu, version=excluded.version, empreinte=excluded.empreinte, maj=excluded.maj',
                   (cle, etat_app.canon(contenu), version, e, maintenant))
        if versionner:
            _archiver_version(cx, cle, version, contenu, maintenant)
    versions = {cle: r['version'] for cle, r in _versions_actuelles(cx).items()}
    ref = cx.execute("SELECT version FROM etat_global WHERE cle='referentiels'").fetchone()
    if ref:
        versions['referentiels'] = ref['version']
    ecrites = list(ecrire) + supprimer + (['referentiels'] if ecrire_ref else [])
    return {'ecrites': ecrites, 'conflits': conflits, 'versions': versions}


def _fournisseur_id(cx, nom, fid=''):
    """Identifiant de la fiche fournisseur : celui donné s'il existe, sinon la fiche de même nom (casse et espaces ignorés)."""
    if fid and cx.execute('SELECT 1 FROM fournisseurs WHERE id=?', (fid,)).fetchone():
        return fid
    cible = ' '.join(str(nom or '').split()).casefold()
    if not cible:
        return None
    for r in cx.execute('SELECT id, nom FROM fournisseurs').fetchall():
        if ' '.join(str(r['nom'] or '').split()).casefold() == cible:
            return r['id']
    return None


def _relier_fournisseurs(cx):
    """Relie aux fiches fournisseurs les demandes de prix et les devis qui ne le sont pas encore."""
    for r in cx.execute("SELECT id, fournisseur, fournisseur_id FROM demandes_prix").fetchall():
        fid = _fournisseur_id(cx, r['fournisseur'], r['fournisseur_id'])
        if fid and fid != r['fournisseur_id']:
            cx.execute('UPDATE demandes_prix SET fournisseur_id=? WHERE id=?', (fid, r['id']))
    for r in cx.execute('SELECT v.id, v.fournisseur, d.fournisseur_id AS fid FROM devis v LEFT JOIN demandes_prix d ON d.id=v.demande_id '
                        'WHERE v.fournisseur_id IS NULL').fetchall():
        fid = _fournisseur_id(cx, r['fournisseur'], r['fid'] or '')
        if fid:
            cx.execute('UPDATE devis SET fournisseur_id=? WHERE id=?', (fid, r['id']))


def _absorber_ancien_etat(cx, payload, updated):
    """Ancien format (tout l'état dans une ligne) : réparti dans les tables si la base est encore vide, et gardé
    dans l'historique des versions (restaurable depuis Paramètres) ; rien n'est perdu."""
    if not (cx.execute('SELECT 1 FROM etat_global LIMIT 1').fetchone() or cx.execute('SELECT 1 FROM consultations LIMIT 1').fetchone()):
        _etat_enregistrer(cx, json.loads(payload), None, confirme=True, historiser=False)
    cx.execute('INSERT INTO app_state_historique(payload,updated) VALUES(?,?)', (payload, updated or timestamp()))


def _migrer_app_state():
    """Mise à jour de la structure, sans rien perdre :
    - ancienne table app_state (tout l'état en une ligne) : répartie dans les tables, archivée dans l'historique,
      puis supprimée ;
    - fournisseurs, équipe et visites encore rangés dans les référentiels : ils passent dans leurs tables ;
    - demandes de prix et devis reliés à la fiche de leur fournisseur."""
    with LOCK, db() as cx:
        if cx.colonnes('app_state'):
            row = cx.execute('SELECT payload, updated FROM app_state WHERE id=1').fetchone()
            if row:
                _absorber_ancien_etat(cx, row['payload'], row['updated'])
            cx.execute('DROP TABLE app_state')
        ref = cx.execute("SELECT contenu FROM etat_global WHERE cle='referentiels'").fetchone()
        if ref and etat_app.decomposer_listes(json.loads(ref['contenu']))[0]:
            _etat_enregistrer(cx, _etat_charger(cx)[0], None, confirme=True, historiser=False)
        _relier_fournisseurs(cx)


_migrer_app_state()


@app.get('/')
def root():
    return FileResponse(ROOT / 'static' / 'index.html', headers={'Cache-Control': 'no-cache'})


# ------------------------------------------------------------------------------------------- connexion et droits
LIMITEUR = auth.Limiteur()
CHEMINS_PUBLICS = ('/static/', '/api/health', '/api/auth/', '/connexion')
# Actions réservées aux administrateurs (méthode, début du chemin) ; le reste de l'écriture : chargés d'affaires
ADMIN = (('DELETE', '/api/consultations/'), ('POST', '/api/integrite/corriger'), ('POST', '/api/state/historique/'),
         ('GET', '/api/sauvegarde.zip'), ('PUT', '/api/parametres/'), ('POST', '/api/parametres/'),
         ('GET', '/api/parametres/export.json'), ('*', '/api/comptes'))


def droit_requis(methode: str, chemin: str) -> str:
    for m, debut in ADMIN:
        if (m == '*' or m == methode) and chemin.startswith(debut):
            return 'admin'
    return 'lecture' if methode in ('GET', 'HEAD', 'OPTIONS') else 'charge'


def _ip(request) -> str:
    # Derrière un proxy, la DERNIÈRE adresse de X-Forwarded-For est celle que le proxy a vue ; les précédentes
    # viennent du client et peuvent être inventées (elles ne servent donc pas à limiter les essais).
    fw = request.headers.get('x-forwarded-for', '')
    return (fw.split(',')[-1].strip() if fw else (request.client.host if request.client else ''))[:64]


HTTPS_FORCE = os.environ.get('SIE_HTTPS') == '1'      # derrière un proxy HTTPS (VPS) : cookies « Secure », HSTS


@app.middleware('http')
async def entetes_securite(request: Request, call_next):
    r = await call_next(request)
    r.headers.setdefault('X-Content-Type-Options', 'nosniff')
    r.headers.setdefault('X-Frame-Options', 'SAMEORIGIN')
    r.headers.setdefault('Referrer-Policy', 'same-origin')
    if HTTPS_FORCE:
        r.headers.setdefault('Strict-Transport-Security', 'max-age=31536000')
    return r


def _session(jeton):
    if not jeton:
        return None
    with db() as cx:
        r = cx.execute('SELECT identifiant, nom, role, expire FROM sessions WHERE empreinte=?', (auth.empreinte_jeton(jeton),)).fetchone()
        if r is None or r['expire'] < datetime.now(timezone.utc).timestamp():
            return None
        c = cx.execute('SELECT actif FROM comptes WHERE identifiant=?', (r['identifiant'],)).fetchone()
        if c is not None and not c['actif']:
            return None
    return {'identifiant': r['identifiant'], 'nom': r['nom'], 'role': r['role']}


@app.middleware('http')
async def controle_acces(request: Request, call_next):
    chemin, methode = request.url.path, request.method
    if MODE_AUTH == 'aucune':
        return await call_next(request)
    # Requêtes d'écriture venant d'un autre site : refusées (le cookie de session est déjà SameSite=Lax)
    origine = request.headers.get('origin')
    if methode not in ('GET', 'HEAD', 'OPTIONS') and origine and origine.split('://', 1)[-1] != request.headers.get('host', ''):
        return JSONResponse({'detail': 'Origine refusée'}, status_code=403)
    u = await asyncio.to_thread(_session, request.cookies.get(auth.COOKIE))
    if u is None:
        if chemin.startswith(CHEMINS_PUBLICS):
            return await call_next(request)
        if chemin == '/':
            return RedirectResponse('/connexion', status_code=303)
        return JSONResponse({'detail': 'Session expirée : reconnectez-vous'}, status_code=401)
    requis = droit_requis(methode, chemin)
    if auth.NIVEAU.get(u['role'], 0) < auth.NIVEAU[requis]:
        return JSONResponse({'detail': 'Action réservée aux administrateurs' if requis == 'admin'
                             else 'Accès en lecture seule : cette modification n’est pas permise'}, status_code=403)
    jeton = UTILISATEUR.set(u)
    try:
        return await call_next(request)
    finally:
        UTILISATEUR.reset(jeton)


@app.get('/connexion')
def page_connexion():
    return FileResponse(ROOT / 'static' / 'connexion.html', headers={'Cache-Control': 'no-cache'})


@app.post('/api/auth/connexion')
async def connexion(request: Request):
    if MODE_AUTH == 'aucune':
        return {'ok': True, 'mode': MODE_AUTH}
    try:
        b = await request.json()
    except ValueError:
        raise HTTPException(400, 'Requête invalide')
    ident = auth.normaliser_identifiant(str(b.get('identifiant') or ''))
    mdp = str(b.get('mot_de_passe') or '')
    ip = _ip(request)
    if LIMITEUR.bloque('u:' + ident, 'ip:' + ip):
        raise HTTPException(429, 'Trop d’essais : réessayez dans 10 minutes')
    if not ident or not mdp:
        raise HTTPException(400, 'Saisissez votre identifiant et votre mot de passe')
    maintenant = timestamp()
    if MODE_AUTH == 'ldap':
        try:
            infos = await asyncio.to_thread(auth.ldap_authentifier, ident, mdp)
        except auth.AnnuaireErreur as exc:
            journaliser(None, 'connexion_annuaire_indisponible', {'identifiant': ident, 'erreur': str(exc)[:300]})
            raise HTTPException(503, 'L’annuaire Windows ne répond pas : réessayez, ou prévenez l’administrateur')
        with LOCK, db() as cx:
            c = cx.execute('SELECT actif FROM comptes WHERE identifiant=?', (ident,)).fetchone()
            if infos and c is not None and not c['actif']:
                infos = None                                   # désactivé dans l'outil par un administrateur
            if infos:
                cx.execute('INSERT INTO comptes(identifiant,nom,email,role,source,actif,cree,derniere_connexion) VALUES(?,?,?,?,?,1,?,?) '
                           'ON CONFLICT(identifiant) DO UPDATE SET nom=excluded.nom, email=excluded.email, role=excluded.role, '
                           'source=excluded.source, derniere_connexion=excluded.derniere_connexion',
                           (ident, infos['nom'], infos['email'], infos['role'], 'annuaire', maintenant, maintenant))
    else:
        with LOCK, db() as cx:
            c = cx.execute("SELECT * FROM comptes WHERE identifiant=? AND source='locale'", (ident,)).fetchone()
            ok = c is not None and c['actif'] and c['mot_de_passe'] and auth.verifier(mdp, c['mot_de_passe'])
            infos = {'nom': c['nom'], 'role': c['role']} if ok else None
            if infos:
                cx.execute('UPDATE comptes SET derniere_connexion=? WHERE identifiant=?', (maintenant, ident))
    if not infos:
        LIMITEUR.echec('u:' + ident, 'ip:' + ip)
        journaliser(None, 'connexion_refusee', {'identifiant': ident, 'ip': ip})
        raise HTTPException(401, 'Identifiant ou mot de passe incorrect, ou compte sans accès à l’outil')
    LIMITEUR.reussite('u:' + ident)
    jeton, empreinte = auth.nouveau_jeton()
    fin = datetime.now(timezone.utc).timestamp() + auth.DUREE_SESSION
    with LOCK, db() as cx:
        cx.execute('DELETE FROM sessions WHERE expire<?', (datetime.now(timezone.utc).timestamp(),))
        cx.execute('INSERT INTO sessions(empreinte,identifiant,nom,role,cree,expire,ip) VALUES(?,?,?,?,?,?,?)',
                   (empreinte, ident, infos['nom'] or ident, infos['role'], maintenant, fin, ip))
    jt = UTILISATEUR.set({'identifiant': ident, 'nom': infos['nom'], 'role': infos['role']})
    try:
        journaliser(None, 'connexion', {'ip': ip, 'role': infos['role']})
    finally:
        UTILISATEUR.reset(jt)
    r = JSONResponse({'ok': True, 'nom': infos['nom'] or ident, 'role': infos['role']})
    https = HTTPS_FORCE or request.url.scheme == 'https' or request.headers.get('x-forwarded-proto') == 'https'
    r.set_cookie(auth.COOKIE, jeton, max_age=auth.DUREE_SESSION, httponly=True, samesite='lax', secure=https, path='/')
    return r


@app.post('/api/auth/deconnexion')
def deconnexion(request: Request):
    j = request.cookies.get(auth.COOKIE)
    if j:
        with LOCK, db() as cx:
            cx.execute('DELETE FROM sessions WHERE empreinte=?', (auth.empreinte_jeton(j),))
    r = JSONResponse({'ok': True})
    r.delete_cookie(auth.COOKIE, path='/')
    return r


@app.get('/api/auth/mode')
def auth_mode():
    return {'mode': MODE_AUTH}


@app.get('/api/auth/moi')
def moi(request: Request):
    u = _session(request.cookies.get(auth.COOKIE)) if MODE_AUTH != 'aucune' else UTILISATEUR.get()
    if u is None:
        raise HTTPException(401, 'Non connecté')
    return {'mode': MODE_AUTH, **u, 'libelle_role': auth.ROLES.get(u['role'], u['role'])}


@app.get('/api/comptes')
def comptes_liste():
    with db() as cx:
        rows = cx.execute('SELECT identifiant, nom, email, role, source, actif, cree, derniere_connexion FROM comptes ORDER BY nom, identifiant').fetchall()
    groupes = {r: os.environ.get(f'SIE_GROUPE_{k}', d) for r, k, d in (('admin', 'ADMIN', 'SIE-Tender-Admin'),
               ('charge', 'CHARGE', 'SIE-Tender-Charge'), ('lecture', 'LECTURE', 'SIE-Tender-Lecture'))}
    return {'mode': MODE_AUTH, 'roles': auth.ROLES, 'groupes': groupes, 'moi': auteur(), 'comptes': [dict(r) for r in rows]}


@app.post('/api/comptes')
async def comptes_creer(request: Request):
    """Compte local (mode « locale » seulement : en mode annuaire, les comptes viennent de Windows)."""
    if MODE_AUTH != 'locale':
        raise HTTPException(400, 'Les comptes viennent de l’annuaire Windows : ajoutez la personne au groupe voulu')
    b = await request.json()
    ident = auth.normaliser_identifiant(str(b.get('identifiant') or ''))
    role = str(b.get('role') or '')
    mdp = str(b.get('mot_de_passe') or '')
    if not ident or role not in auth.ROLES:
        raise HTTPException(400, 'Identifiant ou rôle invalide')
    if (err := auth.mot_de_passe_valable(mdp)):
        raise HTTPException(400, 'Mot de passe : ' + err)
    with LOCK, db() as cx:
        if cx.execute('SELECT 1 FROM comptes WHERE identifiant=?', (ident,)).fetchone():
            raise HTTPException(409, 'Ce compte existe déjà')
        cx.execute("INSERT INTO comptes(identifiant,nom,email,role,source,mot_de_passe,actif,cree) VALUES(?,?,?,?,'locale',?,1,?)",
                   (ident, str(b.get('nom') or '')[:120], str(b.get('email') or '')[:200], role, auth.hacher(mdp), timestamp()))
    journaliser(None, 'compte_cree', {'identifiant': ident, 'role': role})
    return comptes_liste()


@app.patch('/api/comptes/{identifiant}')
async def comptes_modifier(identifiant: str, request: Request):
    """Rôle (comptes locaux), activation (tous : couper l'accès à l'outil sans toucher à Windows), mot de passe (locaux)."""
    b = await request.json()
    with LOCK, db() as cx:
        c = cx.execute('SELECT * FROM comptes WHERE identifiant=?', (identifiant,)).fetchone()
        if c is None:
            raise HTTPException(404, 'Compte introuvable')
        if identifiant == auteur() and ('actif' in b and not b['actif'] or b.get('role', 'admin') != 'admin'):
            raise HTTPException(400, 'Vous ne pouvez pas retirer vos propres droits d’administrateur')
        if 'actif' in b:
            cx.execute('UPDATE comptes SET actif=? WHERE identifiant=?', (1 if b['actif'] else 0, identifiant))
            if not b['actif']:
                cx.execute('DELETE FROM sessions WHERE identifiant=?', (identifiant,))
        if 'role' in b:
            if c['source'] != 'locale':
                raise HTTPException(400, 'Le rôle d’un compte Windows se règle par ses groupes dans l’annuaire')
            if b['role'] not in auth.ROLES:
                raise HTTPException(400, 'Rôle inconnu')
            cx.execute('UPDATE comptes SET role=? WHERE identifiant=?', (b['role'], identifiant))
            cx.execute('UPDATE sessions SET role=? WHERE identifiant=?', (b['role'], identifiant))
        if 'mot_de_passe' in b:
            if c['source'] != 'locale':
                raise HTTPException(400, 'Le mot de passe d’un compte Windows se change dans Windows')
            if (err := auth.mot_de_passe_valable(str(b['mot_de_passe']))):
                raise HTTPException(400, 'Mot de passe : ' + err)
            cx.execute('UPDATE comptes SET mot_de_passe=? WHERE identifiant=?', (auth.hacher(str(b['mot_de_passe'])), identifiant))
            cx.execute('DELETE FROM sessions WHERE identifiant=?', (identifiant,))
    journaliser(None, 'compte_modifie', {'identifiant': identifiant, **{k: (v if k != 'mot_de_passe' else '***') for k, v in b.items()}})
    return comptes_liste()


@app.get('/api/health')
def health():
    return {'status':'ok','mode':'serveur' if bdd.POSTGRES else 'local','version':'1.0','storage':str(DATA),'base':bdd.MOTEUR}


@app.get('/api/state')
def state_get():
    with db() as cx:
        data, versions = _etat_charger(cx)
    return {'data': data, 'versions': versions}


@app.put('/api/state')
async def state_put(request: Request):
    raw = await request.body()
    if len(raw) > 12 * 1024 * 1024:
        raise HTTPException(413, 'État applicatif trop volumineux')
    try:
        state = json.loads(raw)
        if not isinstance(state, dict):
            raise ValueError('L’état doit être un objet')
    except (ValueError, UnicodeDecodeError):
        raise HTTPException(400, 'JSON invalide')
    base = state.pop('_versions', None)
    if base is not None and not (isinstance(base, dict) and all(isinstance(k, str) and isinstance(v, int) and not isinstance(v, bool)
                                                                for k, v in base.items())):
        raise HTTPException(400, 'Versions invalides')
    confirme = request.headers.get('X-SIE-Suppression') == 'confirmee'
    with LOCK, db() as cx:
        resultat = _etat_enregistrer(cx, state, base, confirme)
    if resultat['conflits']:
        journaliser(None, 'etat_conflit', {'parties': resultat['conflits']})
    return {'ok':True,'saved_at':timestamp(), **resultat}


def consultations_etat(state):
    st = state.get('state') or {}
    return {c.get('id') for c in (state.get('baseCases') or []) + (st.get('newCases') or []) if isinstance(c, dict) and c.get('id')}


@app.get('/api/state/historique')
def state_historique():
    # Versions précédentes de l'état (les 200 dernières) pour restauration en cas d'erreur.
    with db() as cx:
        rows = cx.execute('SELECT id, payload, updated FROM app_state_historique ORDER BY id DESC LIMIT 200').fetchall()
    return {'versions': [{'id': r['id'], 'updated': r['updated'], 'consultations': sorted(consultations_etat(json.loads(r['payload'])))} for r in rows]}


@app.post('/api/state/historique/{version}/restaurer')
def state_restaurer(version: int):
    with LOCK, db() as cx:
        row = cx.execute('SELECT payload FROM app_state_historique WHERE id=?', (version,)).fetchone()
        if row is None:
            raise HTTPException(404, 'Version introuvable')
        _etat_enregistrer(cx, json.loads(row['payload']), None, confirme=True)
    return {'ok': True}


@app.get('/api/files/{consultation}')
def files_list(consultation: str):
    safe_id(consultation)
    with db() as cx:
        rows = cx.execute('SELECT * FROM documents WHERE consultation=? ORDER BY created DESC', (consultation,)).fetchall()
    return {'files':[row_public(row) for row in rows]}


@app.post('/api/files/{consultation}/upload')
async def files_upload(consultation: str, file: UploadFile = File(...), category: str = Form('dce'), relpath: str = Form(''), document_type: str = Form('')):
    safe_id(consultation)
    safe_category(category)
    relative = safe_relpath(relpath or file.filename or 'document')
    with tempfile.NamedTemporaryFile(dir=TEMP, delete=False) as tmp:
        temp = Path(tmp.name)
        try:
            while chunk := await file.read(1024 * 1024):
                tmp.write(chunk)
        except Exception:
            temp.unlink(missing_ok=True)
            raise
    try:
        saved = record_document(consultation,category,relative,temp,document_type)
    finally:
        temp.unlink(missing_ok=True)
        await file.close()
    journaliser(consultation, 'import_fichier', {'fichier': relative, 'categorie': category, 'taille': saved['size']})
    return {'file':saved}


_IMPORTS_EN_COURS: dict[str, asyncio.Lock] = {}


@app.post('/api/files/{consultation}/chunk')
async def files_chunk(request: Request, consultation: str, upload_id: str, filename: str, relpath: str, category: str='dce', document_type: str='', index: int=0, total: int=1):
    safe_id(consultation); safe_category(category)
    relpath=safe_relpath(relpath or filename)
    if not re.fullmatch(r'[a-f0-9]{32}',upload_id) or total<1 or total>200000 or index<0 or index>=total:
        raise HTTPException(400,'Session d’import invalide')
    source=TEMP / (upload_id+'.part')
    pos=TEMP / (upload_id+'.next')
    owner=TEMP / (upload_id+'.owner')
    # Verrou asyncio propre à cet import : l'ancien RLock de threading ne protégeait rien entre deux « await ».
    verrou=_IMPORTS_EN_COURS.setdefault(upload_id, asyncio.Lock())
    async with verrou:
        if index == 0:
            owner.write_text(consultation)
        elif not owner.exists() or owner.read_text() != consultation:
            raise HTTPException(409,'Import rattaché à une autre consultation ou expiré')
        expected=int(pos.read_text()) if pos.exists() else 0
        if index != expected:
            raise HTTPException(409,f'Bloc attendu : {expected}')
        size=0
        try:
            with source.open('ab' if index else 'wb') as stream:
                async for chunk in request.stream():
                    size+=len(chunk)
                    if size>10*1024*1024:
                        raise HTTPException(413,'Bloc trop volumineux (10 Mo max)')
                    stream.write(chunk)
        except HTTPException:
            source.unlink(missing_ok=True); pos.unlink(missing_ok=True); owner.unlink(missing_ok=True)
            raise
        if index == total-1:
            try:
                saved = record_document(consultation,category,relpath,source,document_type)
            finally:
                source.unlink(missing_ok=True); pos.unlink(missing_ok=True); owner.unlink(missing_ok=True)
                _IMPORTS_EN_COURS.pop(upload_id, None)
            journaliser(consultation, 'import_fichier', {'fichier': relpath, 'categorie': category, 'taille': saved['size'], 'blocs': total})
            return {'complete':True,'file':saved}
        pos.write_text(str(index+1))
    return {'complete':False,'next':index+1}


@app.get('/api/files/{consultation}/{doc_id}/download')
def files_download(consultation: str, doc_id: str, inline: int = 0):
    # inline=1 : PDF et images s'ouvrent dans le navigateur (lien direct vers une page : …?inline=1#page=12).
    # Les autres formats sont toujours téléchargés (jamais de HTML/SVG affiché depuis le serveur).
    row=get_doc(consultation,doc_id)
    ext=Path(row['filename']).suffix.lower()
    types={'.pdf':'application/pdf','.png':'image/png','.jpg':'image/jpeg','.jpeg':'image/jpeg','.gif':'image/gif','.txt':'text/plain; charset=utf-8'}
    if inline and ext in types:
        return FileResponse(_chemin(row), filename=row['filename'], media_type=types[ext], content_disposition_type='inline',
                            headers={'X-Content-Type-Options': 'nosniff', 'Content-Security-Policy': "default-src 'none'; img-src 'self'; style-src 'unsafe-inline'"})
    return FileResponse(_chemin(row), filename=row['filename'], media_type='application/octet-stream')


@app.delete('/api/files/{consultation}/{doc_id}')
def files_delete(consultation: str, doc_id: str):
    row=get_doc(consultation,doc_id)
    with LOCK, db() as cx:
        cx.execute('DELETE FROM documents WHERE consultation=? AND id=?',(consultation,doc_id))
    Path(_chemin(row)).unlink(missing_ok=True)
    journaliser(consultation, 'suppression_fichier', {'fichier': row['relpath']})
    return {'ok':True}



# ---------------------------------------------------------------------------------------------- archives ZIP
# Les DCE arrivent souvent en ZIP, parfois imbriqués (un ZIP par lot dans le ZIP du DCE). On les déplie côté serveur.
FICHIERS_IGNORES = re.compile(r'(^|/)(__MACOSX|\.DS_Store|Thumbs\.db|desktop\.ini|~\$[^/]*)(/|$)', re.I)
ZIP_MAX_FICHIERS = 10000
ZIP_MAX_OCTETS = 6 * 1024 ** 3
IMPORT_SERVEUR = DATA / 'import'


def _nom_zip(info: zipfile.ZipInfo) -> str:
    # Sans le drapeau UTF-8, Python décode en CP437 : les noms Windows (CP850) ou UTF-8 deviennent illisibles.
    if info.flag_bits & 0x800:
        return info.filename
    brut = info.filename.encode('cp437', errors='replace')
    try:
        return brut.decode('utf-8')
    except UnicodeDecodeError:
        pass
    # Windows : CP850 (DOS) ou CP1252 (ANSI) selon l'outil. On garde le décodage qui donne le plus de lettres françaises.
    francais = set("éèêëàâäîïôöûüùçÉÈÊÀÂÎÔÛÇœŒ'’")
    candidats = []
    for codage in ('cp1252', 'cp850'):
        try:
            t = brut.decode(codage)
        except UnicodeDecodeError:
            continue
        candidats.append((sum(c in francais for c in t) - 3 * sum(c in 'ÞþÐð×ÆØ¤' for c in t), t))
    return max(candidats)[1] if candidats else info.filename


def extraire_zip(consultation: str, category: str, archive: Path, prefixe: str, profondeur: int = 0, bilan: dict | None = None) -> dict:
    bilan = bilan if bilan is not None else {'fichiers': 0, 'octets': 0, 'ignores': 0, 'erreurs': []}
    try:
        z = zipfile.ZipFile(archive)
    except zipfile.BadZipFile:
        bilan['erreurs'].append(f'{prefixe}.zip : archive illisible')
        return bilan
    with z:
        for info in z.infolist():
            if info.is_dir():
                continue
            nom = _nom_zip(info)
            if FICHIERS_IGNORES.search(nom):
                bilan['ignores'] += 1
                continue
            if info.flag_bits & 0x1:
                bilan['erreurs'].append(f'{nom} : fichier protégé par mot de passe')
                continue
            if bilan['fichiers'] >= ZIP_MAX_FICHIERS or bilan['octets'] + info.file_size > ZIP_MAX_OCTETS:
                bilan['erreurs'].append('Archive trop volumineuse : extraction arrêtée')
                return bilan
            relatif = safe_relpath(f'{prefixe}/{nom}')
            with tempfile.NamedTemporaryFile(dir=TEMP, delete=False) as tmp:
                temp = Path(tmp.name)
            try:
                with z.open(info) as src, temp.open('wb') as dst:
                    shutil.copyfileobj(src, dst, 1024 * 1024)
                if relatif.lower().endswith('.zip') and profondeur < 3:
                    extraire_zip(consultation, category, temp, relatif[:-4], profondeur + 1, bilan)
                else:
                    record_document(consultation, category, relatif, temp)
                    bilan['fichiers'] += 1
                    bilan['octets'] += info.file_size
            except Exception as exc:  # une pièce abîmée ne doit pas bloquer le reste du DCE
                bilan['erreurs'].append(f'{nom} : {exc}')
            finally:
                temp.unlink(missing_ok=True)
    return bilan


@app.post('/api/files/{consultation}/{doc_id}/extraire')
async def files_extraire(consultation: str, doc_id: str):
    row = get_doc(consultation, doc_id)
    if not row['relpath'].lower().endswith('.zip'):
        raise HTTPException(400, 'Ce fichier n’est pas une archive ZIP')
    prefixe = row['relpath'][:-4]
    bilan = await asyncio.to_thread(extraire_zip, consultation, row['category'], Path(_chemin(row)), prefixe)
    if bilan['fichiers']:
        with LOCK, db() as cx:
            cx.execute('DELETE FROM documents WHERE consultation=? AND id=?', (consultation, doc_id))
        Path(_chemin(row)).unlink(missing_ok=True)
    journaliser(consultation, 'extraction_zip', {'archive': row['relpath'], 'fichiers': bilan['fichiers'], 'erreurs': len(bilan['erreurs'])})
    return bilan


def _chemin_import(chemin: str) -> Path:
    base = IMPORT_SERVEUR.resolve()
    cible = (base / safe_relpath(chemin)).resolve()
    if base not in cible.parents and cible != base:
        raise HTTPException(400, 'Chemin hors du dossier d’import')
    if not cible.exists():
        raise HTTPException(404, 'Élément introuvable dans le dossier d’import')
    return cible


@app.get('/api/import-serveur')
def import_serveur_liste():
    IMPORT_SERVEUR.mkdir(parents=True, exist_ok=True)
    out = []
    for p in sorted(IMPORT_SERVEUR.iterdir(), key=lambda x: x.name.lower()):
        if FICHIERS_IGNORES.search(p.name) or p.name.startswith('.'):
            continue
        if p.is_dir():
            fichiers = [f for f in p.rglob('*') if f.is_file() and not FICHIERS_IGNORES.search(str(f))]
            out.append({'nom': p.name, 'type': 'dossier', 'fichiers': len(fichiers), 'octets': sum(f.stat().st_size for f in fichiers)})
        else:
            out.append({'nom': p.name, 'type': 'fichier', 'fichiers': 1, 'octets': p.stat().st_size})
    return {'dossier': str(IMPORT_SERVEUR), 'elements': out}


@app.post('/api/files/{consultation}/import-serveur')
async def import_serveur(consultation: str, request: Request):
    safe_id(consultation)
    corps = await request.json()
    category = safe_category(corps.get('category', 'dce'))
    cible = _chemin_import(str(corps.get('chemin', '')))

    def travail():
        bilan = {'fichiers': 0, 'octets': 0, 'ignores': 0, 'erreurs': []}
        racine = cible.parent
        if cible.is_file():
            fichiers = [cible]
        else:
            fichiers = []
            for dossier, _, noms in os.walk(cible, onerror=lambda e: bilan['erreurs'].append(f'{e.filename} : {e.strerror}')):
                fichiers += [Path(dossier) / n for n in noms]
            fichiers.sort()
        for f in fichiers:
            rel = f.relative_to(racine).as_posix()
            if FICHIERS_IGNORES.search(rel):
                bilan['ignores'] += 1
                continue
            if rel.lower().endswith('.zip'):
                extraire_zip(consultation, category, f, safe_relpath(rel[:-4]), 0, bilan)
            else:
                record_document(consultation, category, safe_relpath(rel), f)
                bilan['fichiers'] += 1
                bilan['octets'] += f.stat().st_size
        return bilan

    bilan = await asyncio.to_thread(travail)
    journaliser(consultation, 'import_serveur', {'chemin': cible.name, 'categorie': category, 'fichiers': bilan['fichiers']})
    return bilan


@app.post('/api/pdf/info')
async def pdf_info(file: UploadFile=File(...)):
    if not (file.filename or '').lower().endswith('.pdf'):
        raise HTTPException(400,'Sélectionnez un PDF')
    content=await file.read(60*1024*1024+1)
    if len(content)>60*1024*1024:
        raise HTTPException(413,'PDF trop volumineux pour lecture directe (60 Mo)')
    try:
        with fitz.open(stream=content,filetype='pdf') as pdf:
            return {'pages':len(pdf)}
    except Exception:
        raise HTTPException(400,'PDF illisible')


@app.post('/api/pdf/extract')
async def pdf_extract(file:UploadFile=File(...), ranges: str=Form(...)):
    try:
        pages=json.loads(ranges)
        if not isinstance(pages,list) or len(pages)>80:
            raise ValueError()
    except (ValueError, TypeError):
        raise HTTPException(400,'Plages de pages invalides')
    content=await file.read(60*1024*1024+1)
    if len(content)>60*1024*1024:
        raise HTTPException(413,'PDF trop volumineux pour lecture directe (60 Mo)')
    try:
        source=fitz.open(stream=content,filetype='pdf')
        out=fitz.open()
        for item in pages:
            a,b=int(item['start']),int(item['end'])
            if a<1 or b<a or b>len(source):
                raise ValueError('Pages en dehors du document')
            out.insert_pdf(source,from_page=a-1,to_page=b-1)
        result=out.tobytes(garbage=3,deflate=True)
        out.close(); source.close()
    except Exception as exc:
        raise HTTPException(400,f'Extraction PDF impossible : {exc}')
    return Response(result,media_type='application/pdf',headers={'Content-Disposition':'attachment; filename="CCTP_extraits_SIE.pdf"'})


RULES = {
    'Administratif': [r'limite de remise',r'date limite',r'visite obligatoire',r'attestation de visite',r'signature',r'candidature',r'qualification'],
    'Technique': [r'coactivit[eé]',r'interfaces?',r'CFO',r'CFA',r'courants? faibles?',r'courants? forts?',r'SSI',r'd[eé]senfumage',r'phasage'],
    'RSE / environnement': [r'insertion',r'heures? d.insertion',r'd[eé]chets?',r'nuisances?',r'environnement',r'empreinte carbone'],
    'Économique': [r'DPGF',r'prix forfaitaires?',r'r[eé]vision des prix',r'montant total',r'variantes?'],
}


def lines_from_document(filename: str, contents: bytes):
    suffix=Path(filename).suffix.lower()
    if suffix == '.pdf':
        try:
            with fitz.open(stream=contents,filetype='pdf') as pdf:
                for page in range(min(len(pdf),500)):
                    text=pdf[page].get_text('text')
                    for line in text.splitlines():
                        if line.strip(): yield page+1,line.strip()
        except Exception:
            return
    elif suffix == '.docx':
        try:
            d=Document(io.BytesIO(contents))
            for p in d.paragraphs:
                if p.text.strip():yield None,p.text.strip()
            for t in d.tables:
                for row in t.rows:
                    text=' | '.join(c.text.strip() for c in row.cells)
                    if text.strip():yield None,text
        except Exception:
            return
    elif suffix in ('.txt','.md','.csv'):
        for i,line in enumerate(contents.decode('utf-8',errors='replace').splitlines()[:10000],1):
            if line.strip(): yield i,line.strip()


def scan_one(filename: str, contents: bytes, prefix=''):
    if len(contents)>35*1024*1024:
        return []
    out=[]
    if filename.lower().endswith('.zip'):
        try:
            with zipfile.ZipFile(io.BytesIO(contents)) as z:
                files=[x for x in z.infolist() if not x.is_dir() and x.file_size<=18*1024*1024]
                for f in files[:120]:
                    if sum(x.file_size for x in files[:120])>100*1024*1024:break
                    if Path(f.filename).suffix.lower() not in ('.pdf','.docx','.txt','.md','.csv'):continue
                    out.extend(scan_one(f.filename,z.read(f),prefix+filename+' / '))
                    if len(out)>100:break
        except Exception:
            pass
        return out[:100]
    for page,line in lines_from_document(filename,contents):
        if len(line)<12:continue
        for category,patterns in RULES.items():
            if any(re.search(p,line,re.IGNORECASE) for p in patterns):
                out.append({'category':category,'source':prefix+filename,'page':page,'excerpt':line[:360],'status':'À vérifier','validated':False})
                break
        if len(out)>=80:break
    return out


def _cle_alerte(a):
    return hashlib.sha1(((a.get('titre') or '') + '|' + (a.get('source') or '')).encode('utf-8')).hexdigest()


def _alertes(consultation):
    with db() as cx:
        rows = cx.execute("SELECT * FROM alertes WHERE consultation=? ORDER BY CASE priorite WHEN 'haute' THEN 0 "
                          "WHEN 'moyenne' THEN 1 ELSE 2 END, id", (consultation,)).fetchall()
    out = []
    for r in rows:
        d = dict(r)
        d.pop('cle', None)
        d['lots'] = json.loads(d['lots']) if d.get('lots') else []
        out.append(d)
    return out


def _champs(consultation):
    with db() as cx:
        return {r['champ']: {'valeur': r['valeur'], 'verifie': bool(r['verifie']), 'auteur': r['auteur'], 'updated': r['updated'],
                             'source': r['source'] if 'source' in r.keys() else '', 'page': r['page'] if 'page' in r.keys() else None,
                             'origine': r['origine'] if 'origine' in r.keys() else ''}
                for r in cx.execute('SELECT * FROM champs_valides WHERE consultation=?', (consultation,)).fetchall()}


CHAMPS_MODIFIABLES = {'reference', 'objet', 'procedure', 'date_limite', 'date_limite_questions', 'visite', 'validite_offres',
                      'delai_execution', 'forme_prix', 'variantes', 'acheteur', 'contact', 'lieu', 'moa', 'moe', 'architecte',
                      'sps', 'ssi', 'controleur_technique', 'opc', 'trame_memoire', 'memoire_pages'}


@app.post('/api/analyse/{consultation}/champs')
async def analyse_champ(consultation: str, request: Request):
    # Correction (valeur) et/ou validation (verifie) d'une information de l'analyse. valeur null = valeur du DCE.
    safe_id(consultation)
    try:
        body = await request.json()
        champ = str(body['champ'])
        valeur = body.get('valeur')
        valeur = None if valeur is None else str(valeur).strip()[:1000] or None
        verifie = bool(body.get('verifie'))
        auteur = str(body.get('auteur') or '')[:120]
        source = str(body.get('source') or '')[:500]           # valeur proposée par l'IA puis acceptée : pièce et page
        page = int(body['page']) if str(body.get('page') or '').isdigit() else None
        origine = 'ia' if body.get('origine') == 'ia' and source else ''
    except Exception:
        raise HTTPException(400, 'Format attendu : {"champ": "date_limite", "valeur": "..." | null, "verifie": true}')
    if champ not in CHAMPS_MODIFIABLES:
        raise HTTPException(400, 'Information non modifiable')
    if champ in ('date_limite', 'date_limite_questions') and valeur and not analyse_dce.date_iso(valeur):
        raise HTTPException(400, 'Date attendue au format JJ/MM/AAAA à HHhMM')
    with LOCK, db() as cx:
        if valeur is None and not verifie:
            cx.execute('DELETE FROM champs_valides WHERE consultation=? AND champ=?', (consultation, champ))
        else:
            cx.execute('INSERT INTO champs_valides(consultation,champ,valeur,verifie,auteur,updated,source,page,origine) VALUES (?,?,?,?,?,?,?,?,?) '
                       'ON CONFLICT(consultation,champ) DO UPDATE SET valeur=excluded.valeur, verifie=excluded.verifie, '
                       'auteur=excluded.auteur, updated=excluded.updated, source=excluded.source, page=excluded.page, origine=excluded.origine',
                       (consultation, champ, valeur, int(verifie), auteur, timestamp(), source, page, origine))
    journaliser(consultation, 'analyse_champ', {'champ': champ, 'valeur': valeur, 'verifie': verifie, 'auteur': auteur, 'origine': origine})
    return analyse_derniere(consultation)


@app.post('/api/analyse/{consultation}/completer-ia')
async def analyse_completer_ia(consultation: str):
    # Informations restées « À vérifier » après les règles : l'IA les cherche dans les pièces de l'acheteur (RC, CCAP, AE, cadre).
    # Chaque proposition cite son extrait ; rien n'est appliqué sans l'accord de SIE.
    safe_id(consultation)
    fournisseur = _ia()
    if fournisseur is None:
        raise HTTPException(503, "IA non configurée : ajouter OPENAI_API_KEY dans ~/SIE_data/ia.env puis relancer.")
    with db() as cx:
        an = cx.execute('SELECT resultat FROM analyses WHERE consultation=? ORDER BY id DESC LIMIT 1', (consultation,)).fetchone()
        docs = {r['relpath']: dict(r) for r in cx.execute("SELECT * FROM documents WHERE consultation=? AND category='dce'", (consultation,)).fetchall()}
    if not an:
        raise HTTPException(409, "Lancer d'abord l'analyse du DCE.")
    resultat = analyse_dce.appliquer_champs(json.loads(an['resultat']), _champs(consultation))
    manquants = [k for k in analyse_ia.CHAMPS if (resultat['fiche'].get(k) or {}).get('statut') != 'extrait']
    if not manquants:
        return {'propositions': [], 'manquants': [], 'rejetes': 0, 'message': 'Toutes les informations ont été trouvées.'}
    lecteur = analyse_dce.Lecteur(DATA / 'texte')
    extraits = analyse_ia.selectionner_champs(manquants, resultat.get('inventaire') or [], lambda rel: lecteur.pages(docs[rel]) if rel in docs else [])
    if not extraits:
        raise HTTPException(409, 'Aucune pièce lisible (RC, CCAP, AE) dans le DCE.')
    texte = analyse_ia.demande_champs(manquants, extraits)
    try:
        rep = await asyncio.to_thread(fournisseur.generer, analyse_ia.SYSTEME_CHAMPS, texte)
        props, rejetes = analyse_ia.verifier_champs(analyse_ia._json(rep['texte']), manquants, extraits)
    except (ValueError, json.JSONDecodeError):
        raise HTTPException(502, "Réponse de l'IA illisible : relancer.")
    except Exception as exc:
        raise HTTPException(502, f"Appel à l'IA impossible : {exc}")
    sortie = {'propositions': props, 'manquants': manquants, 'rejetes': rejetes, 'modele': rep.get('modele'), 'extraits': len(extraits)}
    ts = timestamp()
    with LOCK, db() as cx:
        cx.execute('INSERT INTO ia_analyses(consultation,tache,lot,empreinte,resultat,created) VALUES (?,?,?,?,?,?)',
                   (consultation, 'champs', '', hashlib.sha256(texte.encode()).hexdigest(),
                    json.dumps({'tache': 'champs', 'lot': None, 'resultat': sortie}, ensure_ascii=False), ts))
    journaliser(consultation, 'ia_champs', {'modele': rep.get('modele'), 'manquants': len(manquants), 'trouves': len(props), 'rejetes': rejetes,
                                            'extraits': len(extraits), 'caracteres_envoyes': len(texte), 'usage': rep.get('usage', {})})
    return {**sortie, 'date': ts}


def _corrections(consultation):
    with db() as cx:
        return {r['relpath']: {'type': r['type'], 'lot': r['lot']}
                for r in cx.execute('SELECT * FROM pieces_corrections WHERE consultation=?', (consultation,)).fetchall()}


@app.post('/api/pieces/{consultation}/corrections')
async def pieces_corriger(consultation: str, request: Request):
    # Correction du type et/ou du lot d'une pièce. type null = classement automatique ; lot null = automatique, '' = aucun lot.
    safe_id(consultation)
    try:
        body = await request.json()
        relpath = str(body['relpath'])[:1000]
        typ = body.get('type')
        lot = body.get('lot')
    except Exception:
        raise HTTPException(400, 'Format attendu : {"relpath": "...", "type": "RC" | null, "lot": "3" | "" | null}')
    if typ is not None and typ not in analyse_dce.TYPES:
        raise HTTPException(400, 'Type de pièce inconnu')
    if lot is not None:
        lot = re.sub(r'[^0-9A-Za-z.]', '', str(lot))[:12]
    with db() as cx:
        if not cx.execute("SELECT 1 FROM documents WHERE consultation=? AND relpath=? AND category='dce'", (consultation, relpath)).fetchone():
            raise HTTPException(404, 'Pièce introuvable dans le DCE de cette consultation')
    with LOCK, db() as cx:
        if typ is None and lot is None:
            cx.execute('DELETE FROM pieces_corrections WHERE consultation=? AND relpath=?', (consultation, relpath))
        else:
            cx.execute('INSERT INTO pieces_corrections(consultation,relpath,type,lot,auteur,created) VALUES (?,?,?,?,?,?) '
                       'ON CONFLICT(consultation,relpath) DO UPDATE SET type=excluded.type, lot=excluded.lot, created=excluded.created',
                       (consultation, relpath, typ, lot, str(body.get('auteur') or '')[:120], timestamp()))
    journaliser(consultation, 'correction_piece', {'relpath': relpath, 'type': typ, 'lot': lot})
    return {'ok': True, 'corrections': len(_corrections(consultation))}


@app.post('/api/analyse/{consultation}')
def analyse_documents(consultation: str):
    # Analyse structurée du DCE : classement des pièces, lecture par priorité (Q/R, RC, CCAP, cadre de réponse...),
    # extraction de la fiche avec sources, alertes et vigilances. Le repérage lexical d'origine est conservé en complément.
    safe_id(consultation)
    with db() as cx:
        rows=cx.execute("SELECT * FROM documents WHERE consultation=? AND category='dce' ORDER BY relpath", (consultation,)).fetchall()
    docs=[dict(r) for r in rows]
    retenus = [re.sub(r'^(?:Lot|Macro-lot)\s*', '', str(l.get('numero', '')), flags=re.I).lstrip('0')
               for l in (_lots_fiche(consultation).get('lots') or []) if l.get('retenu')]
    resultat=analyse_dce.analyser(docs, cache_dir=DATA/'texte', lots_retenus=retenus or None, corrections=_corrections(consultation), consultation=consultation)
    ts=timestamp()
    with LOCK, db() as cx:
        cx.execute('INSERT INTO analyses(consultation,created,resultat) VALUES (?,?,?)',
                   (consultation, ts, json.dumps(resultat, ensure_ascii=False)))
        for a in resultat['alertes']:
            cx.execute('INSERT INTO alertes(consultation,cle,categorie,priorite,titre,detail,source,page,lots,created,updated) '
                       'VALUES (?,?,?,?,?,?,?,?,?,?,?) ON CONFLICT(consultation,cle) DO UPDATE SET detail=excluded.detail, '
                       'priorite=excluded.priorite, page=excluded.page, lots=excluded.lots, updated=excluded.updated',
                       (consultation, _cle_alerte(a), a.get('categorie'), a.get('priorite'), a['titre'], a.get('detail'),
                        a.get('source'), a.get('page'), json.dumps(a.get('lots') or []), ts, ts))
        # Une alerte que la nouvelle analyse ne produit plus (additif, règle corrigée) et que personne n'a traitée disparaît ;
        # celles que SIE a classées (traitée, bloquante, sans objet…) restent pour l'historique.
        cx.execute("DELETE FROM alertes WHERE consultation=? AND updated<? AND origine='analyse' AND (statut IS NULL OR statut='' OR statut='À vérifier')", (consultation, ts))
    # Repérage lexical complémentaire : seulement les pièces écrites lues (jamais les plans), réparti entre elles.
    lus = {e['relpath'] for e in resultat['inventaire'] if e.get('lu')}
    ordre = sorted([d for d in docs if d['relpath'] in lus],
                   key=lambda d: (analyse_dce.TYPES[analyse_dce.classer(d['relpath'])][0], d['relpath']))
    reperage = []
    for d in ordre:
        try:
            with open(_chemin(d),'rb') as f:
                contenu=f.read(35*1024*1024+1)
        except OSError:
            continue
        reperage.extend(scan_one(d['relpath'],contenu)[:15])
        if len(reperage)>=150:
            break
    findings=[{'category':a.get('categorie') or 'Administratif','source':a.get('source') or '','page':a.get('page'),
               'excerpt':(a['titre']+' — '+(a.get('detail') or ''))[:360],'status':'À vérifier','validated':False,
               'priorite':a.get('priorite')} for a in resultat['alertes']]
    findings+=[{'category':'Questions-réponses','source':v['source'],'page':v['page'],
                'excerpt':f"Q/R n°{v['question']} : {v['texte'][:330]}",'status':'À vérifier','validated':False}
               for v in resultat['vigilances_qr'] if v['motifs']]
    findings+=reperage
    syn = resultat['synthese']
    journaliser(consultation, 'analyse_dce', {'documents': syn['documents'], 'lus': syn['documents_lus'],
                                              'champs_extraits': len(syn['champs_extraits']), 'alertes': syn['alertes']})
    return {'consultation':consultation,'documents_scanned':syn['documents_lus'],'findings':findings[:400],
            'date':ts,'dce_apres':[],
            'analyse':(r:=analyse_dce.appliquer_champs(resultat,_champs(consultation))),'fiche_interface':analyse_dce.fiche_pour_interface(r),
            'alertes':_alertes(consultation),'notice':resultat['avertissement']}


def _dce_apres(consultation, depuis):
    # Pièces du DCE arrivées après une date (additif, nouvelle version) : l'analyse correspondante est à actualiser.
    if not depuis:
        return []
    with db() as cx:
        rows = cx.execute("SELECT relpath FROM documents WHERE consultation=? AND category='dce' AND created>? ORDER BY relpath",
                          (consultation, depuis)).fetchall()
    return [r['relpath'] for r in rows if not r['relpath'].lower().endswith('.zip')]


@app.get('/api/analyses/resume')
def analyses_resume():
    # Pour le tableau de bord et la barre de consultation : date limite et acheteur de chaque consultation analysée
    # (valeurs corrigées à la main comprises), sans charger toute l'analyse.
    with db() as cx:
        rows = cx.execute('SELECT consultation, created, resultat FROM analyses WHERE id IN (SELECT MAX(id) FROM analyses GROUP BY consultation)').fetchall()
        qs, eq = {}, {}
        for q in cx.execute('SELECT consultation, COUNT(*) AS n, SUM(confirme) AS c FROM equipe_postes GROUP BY consultation').fetchall():
            eq[q['consultation']] = {'postes': q['n'], 'confirmes': int(q['c'] or 0)}
        for q in cx.execute('SELECT consultation, statut FROM questions_moa').fetchall():
            e = qs.setdefault(q['consultation'], {'total': 0, 'a_traiter': 0, 'a_transmettre': 0})
            if q['statut'] != 'Écartée':
                e['total'] += 1
            e['a_traiter'] += q['statut'] == 'Proposée'
            e['a_transmettre'] += q['statut'] == 'Validée'
    sortie = {}
    for r in rows:
        f = analyse_dce.appliquer_champs(json.loads(r['resultat']), _champs(r['consultation']))['fiche']
        ok = lambda k: (f.get(k) or {}).get('statut') == 'extrait'
        sortie[r['consultation']] = {
            'date_limite': f['date_limite']['valeur'] if ok('date_limite') else None,
            'date_limite_iso': (f.get('date_limite') or {}).get('iso') if ok('date_limite') else None,
            'acheteur': f['acheteur']['valeur'] if ok('acheteur') else None,
            'objet': f['objet']['valeur'] if ok('objet') else None,
            'reference': f['reference']['valeur'] if ok('reference') else None,
            'a_actualiser': len(_dce_apres(r['consultation'], r['created'])),
            'questions': qs.get(r['consultation'], {'total': 0, 'a_traiter': 0, 'a_transmettre': 0}),
            'equipe': eq.get(r['consultation'], {'postes': 0, 'confirmes': 0})}
    return {'consultations': sortie}


@app.get('/api/analyse/{consultation}')
def analyse_derniere(consultation: str):
    safe_id(consultation)
    with db() as cx:
        row=cx.execute('SELECT created,resultat FROM analyses WHERE consultation=? ORDER BY id DESC LIMIT 1',(consultation,)).fetchone()
    if not row:
        return {'consultation':consultation,'analyse':None,'alertes':_alertes(consultation)}
    resultat=analyse_dce.appliquer_champs(json.loads(row['resultat']), _champs(consultation))
    return {'consultation':consultation,'date':row['created'],'analyse':resultat,'dce_apres':_dce_apres(consultation,row['created']),
            'fiche_interface':analyse_dce.fiche_pour_interface(resultat),'alertes':_alertes(consultation)}


@app.get('/api/alertes/{consultation}')
def alertes_liste(consultation: str):
    safe_id(consultation)
    return {'alertes':_alertes(consultation)}


@app.patch('/api/alertes/{consultation}/{alerte_id}')
async def alertes_maj(consultation: str, alerte_id: int, request: Request):
    safe_id(consultation)
    try:
        body=await request.json()
    except ValueError:
        raise HTTPException(400,'JSON invalide')
    champs={k:str(v)[:2000] for k,v in (body or {}).items() if k in ('statut','responsable','note')}
    if not champs:
        raise HTTPException(400,'Rien à modifier')
    if 'statut' in champs and champs['statut'] not in ('À vérifier','En cours','Traité','Bloquant','Sans objet'):
        raise HTTPException(400,'Statut invalide')
    with LOCK, db() as cx:
        n=cx.execute(f"UPDATE alertes SET {', '.join(k+'=?' for k in champs)}, updated=? WHERE consultation=? AND id=?",
                     (*champs.values(), timestamp(), consultation, alerte_id)).rowcount
    if not n:
        raise HTTPException(404,'Alerte introuvable')
    journaliser(consultation, 'alerte_modifiee', {'id': alerte_id, **champs})
    return {'ok':True}


@app.get('/api/journal/{consultation}')
def journal_liste(consultation: str, limit: int = 200):
    safe_id(consultation)
    with db() as cx:
        rows=cx.execute('SELECT ts,action,detail,auteur FROM journal WHERE consultation=? ORDER BY id DESC LIMIT ?',
                        (consultation,max(1,min(limit,2000)))).fetchall()
    return {'journal':[dict(r) for r in rows]}



# ---------------------------------------------------------------------------- DPGF de l'acheteur (sprint S2)
DPGF_EXT = ('.xlsx', '.xlsm')


def _dpgf_doc(consultation, doc_id):
    row = get_doc(consultation, doc_id)
    if not row['filename'].lower().endswith(DPGF_EXT):
        raise HTTPException(400, 'La DPGF doit être un classeur .xlsx ou .xlsm')
    return row


def _dpgf_structure(row):
    try:
        return dpgf_acheteur.lire(_chemin(row))
    except ValueError as exc:
        raise HTTPException(422, str(exc))
    except Exception as exc:
        raise HTTPException(422, f'Classeur illisible : {exc}')


def _dpgf_manuelles(consultation, doc_id):
    # Valeurs saisies à la main dans la DPGF (elles priment sur le chiffrage)
    with db() as cx:
        rows = cx.execute('SELECT * FROM dpgf_saisies WHERE consultation=? AND doc_id=?', (consultation, doc_id)).fetchall()
    return {r['ligne']: {'qte': r['qte'], 'pu': r['pu'], 'origine_qte': r['origine_qte'], 'origine_pu': r['origine_pu'],
                         'updated': r['updated']} for r in rows}


def _dpgf_chiffrage(consultation, doc_id):
    # Valeurs par défaut de chaque poste : quantité (Qté SIE, sinon DCE) et PU de vente calculés au chiffrage
    params = chiffrage.parametres_effectifs(_param_globaux(), _param_dossier(consultation))
    with db() as cx:
        arts = [dict(r) for r in cx.execute('SELECT * FROM articles WHERE consultation=? AND source_doc=?', (consultation, doc_id)).fetchall()]
    sortie = {}
    for a in arts:
        if a['source_row'] is None:
            continue
        c = chiffrage.calculer(a, params)
        sortie[a['source_row']] = {'article_id': a['id'], 'qte': c['quantite'], 'pu': None if c['pu_vente'] is None else round(c['pu_vente'], 2),
                                   'manque': c['manque'], 'fournisseur': a['fournisseur']}
    return sortie


def _dpgf_saisies(consultation, doc_id):
    """Valeurs effectives de la DPGF : le chiffrage par défaut, la saisie manuelle quand il y en a une (champ par champ)."""
    defaut, manuel = _dpgf_chiffrage(consultation, doc_id), _dpgf_manuelles(consultation, doc_id)
    sortie = {}
    for r in set(defaut) | set(manuel):
        d, m = defaut.get(r) or {}, manuel.get(r) or {}
        e = {}
        for k in ('qte', 'pu'):
            if m.get(k) is not None:
                e[k], e['origine_' + k] = m[k], m.get('origine_' + k) or 'Saisie manuelle'
            elif d.get(k) is not None:
                e[k], e['origine_' + k] = d[k], 'chiffrage'
            else:
                e[k], e['origine_' + k] = None, ''
        if e['qte'] is not None or e['pu'] is not None:
            sortie[r] = e
    return sortie


def _dpgf_vue(consultation, row):
    structure = _dpgf_structure(row)
    saisies = _dpgf_saisies(consultation, row['id'])
    controles = dpgf_acheteur.calculer(structure, saisies)
    controles['montants'] = {str(k): v for k, v in controles['montants'].items()}
    controles['totaux'] = {str(k): v for k, v in controles['totaux'].items()}
    return {'document': row_public(row), 'lot': analyse_dce.detecter_lot(row['relpath']), 'structure': structure,
            'saisies': {str(k): v for k, v in saisies.items()},
            'chiffrage': {str(k): v for k, v in _dpgf_chiffrage(consultation, row['id']).items()},
            'manuel': {str(k): v for k, v in _dpgf_manuelles(consultation, row['id']).items()}, 'controles': controles}


# ---------------------------------------------------------------------------------------------- chiffrage
CHAMPS_ARTICLE = {'lot': str, 'section': str, 'numero': str, 'designation': str, 'unite': str, 'qte_dce': float, 'qte_sie': float,
                  'famille': str, 'prix_fournisseur': float, 'fournisseur': str, 'heures': float, 'coef': float, 'commentaire': str,
                  'valide': int, 'ordre': float}


REGLES_DEFAUT = {'planning_preparation': 18, 'planning_reception': 12, 'demandes_objet': '', 'demandes_message': ''}


def _parametre(cle, defaut=None):
    with db() as cx:
        r = cx.execute('SELECT valeur FROM parametres WHERE cle=?', (cle,)).fetchone()
    return r['valeur'] if r and r['valeur'] not in (None, '') else defaut


def _familles():
    try:
        f = json.loads(_parametre('chiffrage.familles', 'null'))
        return [(str(n), str(m)) for n, m in f] if f else list(chiffrage.FAMILLES_DEFAUT)
    except (ValueError, TypeError):
        return list(chiffrage.FAMILLES_DEFAUT)


def _regles_familles():
    return chiffrage.regles_familles(_familles())


def _regles():
    r = dict(REGLES_DEFAUT)
    for k in r:
        v = _parametre('regles.' + k)
        if v is not None:
            r[k] = float(v) if isinstance(REGLES_DEFAUT[k], (int, float)) else v
    return r


@app.get('/api/parametres/regles')
def regles_lire():
    return {**_regles(), 'familles': [{'nom': n, 'mots': m} for n, m in _familles()],
            'familles_defaut': [{'nom': n, 'mots': m} for n, m in chiffrage.FAMILLES_DEFAUT],
            'modele_demande_defaut': demandes_prix.MODELE_DEFAUT}


@app.put('/api/parametres/regles')
async def regles_enregistrer(request: Request):
    # Règles réglables par SIE : planning, modèle du message de demande de prix, familles d'articles
    b = await request.json()
    with LOCK, db() as cx:
        ecrire = lambda k, v: cx.execute('INSERT INTO parametres(cle,valeur) VALUES (?,?) ON CONFLICT(cle) DO UPDATE SET valeur=excluded.valeur', (k, v))
        for k in ('planning_preparation', 'planning_reception'):
            if k in b:
                v = float(str(b[k]).replace(',', '.'))
                if not 0 < v < 60:
                    raise HTTPException(400, 'Pourcentage entre 1 et 59')
                ecrire('regles.' + k, str(v))
        for k in ('demandes_objet', 'demandes_message'):
            if k in b:
                ecrire('regles.' + k, str(b[k] or '')[:5000])
        if 'familles' in b:
            f = b['familles']
            if f is None:
                ecrire('chiffrage.familles', '')
            else:
                propre = [[str(x.get('nom') or '').strip()[:80], str(x.get('mots') or '')[:3000]] for x in f if str(x.get('nom') or '').strip()]
                if not propre:
                    raise HTTPException(400, 'Au moins une famille')
                ecrire('chiffrage.familles', json.dumps(propre, ensure_ascii=False))
    return regles_lire()


@app.post('/api/parametres/familles/reclasser')
def familles_reclasser():
    # Reclasse tous les articles avec les familles en vigueur
    regles = _regles_familles()
    with db() as cx:
        arts = cx.execute('SELECT id, designation, section, famille FROM articles').fetchall()
    maj = [(chiffrage.famille(a['designation'], a['section'] or '', regles), a['id']) for a in arts]
    maj = [(f, i) for (f, i), a in zip(maj, arts) if f != a['famille']]
    with LOCK, db() as cx:
        cx.executemany('UPDATE articles SET famille=? WHERE id=?', maj)
    return {'articles': len(arts), 'reclasses': len(maj)}


@app.get('/api/parametres/export.json')
def parametres_export():
    # Paramètres de SIE (référentiels, règles, contenus du mémoire) pour sauvegarde ou transfert vers un autre poste
    etat = get_state() or {}
    with db() as cx:
        params = {r['cle']: r['valeur'] for r in cx.execute('SELECT * FROM parametres').fetchall()}
        blocs = [dict(r) for r in cx.execute('SELECT cle, titre, contenu FROM memoire_blocs ORDER BY id').fetchall()]
    contenu = json.dumps({'format': 'sie-parametres', 'version': 1, 'date': timestamp(), 'parametres': params, 'memoire_blocs': blocs,
                          'sieSettings': etat.get('sieSettings') or {}}, ensure_ascii=False, indent=2)
    return Response(contenu, media_type='application/json',
                    headers={'Content-Disposition': f"attachment; filename=SIE_parametres_{datetime.now().date().isoformat()}.json"})


@app.post('/api/parametres/import.json')
async def parametres_import(file: UploadFile = File(...)):
    # Restaure les paramètres et les contenus du mémoire ; renvoie les référentiels que l'interface réapplique.
    try:
        d = json.loads((await file.read(5 * 1024 * 1024)).decode('utf-8'))
        assert d.get('format') == 'sie-parametres'
    except Exception:
        raise HTTPException(400, 'Fichier de paramètres SIE invalide')
    with LOCK, db() as cx:
        for k, v in (d.get('parametres') or {}).items():
            cx.execute('INSERT INTO parametres(cle,valeur) VALUES (?,?) ON CONFLICT(cle) DO UPDATE SET valeur=excluded.valeur', (str(k)[:120], v))
        existants = {(r['titre'], r['contenu']) for r in cx.execute('SELECT titre, contenu FROM memoire_blocs').fetchall()}
        n = 0
        for b in d.get('memoire_blocs') or []:
            if (b.get('titre'), b.get('contenu')) not in existants:
                cx.execute('INSERT INTO memoire_blocs(cle,titre,contenu,updated) VALUES (?,?,?,?)', (b.get('cle') or '', b.get('titre') or 'Contenu', b.get('contenu') or '', timestamp()))
                n += 1
    return {'parametres': len(d.get('parametres') or {}), 'blocs_ajoutes': n, 'sieSettings': d.get('sieSettings') or {}}


# --------------------------------------------------------------------------------------------- intégrité
# Tables rattachées à une consultation par leur colonne « consultation » (le journal, trace des actions, n'en fait
# pas partie : il est conservé). Les lignes de demandes et de devis suivent leur demande / leur devis.
TABLES_CONSULTATION = ('documents', 'analyses', 'alertes', 'dpgf_saisies', 'controle_derogations', 'champs_valides',
                       'ia_analyses', 'articles', 'chiffrage_dossiers', 'demandes_prix', 'devis', 'plannings',
                       'planning_taches', 'memoires', 'memoire_sections', 'pieces_corrections', 'ia_redactions', 'questions_moa', 'equipe_postes', 'equipe_analyses')
# Espace réservé de la bibliothèque des mémoires de SIE (fichiers sans consultation propre) : jamais une donnée orpheline
ESPACES_RESERVES = {'ARCHIVES-SIE'}
TABLES_LOT = {'articles': 'articles chiffrés', 'demandes_prix': 'demandes de prix', 'devis': 'devis',
              'plannings': 'planning', 'memoires': 'mémoire technique'}


def _purger_donnees(cx, cid):
    """Efface toutes les données de travail d'une consultation (hors fiche, gérée par l'état). Renvoie {table: n}."""
    n = {}
    n['demandes_lignes'] = cx.execute('DELETE FROM demandes_lignes WHERE demande_id IN (SELECT id FROM demandes_prix WHERE consultation=?) '
                                      'OR article_id IN (SELECT id FROM articles WHERE consultation=?)', (cid, cid)).rowcount
    n['devis_lignes'] = cx.execute('DELETE FROM devis_lignes WHERE devis_id IN (SELECT id FROM devis WHERE consultation=?)', (cid,)).rowcount
    cx.execute('UPDATE devis_lignes SET article_id=NULL WHERE article_id IN (SELECT id FROM articles WHERE consultation=?)', (cid,))
    for t in TABLES_CONSULTATION:
        n[t] = cx.execute(f'DELETE FROM {t} WHERE consultation=?', (cid,)).rowcount
    cx.execute('DELETE FROM parametres WHERE cle LIKE ?', (f'relecture.{cid}.%',))       # relectures IA du mémoire
    return {t: k for t, k in n.items() if k}


def _effacer_dossier_fichiers(cid):
    dossier = FILES / cid
    if dossier.is_dir() and dossier.resolve().parent == FILES.resolve():
        shutil.rmtree(dossier, ignore_errors=True)


@app.delete('/api/consultations/{consultation}')
def consultation_supprimer(consultation: str, confirmation: str = ''):
    """Suppression définitive d'une consultation : sa fiche, toutes ses données de travail et ses fichiers.
    La référence doit être recopiée en confirmation. Le journal garde la trace de la suppression."""
    safe_id(consultation)
    if confirmation != consultation:
        raise HTTPException(400, 'Recopiez la référence de la consultation pour confirmer la suppression')
    with LOCK, db() as cx:
        etat_ = _etat_charger(cx)[0]
        if etat_ is not None:
            st = etat_.get('state') or {}
            st['newCases'] = [c for c in st.get('newCases') or [] if not (isinstance(c, dict) and c.get('id') == consultation)]
            for chemin in etat_app.MAGASINS:
                mag = etat_app._conteneur(etat_, chemin)
                if mag:
                    for k in [k for k in mag if etat_app._appartient(k, consultation)]:
                        del mag[k]
            _etat_enregistrer(cx, etat_, None, confirme=True)
        n = _purger_donnees(cx, consultation)
    _effacer_dossier_fichiers(consultation)
    journaliser(consultation, 'consultation_supprimee', n)
    return {'ok': True, 'supprime': n}


def _integrite(cx):
    ids = {r['id'] for r in cx.execute('SELECT id FROM consultations').fetchall()} | ESPACES_RESERVES
    groupes = []
    # 1. Données de travail d'une consultation qui n'existe plus (ou jamais créée dans la liste)
    absentes = {}
    for t in TABLES_CONSULTATION:
        for r in cx.execute(f'SELECT consultation, COUNT(*) AS n FROM {t} GROUP BY consultation').fetchall():
            if r['consultation'] not in ids:
                absentes.setdefault(r['consultation'], {})[t] = r['n']
    for d in (FILES.iterdir() if FILES.is_dir() else []):
        if d.is_dir() and d.name not in ids and d.name not in absentes and any(d.iterdir()):
            absentes[d.name] = {'fichiers sur le disque': sum(1 for _ in d.iterdir())}
    groupes.append({'code': 'consultation_absente', 'titre': 'Données d’une consultation absente de la liste',
                    'explication': 'Restes d’une consultation supprimée ou jamais enregistrée. « Supprimer » efface ces données et leurs fichiers.',
                    'action': 'Supprimer',
                    'elements': [{'cle': c, 'libelle': c, 'detail': ', '.join(f'{t} : {n}' for t, n in sorted(v.items()))}
                                 for c, v in sorted(absentes.items())]})
    # 2. Données rattachées à un lot qui n'est pas dans la fiche de la consultation
    codes = {(r['consultation'], r['code']) for r in cx.execute('SELECT consultation, code FROM lots WHERE code IS NOT NULL').fetchall()}
    lots_inconnus = []
    for t, libelle in TABLES_LOT.items():
        for r in cx.execute(f"SELECT consultation, lot, COUNT(*) AS n FROM {t} WHERE lot<>'' GROUP BY consultation, lot").fetchall():
            if r['consultation'] in ids and (r['consultation'], r['lot']) not in codes:
                lots_inconnus.append({'cle': f"{r['consultation']}|{t}|{r['lot']}", 'libelle': f"{r['consultation']} — lot {r['lot']}",
                                      'detail': f"{r['n']} {libelle} ; ce lot n’est pas dans la fiche (à vérifier dans Fiche & GO / NO GO)"})
    groupes.append({'code': 'lot_inconnu', 'titre': 'Données rattachées à un lot absent de la fiche', 'action': None,
                    'explication': 'Rien n’est perdu : les données restent visibles pour ce numéro de lot. Ajoutez ou corrigez le lot dans la fiche.',
                    'elements': lots_inconnus})
    # 3. Demandes de prix et devis dont la fiche fournisseur n'existe plus
    fours = {r['id'] for r in cx.execute('SELECT id FROM fournisseurs').fetchall()}
    sans_fiche = [{'cle': f"demande|{r['id']}", 'libelle': f"{r['consultation']} — demande n° {r['id']} à {r['fournisseur']}",
                   'detail': 'fiche fournisseur supprimée ; « Détacher » garde le nom du fournisseur sur la demande'}
                  for r in cx.execute("SELECT id, consultation, fournisseur, fournisseur_id FROM demandes_prix WHERE fournisseur_id<>''").fetchall()
                  if r['fournisseur_id'] not in fours]
    sans_fiche += [{'cle': f"devis|{r['id']}", 'libelle': f"{r['consultation']} — devis n° {r['id']} de {r['fournisseur']}",
                    'detail': 'aucune fiche fournisseur à ce nom ; créez-la dans Paramètres › Fournisseurs pour relier le devis'}
                   for r in cx.execute('SELECT id, consultation, fournisseur FROM devis WHERE fournisseur_id IS NULL').fetchall()]
    sans_fiche += [{'cle': f"devis|{r['id']}", 'libelle': f"{r['consultation']} — devis n° {r['id']} de {r['fournisseur']}",
                    'detail': 'fiche fournisseur supprimée ; « Détacher » garde le nom du fournisseur sur le devis'}
                   for r in cx.execute('SELECT id, consultation, fournisseur, fournisseur_id FROM devis WHERE fournisseur_id IS NOT NULL').fetchall()
                   if r['fournisseur_id'] not in fours]
    groupes.append({'code': 'fournisseur_introuvable', 'titre': 'Demandes de prix et devis sans fiche fournisseur', 'action': 'Détacher',
                    'explication': 'Le nom du fournisseur reste sur la demande ou le devis ; seul le lien vers la fiche est retiré.',
                    'elements': sans_fiche})
    # 4. Fichiers : référencés mais absents du disque, ou présents sur le disque sans référence
    manquants, connus = [], set()
    for r in cx.execute('SELECT id, consultation, relpath, storepath FROM documents').fetchall():
        connus.add(r['id'])
        if r['consultation'] in ids and not _chemin(r).exists():
            manquants.append({'cle': r['id'], 'libelle': f"{r['consultation']} — {r['relpath']}", 'detail': 'fichier introuvable sur le disque'})
    groupes.append({'code': 'fichier_manquant', 'titre': 'Fichiers introuvables sur le disque', 'action': 'Retirer de la liste',
                    'explication': 'Le document est listé mais son fichier n’est plus dans le dossier de données (déplacé, sauvegarde incomplète…). '
                                   'Si possible, restaurez le fichier plutôt que de le retirer.', 'elements': manquants})
    egares = []
    for c in ids:
        d = FILES / c
        if d.is_dir():
            egares += [{'cle': f'{c}/{f.name}', 'libelle': f'{c} — {f.name}', 'detail': f'{f.stat().st_size} octets, sans document correspondant'}
                       for f in d.iterdir() if f.is_file() and f.name not in connus]
    groupes.append({'code': 'fichier_egare', 'titre': 'Fichiers sur le disque sans document correspondant', 'action': None,
                    'explication': 'Ils occupent de la place sans être utilisés. À examiner avant tout effacement.', 'elements': egares})
    # 5. Lignes qui pointent vers un article ou une demande disparus
    lignes = cx.execute('SELECT COUNT(*) AS n FROM demandes_lignes WHERE demande_id NOT IN (SELECT id FROM demandes_prix) '
                        'OR article_id NOT IN (SELECT id FROM articles)').fetchone()['n']
    lignes += cx.execute('SELECT COUNT(*) AS n FROM devis_lignes WHERE devis_id NOT IN (SELECT id FROM devis) '
                         'OR (article_id IS NOT NULL AND article_id NOT IN (SELECT id FROM articles))').fetchone()['n']
    groupes.append({'code': 'lignes_orphelines', 'titre': 'Lignes de demande ou de devis vers un article disparu', 'action': 'Corriger',
                    'explication': 'Les lignes de devis gardent leur prix mais perdent le lien vers l’article ; les lignes de demande sont retirées.',
                    'elements': [{'cle': 'toutes', 'libelle': f'{lignes} ligne(s)', 'detail': ''}] if lignes else []})
    return {'groupes': groupes, 'problemes': sum(len(g['elements']) for g in groupes)}


@app.get('/api/integrite')
def integrite():
    with db() as cx:
        return _integrite(cx)


@app.post('/api/integrite/corriger')
async def integrite_corriger(request: Request):
    """Corrige un point du contrôle d'intégrité, à la demande de l'utilisateur (rien n'est corrigé d'office)."""
    b = await request.json()
    code, cle = str(b.get('code') or ''), str(b.get('cle') or '')
    with LOCK, db() as cx:
        elements = {e['cle'] for g in _integrite(cx)['groupes'] if g['code'] == code and g['action'] for e in g['elements']}
        if cle not in elements:
            raise HTTPException(404, 'Point déjà corrigé ou introuvable : actualisez le contrôle')
        if code == 'consultation_absente':
            n = _purger_donnees(cx, cle)
        elif code == 'fournisseur_introuvable':
            genre, i = cle.split('|', 1)
            if genre == 'demande':
                cx.execute("UPDATE demandes_prix SET fournisseur_id='' WHERE id=?", (int(i),))
            else:
                cx.execute('UPDATE devis SET fournisseur_id=NULL WHERE id=?', (int(i),))
            n = {genre: 1}
        elif code == 'fichier_manquant':
            n = {'documents': cx.execute('DELETE FROM documents WHERE id=?', (cle,)).rowcount}
        elif code == 'lignes_orphelines':
            n = {'demandes_lignes': cx.execute('DELETE FROM demandes_lignes WHERE demande_id NOT IN (SELECT id FROM demandes_prix) '
                                               'OR article_id NOT IN (SELECT id FROM articles)').rowcount,
                 'devis_lignes': cx.execute('DELETE FROM devis_lignes WHERE devis_id NOT IN (SELECT id FROM devis)').rowcount
                 + cx.execute('UPDATE devis_lignes SET article_id=NULL WHERE article_id IS NOT NULL AND article_id NOT IN (SELECT id FROM articles)').rowcount}
        else:
            raise HTTPException(400, 'Correction inconnue')
    if code == 'consultation_absente' and re.fullmatch(r'[a-zA-Z0-9][a-zA-Z0-9_.-]{0,95}', cle):
        _effacer_dossier_fichiers(cle)
    journaliser(cle if code == 'consultation_absente' else None, 'integrite_' + code, {'cle': cle, **n})
    return {'ok': True, 'corrige': n}


@app.get('/api/sauvegarde.zip')
def sauvegarde():
    # Copie cohérente de la base (sqlite backup) ; les fichiers importés (DCE, devis…) restent dans le dossier de données.
    if bdd.POSTGRES:
        # PostgreSQL : export au format pg_dump (restauration : pg_restore --clean -d <base> sie.dump)
        tmp, nom, aide = TEMP / (uuid.uuid4().hex + '.dump'), 'sie.dump', 'pg_restore --clean --if-exists -d <base> sie.dump'
        r = subprocess.run(['pg_dump', '-Fc', '-f', str(tmp), bdd.URL], capture_output=True, text=True, timeout=600)
        if r.returncode:
            raise HTTPException(500, 'pg_dump a échoué : ' + r.stderr[-300:])
    else:
        tmp, nom, aide = TEMP / (uuid.uuid4().hex + '.db'), 'sie.db', 'remplacer sie.db dans le dossier de données'
        with db() as cx:
            dest = sqlite3.connect(tmp)
            cx.backup(dest)
            dest.close()
    archive = TEMP / (uuid.uuid4().hex + '.zip')
    with zipfile.ZipFile(archive, 'w', compression=zipfile.ZIP_DEFLATED) as z:
        z.write(tmp, nom)
        z.writestr('LISEZ-MOI.txt', 'Sauvegarde de la base SIE Tender Intelligence (' + timestamp() + ' UTC, ' + bdd.MOTEUR + ').\n'
                   'Pour restaurer : arrêter l\'application, ' + aide + ', relancer.\n'
                   'Les fichiers importés (DCE, devis, pièces) sont dans le dossier files/ du dossier de données : à sauvegarder aussi.')
    tmp.unlink(missing_ok=True)
    return FileResponse(archive, filename=f'SIE_sauvegarde_{datetime.now().date().isoformat()}.zip', media_type='application/zip',
                        background=BackgroundTask(lambda: archive.unlink(missing_ok=True)))


@app.get('/api/fournisseurs/export.xlsx')
def fournisseurs_export():
    from openpyxl import Workbook
    with db() as cx:
        contacts = {}
        for c in cx.execute('SELECT * FROM fournisseur_contacts ORDER BY fournisseur_id, ordre').fetchall():
            contacts.setdefault(c['fournisseur_id'], []).append(c)
        sup = [{'name': f['nom'] or '', 'specialties': f['specialites'] or '', 'status': f['statut'] or '',
                'contacts': [{'name': c['nom'] or '', 'role': c['fonction'] or '', 'email': c['email'] or '', 'phone': c['telephone'] or ''}
                             for c in contacts.get(f['id'], [])]}
               for f in cx.execute('SELECT * FROM fournisseurs ORDER BY ordre, id').fetchall()]
    wb = Workbook()
    ws = wb.active
    ws.title = 'Fournisseurs'
    ws.append(['Raison sociale', 'Spécialités', 'Statut', 'Contact', 'Fonction', 'E-mail', 'Téléphone'])
    for f in sup:
        for c in (f.get('contacts') or [{}]):
            ws.append([f.get('name', ''), f.get('specialties', ''), f.get('status', ''), c.get('name', ''), c.get('role', ''), c.get('email', ''), c.get('phone', '')])
    for col, w in zip('ABCDEFG', (34, 40, 10, 24, 18, 32, 16)):
        ws.column_dimensions[col].width = w
    mem = io.BytesIO()
    wb.save(mem)
    return Response(mem.getvalue(), media_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
                    headers={'Content-Disposition': 'attachment; filename=SIE_fournisseurs.xlsx'})


@app.post('/api/fournisseurs/lire')
async def fournisseurs_lire(file: UploadFile = File(...)):
    # Lit une liste de fournisseurs (Excel) : une ligne par contact ; l'interface fusionne avec le référentiel.
    from openpyxl import load_workbook
    try:
        ws = load_workbook(io.BytesIO(await file.read(10 * 1024 * 1024)), read_only=True, data_only=True).active
        rows = [[str(v).strip() if v is not None else '' for v in r] for r in ws.iter_rows(values_only=True)]
    except Exception:
        raise HTTPException(400, 'Fichier Excel illisible')
    if not rows:
        raise HTTPException(400, 'Fichier vide')
    t = [chiffrage._norm(x) for x in rows[0]]
    col = lambda *mots: next((i for i, x in enumerate(t) if any(m in x for m in mots)), None)
    c = {'name': col('raison', 'societe', 'fournisseur', 'nom'), 'specialties': col('special', 'famille', 'metier'), 'contact': col('contact', 'interlocuteur'),
         'role': col('fonction', 'poste'), 'email': col('mail', 'courriel'), 'phone': col('tel', 'phone', 'portable')}
    if c['name'] is None:
        raise HTTPException(400, 'Colonne « Raison sociale » introuvable en première ligne')
    if c['contact'] == c['name']:
        c['contact'] = None
    four = {}
    for r in rows[1:]:
        g = lambda k: r[c[k]] if c[k] is not None and c[k] < len(r) else ''
        nom = g('name')
        if not nom:
            continue
        f = four.setdefault(nom.lower(), {'name': nom, 'specialties': g('specialties'), 'contacts': []})
        if any((g('contact'), g('email'), g('phone'))):
            f['contacts'].append({'name': g('contact'), 'role': g('role'), 'email': g('email'), 'phone': g('phone')})
    return {'fournisseurs': list(four.values())}


def _param_globaux():
    with db() as cx:
        rows = {r['cle']: r['valeur'] for r in cx.execute("SELECT * FROM parametres WHERE cle LIKE 'chiffrage.%'").fetchall()}
    f = lambda k: float(rows[k]) if rows.get(k) not in (None, '') else None
    return {'coef': f('chiffrage.coef'), 'taux_horaire': f('chiffrage.taux_horaire')}


def _param_dossier(consultation):
    with db() as cx:
        r = cx.execute('SELECT coef, taux_horaire FROM chiffrage_dossiers WHERE consultation=?', (consultation,)).fetchone()
    return dict(r) if r else None


def _valeur_article(k, v):
    if v is None or v == '':
        return None if k not in ('lot', 'section', 'numero', 'unite', 'commentaire', 'fournisseur') else ''
    t = CHAMPS_ARTICLE[k]
    if t is float:
        v = float(str(v).replace(',', '.').replace(' ', '').replace('\u202f', ''))
        if k in ('qte_dce', 'qte_sie', 'prix_fournisseur', 'heures') and v < 0:
            raise ValueError(k)
        if k == 'coef' and not (-0.5 <= v <= 5):
            raise ValueError(k)
        return v
    if t is int:
        return 1 if v in (True, 1, '1', 'true') else 0
    return str(v).strip()[:600 if k == 'designation' else 200]


@app.get('/api/chiffrage/{consultation}')
def chiffrage_liste(consultation: str):
    # Articles du dossier avec le prix de vente calculé, paramètres effectifs et totaux par lot.
    safe_id(consultation)
    params = chiffrage.parametres_effectifs(_param_globaux(), _param_dossier(consultation))
    with db() as cx:
        rows = [dict(r) for r in cx.execute('SELECT * FROM articles WHERE consultation=? ORDER BY lot, ordre, id', (consultation,)).fetchall()]
    for a in rows:
        a['calcul'] = chiffrage.calculer(a, params)
    return {'articles': rows, 'parametres': params, 'dossier': _param_dossier(consultation) or {}, 'totaux': chiffrage.totaux(rows),
            'familles': chiffrage.NOMS_FAMILLES}


@app.post('/api/chiffrage/{consultation}/depuis-dpgf')
async def chiffrage_depuis_dpgf(consultation: str, request: Request):
    # Crée (ou met à jour) les articles d'un lot à partir de la ou des DPGF de l'acheteur pour ce lot.
    # Les saisies de SIE (métrés, heures, prix, coefficient, commentaires) sont conservées pour les lignes déjà connues.
    safe_id(consultation)
    body = await request.json()
    lot = re.sub(r'[^0-9A-Za-z.]', '', str(body.get('lot') or ''))[:12]
    with db() as cx:
        an = cx.execute('SELECT resultat FROM analyses WHERE consultation=? ORDER BY id DESC LIMIT 1', (consultation,)).fetchone()
        docs = {r['relpath']: dict(r) for r in cx.execute("SELECT * FROM documents WHERE consultation=? AND category='dce'", (consultation,)).fetchall()}
    if not an:
        raise HTTPException(409, "Lancer d'abord l'analyse du DCE.")
    inv = [e for e in json.loads(an['resultat']).get('inventaire') or [] if e['type'] == 'DPGF' and not e.get('doublon_de')
           and not e.get('ancienne_version') and e['relpath'] in docs and docs[e['relpath']]['filename'].lower().endswith(DPGF_EXT + ('.xls',))]
    choix = [e for e in inv if str(e.get('lot') or '') == lot] or [e for e in inv if not e.get('lot')]
    if not choix:
        raise HTTPException(404, f"Aucune DPGF lisible (.xlsx) pour le lot {lot or '—'} dans le DCE.")
    nouveaux, erreurs = [], []
    for e in choix:
        row = docs[e['relpath']]
        try:
            structure = dpgf_acheteur.lire(_chemin(row))
        except Exception as exc:
            erreurs.append({'fichier': e['relpath'].rsplit('/', 1)[-1], 'erreur': str(exc)})
            continue
        arts = chiffrage.articles_depuis_dpgf(structure, lot, row['id'], e['relpath'], _regles_familles())
        if len(choix) > 1:
            court = re.sub(r'\.(xlsx|xlsm)$', '', e['relpath'].rsplit('/', 1)[-1], flags=re.I)[:60]
            for a in arts:
                a['section'] = (court + ' › ' + a['section']).strip(' ›')
        nouveaux += arts
    if not nouveaux:
        raise HTTPException(422, 'Aucun article lisible dans la DPGF : ' + '; '.join(x['erreur'] for x in erreurs))
    ts = timestamp()
    with LOCK, db() as cx:
        anciens = {(r['source_doc'], r['source_row']): dict(r) for r in cx.execute(
            "SELECT * FROM articles WHERE consultation=? AND lot=? AND origine='dpgf'", (consultation, lot)).fetchall()}
        gardes = set()
        for i, a in enumerate(nouveaux, 1):
            v = anciens.get((a['source_doc'], a['source_row']))
            if v:
                gardes.add(v['id'])
                cx.execute('UPDATE articles SET ordre=?, section=?, numero=?, designation=?, unite=?, qte_dce=?, source_relpath=?, updated=? WHERE id=?',
                           (i, a['section'], a['numero'], a['designation'], a['unite'], a['qte_dce'], a['source_relpath'], ts, v['id']))
            else:
                cx.execute('INSERT INTO articles(consultation,lot,ordre,section,numero,designation,unite,qte_dce,famille,origine,source_doc,source_row,source_relpath,updated) '
                           'VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)', (consultation, lot, i, a['section'], a['numero'], a['designation'], a['unite'],
                                                                    a['qte_dce'], a['famille'], 'dpgf', a['source_doc'], a['source_row'], a['source_relpath'], ts))
        retires = [k for k, v in anciens.items() if v['id'] not in gardes]
        for k in retires:
            cx.execute('DELETE FROM articles WHERE id=?', (anciens[k]['id'],))
    journaliser(consultation, 'chiffrage_depuis_dpgf', {'lot': lot, 'articles': len(nouveaux), 'fichiers': [e['relpath'].rsplit('/', 1)[-1] for e in choix],
                                                         'retires': len(retires), 'erreurs': erreurs})
    return {**chiffrage_liste(consultation), 'import': {'articles': len(nouveaux), 'fichiers': len(choix), 'retires': len(retires), 'erreurs': erreurs}}


@app.post('/api/chiffrage/{consultation}/articles')
async def chiffrage_ajouter(consultation: str, request: Request):
    safe_id(consultation)
    body = await request.json()
    try:
        a = {k: _valeur_article(k, body.get(k)) for k in CHAMPS_ARTICLE if k in body}
    except (ValueError, TypeError) as exc:
        raise HTTPException(400, f'Valeur invalide : {exc}')
    if not a.get('designation'):
        raise HTTPException(400, 'Désignation obligatoire')
    a.setdefault('famille', chiffrage.famille(a['designation'], a.get('section', ''), _regles_familles()))
    with LOCK, db() as cx:
        if 'ordre' not in a:
            a['ordre'] = (cx.execute('SELECT MAX(ordre) FROM articles WHERE consultation=? AND lot=?', (consultation, a.get('lot', ''))).fetchone()[0] or 0) + 1
        cols = list(a) + ['consultation', 'origine', 'updated']
        cx.execute(f"INSERT INTO articles({','.join(cols)}) VALUES ({','.join('?' * len(cols))})",
                   [*a.values(), consultation, str(body.get('origine') or 'saisie')[:20], timestamp()])
    return chiffrage_liste(consultation)


@app.patch('/api/chiffrage/{consultation}/articles/{article_id}')
async def chiffrage_modifier(consultation: str, article_id: int, request: Request):
    safe_id(consultation)
    body = await request.json()
    try:
        a = {k: _valeur_article(k, v) for k, v in body.items() if k in CHAMPS_ARTICLE}
    except (ValueError, TypeError) as exc:
        raise HTTPException(400, f'Valeur invalide : {exc}')
    if not a:
        raise HTTPException(400, 'Rien à modifier')
    if 'designation' in a and not a['designation']:
        raise HTTPException(400, 'Désignation obligatoire')
    if 'prix_fournisseur' in a and 'prix_ligne' not in body:
        a['prix_ligne'] = None
    with LOCK, db() as cx:
        n = cx.execute(f"UPDATE articles SET {', '.join(k + '=?' for k in a)}, updated=? WHERE consultation=? AND id=?",
                       [*a.values(), timestamp(), consultation, article_id]).rowcount
    if not n:
        raise HTTPException(404, 'Article introuvable')
    params = chiffrage.parametres_effectifs(_param_globaux(), _param_dossier(consultation))
    with db() as cx:
        r = dict(cx.execute('SELECT * FROM articles WHERE id=?', (article_id,)).fetchone())
    r['calcul'] = chiffrage.calculer(r, params)
    return {'article': r}


@app.delete('/api/chiffrage/{consultation}/articles/{article_id}')
def chiffrage_supprimer(consultation: str, article_id: int):
    safe_id(consultation)
    with LOCK, db() as cx:
        n = cx.execute('DELETE FROM articles WHERE consultation=? AND id=?', (consultation, article_id)).rowcount
        cx.execute('DELETE FROM demandes_lignes WHERE article_id=?', (article_id,))
    if not n:
        raise HTTPException(404, 'Article introuvable')
    return {'ok': True}


@app.post('/api/chiffrage/{consultation}/metre')
async def chiffrage_metre(consultation: str, request: Request):
    # Applique un métré SIE (lignes lues dans son fichier Excel) : rapprochement avec les articles du lot, Qté SIE remplie.
    # « appliquer: false » renvoie seulement le rapprochement pour vérification ; les lignes sans article peuvent être ajoutées.
    safe_id(consultation)
    body = await request.json()
    lot = re.sub(r'[^0-9A-Za-z.]', '', str(body.get('lot') or ''))[:12]
    lignes = []
    for l in (body.get('lignes') or [])[:5000]:
        q = l.get('quantite')
        try:
            q = None if q in (None, '') else float(str(q).replace(',', '.').replace(' ', '').replace('\u202f', ''))
        except ValueError:
            q = None
        d = str(l.get('designation') or '').strip()
        extra = {}
        for k in ('heures', 'prix_fournisseur', 'coef'):
            if l.get(k) not in (None, ''):
                try:
                    extra[k] = _valeur_article(k, l[k])
                except (ValueError, TypeError):
                    pass
        ident = int(l['id']) if str(l.get('id') or '').strip().isdigit() else None
        if d and (q is not None and q >= 0 or extra or ident):
            lignes.append({'designation': d[:600], 'unite': str(l.get('unite') or '').strip()[:20], 'quantite': q,
                           'reference': str(l.get('reference') or '').strip()[:40], 'id': ident, **extra})
    if not lignes:
        raise HTTPException(400, 'Aucune ligne avec désignation et quantité.')
    with db() as cx:
        arts = [dict(r) for r in cx.execute('SELECT id, numero, designation FROM articles WHERE consultation=? AND lot=?', (consultation, lot)).fetchall()]
    ids = {a['id'] for a in arts}
    directs = [l for l in lignes if l.get('id') in ids]          # réimport du classeur exporté : ID connu
    res = [{'ligne': l, 'article_id': l['id'], 'score': 1.0, 'designation_article': l['designation']} for l in directs]
    res += chiffrage.rapprocher_metre([a for a in arts if a['id'] not in {l['id'] for l in directs}], [l for l in lignes if l not in directs])
    if body.get('appliquer'):
        ajouter = bool(body.get('ajouter_manquants'))
        ts = timestamp()
        with LOCK, db() as cx:
            ordre = cx.execute('SELECT MAX(ordre) FROM articles WHERE consultation=? AND lot=?', (consultation, lot)).fetchone()[0] or 0
            for x in res:
                l = x['ligne']
                if x['article_id']:
                    champs = {k: l[k] for k in ('heures', 'prix_fournisseur', 'coef') if k in l}
                    if 'prix_fournisseur' in champs:
                        champs['prix_ligne'] = None
                    if l['quantite'] is not None:
                        champs['qte_sie'] = l['quantite']
                    if champs:
                        cx.execute(f"UPDATE articles SET {', '.join(k + '=?' for k in champs)}, updated=? WHERE id=?", [*champs.values(), ts, x['article_id']])
                elif ajouter:
                    ordre += 1
                    cx.execute('INSERT INTO articles(consultation,lot,ordre,section,numero,designation,unite,qte_sie,famille,origine,updated) '
                               'VALUES (?,?,?,?,?,?,?,?,?,?,?)', (consultation, lot, ordre, 'Ajouts du métré SIE', l['reference'], l['designation'],
                                                                  l['unite'], l['quantite'], chiffrage.famille(l['designation'], '', _regles_familles()), 'métré', ts))
        journaliser(consultation, 'chiffrage_metre', {'lot': lot, 'lignes': len(lignes), 'rapprochees': sum(1 for x in res if x['article_id']),
                                                      'ajoutees': sum(1 for x in res if not x['article_id']) if ajouter else 0,
                                                      'fichier': str(body.get('fichier') or '')[:200]})
    return {'rapprochement': res, 'rapprochees': sum(1 for x in res if x['article_id']), 'lignes': len(lignes),
            **(chiffrage_liste(consultation) if body.get('appliquer') else {})}


@app.get('/api/chiffrage/{consultation}/export.xlsx')
def chiffrage_export(consultation: str, lot: str = ''):
    # Classeur de travail SIE : une ligne par article, formules de prix, colonne ID pour réimporter les modifications.
    from openpyxl import Workbook
    from openpyxl.styles import Font, PatternFill, Alignment
    from openpyxl.utils import get_column_letter
    d = chiffrage_liste(consultation)
    p = d['parametres']
    arts = [a for a in d['articles'] if not lot or (a['lot'] or '') == lot]
    wb = Workbook()
    ws = wb.active
    ws.title = ('Lot ' + lot if lot else 'Chiffrage')[:30]
    ws['A1'] = f'Chiffrage SIE — {consultation}' + (f' — lot {lot}' if lot else '')
    ws['A1'].font = Font(bold=True, size=13)
    ws['A2'], ws['B2'] = 'Coefficient', p['coef']
    ws['A3'], ws['B3'] = 'Taux horaire (€/h)', p['taux_horaire']
    ws['B2'].number_format = '0%'
    entetes = ['ID', 'Lot', 'Section', 'N°', 'Désignation', 'Famille', 'U', 'Qté DCE', 'Qté SIE', 'Heures / u', 'Prix fournisseur HT',
               'Coef (vide = dossier)', 'PU vente HT', 'Total HT', 'Commentaire']
    ws.append([])
    ws.append(entetes)
    h = ws.max_row
    for c in ws[h]:
        c.font = Font(bold=True, color='FFFFFF')
        c.fill = PatternFill('solid', fgColor='1F4E8C')
        c.alignment = Alignment(wrap_text=True, vertical='center')
    for a in arts:
        ws.append([a['id'], a['lot'], a['section'], a['numero'], a['designation'], a['famille'], a['unite'], a['qte_dce'], a['qte_sie'],
                   a['heures'], a['prix_fournisseur'], a['coef'], None, None, a['commentaire']])
        r = ws.max_row
        coef = f'IF(L{r}="",$B$2,L{r})'
        ws[f'M{r}'] = f'=IF(AND(K{r}="",J{r}=""),"",IF(K{r}="",0,K{r})*(1+{coef})+IF(J{r}="",0,J{r})*$B$3)'
        ws[f'N{r}'] = f'=IF(OR(M{r}="",AND(I{r}="",H{r}="")),"",M{r}*IF(I{r}="",H{r},I{r}))'
        for col in 'KMN':
            ws[f'{col}{r}'].number_format = '#,##0.00 €'
        ws[f'L{r}'].number_format = '0%'
    fin = ws.max_row
    ws.append([None] * 12 + ['Total HT', f'=SUM(N{h + 1}:N{fin})'])
    ws[f'N{ws.max_row}'].number_format = '#,##0.00 €'
    ws[f'M{ws.max_row}'].font = ws[f'N{ws.max_row}'].font = Font(bold=True)
    for i, w in enumerate([7, 6, 26, 8, 60, 22, 7, 10, 10, 10, 14, 12, 14, 14, 30], 1):
        ws.column_dimensions[get_column_letter(i)].width = w
    ws.column_dimensions['A'].hidden = True
    ws.freeze_panes = ws[f'E{h + 1}']
    mem = io.BytesIO()
    wb.save(mem)
    nom = f'Chiffrage_SIE_{consultation}' + (f'_lot{lot}' if lot else '') + '.xlsx'
    journaliser(consultation, 'chiffrage_export', {'lot': lot, 'articles': len(arts)})
    return Response(mem.getvalue(), media_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
                    headers={'Content-Disposition': "attachment; filename*=utf-8''" + quote(nom)})


@app.get('/api/parametres/chiffrage')
def parametres_chiffrage():
    return chiffrage.parametres_effectifs(_param_globaux(), None)


@app.put('/api/parametres/chiffrage')
async def parametres_chiffrage_maj(request: Request):
    # Valeurs par défaut de SIE : coefficient (0,30 = 30 %) et taux horaire de main-d'œuvre (€/h)
    body = await request.json()
    try:
        vals = {k: (None if body.get(k) in (None, '') else float(str(body[k]).replace(',', '.'))) for k in ('coef', 'taux_horaire') if k in body}
    except ValueError:
        raise HTTPException(400, 'Nombre attendu')
    if vals.get('coef') is not None and not (0 <= vals['coef'] <= 5) or vals.get('taux_horaire') is not None and not (0 <= vals['taux_horaire'] <= 1000):
        raise HTTPException(400, 'Valeur hors limites')
    with LOCK, db() as cx:
        for k, v in vals.items():
            cx.execute('INSERT INTO parametres(cle,valeur) VALUES (?,?) ON CONFLICT(cle) DO UPDATE SET valeur=excluded.valeur', ('chiffrage.' + k, None if v is None else str(v)))
    return parametres_chiffrage()


@app.put('/api/chiffrage/{consultation}/parametres')
async def chiffrage_parametres_dossier(consultation: str, request: Request):
    # Réglages propres au dossier (vide = valeur de Paramètres)
    safe_id(consultation)
    body = await request.json()
    try:
        coef = None if body.get('coef') in (None, '') else float(str(body['coef']).replace(',', '.'))
        taux = None if body.get('taux_horaire') in (None, '') else float(str(body['taux_horaire']).replace(',', '.'))
    except ValueError:
        raise HTTPException(400, 'Nombre attendu')
    with LOCK, db() as cx:
        cx.execute('INSERT INTO chiffrage_dossiers(consultation,coef,taux_horaire,updated) VALUES (?,?,?,?) ON CONFLICT(consultation) '
                   'DO UPDATE SET coef=excluded.coef, taux_horaire=excluded.taux_horaire, updated=excluded.updated', (consultation, coef, taux, timestamp()))
    journaliser(consultation, 'chiffrage_parametres', {'coef': coef, 'taux_horaire': taux})
    return chiffrage_liste(consultation)


# ---------------------------------------------------------------------------- Consultation des fournisseurs (demandes de prix)
def _demandes(consultation):
    with db() as cx:
        dem = [dict(r) for r in cx.execute('SELECT * FROM demandes_prix WHERE consultation=? ORDER BY id DESC', (consultation,)).fetchall()]
        lignes = cx.execute('SELECT l.demande_id, l.article_id FROM demandes_lignes l JOIN demandes_prix d ON d.id=l.demande_id '
                            'JOIN articles a ON a.id=l.article_id WHERE d.consultation=?', (consultation,)).fetchall()
    par = {}
    for r in lignes:
        par.setdefault(r['demande_id'], []).append(r['article_id'])
    for d in dem:
        d['articles'] = par.get(d['id'], [])
        d['libelle_statut'] = demandes_prix.LIBELLES_STATUT.get(d['statut'], d['statut'])
    return dem


def _demande(consultation, demande_id):
    d = next((x for x in _demandes(consultation) if x['id'] == demande_id), None)
    if not d:
        raise HTTPException(404, 'Demande introuvable')
    return d


def _articles_demande(consultation, d):
    with db() as cx:
        q = ','.join('?' * len(d['articles'])) or 'NULL'
        return [dict(r) for r in cx.execute(f'SELECT id, section, numero, designation, unite, qte_dce, qte_sie FROM articles '
                                            f'WHERE consultation=? AND id IN ({q}) ORDER BY lot, ordre, id', (consultation, *d['articles'])).fetchall()]


def _mail_valide(v, obligatoire=False):
    v = str(v or '').strip()
    adresses = [a for a in re.split(r'[,;]\s*', v) if a]
    if (obligatoire and not adresses) or any(not demandes_prix.MAIL_RE.match(a) for a in adresses):
        raise HTTPException(400, 'Adresse e-mail invalide : ' + (v or 'vide'))
    return ', '.join(adresses)


@app.get('/api/demandes/{consultation}')
def demandes_liste(consultation: str):
    safe_id(consultation)
    return {'demandes': _demandes(consultation), 'smtp': demandes_prix.statut_smtp(DATA)}


@app.post('/api/demandes/{consultation}')
async def demandes_creer(consultation: str, request: Request):
    # Prépare une demande (brouillon) : fournisseur, articles cochés, message proposé et modifiable.
    safe_id(consultation)
    b = await request.json()
    nom = str(b.get('fournisseur') or '').strip()[:200]
    if not nom:
        raise HTTPException(400, 'Fournisseur manquant')
    ids = sorted({int(x) for x in (b.get('articles') or []) if str(x).isdigit()})
    lot = re.sub(r'[^0-9A-Za-z.]', '', str(b.get('lot') or ''))[:12]
    with db() as cx:
        q = ','.join('?' * len(ids)) or 'NULL'
        ok = [r[0] for r in cx.execute(f'SELECT id FROM articles WHERE consultation=? AND id IN ({q})', (consultation, *ids)).fetchall()]
    if not ok:
        raise HTTPException(400, 'Cochez au moins un article')
    email = _mail_valide(b.get('email'))
    echeance = str(b.get('echeance') or '')[:10]
    if echeance and not demandes_prix.date_fr(echeance):
        raise HTTPException(400, 'Date de retour invalide')
    contact = str(b.get('contact') or '').strip()[:120]
    objet, message = demandes_prix.message_defaut(consultation, str(b.get('objet_marche') or '').strip()[:300], lot,
                                                  str(b.get('intitule_lot') or '').strip()[:200], len(ok), echeance,
                                                  str(b.get('consignes') or '')[:2000], contact,
                                                  str(b.get('signature') or '').strip()[:400], _regles()['demandes_objet'], _regles()['demandes_message'])
    t = timestamp()
    with LOCK, db() as cx:
        did = cx.execute('INSERT INTO demandes_prix(consultation,lot,fournisseur_id,fournisseur,contact,email,objet,message,echeance,created,updated) '
                         'VALUES (?,?,?,?,?,?,?,?,?,?,?)', (consultation, lot, str(b.get('fournisseur_id') or '')[:60], nom, contact, email,
                                                            objet, message, echeance, t, t)).lastrowid
        cx.executemany('INSERT OR IGNORE INTO demandes_lignes(demande_id,article_id) VALUES (?,?)', [(did, a) for a in ok])
    journaliser(consultation, 'demande_prix_creee', {'id': did, 'fournisseur': nom, 'lot': lot, 'articles': len(ok)})
    return {**demandes_liste(consultation), 'demande': did}


@app.patch('/api/demandes/{consultation}/{demande_id}')
async def demandes_modifier(consultation: str, demande_id: int, request: Request):
    safe_id(consultation)
    d = _demande(consultation, demande_id)
    b = await request.json()
    maj = {}
    for k, n in (('objet', 300), ('message', 20000), ('contact', 120)):
        if k in b:
            maj[k] = str(b[k] or '')[:n]
    for k in ('email', 'copie'):
        if k in b:
            maj[k] = _mail_valide(b[k])
    if 'echeance' in b:
        e = str(b['echeance'] or '')[:10]
        if e and not demandes_prix.date_fr(e):
            raise HTTPException(400, 'Date de retour invalide')
        maj['echeance'] = e
    if 'statut' in b:
        if b['statut'] not in demandes_prix.STATUTS:
            raise HTTPException(400, 'Statut inconnu')
        maj['statut'] = b['statut']
        if b['statut'] == 'envoyee' and not d['envoyee']:
            maj['envoyee'], maj['mode_envoi'] = timestamp(), str(b.get('mode_envoi') or 'manuel')[:20]
    with LOCK, db() as cx:
        if maj:
            cx.execute(f'UPDATE demandes_prix SET {", ".join(k + "=?" for k in maj)}, updated=? WHERE id=?', (*maj.values(), timestamp(), demande_id))
        if 'articles' in b:
            ids = {int(x) for x in b['articles'] if str(x).isdigit()}
            q = ','.join('?' * len(ids)) or 'NULL'
            ok = [r[0] for r in cx.execute(f'SELECT id FROM articles WHERE consultation=? AND id IN ({q})', (consultation, *ids)).fetchall()]
            if not ok:
                raise HTTPException(400, 'La demande doit garder au moins un article')
            cx.execute('DELETE FROM demandes_lignes WHERE demande_id=?', (demande_id,))
            cx.executemany('INSERT INTO demandes_lignes(demande_id,article_id) VALUES (?,?)', [(demande_id, a) for a in ok])
    if 'statut' in maj:
        journaliser(consultation, 'demande_prix_statut', {'id': demande_id, 'statut': maj['statut']})
    return demandes_liste(consultation)


@app.delete('/api/demandes/{consultation}/{demande_id}')
def demandes_supprimer(consultation: str, demande_id: int):
    safe_id(consultation)
    _demande(consultation, demande_id)
    with LOCK, db() as cx:
        cx.execute('DELETE FROM demandes_lignes WHERE demande_id=?', (demande_id,))
        cx.execute('DELETE FROM demandes_prix WHERE id=?', (demande_id,))
    journaliser(consultation, 'demande_prix_supprimee', {'id': demande_id})
    return demandes_liste(consultation)


def _piece_demande(consultation, d):
    arts = _articles_demande(consultation, d)
    objet_marche = analyses_resume()['consultations'].get(consultation, {}).get('objet') or consultation
    return (demandes_prix.tableau_xlsx(consultation, objet_marche, d['lot'], d['fournisseur'], d['echeance'], arts),
            demandes_prix.nom_tableau(consultation, d['lot'], d['fournisseur']))


@app.get('/api/demandes/{consultation}/{demande_id}/tableau.xlsx')
def demandes_tableau(consultation: str, demande_id: int):
    # Tableau à compléter par le fournisseur : désignations et quantités seulement (aucun prix SIE).
    safe_id(consultation)
    contenu, nom = _piece_demande(consultation, _demande(consultation, demande_id))
    return Response(contenu, media_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
                    headers={'Content-Disposition': "attachment; filename*=utf-8''" + quote(nom)})


@app.get('/api/demandes/{consultation}/{demande_id}/brouillon.eml')
def demandes_brouillon(consultation: str, demande_id: int):
    # E-mail complet (destinataire, objet, texte, tableau joint) qui s'ouvre comme brouillon dans Outlook ou Mail.
    safe_id(consultation)
    d = _demande(consultation, demande_id)
    contenu, nom = _piece_demande(consultation, d)
    cfg = demandes_prix.config_smtp(DATA)
    m = demandes_prix.construire_mail(demandes_prix.expediteur(cfg) if cfg else '', d['email'], d['copie'], d['objet'], d['message'],
                                      contenu, nom, brouillon=True)
    return Response(m.as_bytes(), media_type='message/rfc822',
                    headers={'Content-Disposition': "attachment; filename*=utf-8''" + quote(nom.replace('.xlsx', '.eml'))})


@app.post('/api/demandes/{consultation}/{demande_id}/envoyer')
async def demandes_envoyer(consultation: str, demande_id: int):
    # Envoi direct par le serveur mail de SIE (mail.env). Déclenché uniquement par le bouton « Envoyer » de l'utilisateur.
    safe_id(consultation)
    d = _demande(consultation, demande_id)
    cfg = demandes_prix.config_smtp(DATA)
    if not cfg:
        raise HTTPException(503, "Envoi direct non configuré : créer ~/SIE_data/mail.env (voir Paramètres › Système).")
    _mail_valide(d['email'], obligatoire=True)
    contenu, nom = _piece_demande(consultation, d)
    m = demandes_prix.construire_mail(demandes_prix.expediteur(cfg), d['email'], d['copie'], d['objet'], d['message'], contenu, nom, brouillon=False)
    try:
        await asyncio.to_thread(demandes_prix.envoyer, cfg, m)
    except Exception as exc:
        raise HTTPException(502, f'Envoi refusé par le serveur mail : {type(exc).__name__} — {str(exc)[:200]}')
    with LOCK, db() as cx:
        cx.execute("UPDATE demandes_prix SET statut='envoyee', mode_envoi='smtp', envoyee=?, updated=? WHERE id=?", (timestamp(), timestamp(), demande_id))
    journaliser(consultation, 'demande_prix_envoyee', {'id': demande_id, 'fournisseur': d['fournisseur'], 'a': d['email'], 'articles': len(d['articles'])})
    return demandes_liste(consultation)


# ---------------------------------------------------------------------------- Planning prévisionnel
def _lot_propre(lot):
    return re.sub(r'[^0-9A-Za-z.]', '', str(lot or ''))[:12]


def _delai_dce(consultation):
    with db() as cx:
        an = cx.execute('SELECT resultat FROM analyses WHERE consultation=? ORDER BY id DESC LIMIT 1', (consultation,)).fetchone()
    if not an:
        return None
    f = analyse_dce.appliquer_champs(json.loads(an['resultat']), _champs(consultation))['fiche']
    d = f.get('delai_execution') or {}
    return d.get('valeur') if d.get('statut') == 'extrait' else None


def _planning(consultation, lot):
    with db() as cx:
        p = cx.execute('SELECT * FROM plannings WHERE consultation=? AND lot=?', (consultation, lot)).fetchone()
        t = [dict(r) for r in cx.execute('SELECT * FROM planning_taches WHERE consultation=? AND lot=? ORDER BY ordre, id', (consultation, lot)).fetchall()]
    for x in t:
        x['jalon'] = bool(x['jalon'])
        x['sources'] = json.loads(x.get('sources') or '[]')
    delai = _delai_dce(consultation)
    pl = dict(p) if p else None
    if pl:
        pl['ia'] = json.loads(pl['ia']) if pl.get('ia') else None
    eq = _equipe_lot(consultation, lot)
    return {'planning': pl, 'taches': t, 'delai_dce': delai, 'semaines_dce': planning.semaines(delai),
            'equipe': eq, 'effectifs_equipe': equipe.effectifs(eq) if eq else None}


def _equipe_lot(consultation, lot):
    # Membres de l'équipe projet du lot (postes pourvus), pour les responsables de tâches et l'effectif
    with db() as cx:
        rows = cx.execute('SELECT p.id, p.fonction, p.phases, p.confirme, p.collaborateur_id, c.nom, c.prenom FROM equipe_postes p '
                          'LEFT JOIN collaborateurs c ON c.id=p.collaborateur_id WHERE p.consultation=? AND p.lot=? ORDER BY p.ordre, p.id',
                          (consultation, lot)).fetchall()
    return [{'poste': r['id'], 'fonction': r['fonction'], 'phases': json.loads(r['phases'] or '[]'), 'confirme': bool(r['confirme']),
             'collaborateur_id': r['collaborateur_id'], 'nom': f"{r['prenom'] or ''} {r['nom'] or ''}".strip()} for r in rows]


def _ecrire_taches(cx, consultation, lot, taches):
    cx.execute('DELETE FROM planning_taches WHERE consultation=? AND lot=?', (consultation, lot))
    for i, t in enumerate(taches):
        bloc = t.get('bloc') if t.get('bloc') in dict(planning.BLOCS) else 'travaux'
        nom = str(t.get('nom') or '').strip()[:200] or 'Tâche'
        debut, duree = int(t.get('debut') or 0), int(t.get('duree') or 1)
        if not (0 <= debut <= 520 and 1 <= duree <= 520):
            raise HTTPException(400, f'Semaines invalides pour « {nom} »')
        try:
            resp = int(t['responsable']) if t.get('responsable') not in (None, '') else None
        except (TypeError, ValueError):
            resp = None
        cx.execute('INSERT INTO planning_taches(consultation,lot,ordre,bloc,nom,debut,duree,jalon,responsable,sources) VALUES (?,?,?,?,?,?,?,?,?,?)',
                   (consultation, lot, i, bloc, nom, debut, duree, 1 if t.get('jalon') else 0, resp,
                    json.dumps(t.get('sources') or [], ensure_ascii=False)[:4000]))


@app.get('/api/planning/{consultation}')
def planning_lire(consultation: str, lot: str = ''):
    safe_id(consultation)
    return _planning(consultation, _lot_propre(lot))


@app.post('/api/planning/{consultation}/proposer')
async def planning_proposer(consultation: str, request: Request):
    # Proposition par algorithme (délai du DCE, poids des familles du chiffrage). Remplace les tâches du lot.
    safe_id(consultation)
    b = await request.json()
    lot = _lot_propre(b.get('lot'))
    duree = int(b.get('duree') or 0) or planning.semaines(_delai_dce(consultation)) or 26
    if not 4 <= duree <= 520:
        raise HTTPException(400, 'Durée en semaines invalide')
    d = chiffrage_liste(consultation)
    r = _regles()
    with db() as cx:
        an = cx.execute('SELECT resultat FROM analyses WHERE consultation=? ORDER BY id DESC LIMIT 1', (consultation,)).fetchone()
        docs = {x['relpath']: dict(x) for x in cx.execute("SELECT * FROM documents WHERE consultation=? AND category='dce'", (consultation,)).fetchall()}
    resultat = analyse_dce.appliquer_champs(json.loads(an['resultat']), _champs(consultation)) if an else {'fiche': {}}
    lot_info = next((l for l in ((resultat['fiche'].get('lots') or {}).get('valeur') or []) if re.sub(r'^\D+', '', str(l.get('code') or l.get('numero'))).lstrip('0') == lot.lstrip('0')), None)
    intitule = lot_info['intitule'] if lot_info else ''
    prop = planning.proposer(duree, [a for a in d['articles'] if (a['lot'] or '') == lot], r['planning_preparation'] / 100, r['planning_reception'] / 100, intitule)
    eq = _equipe_lot(consultation, lot)
    fonctions = list(dict.fromkeys(e['fonction'] for e in eq))
    ia_info = None
    fournisseur = _ia() if b.get('ia') and an else None
    if fournisseur is not None:
        # Réflexion de l'IA : extraits du DCE sur les délais, le phasage, les contraintes et les jalons ; équipe en FONCTIONS seulement
        lecteur = analyse_dce.Lecteur(DATA / 'texte')
        extraits = analyse_ia.selectionner('planning', resultat.get('inventaire') or [], lot or None,
                                           lambda rel: lecteur.pages(docs[rel]) if rel in docs else [], resultat.get('questions_reponses') or [],
                                           {str(v['question']): [str(x) for x in v.get('lots') or []] for v in resultat.get('vigilances_qr') or []}, plafond=18000)
        contraintes = [f"{c['theme']} : {c['texte'][:200]}" for c in resultat.get('contraintes') or [] if not c.get('lot') or str(c['lot']) == lot]
        libelle = f"{lot_info['numero']} — {intitule}" if lot_info else (f'Lot {lot}' if lot else '')
        texte = planning.demande_ia(libelle, duree, _delai_dce(consultation), fonctions, contraintes, extraits)
        try:
            rep = await asyncio.to_thread(fournisseur.generer, planning.SYSTEME_IA, texte)
            taches, hyp, ctrl = planning.verifier_ia(equipe.parse_json(rep['texte']), duree, fonctions, extraits)
            if len(taches) >= 3:
                prop = {**prop, 'taches': taches, 'base': 'ia'}
                ia_info = {'modele': rep.get('modele'), 'hypotheses': hyp, 'controle': ctrl, 'extraits': len(extraits)}
            journaliser(consultation, 'ia_planning', {'lot': lot, 'modele': rep.get('modele'), 'extraits': len(extraits),
                                                      'caracteres_envoyes': len(texte), 'usage': rep.get('usage', {}), **ctrl})
        except Exception as exc:
            ia_info = {'erreur': f"Proposition de l'IA indisponible ({str(exc)[:160]}) : planning calculé par l'algorithme."}
    # Responsables : fonction proposée par l'IA, sinon fonction habituelle du bloc ; affectés au collaborateur de l'équipe
    for t in prop['taches']:
        f = t.get('responsable_fonction') or planning.responsable_defaut(t['bloc'], t['nom'], fonctions)
        t['responsable'] = next((e['collaborateur_id'] for e in eq if e['fonction'] == f and e['collaborateur_id']), None)
    if eq:
        prop['effectif'] = equipe.effectifs(eq)['travaux'] or prop['effectif']
    date_debut = str(b.get('date_debut') or '')[:10]
    with LOCK, db() as cx:
        cx.execute('INSERT INTO plannings(consultation,lot,date_debut,duree,effectif,base,valide,updated,ia) VALUES (?,?,?,?,?,?,0,?,?) '
                   'ON CONFLICT(consultation,lot) DO UPDATE SET date_debut=excluded.date_debut, duree=excluded.duree, effectif=excluded.effectif, '
                   'base=excluded.base, valide=0, updated=excluded.updated, ia=excluded.ia',
                   (consultation, lot, date_debut, prop['duree'], prop['effectif'], prop['base'], timestamp(), json.dumps(ia_info, ensure_ascii=False) if ia_info else ''))
        _ecrire_taches(cx, consultation, lot, prop['taches'])
    journaliser(consultation, 'planning_propose', {'lot': lot, 'duree': prop['duree'], 'taches': len(prop['taches']), 'base': prop['base']})
    return _planning(consultation, lot)


@app.put('/api/planning/{consultation}')
async def planning_enregistrer(consultation: str, request: Request):
    # Planning corrigé par SIE : paramètres et liste complète des tâches
    safe_id(consultation)
    b = await request.json()
    lot = _lot_propre(b.get('lot'))
    date_debut = str(b.get('date_debut') or '')[:10]
    if date_debut and not demandes_prix.date_fr(date_debut):
        raise HTTPException(400, 'Date de démarrage invalide')
    try:
        effectif = None if b.get('effectif') in (None, '') else float(str(b['effectif']).replace(',', '.'))
        duree = int(b.get('duree') or 0) or None
    except ValueError:
        raise HTTPException(400, 'Nombre attendu')
    taches = b.get('taches')
    if not isinstance(taches, list) or len(taches) > 300:
        raise HTTPException(400, 'Liste de tâches attendue')
    with LOCK, db() as cx:
        cx.execute('INSERT INTO plannings(consultation,lot,date_debut,duree,effectif,valide,updated) VALUES (?,?,?,?,?,?,?) '
                   'ON CONFLICT(consultation,lot) DO UPDATE SET date_debut=excluded.date_debut, duree=excluded.duree, effectif=excluded.effectif, '
                   'valide=excluded.valide, updated=excluded.updated', (consultation, lot, date_debut, duree, effectif, 1 if b.get('valide') else 0, timestamp()))
        _ecrire_taches(cx, consultation, lot, taches)
    if b.get('valide'):
        journaliser(consultation, 'planning_valide', {'lot': lot, 'taches': len(taches)})
    return _planning(consultation, lot)


@app.get('/api/planning/{consultation}/export.xlsx')
def planning_export(consultation: str, lot: str = ''):
    safe_id(consultation)
    lot = _lot_propre(lot)
    p = _planning(consultation, lot)
    if not p['taches']:
        raise HTTPException(404, 'Aucun planning pour ce lot')
    objet = analyses_resume()['consultations'].get(consultation, {}).get('objet') or consultation
    pl = p['planning'] or {}
    titre = f'Planning prévisionnel SIE — {objet}' + (f' — Lot {lot}' if lot else '')
    noms = {e['collaborateur_id']: e['nom'] for e in p['equipe'] if e['collaborateur_id']}
    for t in p['taches']:
        t['responsable_nom'] = noms.get(t.get('responsable'), '')
    e = p['effectifs_equipe']
    equipe_txt = f"Équipe projet : {e['preparation']} personne(s) en préparation, {e['travaux']} en travaux, {e['reception']} en réception." if e else ''
    contenu = planning.export_xlsx(titre, pl.get('date_debut') or '', pl.get('duree') or 0, p['taches'], pl.get('effectif'), equipe_txt)
    nom = f'Planning_SIE_{consultation}' + (f'_lot{lot}' if lot else '') + '.xlsx'
    return Response(contenu, media_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
                    headers={'Content-Disposition': "attachment; filename*=utf-8''" + quote(nom)})


# ---------------------------------------------------------------------------- Mémoire technique
STATUTS_SECTION = ('a_rediger', 'redige', 'valide')


def _ia_resultat(consultation, tache, lot=''):
    with db() as cx:
        r = cx.execute('SELECT resultat FROM ia_analyses WHERE consultation=? AND tache=? AND lot=? ORDER BY id DESC LIMIT 1',
                       (consultation, tache, lot or '')).fetchone()
    return (json.loads(r['resultat']).get('resultat') or {}) if r else {}


def _memoire(consultation, lot):
    with db() as cx:
        m = cx.execute('SELECT * FROM memoires WHERE consultation=? AND lot=?', (consultation, lot)).fetchone()
        sec = [dict(r) for r in cx.execute('SELECT * FROM memoire_sections WHERE consultation=? AND lot=? ORDER BY ordre, id', (consultation, lot)).fetchall()]
    with db() as cx:
        an = cx.execute('SELECT resultat FROM analyses WHERE consultation=? ORDER BY id DESC LIMIT 1', (consultation,)).fetchone()
    criteres = (json.loads(an['resultat'])['fiche'].get('criteres') or {}).get('valeur') or [] if an else []
    regles = _ia_resultat(consultation, 'regles_memoire')
    for x in sec:
        x['mots'] = memoire.mots(x['contenu'])
    m = dict(m) if m else None
    pmax = (m or {}).get('pages_max') or memoire.pages_max(regles.get('forme'))
    return {'memoire': m, 'sections': sec, 'pages_estimees': memoire.pages_estimees(sec), 'pages_max': pmax,
            'plans': {'criteres': memoire.plan_criteres(criteres), 'impose': memoire.plan_impose(regles.get('plan_impose')),
                      'trame': memoire.plan_trame()}}


@app.get('/api/memoire/{consultation}')
def memoire_lire(consultation: str, lot: str = ''):
    safe_id(consultation)
    return _memoire(consultation, _lot_propre(lot))


@app.post('/api/memoire/{consultation}/plan')
async def memoire_plan(consultation: str, request: Request):
    # Construit le plan (critères, plan imposé ou trame SIE). Le texte déjà rédigé d'une section de même titre est conservé.
    safe_id(consultation)
    b = await request.json()
    lot, source = _lot_propre(b.get('lot')), str(b.get('source') or 'criteres')
    d = _memoire(consultation, lot)
    if source not in d['plans']:
        raise HTTPException(400, 'Plan inconnu')
    plan = d['plans'][source]
    if not plan:
        raise HTTPException(409, 'Ce plan est vide pour cette consultation')
    anciens = {x['titre'].strip().lower(): x for x in d['sections']}
    t = timestamp()
    with LOCK, db() as cx:
        cx.execute('DELETE FROM memoire_sections WHERE consultation=? AND lot=?', (consultation, lot))
        for i, s in enumerate(plan):
            old = anciens.pop(s['titre'].strip().lower(), None)
            cx.execute('INSERT INTO memoire_sections(consultation,lot,ordre,titre,cle,critere,poids,aide,contenu,statut,updated) VALUES (?,?,?,?,?,?,?,?,?,?,?)',
                       (consultation, lot, i, s['titre'], s['cle'], s.get('critere') or '', s.get('poids'), s.get('aide') or '',
                        old['contenu'] if old else '', old['statut'] if old else 'a_rediger', t))
        for j, old in enumerate(x for x in anciens.values() if x['contenu'].strip()):     # rien de rédigé n'est perdu
            cx.execute('INSERT INTO memoire_sections(consultation,lot,ordre,titre,cle,critere,poids,aide,contenu,statut,updated) VALUES (?,?,?,?,?,?,?,?,?,?,?)',
                       (consultation, lot, len(plan) + j, old['titre'], old['cle'], old['critere'], old['poids'], old['aide'], old['contenu'], old['statut'], t))
        cx.execute('INSERT INTO memoires(consultation,lot,source_plan,updated) VALUES (?,?,?,?) ON CONFLICT(consultation,lot) DO UPDATE SET '
                   'source_plan=excluded.source_plan, updated=excluded.updated', (consultation, lot, source, t))
    journaliser(consultation, 'memoire_plan', {'lot': lot, 'source': source, 'sections': len(plan)})
    return _memoire(consultation, lot)


@app.put('/api/memoire/{consultation}')
async def memoire_entete(consultation: str, request: Request):
    safe_id(consultation)
    b = await request.json()
    lot = _lot_propre(b.get('lot'))
    statut = str(b.get('statut') or 'Brouillon')
    if statut not in ('Brouillon', 'En relecture', 'Validé par SIE'):
        raise HTTPException(400, 'Statut inconnu')
    pm = b.get('pages_max')
    pm = int(pm) if str(pm or '').isdigit() else None
    with LOCK, db() as cx:
        cx.execute('INSERT INTO memoires(consultation,lot,statut,responsable,pages_max,updated) VALUES (?,?,?,?,?,?) ON CONFLICT(consultation,lot) DO UPDATE SET '
                   'statut=excluded.statut, responsable=excluded.responsable, pages_max=excluded.pages_max, updated=excluded.updated',
                   (consultation, lot, statut, str(b.get('responsable') or '')[:120], pm, timestamp()))
    if statut == 'Validé par SIE':
        journaliser(consultation, 'memoire_valide', {'lot': lot})
    return _memoire(consultation, lot)


@app.post('/api/memoire/{consultation}/sections')
async def memoire_section_ajouter(consultation: str, request: Request):
    safe_id(consultation)
    b = await request.json()
    lot = _lot_propre(b.get('lot'))
    titre = str(b.get('titre') or 'Nouvelle section').strip()[:200]
    with LOCK, db() as cx:
        n = cx.execute('SELECT COALESCE(MAX(ordre),-1)+1 FROM memoire_sections WHERE consultation=? AND lot=?', (consultation, lot)).fetchone()[0]
        cx.execute('INSERT INTO memoire_sections(consultation,lot,ordre,titre,cle,updated) VALUES (?,?,?,?,?,?)',
                   (consultation, lot, n, titre, memoire.cle_trame(titre), timestamp()))
    return _memoire(consultation, lot)


def _section(consultation, sid):
    with db() as cx:
        r = cx.execute('SELECT * FROM memoire_sections WHERE consultation=? AND id=?', (consultation, sid)).fetchone()
    if not r:
        raise HTTPException(404, 'Section introuvable')
    return dict(r)


@app.patch('/api/memoire/{consultation}/sections/{sid}')
async def memoire_section_modifier(consultation: str, sid: int, request: Request):
    safe_id(consultation)
    s = _section(consultation, sid)
    b = await request.json()
    maj = {}
    if 'titre' in b:
        maj['titre'] = str(b['titre'] or '').strip()[:200] or s['titre']
    if 'contenu' in b:
        maj['contenu'] = str(b['contenu'] or '')[:60000]
        if 'statut' not in b and s['statut'] == 'a_rediger' and maj['contenu'].strip():
            maj['statut'] = 'redige'
    if 'statut' in b:
        if b['statut'] not in STATUTS_SECTION:
            raise HTTPException(400, 'Statut inconnu')
        maj['statut'] = b['statut']
    if 'sens' in b:          # déplacer d'un cran vers le haut (-1) ou le bas (+1)
        with db() as cx:
            ids = [r[0] for r in cx.execute('SELECT id FROM memoire_sections WHERE consultation=? AND lot=? ORDER BY ordre, id', (consultation, s['lot']))]
        i = ids.index(sid)
        j = i + (1 if int(b['sens']) > 0 else -1)
        if 0 <= j < len(ids):
            ids[i], ids[j] = ids[j], ids[i]
            with LOCK, db() as cx:
                cx.executemany('UPDATE memoire_sections SET ordre=? WHERE id=?', [(k, x) for k, x in enumerate(ids)])
    if maj:
        with LOCK, db() as cx:
            cx.execute(f'UPDATE memoire_sections SET {", ".join(k + "=?" for k in maj)}, updated=? WHERE id=?', (*maj.values(), timestamp(), sid))
    return _memoire(consultation, s['lot'])


@app.delete('/api/memoire/{consultation}/sections/{sid}')
def memoire_section_supprimer(consultation: str, sid: int):
    safe_id(consultation)
    s = _section(consultation, sid)
    with LOCK, db() as cx:
        cx.execute('DELETE FROM memoire_sections WHERE id=?', (sid,))
    return _memoire(consultation, s['lot'])


IDENTITE_CLES = [k for k, _ in memoire.IDENTITE]


def _identite():
    with db() as cx:
        rows = {r['cle'][11:]: r['valeur'] for r in cx.execute("SELECT * FROM parametres WHERE cle LIKE 'entreprise.%'").fetchall()}
    return {k: rows.get(k) or '' for k in IDENTITE_CLES}


@app.get('/api/parametres/identite')
def identite_lire():
    return _identite()


@app.put('/api/parametres/identite')
async def identite_enregistrer(request: Request):
    # Identité de SIE reportée dans les cadres de réponse (raison sociale, adresse, SIRET…)
    b = await request.json()
    with LOCK, db() as cx:
        for k in IDENTITE_CLES:
            if k in b:
                cx.execute('INSERT INTO parametres(cle,valeur) VALUES (?,?) ON CONFLICT(cle) DO UPDATE SET valeur=excluded.valeur',
                           ('entreprise.' + k, str(b[k] or '').strip()[:400]))
    return _identite()


def _cadre_doc(consultation, lot):
    """Cadre de réponse technique de l'acheteur (.docx) : celui du lot, sinon le commun."""
    with db() as cx:
        an = cx.execute('SELECT resultat FROM analyses WHERE consultation=? ORDER BY id DESC LIMIT 1', (consultation,)).fetchone()
        docs = {r['relpath']: dict(r) for r in cx.execute("SELECT * FROM documents WHERE consultation=? AND category='dce'", (consultation,)).fetchall()}
    if not an:
        return None
    cand = [e for e in json.loads(an['resultat']).get('inventaire') or [] if e['type'] == 'CRT' and not e.get('doublon_de')
            and not e.get('ancienne_version') and e['relpath'].lower().endswith('.docx') and e['relpath'] in docs]
    cand.sort(key=lambda e: 0 if str(e.get('lot') or '') == lot else 1 if not e.get('lot') else 2)
    return docs[cand[0]['relpath']] if cand and (not cand[0].get('lot') or str(cand[0]['lot']) == lot) else None


@app.get('/api/memoire/{consultation}/cadre')
def memoire_cadre(consultation: str, lot: str = ''):
    safe_id(consultation)
    lot = _lot_propre(lot)
    doc = _cadre_doc(consultation, lot)
    if not doc:
        return {'document': None, 'rubriques': []}
    rub = memoire.rubriques_cadre(Path(_chemin(doc)).read_bytes())
    with db() as cx:
        sec = {r['critere']: dict(r) for r in cx.execute("SELECT id, titre, critere, statut, contenu FROM memoire_sections WHERE consultation=? AND lot=? AND critere<>''",
                                                        (consultation, lot)).fetchall()}
    for r in rub:
        s = sec.get(r['code'])
        r['section'] = {'id': s['id'], 'titre': s['titre'], 'statut': s['statut'], 'mots': memoire.mots(s['contenu'])} if s else None
        r['prix'] = bool(re.search(r'\bprix\b', r['libelle'], re.I))
    ident = _identite()
    return {'document': row_public(doc), 'rubriques': rub, 'identite_vide': [k for k, v in ident.items() if not v]}


@app.get('/api/memoire/{consultation}/cadre.docx')
def memoire_cadre_rempli(consultation: str, lot: str = ''):
    # Copie remplie du cadre de l'acheteur : réponses des sections rattachées aux points notés + identité SIE
    safe_id(consultation)
    lot = _lot_propre(lot)
    doc = _cadre_doc(consultation, lot)
    if not doc:
        raise HTTPException(404, 'Pas de cadre de réponse Word dans ce DCE')
    with db() as cx:
        reponses = {r['critere']: r['contenu'] for r in cx.execute("SELECT critere, contenu FROM memoire_sections WHERE consultation=? AND lot=? AND critere<>'' AND contenu<>''",
                                                                  (consultation, lot)).fetchall()}
    contenu, rapport = memoire.remplir_cadre(Path(_chemin(doc)).read_bytes(), reponses, _identite())
    journaliser(consultation, 'cadre_reponse_rempli', {'lot': lot, **rapport})
    nom = Path(doc['filename']).stem + ' - SIE.docx'
    return Response(contenu, media_type='application/vnd.openxmlformats-officedocument.wordprocessingml.document',
                    headers={'Content-Disposition': "attachment; filename*=utf-8''" + quote(nom)})


@app.get('/api/memoire/{consultation}/export.docx')
def memoire_export(consultation: str, lot: str = ''):
    safe_id(consultation)
    lot = _lot_propre(lot)
    d = _memoire(consultation, lot)
    if not d['sections']:
        raise HTTPException(404, 'Aucun mémoire pour ce lot')
    resume = analyses_resume()['consultations'].get(consultation, {})
    with db() as cx:
        pied = cx.execute("SELECT valeur FROM parametres WHERE cle='memoire.pied'").fetchone()
        intitule = ''
        an = cx.execute('SELECT resultat FROM analyses WHERE consultation=? ORDER BY id DESC LIMIT 1', (consultation,)).fetchone()
    if an and lot:
        intitule = next((l.get('intitule') or '' for l in (json.loads(an['resultat'])['fiche'].get('lots') or {}).get('valeur') or []
                         if str(l.get('code') or '') == lot), '')
    pl = _planning(consultation, lot)
    noms = {e['collaborateur_id']: e['nom'] for e in pl['equipe'] if e['collaborateur_id']}
    for t in pl['taches']:
        t['responsable_nom'] = noms.get(t.get('responsable'), '')
    eq = _equipe_memoire(consultation, lot)
    meta = {'objet': resume.get('objet') or consultation, 'acheteur': resume.get('acheteur') or '',
            'lot': (f'Lot {lot}' + (f' — {intitule}' if intitule else '')) if lot else '', 'pied': pied['valeur'] if pied else ''}
    contenu = memoire.export_docx(meta, d['sections'], pl['taches'] if (pl['planning'] or {}).get('valide') or pl['taches'] else [],
                                  (pl['planning'] or {}).get('date_debut') or '', eq)
    nom = f'Memoire_technique_SIE_{consultation}' + (f'_lot{lot}' if lot else '') + '.docx'
    journaliser(consultation, 'memoire_export', {'lot': lot, 'sections': len(d['sections']), 'pages_estimees': d['pages_estimees']})
    return Response(contenu, media_type='application/vnd.openxmlformats-officedocument.wordprocessingml.document',
                    headers={'Content-Disposition': "attachment; filename*=utf-8''" + quote(nom)})


# contenus SIE réutilisables (présentation, moyens, qualité, QHSE…), saisis une fois et insérés dans chaque mémoire
@app.get('/api/memoire-blocs')
def blocs_liste():
    with db() as cx:
        blocs = [dict(r) for r in cx.execute('SELECT * FROM memoire_blocs ORDER BY cle, titre').fetchall()]
        pied = cx.execute("SELECT valeur FROM parametres WHERE cle='memoire.pied'").fetchone()
    return {'blocs': blocs, 'pied': pied['valeur'] if pied else '', 'trame': [{'cle': k, 'titre': t} for k, t, _ in memoire.TRAME_SIE]}


@app.post('/api/memoire-blocs')
async def blocs_enregistrer(request: Request):
    b = await request.json()
    if 'pied' in b:
        with LOCK, db() as cx:
            cx.execute("INSERT INTO parametres(cle,valeur) VALUES ('memoire.pied',?) ON CONFLICT(cle) DO UPDATE SET valeur=excluded.valeur", (str(b['pied'] or '')[:400],))
        return blocs_liste()
    titre = str(b.get('titre') or '').strip()[:200]
    if not titre:
        raise HTTPException(400, 'Titre manquant')
    cle = b.get('cle') if b.get('cle') in {k for k, _, _ in memoire.TRAME_SIE} else ''
    with LOCK, db() as cx:
        if b.get('id'):
            cx.execute('UPDATE memoire_blocs SET cle=?, titre=?, contenu=?, updated=? WHERE id=?', (cle, titre, str(b.get('contenu') or '')[:60000], timestamp(), int(b['id'])))
        else:
            cx.execute('INSERT INTO memoire_blocs(cle,titre,contenu,updated) VALUES (?,?,?,?)', (cle, titre, str(b.get('contenu') or '')[:60000], timestamp()))
    return blocs_liste()


@app.delete('/api/memoire-blocs/{bid}')
def blocs_supprimer(bid: int):
    with LOCK, db() as cx:
        cx.execute('DELETE FROM memoire_blocs WHERE id=?', (bid,))
    return blocs_liste()


# ---------------------------------------------------------------------------- Prix fournisseurs : devis reçus, comparatif, prix retenu
def _devis(consultation):
    with db() as cx:
        dv = [dict(r) for r in cx.execute('SELECT * FROM devis WHERE consultation=? ORDER BY id', (consultation,)).fetchall()]
        lg = [dict(r) for r in cx.execute('SELECT l.* FROM devis_lignes l JOIN devis d ON d.id=l.devis_id WHERE d.consultation=? ORDER BY l.devis_id, l.rang, l.id',
                                          (consultation,)).fetchall()]
        existants = {r[0] for r in cx.execute('SELECT id FROM articles WHERE consultation=?', (consultation,))}
    for d in dv:
        d['lignes'] = [l for l in lg if l['devis_id'] == d['id']]
        for l in d['lignes']:
            if l['article_id'] not in existants:
                l['article_id'] = None
        d['rattachees'] = sum(1 for l in d['lignes'] if l['article_id'])
        d['avec_prix'] = sum(1 for l in d['lignes'] if l['pu'] is not None)
    return dv


@app.get('/api/devis/{consultation}')
def devis_liste(consultation: str):
    safe_id(consultation)
    return {'devis': _devis(consultation)}


@app.post('/api/devis/{consultation}')
async def devis_importer(consultation: str, file: UploadFile = File(...), demande_id: str = Form(''), fournisseur: str = Form(''), lot: str = Form('')):
    # Lit un devis (Excel, Word, PDF) par algorithme, rattache chaque ligne de prix à un article. Aucun envoi à l'IA.
    safe_id(consultation)
    nom = Path(file.filename or 'devis').name
    contenu = await file.read()
    await file.close()
    if len(contenu) > 40 * 1024 * 1024:
        raise HTTPException(413, 'Fichier trop volumineux')
    dem = _demande(consultation, int(demande_id)) if demande_id.isdigit() else None
    four = (dem['fournisseur'] if dem else fournisseur.strip())[:200]
    if not four:
        raise HTTPException(400, 'Indiquez le fournisseur ou la demande de prix concernée')
    lot = dem['lot'] if dem else re.sub(r'[^0-9A-Za-z.]', '', lot)[:12]
    with tempfile.NamedTemporaryFile(dir=TEMP, delete=False, suffix=Path(nom).suffix) as tmp:
        tmp.write(contenu)
        temp = Path(tmp.name)
    try:
        try:
            lignes = await asyncio.to_thread(devis_fournisseurs.lire, nom, contenu, temp)
        except ValueError as exc:
            raise HTTPException(415, str(exc))
        except Exception as exc:
            raise HTTPException(422, f'Fichier illisible : {type(exc).__name__}')
        if not lignes:
            raise HTTPException(422, "Aucun tableau de prix reconnu (il faut une colonne désignation et une colonne prix unitaire). "
                                     "Saisissez les prix à la main dans le comparatif.")
        with db() as cx:
            if dem and dem['articles']:
                q = ','.join('?' * len(dem['articles']))
                cand = [dict(r) for r in cx.execute(f'SELECT * FROM articles WHERE id IN ({q})', dem['articles']).fetchall()]
            else:
                cand = [dict(r) for r in cx.execute('SELECT * FROM articles WHERE consultation=? AND lot=?', (consultation, lot)).fetchall()]
        devis_fournisseurs.rapprocher(lignes, cand)
        doc = record_document(consultation, 'devis', safe_relpath('Devis fournisseurs/' + nom), temp)
    finally:
        temp.unlink(missing_ok=True)
    with LOCK, db() as cx:
        fid = _fournisseur_id(cx, four, (dem.get('fournisseur_id') if dem else '') or '')
        did = cx.execute('INSERT INTO devis(consultation,lot,demande_id,fournisseur,fournisseur_id,doc_id,fichier,created) VALUES (?,?,?,?,?,?,?,?)',
                         (consultation, lot, dem['id'] if dem else None, four, fid, doc['id'], nom, timestamp())).lastrowid
        cx.executemany('INSERT INTO devis_lignes(devis_id,article_id,rang,designation,quantite,unite,pu,marque,delai,remarque,score) VALUES (?,?,?,?,?,?,?,?,?,?,?)',
                       [(did, l['article_id'], l['rang'], l['designation'][:600], l['quantite'], l['unite'], l['pu'], l['marque'], l['delai'], l['remarque'], l['score'])
                        for l in lignes])
        if dem:
            cx.execute("UPDATE demandes_prix SET statut='repondue', updated=? WHERE id=?", (timestamp(), dem['id']))
    journaliser(consultation, 'devis_importe', {'id': did, 'fournisseur': four, 'fichier': nom, 'lignes': len(lignes),
                                                'rattachees': sum(1 for l in lignes if l['article_id'])})
    return {**devis_liste(consultation), 'importe': did}


@app.patch('/api/devis/{consultation}/lignes/{ligne_id}')
async def devis_ligne_modifier(consultation: str, ligne_id: int, request: Request):
    # Correction humaine : article rattaché et/ou prix unitaire lu
    safe_id(consultation)
    b = await request.json()
    with db() as cx:
        l = cx.execute('SELECT l.*, d.consultation FROM devis_lignes l JOIN devis d ON d.id=l.devis_id WHERE l.id=?', (ligne_id,)).fetchone()
    if not l or l['consultation'] != consultation:
        raise HTTPException(404, 'Ligne introuvable')
    maj = {}
    if 'article_id' in b:
        aid = b['article_id']
        if aid not in (None, ''):
            with db() as cx:
                if not cx.execute('SELECT 1 FROM articles WHERE consultation=? AND id=?', (consultation, int(aid))).fetchone():
                    raise HTTPException(400, 'Article inconnu')
        maj['article_id'] = int(aid) if aid not in (None, '') else None
        maj['rattachement'] = 'manuel'
    if 'pu' in b:
        pu = devis_fournisseurs.nombre(b['pu']) if b['pu'] not in (None, '') else None
        if b['pu'] not in (None, '') and (pu is None or pu < 0):
            raise HTTPException(400, 'Prix invalide')
        maj['pu'] = pu
    if not maj:
        raise HTTPException(400, 'Rien à modifier')
    with LOCK, db() as cx:
        cx.execute(f'UPDATE devis_lignes SET {", ".join(k + "=?" for k in maj)} WHERE id=?', (*maj.values(), ligne_id))
        # le prix retenu suit la correction (ou se détache si la ligne change d'article)
        if 'article_id' in maj:
            cx.execute('UPDATE articles SET prix_fournisseur=NULL, fournisseur=NULL, prix_ligne=NULL, updated=? WHERE prix_ligne=? AND id IS NOT ?',
                       (timestamp(), ligne_id, maj['article_id']))
        if 'pu' in maj:
            cx.execute('UPDATE articles SET prix_fournisseur=?, updated=? WHERE prix_ligne=?', (maj['pu'], timestamp(), ligne_id))
    return devis_liste(consultation)


@app.delete('/api/devis/{consultation}/{devis_id}')
def devis_supprimer(consultation: str, devis_id: int):
    safe_id(consultation)
    with LOCK, db() as cx:
        d = cx.execute('SELECT * FROM devis WHERE consultation=? AND id=?', (consultation, devis_id)).fetchone()
        if not d:
            raise HTTPException(404, 'Devis introuvable')
        ids = [r[0] for r in cx.execute('SELECT id FROM devis_lignes WHERE devis_id=?', (devis_id,))]
        if ids:
            q = ','.join('?' * len(ids))
            cx.execute(f'UPDATE articles SET prix_fournisseur=NULL, fournisseur=NULL, prix_ligne=NULL, updated=? WHERE prix_ligne IN ({q})', (timestamp(), *ids))
        cx.execute('DELETE FROM devis_lignes WHERE devis_id=?', (devis_id,))
        cx.execute('DELETE FROM devis WHERE id=?', (devis_id,))
    journaliser(consultation, 'devis_supprime', {'id': devis_id, 'fournisseur': d['fournisseur']})
    return devis_liste(consultation)


@app.post('/api/devis/{consultation}/retenir')
async def devis_retenir(consultation: str, request: Request):
    # Prix retenu par article : {choix: [{article_id, ligne_id|null}]} ou {moins_cher: true, lot, ecraser: false}
    safe_id(consultation)
    b = await request.json()
    lignes = {l['id']: (l, d) for d in _devis(consultation) for l in d['lignes'] if l['article_id'] and l['pu'] is not None}
    choix = []
    if b.get('moins_cher'):
        lot = str(b.get('lot') or '')
        with db() as cx:
            arts = {r['id']: dict(r) for r in cx.execute('SELECT id, prix_fournisseur, prix_ligne FROM articles WHERE consultation=? AND lot=?', (consultation, lot))}
        meilleur = {}
        for lid, (l, d) in lignes.items():
            a = l['article_id']
            if a in arts and (a not in meilleur or l['pu'] < lignes[meilleur[a]][0]['pu']):
                meilleur[a] = lid
        for a, lid in meilleur.items():
            if b.get('ecraser') or (arts[a]['prix_fournisseur'] is None or arts[a]['prix_ligne'] is not None):
                choix.append((a, lid))
    else:
        for c in b.get('choix') or []:
            aid, lid = int(c.get('article_id')), c.get('ligne_id')
            if lid not in (None, '') and (int(lid) not in lignes or lignes[int(lid)][0]['article_id'] != aid):
                raise HTTPException(400, 'Ligne de devis non rattachée à cet article')
            choix.append((aid, int(lid) if lid not in (None, '') else None))
    t = timestamp()
    with LOCK, db() as cx:
        for aid, lid in choix:
            if lid is None:
                cx.execute('UPDATE articles SET prix_fournisseur=NULL, fournisseur=NULL, prix_ligne=NULL, updated=? WHERE consultation=? AND id=? AND prix_ligne IS NOT NULL',
                           (t, consultation, aid))
            else:
                l, d = lignes[lid]
                cx.execute('UPDATE articles SET prix_fournisseur=?, fournisseur=?, prix_ligne=?, updated=? WHERE consultation=? AND id=?',
                           (l['pu'], d['fournisseur'], lid, t, consultation, aid))
    journaliser(consultation, 'prix_retenus', {'articles': len(choix), 'mode': 'moins_cher' if b.get('moins_cher') else 'choix'})
    return {**chiffrage_liste(consultation), 'retenus': len(choix)}


@app.get('/api/dpgf/{consultation}')
def dpgf_fichiers(consultation: str):
    # Classeurs de prix de l'acheteur présents dans le DCE (ou ajoutés en pièce de réponse).
    safe_id(consultation)
    with db() as cx:
        rows = cx.execute("SELECT * FROM documents WHERE consultation=? AND category IN ('dce','reponse') ORDER BY relpath",
                          (consultation,)).fetchall()
    out = []
    for r in rows:
        if r['filename'].lower().endswith(DPGF_EXT) and analyse_dce.classer(r['relpath']) == 'DPGF':
            with db() as cx:
                n = cx.execute('SELECT COUNT(*) FROM dpgf_saisies WHERE consultation=? AND doc_id=?', (consultation, r['id'])).fetchone()[0]
            out.append({**row_public(r), 'lot': analyse_dce.detecter_lot(r['relpath']), 'saisies': n})
    return {'fichiers': out}


@app.get('/api/dpgf/{consultation}/{doc_id}')
def dpgf_detail(consultation: str, doc_id: str):
    return _dpgf_vue(consultation, _dpgf_doc(consultation, doc_id))


@app.put('/api/dpgf/{consultation}/{doc_id}/saisies')
async def dpgf_enregistrer(consultation: str, doc_id: str, request: Request):
    # Enregistre des quantités / PU saisis ou validés par SIE. Une valeur null efface la saisie.
    row = _dpgf_doc(consultation, doc_id)
    try:
        body = await request.json()
        items = body['saisies']
        assert isinstance(items, list) and len(items) <= 5000
    except Exception:
        raise HTTPException(400, 'Format attendu : {"saisies": [{"ligne": 21, "qte": 3, "pu": 120.5}]}')
    structure = _dpgf_structure(row)
    chiffrables = {l['row'] for l in structure['lignes'] if l['type'] in ('poste', 'mention')}
    ts = timestamp()
    modifs = 0
    with LOCK, db() as cx:
        for it in items:
            ligne = int(it.get('ligne', 0))
            if ligne not in chiffrables:
                raise HTTPException(400, f'La ligne {ligne} n’est pas un poste chiffrable de la DPGF')
            old = cx.execute('SELECT * FROM dpgf_saisies WHERE consultation=? AND doc_id=? AND ligne=?', (consultation, doc_id, ligne)).fetchone()  # saisie manuelle
            q = it['qte'] if 'qte' in it else (old['qte'] if old else None)
            p = it['pu'] if 'pu' in it else (old['pu'] if old else None)
            for v in (q, p):
                if v is not None and (not isinstance(v, (int, float)) or v < 0 or v > 1e9):
                    raise HTTPException(400, f'Valeur invalide ligne {ligne}')
            oq = it.get('origine_qte', old['origine_qte'] if old else '') if 'qte' in it else (old['origine_qte'] if old else '')
            op = it.get('origine_pu', old['origine_pu'] if old else '') if 'pu' in it else (old['origine_pu'] if old else '')
            if q is None and p is None:
                cx.execute('DELETE FROM dpgf_saisies WHERE consultation=? AND doc_id=? AND ligne=?', (consultation, doc_id, ligne))
            else:
                cx.execute('INSERT INTO dpgf_saisies(consultation,doc_id,ligne,qte,pu,origine_qte,origine_pu,updated) VALUES (?,?,?,?,?,?,?,?) '
                           'ON CONFLICT(consultation,doc_id,ligne) DO UPDATE SET qte=excluded.qte, pu=excluded.pu, '
                           'origine_qte=excluded.origine_qte, origine_pu=excluded.origine_pu, updated=excluded.updated',
                           (consultation, doc_id, ligne, q, p, (oq or '')[:200], (op or '')[:200], ts))
            modifs += 1
    journaliser(consultation, 'dpgf_saisie', {'fichier': row['relpath'], 'lignes': modifs})
    return _dpgf_vue(consultation, row)


@app.post('/api/dpgf/{consultation}/{doc_id}/rapprocher')
async def dpgf_rapprocher(consultation: str, doc_id: str, request: Request):
    # Propose des correspondances entre les postes de la DPGF et des lignes de métrés ou de prix. N'écrit rien.
    row = _dpgf_doc(consultation, doc_id)
    try:
        body = await request.json()
        sources = [s for s in body['lignes'] if isinstance(s, dict)][:20000]
    except Exception:
        raise HTTPException(400, 'Format attendu : {"lignes": [{"reference": "5.3.1", "designation": "...", "quantite": 2}]}')
    structure = _dpgf_structure(row)
    props = dpgf_acheteur.rapprocher(structure, sources, seuil=float(body.get('seuil', 0.82)))
    return {'propositions': props, 'postes': sum(1 for l in structure['lignes'] if l['type'] == 'poste')}


@app.get('/api/dpgf/{consultation}/{doc_id}/export')
def dpgf_export(consultation: str, doc_id: str):
    # Copie du classeur de l'acheteur avec quantités, PU et formules. Le fichier original n'est jamais modifié.
    row = _dpgf_doc(consultation, doc_id)
    structure = _dpgf_structure(row)
    saisies = _dpgf_saisies(consultation, doc_id)
    ext = Path(row['filename']).suffix.lower()
    sortie = TEMP / (uuid.uuid4().hex + ext)
    rapport = dpgf_acheteur.generer(_chemin(row), sortie, structure, saisies)
    journaliser(consultation, 'dpgf_export', {'fichier': row['relpath'], 'total': rapport['total_general'],
                                              'postes_complets': rapport['postes_complets'], 'postes': rapport['postes']})
    nom = Path(row['filename']).stem + '_SIE' + ext
    media = 'application/vnd.ms-excel.sheet.macroEnabled.12' if ext == '.xlsm' else 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'
    return FileResponse(sortie, filename=nom, media_type=media, background=BackgroundTask(lambda: sortie.unlink(missing_ok=True)),
                        headers={'X-SIE-Total': str(rapport['total_general']), 'X-SIE-Pret': '1' if rapport['pret'] else '0'})



# ---------------------------------------------------------------------------- Pièces produites par l'outil (dossier à déposer)
def _lots_retenus(consultation):
    code = lambda l: re.sub(r'^0+(?=\d)', '', str(l.get('code') or re.sub(r'^\D+', '', str(l.get('numero') or ''))))
    lots = [code(l) for l in (_lots_fiche(consultation).get('lots') or []) if l.get('retenu')]
    if not lots:
        with db() as cx:
            lots = sorted({r[0] for r in cx.execute('SELECT DISTINCT lot FROM articles WHERE consultation=? UNION SELECT lot FROM memoire_sections WHERE consultation=? '
                                                    'UNION SELECT lot FROM planning_taches WHERE consultation=?', (consultation,) * 3)})
    return lots


def _pieces_generees(consultation):
    """DPGF remplie, cadre de réponse rempli, mémoire et planning de chaque lot retenu, avec leur état."""
    pieces, cadres_vus = [], set()
    c = quote(consultation)
    for lot in _lots_retenus(consultation):
        q = quote(lot)
        with db() as cx:
            src = cx.execute('SELECT source_doc, COUNT(*) n FROM articles WHERE consultation=? AND lot=? AND source_doc IS NOT NULL GROUP BY source_doc ORDER BY n DESC',
                             (consultation, lot)).fetchone()
        docs = [f for f in dpgf_fichiers(consultation)['fichiers'] if f['category'] == 'dce' and str(f['lot'] or '') == lot]
        doc = next((f for f in docs if src and f['id'] == src['source_doc']), docs[0] if docs else None)
        if doc:
            try:
                ctrl = dpgf_acheteur.calculer(_dpgf_structure(_dpgf_doc(consultation, doc['id'])), _dpgf_saisies(consultation, doc['id']))
                pieces.append({'type': 'dpgf', 'lot': lot, 'nom': Path(doc['filename']).stem + '_SIE' + Path(doc['filename']).suffix,
                               'pret': bool(ctrl['pret']), 'detail': f"{ctrl['postes_complets']}/{ctrl['postes']} postes complets — total {ctrl['total_general']:,.2f} € HT".replace(',', ' '),
                               'url': f'/api/dpgf/{c}/{doc["id"]}/export', 'etape': 'dpgf', 'doc_id': doc['id']})
            except Exception as exc:
                pieces.append({'type': 'dpgf', 'lot': lot, 'nom': doc['filename'], 'pret': False, 'detail': f'DPGF illisible : {exc}', 'url': '', 'etape': 'dpgf'})
        cad = _cadre_doc(consultation, lot)
        if cad and cad['id'] not in cadres_vus:
            cadres_vus.add(cad['id'])
            info = memoire_cadre(consultation, lot)
            feuilles = [r for r in info['rubriques'] if not r['prix'] and not any(x['code'].startswith(r['code'] + '.') for x in info['rubriques'])]
            faits = sum(1 for r in feuilles if r['section'] and r['section']['mots'])
            pieces.append({'type': 'cadre', 'lot': lot, 'nom': Path(cad['filename']).stem + ' - SIE.docx', 'pret': faits == len(feuilles) and not info['identite_vide'][:1],
                           'detail': f'{faits}/{len(feuilles)} points notés rédigés' + (f" — identité SIE incomplète" if info['identite_vide'] else ''),
                           'url': f'/api/memoire/{c}/cadre.docx?lot={q}', 'etape': 'memoire'})
        m = _memoire(consultation, lot)
        if m['sections']:
            st = (m['memoire'] or {}).get('statut') or 'Brouillon'
            pieces.append({'type': 'memoire', 'lot': lot, 'nom': f'Memoire_technique_SIE_{consultation}' + (f'_lot{lot}' if lot else '') + '.docx',
                           'pret': st == 'Validé par SIE', 'detail': f"{st} — ≈ {m['pages_estimees']} page(s)" + (f" / {m['pages_max']} max" if m['pages_max'] else ''),
                           'url': f'/api/memoire/{c}/export.docx?lot={q}', 'etape': 'memoire'})
        pl = _planning(consultation, lot)
        if pl['taches']:
            pieces.append({'type': 'planning', 'lot': lot, 'nom': f'Planning_SIE_{consultation}' + (f'_lot{lot}' if lot else '') + '.xlsx',
                           'pret': bool((pl['planning'] or {}).get('valide')), 'detail': f"{len(pl['taches'])} tâches — " + ('validé' if (pl['planning'] or {}).get('valide') else 'à valider'),
                           'url': f'/api/planning/{c}/export.xlsx?lot={q}', 'etape': 'planning'})
    return pieces


def _octets_piece(consultation, p):
    if p['type'] == 'dpgf':
        row = _dpgf_doc(consultation, p['doc_id'])
        sortie = TEMP / (uuid.uuid4().hex + Path(row['filename']).suffix)
        try:
            dpgf_acheteur.generer(_chemin(row), sortie, _dpgf_structure(row), _dpgf_saisies(consultation, p['doc_id']))
            return sortie.read_bytes()
        finally:
            sortie.unlink(missing_ok=True)
    if p['type'] == 'cadre':
        return memoire_cadre_rempli(consultation, p['lot']).body
    if p['type'] == 'memoire':
        return memoire_export(consultation, p['lot']).body
    return planning_export(consultation, p['lot']).body


@app.get('/api/dossier/{consultation}/pieces')
def dossier_pieces(consultation: str):
    safe_id(consultation)
    return {'pieces': _pieces_generees(consultation), 'lots': _lots_retenus(consultation)}


# ---------------------------------------------------------------------------- Contrôle final (sprint S5)
CATEGORIES_DEPOT = ('reponse', 'memoire', 'autre')


def _lots_fiche(consultation):
    etat = get_state() or {}
    return ((etat.get('fiches') or {}).get(consultation) or (etat.get('state', {}).get('fiches') or {}).get(consultation) or {})


def _controle(consultation):
    with db() as cx:
        an = cx.execute('SELECT resultat FROM analyses WHERE consultation=? ORDER BY id DESC LIMIT 1', (consultation,)).fetchone()
        docs = [dict(r) for r in cx.execute('SELECT * FROM documents WHERE consultation=? ORDER BY relpath', (consultation,)).fetchall()]
        derog = {r['code']: {'justification': r['justification'], 'auteur': r['auteur'], 'created': r['created']}
                 for r in cx.execute('SELECT * FROM controle_derogations WHERE consultation=?', (consultation,)).fetchall()}
    analyse = analyse_dce.appliquer_champs(json.loads(an['resultat']), _champs(consultation)) if an else None
    deposes = [d for d in docs if d['category'] in CATEGORIES_DEPOT]
    # pièces produites par l'outil : incluses dans l'export du dossier à déposer
    deposes += [{'relpath': 'Pieces produites par SIE Tender/' + p['nom'], 'filename': p['nom'], 'size': 1, 'category': 'genere',
                 'document_type': p['type']} for p in _pieces_generees(consultation) if p.get('url')]
    dpgf = []
    for d in docs:
        if not d['filename'].lower().endswith(DPGF_EXT) or analyse_dce.classer(d['relpath']) != 'DPGF':
            continue
        lot = analyse_dce.detecter_lot(d['relpath'])
        try:
            st = dpgf_acheteur.lire(_chemin(d))
        except Exception:
            continue
        if d['category'] == 'dce':
            ctrl = dpgf_acheteur.calculer(st, _dpgf_saisies(consultation, d['id']))
            dpgf.append({'lot': lot, 'origine': 'outil', 'filename': d['filename'], 'relpath': d['relpath'], 'controles': ctrl})
        elif d['category'] in CATEGORIES_DEPOT:
            # DPGF remplie hors de l'outil et déposée : on contrôle ses propres valeurs
            propres = {l['row']: {'qte': l['qte'], 'pu': l['pu']} for l in st['lignes'] if l['type'] in ('poste', 'mention')}
            dpgf.append({'lot': lot, 'origine': 'depose', 'filename': d['filename'], 'relpath': d['relpath'],
                         'controles': dpgf_acheteur.calculer(st, propres)})
    for x in dpgf:
        x['controles'] = {k: v for k, v in x['controles'].items() if k not in ('montants', 'totaux')}
    etat = get_state() or {}
    cas = next((c for c in (etat.get('baseCases') or []) + ((etat.get('state') or {}).get('newCases') or [])
                if isinstance(c, dict) and c.get('id') == consultation), {})
    return controle_final.controler(analyse=analyse, deposes=deposes, alertes=_alertes(consultation),
                                    fiche=_lots_fiche(consultation), dpgf=dpgf, derogations=derog, statut=cas.get('status', ''),
                                    ca_entreprise=(((etat.get('sieSettings') or {}).get('entreprise') or {}).get('ca') or []))


@app.get('/api/controle/{consultation}')
def controle_lancer(consultation: str):
    safe_id(consultation)
    return _controle(consultation)


@app.post('/api/controle/{consultation}/derogations')
async def controle_deroger(consultation: str, request: Request):
    # Dérogation formalisée : lève un point du contrôle, avec justification et auteur tracés au journal.
    safe_id(consultation)
    try:
        body = await request.json()
        code, justif, auteur = str(body['code'])[:200], str(body['justification']).strip()[:2000], str(body.get('auteur', '')).strip()[:120]
    except Exception:
        raise HTTPException(400, 'Format attendu : {"code": "...", "justification": "...", "auteur": "..."}')
    if len(justif) < 10:
        raise HTTPException(400, 'Justification trop courte (10 caractères minimum)')
    with LOCK, db() as cx:
        cx.execute('INSERT INTO controle_derogations(consultation,code,justification,auteur,created) VALUES (?,?,?,?,?) '
                   'ON CONFLICT(consultation,code) DO UPDATE SET justification=excluded.justification, auteur=excluded.auteur, '
                   'created=excluded.created', (consultation, code, justif, auteur, timestamp()))
    journaliser(consultation, 'controle_derogation', {'code': code, 'auteur': auteur, 'justification': justif})
    return _controle(consultation)


@app.delete('/api/controle/{consultation}/derogations')
def controle_annuler_derogation(consultation: str, code: str):
    safe_id(consultation)
    with LOCK, db() as cx:
        n = cx.execute('DELETE FROM controle_derogations WHERE consultation=? AND code=?', (consultation, code)).rowcount
    if not n:
        raise HTTPException(404, 'Dérogation introuvable')
    journaliser(consultation, 'controle_derogation_annulee', {'code': code})
    return _controle(consultation)



# ---------------------------------------------------------------------------- Rédaction assistée par IA (sprint S6)
def _ia():
    return redaction_ia.fournisseur_depuis_environnement()


@app.get('/api/ia/statut')
def ia_statut():
    # Ne renvoie jamais la clé : seulement si elle est configurée, le fournisseur et le modèle.
    f = _ia()
    with db() as cx:
        archives = cx.execute("SELECT COUNT(*) FROM documents WHERE category='memoire'").fetchone()[0]
    return {'configure': f is not None, 'fournisseur': f.nom if f else None, 'modele': f.modele if f else None,
            'point_acces': getattr(f, 'base_url', None) if f else None, 'archives_memoire': archives,
            'aide': None if f else "Créer le fichier ~/SIE_data/ia.env avec la ligne OPENAI_API_KEY=… puis relancer le serveur."}


@app.post('/api/ia/{consultation}/rediger')
async def ia_rediger(consultation: str, request: Request):
    safe_id(consultation)
    fournisseur = _ia()
    if fournisseur is None:
        raise HTTPException(503, "IA non configurée : ajouter OPENAI_API_KEY dans ~/SIE_data/ia.env puis relancer.")
    try:
        body = await request.json()
        code = str(body.get('critere', '')).strip()
        consignes = str(body.get('consignes', '')).strip()[:2000]
        lot = (str(body.get('lot')).strip() or None) if body.get('lot') else None
        longueur = max(150, min(int(body.get('longueur', 450)), 1500))
    except Exception:
        raise HTTPException(400, 'Format attendu : {"critere": "1.1", "consignes": "...", "lot": "3"}')
    with db() as cx:
        an = cx.execute('SELECT resultat FROM analyses WHERE consultation=? ORDER BY id DESC LIMIT 1', (consultation,)).fetchone()
        dce = [dict(r) for r in cx.execute("SELECT * FROM documents WHERE consultation=? AND category='dce'", (consultation,)).fetchall()]
        archives = [dict(r) for r in cx.execute("SELECT * FROM documents WHERE category='memoire' AND consultation<>?", (consultation,)).fetchall()]
    criteres = (json.loads(an['resultat'])['fiche'].get('criteres') or {}).get('valeur', []) if an else []
    critere = None
    for c in criteres:
        if c['code'] == code:
            critere = {'code': c['code'], 'libelle': c['libelle'], 'poids': c['poids'], 'unite': c.get('unite')}
        for sc in c.get('sous_criteres', []):
            if sc['code'] == code:
                critere = {'code': sc['code'], 'libelle': sc['libelle'], 'poids': sc['poids'], 'unite': c.get('unite')}
    if critere is None:
        if not body.get('libelle'):
            raise HTTPException(400, "Critère inconnu : lancer l'analyse du DCE ou fournir un « libelle ».")
        critere = {'code': code, 'libelle': str(body['libelle'])[:500]}
    index, stats = redaction_ia.preparer_extraits(dce, archives, DATA / 'texte', lot)
    try:
        resultat = await asyncio.to_thread(redaction_ia.rediger, fournisseur, index, critere, consignes, lot, longueur=longueur)
    except RuntimeError as exc:
        raise HTTPException(502, str(exc))
    except Exception as exc:
        raise HTTPException(502, f"Appel à l'IA impossible : {exc}")
    resultat['index'] = stats
    ts = timestamp()
    with LOCK, db() as cx:
        cur = cx.execute('INSERT INTO ia_redactions(consultation,critere,lot,texte,resultat,modele,created) VALUES (?,?,?,?,?,?,?)',
                         (consultation, critere['code'], lot or '', resultat['texte'], json.dumps(resultat, ensure_ascii=False),
                          resultat['modele'], ts))
        resultat['id'] = cur.lastrowid
    # Journal : métadonnées seulement (jamais le texte envoyé ou reçu)
    journaliser(consultation, 'ia_redaction', {'critere': critere['code'], 'lot': lot, 'modele': resultat['modele'],
                                               'fournisseur': resultat['fournisseur'], 'sources': len(resultat['sources']),
                                               'caracteres_envoyes': resultat['caracteres_envoyes'], 'usage': resultat['usage'],
                                               'chiffres_non_sources': len(resultat['controle']['chiffres_non_sources'])})
    return resultat


@app.post('/api/ia/{consultation}/analyse/{tache}')
async def ia_analyse(consultation: str, tache: str, request: Request):
    # Lecture IA ciblée du DCE. Seuls des extraits des pièces écrites de l'acheteur sont envoyés (jamais prix, DPGF ni candidature).
    safe_id(consultation)
    if tache not in analyse_ia.TACHES:
        raise HTTPException(404, 'Lecture inconnue')
    try:
        body = await request.json()
    except Exception:
        body = {}
    lot = re.sub(r'[^0-9A-Za-z.]', '', str(body.get('lot') or ''))[:12] or None
    forcer = bool(body.get('forcer'))
    with db() as cx:
        an = cx.execute('SELECT resultat FROM analyses WHERE consultation=? ORDER BY id DESC LIMIT 1', (consultation,)).fetchone()
        docs = {r['relpath']: dict(r) for r in cx.execute("SELECT * FROM documents WHERE consultation=? AND category='dce'", (consultation,)).fetchall()}
    if not an:
        raise HTTPException(409, "Lancer d'abord l'analyse du DCE.")
    resultat = json.loads(an['resultat'])
    lecteur = analyse_dce.Lecteur(DATA / 'texte')
    pages_de = lambda rel: lecteur.pages(docs[rel]) if rel in docs else []
    lots_qr = {str(v['question']): [str(x) for x in v.get('lots') or []] for v in resultat.get('vigilances_qr') or []}
    qr = list(resultat.get('questions_reponses') or [])
    if tache == 'qr_lot':
        rang = lambda q: (0 if lot and lot in lots_qr.get(str(q.get('num')), []) else 1 if str(q.get('num')) in lots_qr else 2)
        qr.sort(key=rang)
    extraits = analyse_ia.selectionner(tache, resultat.get('inventaire') or [], lot, pages_de, qr, lots_qr)
    intitule = next((l.get('intitule') or '' for l in (resultat['fiche'].get('lots') or {}).get('valeur') or []
                     if str(l.get('code') or '') == str(lot or '')), '')
    contexte = ''
    if tache == 'articles_manquants':
        # désignations seules (jamais de prix ni de quantités SIE)
        with db() as cx:
            contexte = '\n'.join('- ' + r['designation'][:160] for r in cx.execute(
                "SELECT designation FROM articles WHERE consultation=? AND lot=? AND origine='dpgf' ORDER BY ordre", (consultation, lot or '')).fetchall())[:14000]
    fournisseur = _ia()
    modele = getattr(fournisseur, 'modele', '') if fournisseur else ''
    empreinte = analyse_ia.empreinte(tache, extraits, lot, modele, contexte)
    if not forcer:
        with db() as cx:
            r = cx.execute('SELECT resultat, created FROM ia_analyses WHERE consultation=? AND tache=? AND lot=? AND empreinte=? ORDER BY id DESC LIMIT 1',
                           (consultation, tache, lot or '', empreinte)).fetchone()
        if r:
            return {**json.loads(r['resultat']), 'cache': True, 'date': r['created']}
    if fournisseur is None:
        raise HTTPException(503, "IA non configurée : ajouter OPENAI_API_KEY dans ~/SIE_data/ia.env puis relancer.")
    try:
        sortie = await asyncio.to_thread(analyse_ia.executer, fournisseur, tache, extraits, lot, intitule, contexte)
    except ValueError as exc:
        raise HTTPException(409, str(exc))
    except RuntimeError as exc:
        raise HTTPException(502, str(exc))
    except Exception as exc:
        raise HTTPException(502, f"Appel à l'IA impossible : {exc}")
    ts = timestamp()
    with LOCK, db() as cx:
        cx.execute('INSERT INTO ia_analyses(consultation,tache,lot,empreinte,resultat,created) VALUES (?,?,?,?,?,?)',
                   (consultation, tache, lot or '', empreinte, json.dumps(sortie, ensure_ascii=False), ts))
    journaliser(consultation, 'ia_analyse', {'tache': tache, 'lot': lot, 'modele': sortie['modele'], 'extraits': sortie['extraits'],
                                             'caracteres_envoyes': sortie['caracteres_envoyes'], 'usage': sortie['usage'], **sortie['controle']})
    return {**sortie, 'cache': False, 'date': ts}


@app.get('/api/ia/{consultation}/analyses')
def ia_analyses(consultation: str):
    # Dernier résultat de chaque lecture IA (par tâche et par lot)
    safe_id(consultation)
    with db() as cx:
        rows = cx.execute('SELECT tache, lot, resultat, created FROM ia_analyses WHERE id IN '
                          '(SELECT MAX(id) FROM ia_analyses WHERE consultation=? GROUP BY tache, lot)', (consultation,)).fetchall()
    return {'analyses': [{**json.loads(r['resultat']), 'date': r['created']} for r in rows]}


@app.get('/api/ia/{consultation}/redactions')
def ia_redactions(consultation: str, critere: str = ''):
    safe_id(consultation)
    with db() as cx:
        rows = cx.execute('SELECT id,critere,lot,modele,created,resultat FROM ia_redactions WHERE consultation=? AND (?=\'\' OR critere=?) '
                          'ORDER BY id DESC LIMIT 30', (consultation, critere, critere)).fetchall()
    return {'redactions': [{**json.loads(r['resultat']), 'id': r['id'], 'created': r['created']} for r in rows]}


def workbook_for_case(consultation, snapshot):
    wb=load_workbook(ROOT/'static'/'modele_DPGF_SIE.xlsx')
    sh=wb['DPGF ST']
    current=snapshot.get('state',{})
    contexts=snapshot.get('sieContexts',{})
    payload=contexts.get(consultation,{})
    lines=payload.get('lines') or current.get('lines',[])
    offers=payload.get('offers') or snapshot.get('sieOffers',[])
    selected=payload.get('selected') or snapshot.get('sieSelected',{})
    for i,line in enumerate(lines):
        r=27+i
        if r>1119:break
        sh[f'A{r}']=str(line.get('id',''))
        sh[f'B{r}']=str(line.get('name',''))
        sh[f'C{r}']=str(line.get('unit',''))
        qty=line.get('qty')
        if qty is not None:
            try: sh[f'D{r}']=float(qty)
            except (ValueError,TypeError): pass
        supplier=next((o for o in offers if o.get('id')==selected.get(line.get('id'))),None)
        price=supplier.get('prices',{}).get(line.get('id')) if supplier else line.get('price')
        if price is not None:
            try:sh[f'E{r}']=float(price)
            except (ValueError,TypeError):pass
    track=wb.create_sheet('Suivi fournisseurs')
    track.append(['Code','Désignation','Quantité','Unité','Fournisseur sélectionné','PU achat (€ HT)','Montant achat HT','Statut'])
    for i,line in enumerate(lines):
        supplier=next((o for o in offers if o.get('id')==selected.get(line.get('id'))),None)
        pu=supplier.get('prices',{}).get(line.get('id')) if supplier else line.get('price')
        qty=line.get('qty')
        amount=(float(qty)*float(pu)) if qty is not None and pu is not None else None
        track.append([line.get('id'),line.get('name'),qty,line.get('unit'),supplier.get('supplier') if supplier else 'À vérifier',pu,amount,'Prix à valider' if pu is not None else 'Prix manquant'])
    for cell in track[1]:cell.font=Font(color='FFFFFF',bold=True);cell.fill=PatternFill('solid',fgColor='173757')
    for col,width in {'A':18,'B':55,'C':15,'D':15,'E':33,'F':22,'G':24,'H':24}.items():track.column_dimensions[col].width=width
    track.freeze_panes='A2'
    out=io.BytesIO();wb.save(out)
    return out.getvalue()


@app.get('/api/export/{consultation}/dpgf.xlsx')
def export_dpgf(consultation: str):
    safe_id(consultation)
    payload=workbook_for_case(consultation,get_state() or {})
    return Response(payload,media_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',headers={'Content-Disposition':f'attachment; filename="SIE_DPGF_{consultation}_PROVISOIRE.xlsx"'})


@app.get('/api/export/{consultation}/dossier.zip')
def export_case(consultation: str, complet: int = 0):
    """Dossier à déposer : pièces produites par l'outil (DPGF, cadre, mémoire, planning) + pièces de réponse importées.
    Avec complet=1, ajoute le dossier de travail interne (devis fournisseurs, métrés). Le DCE de l'acheteur n'est pas recopié."""
    safe_id(consultation)
    with db() as cx:
        docs = [dict(r) for r in cx.execute('SELECT * FROM documents WHERE consultation=? ORDER BY relpath', (consultation,)).fetchall()]
    try:
        controle = _controle(consultation)
    except Exception as exc:
        controle = {'verdict': 'erreur', 'libelle': f'Contrôle impossible : {exc}', 'points': []}
    pieces = _pieces_generees(consultation)
    etat = get_state() or {}
    validations = ((etat.get('sieContexts') or {}).get(consultation) or {}).get('validations') or {}
    archive = TEMP / (uuid.uuid4().hex + '.zip')
    noms, erreurs = set(), []

    def nom_libre(chemin):
        base, k = chemin, 2
        while chemin.lower() in noms:
            p = Path(base)
            chemin, k = str(p.with_name(f'{p.stem} ({k}){p.suffix}')), k + 1
        noms.add(chemin.lower())
        return chemin

    with zipfile.ZipFile(archive, 'w', compression=zipfile.ZIP_DEFLATED, compresslevel=5) as z:
        for p in pieces:
            if not p.get('url'):
                continue
            try:
                z.writestr(nom_libre('1_A_DEPOSER/' + p['nom']), _octets_piece(consultation, p))
            except Exception as exc:
                erreurs.append(f"{p['nom']} : {exc}")
        dossiers = {'reponse': '1_A_DEPOSER/', 'memoire': '1_A_DEPOSER/', 'autre': '1_A_DEPOSER/Annexes/'}
        if complet:
            dossiers.update({'devis': '2_TRAVAIL_INTERNE/Devis_fournisseurs/', 'metres': '2_TRAVAIL_INTERNE/Metres/'})
        inclus = []
        for row in docs:
            path = Path(_chemin(row))
            if row['category'] in dossiers and path.is_file():
                z.write(path, arcname=nom_libre(dossiers[row['category']] + safe_relpath(row['relpath'])))
                inclus.append(row['relpath'])
        lignes = [f'SIE Tender Intelligence — dossier de réponse {consultation}', f'Exporté le {timestamp()} (UTC)', '',
                  'Le dépôt sur la plateforme de l’acheteur reste une action humaine. Relire et signer chaque pièce avant dépôt.', '',
                  'CONTRÔLE FINAL : ' + controle.get('libelle', '')]
        lignes += [f"- [BLOQUANT] {p['titre']} : {p['detail']}" for p in controle.get('points', []) if p.get('niveau') == 'bloquant']
        lignes += [f"- [À VÉRIFIER] {p['titre']} : {p['detail']}" for p in controle.get('points', []) if p.get('niveau') == 'majeur']
        lignes += [f"- [DÉROGATION] {p['titre']} : {p['derogation']['justification']} ({p['derogation'].get('auteur') or 'auteur non renseigné'})"
                   for p in controle.get('points', []) if p.get('derogation')]
        lignes += ['', 'PIÈCES PRODUITES PAR L’OUTIL :'] + [f"- {p['nom']} — {'prête' if p['pret'] else 'À REVOIR'} ({p['detail']})" for p in pieces]
        lignes += ['', 'VALIDATIONS SIE :'] + [f"- {l} : {'oui' if validations.get(k) else 'NON'}" for k, l in
                                               (('tech', 'Contenu technique et mémoire'), ('finance', 'Chiffrage et DPGF'), ('admin', 'Pièces administratives et signatures'))]
        if erreurs:
            lignes += ['', 'PIÈCES NON GÉNÉRÉES :'] + ['- ' + e for e in erreurs]
        z.writestr('00_A_LIRE_AVANT_DEPOT.txt', '\n'.join(lignes))
        z.writestr('2_TRAVAIL_INTERNE/controle_final.json', json.dumps(controle, ensure_ascii=False, indent=2))
        z.writestr('2_TRAVAIL_INTERNE/pieces.json', json.dumps({'produites': pieces, 'importees': inclus}, ensure_ascii=False, indent=2))
    journaliser(consultation, 'export_dossier_zip', {'pieces_produites': len(pieces), 'pieces_importees': len(inclus), 'complet': bool(complet),
                                                     'verdict': controle.get('verdict')})
    return FileResponse(archive, filename=f'SIE_{consultation}_DOSSIER_A_DEPOSER.zip', media_type='application/zip',
                        background=BackgroundTask(lambda: archive.unlink(missing_ok=True)))


app.mount('/static',StaticFiles(directory=ROOT/'static'),name='static')

@app.post('/api/spreadsheet/parse')
async def spreadsheet_parse(file: UploadFile=File(...)):
    filename=(file.filename or '').lower()
    if not filename.endswith(('.xlsx','.xlsm','.csv','.xls')):
        raise HTTPException(400,'Importer un fichier Excel ou CSV')
    buf=await file.read(30*1024*1024+1)
    if len(buf)>30*1024*1024:raise HTTPException(413,'Tableau trop volumineux (30 Mo maximum)')
    sheets=[]
    if filename.endswith('.csv'):
        import codecs
        text=buf.decode('utf-8-sig',errors='replace')
        try: dialect=csv.Sniffer().sniff(text[:4096],delimiters=',;\t')
        except csv.Error: dialect=csv.excel
        sheets=[{'name':'CSV','rows':list(csv.reader(io.StringIO(text),dialect))[:5000]}]
    elif filename.endswith('.xls'):
        raise HTTPException(422,'Format .xls ancien non pris en charge en mode local. Convertir en .xlsx ou .csv.')
    else:
        try:
            wb=load_workbook(io.BytesIO(buf),read_only=True,data_only=True)
            for ws in wb.worksheets:
                rows=[]
                for i,row in enumerate(ws.values):
                    if i>=5000:break
                    if not any(v is not None for v in row):continue
                    rows.append(['' if v is None else str(v) for v in row[:80]])
                sheets.append({'name':ws.title,'rows':rows})
            wb.close()
        except Exception as exc:
            raise HTTPException(422,f'Fichier Excel non lisible : {exc}')
    return {'filename':file.filename,'size':len(buf),'sheets':sheets}

@app.post('/api/state/beacon')
async def state_beacon(request: Request):
    return await state_put(request)

@app.get('/api/history/search')
def search_archives(q: str):
    terms=[s.casefold() for s in re.findall(r'[\wÀ-ÿ]{3,}',q) if s.casefold() not in ('avec','dans','pour','chez','tout','tous','plus')]
    if not terms or len(q)>250:
        raise HTTPException(400,'Recherche incorrecte')
    with db() as cx:
        rows=cx.execute("SELECT * FROM documents WHERE category='memoire' ORDER BY created DESC LIMIT 500").fetchall()
    out=[]
    for row in rows:
        try:
            path=Path(_chemin(row))
            if path.stat().st_size>30*1024*1024:continue
            contents=path.read_bytes()
            for page,line in lines_from_document(row['filename'],contents):
                hit=sum(t in line.casefold() for t in terms)
                if hit>0 and len(line)>=15:
                    out.append({'filename':row['filename'],'consultation':row['consultation'],'page':page,
                                'excerpt':line[:480],'score':hit,'document_id':row['id']})
                if len(out)>200:break
        except OSError:
            continue
    out.sort(key=lambda x:-x['score'])
    return {'results':out[:40],'notice':'Recherche lexicale indicative : vérifier toute source avant réutilisation.'}

if __name__=='__main__':
    import uvicorn
    uvicorn.run('server:app', host='127.0.0.1', port=int(os.environ.get('PORT','8000')), reload=False)


# --------------------------------------------------------------------------------------------- questions à la MOA (V3, F4)
def _questions(consultation):
    with db() as cx:
        rows = cx.execute('SELECT * FROM questions_moa WHERE consultation=? ORDER BY ordre, id', (consultation,)).fetchall()
    return {'consultation': consultation, 'questions': [dict(r) for r in rows],
            'statuts': list(questions_moa.STATUTS), 'priorites': list(questions_moa.PRIORITES)}


@app.get('/api/questions/{consultation}')
def questions_lire(consultation: str):
    safe_id(consultation)
    return _questions(consultation)


@app.post('/api/questions/{consultation}/proposer')
def questions_proposer(consultation: str):
    # Propose les questions à partir de la dernière analyse. Les questions déjà validées, modifiées ou ajoutées à la main
    # sont conservées ; une proposition devenue sans objet (information trouvée après un additif) est retirée.
    safe_id(consultation)
    with db() as cx:
        an = cx.execute('SELECT resultat FROM analyses WHERE consultation=? ORDER BY id DESC LIMIT 1', (consultation,)).fetchone()
    if not an:
        raise HTTPException(400, 'Analysez d\'abord le DCE')
    analyse = analyse_dce.appliquer_champs(json.loads(an['resultat']), _champs(consultation))
    analyse['alertes'] = _alertes(consultation)
    fiche = _lots_fiche(consultation)
    retenus = [l.get('code') or l.get('numero') for l in (fiche.get('lots') or []) if l.get('retenu')]
    props = questions_moa.proposer(analyse, None if fiche.get('nonAlloti') else retenus)
    ts, ajoutees, retirees = timestamp(), 0, 0
    with LOCK, db() as cx:
        existantes = {r['cle']: dict(r) for r in cx.execute("SELECT * FROM questions_moa WHERE consultation=? AND cle<>''", (consultation,)).fetchall()}
        cles = {q['cle'] for q in props}
        for cle, q in existantes.items():
            if cle not in cles and q['origine'] == 'auto' and q['statut'] == 'Proposée' and not q['modifie']:
                cx.execute('DELETE FROM questions_moa WHERE id=?', (q['id'],))
                retirees += 1
        n = cx.execute('SELECT COALESCE(MAX(ordre),0) AS m FROM questions_moa WHERE consultation=?', (consultation,)).fetchone()['m']
        for q in props:
            if q['cle'] in existantes:
                continue
            n += 1
            cx.execute('INSERT INTO questions_moa(consultation,cle,lot,source,page,probleme,formulation,priorite,statut,origine,ordre,created,updated) '
                       "VALUES (?,?,?,?,?,?,?,?,'Proposée','auto',?,?,?)",
                       (consultation, q['cle'], q['lot'], q['source'], q['page'], q['probleme'], q['formulation'], q['priorite'], n, ts, ts))
            ajoutees += 1
    journaliser(consultation, 'questions_proposees', {'ajoutees': ajoutees, 'retirees': retirees})
    return {**_questions(consultation), 'ajoutees': ajoutees, 'retirees': retirees}


@app.post('/api/questions/{consultation}/ia')
async def questions_ia(consultation: str):
    # Vérification par l'IA : écarte ce que le DCE ou les Q/R publiées règlent déjà (preuve citée), reformule le reste,
    # ajoute de vraies ambiguïtés sourcées. Extraits des pièces de l'acheteur seulement (jamais de prix ni de pièce SIE).
    safe_id(consultation)
    fournisseur = _ia()
    if fournisseur is None:
        raise HTTPException(503, "IA non configurée : ajouter OPENAI_API_KEY dans ~/SIE_data/ia.env puis relancer.")
    with db() as cx:
        an = cx.execute('SELECT resultat FROM analyses WHERE consultation=? ORDER BY id DESC LIMIT 1', (consultation,)).fetchone()
        docs = {r['relpath']: dict(r) for r in cx.execute("SELECT * FROM documents WHERE consultation=? AND category='dce'", (consultation,)).fetchall()}
    if not an:
        raise HTTPException(409, "Lancer d'abord l'analyse du DCE.")
    resultat = json.loads(an['resultat'])
    fiche = _lots_fiche(consultation)
    retenus = [re.sub(r'^\D+', '', str(l.get('code') or l.get('numero'))).lstrip('0') for l in fiche.get('lots') or [] if l.get('retenu')]
    lecteur = analyse_dce.Lecteur(DATA / 'texte')
    extraits = analyse_ia.selectionner('questions', resultat.get('inventaire') or [], (retenus[0] if len(retenus) == 1 else None),
                                       lambda rel: lecteur.pages(docs[rel]) if rel in docs else [], plafond=16000)
    qr = [q for q in resultat.get('questions_reponses') or []][:80]
    en_cours = [q for q in _questions(consultation)['questions'] if q['statut'] == 'Proposée']
    texte = questions_moa.demande_ia(en_cours, extraits, qr, ', '.join(retenus))
    try:
        rep = await asyncio.to_thread(fournisseur.generer, questions_moa.SYSTEME_IA, texte)
        verdicts, nouvelles = questions_moa.verifier_ia(equipe.parse_json(rep['texte']), {q['id'] for q in en_cours}, extraits, qr)
    except (ValueError, json.JSONDecodeError):
        raise HTTPException(502, "Réponse de l'IA illisible : relancer.")
    except Exception as exc:
        raise HTTPException(502, f"Appel à l'IA impossible : {exc}")
    ts, ecartees, reformulees, ajoutees = timestamp(), 0, 0, 0
    with LOCK, db() as cx:
        for v in verdicts:
            q = next(x for x in en_cours if x['id'] == v['id'])
            s0 = v['sources'][0] if v['sources'] else {}
            if v['decision'] == 'ecarter':
                cx.execute("UPDATE questions_moa SET statut='Écartée', probleme=?, updated=? WHERE id=?",
                           ((q['probleme'] + ' — ' if q['probleme'] else '') + 'Écartée par l\'IA : ' + v['raison'] + (f" (Q/R n°{s0['qr']})" if s0.get('qr') else f" ({s0.get('source', '').rsplit('/', 1)[-1]} p.{s0.get('page')})"), ts, q['id']))
                ecartees += 1
            elif v['formulation'] and not q['modifie'] and v['formulation'] != q['formulation']:
                cx.execute('UPDATE questions_moa SET formulation=?, updated=? WHERE id=?', (v['formulation'], ts, q['id']))
                reformulees += 1
        n = cx.execute('SELECT COALESCE(MAX(ordre),0) AS m FROM questions_moa WHERE consultation=?', (consultation,)).fetchone()['m']
        existantes = {r['formulation'] for r in cx.execute('SELECT formulation FROM questions_moa WHERE consultation=?', (consultation,)).fetchall()}
        for x in nouvelles:
            if x['formulation'] in existantes:
                continue
            n += 1
            s0 = x['sources'][0]
            cx.execute('INSERT INTO questions_moa(consultation,cle,lot,source,page,probleme,formulation,priorite,statut,origine,ordre,created,updated) '
                       "VALUES (?,?,?,?,?,?,?,?,'Proposée','ia',?,?,?)",
                       (consultation, 'ia:' + hashlib.sha1(x['formulation'].encode()).hexdigest()[:12], x['lot'], s0['source'], s0.get('page'),
                        x['probleme'], x['formulation'], x['priorite'], n, ts, ts))
            ajoutees += 1
    journaliser(consultation, 'ia_questions', {'modele': rep.get('modele'), 'extraits': len(extraits), 'qr': len(qr), 'caracteres_envoyes': len(texte),
                                               'usage': rep.get('usage', {}), 'ecartees': ecartees, 'reformulees': reformulees, 'ajoutees': ajoutees})
    return {**_questions(consultation), 'ecartees': ecartees, 'reformulees': reformulees, 'ajoutees_ia': ajoutees}


def _champs_question(b, partiel=True):
    out = {}
    for k, n in (('lot', 30), ('source', 300), ('probleme', 2000), ('formulation', 4000), ('reponse', 8000), ('date_reponse', 10)):
        if k in b:
            out[k] = str(b.get(k) or '').strip()[:n]
    if 'page' in b:
        try:
            out['page'] = int(b['page']) if b.get('page') not in (None, '') else None
        except (TypeError, ValueError):
            raise HTTPException(400, 'Page invalide')
    if 'priorite' in b:
        if b['priorite'] not in questions_moa.PRIORITES:
            raise HTTPException(400, 'Priorité invalide')
        out['priorite'] = b['priorite']
    if 'statut' in b:
        if b['statut'] not in questions_moa.STATUTS:
            raise HTTPException(400, 'Statut invalide')
        out['statut'] = b['statut']
    if 'formulation' in out and not out['formulation']:
        raise HTTPException(400, 'La question ne peut pas être vide')
    return out


@app.post('/api/questions/{consultation}')
async def questions_ajouter(consultation: str, request: Request):
    safe_id(consultation)
    c = _champs_question(await request.json())
    if not c.get('formulation'):
        raise HTTPException(400, 'Saisissez la question')
    ts = timestamp()
    with LOCK, db() as cx:
        n = cx.execute('SELECT COALESCE(MAX(ordre),0) AS m FROM questions_moa WHERE consultation=?', (consultation,)).fetchone()['m']
        cx.execute('INSERT INTO questions_moa(consultation,cle,lot,source,page,probleme,formulation,priorite,statut,origine,modifie,ordre,created,updated) '
                   "VALUES (?,'',?,?,?,?,?,?,?,'manuel',1,?,?,?)",
                   (consultation, c.get('lot', ''), c.get('source', ''), c.get('page'), c.get('probleme', ''), c['formulation'],
                    c.get('priorite', 'moyenne'), c.get('statut', 'Validée'), n + 1, ts, ts))
    journaliser(consultation, 'question_ajoutee', {'lot': c.get('lot', '')})
    return _questions(consultation)


@app.put('/api/questions/{consultation}/{qid}')
async def questions_modifier(consultation: str, qid: int, request: Request):
    safe_id(consultation)
    c = _champs_question(await request.json())
    if c.get('reponse') and 'statut' not in c:
        c['statut'] = 'Répondue'          # une réponse saisie clôt la question
    if not c:
        return _questions(consultation)
    modifie = any(k in c for k in ('formulation', 'probleme', 'lot', 'priorite'))
    with LOCK, db() as cx:
        if not cx.execute('SELECT id FROM questions_moa WHERE consultation=? AND id=?', (consultation, qid)).fetchone():
            raise HTTPException(404, 'Question introuvable')
        cx.execute(f"UPDATE questions_moa SET {', '.join(k + '=?' for k in c)}, modifie=CASE WHEN ?=1 THEN 1 ELSE modifie END, updated=? "
                   'WHERE consultation=? AND id=?', (*c.values(), 1 if modifie else 0, timestamp(), consultation, qid))
    journaliser(consultation, 'question_modifiee', {'id': qid, **{k: v for k, v in c.items() if k in ('statut', 'priorite')}})
    return _questions(consultation)


@app.delete('/api/questions/{consultation}/{qid}')
def questions_supprimer(consultation: str, qid: int):
    safe_id(consultation)
    with LOCK, db() as cx:
        cx.execute('DELETE FROM questions_moa WHERE consultation=? AND id=?', (consultation, qid))
    return _questions(consultation)


@app.get('/api/questions/{consultation}/export.docx')
def questions_export(consultation: str, tout: int = 0):
    # Liste prête à transmettre (questions validées ou transmises), sans référence interne à SIE
    safe_id(consultation)
    qs = [q for q in _questions(consultation)['questions'] if tout or q['statut'] in ('Validée', 'Transmise', 'Répondue')]
    if not qs:
        raise HTTPException(404, 'Aucune question validée à exporter')
    resume = analyses_resume()['consultations'].get(consultation, {})
    doc = Document()
    doc.add_heading('Questions des candidats', level=1)
    doc.add_paragraph(f"Consultation : {resume.get('reference') or consultation}" + (f" — {resume['objet']}" if resume.get('objet') else ''))
    t = doc.add_table(rows=1, cols=4)
    t.style = 'Table Grid'
    for cell, titre in zip(t.rows[0].cells, ('N°', 'Lot', 'Pièce concernée', 'Question')):
        cell.text = titre
        cell.paragraphs[0].runs[0].bold = True
    for i, q in enumerate(qs, 1):
        piece = q['source'] if q['source'] and '(' not in q['source'] else ''
        piece = piece.rsplit('/', 1)[-1] + (f", page {q['page']}" if piece and q.get('page') else '')
        for cell, v in zip(t.add_row().cells, (str(i), f"Lot {q['lot']}" if q['lot'] else 'Tous lots', piece, q['formulation'])):
            cell.text = v
    flux = io.BytesIO()
    doc.save(flux)
    journaliser(consultation, 'questions_export', {'questions': len(qs)})
    nom = f"Questions {resume.get('reference') or consultation}.docx"
    return Response(flux.getvalue(), media_type='application/vnd.openxmlformats-officedocument.wordprocessingml.document',
                    headers={'Content-Disposition': "attachment; filename*=utf-8''" + quote(nom)})


# --------------------------------------------------------------------------------------------- équipe projet (V3, F6)
_COLLAB = ('matricule', 'nom', 'prenom', 'fonction', 'habilitations', 'qualifications', 'experience', 'specialites',
           'references_chantiers', 'telephone', 'email', 'actif')


def _collaborateurs(actifs=False):
    with db() as cx:
        rows = cx.execute('SELECT * FROM collaborateurs' + (' WHERE actif=1' if actifs else '') + ' ORDER BY nom, prenom').fetchall()
    return [dict(r) for r in rows]


@app.get('/api/collaborateurs')
def collaborateurs_lire():
    return {'collaborateurs': _collaborateurs(), 'fonctions': equipe.fonctions_disponibles(_collaborateurs(True))}


@app.get('/api/collaborateurs/modele.xlsx')
def collaborateurs_modele():
    return Response(equipe.modele_excel(), media_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
                    headers={'Content-Disposition': "attachment; filename*=utf-8''" + quote('Modèle collaborateurs SIE.xlsx')})


def importer_collaborateurs(liste: list[dict]) -> dict:
    # Fusion : un collaborateur déjà connu (même matricule, sinon même nom et prénom) est mis à jour ; les autres sont
    # ajoutés ; ceux absents du fichier ne sont pas supprimés (ils peuvent être affectés à une affaire) mais signalés.
    ts, ajoutes, maj = timestamp(), 0, 0
    with LOCK, db() as cx:
        existants = [dict(r) for r in cx.execute('SELECT * FROM collaborateurs').fetchall()]
        vus = set()
        for c in liste:
            c = {**c, 'references_chantiers': c.get('references', c.get('references_chantiers', ''))}
            cle = lambda x: (x.get('matricule') or '').strip().lower() or (equipe.sans_accents(x.get('nom')), equipe.sans_accents(x.get('prenom')))
            e = next((x for x in existants if cle(x) == cle(c)), None)
            vals = [str(c.get(k) if c.get(k) is not None else '')[:500] if k != 'actif' else int(c.get('actif', 1)) for k in _COLLAB]
            if e:
                cx.execute(f"UPDATE collaborateurs SET {', '.join(k + '=?' for k in _COLLAB)}, updated=? WHERE id=?", (*vals, ts, e['id']))
                vus.add(e['id'])
                maj += 1
            else:
                cx.execute(f"INSERT INTO collaborateurs({', '.join(_COLLAB)}, updated) VALUES ({', '.join('?' * len(_COLLAB))}, ?)", (*vals, ts))
                ajoutes += 1
        absents = [f"{x['prenom']} {x['nom']}".strip() for x in existants if x['id'] not in vus and x['actif']]
    journaliser('', 'collaborateurs_import', {'ajoutes': ajoutes, 'mis_a_jour': maj, 'absents_du_fichier': len(absents)})
    return {'ajoutes': ajoutes, 'mis_a_jour': maj, 'absents': absents[:30]}


@app.post('/api/collaborateurs/import')
async def collaborateurs_import(file: UploadFile = File(...)):
    contenu = await file.read()
    if len(contenu) > 10 * 1024 * 1024:
        raise HTTPException(400, 'Fichier trop volumineux')
    try:
        liste, remarques = equipe.lire_excel(contenu)
    except ValueError as exc:
        raise HTTPException(400, str(exc))
    if not liste:
        raise HTTPException(400, 'Aucun collaborateur lu dans le fichier')
    r = importer_collaborateurs(liste)
    return {**collaborateurs_lire(), **r, 'lus': len(liste), 'remarques': remarques[:30]}


@app.put('/api/collaborateurs/{cid}')
async def collaborateurs_modifier(cid: int, request: Request):
    b = await request.json()
    c = {k: (int(bool(b[k])) if k == 'actif' else str(b[k] or '').strip()[:500]) for k in _COLLAB if k in b}
    if 'nom' in c and not c['nom']:
        raise HTTPException(400, 'Nom obligatoire')
    if c:
        with LOCK, db() as cx:
            cx.execute(f"UPDATE collaborateurs SET {', '.join(k + '=?' for k in c)}, updated=? WHERE id=?", (*c.values(), timestamp(), cid))
    return collaborateurs_lire()


@app.post('/api/collaborateurs')
async def collaborateurs_ajouter(request: Request):
    b = await request.json()
    if not str(b.get('nom') or '').strip():
        raise HTTPException(400, 'Nom obligatoire')
    importer_collaborateurs([{**b, 'actif': 1}])
    return collaborateurs_lire()


def _equipe(consultation, lot):
    with db() as cx:
        postes = [dict(r) for r in cx.execute('SELECT * FROM equipe_postes WHERE consultation=? AND lot=? ORDER BY ordre, id', (consultation, lot)).fetchall()]
        an = cx.execute('SELECT resultat, updated FROM equipe_analyses WHERE consultation=? AND lot=?', (consultation, lot)).fetchone()
        charge = {r['collaborateur_id']: r['n'] for r in cx.execute(
            'SELECT collaborateur_id, COUNT(*) AS n FROM equipe_postes WHERE confirme=1 AND collaborateur_id IS NOT NULL AND consultation<>? '
            'GROUP BY collaborateur_id', (consultation,)).fetchall()}
    for p in postes:
        for k in ('phases', 'qualifications', 'sources'):
            p[k] = json.loads(p[k] or '[]')
    collabs = _collaborateurs()
    return {'consultation': consultation, 'lot': lot, 'postes': postes, 'analyse': json.loads(an['resultat']) if an else None,
            'date_analyse': an['updated'] if an else None, 'effectifs': equipe.effectifs(postes),
            'collaborateurs': collabs, 'fonctions': equipe.fonctions_disponibles([c for c in collabs if c['actif']]),
            'charge': {str(k): v for k, v in charge.items()}, 'phases': equipe.PHASES}


@app.get('/api/equipe/{consultation}')
def equipe_lire(consultation: str, lot: str = ''):
    safe_id(consultation)
    return _equipe(consultation, _lot_propre(lot))


@app.post('/api/equipe/{consultation}/proposer')
def equipe_proposer(consultation: str, lot: str = '', ia: int = 1):
    # 1. extraits du DCE sur les moyens humains ; 2. l'IA propose l'organisation à partir des FONCTIONS de SIE (aucun nom
    # envoyé) ; 3. affectation nominative locale parmi les collaborateurs réels. Sans IA configurée : organisation type.
    safe_id(consultation)
    lot = _lot_propre(lot)
    collabs = _collaborateurs(True)
    with db() as cx:
        charge = {r['collaborateur_id']: r['n'] for r in cx.execute(
            'SELECT collaborateur_id, COUNT(*) AS n FROM equipe_postes WHERE confirme=1 AND collaborateur_id IS NOT NULL AND consultation<>? '
            'GROUP BY collaborateur_id', (consultation,)).fetchall()}
    fonctions = equipe.fonctions_disponibles(collabs, charge)
    if not fonctions:
        raise HTTPException(409, "Importez d'abord le fichier des collaborateurs de SIE (Paramètres > Collaborateurs).")
    with db() as cx:
        an = cx.execute('SELECT resultat FROM analyses WHERE consultation=? ORDER BY id DESC LIMIT 1', (consultation,)).fetchone()
        docs = {r['relpath']: dict(r) for r in cx.execute("SELECT * FROM documents WHERE consultation=? AND category='dce'", (consultation,)).fetchall()}
    if not an:
        raise HTTPException(409, "Lancer d'abord l'analyse du DCE.")
    resultat = analyse_dce.appliquer_champs(json.loads(an['resultat']), _champs(consultation))
    f = resultat['fiche']
    lot_info = next((l for l in (f.get('lots') or {}).get('valeur') or [] if re.sub(r'^\D+', '', str(l.get('code') or l.get('numero'))).lstrip('0') == lot.lstrip('0')), None)
    libelle = f"{lot_info['numero']} — {lot_info['intitule']}" if lot_info else (f"Lot {lot}" if lot else '')
    delai = (f.get('delai_execution') or {}).get('valeur') if (f.get('delai_execution') or {}).get('statut') == 'extrait' else ''
    contraintes = [f"{c['theme']} : {c['texte'][:200]}" for c in resultat.get('contraintes') or [] if not c.get('lot') or str(c['lot']) == lot]
    fournisseur = _ia() if ia else None
    analyse = {'mode': 'regles', 'exigences': [], 'manques': [], 'controle': {}}
    if fournisseur is not None:
        lecteur = analyse_dce.Lecteur(DATA / 'texte')
        extraits = analyse_ia.selectionner('equipe', resultat.get('inventaire') or [], lot or None,
                                           lambda rel: lecteur.pages(docs[rel]) if rel in docs else [], resultat.get('questions_reponses') or [],
                                           {str(v['question']): [str(x) for x in v.get('lots') or []] for v in resultat.get('vigilances_qr') or []}, plafond=18000)
        pages_cctp = sum(int(e.get('pages') or 0) for e in resultat.get('inventaire') or []
                         if e.get('type') == 'CCTP' and (not lot or re.sub(r'^\D+', '', str(e.get('lot') or '')).lstrip('0') == lot.lstrip('0')))
        semaines = planning.semaines(delai)
        volume = ', '.join(x for x in (f'CCTP du lot : {pages_cctp} pages' if pages_cctp else '', f'délai : {semaines} semaines' if semaines else '',
                                       f"{sum(1 for c in contraintes if c.startswith('Site occupé'))} mention(s) de site occupé" if contraintes else '') if x)
        texte = equipe.demande_organisation(libelle, delai, contraintes, fonctions, extraits, volume)
        try:
            r = fournisseur.generer(equipe.SYSTEME, texte)
            roles, exig, manq, ctrl = equipe.verifier_organisation(equipe.parse_json(r['texte']), fonctions, extraits)
            analyse = {'mode': 'ia', 'modele': r.get('modele'), 'exigences': exig, 'manques': manq, 'controle': ctrl,
                       'extraits': len(extraits), 'caracteres_envoyes': len(texte)}
            journaliser(consultation, 'ia_equipe', {'lot': lot, 'modele': r.get('modele'), 'extraits': len(extraits),
                                                    'caracteres_envoyes': len(texte), 'usage': r.get('usage', {}), **ctrl})
        except (ValueError, json.JSONDecodeError):
            roles = []
            analyse['erreur'] = "Réponse de l'IA illisible : organisation type proposée à la place."
        except Exception as exc:
            roles = []
            analyse['erreur'] = f"IA indisponible ({str(exc)[:160]}) : organisation type proposée à la place."
        if not roles:
            analyse['mode'] = 'regles'
            roles = equipe.organisation_regles(fonctions, libelle, contraintes)
    else:
        roles = equipe.organisation_regles(fonctions, libelle, contraintes)
    postes = equipe.affecter(roles, collabs, charge)
    ts = timestamp()
    with LOCK, db() as cx:
        # les postes confirmés ou ajoutés à la main sont conservés ; seules les propositions précédentes sont remplacées
        cx.execute("DELETE FROM equipe_postes WHERE consultation=? AND lot=? AND confirme=0 AND origine='auto'", (consultation, lot))
        gardes = [dict(r) for r in cx.execute('SELECT fonction, collaborateur_id FROM equipe_postes WHERE consultation=? AND lot=?', (consultation, lot)).fetchall()]
        pris = {g['collaborateur_id'] for g in gardes if g['collaborateur_id']}
        n = len(gardes)
        for p in postes:
            if p['collaborateur_id'] in pris:
                p['collaborateur_id'] = None
            if p['collaborateur_id'] is None and sum(1 for g in gardes if g['fonction'] == p['fonction']) >= sum(1 for q in postes if q['fonction'] == p['fonction']):
                continue    # fonction déjà pourvue par les postes confirmés
            n += 1
            cx.execute('INSERT INTO equipe_postes(consultation,lot,ordre,fonction,phases,responsabilites,qualifications,justification,sources,'
                       "collaborateur_id,confirme,origine,updated) VALUES (?,?,?,?,?,?,?,?,?,?,0,'auto',?)",
                       (consultation, lot, n, p['fonction'], json.dumps(p['phases']), p['responsabilites'], json.dumps(p['qualifications'], ensure_ascii=False),
                        p['justification'], json.dumps(p['sources'], ensure_ascii=False), p['collaborateur_id'], ts))
        cx.execute('INSERT INTO equipe_analyses(consultation,lot,resultat,updated) VALUES (?,?,?,?) ON CONFLICT(consultation,lot) DO UPDATE SET '
                   'resultat=excluded.resultat, updated=excluded.updated', (consultation, lot, json.dumps(analyse, ensure_ascii=False), ts))
    journaliser(consultation, 'equipe_proposee', {'lot': lot, 'postes': len(postes), 'mode': analyse['mode']})
    return _equipe(consultation, lot)


@app.post('/api/equipe/{consultation}/postes')
async def equipe_poste_ajouter(consultation: str, request: Request):
    safe_id(consultation)
    b = await request.json()
    lot = _lot_propre(b.get('lot'))
    fonction = str(b.get('fonction') or '').strip()[:120]
    if not fonction:
        raise HTTPException(400, 'Fonction obligatoire')
    phases = [p for p in b.get('phases') or ['travaux'] if p in dict(equipe.PHASES)]
    with LOCK, db() as cx:
        n = cx.execute('SELECT COALESCE(MAX(ordre),0) AS m FROM equipe_postes WHERE consultation=? AND lot=?', (consultation, lot)).fetchone()['m']
        cx.execute('INSERT INTO equipe_postes(consultation,lot,ordre,fonction,phases,responsabilites,collaborateur_id,confirme,origine,updated) '
                   "VALUES (?,?,?,?,?,?,?,0,'manuel',?)", (consultation, lot, n + 1, fonction, json.dumps(phases), str(b.get('responsabilites') or '')[:300],
                                                       b.get('collaborateur_id') or None, timestamp()))
    return _equipe(consultation, lot)


@app.put('/api/equipe/{consultation}/postes/{pid}')
async def equipe_poste_modifier(consultation: str, pid: int, request: Request):
    safe_id(consultation)
    b = await request.json()
    with db() as cx:
        p = cx.execute('SELECT * FROM equipe_postes WHERE consultation=? AND id=?', (consultation, pid)).fetchone()
    if not p:
        raise HTTPException(404, 'Poste introuvable')
    c = {}
    if 'collaborateur_id' in b:
        cid = b['collaborateur_id'] or None
        if cid is not None and not any(x['id'] == int(cid) for x in _collaborateurs()):
            raise HTTPException(400, 'Collaborateur inconnu')       # jamais de personne hors du fichier SIE
        c['collaborateur_id'] = int(cid) if cid else None
    if 'confirme' in b:
        c['confirme'] = 1 if b['confirme'] else 0
    for k, n in (('fonction', 120), ('responsabilites', 300)):
        if k in b:
            c[k] = str(b[k] or '').strip()[:n]
    if 'phases' in b:
        c['phases'] = json.dumps([x for x in b['phases'] or [] if x in dict(equipe.PHASES)])
    if c:
        with LOCK, db() as cx:
            cx.execute(f"UPDATE equipe_postes SET {', '.join(k + '=?' for k in c)}, updated=? WHERE id=?", (*c.values(), timestamp(), pid))
    return _equipe(consultation, p['lot'])


@app.delete('/api/equipe/{consultation}/postes/{pid}')
def equipe_poste_supprimer(consultation: str, pid: int):
    safe_id(consultation)
    with LOCK, db() as cx:
        p = cx.execute('SELECT lot FROM equipe_postes WHERE consultation=? AND id=?', (consultation, pid)).fetchone()
        cx.execute('DELETE FROM equipe_postes WHERE consultation=? AND id=?', (consultation, pid))
    return _equipe(consultation, p['lot'] if p else '')


@app.post('/api/equipe/{consultation}/confirmer')
def equipe_confirmer(consultation: str, lot: str = ''):
    safe_id(consultation)
    lot = _lot_propre(lot)
    with LOCK, db() as cx:
        cx.execute('UPDATE equipe_postes SET confirme=1, updated=? WHERE consultation=? AND lot=? AND collaborateur_id IS NOT NULL', (timestamp(), consultation, lot))
    journaliser(consultation, 'equipe_confirmee', {'lot': lot})
    return _equipe(consultation, lot)


@app.get('/api/equipe/{consultation}/texte-memoire')
def equipe_texte_memoire(consultation: str, lot: str = ''):
    safe_id(consultation)
    d = _equipe(consultation, _lot_propre(lot))
    postes = [p for p in d['postes'] if p['confirme']]
    if not postes:
        raise HTTPException(409, "Confirmez d'abord l'équipe projet.")
    return {'texte': equipe.texte_memoire(postes, {c['id']: c for c in d['collaborateurs']})}


# --------------------------------------------------------------------------------------------- mémoire : couverture et relecture (V3, F8)
def _equipe_memoire(consultation, lot):
    ph = dict(equipe.PHASES)
    with db() as cx:
        rows = cx.execute('SELECT p.fonction, p.responsabilites, p.phases, c.nom, c.prenom FROM equipe_postes p LEFT JOIN collaborateurs c '
                          'ON c.id=p.collaborateur_id WHERE p.consultation=? AND p.lot=? AND p.confirme=1 ORDER BY p.ordre, p.id', (consultation, lot)).fetchall()
    out = [{'fonction': r['fonction'], 'responsabilites': r['responsabilites'], 'nom': f"{r['prenom'] or ''} {r['nom'] or ''}".strip(),
            'phases_libelles': [ph.get(x, x) for x in json.loads(r['phases'] or '[]')]} for r in rows]
    return sorted(out, key=lambda e: equipe.niveau(e['fonction']))


def _a_couvrir(consultation, lot):
    with db() as cx:
        an = cx.execute('SELECT resultat FROM analyses WHERE consultation=? ORDER BY id DESC LIMIT 1', (consultation,)).fetchone()
    resultat = json.loads(an['resultat']) if an else {'fiche': {}}
    criteres = (resultat['fiche'].get('criteres') or {}).get('valeur') or []
    code = lambda x: re.sub(r'^\D+', '', str(x or '')).lstrip('0')
    vig = [a for a in _alertes(consultation) if a.get('statut') != 'Sans objet' and a.get('categorie') not in ('Administratif', 'Complétude DCE', 'Lecture', 'RSE / insertion')
           and (not a.get('lots') or not lot or lot.lstrip('0') in [code(x) for x in a['lots']])]
    vig += [{'titre': f"{c['theme']} : {c['texte'][:160]}", 'source': c['source'], 'page': c['page']}
            for c in resultat.get('contraintes') or [] if not c.get('lot') or code(c['lot']) == lot.lstrip('0')][:8]
    return criteres, vig, resultat.get('rse') or []


@app.get('/api/memoire/{consultation}/couverture')
def memoire_couverture(consultation: str, lot: str = ''):
    safe_id(consultation)
    lot = _lot_propre(lot)
    d = _memoire(consultation, lot)
    criteres, vig, rse = _a_couvrir(consultation, lot)
    pl = _planning(consultation, lot)
    lignes = memoire.couverture(d['sections'], criteres, vig, rse, _equipe_memoire(consultation, lot),
                                bool((pl['planning'] or {}).get('valide')), d['pages_estimees'], d['pages_max'])
    with db() as cx:
        r = cx.execute("SELECT valeur FROM parametres WHERE cle=?", (f'relecture.{consultation}.{lot}',)).fetchone()
    return {'lignes': lignes, 'ok': sum(1 for x in lignes if x['statut'] == 'ok'), 'total': len(lignes),
            'relecture': json.loads(r['valeur']) if r else None}


@app.post('/api/memoire/{consultation}/relecture')
async def memoire_relecture(consultation: str, lot: str = ''):
    # Relecture par l'IA : chaque critère noté face à la section qui y répond (texte écrit par SIE) et aux vigilances du DCE
    safe_id(consultation)
    lot = _lot_propre(lot)
    fournisseur = _ia()
    if fournisseur is None:
        raise HTTPException(503, "IA non configurée : ajouter OPENAI_API_KEY dans ~/SIE_data/ia.env puis relancer.")
    d = _memoire(consultation, lot)
    criteres, vig, _ = _a_couvrir(consultation, lot)
    cs = []
    for c in criteres:
        if re.search(r'\bprix\b|offre de prix|financi', c.get('libelle', ''), re.I):
            continue
        for f in c.get('sous_criteres') or [c]:
            sec = next((x for x in d['sections'] if x.get('critere') == f['code']), None)
            cs.append({'code': f['code'], 'libelle': f['libelle'], 'texte': sec['contenu'] if sec else ''})
    if not cs:
        raise HTTPException(409, 'Aucun critère noté trouvé dans le DCE')
    texte = memoire.demande_relecture(cs, [v['titre'] for v in vig])
    try:
        rep = await asyncio.to_thread(fournisseur.generer, memoire.SYSTEME_RELECTURE, texte)
        donnees = equipe.parse_json(rep['texte'])
    except (ValueError, json.JSONDecodeError):
        raise HTTPException(502, "Réponse de l'IA illisible : relancer.")
    except Exception as exc:
        raise HTTPException(502, f"Appel à l'IA impossible : {exc}")
    codes = {c['code'] for c in cs}
    resultat = {'criteres': [{'code': str(x.get('code')), 'couverture': x.get('couverture') if x.get('couverture') in ('complete', 'partielle', 'absente') else 'partielle',
                              'manques': [str(m)[:300] for m in (x.get('manques') or [])][:6], 'points_forts': [str(m)[:300] for m in (x.get('points_forts') or [])][:4]}
                             for x in donnees.get('criteres') or [] if isinstance(x, dict) and str(x.get('code')) in codes],
                'general': [str(m)[:300] for m in (donnees.get('general') or [])][:6], 'modele': rep.get('modele'), 'date': timestamp()}
    with LOCK, db() as cx:
        cx.execute('INSERT INTO parametres(cle,valeur) VALUES (?,?) ON CONFLICT(cle) DO UPDATE SET valeur=excluded.valeur',
                   (f'relecture.{consultation}.{lot}', json.dumps(resultat, ensure_ascii=False)))
    journaliser(consultation, 'ia_relecture_memoire', {'lot': lot, 'modele': rep.get('modele'), 'criteres': len(cs),
                                                       'caracteres_envoyes': len(texte), 'usage': rep.get('usage', {})})
    return memoire_couverture(consultation, lot)

