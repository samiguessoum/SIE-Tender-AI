"""Analyse structurée d'un DCE (dossier de consultation des entreprises).

Principe : on ne compte pas des mots-clés dans l'ordre alphabétique des fichiers.
1. On classe chaque pièce par type (RC, Q/R, CCAP, cadre de réponse, CCTP par lot, plans...).
2. On lit les pièces dans l'ordre de priorité : les questions-réponses modifient le RC,
   le RC prime pour la procédure, le CCAP complète (lieu, intervenants, clauses).
3. On extrait des CHAMPS (date limite, visite, lots, critères...) avec leur source
   (fichier + page + extrait). Ce qui n'est pas trouvé vaut « À vérifier ».

Dépendances : bibliothèque standard, python-docx, openpyxl ; PDF lus avec PyMuPDF (fitz)
ou, à défaut, pdftotext. Aucune IA, aucun appel réseau.
"""
from __future__ import annotations

import io
import json
import re
import shutil
import subprocess
import unicodedata
from datetime import date, datetime, timedelta
from pathlib import Path

A_VERIFIER = 'À vérifier'

# --------------------------------------------------------------------------- outils texte



# Dossier des fichiers importés : documents.storepath y est relatif (« <consultation>/<id> »). Réglé par le serveur.
RACINE_FICHIERS = None


def chemin_fichier(doc) -> Path:
    p = Path(doc['storepath'])
    return p if p.is_absolute() or RACINE_FICHIERS is None else Path(RACINE_FICHIERS) / p

def sans_accents(s: str) -> str:
    return ''.join(c for c in unicodedata.normalize('NFD', s) if unicodedata.category(c) != 'Mn')


def norm(s: str) -> str:
    """Texte sur une ligne : espaces normalisés, apostrophes droites, ligatures dépliées."""
    for a, b in (('’', "'"), ('‘', "'"), ('\xa0', ' '), (' ', ' '), ('ﬀ', 'ff'), ('ﬁ', 'fi'), ('ﬂ', 'fl')):
        s = s.replace(a, b)
    s = re.sub(r'[\ue000-\uf8ff]', ' • ', s)   # puces des polices Symbol/Wingdings
    return re.sub(r'\s+', ' ', s).strip()


def extrait_autour(texte: str, debut: int, fin: int, marge: int = 90) -> str:
    a, b = max(0, debut - marge), min(len(texte), fin + marge)
    return ('…' if a else '') + texte[a:b].strip() + ('…' if b < len(texte) else '')


MOIS = {m: i for i, m in enumerate(['janvier', 'fevrier', 'mars', 'avril', 'mai', 'juin', 'juillet',
                                     'aout', 'septembre', 'octobre', 'novembre', 'decembre'], 1)}


def champ(valeur, source=None, page=None, extrait=None, **extra):
    if valeur in (None, '', []):
        return {'valeur': A_VERIFIER, 'statut': 'a_verifier', 'source': None, 'page': None, 'extrait': None, **extra}
    return {'valeur': valeur, 'statut': 'extrait', 'source': source, 'page': page, 'extrait': extrait, **extra}


def _casse(t: str) -> str:
    """« COURANTS FORTS et COURANTS FAIBLES » → « Courants forts et courants faibles » (texte majoritairement en capitales)."""
    lettres = [c for c in t if c.isalpha()]
    if re.fullmatch(r'[A-Z]{2,4}', t.strip()) and t.strip() not in ('PRIX', 'COUT', 'LOT', 'LOTS', 'DATE'):
        return t.strip()                      # sigle (RSO, RSE, QHSE…) : on garde les capitales
    if lettres and sum(c.isupper() for c in lettres) / len(lettres) > 0.7:
        t = t.lower()
        return t[:1].upper() + t[1:]
    return t


def _date_fr(jour, mois, annee):
    mois = sans_accents(str(mois)).lower().strip()
    m = int(mois) if mois.isdigit() else MOIS.get(mois)
    if not m:
        return None
    try:
        return date(int(annee), m, int(re.sub(r'\D', '', str(jour))))
    except ValueError:
        return None

# --------------------------------------------------------------------------- classification des pièces


TYPES = {
    # type : (priorité de lecture, libellé)
    'QR': (1, 'Questions-réponses'),
    'RC': (2, 'Règlement de consultation'),
    'CCAP': (3, 'CCAP'),
    'CRT': (4, 'Cadre de réponse technique'),
    'AE': (5, "Acte d'engagement"),
    'CCTC': (6, 'CCTC (clauses techniques communes)'),
    'CCTP': (7, 'CCTP'),
    'PLANNING': (8, 'Planning'),
    'DPGF': (9, 'DPGF / bordereau de prix'),
    'PGC': (10, 'PGC (sécurité)'),
    'ATTESTATION_VISITE': (11, 'Attestation de visite'),
    'RC_ANNEXE': (12, 'Annexe au RC'),
    'FORMULAIRE': (13, 'Formulaire de candidature'),
    'DIAGNOSTIC': (14, 'Diagnostic / rapport'),
    'NOTICE': (14, 'Notices et notes techniques'),
    'AUTRE': (15, 'Autre pièce'),
    'IGNORE': (30, 'Fichier technique (ignoré)'),
    'REPONSE_SIE': (31, "Dossier de réponse de l'entreprise (écarté : jamais lu ni envoyé à l'IA)"),
    'PLAN': (20, 'Plan / visuel'),
    'ARCHIVE': (21, 'Archive ZIP'),
}

TEXTE_LISIBLE = {'.pdf', '.docx', '.doc', '.rtf', '.xlsx', '.xlsm', '.xls', '.txt', '.md', '.csv'}
NON_LUS = {'PLAN', 'ARCHIVE', 'DIAGNOSTIC', 'FORMULAIRE', 'RC_ANNEXE', 'IGNORE', 'REPONSE_SIE'}
# Pièces de la réponse de l'entreprise glissées avec le DCE (candidature, offre, pièces financières) : confidentielles.
# Elles ne sont ni lues par l'analyse ni envoyées à l'IA ; elles restent visibles et peuvent être reclassées à la main.
DOSSIER_REPONSE = re.compile(r"(?:^|/)(?:\d+[ ._-]*)?(?:dossier de reponse|dossier reponse|reponses?(?: entreprise| sie)?|depot sie|offre sie|candidature sie)(?:/|$)")
# « Offre » ou « Candidature » seuls peuvent être des dossiers de l'acheteur (modèles vierges d'AE, DC1…) : on n'écarte
# alors que les pièces propres à l'entreprise (signées, financières, au nom de SIE)
DOSSIER_AMBIGU = re.compile(r"(?:^|/)(?:\d+[ ._-]*)?(?:candidature|offre(?: technique| financiere)?)(?:/|$)")
PIECE_ENTREPRISE = re.compile(r"\brib\b|kbis|liasse fis|\bbilan\b(?! carbone)|urssaf|regularite fiscale|attestation d.assurance|probtp|cibtp|\bsigne(?:e)?\b|salaries? etrangers?|chiffre d.affaires? 20\d\d|declaration d.effectifs?")


def detecter_lot(chemin: str) -> str | None:
    s = sans_accents(chemin).lower().replace('_', ' ')
    nom = s.rsplit('/', 1)[-1]
    for cible in (nom, s):
        m = re.search(r'macro[ -]*lot[ -]*(\d+(?:\.\d+)?)', cible)
        if m:
            return 'ML' + m.group(1)
        m = re.search(r'(?<![a-z])lot[ -]*(?:n[°o]?\s*)?(\d+(?:\.\d+)?)', cible)
        if m:
            return m.group(1).lstrip('0') or '0'   # « LOT 03 » et « Lot 3 » désignent le même lot
        m = re.search(r'(?<![a-z0-9])ml[ -]?(\d+)(?![0-9])', cible)
        if m:
            return 'ML' + m.group(1)
    return None


def classer(chemin: str) -> str:
    """Type d'une pièce d'après son chemin relatif (dossier + nom de fichier)."""
    p = sans_accents(chemin).lower().replace('_', ' ')
    nom = p.rsplit('/', 1)[-1]
    ext = '.' + nom.rsplit('.', 1)[-1] if '.' in nom else ''
    dossier = p.rsplit('/', 1)[0] if '/' in p else ''
    if DOSSIER_REPONSE.search(dossier) or (PIECE_ENTREPRISE.search(nom) and (DOSSIER_AMBIGU.search(dossier) or not re.search(r'\bdce\b', p))) \
            or re.search(r'\brib\b|kbis|liasse fis|\bbilan\b(?! carbone)|salaries? etrangers?', nom):
        return 'REPONSE_SIE'
    if ext == '.zip':
        return 'ARCHIVE'
    # Fichiers de travail des logiciels (AutoCAD, Windows, macOS, Office) : aucune valeur pour la réponse
    if ext in ('.log', '.ctb', '.stb', '.pc3', '.pmp', '.bak', '.tmp', '.dwl', '.dwl2', '.lck', '.ini', '.db', '.ds_store', '.plt', '.err') \
            or nom.startswith(('~$', '._', '.')) or nom in ('thumbs.db', 'desktop.ini'):
        return 'IGNORE'
    if ext in ('.png', '.jpg', '.jpeg', '.dwg', '.dxf', '.ifc', '.tif', '.tiff', '.gif'):
        return 'PLAN'
    if 'question' in nom and 'reponse' in nom:
        return 'QR'
    if re.search(r'\bannexe\b.*\brc\b', nom):
        return 'RC_ANNEXE'
    if re.search(r'(^|[ -])rc([ .-]|$)', nom) or re.search(r'reglement de (la )?consultation', nom):
        return 'RC'
    if re.search(r'\bannexe\b', nom) and re.search(r'amiante|\bplomb\b|\brat\b|diagnostic|reperage|\bdtg\b', nom):
        return 'DIAGNOSTIC'
    if re.search(r'\bannexe\b', nom) and re.search(r'\bpic\b|installation de chantier', nom):
        return 'PLAN'
    if 'ccap' in nom:
        return 'CCAP'
    if 'cadre de reponse' in nom or re.search(r'\bcrt\b', nom):
        return 'CRT'
    if 'attestation de visite' in nom:
        return 'ATTESTATION_VISITE'
    if re.search(r'(^|[ -])ae([ .-]|$)', nom) or "acte d'engagement" in nom or 'acte d engagement' in nom:
        return 'AE'
    if re.search(r'\b(dc1|dc2|dc4|dume)\b', nom):
        return 'FORMULAIRE'
    if re.search(r'\b(dpgf|cdpgf|bpu|dqe|dpu)\b', nom):
        return 'DPGF'
    if re.search(r'\bpgc\b', nom):
        return 'PGC'
    if 'planning' in nom:
        return 'PLANNING'
    if re.search(r'amiante|\bplomb\b|diagnostic|\brict\b|portance|pemd|reperage|geotechni|fiche technique', nom):
        return 'DIAGNOSTIC'
    if 'cctc' in nom:
        return 'CCTC'
    if 'cctp' in nom:
        return 'CCTP'
    if re.search(r'(^|/)(pg |plans?( |/)|visuels?)', p) or re.search(
            r'\bplans?\b|coupe|facade|carnet|nomenclature|synoptique|mqte|perspective|details?\b|mood board|'
            r'\btni\b|\brdc\b|\br\+\d|entresol|sous[- ]sol|cellule type|\bniveau\b|\betage\b', nom):
        return 'PLAN'
    if re.search(r"acte special|sous[- ]traitance|attestation sur l.honneur|\bdc[1-4]\b", nom):
        return 'FORMULAIRE'
    if re.search(r"\brapports?\b", nom):
        return 'DIAGNOSTIC'
    if re.search(r"\bnotices?\b|notes? (?:de calcul|justificative|explicative)|descente de charges?|\bnot\b|\bndc\b|bilans? de puissance", nom):
        return 'NOTICE'
    if re.search(r'calendrier', nom):
        return 'PLANNING'
    if re.search(r'\bsch\b|schemas?\b|unifilaire', nom):
        return 'PLAN'
    if 'cctp' in p and ext in ('.pdf', '.docx'):
        # pièce rangée dans un dossier « CCTP » sans en être un (notices, tableaux...)
        return 'CCTP' if re.search(r'\blot\b|cctp', nom) else 'AUTRE'
    # Les dossiers du DCE disent souvent ce qu'ils contiennent (« 02_Pièces graphiques/ », « Rapports de diagnostic/ »…)
    dossier = p.rsplit('/', 1)[0] if '/' in p else ''
    if re.search(r'diagnostic|\brapports?\b', dossier):
        return 'DIAGNOSTIC'
    if re.search(r'\bdoe\b|notes? de calcul|\bnotices?\b', dossier):
        return 'NOTICE'
    if re.search(r'pieces? graphiques?|\bplans?\b|\bpg\b|coffrage|geometre|\bsynoptiques?\b|schemas?\b', dossier):
        return 'PLAN'
    return 'AUTRE'


# Mots trop généraux pour rattacher une pièce à un lot par son corps d'état
_MOTS_VIDES = set('''lots lot plans plan pieces piece graphiques graphique techniques technique travaux dossier dossiers indice niveau
 niveaux dce pro exe apd aps sols plafonds plafond etage etages sous general generale generaux generales batiment batiments
 tous corps etat etats travaux lots architectes architecte annexe annexes document documents rapport rapports fichier
 version nouveau nouvelle existant existante phase pour avec des les une sur dans'''.split())


# Sigles de corps d'état fréquents dans les noms de fichiers → mots des intitulés de lots
_SIGLES = {'cvc': 'chauffage ventilation climatisation', 'cfo': 'courant fort electricite', 'cfa': 'courant faible electricite',
           'elec': 'electricite', 'spk': 'sprinklage sprinkler', 'go': 'gros oeuvre', 'pb': 'plomberie', 'plb': 'plomberie',
           'ssi': 'securite incendie', 'gtb': 'gestion technique', 'vrd': 'voirie reseaux', 'asc': 'ascenseur',
           'cf': 'courant faible', 'menuis': 'menuiserie', 'serr': 'serrurerie'}


def _mots_metier(t: str) -> set:
    t = sans_accents(t.replace('œ', 'oe').replace('Œ', 'OE')).lower()
    mots = set()
    for m in re.findall(r'[a-z]{2,}', t):
        for x in (_SIGLES.get(m, m) + ' ' + m).split() if m in _SIGLES else [m]:
            if len(x) >= 3 and x not in _MOTS_VIDES or x in ('go', 'pb'):
                mots.add(x[:-1] if len(x) > 4 and x.endswith(('s', 'x')) else x)
    return mots


def cle_version(chemin: str, ignores: set | None = None):
    """(nom de base, rang) d'une pièce : « RC modifie bis.pdf » et « RC.pdf » ont la même base, le rang dit laquelle est la plus récente."""
    nom = sans_accents(chemin.rsplit('/', 1)[-1]).lower()
    nom = nom.rsplit('.', 1)[0] if '.' in nom else nom
    nom = nom.replace('_', ' ')
    modif = 2 if re.search(r'\b(?:bis|ter)\b', nom) else 1 if re.search(r'\bmodifie?e?s?\b|\bmaj\b|\brectifi', nom) else 0
    v = re.search(r'(?:\bv|version\s*)(\d+)(?:[.,](\d+))?\b', nom)
    ind = re.search(r'\bind(?:ice)?\.?\s*([a-z])\b', nom)
    d = re.search(r'(20\d{2})[- .]?(\d{2})[- .]?(\d{2})', nom)
    rang = (modif, int(v.group(1)) if v else 0, int(v.group(2) or 0) if v else 0, ind.group(1) if ind else '', d.group(0).replace(' ', '').replace('-', '').replace('.', '') if d else '')
    base = re.sub(r'(?:\bv|version\s*)\d+(?:[.,]\d+)?\b|\bind(?:ice)?\.?\s*[a-z]\b|\bmodifie?e?s?\b|\bmaj\b|\bbis\b|\bter\b|'
                  r'(20\d{2})[- .]?\d{2}[- .]?\d{2}|\(\d+\)|\bcopie\b|\bcopy\b', ' ', nom)
    # mots qui ne distinguent pas deux pièces : type de pièce, préfixe d'une lettre, code de la consultation
    vides = {'dpgf', 'cdpgf', 'dqe', 'bpu', 'cctp', 'ccap', 'rc', 'ae', 'dce', 'p', 'v'} | set(ignores or ())
    base = ' '.join(m for m in re.split(r'[^a-z0-9]+', base) if m and m not in vides)
    return base, rang


def lot_par_corps_etat(chemin: str, lots: list) -> str | None:
    """Lot dont l'intitulé partage le plus de mots métier avec les dossiers et le nom de la pièce (« 04_Electricité CFO Cfa/ » → lot Électricité).
    Rien si aucun lot ne se détache."""
    mots = _mots_metier(chemin.replace('_', ' '))
    par_lot = {l['numero']: _mots_metier(l.get('intitule') or '') for l in lots if l.get('intitule')}
    # un mot présent dans plusieurs intitulés (« Parcs Milton et Montholon ») ne distingue aucun lot
    communs = {m for m in set().union(*par_lot.values()) if sum(m in v for v in par_lot.values()) > 1} if par_lot else set()
    scores = sorted(((len((mots & v) - communs), n) for n, v in par_lot.items()), reverse=True)
    if scores and scores[0][0] >= 1 and (len(scores) == 1 or scores[0][0] > scores[1][0]):
        return scores[0][1]
    return None

# --------------------------------------------------------------------------- lecture du texte


def _pdf_pages(chemin: Path) -> list[str]:
    try:
        import fitz  # PyMuPDF
    except ImportError:
        fitz = None
    if fitz is not None:
        with fitz.open(str(chemin), filetype='pdf') as pdf:  # fichier stocké sans extension
            return [pdf[i].get_text('text') for i in range(min(len(pdf), 400))]
    if shutil.which('pdftotext'):
        out = subprocess.run(['pdftotext', '-l', '400', str(chemin), '-'], capture_output=True, timeout=120)
        pages = out.stdout.decode('utf-8', 'replace').split('\f')
        return pages[:-1] if pages and not pages[-1].strip() else pages
    return []


def _doc_ancien(chemin: Path) -> list[str]:
    """Word 97-2003 / RTF : conversion par l'outil disponible sur le serveur (textutil sur macOS, LibreOffice, antiword)."""
    import shutil, subprocess, tempfile
    with tempfile.TemporaryDirectory() as tmp:
        src = Path(tmp) / ('document' + ('.rtf' if chemin.read_bytes()[:5] == b'{\\rtf' else '.doc'))
        src.write_bytes(chemin.read_bytes())
        essais = []
        if shutil.which('textutil'):
            essais.append(['textutil', '-convert', 'txt', '-output', str(Path(tmp) / 'out.txt'), str(src)])
        soffice = shutil.which('soffice') or shutil.which('libreoffice') or next(
            (p for p in ('/Applications/LibreOffice.app/Contents/MacOS/soffice',) if Path(p).exists()), None)
        if soffice:
            essais.append([soffice, '--headless', '--convert-to', 'txt:Text', '--outdir', tmp, str(src)])
        if shutil.which('antiword'):
            essais.append(['antiword', str(src)])
        for cmd in essais:
            try:
                r = subprocess.run(cmd, capture_output=True, timeout=60)
            except Exception:
                continue
            if cmd[0] == 'antiword' and r.returncode == 0 and r.stdout.strip():
                return [r.stdout.decode('utf-8', 'replace')]
            for f in Path(tmp).glob('*.txt'):
                t = f.read_bytes().decode('utf-8', 'replace')
                if t.strip():
                    return [t]
    return []


def pages_texte(chemin: Path, nom: str) -> list[str]:
    """Liste des pages de texte d'un document (une « page » par feuille Excel, une seule pour Word)."""
    ext = Path(nom).suffix.lower()
    try:
        if chemin.stat().st_size == 0:
            return []
        if ext == '.pdf':
            return _pdf_pages(chemin)
        if ext == '.docx':
            from docx import Document
            d = Document(io.BytesIO(chemin.read_bytes()))
            morceaux = [p.text for p in d.paragraphs if p.text.strip()]
            for t in d.tables:
                for row in t.rows:
                    vus, cells = set(), []
                    for c in row.cells:
                        if id(c._tc) in vus:
                            continue
                        vus.add(id(c._tc))
                        cells.append(c.text.strip())
                    if any(cells):
                        morceaux.append(' | '.join(cells))
            return ['\n'.join(morceaux)]
        if ext in ('.xlsx', '.xlsm'):
            from openpyxl import load_workbook
            wb = load_workbook(io.BytesIO(chemin.read_bytes()), read_only=True, data_only=True)
            pages = []
            for ws in wb.worksheets:
                lignes = []
                for i, row in enumerate(ws.iter_rows(values_only=True)):
                    if i > 5000:
                        break
                    vals = [re.sub(r'\s+', ' ', str(v)).strip() for v in row[:40] if v is not None and str(v).strip()]
                    if vals:
                        lignes.append(' | '.join(vals))
                pages.append('\n'.join(lignes))
            wb.close()
            return pages
        if ext == '.xls':   # Excel 97-2003 (questions-réponses, anciens cadres de prix)
            import xlrd
            wb = xlrd.open_workbook(file_contents=chemin.read_bytes())
            pages = []
            for sh in wb.sheets():
                lignes = []
                for i in range(min(sh.nrows, 5000)):
                    vals = [re.sub(r'\s+', ' ', str(v)).strip() for v in sh.row_values(i)[:40] if str(v).strip()]
                    vals = [v[:-2] if re.fullmatch(r'\d+\.0', v) else v for v in vals]
                    if vals:
                        lignes.append(' | '.join(vals))
                pages.append('\n'.join(lignes))
            return pages
        if ext in ('.doc', '.rtf'):
            return _doc_ancien(chemin)
        if ext in ('.txt', '.md', '.csv'):
            return [chemin.read_bytes()[:5_000_000].decode('utf-8', 'replace')]
    except Exception:
        return []
    return []


class Lecteur:
    """Lecture des pièces avec cache disque : le texte d'un fichier ne change pas (clé = SHA-256)."""

    def __init__(self, cache_dir: Path | None = None):
        self.cache_dir = cache_dir
        if cache_dir:
            cache_dir.mkdir(parents=True, exist_ok=True)

    def pages(self, doc: dict) -> list[str]:
        cle = doc.get('sha256')
        f = self.cache_dir / f'{cle}.json' if (self.cache_dir and cle) else None
        if f and f.exists():
            try:
                return json.loads(f.read_text('utf-8'))
            except ValueError:
                pass
        pages = pages_texte(chemin_fichier(doc), doc['filename'])
        if f:
            f.write_text(json.dumps(pages, ensure_ascii=False), 'utf-8')
        return pages

# --------------------------------------------------------------------------- recherche sourcée


class Corpus:
    """Textes normalisés par pièce et par page, avec recherche sourcée."""

    def __init__(self):
        self.docs: list[dict] = []

    def ajouter(self, relpath, type_, lot, pages):
        self.docs.append({'relpath': relpath, 'type': type_, 'lot': lot,
                          'pages': [re.sub(r'(?:\s*\.){5,}\s*\d{0,3}', ' ', norm(re.sub(r'(?m)^[ \t]*[☐□❑][^\n]*$', ' ', p or '')))
                                    for p in pages]})

    def de_type(self, *types):
        return [d for t in types for d in self.docs if d['type'] == t]

    def chercher(self, motif, types, flags=re.I, groupe=1):
        """Première occurrence d'un motif dans les pièces des types donnés, dans l'ordre donné.
        Renvoie (valeur, fichier, page, extrait, match) ou None."""
        for d in self.de_type(*types):
            for i, page in enumerate(d['pages'], 1):
                m = re.search(motif, page, flags)
                if m:
                    val = m.group(groupe) if groupe is not None and groupe <= len(m.groups()) else m.group(0)
                    val = val.strip() if isinstance(val, str) else val
                    return val, d['relpath'], i, extrait_autour(page, m.start(), m.end()), m
        return None

# --------------------------------------------------------------------------- questions-réponses


RE_QR_ENTETE = re.compile(r'(?:^|\n)[ \t]*(\d{2}/\d{2}/\d{2,4})[ \t]*\n\s*(?:(\d{2}/\d{2}/\d{2,4})[ \t]*\n\s*)?(\d{1,3})[ \t]*\n')


def _date_qr(s):
    if not s:
        return None
    j, m, a = s.split('/')
    a = int(a) + 2000 if len(a) == 2 else int(a)
    try:
        return date(a, int(m), int(j)).isoformat()
    except ValueError:
        return None


def parser_qr(pages: list[str], relpath: str) -> list[dict]:
    """Découpe un fichier de questions-réponses en questions numérotées."""
    items = []
    if relpath.lower().endswith(('.xlsx', '.xlsm', '.xls')):
        # Registre « Questions | Réponses » exporté des plateformes (PLACE…) : une ligne par question, numérotée dans l'ordre
        for p, page in enumerate(pages, 1):
            lignes = page.split('\n')
            k0 = next((j for j, l in enumerate(lignes)
                       if re.fullmatch(r'\s*questions?\s*\|\s*r[ée]ponses?\s*', l, re.I)), None)
            if k0 is None:
                continue
            n = 0
            for ligne in lignes[k0 + 1:]:
                cells = [c.strip() for c in ligne.split(' | ')]
                if len(cells) < 2 or len(cells[0]) < 5:
                    continue
                n += 1
                items.append({'num': n, 'date_question': None, 'date_reponse': None, 'question': norm(cells[0]),
                              'reponse': norm(' '.join(cells[1:])), 'texte': norm(cells[0] + ' ' + ' '.join(cells[1:])),
                              'source': relpath, 'page': p})
        if items:
            return items
        for p, page in enumerate(pages, 1):
            for ligne in page.split('\n'):
                cells = [c.strip() for c in ligne.split(' | ')]
                if len(cells) < 3 or not re.match(r'\d{4}-\d{2}-\d{2}', cells[0]):
                    continue
                k, date_r = 1, None
                if re.match(r'\d{4}-\d{2}-\d{2}', cells[1]):
                    date_r, k = cells[1][:10], 2
                if k < len(cells) and cells[k].isdigit():
                    q = cells[k + 1] if k + 1 < len(cells) else ''
                    r = ' '.join(cells[k + 2:])
                    items.append({'num': int(cells[k]), 'date_question': cells[0][:10], 'date_reponse': date_r,
                                  'question': norm(q), 'reponse': norm(r), 'texte': norm(q + ' ' + r),
                                  'source': relpath, 'page': p})
        return items
    for p, page in enumerate(pages, 1):
        heads = list(RE_QR_ENTETE.finditer(page))
        for k, m in enumerate(heads):
            fin = heads[k + 1].start() if k + 1 < len(heads) else len(page)
            num = int(m.group(3))
            if num > 500:
                continue
            items.append({'num': num, 'date_question': _date_qr(m.group(1)), 'date_reponse': _date_qr(m.group(2)),
                          'question': None, 'reponse': None, 'texte': norm(page[m.end():fin]),
                          'source': relpath, 'page': p})
    return items


def fusionner_qr(listes: list[list[dict]]) -> list[dict]:
    """Les Q/R sont souvent publiées en cumulatif (le dernier PDF reprend les précédents).
    Par numéro : version tableur d'abord (questions et réponses en colonnes distinctes) ;
    sinon la version PDF la plus courte parmi celles qui ont du contenu, car une version
    plus longue a souvent « avalé » la question voisine lors du découpage du tableau."""
    versions = {}
    for liste in listes:
        for it in liste:
            versions.setdefault(it['num'], []).append(it)
    out = []
    for num in sorted(versions):
        vs = versions[num]
        tab = [v for v in vs if v.get('question') is not None]
        if tab:
            choix = dict(tab[0], decoupage='tableur')
        else:
            pleins = [v for v in vs if len(v['texte']) >= 15]
            choix = dict(min(pleins, key=lambda v: len(v['texte'])) if pleins else max(vs, key=lambda v: len(v['texte'])),
                         decoupage='approximatif (PDF) : vérifier dans la source')
        out.append(choix)
    return out


_FIN_COUPEE = re.compile(r"[\s(:,–-]*(?:\(?\s*(?:crit[èe]re|sous[- ]crit[èe]re)?\s*(?:pond[ée]r[ée]e?|not[ée]e?|[ée]valu[ée]e?)\s*(?:[àa]|sur)?\s*\(?)?\s*$", re.I)


def _libelle_propre(t) -> str:
    t = str(t or '').strip()
    k = t.rfind('(')
    if k > 0 and ')' not in t[k:]:          # parenthèse ouverte jamais fermée : « Prix (critère pondéré à »
        t = t[:k]
    return _FIN_COUPEE.sub('', t).strip(' :(-–') or t


def nettoyer_criteres(criteres: list[dict]) -> list[dict]:
    """Un critère par code (le premier lu), un sous-critère par code ; libellés sans fin coupée
    (« Prix (critère pondéré à » -> « Prix »). Un même tableau lu deux fois (paragraphes et tableau) ne donne plus de doublons."""
    out, par_code = [], {}
    for c in criteres or []:
        cle = str(c.get('code'))
        if cle not in par_code:
            par_code[cle] = {**c, 'libelle': _libelle_propre(c.get('libelle')), 'sous_criteres': []}
            out.append(par_code[cle])
        parent = par_code[cle]
        for sc in c.get('sous_criteres') or []:
            if not any(str(x.get('code')) == str(sc.get('code')) for x in parent['sous_criteres']):
                parent['sous_criteres'].append({**sc, 'libelle': _libelle_propre(sc.get('libelle'))})
    return out


def lots_cites(texte: str) -> list[str]:
    s = sans_accents(texte).lower()
    lots = set()
    for m in re.finditer(r'macro[ -]?lot\s*(\d+(?:\.\d+)?)', s):
        lots.add('ML' + m.group(1))
    for m in re.finditer(r'(?<!macro )(?<!macro-)\blot\s*(\d+(?:\.\d+)?)', s):
        lots.add(m.group(1))
    return sorted(lots)

# --------------------------------------------------------------------------- analyse


def analyser(documents: list[dict], cache_dir: Path | None = None, lots_retenus: list[str] | None = None,
             corrections: dict | None = None, consultation: str = '') -> dict:
    """documents : lignes de la table `documents` (id, relpath, filename, storepath, size, sha256)."""
    lecteur = Lecteur(cache_dir)
    corpus = Corpus()
    inventaire, alertes = [], []
    vus_sha = {}
    # macOS fournit des noms en Unicode décomposé (NFD) : on uniformise pour que « é » soit toujours le même caractère.
    documents = [dict(d, relpath=unicodedata.normalize('NFC', d['relpath']),
                      filename=unicodedata.normalize('NFC', d.get('filename') or Path(d['relpath']).name)) for d in documents]

    for d in documents:
        t = classer(d['relpath'])
        e = {'id': d.get('id'), 'relpath': d['relpath'], 'type': t, 'type_libelle': TYPES[t][1],
             'lot': detecter_lot(d['relpath']), 'taille': d.get('size'), 'lu': False}
        c = (corrections or {}).get(d['relpath'])
        if c:   # correction faite à la main dans « Pièces du DCE » : elle prime sur le classement automatique
            if c.get('type') in TYPES:
                e['type'], e['type_libelle'] = c['type'], TYPES[c['type']][1]
            if c.get('lot') is not None:
                e['lot'] = c['lot'] or None
                e['lot_force'] = True
            e['corrige'] = True
        inventaire.append(e)
        if d.get('size') == 0:
            alertes.append({'categorie': 'Complétude DCE', 'priorite': 'haute', 'titre': 'Fichier vide dans le DCE',
                            'detail': f"{d['relpath']} fait 0 octet : demander la pièce à l'acheteur.",
                            'source': d['relpath'], 'page': None})
        if d.get('sha256') and d.get('size'):
            if d['sha256'] in vus_sha:
                e['doublon_de'] = vus_sha[d['sha256']]
            else:
                vus_sha[d['sha256']] = d['relpath']

    # Anciennes versions : même pièce (même type, même nom de base), rang plus faible qu'une autre
    familles = {}
    ignores = {m for m in re.split(r'[^a-z0-9]+', sans_accents(consultation).lower()) if len(m) >= 3 and not m.isdigit()}
    for e in inventaire:
        if e['type'] != 'IGNORE' and not e.get('doublon_de'):
            base, rang = cle_version(e['relpath'], ignores)
            if base:
                familles.setdefault((e['type'], base, e['lot'], Path(e['relpath']).suffix.lower()), []).append((rang, e))
    for membres in familles.values():
        if len(membres) > 1 and len({r for r, _ in membres}) > 1:
            haut = max(r for r, _ in membres)
            recente = next(e for r, e in membres if r == haut)
            for r, e in membres:
                if r < haut:
                    e['ancienne_version'] = recente['relpath']

    # Lecture dans l'ordre de priorité ; plans, archives et diagnostics ne servent pas à la fiche.
    def version(chemin):
        m = re.search(r'(?:(?<![a-z])v|version\s*|(?<![a-z])ind(?:ice)?\s*)(\d+)(?!\d)', sans_accents(chemin).lower())
        return int(m.group(1)) if m else 0
    # Une pièce remplacée par un additif ou une nouvelle version est lue après sa remplaçante : la valeur récente l'emporte.
    ordre = sorted(range(len(documents)), key=lambda i: (TYPES[inventaire[i]['type']][0], bool(inventaire[i].get('ancienne_version')),
                                                         -version(documents[i]['relpath']), documents[i]['relpath']))
    pages_par_doc, scans = {}, []
    for i in ordre:
        e, d = inventaire[i], documents[i]
        if e['type'] in NON_LUS or e.get('doublon_de') or Path(d['filename']).suffix.lower() not in TEXTE_LISIBLE:
            continue
        pages = lecteur.pages(d)
        pages_par_doc[i] = pages
        e['lu'], e['pages'] = True, len(pages)
        if d.get('size') and pages is not None and not any(p.strip() for p in pages):
            scans.append(d['relpath'])
        corpus.ajouter(d['relpath'], e['type'], e['lot'], pages)

    ecartes = [e['relpath'] for e in inventaire if e['type'] == 'REPONSE_SIE']
    if ecartes:
        alertes.append({'categorie': 'Lecture', 'priorite': 'haute',
                        'titre': f"{len(ecartes)} fichier(s) de réponse de l'entreprise écarté(s) du DCE",
                        'detail': "Candidature, offre ou pièces financières importées avec le DCE (ex. " + ', '.join(x.rsplit('/', 1)[-1] for x in ecartes[:3])
                                  + "). Elles ne sont ni lues ni envoyées à l'IA. Les retirer de la consultation si elles ne doivent pas être sur ce serveur.",
                        'source': ecartes[0], 'page': None})
    if scans:
        noms = [s_.rsplit('/', 1)[-1] for s_ in scans]
        alertes.append({'categorie': 'Lecture', 'priorite': 'moyenne',
                        'titre': f"{len(scans)} pièce(s) sans texte lisible (scans)" if len(scans) > 1 else 'Pièce sans texte lisible (scan ?)',
                        'detail': 'Aucune couche texte : lecture humaine nécessaire. ' + ' ; '.join(noms[:6]) + (' …' if len(noms) > 6 else ''),
                        'source': scans[0], 'page': None})

    fiche = {}
    RC, PROC = ['RC'], ['RC', 'CCAP']

    # --- Identification
    r = corpus.chercher(r'Consultation\s*n[°o]\s*:?\s*([A-Z0-9][A-Z0-9._/-]*\d[A-Z0-9._/-]*)', PROC)
    if not r:
        r = (corpus.chercher(r"N[°o]\s*(?:de )?(?:dossier(?: d'affaires?)?|march[ée]|consultation|proc[ée]dure)\s*:\s*([A-Z0-9][A-Z0-9._/-]{3,30})", RC)
             or corpus.chercher(r"r[ée]f[ée]rence (?:de la consultation|du march[ée]|de l'avis)\s*(?:est|:)\s*:?\s*([A-Z0-9][A-Z0-9._/-]{2,30})", PROC))
    if not r:
        r = corpus.chercher(r'\b([A-Z]{1,5}\d{2}[-_]\d{2,5})\b', RC, flags=0)
    fiche['reference'] = champ(*r[:4]) if r else champ(None)

    r = (corpus.chercher(r'prestations suivantes\s*:\s*(.{10,300}?)\s*(?:■|[ÉE]l[ée]ments cl[ée]|$)', RC)
         or corpus.chercher(r'Objet du (?:contrat|march[ée])\s*:\s*(.{10,250}?)\s*(?:Type de|■|N[°o]\s|CPV|Pouvoir adjudicateur|Acheteur|Date limite|Lieu d|$)', PROC)
         or corpus.chercher(r'(?:consultation|march[ée]s?|accord-cadre) (?:a|ont) pour objet\s*:?\s*(.{10,300}?)(?:\.\s|;\s|\s(?:LOT|Lot)\s*\d|$)', PROC)
         or corpus.chercher(r"pr[ée]sente? (?:r[èe]glement de (?:la )?consultation|consultation|march[ée]) (?:concerne|porte sur)\s+(.{10,250}?)(?:\.\s|\s\(|$)", RC))
    if r:
        r = (_casse(r[0])[0].upper() + _casse(r[0])[1:],) + tuple(r[1:])
    fiche['objet'] = champ(*r[:4]) if r else champ(None)

    r = corpus.chercher(r'Acheteur\s*:\s*(.{5,220}?)\s*(?:T[ée]l[ée]phone|La personne|■)', RC)
    if not r:
        r = corpus.chercher(r"(?:pouvoir adjudicateur|acheteur public|nom (?:et adresse )?de l'acheteur)\s*:\s*(.{5,120}?)\s*(?:Adresse|T[ée]l|■|•|$)", RC)
    if not r:
        # Registre de la plateforme : « Entité d'Achat : OSS / ACOSS / ACOSS ETABLISSEMENT PUBLIC - AGENCE CENTRALE … »
        r = corpus.chercher(r"Entit[ée] d'achat\s*:\s*([^\n]{3,200}?)\s*(?=Type d|Intitul|Objet|R[ée]f[ée]rence|Lieu|Date|\n|$)", ['QR', 'RC'])
        if r:
            v = re.sub(r'\s*[ÉE]TABLISSEMENT PUBLIC\s*', ' ', r[0].split(' / ')[-1], flags=re.I).strip()
            m = re.match(r'([A-Z]{2,10})\s*[-–]?\s+(?:[-–]\s*)?(.{8,})$', v)
            r = ((f'{m.group(1)} ({_casse(m.group(2).strip(" -–"))})' if m else _casse(v)),) + tuple(r[1:])
    if not r:
        # « La Caisse d'Assurance Vieillesse des Pharmaciens (CAVP) est propriétaire / maître d'ouvrage … »
        r = corpus.chercher(r"\b(?:La|Le|L['’])\s*([A-ZÀ-Ý][\w'’À-ÿ\s-]{5,90}?)\s*\(([A-Z]{2,10})\)\s*,?\s*"
                            r"(?:est (?:propri[ée]taire|le pouvoir adjudicateur|l'acheteur|(?:le |la )?ma[iî]tre d)|ma[iî]tre d'ouvrage)",
                            ['RC', 'CCAP', 'CCTC', 'CCTP', 'NOTICE', 'AUTRE'], flags=0, groupe=None)
        if r:
            nom = re.sub(r'\s+', ' ', r[4].group(1)).strip()
            r = (f"{nom} ({r[4].group(2)})",) + tuple(r[1:4])
    if not r:
        # Cartouche des plans : « Maîtrise d'ouvrage  CAVP (Caisse d'Assurance Vieillesse des Pharmaciens) »
        r = corpus.chercher(r"Ma[iî]trise d'ouvrage\s*\n\s*([A-Z]{2,10})\s*\(([^)]{5,90})\)", ['RC', 'CCAP', 'CCTP', 'NOTICE', 'AUTRE', 'PLAN'], groupe=None)
        if r:
            nom = re.sub(r'\s+', ' ', r[4].group(2)).strip()
            r = (f"{nom} ({r[4].group(1)})",) + tuple(r[1:4])
    if not r:
        r = corpus.chercher(r"((?:Minist[èe]re|Commune|Ville|Mairie|D[ée]partement(?= d[eu]s? | de l)|Conseil (?:d[ée]partemental|r[ée]gional)|R[ée]gion|"
                            r"Universit[ée]|Centre hospitalier|CHU|Communaut[ée] (?:de communes|d'agglom[ée]ration)|M[ée]tropole|"
                            r"Office public de l'habitat|[ÉE]tablissement public) (?:de la |de l'|des |du |de |d')?[A-ZÀ-Ý][\w'À-ÿ-]+"
                            r"(?: (?:de la |de l'|des |du |de |d'|et )?[A-ZÀ-Ý][\w'À-ÿ-]+){0,4})", RC, flags=0)
    if r:
        v = re.sub(r'\s*Activit[ée]\s*:.*?(?=\s*Adresse\s*:|$)', '', r[0])
        r = (re.sub(r'\s*Adresse\s*:\s*', ', ', v).strip(' ,'),) + tuple(r[1:])
    fiche['acheteur'] = champ(r[0], *r[1:4]) if r else champ(None)

    r = corpus.chercher(r'en charge du dossier est\s*:\s*(.{3,120}?)\s*(?:■|Description|$)', RC)
    tel = corpus.chercher(r'T[ée]l[ée]phone\s*:\s*(\+?[\d .()]{9,20}\d)', RC)
    if not r:
        r = corpus.chercher(r'(?:contact|renseignements?|correspondant)[^@]{0,160}?([\w.+-]+@[\w-]+(?:\.[\w-]+)+)', RC)
    fiche['contact'] = champ(r[0] + (f' — {tel[0]}' if tel else ''), *r[1:4]) if r else champ(None)

    r = corpus.chercher(r"(Appel d'offres (?:ouvert|restreint)|Proc[ée]dure adapt[ée]e|MAPA|Proc[ée]dure avec n[ée]gociation|"
                        r"Dialogue comp[ée]titif|March[ée] n[ée]goci[ée])", PROC)
    fiche['procedure'] = champ(_casse(r[0]), *r[1:4]) if r else champ(None)

    # --- Date limite : RC, puis modifications éventuelles par les questions-réponses
    date_rc = None
    r = corpus.chercher(r'limite de (?:remise|r[ée]ception).{0,400}?(\d{1,2})\s*/\s*(\d{1,2})\s*/\s*(\d{4})\s*'
                        r'(?:à|a)\s*(\d{1,2})\s*(?:h|heures)\s*(\d{2})?', RC, groupe=None)
    if r:
        m = r[4]
        d0 = _date_fr(m.group(1), m.group(2), m.group(3))
        if d0:
            date_rc = {'valeur': f"{d0.strftime('%d/%m/%Y')} à {int(m.group(4))}h{m.group(5) or '00'}",
                       'iso': f"{d0.isoformat()}T{int(m.group(4)):02d}:{m.group(5) or '00'}",
                       'source': r[1], 'page': r[2], 'extrait': r[3]}

    if not date_rc:
        r = corpus.chercher(r"limites? de (?:remise|r[ée]ception|d[ée]p[ôo]t)(?:(?!question)[^0-9]){0,160}?(?:(?:lundi|mardi|mercredi|jeudi|vendredi|samedi|dimanche)\s+)?"
                            r"(\d{1,2})(?:er)?\s+(janvier|f[ée]vrier|mars|avril|mai|juin|juillet|ao[uû]t|septembre|octobre|novembre|d[ée]cembre)\s+(\d{4})"
                            r"\s*(?:à|a|,|-|–|—)?\s*(\d{1,2})\s*(?:h|heures|:)\s*(\d{2})?", RC, groupe=None)
        if r:
            m = r[4]
            d0 = _date_fr(m.group(1), m.group(2), m.group(3))
            heure, minutes = int(m.group(4)), m.group(5) or '00'
            page_txt = next(dd['pages'][r[2] - 1] for dd in corpus.docs if dd['relpath'] == r[1])
            m2 = re.match(r"[^0-9]{0,60}?(\d{1,2})(?:er)?\s+(janvier|f[ée]vrier|mars|avril|mai|juin|juillet|ao[uû]t|septembre|octobre|novembre|d[ée]cembre)"
                          r"\s+(\d{4})\s*(?:à|a|,|-|–|—)?\s*(\d{1,2})\s*(?:h|heures|:)\s*(\d{2})?", page_txt[m.end():m.end() + 160], re.I)
            d2 = _date_fr(m2.group(1), m2.group(2), m2.group(3)) if m2 else None
            if d0 and d2 and d2 > d0:
                alertes.append({'categorie': 'Administratif', 'priorite': 'haute', 'titre': 'Deux dates limites dans le RC',
                                'detail': f"Le RC mentionne le {d0.strftime('%d/%m/%Y')} puis le {d2.strftime('%d/%m/%Y')} : la date la plus tardive "
                                          "est retenue (report probable, l'ancienne date est sans doute barrée). Vérifier dans le RC.",
                                'source': r[1], 'page': r[2]})
                d0, heure, minutes = d2, int(m2.group(4)), m2.group(5) or '00'
            if d0:
                date_rc = {'valeur': f"{d0.strftime('%d/%m/%Y')} à {heure}h{minutes}",
                           'iso': f"{d0.isoformat()}T{heure:02d}:{minutes}",
                           'source': r[1], 'page': r[2], 'extrait': r[3]}

    MOIS_RE = r'(janvier|f[ée]vrier|mars|avril|mai|juin|juillet|ao[uû]t|septembre|octobre|novembre|d[ée]cembre)'
    DATE_RE = r'(\d{1,2})(?:er)?\s+' + MOIS_RE + r'\s+(\d{4})\s*(?:à|a|,|-|–|—)?\s*(\d{1,2})\s*(?:h|heures|:)\s*(\d{2})?'
    par_lot = []
    for d in corpus.de_type('RC'):
        for i, page in enumerate(d['pages'], 1):
            for m in re.finditer(r'limites? de (?:remise|r[ée]ception|d[ée]p[ôo]t) des (?:candidatures et (?:des )?)?offres pour les lots?\s*'
                                 r'([\d ,et]+?)\s*:\s*' + DATE_RE, page, re.I):
                d0 = _date_fr(m.group(2), m.group(3), m.group(4))
                if d0:
                    par_lot.append({'lots': re.findall(r'\d+', m.group(1)),
                                    'valeur': f"{d0.strftime('%d/%m/%Y')} à {int(m.group(5))}h{m.group(6) or '00'}",
                                    'iso': f"{d0.isoformat()}T{int(m.group(5)):02d}:{m.group(6) or '00'}",
                                    'source': d['relpath'], 'page': i, 'extrait': extrait_autour(page, m.start(), m.end())})
            if par_lot:
                break
        if par_lot:
            break
    if par_lot and not date_rc:
        cibles = [x for x in par_lot if lots_retenus and set(x['lots']) & {str(l).lstrip('0') for l in lots_retenus}] or par_lot
        premier = min(cibles, key=lambda x: x['iso'])
        date_rc = dict(premier)
        if len(par_lot) > 1:
            alertes.append({'categorie': 'Administratif', 'priorite': 'haute', 'titre': 'Dates limites différentes selon les lots',
                            'detail': ' ; '.join(f"lot(s) {', '.join(x['lots'])} : {x['valeur']}" for x in par_lot)
                                      + '. La date retenue par défaut est la plus proche : vérifier celle des lots visés.',
                            'source': premier['source'], 'page': premier['page']})

    listes = [parser_qr(pages_par_doc[i], documents[i]['relpath']) for i in ordre
              if i in pages_par_doc and inventaire[i]['type'] == 'QR']
    qr_items = fusionner_qr(listes)

    date_finale, historique = (dict(date_rc) if date_rc else None), []
    for q in qr_items:
        m = re.search(r"date limite de (?:remise|r[ée]ception) des (?:offres|plis)[^.]{0,40}?"
                      r"(?:prolong[ée]e|report[ée]e|modifi[ée]e|fix[ée]e)[^0-9]{0,30}?(\d{1,2})(?:er)?\s*"
                      r"(?:/\s*(\d{1,2})\s*/\s*(\d{4})|\s+([a-zéû]+)\s+(\d{4}))\s*(?:à|a)\s*(\d{1,2})\s*h\s*(\d{2})?",
                      q['texte'], re.I)
        if not m:
            continue
        d1 = _date_fr(m.group(1), m.group(2) or m.group(4), m.group(3) or m.group(5))
        if not d1:
            continue
        if date_finale:
            historique.append({'valeur': date_finale['valeur'], 'source': date_finale['source'],
                               'page': date_finale['page'], 'statut': 'remplacée'})
        date_finale = {'valeur': f"{d1.strftime('%d/%m/%Y')} à {int(m.group(6))}h{m.group(7) or '00'}",
                       'iso': f"{d1.isoformat()}T{int(m.group(6)):02d}:{m.group(7) or '00'}",
                       'source': q['source'], 'page': q['page'],
                       'extrait': extrait_autour(q['texte'], m.start(), m.end()), 'question': q['num']}
    if date_finale:
        fiche['date_limite'] = champ(date_finale['valeur'], date_finale['source'], date_finale['page'],
                                     date_finale['extrait'], iso=date_finale['iso'], historique=historique,
                                     par_lot=[{k: x[k] for k in ('lots', 'valeur', 'iso')} for x in par_lot])
        if historique:
            alertes.append({'categorie': 'Administratif', 'priorite': 'haute',
                            'titre': 'Date limite modifiée par les questions-réponses',
                            'detail': f"Le RC indique {historique[0]['valeur']} ; nouvelle date : {date_finale['valeur']} "
                                      f"(Q/R n°{date_finale.get('question')}).",
                            'source': date_finale['source'], 'page': date_finale['page']})
    else:
        fiche['date_limite'] = champ(None)

    r = corpus.chercher(r'(?:demandes?|questions?|renseignements)[^.]{0,220}?au plus tard\s*(\d{1,2})\s*jours?\s*(?:calendaires\s*|ouvr[ée]s\s*)?avant la date limite de (?:remise|r[ée]ception)', RC, groupe=None)
    if r and date_finale:
        dl = datetime.fromisoformat(date_finale['iso']).date() - timedelta(days=int(r[4].group(1)))
        fiche['date_limite_questions'] = champ(f"{dl.strftime('%d/%m/%Y')} ({r[4].group(1)} jours avant la remise)", *r[1:4])
    elif r:
        fiche['date_limite_questions'] = champ(f"{r[4].group(1)} jours avant la date limite de remise", *r[1:4])
    else:
        r = corpus.chercher(r'limite (?:de (?:d[ée]p[ôo]t|r[ée]ception|remise) )?des (?:questions|demandes de renseignements)[^:]{0,60}:\s*' + DATE_RE, RC, groupe=None)
        d1 = _date_fr(r[4].group(1), r[4].group(2), r[4].group(3)) if r else None
        fiche['date_limite_questions'] = (champ(f"{d1.strftime('%d/%m/%Y')} à {int(r[4].group(4))}h{r[4].group(5) or '00'}", *r[1:4])
                                          if d1 else champ(None))

    # --- Visite
    r = corpus.chercher(r'(doivent obligatoirement effectuer une visite|visite (?:pr[ée]alable )?(?:du site |des lieux |sur site )?(?:est )?(?:pr[ée]alable )?obligatoire)',
                        ['RC', 'CCAP', 'QR'], groupe=None)
    r_fac = corpus.chercher(r'visite (?:du site |des lieux )?(?:est )?(?:facultative|libre|non obligatoire)', PROC, groupe=None)
    visite = champ('oui', *r[1:4]) if r else (champ('non', *r_fac[1:4]) if r_fac else champ(None))
    creneaux, contacts, rdv = [], [], None
    for d in corpus.de_type('RC'):
        for page in d['pages']:
            for k in [m.start() for m in re.finditer('visite', page, re.I)]:
                zone = page[k:k + 1500]
                for m in re.finditer(r'(Lundi|Mardi|Mercredi|Jeudi|Vendredi|Samedi)\s+(\d{1,2})(?:er)?\s+([a-zéû]+)'
                                     r'(?:\s+(\d{4}))?\s+de\s+(\d{1,2}\s*h\s*\d{0,2})\s+à\s+(\d{1,2}\s*h\s*\d{0,2})', zone, re.I):
                    lib = f"{m.group(1)} {m.group(2)} {m.group(3)}{(' ' + m.group(4)) if m.group(4) else ''} de {m.group(5)} à {m.group(6)}"
                    if lib not in creneaux:
                        creneaux.append(lib)
                for m in re.finditer(r'[\w.+-]+@[\w-]+(?:\.[a-z]{2,})+', zone):
                    if m.group(0) not in contacts and creneaux:
                        contacts.append(m.group(0))
                for m in re.finditer(r'visite (?:est )?pr[ée]vue le\s+(\d{1,2}(?:er)?\s+[a-zéû]+(?:\s+\d{4})?\s*(?:à|a)\s*\d{1,2}\s*h\s*\d{0,2})', zone, re.I):
                    if m.group(1) not in creneaux:
                        creneaux.append(m.group(1))
                for m in re.finditer(r'[\w.+-]+@[\w-]+(?:\.[a-z]{2,})+', zone):
                    if m.group(0) not in contacts and creneaux:
                        contacts.append(m.group(0))
                mr = re.search(r'au plus tard\s*(\d+)\s*h(?:eures)?\s*avant', zone)
                if mr and not rdv:
                    rdv = f'Rendez-vous au plus tard {mr.group(1)} h avant'
            if creneaux:
                break
        if creneaux:
            break
    if not contacts:
        for d in corpus.de_type('RC'):
            for page in d['pages']:
                k = page.lower().find('personne à contacter')
                if k != -1:
                    contacts = re.findall(r'[\w.+-]+@[\w-]+(?:\.[a-z]{2,})+', page[k:k + 900])
                    break
    visite.update(creneaux=creneaux, contacts=contacts, rendez_vous=rdv,
                  attestation=any(e['type'] == 'ATTESTATION_VISITE' for e in inventaire)
                  or bool(corpus.chercher(r'attestation de visite', RC, groupe=None)))
    fiche['visite'] = visite
    if visite['valeur'] == 'oui':
        alertes.append({'categorie': 'Administratif', 'priorite': 'haute', 'titre': 'Visite obligatoire',
                        'detail': 'Visite du site obligatoire'
                                  + (f" ({len(creneaux)} créneaux : " + '; '.join(creneaux) + ')' if creneaux else '')
                                  + ('. ' + rdv if rdv else '')
                                  + ". Désigner un responsable et joindre l'attestation signée à l'offre.",
                        'source': visite['source'], 'page': visite['page']})

    # --- Clauses générales
    r = corpus.chercher(r'validit[ée] des offres est de\s*(\d+)\s*jours', PROC)
    if not r:
        r = corpus.chercher(r"(?:validit[ée] des offres est (?:fix[ée]e? )?(?:à|de)|notifi[ée]e? dans un d[ée]lai de)\s*(?:[a-zéû -]+\()?\s*(\d{1,3}\s*\)?\s*(?:jours|mois))", ['RC', 'CCAP', 'AE'])
        if r:
            r = (re.sub(r'\s*\)\s*', ' ', r[0]),) + tuple(r[1:])
    fiche['validite_offres'] = champ(r[0] if r and not r[0].isdigit() else (f'{r[0]} jours' if r else None), *(r[1:4] if r else ()))
    r = corpus.chercher(r"D[ée]lai\s*(?:d'ex[ée]cution)?\s*:?\s*(\d+\s*(?:mois|semaines|jours))", PROC)
    if not r:
        r = corpus.chercher(r"d[ée]lai (?:total |global )?d'ex[ée]cution[^.]{0,120}?(?:est fix[ée] [àa]|sera de|est de)\s*(\d+\s*(?:mois|semaines|jours(?: calendaires)?))", ['RC', 'CCAP', 'AE'])
    if not r:   # nombre écrit en lettres puis en chiffres : « fixé à vingt-quatre (24) mois »
        r = corpus.chercher(r"d[ée]lai (?:total |global )?d'ex[ée]cution[^.]{0,120}?(?:est fix[ée] [àa]|sera de|est de)\s*[a-zéèû -]{3,40}\(\s*(\d+)\s*\)\s*(mois|semaines|jours)", ['RC', 'CCAP', 'AE'], groupe=None)
        if r:
            m = r[4]
            r = (f'{m.group(1)} {m.group(2)}',) + tuple(r[1:])
    fiche['delai_execution'] = champ(*r[:4]) if r else champ(None)
    r1 = corpus.chercher(r'(prix (?:globaux et )?forfaitaires?|prix unitaires|prix mixtes)', PROC)
    r2 = corpus.chercher(r'\b(r[ée]visables?|actualisables?|fermes? et d[ée]finitifs?)\b', RC)
    fiche['forme_prix'] = (champ(r1[0][0].upper() + r1[0][1:] + (f', {r2[0].lower()}' if r2 else ''), *r1[1:4])
                           if r1 else champ(None))
    r = corpus.chercher(r'variantes?[^.]{0,80}?(ne sont pas autoris[ée]es|sont autoris[ée]es|sont interdites|non autoris[ée]es|'
                        r'sont admises|ne sont pas admises|n.est pas autoris[ée]e|est autoris[ée]e|n.est pas admise|est admise)', PROC)
    if not r:
        r = corpus.chercher(r"(ne sont pas autoris[ée]s? à pr[ée]senter (?:de |des )?(?:solutions? )?variantes?|sont autoris[ée]s? à pr[ée]senter (?:des )?variantes?)", PROC)
    fiche['variantes'] = (champ('Non autorisées' if re.search(r'pas|interdit|non', r[0]) or re.search(r"aucune variante", r[3] or '', re.I)
                                else 'Autorisées', *r[1:4])
                          if r else champ(None))

    r = (corpus.chercher(r"lieu d'ex[ée]cution des prestations est\s*:\s*(?:■\s*)?(.{5,140}?)\s*(?:■|Pi[èe]ces contractuelles|$)",
                         ['CCAP', 'RC'])
         or corpus.chercher(r"Lieu d'ex[ée]cution\s*:\s*(?:■\s*)?(.{5,140}?)\s*(?:■|$)", ['CCAP', 'RC']))
    fiche['lieu'] = champ(*r[:4]) if r else champ(None)

    # --- Intervenants
    stop = r"\s*(?=•|■|-\s|Ma[iî]tre d|Conducteur|Coordinat|Contr[ôo]leur|OPC\s*:|Les coordonn|$)"

    def plausible(v):
        # un nom d'intervenant commence par une majuscule et ne contient ni montant ni phrase de clause
        return bool(v) and v[0].isupper() and not re.search(r'€|\bHT\b|\bjours?\b|p[ée]nalit|\bsera\b|\bdevra\b|\bpeut\b', v)

    def titulaire(motif_role):
        for d in corpus.de_type('RC', 'CCAP'):
            for i, page in enumerate(d['pages'], 1):
                for m in re.finditer(motif_role, page, re.I):
                    zone = page[m.end():m.end() + 900]
                    t = re.search(r"titulaire (?:de (?:cette|la) mission )?est\s*:?\s*([A-Z][A-Z0-9&'.\- ]{1,48}?[A-Z0-9])(?=\s+\d|\s+[A-Z][a-z]|\s*$|,)", zone)
                    if t and not re.search(r'en cours', zone[:t.start() + 40], re.I):
                        return champ(t.group(1).strip(), d['relpath'], i, extrait_autour(page, m.start(), m.end() + t.end()))
        return champ(None)

    def intervenant(motif, role=None):
        res = corpus.chercher(motif + r"\s*:\s*(.{2,120}?)" + stop, PROC)
        if res and plausible(res[0]):
            return champ(*res[:4])
        return titulaire(role) if role else champ(None)

    fiche['moa'] = intervenant(r"Ma[iî]tre d'ouvrage")
    fiche['moe'] = intervenant(r"Ma[iî]tre d'(?:œ|oe)uvre", r"ma[iî]trise d'(?:œ|oe)uvre|ma[iî]tre d'(?:œ|oe)uvre")
    fiche['conducteur_operation'] = intervenant(r"Conducteur d'op[ée]ration")
    fiche['sps'] = intervenant(r'Coordinat(?:eur|ion) (?:SPS|S\.P\.S\.?)', r'coordinat(?:eur|ion|onnateur) (?:SPS|S\.P\.S|s[ée]curit[ée] et (?:de )?protection de la sant[ée])')
    fiche['controleur_technique'] = intervenant(r'Contr[ôo]leur technique', r'contr[ôo]le(?:ur)? technique')
    fiche['opc'] = intervenant(r'\bOPC', r'\bOPC\b|ordonnancement')
    fiche['ssi'] = intervenant(r'Coordinat(?:eur|ion) SSI', r'coordinat(?:eur|ion) (?:du )?(?:SSI|syst[èe]me de s[ée]curit[ée] incendie)')
    if fiche['moa']['statut'] == 'extrait':
        fiche['moa']['valeur'] = re.sub(r'\s*Adresse\s*:\s*', ', ', re.sub(r'\s*Activit[ée]\s*:.*?(?=\s*Adresse\s*:|$)', '', fiche['moa']['valeur'])).strip(' ,')
    if fiche['moa']['statut'] != 'extrait' and fiche['acheteur']['statut'] == 'extrait':
        fiche['moa'] = dict(fiche['acheteur'])
    arch = None
    if fiche['moe']['statut'] == 'extrait':
        m = re.search(r"([A-Z][\w&' -]{1,40}?Architectes?)", fiche['moe']['valeur'])
        if m:
            arch = champ(m.group(1).strip(), fiche['moe']['source'], fiche['moe']['page'], fiche['moe']['extrait'])
    if not arch:
        r = corpus.chercher(r'Architecte\s*:\s*(.{2,80}?)\s*(?:■|•|$)', PROC)
        arch = champ(*r[:4]) if r else champ(None)
    fiche['architecte'] = arch

    # --- Lots (tous, même ceux que SIE ne retiendra pas)
    lots, src_lots = [], None
    fin_lot = r"(?=\s+(?:Macro[- ]?lot|Lot\s*\d|\d{8}-\d|■|Justification)|\s*$)"
    for d in corpus.de_type('RC'):
        for i, page in enumerate(d['pages'], 1):
            for m in re.finditer(r"Macro[- ]?lot\s*(\d+)\s+(\d+\.\d+)\s+(R[ée]alisation.+?)" + fin_lot, page, re.I):
                lots.append({'numero': m.group(2), 'parent': 'ML' + m.group(1), 'intitule': m.group(3).strip(' .')})
            for m in re.finditer(r"(?<![Mm]acro )\bLot\s*(\d+)\s+\1\s+(R[ée]alisation.+?)" + fin_lot, page):
                lots.append({'numero': m.group(1), 'parent': None, 'intitule': m.group(2).strip(' .')})
            if lots:
                src_lots = (d['relpath'], i)
                break
        if lots:
            break
    if not lots:
        for d in corpus.de_type('RC'):
            for i, page in enumerate(d['pages'], 1):
                for m in re.finditer(r"\bLOT\s*n?[°o]?\s*0?(\d{1,2})\s*(?:[–:-]\s*)?([A-ZÀ-Ý][^;•■]{3,220}?)\s*(?=;|•|■|\.\s|\s+Nature et|\s+(?:Chacun|Chaque lot|Les candidats|Le pr[ée]sent|Il est|N[°o]\s)|\s+\d{4}-[A-Z]{1,4}-\d{1,3}\s*[–-]|\bLOT\s*n?[°o]?\s*\d|$)", page, re.I):
                    num, lib = m.group(1), re.sub(r'\s+\d+(?:\.\d+)+$', '', m.group(2).strip(' .,-–')).strip(' .,-–')
                    if not any(l['numero'] == num for l in lots):
                        lots.append({'numero': num, 'parent': None, 'intitule': _casse(lib)})
                if len(lots) >= 2:
                    src_lots = (d['relpath'], i)
                    break
                lots = []
            if lots:
                break
    if not lots:  # repli : un acte d'engagement par lot
        for e in inventaire:
            if e['type'] == 'AE' and e['lot'] and not any(l['numero'] == e['lot'] for l in lots):
                lots.append({'numero': e['lot'], 'parent': None, 'intitule': A_VERIFIER})
                src_lots = (e['relpath'], None)
    macro = {}
    for l in lots:
        if l['parent']:
            macro.setdefault(l['parent'], []).append(l)
    lots_fiche = [{'numero': k.replace('ML', 'Macro-lot '), 'code': k,
                   'intitule': ' / '.join(f"{s['numero']} {s['intitule']}" for s in macro[k]),
                   'sous_lots': macro[k], 'retenu': False} for k in sorted(macro)]
    lots_fiche += [{'numero': f"Lot {l['numero']}", 'code': l['numero'], 'intitule': l['intitule'],
                    'sous_lots': [], 'retenu': False} for l in lots if not l['parent']]
    simples = [l for l in lots if not l['parent'] and l.get('intitule') and l['intitule'] != A_VERIFIER]
    if len(simples) >= 2:
        for e in inventaire:
            if not e['lot'] and not e.get('lot_force') and e['type'] not in ('RC', 'CCAP', 'AE', 'QR', 'FORMULAIRE', 'RC_ANNEXE', 'PGC', 'ATTESTATION_VISITE'):
                e['lot'] = lot_par_corps_etat(e['relpath'], simples)
                e['lot_deduit'] = bool(e['lot'])
    fiche['lots'] = {'valeur': lots_fiche, 'statut': 'extrait' if lots_fiche else 'a_verifier',
                     'source': src_lots[0] if src_lots else None, 'page': src_lots[1] if src_lots else None}
    r = corpus.chercher(r"(aucune offre ne pourra [^.]{0,160}?sous-lots?[^.]*\.)", RC)
    if r:
        alertes.append({'categorie': 'Administratif', 'priorite': 'haute', 'titre': "Règle d'allotissement",
                        'detail': r[0], 'source': r[1], 'page': r[2]})

    # --- Critères : cadre de réponse (en points) en priorité, sinon RC (en %)
    criteres = []
    for d in corpus.de_type('CRT'):
        for i, page in enumerate(d['pages'], 1):
            for m in re.finditer(r'CRIT[ÈE]RE\s*(\d)\s*[–-]\s*(.+?)\s*\((\d+)\s*points?\)', page, re.I):
                criteres.append({'code': m.group(1), 'libelle': m.group(2).strip().capitalize(), 'poids': int(m.group(3)),
                                 'unite': 'points', 'sous_criteres': [], 'source': d['relpath'], 'page': i})
            for m in re.finditer(r'Sous-crit[èe]re\s*(\d)\.(\d)\s*:\s*(.+?)\s*\((\d+)\s*points?\)', page, re.I):
                parent = next((c for c in criteres if c['code'] == m.group(1)), None)
                if parent:
                    parent['sous_criteres'].append({'code': f'{m.group(1)}.{m.group(2)}', 'libelle': m.group(3).strip(),
                                                    'poids': int(m.group(4))})
    if not criteres:
        for d in corpus.de_type('RC'):
            for i, page in enumerate(d['pages'], 1):
                for m in re.finditer(r'Crit[èe]re\s*(\d)\s*:\s*(.+?)\s*(\d{1,3})\s*%', page):
                    criteres.append({'code': m.group(1), 'libelle': m.group(2).strip(), 'poids': int(m.group(3)),
                                     'unite': '%', 'sous_criteres': [], 'source': d['relpath'], 'page': i})
    if not criteres:
        for d in corpus.de_type('RC'):
            for i, page in enumerate(d['pages'], 1):
                k = re.search(r"crit[èe]res? (?:de jugement|d'attribution|ci-dessous|suivants|[ée]nonc[ée]s)|jugement des (?:candidatures et des )?offres", page, re.I)
                if not k:
                    continue
                zone = page[k.start():k.start() + 1800]
                items = [(re.sub(r'^[-–•o\s]+|\s*(?:appr[ée]ci[ée]e? au regard|ventil[ée]e? comme suit).*$', '', m.group(1)).strip(' :(-'), int(m.group(2)))
                         for m in re.finditer(r"([A-ZÉÈÀ][^%:()]{3,90}?)\s*(?:\(|:)\s*(\d{1,3})\s*%", zone)]
                arbre = []
                for lib, poids in items:
                    p_ = arbre[-1] if arbre else None
                    if p_ and not re.search(r'\bprix\b', p_['libelle'], re.I) and sum(x['poids'] for x in p_['sous_criteres']) + poids <= p_['poids']:
                        p_['sous_criteres'].append({'code': f"{p_['code']}.{len(p_['sous_criteres']) + 1}", 'libelle': lib, 'poids': poids})
                    else:
                        arbre.append({'code': str(len(arbre) + 1), 'libelle': lib, 'poids': poids, 'unite': '%',
                                      'sous_criteres': [], 'source': d['relpath'], 'page': i})
                if arbre and sum(x['poids'] for x in arbre) == 100:
                    criteres = arbre
                    break
            if criteres:
                break
    if not criteres:
        for d in corpus.de_type('RC'):
            for i, page in enumerate(d['pages'], 1):
                texte = page + ' ' + (d['pages'][i] if i < len(d['pages']) else '')
                parents = list(re.finditer(r"CRIT[ÈE]RE\s*(\d)\s*:\s*([^(]{3,80}?)\s*\(\s*(\d{1,3})\s*%", texte, re.I))
                if len(parents) < 2:
                    continue
                arbre = []
                for k, m in enumerate(parents):
                    zone = texte[m.end():parents[k + 1].start() if k + 1 < len(parents) else m.end() + 1500]
                    c = {'code': m.group(1), 'libelle': _casse(m.group(2).strip()), 'poids': int(m.group(3)), 'unite': '%',
                         'sous_criteres': [], 'source': d['relpath'], 'page': i}
                    total = 0
                    for x in re.finditer(r"Sous[- ]crit[èe]re\s*(\d)\s*:\s*(.{5,220}?)\s*(\d{1,3})\s*%", zone, re.I):
                        if total >= 100:
                            break                       # variante pour d'autres lots : on garde le premier jeu
                        lib = re.sub(r'\s*\([^)]*\)\s*$', '', x.group(2)).strip()
                        c['sous_criteres'].append({'code': f"{c['code']}.{x.group(1)}", 'libelle': lib, 'poids': int(x.group(3)),
                                                   'unite': '% du critère'})
                        total += int(x.group(3))
                    arbre.append(c)
                if sum(x['poids'] for x in arbre) == 100:
                    criteres = arbre
                    break
            if criteres:
                break
    if not criteres:
        for d in corpus.de_type('RC'):
            for i, page in enumerate(d['pages'], 1):
                k = re.search(r'pond[ée]ration', page, re.I)
                if not k:
                    continue
                suite = d['pages'][i] if i < len(d['pages']) else ''   # un tableau de critères peut déborder sur la page suivante
                zone = (page[k.end():] + ' ' + suite)[:5000]
                items = list(re.finditer(r'(?:^|\s)(\d)\s+([A-ZÉÈÀ][^%]{3,500}?)\s(\d{1,3})\s*%', zone))
                arbre = []
                for m in items:
                    if int(m.group(1)) != len(arbre) + 1:
                        continue
                    lib = re.split(r"\s(?:Le candidat|Incluant|Il |Elle |Cette |Ce crit|Les offres|Seront)", m.group(2))[0].strip(' .:-–')
                    arbre.append({'code': m.group(1), 'libelle': lib[:120], 'poids': int(m.group(3)), 'unite': '%',
                                  'sous_criteres': [], 'source': d['relpath'], 'page': i})
                if len(arbre) >= 2 and sum(x['poids'] for x in arbre) == 100:
                    criteres = arbre
                    break
            if criteres:
                break
    if not criteres:
        for d in corpus.de_type('RC'):
            for i, page in enumerate(d['pages'], 1):
                parents = list(re.finditer(r"(\d)\s*/\s*([^:/]{3,90}?)\s*:\s*crit[èe]re not[ée] sur\s*(\d{1,3})\s*points", page, re.I))
                if not parents:
                    continue
                arbre = []
                for k, m in enumerate(parents):
                    fin = parents[k + 1].start() if k + 1 < len(parents) else min(len(page), m.end() + 1500)
                    zone = page[m.end():fin]
                    subs = [(x.group(1).strip(' -–'), int(x.group(2))) for x in re.finditer(r"-\s*([^;–]{5,260}?)\s*[–-]\s*(\d{1,3})\s*points?", zone)]
                    c = {'code': m.group(1), 'libelle': m.group(2).strip(), 'poids': int(m.group(3)), 'unite': 'points',
                         'sous_criteres': [], 'source': d['relpath'], 'page': i}
                    if subs and sum(p_ for _, p_ in subs) == c['poids']:
                        c['sous_criteres'] = [{'code': f"{c['code']}.{j}", 'libelle': lib[:160], 'poids': p_} for j, (lib, p_) in enumerate(subs, 1)]
                    arbre.append(c)
                if sum(x['poids'] for x in arbre) == 100:
                    criteres = arbre
                    break
            if criteres:
                break
    criteres = nettoyer_criteres(criteres)
    fiche['criteres'] = {'valeur': criteres, 'statut': 'extrait' if criteres else 'a_verifier',
                         'source': criteres[0]['source'] if criteres else None, 'page': criteres[0]['page'] if criteres else None}

    crt = corpus.de_type('CRT')
    fiche['trame_memoire'] = (champ('Cadre de réponse imposé : ' + crt[0]['relpath'].rsplit('/', 1)[-1], crt[0]['relpath'], 1)
                              if crt else champ(None))
    r = corpus.chercher(r'(cadre de r[ée]ponse[^.]{0,250}?sous peine (?:de rejet|d.irr[ée]gularit[ée])[^.]*\.)', ['RC', 'CRT'])
    if r:
        alertes.append({'categorie': 'Administratif', 'priorite': 'haute', 'titre': 'Cadre de réponse obligatoire',
                        'detail': r[0], 'source': r[1], 'page': r[2]})

    r = corpus.chercher(r"m[ée]moire technique[^.]{0,120}?(?:maximum de|n'exc[ée]dera pas|ne (?:devra|doit) pas d[ée]passer|limit[ée] [àa])\s*(\d{1,3})\s*\*?\s*pages", ['RC', 'CRT'])
    fiche['memoire_pages'] = champ(f'{r[0]} pages maximum', *r[1:4]) if r else champ(None)
    if r:
        alertes.append({'categorie': 'Mémoire technique', 'priorite': 'moyenne', 'titre': f'Mémoire limité à {r[0]} pages',
                        'detail': r[3], 'source': r[1], 'page': r[2]})

    for d in corpus.de_type('RC'):
        for i, page in enumerate(d['pages'], 1):
            m = re.search(r"chiffre d'affaires (?:annuel )?(?:au moins|minimum|minimal)[^:]{0,60}:?\s*((?:-?\s*[\d  ]{3,}\s*(?:€|euros)\s*HT\s*pour le lot\s*\d+\s*[;:,.]?\s*){2,})", page, re.I)
            if m:
                seuils = re.findall(r'([\d  ]{3,})\s*(?:€|euros)\s*HT\s*pour le lot\s*(\d+)', m.group(1))
                alertes.append({'categorie': 'Administratif', 'priorite': 'haute', 'titre': "Chiffre d'affaires minimum exigé par lot",
                                'detail': ' ; '.join(f"lot {l} : {re.sub(r'[  ]', ' ', v).strip()} € HT" for v, l in seuils)
                                          + ' — candidature rejetée en dessous du seuil.',
                                'source': d['relpath'], 'page': i, 'lots': [l for _, l in seuils],
                                'seuils': {l: int(re.sub(r'\D', '', v)) for v, l in seuils}, 'pondere': False, 'cumul': False})
                break
    if not any(a['titre'].startswith("Chiffre d'affaires minimum") for a in alertes):
        for d in corpus.de_type('RC'):
            for i, page in enumerate(d['pages'], 1):
                texte = ' '.join(d['pages'][i - 1:i + 3])   # le tableau des seuils peut continuer sur les pages suivantes
                k = re.search(r"(?:capacit[ée] financi[èe]re|CA minimum|chiffres? d'affaires)[^.]{0,200}?(?:minimum|minimal|requis|sup[ée]rieure?)", texte, re.I)
                if not k:
                    continue
                seuils = re.findall(r"Lot\s*n?[°o]?\s*0?(\d{1,2})\s*:?\s*([\d  .]{3,}\d)\s*(?:€|euros)\s*H\.?\s*T", texte[k.start():k.start() + 20000], re.I)
                seuils = list(dict(seuils).items())     # un seuil par lot
                if len(seuils) >= 2:
                    pondere = bool(re.search(r"pond[ée]r", texte[k.start():k.start() + 9000], re.I))
                    # « Année n-1 : 50% - Année n-2 : 30% - Année n-3 : 20% »
                    poids = {int(n): int(v) for n, v in re.findall(r"ann[ée]e\s*n\s*-\s*([123])\s*:?\s*(\d{1,3})\s*%", texte[k.start():k.start() + 9000], re.I)}
                    cumul = bool(re.search(r"plusieurs lots[^.]{0,200}(?:cumul|total)", texte, re.I))
                    alertes.append({'categorie': 'Administratif', 'priorite': 'haute', 'titre': "Chiffre d'affaires minimum exigé par lot",
                                    'detail': ' ; '.join(f"lot {l} : {re.sub(r'[  .]', ' ', v).strip()} € HT" for l, v in seuils)
                                              + ((' — CA pondérés sur 3 exercices (' + ' / '.join(f"n-{n} : {poids[n]} %" for n in (1, 2, 3)) + ')')
                                                 if set(poids) == {1, 2, 3} else ' — CA pondérés sur 3 exercices' if pondere else '')
                                              + (' — seuils CUMULÉS si plusieurs lots' if cumul else '')
                                              + ' — candidature rejetée en dessous du seuil.',
                                    'source': d['relpath'], 'page': i, 'lots': [l for l, _ in seuils],
                                    'seuils': {l: int(re.sub(r'\D', '', v)) for l, v in seuils}, 'pondere': pondere, 'cumul': cumul,
                                    'ponderation': [poids[n] for n in (1, 2, 3)] if set(poids) == {1, 2, 3} else None})
        # Plusieurs pages peuvent amorcer le même tableau : on garde la lecture la plus complète
        ca = [x for x in alertes if x['titre'].startswith("Chiffre d'affaires minimum")]
        if len(ca) > 1:
            garde = max(ca, key=lambda x: (len(x.get('seuils') or {}), bool(x.get('ponderation'))))
            alertes[:] = [x for x in alertes if x is garde or x not in ca]
    r = corpus.chercher(r"(?:nombre maximal de lots(?: pouvant être attribués au même soumissionnaire)?(?: est fix[ée] à)?)\s*:?\s*(\d+)", RC)
    if r:
        alertes.append({'categorie': 'Administratif', 'priorite': 'moyenne', 'titre': f'Au plus {r[0]} lot(s) par candidat',
                        'detail': r[3], 'source': r[1], 'page': r[2]})

    # --- Pièces exigées (candidature / offre) repérées dans le RC
    PIECES = [
        ('candidature', 'DC1 (lettre de candidature) ou DUME', r'\bDC1\b'),
        ('candidature', 'DC2 (déclaration du candidat) ou DUME', r'\bDC2\b'),
        ('candidature', "Chiffre d'affaires des 3 derniers exercices", r"chiffre d'affaires"),
        ('candidature', 'Annexe au RC : capacités techniques et professionnelles', r'Annexe\s*\d+\s*au (?:RC|R[èe]glement)'),
        ('candidature', 'Certificats de qualifications professionnelles', r'(?:qualifications?|certifications?) professionnelles'),
        ('candidature', 'Certificats de qualité', r'certificats? de qualit[ée]'),
        ('offre', 'Attestation de visite signée', r'attestation de visite'),
        ('offre', 'Cadre de réponse technique', r'cadre de r[ée]ponse'),
        ('offre', 'DPGF', r'\bDPGF\b'),
        ('offre', "Acte d'engagement", r"acte d'engagement"),
        ('offre', "Planning d'exécution détaillé", r"planning d'ex[ée]cution|planning d[ée]taill[ée]"),
        ('offre', 'Mémoire technique', r'm[ée]moire (?:technique|m[ée]thodologique|justificatif)'),
        ('candidature', "Attestation sur l'honneur", r"attestation sur l.honneur"),
        ('candidature', "Attestations d'assurance", r"polices? d.assurances?|attestations? d.assurance|preuve d.une assurance"),
        ('candidature', 'Références de travaux similaires', r"r[ée]f[ée]rences de travaux|r[ée]f[ée]rences[^.]{0,60}similaires"),
        ('candidature', 'Moyens humains et techniques', r"moyens humains|effectifs moyens annuels"),
        ('candidature', 'Qualifications professionnelles (Qualibat, Qualifelec…)', r"QUALIBAT|QUALIFELEC"),
        ('offre', 'Extrait Kbis', r"K\s?-?bis"),
        ('offre', "Relevé d'identité bancaire", r"relev[ée] d.identit[ée] bancaire|\bRIB\b"),
    ]
    pieces = []
    for groupe, libelle, motif in PIECES:
        r = corpus.chercher(motif, RC, groupe=None)
        if not r:
            continue
        zones = [page[m.start():m.end() + 300].lower() for d in corpus.de_type('RC') for page in d['pages']
                 for m in re.finditer(motif, page, re.I)]
        pieces.append({'groupe': groupe, 'piece': libelle,
                       'obligatoire': not any('facultatif' in z[:len(libelle) + 25] for z in zones),
                       'eliminatoire': any(re.search(r'sous peine de rejet|sous peine d.irr', z) for z in zones),
                       'source': r[1], 'page': r[2], 'extrait': r[3]})
    fiche['pieces_exigees'] = {'valeur': pieces, 'statut': 'extrait' if pieces else 'a_verifier'}

    # --- Heures d'insertion (clause sociale)
    # Le tableau « élément du contrat / nombre d'heures » peut être restitué ligne par ligne (pdftotext)
    # ou colonne par colonne (PyMuPDF). On relève donc les libellés et les valeurs DANS L'ORDRE puis on les
    # apparie un à un ; si les deux listes n'ont pas la même longueur, on ne devine pas : « À vérifier ».
    heures = []
    for d in corpus.de_type('CCAP', 'RC'):
        for i, page in enumerate(d['pages'], 1):
            for k in [m.end() for m in re.finditer(r"nombre d'heures d'insertion", page, re.I)]:
                zone = re.split(r'■|Clause environnementale', page[k:k + 700])[0]
                motif_lib = r'((?:Macro[- ]?lot\s*\d+|Lot\s*\d+)(?:\s*\([^)]{0,40}\))?)'
                libelles = [m.group(1).strip() for m in re.finditer(motif_lib, zone, re.I)]
                reste = re.sub(motif_lib, ' | ', zone, flags=re.I)  # « Lot 3 600 heures » ne doit pas donner 3 600
                valeurs = [int(re.sub(r'\D', '', m.group(1))) for m in re.finditer(r'(\d{1,3}(?:[  ]\d{3})*)\s*heures', reste)]
                if libelles and len(libelles) == len(valeurs):
                    heures = [{'element': l, 'heures': v, 'source': d['relpath'], 'page': i} for l, v in zip(libelles, valeurs)]
                    break
            if heures:
                break
        if heures:
            break
    fiche['heures_insertion'] = {'valeur': heures, 'statut': 'extrait' if heures else 'a_verifier'}

    # --- Vigilances issues des questions-réponses
    vigilances = []
    for q in qr_items:
        t = q['texte']
        motifs = [lib for lib, motif in (
            ('DCE modifié', r'pi[èe]ces? ajout[ée]es? au DCE'),
            ('Exigence', r'exig[ée]e?s?\b|obligatoire'),
            ('Correction du DCE', r'coquille|erreur'),
            ('Prestation à prévoir', r'pr[ée]voir|à la charge|\bdoit\b|devra'),
            ('Délai', r'prolong|report'),
            ('Variante', r'variante'),
        ) if re.search(motif, t, re.I)]
        vigilances.append({'question': q['num'], 'texte': t[:700], 'lots': lots_cites(t), 'motifs': motifs,
                           'source': q['source'], 'page': q['page'], 'date_reponse': q.get('date_reponse')})
    if fiche['variantes']['valeur'] == 'Non autorisées':
        qv = [v for v in vigilances if 'Variante' in v['motifs']
              and re.search(r'variante[^.]{0,160}(peut|possible|admise|propos)', v['texte'], re.I)]
        if qv:
            alertes.append({'categorie': 'Administratif', 'priorite': 'haute', 'titre': 'Contradiction sur les variantes',
                            'detail': 'Le RC interdit les variantes, mais les Q/R n° ' + ', '.join(str(v['question']) for v in qv)
                                      + ' en évoquent sous conditions. Clarifier avant de chiffrer une variante.',
                            'source': qv[0]['source'], 'page': qv[0]['page']})
    for v in vigilances:
        if 'Exigence' in v['motifs'] and re.search(r'qualification', v['texte'], re.I):
            alertes.append({'categorie': 'Administratif', 'priorite': 'haute', 'titre': f"Qualification exigée (Q/R n°{v['question']})",
                            'detail': v['texte'][:400] + (f" — lots cités : {', '.join(v['lots'])}" if v['lots'] else ''),
                            'source': v['source'], 'page': v['page'], 'lots': v['lots']})
        if 'DCE modifié' in v['motifs']:
            alertes.append({'categorie': 'Complétude DCE', 'priorite': 'moyenne',
                            'titre': f"Pièces ajoutées au DCE (Q/R n°{v['question']})",
                            'detail': v['texte'][:300] + ' — vérifier que la version importée contient ces pièces.',
                            'source': v['source'], 'page': v['page']})
    if lots_retenus:
        cibles = set(lots_retenus)
        for v in vigilances:
            v['concerne_lot_retenu'] = bool(cibles & set(v['lots']))

    # --- RSE, insertion sociale et environnement : alerte dédiée (exigence du cahier des charges SIE)
    rse = clauses_rse(corpus, fiche)
    themes = sorted({x['theme'] for x in rse})
    if rse:
        ins = [x for x in rse if x['theme'] == 'Insertion sociale']
        crit = [x for x in rse if x.get('critere')]
        h = ', '.join(f"{x['element']} : {x['heures']} h" for x in fiche['heures_insertion']['valeur'])
        alertes.append({'categorie': 'RSE / insertion', 'priorite': 'haute' if ins or crit else 'moyenne',
                        'titre': 'Clauses RSE et d\'insertion à traiter : ' + ', '.join(themes).lower(),
                        'detail': ' ; '.join(filter(None, [
                            f"heures d'insertion exigées ({h})" if h else ("clause d'insertion sociale" if ins else ''),
                            ('critère noté : ' + ', '.join(f"{x['critere']} ({x['poids']})" for x in crit)) if crit else '',
                            f"{len(rse)} passage(s) repéré(s) : prévoir les engagements et justificatifs dans le mémoire"])),
                        'source': (ins or crit or rse)[0]['source'], 'page': (ins or crit or rse)[0]['page']})

    # Une même alerte peut naître de deux copies identiques d'une pièce : on n'en garde qu'une.
    uniques, deja = [], set()
    for a in alertes:
        cle = (a.get('titre'), a.get('detail'))
        if cle not in deja:
            deja.add(cle)
            uniques.append(a)
    alertes = uniques

    trouves = [k for k, v in fiche.items() if isinstance(v, dict) and v.get('statut') == 'extrait']
    manquants = [k for k, v in fiche.items() if isinstance(v, dict) and v.get('statut') == 'a_verifier']
    par_type = {}
    for e in inventaire:
        par_type[e['type']] = par_type.get(e['type'], 0) + 1
    return {
        'fiche': fiche,
        'questions_reponses': qr_items,
        'vigilances_qr': vigilances,
        'alertes': alertes,
        'clauses': clauses_contrat(corpus, lots_retenus),
        'regles_memoire': regles_memoire(corpus),
        'rse': rse,
        'contraintes': contraintes_chantier(corpus),
        'interfaces': interfaces_lots(corpus, fiche['lots']['valeur'], qr_items),
        'inventaire': inventaire,
        'synthese': {'documents': len(inventaire), 'documents_lus': sum(1 for e in inventaire if e.get('lu')),
                     'par_type': par_type, 'champs_extraits': trouves, 'champs_a_verifier': manquants,
                     'questions_reponses': len(qr_items), 'alertes': len(alertes),
                     'doublons': sum(1 for e in inventaire if e.get('doublon_de')),
                     'anciennes_versions': sum(1 for e in inventaire if e.get('ancienne_version')),
                     'fichiers_ignores': sum(1 for e in inventaire if e['type'] == 'IGNORE')},
        'avertissement': "Extraction par règles, sans IA. Chaque valeur porte sa source : la vérifier dans la pièce avant "
                         "de l'utiliser. Une valeur « À vérifier » n'a pas été trouvée et doit être saisie à la main.",
    }


# --- Clauses financières et pénalités du CCAP (contrat valant AE et CCAP compris) -----------------------------------------
_THEMES_CLAUSES = [
    ('penalites_retard', 'Pénalités de retard',
     r"p[ée]nalit[ée]s?(?: journali[èe]res?)?[^.]{0,120}?(?:retard|par jour|jour calendaire)",
     [(r"(\d[\d .]{0,9}\d|\d)\s*(?:€|euros?)\s*(?:HT\s*)?par jour", '{} € par jour'),
      (r"1\s*/\s*(\d{3,4})(?:[eè]me)?", '1/{} du montant par jour')]),
    ('plafond_penalites', 'Plafond des pénalités',
     r"(?:montant total des p[ée]nalit[ée]s|p[ée]nalit[ée]s[^.]{0,80}plafonn|plafond des p[ée]nalit)",
     [(r"(?:exc[ée]der|plafonn[ée]e?s? [àa]|limit[ée]e?s? [àa])\s*(\d{1,2}(?:[,.]\d)?)\s*%", '{} % du montant'),
      (r"(n'est pas plafonn|ne sont pas plafonn)", 'Non plafonnées')]),
    ('retenue_garantie', 'Retenue de garantie',
     r"retenue de garantie(?! et autres)[^.]{0,200}",
     [(r"(\d{1,2}(?:[,.]\d+)?)\s*%", '{} %'), (r"(pas de retenue|aucune retenue|n'est pas pr[ée]vu|sans objet)", 'Aucune')]),
    ('avance', 'Avance',
     r"\bavance\b(?! [–-] garantie)[^.]{0,220}",
     [(r"(?:taux[^.]{0,40}?|avance[^.]{0,60}?)(\d{1,2}(?:[,.]\d+)?)\s*%", '{} %'), (r"option ([AB]) (?:du|prévue)", 'Option {} du CCAG Travaux'),
      (r"(pas d'avance|aucune avance|n'est pas pr[ée]vu)", 'Aucune')]),
    ('variation_prix', 'Variation des prix',
     r"(?:prix (?:sont |seront |du march[ée] sont )?(?:fermes|r[ée]visables|actualisables)|variation des prix)[^.]{0,120}",
     [(r"\b(fermes? et actualisables?|r[ée]visables?|actualisables?|fermes?)\b", '{}')]),
    ('delai_paiement', 'Délai de paiement',
     r"d[ée]lai (?:global )?de paiement[^.]{0,120}",
     [(r"(\d{2})\s*jours", '{} jours')]),
    ('sous_traitance', 'Sous-traitance',
     r"sous-traitance[^.]{0,150}(?:interdite|autoris|admise|n'est pas|limit)",
     [(r"(interdite|n'est pas autoris[ée]e|limit[ée]e[^.]{0,40})", '{}'), (r"(autoris[ée]e|admise)", '{}')]),
    ('assurances', 'Assurances exigées',
     r"(?:assurance|attestation)[^.]{0,60}(?:d[ée]cennale|responsabilit[ée] civile)[^.]{0,120}",
     [(r"(d[ée]cennale)", 'Décennale et RC à justifier')]),
]


def _phrase(texte: str, debut: int, fin: int, maxi: int = 320) -> str:
    a = max(texte.rfind('. ', 0, debut), texte.rfind(' • ', 0, debut), texte.rfind('■', 0, debut), debut - 160)
    b = texte.find('. ', fin)
    b = len(texte) if b < 0 else b + 1
    return texte[a + 1:min(b, a + 1 + maxi)].strip(' .•■')


def clauses_contrat(corpus, lots_retenus: list | None = None) -> list:
    """Clauses financières et pénalités, lues dans le CCAP (ou le contrat valant AE et CCAP) : une ligne par thème, avec la phrase source."""
    docs = corpus.de_type('CCAP') + [d for d in corpus.de_type('AE') if re.search(r'valant', d['relpath'], re.I)]
    if lots_retenus:
        propres = [d for d in docs if str(d.get('lot') or '') in {str(l) for l in lots_retenus}]
        docs = propres + [d for d in docs if not d.get('lot')] + [d for d in docs if d not in propres and d.get('lot')]
    docs += corpus.de_type('RC')
    sortie = []
    for cle, titre, motif, valeurs in _THEMES_CLAUSES:
        trouve = None
        for d in docs:
            for i, page in enumerate(d['pages'], 1):
                for m in re.finditer(motif, page, re.I):
                    ph = _phrase(page, m.start(), m.end())
                    if len(re.findall(r'(?:^|\s)\d{1,2}(?:\.\d{1,2}){1,3}\.?\s+[A-ZÉÈ]', ph)) >= 2 or len(ph) < 45:
                        continue                                   # ligne de sommaire ou titre seul
                    zone = page[m.start():m.end() + 260]
                    val = next((gabarit.format(re.sub(r'\s+', ' ', v.group(1)).strip()) for r, gabarit in valeurs
                                for v in [re.search(r, zone, re.I)] if v), None)
                    if val or not trouve:
                        trouve = {'cle': cle, 'theme': titre, 'valeur': val, 'extrait': ph,
                                  'source': d['relpath'], 'page': i}
                    if val:
                        break
                if trouve and trouve['valeur']:
                    break
            if trouve and trouve['valeur']:
                break
        if trouve:
            if trouve['valeur']:
                trouve['valeur'] = trouve['valeur'][:1].upper() + trouve['valeur'][1:]
            sortie.append(trouve)
    # Autres pénalités chiffrées (absence en réunion, retard de documents, propreté…) : jusqu'à 8, sans doublon
    vues = {x['extrait'] for x in sortie}
    for d in docs:
        for i, page in enumerate(d['pages'], 1):
            for m in re.finditer(r"p[ée]nalit[ée](?: forfaitaire| journali[èe]re)?\s+(?:de|d'un montant de|fix[ée]e? [àa])\s+(\d[\d .]{0,9}\d|\d)\s*(?:€|euros?)(?:\s*HT)?(\s*(?:par|pour chaque)\s+[a-zé' ]{3,40})?", page, re.I):
                ph = _phrase(page, m.start(), m.end(), 240)
                if ph in vues or ph[:90] in vues or len(sortie) >= 16:
                    continue
                vues.update({ph, ph[:90]})
                sortie.append({'cle': 'autre_penalite', 'theme': 'Autre pénalité', 'valeur': re.sub(r'\s+(?:et|sauf|ou)$', '', re.sub(r'\s+', ' ', m.group(1)) + ' €' + (m.group(2) or '').rstrip()),
                               'extrait': ph, 'source': d['relpath'], 'page': i})
    return sortie


def regles_memoire(corpus) -> list:
    """Consignes de forme et de contenu du mémoire technique, lues dans le RC et le cadre de réponse."""
    regles, vues = [], set()
    motif = re.compile(r"\bm[ée]moire\b|cadre de r[ée]ponse|note m[ée]thodologique|offre technique", re.I)
    exigence = re.compile(r"\b(?:doit|doivent|devra|devront|comprendr|comporter|pr[ée]cise|indiquer|d[ée]tailler|pr[ée]senter|"
                          r"pages?|police|format A[34]|taille|recto|ne (?:pas )?d[ée]passer|n'exc[ée]d|obligatoire|sera not[ée])", re.I)
    for d in corpus.de_type('RC', 'CRT'):
        for i, page in enumerate(d['pages'], 1):
            for m in motif.finditer(page):
                ph = _phrase(page, m.start(), m.end(), 360)
                cle = re.sub(r'\W+', '', ph.lower())[:120]
                if len(ph) < 40 or cle in vues or not exigence.search(ph):
                    continue
                vues.add(cle)
                forme = bool(re.search(r"pages?|police|format|taille|recto|caract[èe]res|annexes?", ph, re.I))
                regles.append({'type': 'forme' if forme else 'contenu', 'texte': ph, 'source': d['relpath'], 'page': i})
                if len(regles) >= 14:
                    return regles
    return regles


def fiche_pour_interface(resultat: dict) -> dict:
    """Champs au format de la fiche de renseignement de l'interface (state.fiches[id])."""
    f = resultat['fiche']

    def v(k):
        c = f.get(k) or {}
        return c.get('valeur') if c.get('statut') == 'extrait' else ''

    visite = f.get('visite') or {}
    oui = lambda x: 'oui' if x else 'verifier'
    tri = 'oui' if visite.get('valeur') == 'oui' else ('non' if visite.get('valeur') == 'non' else 'verifier')
    sources = [f"{k} : {c['source'].rsplit('/', 1)[-1]}" + (f" p.{c['page']}" if c.get('page') else '')
               for k, c in f.items() if isinstance(c, dict) and c.get('statut') == 'extrait' and c.get('source')]
    return {
        'intitule': v('objet'), 'reference': v('reference'), 'objet': v('objet'), 'lieu': v('lieu'),
        'dateLimite': v('date_limite'), 'questions': v('date_limite_questions'),
        'visiteDate': '; '.join(visite.get('creneaux') or []),
        'acheteur': v('acheteur'), 'moe': v('moe'), 'architecte': v('architecte'), 'sps': v('sps'), 'ssi': v('ssi'),
        'visiteCondition': tri, 'visiteObligatoire': tri,
        'visiteRdv': oui(visite.get('rendez_vous')), 'ficheVisite': oui(visite.get('attestation')),
        'visiteContact': ', '.join(visite.get('contacts') or []), 'contact': v('contact'),
        'lots': [{'numero': l['numero'], 'intitule': l['intitule'], 'retenu': False}
                 for l in (f.get('lots') or {}).get('valeur') or []],
        'sources': '\n'.join(sources),
    }


def date_iso(valeur: str) -> str | None:
    """« 17/02/2026 à 14h00 », « 17/02/2026 14:00 » ou « 17/02/2026 » → « 2026-02-17T14:00 »."""
    m = re.search(r'(\d{1,2})\s*/\s*(\d{1,2})\s*/\s*(\d{4})(?:\D{0,6}(\d{1,2})\s*(?:h|:)\s*(\d{2})?)?', valeur or '')
    if not m:
        return None
    d = _date_fr(m.group(1), m.group(2), m.group(3))
    if not d:
        return None
    return f"{d.isoformat()}T{int(m.group(4) or 12):02d}:{m.group(5) or '00'}"


def appliquer_champs(resultat: dict, champs: dict) -> dict:
    """Corrections et validations faites à la main dans « Analyse du DCE », appliquées au résultat d'analyse.
    champs : {cle: {valeur: str | None, verifie: bool, auteur, updated}}. La valeur lue dans le DCE est conservée (valeur_dce)."""
    if not champs or not resultat:
        return resultat
    resultat = json.loads(json.dumps(resultat))
    fiche = resultat['fiche']
    for k, c in champs.items():
        f = fiche.setdefault(k, {'valeur': A_VERIFIER, 'statut': 'a_verifier', 'source': None, 'page': None, 'extrait': None})
        if not isinstance(f, dict):
            continue
        if c.get('valeur') not in (None, ''):
            f['valeur_dce'] = f.get('valeur') if f.get('statut') == 'extrait' else None
            f['valeur'], f['statut'], f['corrige'] = c['valeur'], 'extrait', True
            if c.get('source'):          # proposée par l'IA, acceptée par SIE : la source citée est gardée
                f['source'], f['page'], f['ia'] = c['source'], c.get('page'), True
            elif not f.get('source'):
                f['saisie'] = True
            if k in ('date_limite', 'date_limite_questions'):
                f['iso'] = date_iso(c['valeur'])
        if c.get('verifie'):
            f['verifie'], f['verifie_par'], f['verifie_le'] = True, c.get('auteur') or '', c.get('updated') or ''
    syn = resultat.get('synthese') or {}
    syn['champs_extraits'] = [k for k, v in fiche.items() if isinstance(v, dict) and v.get('statut') == 'extrait']
    syn['champs_a_verifier'] = [k for k, v in fiche.items() if isinstance(v, dict) and v.get('statut') == 'a_verifier']
    syn['champs_verifies'] = [k for k, v in fiche.items() if isinstance(v, dict) and v.get('verifie')]
    return resultat


# --- Analyse croisée (cahier des charges V3) -----------------------------------------------------------------------------
_RSE = [
    ('Insertion sociale', r"clause (?:d'insertion|sociale)|heures? d'insertion|insertion (?:professionnelle|par l'activit[ée])|"
                          r"publics? (?:[ée]loign[ée]s|en difficult)|facilitateur|structures? d'insertion"),
    ('Environnement', r"clause environnementale|crit[èe]re environnemental|performance environnementale|bilan carbone|"
                      r"empreinte carbone|r[ée]emploi|[ée]conomie circulaire|(?:gestion|tri|valorisation) des d[ée]chets|\bSOGED\b|"
                      r"chantier (?:vert|propre|[àa] faibles? nuisances)|charte (?:chantier|environnement)"),
    ('RSE', r"\bRSE\b|responsabilit[ée] soci[ée]tale|d[ée]veloppement durable|achats? responsables?"),
]


_NEGATION = re.compile(r"ne (?:fait|comporte|pr[ée]voit|contient) pas|n'(?:est|a) pas (?:soumis|pr[ée]vu)|pas de clause|sans clause|non applicable|sans objet|ne s'inscrit pas", re.I)


def clauses_rse(corpus, fiche) -> list:
    """Passages RSE, insertion et environnement (RC, CCAP, cadre de réponse, AE, CCTP) et critères notés sur ces thèmes."""
    out, vues, proches = [], set(), []
    for d in corpus.de_type('RC', 'CCAP', 'CRT', 'AE', 'CCTC', 'CCTP'):
        for i, page in enumerate(d['pages'], 1):
            for theme, motif in _RSE:
                for m in re.finditer(motif, page, re.I):
                    ph = _phrase_courte(page, m.start(), m.end())
                    cle = re.sub(r'\W+', '', ph.lower())[:100]
                    if len(ph) < 30 or cle in vues or _ligne_de_tableau(ph) or _bruit(ph) or _deja_vu(ph, proches) or sum(1 for x in out if x['theme'] == theme) >= 6:
                        continue
                    vues.add(cle)
                    if _NEGATION.search(ph):
                        continue        # « le marché ne fait pas l'objet d'une clause d'insertion » : pas une exigence
                    out.append({'theme': theme, 'texte': ph, 'source': d['relpath'], 'page': i, 'lot': d['lot']})
    crit = (fiche.get('criteres') or {}).get('valeur') or []
    for c in crit:
        for x in [c] + list(c.get('sous_criteres') or []):
            if re.search(r"environnement|durable|carbone|d[ée]chet|social|insertion|RSE", x.get('libelle', ''), re.I):
                src = fiche['criteres']
                out.append({'theme': 'Insertion sociale' if re.search(r'social|insertion', x['libelle'], re.I) else 'Environnement',
                            'texte': f"Critère de jugement : {x['libelle']} ({x.get('poids')} {x.get('unite') or c.get('unite') or ''})".strip(),
                            'critere': x['libelle'], 'poids': f"{x.get('poids')} {x.get('unite') or c.get('unite') or ''}".strip(),
                            'source': src.get('source'), 'page': src.get('page'), 'lot': None})
    return out


_CONTRAINTES = [
    ('Site occupé', r"site (?:occup[ée]|en (?:fonctionnement|activit[ée]|exploitation))|en milieu occup[ée]|maintien (?:en service|de l'activit[ée])|locaux occup[ée]s"),
    ('Phasage', r"\bphasage\b|\bphases? de travaux|travaux (?:r[ée]alis[ée]s )?par phases?\b|en \d+ phases\b|par tranches?|tranche (?:ferme|optionnelle)|travaux r[ée]alis[ée]s en \d+ phases"),
    ('Horaires et accès', r"travaux de nuit|(?:le |les )?week-?ends?|hors heures? (?:d'ouverture|ouvr[ée]es)|vacances scolaires|"
                          r"horaires? (?:de travail|d'intervention|impos[ée]s)|badge|contr[ôo]le d'acc[èe]s au site|plan de pr[ée]vention"),
    ('Risques particuliers', r"\bamiante\b|\bplomb\b|travaux en hauteur|espace confin[ée]|habilitations? [ée]lectriques?|ATEX|consignation"),
    ('Coactivité et planning', r"coactivit[ée]|planning (?:contractuel|impos[ée]|d'ex[ée]cution)|\bOPC\b|jalons?|r[ée]ception (?:partielle|par phase)"),
    ('Délais', r"d[ée]lai (?:global )?d'ex[ée]cution|p[ée]riode de pr[ée]paration|d[ée]lai de (?:mobilisation|pr[ée]paration)"),
]


def contraintes_chantier(corpus) -> list:
    """Points structurants de l'affaire : site occupé, phasage, horaires, risques, coactivité, délais. Une phrase sourcée par point."""
    out, vues, proches = [], set(), []
    for d in corpus.de_type('RC', 'CCAP', 'CCTC', 'CCTP', 'PGC', 'CRT', 'PLANNING'):
        for i, page in enumerate(d['pages'], 1):
            for theme, motif in _CONTRAINTES:
                if sum(1 for x in out if x['theme'] == theme) >= 4:
                    continue
                for m in re.finditer(motif, page, re.I):
                    ph = _phrase_courte(page, m.start(), m.end())
                    cle = re.sub(r'\W+', '', ph.lower())[:100]
                    if len(ph) < 30 or cle in vues or _ligne_de_tableau(ph) or _bruit(ph) or _deja_vu(ph, proches):
                        continue
                    vues.add(cle)
                    out.append({'theme': theme, 'texte': ph, 'source': d['relpath'], 'page': i, 'lot': d['lot']})
                    break
    return out


def _phrase_courte(texte: str, debut: int, fin: int, maxi: int = 280) -> str:
    """Phrase autour d'un mot repéré, sans remonter loin quand le texte n'a pas de ponctuation (tableaux, en-têtes)."""
    a = max(texte.rfind('. ', 0, debut), texte.rfind(' • ', 0, debut), texte.rfind('■', 0, debut), texte.rfind(' ; ', 0, debut))
    if a < debut - 90:                       # pas de début de phrase proche : on part du mot qui précède de peu
        a = texte.rfind(' ', 0, max(0, debut - 60))
    b = min([i for i in (texte.find('. ', fin), texte.find(' • ', fin), texte.find('■', fin), texte.find(' ; ', fin)) if i >= 0] or [len(texte)])
    return texte[a + 1:min(b + 1, a + 1 + maxi)].strip(' .•■;')


def _bruit(ph: str) -> bool:
    """Sommaire, en-tête, tableau ou lien plutôt qu'une phrase : à écarter des points structurants et des clauses."""
    lettres = [c for c in ph if c.isalpha()]
    if not lettres or (len(ph) > 90 and sum(c.isupper() for c in lettres) / len(lettres) > 0.45):
        return True
    if len(ph) > 25 and sum(c.isupper() for c in lettres) / len(lettres) > 0.6 and re.search(r'\d', ph):
        return True                          # titre de sommaire : « DELAI D'EXECUTION DES TRAVAUX 4.2 »
    if re.search(r'signet non d[ée]fini|\bpage\s*\d+\s*/\s*\d+|(?:^|\s)\d+(?:\.\d+)+\s*$|\barticle\s+\d+\s*[–-][^.]{0,60}\barticle\s+\d+', ph, re.I) \
            or len(re.findall(r'(?:^|\s)\d+(?:\.\d+){1,3}\s+[A-ZÉ]', ph)) >= 2:
        return True                          # sommaire, en-tête ou pied de page
    return bool(re.search(r'https?://|www\.|\bsommaire\b', ph, re.I)) or len(re.findall(r'\b\d+(?:\.\d+)+\s*[–-]', ph)) >= 2 \
        or len(re.findall(r'(?<![\w.])\d+(?:[.,]\d+)?(?![\w.])', ph)) > 10 or (len(re.findall(r'[a-zà-ÿ]{3,}', ph)) < 3 and not re.search(r'[A-Z]{5,}', ph))


def _deja_vu(ph: str, vus: list) -> bool:
    """Même passage déjà retenu (tableau de synthèse répété, phrase coupée à deux endroits) : 60 % de mots en commun."""
    m = set(re.findall(r'[a-z0-9]{4,}', sans_accents(ph).lower()))
    if not m:
        return True
    for autre in vus:
        if len(m & autre) / max(1, min(len(m), len(autre))) >= 0.6:
            return True
    vus.append(m)
    return False


def _ligne_de_tableau(ph: str) -> bool:
    """Phrase issue d'un tableau de notation (critères, pondérations) : déjà reprise par les critères de jugement."""
    return bool(re.search(r"sous-crit[èe]re|crit[èe]re\s*(?:n[°o]\s*)?\d", ph, re.I)) or ph.count('|') >= 2 or len(re.findall(r'\d\s*%', ph)) >= 2


_GENERIQUES = {'realisation', 'pose', 'fourniture', 'travaux', 'lot', 'lots', 'macro', 'courants', 'forts', 'faibles', 'generale', 'general', 'divers', 'equipements',
               'installations', 'installation', 'reseaux', 'ouvrages', 'technique', 'techniques', 'batiment', 'tous', 'corps', 'etat'}


def interfaces_lots(corpus, lots_fiche: list, qr_items: list | None = None) -> list:
    """Matrice des interfaces : dans les pièces propres à un lot (CCTP, notices), mentions des autres lots,
    par numéro (« lot 03 ») ou par intitulé (« lot plâtrerie »). Chaque mention garde sa phrase et sa page."""
    simples = [l for l in lots_fiche if not l.get('sous_lots')] + [x for l in lots_fiche for x in (l.get('sous_lots') or [])]
    code = lambda n: re.sub(r'^\D+', '', str(n)).lstrip('0') or '0'
    cibles = []
    for l in simples:
        c = code(l.get('code') or l.get('numero'))
        intitule = str(l.get('intitule') or '')
        mots = [w for w in dict.fromkeys(re.findall(r'[a-z]{5,}', sans_accents(intitule).lower())) if w not in _GENERIQUES][:4]
        mots += [w.lower() for w in re.findall(r'\b[A-Z]{2,5}\b', intitule) if w not in ('ET', 'DE', 'DU', 'LOT')]   # sigles : CVC, GTB, SSI…
        motif = r"\blots?\s*(?:n[°o]\s*)?0*" + re.escape(c) + r"(?!\d|\.\d)"
        if mots:   # « lot plâtrerie », « CCTP Gaz spéciaux », « macro-lot CVC », « lot Équipements de laboratoire »
            motif += r"|\b(?:lots?|cctp|cctc|dpgf|macro[- ]?lots?)\s+(?:[a-z'’]+\s+){0,3}?(?:" + '|'.join(re.escape(m) for m in mots) + r")"
        cibles.append((c, intitule, re.compile(motif, re.I)))
    paires = {}
    for d in corpus.de_type('CCTP', 'NOTICE', 'DPGF', 'PLANNING'):
        if not d['lot']:
            continue
        propre = code(d['lot'])
        for i, page in enumerate(d['pages'], 1):
            p = sans_accents(page)
            for c, intitule, rx in cibles:
                if c == propre:
                    continue
                for m in rx.finditer(p):
                    ph = _phrase(page, m.start(), m.end(), 260)
                    e = paires.setdefault((propre, c), {'lot': propre, 'autre': c, 'intitule_autre': intitule, 'mentions': 0, 'extraits': [], '_vues': set()})
                    if ph in e['_vues']:        # « lot plâtrerie (lot 3) » : une seule mention par phrase
                        continue
                    e['_vues'].add(ph)
                    e['mentions'] += 1
                    if len(e['extraits']) < 3:
                        e['extraits'].append({'texte': ph, 'source': d['relpath'], 'page': i})
    # Questions-réponses citant plusieurs lots : l'acheteur y tranche souvent une limite de prestations
    connus = {c for c, _, _ in cibles}
    for q in qr_items or []:
        texte = f"{q.get('question') or ''} {q.get('reponse') or ''}"
        t = sans_accents(texte)
        cites = [c for c in dict.fromkeys([code(x) for x in lots_cites(texte)] + [c for c, _, rx in cibles if rx.search(t)]) if c in connus]
        for a in cites:
            for b in cites:
                if a == b:
                    continue
                e = paires.setdefault((a, b), {'lot': a, 'autre': b, 'intitule_autre': next((i for c, i, _ in cibles if c == b), ''),
                                               'mentions': 0, 'extraits': [], '_vues': set()})
                cle = 'qr' + str(q.get('num'))
                if cle in e['_vues']:
                    continue
                e['_vues'].add(cle)
                e['mentions'] += 1
                if len(e['extraits']) < 4:
                    e['extraits'].append({'texte': f"Q/R n°{q.get('num')} : " + norm(q.get('reponse') or texte)[:240],
                                          'source': q.get('source') or 'Questions-réponses', 'page': q.get('page'), 'qr': str(q.get('num'))})
    for e in paires.values():
        e.pop('_vues', None)
    return sorted(paires.values(), key=lambda e: (e['lot'], -e['mentions']))

