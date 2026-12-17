"""Planning prévisionnel des travaux, sur le modèle des plannings de SIE :
grille hebdomadaire groupée par mois, trois blocs (Préparation, Travaux d'exécution, OPR et réception) et effectif moyen.

La proposition est un algorithme simple et explicable : durée totale = délai d'exécution du DCE ; la durée de chaque
famille de travaux est proportionnelle à son poids dans le chiffrage (heures × quantité, sinon montant, sinon nombre
d'articles). SIE corrige ensuite chaque tâche à la main.
"""
from __future__ import annotations

import io
import math
import re
from datetime import date, timedelta

BLOCS = [('preparation', 'Préparation'), ('travaux', "Travaux d'exécution"), ('reception', 'OPR et réception')]

# groupes de travaux : (nom, familles du chiffrage, position de départ dans la fenêtre de travaux 0..1)
GROUPES = [
    ('Curage et déposes', None, 0.0),
    ('Cheminements, distribution et réseau de terre', ('Câbles et cheminements',), 0.0),
    ('Tableaux, TGBT et coffrets', ('Tableaux et distribution',), 0.12),
    ('Alimentations et équipements divers', ('Divers',), 0.3),
    ('Appareillage, prises et commandes', ('Appareillage',), 0.35),
    ('Éclairage', ('Éclairage',), 0.4),
    ('Éclairage de sécurité', ('Éclairage de sécurité',), 0.5),
    ('Courants faibles et sûreté (VDI, contrôle d’accès, intrusion, vidéo)', ('Sûreté (accès, intrusion, vidéo)',), 0.45),
    ('Système de sécurité incendie', ('Sécurité incendie (SSI)',), 0.5),
]
CURAGE = re.compile(r'curage|d[ée]pose|consignation|d[ée]montage', re.I)
CFA = {'Sûreté (accès, intrusion, vidéo)', 'Sécurité incendie (SSI)'}


def semaines(delai: str | None) -> int | None:
    """'18 mois' -> 78 ; '20 semaines' -> 20 ; '150 jours' -> 22."""
    m = re.search(r'(\d+(?:[.,]\d+)?)\s*(mois|semaines?|jours?)', str(delai or ''), re.I)
    if not m:
        return None
    n, u = float(m[1].replace(',', '.')), m[2].lower()
    return max(1, round(n * 52 / 12) if u.startswith('mois') else round(n) if u.startswith('sem') else math.ceil(n / 7))


def _poids(articles: list[dict]) -> tuple[dict, str]:
    """Poids de chaque groupe : heures, sinon montant de vente, sinon nombre d'articles."""
    def groupe(a):
        if CURAGE.search(a.get('designation') or ''):
            return 'Curage et déposes'
        return next((g for g, fams, _ in GROUPES if fams and a.get('famille') in fams), None)
    for mode in ('heures', 'montant', 'articles'):
        p = {}
        for a in articles:
            g = groupe(a)
            if not g:
                continue
            c = a.get('calcul') or {}
            q = c.get('quantite') if c.get('quantite') is not None else 1
            v = (a.get('heures') or 0) * q if mode == 'heures' else (c.get('total') or 0) if mode == 'montant' else 1
            p[g] = p.get(g, 0) + v
        if sum(p.values()) > 0:
            return p, mode
    return {}, 'articles'


def groupes_par_intitule(intitule: str) -> dict:
    """Corps d'état d'un lot électricité d'après son intitulé (sans chiffrage) : tous ont le même poids."""
    t = re.sub(r'\s+', ' ', str(intitule or '').lower())
    g = {'Curage et déposes': 1, 'Cheminements, distribution et réseau de terre': 1, 'Tableaux, TGBT et coffrets': 1,
         'Appareillage, prises et commandes': 1, 'Éclairage': 1}
    if re.search(r's[ée]curit[ée]|baes|[ée]clairage de s', t) or 'électricité' in t or 'electricite' in t:
        g['Éclairage de sécurité'] = 1
    if re.search(r'courants? faibles?|cfa|vdi|t[ée]l[ée]phon|acc[eè]s|intrusion|vid[ée]o|s[ûu]ret[ée]', t):
        g['Courants faibles et sûreté (VDI, contrôle d’accès, intrusion, vidéo)'] = 1
    if re.search(r'\bssi\b|incendie|d[ée]tection', t):
        g['Système de sécurité incendie'] = 1
    return g


def proposer(duree: int, articles: list[dict], part_preparation: float = 0.18, part_reception: float = 0.12, intitule: str = '') -> dict:
    """Tâches proposées : [{bloc, nom, debut (semaine, 0 = S1), duree, jalon}] et effectif moyen si les heures sont connues."""
    D = max(6, int(duree))
    prep = max(2, round(D * part_preparation))
    rec = max(2, round(D * part_reception))
    t0, T = prep, max(2, D - prep - rec + 1)
    poids, mode = _poids(articles)
    familles = {a.get('famille') for a in articles}
    if not poids:   # pas de chiffrage (parcours V3) : corps d'état déduits de l'intitulé du lot, poids égaux
        poids, mode = groupes_par_intitule(intitule), 'intitule'
        familles = {f for nom, fams, _ in GROUPES if nom in poids for f in (fams or ())}
    cfa = bool(familles & CFA)
    taches = []
    add = lambda bloc, nom, debut, duree, jalon=False: taches.append(
        {'bloc': bloc, 'nom': nom, 'debut': max(0, int(debut)), 'duree': max(1, int(duree)), 'jalon': jalon})
    # Préparation
    add('preparation', 'Relevés sur site', 0, max(1, round(prep * 0.3)))
    add('preparation', "Études d'exécution CFO", 0, prep)
    if cfa:
        add('preparation', "Études d'exécution CFA / SSI", 1, max(1, prep - 1))
    add('preparation', 'Notes de calcul et synthèse des réservations', round(prep * 0.3), max(1, prep - round(prep * 0.3)))
    add('preparation', 'Commande du matériel', round(prep * 0.5), max(2, prep - round(prep * 0.5) + 2))
    # Travaux : durée proportionnelle au poids, départ selon l'enchaînement habituel des corps d'état
    add('travaux', 'Installation de chantier', t0, 1)
    total = sum(poids.values()) or 1
    pmax = max([pos for nom, _, pos in GROUPES if nom in poids] + [0]) or 1    # le dernier corps d'état finit avec la fenêtre
    for nom, fams, pos in GROUPES:
        if nom not in poids:
            continue
        part = poids[nom] / total
        d = max(2, round(T * (0.3 + 0.6 * part))) if nom != 'Curage et déposes' else max(1, round(T * 0.1))
        debut = t0 + round((T - d) * pos / pmax) if nom != 'Curage et déposes' else t0
        d = min(d, t0 + T - debut)
        add('travaux', nom, debut, d)
    # OPR et réception
    fin = D
    add('reception', 'Essais et mises en service', fin - rec - 1, rec)
    if 'Système de sécurité incendie' in poids:
        add('reception', 'Essais SSI et réception commission de sécurité', fin - rec, rec - 1)
    add('reception', 'OPR et levée des réserves', fin - rec + 1, rec - 1)
    add('reception', 'Dossier des ouvrages exécutés (DOE)', fin - 2, 2)
    add('reception', 'Réception des travaux', fin - 1, 1, jalon=True)
    effectif = None
    if mode == 'heures':
        h = sum(poids.values())
        effectif = max(1, round(h / (T * 35))) if T else None
    return {'duree': D, 'taches': taches, 'effectif': effectif, 'base': mode}


def export_xlsx(titre: str, date_debut: str, duree: int, taches: list[dict], effectif, equipe_txt: str = '') -> bytes:
    """Planning au format SIE : mois et semaines en colonnes, une ligne par tâche, barres colorées par bloc."""
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
    from openpyxl.utils import get_column_letter
    fin = max([duree] + [t['debut'] + t['duree'] for t in taches])
    try:
        d0 = date.fromisoformat(date_debut) if date_debut else None
    except ValueError:
        d0 = None
    wb = Workbook()
    ws = wb.active
    ws.title = 'Planning'
    ws['A1'] = titre
    ws['A1'].font = Font(bold=True, size=14)
    if d0:
        ws['A2'] = f"Démarrage prévisionnel : {d0.strftime('%d/%m/%Y')} — durée : {duree} semaines"
    C0 = 2   # première colonne de semaine
    for s in range(fin):
        col = C0 + s
        ws.cell(5, col, f'S{s + 1:02d}').alignment = Alignment(horizontal='center')
        ws.cell(5, col).font = Font(size=8, bold=True)
        if d0:
            ws.cell(6, col, (d0 + timedelta(weeks=s)).strftime('%d/%m')).font = Font(size=7, color='666666')
        ws.column_dimensions[get_column_letter(col)].width = 4.2
    for m in range(0, fin, 4):          # mois de 4 semaines comme sur les plannings SIE
        ws.cell(4, C0 + m, f'Mois {m // 4 + 1}').font = Font(bold=True)
        ws.merge_cells(start_row=4, start_column=C0 + m, end_row=4, end_column=min(C0 + m + 3, C0 + fin - 1))
        ws.cell(4, C0 + m).alignment = Alignment(horizontal='center')
    ws.column_dimensions['A'].width = 52
    couleurs = {'preparation': '7FA7D9', 'travaux': '1F4E8C', 'reception': '3E9B6A'}
    fine = Side(style='thin', color='D9DEE6')
    r = 7
    for bloc, libelle in BLOCS:
        ts = [t for t in taches if t['bloc'] == bloc]
        if not ts:
            continue
        r += 1
        ws.cell(r, 1, libelle.upper()).font = Font(bold=True, color='1F4E8C')
        for t in ts:
            r += 1
            ws.cell(r, 1, ('◆ ' if t.get('jalon') else '') + t['nom'] + (f" — {t['responsable_nom']}" if t.get('responsable_nom') else ''))
            for s in range(fin):
                c = ws.cell(r, C0 + s)
                c.border = Border(left=fine)
                if t['debut'] <= s < t['debut'] + t['duree']:
                    c.fill = PatternFill('solid', fgColor='E0A020' if t.get('jalon') else couleurs[bloc])
    if effectif:
        r += 2
        ws.cell(r, 1, f'Effectif moyen : {effectif} personne(s)').font = Font(italic=True)
    if equipe_txt:
        r += 1
        ws.cell(r, 1, equipe_txt).font = Font(italic=True)
    ws.freeze_panes = ws.cell(7, C0)
    ws.sheet_view.zoomScale = 85
    ws.page_setup.orientation = 'landscape'
    ws.page_setup.fitToWidth = 1
    mem = io.BytesIO()
    wb.save(mem)
    return mem.getvalue()


# --------------------------------------------------------------------------- proposition par l'IA (V3, F7)
SYSTEME_IA = """Tu es conducteur de travaux senior chez SIE, entreprise d'électricité (courants forts, courants faibles, sécurité incendie).
Tu construis le planning prévisionnel des travaux d'un lot, semaine par semaine. Règles impératives :
1. Respecte le délai total donné : aucune tâche ne dépasse la dernière semaine.
2. Une contrainte tirée du DCE (phasage, site occupé, jalon, période de préparation) cite l'extrait [Sn]. Ce qui relève de ta pratique est une hypothèse, à lister dans "hypotheses".
3. Le responsable de chaque tâche est une FONCTION de l'équipe fournie (libellé exact), jamais un nom ; null si aucune ne convient.
4. N'invente aucune date ni aucun délai absent des extraits. Réponds en français, uniquement en JSON."""


def demande_ia(lot_libelle: str, duree: int, delai: str, fonctions_equipe: list[str], contraintes: list[str], extraits: list[dict]) -> str:
    blocs = '\n\n'.join(f"[S{i}] {e['source'].rsplit('/', 1)[-1]} — page {e['page']}\n{e['texte']}" for i, e in enumerate(extraits, 1))
    return f"""Lot : {lot_libelle or 'marché non alloti'}
Délai d'exécution lu dans le DCE : {delai or 'non trouvé'} — durée totale du planning : {duree} semaines (S1 à S{duree}).
Équipe projet (fonctions) : {', '.join(fonctions_equipe) or 'non définie'}
Contraintes relevées par l'analyse du DCE :
{chr(10).join('- ' + c for c in contraintes[:12]) or '- aucune'}

Format JSON attendu :
{{"taches": [{{"bloc": "preparation|travaux|reception", "nom": "tâche courte", "debut": 1, "duree": 3, "jalon": false,
  "responsable": "fonction de l'équipe ou null", "sources": ["S2"]}}],
 "hypotheses": ["hypothèse de planning non imposée par le DCE"]}}
"debut" est le numéro de semaine (1 = première semaine). Entre 10 et 25 tâches : préparation (relevés, études d'exécution, visas, commandes),
travaux par zone ou par phase si le DCE impose un phasage, puis essais, OPR, DOE et réception (jalon).

EXTRAITS DU DCE (délais, phasage, contraintes, jalons) :

{blocs or 'Aucun extrait.'}"""


def verifier_ia(donnees: dict, duree: int, fonctions_equipe: list[str], extraits: list[dict]) -> tuple[list[dict], list[str], dict]:
    import unicodedata
    simple = lambda x: ''.join(c for c in unicodedata.normalize('NFD', str(x or '').replace('’', "'")) if unicodedata.category(c) != 'Mn').lower().strip()
    fonctions = {simple(f): f for f in fonctions_equipe}
    taches, corrigees, sans_resp = [], 0, 0
    for t in (donnees.get('taches') or [])[:40]:
        if not isinstance(t, dict) or not str(t.get('nom') or '').strip():
            continue
        bloc = t.get('bloc') if t.get('bloc') in dict(BLOCS) else 'travaux'
        try:
            debut, d = max(0, int(t.get('debut') or 1) - 1), max(1, int(t.get('duree') or 1))
        except (TypeError, ValueError):
            continue
        if debut >= duree or debut + d > duree:      # une tâche hors délai est ramenée dans le délai (comptée une fois)
            corrigees += 1
            debut = min(debut, duree - 1)
            d = min(d, duree - debut)
        resp = fonctions.get(simple(t.get('responsable')))
        sans_resp += bool(t.get('responsable')) and not resp
        ids = [int(m) for x in (t.get('sources') or []) for m in re.findall(r'\d+', str(x))]
        sources = [{'source': extraits[n - 1]['source'], 'page': extraits[n - 1]['page']} for n in dict.fromkeys(ids) if 1 <= n <= len(extraits)]
        taches.append({'bloc': bloc, 'nom': str(t['nom']).strip()[:200], 'debut': debut, 'duree': d, 'jalon': bool(t.get('jalon')),
                       'responsable_fonction': resp, 'sources': sources})
    ordre = {b: i for i, (b, _) in enumerate(BLOCS)}
    taches.sort(key=lambda x: (ordre[x['bloc']], x['debut']))
    hyp = [str(h)[:300] for h in (donnees.get('hypotheses') or [])[:10] if h]
    return taches, hyp, {'taches_recadrees': corrigees, 'responsables_inconnus': sans_resp}


RESP_DEFAUT = {'preparation': (r"bureau d'[ée]tudes|projeteur|dessinat", r'conduct'), 'travaux': (r"chef de chantier|chef d'[ée]quipe", r'conduct'),
               'reception': (r'conduct', r"charg[ée] d'affaires")}


def responsable_defaut(bloc: str, nom: str, fonctions: list[str]) -> str | None:
    motifs = ((r'ssi|incendie', ) if re.search(r'ssi|incendie', nom, re.I) else ()) + RESP_DEFAUT.get(bloc, ())
    for m in motifs:
        f = next((x for x in fonctions if re.search(m, x.replace('’', "'"), re.I)), None)
        if f:
            return f
    return None

