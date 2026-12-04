"""Lecture des devis fournisseurs (Excel, Word, PDF) et rapprochement avec les articles du chiffrage.

Lecture par algorithme uniquement : les prix fournisseurs ne sont jamais envoyés à l'IA.
Chaque format est ramené à une liste de lignes de cellules ; une ligne d'en-tête (désignation + prix unitaire)
fixe les colonnes. Le tableau envoyé par l'application porte une colonne ID masquée : rattachement direct.
"""
from __future__ import annotations

import io
import re
import unicodedata
from difflib import SequenceMatcher

# en-têtes reconnus -> rôle de la colonne (premier motif trouvé dans la cellule)
ROLES = [
    ('id', re.compile(r'^id$')),
    ('pu', re.compile(r'(prix|p\.?u\.?|pu)\s*(unit|u\b|ht\b|net|€)|^p\.?u\.?\b|^pu\s|^prix\s*unitaire|^prix\s*ht$|^prix\s*net|^pu$|tarif\s*net')),
    ('total', re.compile(r'^(montant|total|prix\s*total|mt)\b')),
    ('quantite', re.compile(r'^(qt[eé]s?|quantit[eé]s?|qte|nb|nombre)\b')),
    ('unite', re.compile(r'^(u|unit[eé]s?|un)\.?$')),
    ('designation', re.compile(r'(d[eé]signation|libell[eé]|description|article|produit|ouvrage)')),
    ('marque', re.compile(r'(marque|fabricant|r[eé]f[eé]rence propos|mod[eè]le)')),
    ('reference', re.compile(r'^(r[eé]f|code|n°|no|num)')),
    ('delai', re.compile(r'd[eé]lai')),
    ('remarque', re.compile(r'(remarque|observation|commentaire|note)')),
]


def _norm(t) -> str:
    t = unicodedata.normalize('NFD', str(t or '')).encode('ascii', 'ignore').decode().lower()
    return ' '.join(t.replace('\n', ' ').split())


def nombre(v):
    """'1 419,34 €' -> 1419.34 ; 12 -> 12.0 ; texte -> None."""
    if v is None or isinstance(v, bool):
        return None
    if isinstance(v, (int, float)):
        return float(v)
    t = str(v).strip().replace(' ', ' ').replace('\xa0', ' ')
    t = re.sub(r'(€|eur|ht|ttc|h\.t\.?)', '', t, flags=re.I).strip()
    if not re.fullmatch(r'-?[\d .,]+', t) or not re.search(r'\d', t):
        return None
    t = t.replace(' ', '')
    if ',' in t and '.' in t:
        t = t.replace('.', '').replace(',', '.') if t.rfind(',') > t.rfind('.') else t.replace(',', '')
    elif ',' in t:
        t = t.replace(',', '.')
    elif t.count('.') > 1:
        t = t.replace('.', '')
    try:
        return float(t)
    except ValueError:
        return None


def colonnes(entete: list) -> dict:
    """Rôle -> index de colonne, à partir d'une ligne d'en-tête ; {} si ce n'est pas un en-tête de devis."""
    roles = {}
    for j, c in enumerate(entete):
        t = _norm(c)
        if not t or len(t) > 60:
            continue
        for role, motif in ROLES:
            if role not in roles and motif.search(t):
                roles[role] = j
                break
    return roles if 'designation' in roles and 'pu' in roles else {}


def lignes_tableau(rows: list[list]) -> list[dict]:
    """Lignes de prix d'un tableau (liste de lignes de cellules) : en-tête détecté, puis une ligne par prix lu."""
    sortie, cols = [], {}
    for i, r in enumerate(rows):
        r = list(r)
        c = colonnes(r)
        if c:
            cols = c
            continue
        if not cols:
            continue
        g = lambda k: r[cols[k]] if k in cols and cols[k] < len(r) else None
        des = ' '.join(str(g('designation') or '').split())
        pu, q, tot = nombre(g('pu')), nombre(g('quantite')), nombre(g('total'))
        if pu is None and tot is not None and q:
            pu = round(tot / q, 4)
        if not des or re.match(r'^(sous[- ]?)?total|^montant|^tva|^net a payer', _norm(des)):
            continue
        ident = g('id')
        ligne = {'designation': des, 'quantite': q, 'unite': str(g('unite') or '').strip()[:12], 'pu': pu, 'total': tot,
                 'marque': str(g('marque') or '').strip()[:120], 'delai': str(g('delai') or '').strip()[:60],
                 'remarque': str(g('remarque') or '').strip()[:300], 'reference': str(g('reference') or '').strip()[:40],
                 'id': int(ident) if isinstance(ident, (int, float)) or str(ident or '').isdigit() else None, 'rang': i + 1}
        if pu is None and not ligne['remarque'] and ligne['id'] is None:
            continue          # titre de section ou ligne de texte
        sortie.append(ligne)
    return sortie


# ---------------------------------------------------------------------------- formats

def lire_xlsx(contenu: bytes) -> list[dict]:
    from openpyxl import load_workbook
    wb = load_workbook(io.BytesIO(contenu), data_only=True, read_only=True)
    meilleur = []
    for ws in wb.worksheets:
        lu = lignes_tableau([list(r) for r in ws.iter_rows(values_only=True)])
        if sum(1 for l in lu if l['pu'] is not None) > sum(1 for l in meilleur if l['pu'] is not None):
            meilleur = lu
    return meilleur


def lire_docx(contenu: bytes) -> list[dict]:
    from docx import Document
    d = Document(io.BytesIO(contenu))
    sortie = []
    for t in d.tables:
        rows = []
        for r in t.rows:
            cells, vus = [], set()
            for c in r.cells:               # cellules fusionnées : une seule fois
                cells.append('' if id(c._tc) in vus else c.text)
                vus.add(id(c._tc))
            rows.append(cells)
        sortie += lignes_tableau(rows)
    return sortie


def lignes_depuis_mots(mots: list[tuple]) -> list[dict]:
    """PDF : mots (x0, y0, x1, y1, texte, page) -> lignes de prix. Les colonnes sont fixées par la position des
    titres de la ligne d'en-tête ; une désignation sur plusieurs lignes est recollée à sa ligne de prix."""
    lignes = []
    for m in sorted(mots, key=lambda m: (m[5], round((m[1] + m[3]) / 2), m[0])):
        yc = (m[1] + m[3]) / 2
        if lignes and lignes[-1]['page'] == m[5] and abs(lignes[-1]['y'] - yc) <= 3:
            lignes[-1]['mots'].append(m)
        else:
            lignes.append({'page': m[5], 'y': yc, 'mots': [m]})
    sortie, bornes, cols, attente, prec = [], None, {}, [], None

    def cellules(mots_l):
        # mots trop proches -> même cellule (titre en deux mots, nombre « 1 419,34 »)
        cel, x_fin = [], None
        for m in sorted(mots_l, key=lambda m: m[0]):
            if cel and m[0] - x_fin < 4.5:
                cel[-1] = (cel[-1][0], cel[-1][1] + ' ' + m[4])
            else:
                cel.append((m[0], m[4]))
            x_fin = m[2]
        return cel

    for l in lignes:
        cel = cellules(l['mots'])
        c = colonnes([t for _, t in cel])
        if c:
            xs = [x for x, _ in cel]
            bornes = [xs[k + 1] - 6 for k in range(len(xs) - 1)]   # une colonne commence à son titre
            cols, attente, prec = c, [], None
            continue
        if bornes is None:
            continue
        row = [''] * (len(bornes) + 1)
        for m in sorted(l['mots'], key=lambda m: m[0]):
            j = sum(1 for b in bornes if m[0] >= b)
            row[j] = (row[j] + ' ' + m[4]).strip()
        d = cols['designation']
        a_prix = any(nombre(v) is not None for k, v in enumerate(row) if k != d and k != cols.get('reference'))
        centre = a_prix and not row[d].strip()      # désignation centrée verticalement : lignes au-dessus et au-dessous du prix
        if a_prix and attente:
            row[d] = ' '.join(attente + [row[d]]).strip()      # désignation commencée au-dessus de la ligne de prix
            attente = []
        lu = lignes_tableau([_entete(cols, len(row)), row]) if a_prix else []
        if lu and lu[0]['pu'] is not None:
            sortie.append(lu[0])
            prec = lu[0]
            prec['_centre'] = centre
        elif row[cols['designation']].strip() and not any(nombre(v) is not None for k, v in enumerate(row) if k != cols['designation']):
            texte = row[cols['designation']].strip()
            if prec is not None and (texte[:1].islower() or prec.get('_centre')):
                prec['designation'] += ' ' + texte           # suite de la désignation précédente
            else:
                attente.append(texte)
        else:
            attente, prec = [], None
    for l in sortie:
        l.pop('_centre', None)
    return sortie


def _entete(cols: dict, n: int):
    noms = {'id': 'ID', 'pu': 'PU HT', 'total': 'Montant', 'quantite': 'Qté', 'unite': 'U', 'designation': 'Désignation', 'marque': 'Marque',
            'reference': 'Réf', 'delai': 'Délai', 'remarque': 'Remarque'}
    h = [''] * n
    for k, j in cols.items():
        if j < n:
            h[j] = noms[k]
    return h


def lire_pdf(chemin) -> list[dict]:
    import fitz
    mots = []
    with fitz.open(chemin) as doc:
        for p, page in enumerate(doc):
            mots += [(w[0], w[1], w[2], w[3], w[4], p) for w in page.get_text('words')]
    return lignes_depuis_mots(mots)


def lire(nom: str, contenu: bytes, chemin=None) -> list[dict]:
    ext = nom.lower().rsplit('.', 1)[-1]
    if ext in ('xlsx', 'xlsm'):
        return lire_xlsx(contenu)
    if ext == 'docx':
        return lire_docx(contenu)
    if ext == 'pdf':
        return lire_pdf(chemin)
    raise ValueError('Format non lu : ' + ext + ' (Excel .xlsx, Word .docx ou PDF)')


# ---------------------------------------------------------------------------- rapprochement

_VIDES = {'de', 'du', 'des', 'la', 'le', 'les', 'et', 'en', 'a', 'y', 'pour', 'sur', 'avec', 'd', 'l', 'un', 'une', 'type', 'ens', 'ensemble'}


def _mots(t: str) -> set:
    return {m[:6] for m in re.sub(r'[^a-z0-9]+', ' ', _norm(t)).split() if m not in _VIDES and (len(m) > 1 or m.isdigit())}


def proximite(ligne: dict, article: dict) -> float:
    a, b = _norm(ligne['designation']), _norm(article['designation'])
    ma, mb = _mots(a), _mots(b)
    commun = len(ma & mb) / max(1, min(len(ma), len(mb))) if ma and mb else 0
    s = 0.55 * max(SequenceMatcher(None, a, b).ratio(), commun) + 0.25 * commun
    q = article.get('qte_sie') if article.get('qte_sie') is not None else article.get('qte_dce')
    if ligne.get('quantite') is not None and q is not None and abs(ligne['quantite'] - q) < 1e-6:
        s += 0.2
    return round(s, 3)


def rapprocher(lignes: list[dict], articles: list[dict], seuil: float = 0.4) -> list[dict]:
    """Chaque ligne du devis -> article (id masqué, sinon numéro, sinon meilleure proximité ≥ seuil, chaque article une fois)."""
    par_id = {a['id']: a for a in articles}
    pris = set()
    for l in lignes:
        l['article_id'], l['score'] = None, 0.0
        if l.get('id') in par_id:
            l['article_id'], l['score'] = l['id'], 1.0
        elif l.get('reference'):
            a = next((a for a in articles if a.get('numero') and str(a['numero']).strip() == l['reference'].strip()), None)
            if a:
                l['article_id'], l['score'] = a['id'], 1.0
        if l['article_id']:
            pris.add(l['article_id'])
    couples = sorted(((proximite(l, a), i, a['id']) for i, l in enumerate(lignes) if not l['article_id']
                      for a in articles if a['id'] not in pris), reverse=True)
    for s, i, aid in couples:
        if s < seuil:
            break
        if lignes[i]['article_id'] or aid in pris:
            continue
        lignes[i]['article_id'], lignes[i]['score'] = aid, round(min(s, 1.0), 2)
        pris.add(aid)
    return lignes
