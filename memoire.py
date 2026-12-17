"""Mémoire technique : plan tiré du DCE, sections, estimation du volume et export Word.

Le plan suit, dans l'ordre de préférence : le plan imposé par le cadre de réponse, sinon les critères et sous-critères
de jugement (une section par point noté, avec sa pondération), sinon la trame habituelle des mémoires SIE
(présentation, compréhension, méthodologie, planning, moyens, qualité, QHSE).
"""
from __future__ import annotations

import io
import re
from datetime import date, timedelta

# trame habituelle des mémoires SIE (Milton, CAVP) : clé, titre, ce qu'on y met
TRAME_SIE = [
    ('entreprise', "Présentation de l'entreprise", "Activité, bureau d'études, domaines de compétence, qualifications, références en site occupé."),
    ('comprehension', 'Compréhension du projet et des enjeux', 'Objet des travaux, périmètre du lot, enjeux et contraintes du site lus dans le DCE.'),
    ('etudes', "Méthodologie : préparation et études d'exécution", "Période de préparation, relevés, études EXE, notes de calcul, synthèse, visas, commandes."),
    ('travaux', 'Méthodologie : exécution des travaux', "Organisation, phasage, travail par zones ou niveaux, site occupé, coupures, coactivité."),
    ('essais', 'Essais, OPR, réception et DOE', "Autocontrôles, essais, mises en service, OPR, levée des réserves, DOE."),
    ('planning', 'Planning et respect des délais', "Planning prévisionnel, jalons, approvisionnements, suivi de l'avancement, rattrapage."),
    ('humains', 'Moyens humains et organisation', "Organigramme, encadrement, effectif, disponibilité, CV."),
    ('materiels', 'Moyens matériels', 'Outillage, matériel de chantier, véhicules, appareils de mesure.'),
    ('produits', 'Matériels et équipements proposés', 'Marques et gammes proposées, conformité au CCTP, fiches techniques jointes.'),
    ('qualite', 'Qualité et contrôle', 'Démarche qualité, autocontrôles, traçabilité, contrôle des matériaux.'),
    ('qhse', 'Hygiène, sécurité, environnement et déchets', 'Sécurité, nuisances, gestion des déchets, démarche environnementale et RSE.'),
]
_CLES = [  # mots d'un critère -> section de la trame la plus proche (pour proposer les contenus SIE adaptés)
    ('planning', r'd[ée]lai|planning|calendrier|phasage'),
    ('produits', r'produits|mat[ée]riaux|[ée]quipements|fiches techniques'),
    ('humains', r'moyens humains|personnel|encadrement|\b[ée]quipes?\b'),
    ('materiels', r'moyens (techniques|mat[ée]riels)|mat[ée]riel'),
    ('qhse', r'd[ée]chets|nuisances|environnement|carbone|empreinte|rso|rse|s[ée]curit[ée]|hygi[èe]ne'),
    ('qualite', r'qualit[ée]|contr[ôo]le|autocontr'),
    ('essais', r'essais|r[ée]ception|doe|opr'),
    ('travaux', r'm[ée]thod|r[ée]alisation|ex[ée]cution|coordination|interfaces|organisation'),
    ('comprehension', r'compr[ée]hension|enjeux|axes prioritaires'),
]


def cle_trame(libelle: str) -> str:
    t = (libelle or '').lower()
    return next((k for k, motif in _CLES if re.search(motif, t)), 'travaux')


def plan_criteres(criteres: list[dict]) -> list[dict]:
    """Une section par point noté (sous-critère s'il y en a), hors prix ; présentation de l'entreprise en tête."""
    sections = [{'titre': TRAME_SIE[0][1], 'cle': 'entreprise', 'critere': '', 'poids': None, 'aide': TRAME_SIE[0][2]}]
    vus = set()
    for c in criteres or []:
        if str(c.get('code')) in vus:          # analyse ancienne : un critère lu deux fois ne donne qu'une section
            continue
        vus.add(str(c.get('code')))
        if re.search(r'\bprix\b|offre de prix|financi', c.get('libelle', ''), re.I):
            continue
        feuilles = list({str(x.get('code')): x for x in reversed(c.get('sous_criteres') or [c])}.values())[::-1]
        for s in feuilles:
            k = cle_trame(s['libelle'])
            sections.append({'titre': s['libelle'].rstrip(' :.'), 'cle': k, 'critere': s['code'],
                             'poids': s.get('poids'), 'unite': c.get('unite') or '', 'parent': c['libelle'] if s is not c else '',
                             'aide': dict((x[0], x[2]) for x in TRAME_SIE)[k]})
    return sections


def plan_trame() -> list[dict]:
    return [{'titre': t, 'cle': k, 'critere': '', 'poids': None, 'aide': a} for k, t, a in TRAME_SIE]


def plan_impose(elements: list[dict]) -> list[dict]:
    """Plan imposé relevé par l'IA dans le cadre de réponse (textes sourcés)."""
    sortie = []
    for e in elements or []:
        t = re.sub(r'^\s*([IVX]+|\d+(\.\d+)*)[.)-]?\s+', '', str(e.get('texte') or '')).strip(' :.')
        if t:
            sortie.append({'titre': t[:200], 'cle': cle_trame(t), 'critere': '', 'poids': None, 'aide': ''})
    return sortie


def pages_max(regles: list[dict]) -> int | None:
    """« 20 pages maximum » dans les consignes de forme lues dans le RC."""
    for e in regles or []:
        m = re.search(r'(\d{1,3})\s*pages?\b', str(e.get('texte') or ''), re.I)
        if m and re.search(r'max|ne (doit|devra) pas|limit|au plus|n.exc[èe]d', e['texte'], re.I):
            return int(m[1])
    return None


def mots(texte: str) -> int:
    return len(re.findall(r'\w+', texte or ''))


def pages_estimees(sections: list[dict], mots_par_page: int = 450) -> float:
    """Volume estimé : texte à environ 450 mots par page, plus une page de garde."""
    return round(1 + sum(mots(s.get('contenu')) for s in sections) / mots_par_page, 1)


# ---------------------------------------------------------------------------- export Word

def _ajouter_texte(doc, contenu: str):
    """Texte simple : « - » ou « • » en puces, « # / ## / ### » en sous-titres, le reste en paragraphes.
    Les mentions « [À COMPLÉTER …] » restent surlignées en jaune pour ne pas partir telles quelles."""
    from docx.enum.text import WD_COLOR_INDEX

    def para(texte, style=None):
        p = doc.add_paragraph(style=style)
        for k, morceau in enumerate(re.split(r'(\[À COMPL[ÉE]TER[^\]]*\])', texte)):
            if morceau:
                r = p.add_run(morceau)
                if k % 2:
                    r.font.highlight_color = WD_COLOR_INDEX.YELLOW
                    r.bold = True
    for l in (contenu or '').strip().split('\n'):
        s = l.strip()
        if not s:
            continue
        m = re.match(r'^(#{1,4})\s+(.*)', s)
        if m:
            doc.add_heading(m[2].strip(), level=2 if len(m[1]) <= 2 else 3)
        elif re.match(r'^[-•▪➢►*]\s+', s):
            para(re.sub(r'^[-•▪➢►*]\s+', '', s), 'List Bullet')
        else:
            para(s)


def export_docx(meta: dict, sections: list[dict], taches: list[dict] | None = None, date_debut: str = '', equipe: list[dict] | None = None) -> bytes:
    from docx import Document
    from docx.enum.text import WD_ALIGN_PARAGRAPH
    from docx.shared import Pt, RGBColor
    doc = Document()
    st = doc.styles['Normal']
    st.font.name = 'Calibri'
    st.font.size = Pt(11)
    bleu = RGBColor(0x1F, 0x4E, 0x8C)
    # page de garde
    for _ in range(5):
        doc.add_paragraph()
    p = doc.add_paragraph()
    p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    r = p.add_run('MÉMOIRE TECHNIQUE')
    r.bold, r.font.size, r.font.color.rgb = True, Pt(26), bleu
    for texte, taille in ((meta.get('objet') or '', 15), (meta.get('lot') or '', 13), (meta.get('acheteur') and 'Acheteur : ' + meta['acheteur'] or '', 11)):
        if texte:
            p = doc.add_paragraph()
            p.alignment = WD_ALIGN_PARAGRAPH.CENTER
            p.add_run(texte).font.size = Pt(taille)
    p = doc.add_paragraph()
    p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    r = p.add_run('\n\n' + (meta.get('entreprise') or 'SIE — Services et Installations Électriques'))
    r.bold = True
    if meta.get('pied'):
        for s in doc.sections:
            s.footer.paragraphs[0].text = meta['pied']
            s.footer.paragraphs[0].runs[0].font.size = Pt(8)
    doc.add_page_break()
    for i, s in enumerate(sections, 1):
        h = doc.add_heading(f"{i}. {s['titre']}", level=1)
        for run in h.runs:
            run.font.color.rgb = bleu
        if s.get('contenu', '').strip():
            _ajouter_texte(doc, s['contenu'])
        if s.get('cle') == 'planning' and taches:
            doc.add_paragraph('Planning prévisionnel (détail joint en annexe) :')
            avec_resp = any(x.get('responsable_nom') for x in taches)
            t = doc.add_table(rows=1, cols=4 if avec_resp else 3)
            t.style = 'Light Grid Accent 1'
            for c, v in zip(t.rows[0].cells, ('Tâche', 'Début', 'Durée', 'Responsable')):
                c.text = v
            try:
                d0 = date.fromisoformat(date_debut) if date_debut else None
            except ValueError:
                d0 = None
            for x in taches:
                debut = (d0 + timedelta(weeks=x['debut'])).strftime('%d/%m/%Y') if d0 else f"S{x['debut'] + 1}"
                for c, v in zip(t.add_row().cells, (x['nom'], debut, '◆ jalon' if x.get('jalon') else f"{x['duree']} sem.", x.get('responsable_nom') or '')):
                    c.text = v
        if s.get('cle') == 'humains' and equipe:
            doc.add_paragraph("Équipe affectée à l'affaire :")
            t = doc.add_table(rows=1, cols=4)
            t.style = 'Light Grid Accent 1'
            for c, v in zip(t.rows[0].cells, ('Fonction', 'Nom', 'Rôle sur l’affaire', 'Phases')):
                c.text = v
            for e in equipe:
                for c, v in zip(t.add_row().cells, (e['fonction'], e['nom'] or 'à désigner', e.get('responsabilites') or '', ', '.join(e.get('phases_libelles') or []))):
                    c.text = v
    mem = io.BytesIO()
    doc.save(mem)
    return mem.getvalue()


# ---------------------------------------------------------------------------- cadre de réponse de l'acheteur
CODE_CRITERE = re.compile(r'(?:sous[- ]?)?crit[èe]re\s*n?°?\s*(\d+(?:\.\d+)*)', re.I)
IDENTITE = [  # champ SIE -> motif du libellé dans le cadre
    ('raison_sociale', r'raison sociale|d[ée]nomination|nom du candidat|^nom\b'),
    ('adresse', r'adresse'),
    ('telephone', r't[ée]l[ée]phone|^t[ée]l\b'),
    ('courriel', r'courriel|e-?mail|m[ée]l\b'),
    ('site', r'site internet|site web'),
    ('siret', r'siret|siren'),
    ('horaires', r'horaires'),
    ('referent', r'interlocuteur r[ée]f[ée]rent|interlocuteur principal|contact'),
    ('fermeture', r'fermeture'),
]


def _vide(cell) -> bool:
    return not cell.text.strip()


def _ecrire(cell, texte: str):
    """Remplace le contenu d'une cellule vide par le texte (puces « • », sous-titres en gras, [À COMPLÉTER] surligné)."""
    from docx.enum.text import WD_COLOR_INDEX
    for p in cell.paragraphs[1:]:
        p._element.getparent().remove(p._element)
    premier = True
    for l in (texte or '').strip().split('\n'):
        s = l.strip()
        if not s:
            continue
        p = cell.paragraphs[0] if premier else cell.add_paragraph()
        premier = False
        titre = re.match(r'^#{1,4}\s+(.*)', s)
        puce = re.match(r'^[-•▪➢►*]\s+(.*)', s)
        texte_l = titre[1] if titre else ('• ' + puce[1] if puce else s)
        for k, morceau in enumerate(re.split(r'(\[À COMPL[ÉE]TER[^\]]*\])', texte_l)):
            if morceau:
                r = p.add_run(morceau)
                r.bold = bool(titre) or bool(k % 2)
                if k % 2:
                    r.font.highlight_color = WD_COLOR_INDEX.YELLOW


def _cellules_uniques(row):
    vus, sortie = set(), []
    for c in row.cells:
        if id(c._tc) not in vus:
            vus.add(id(c._tc))
            sortie.append(c)
    return sortie


def rubriques_cadre(contenu: bytes) -> list[dict]:
    """Points notés repérés dans le cadre : code et libellé (« Sous-critère 1.1 : … »)."""
    from docx import Document
    d = Document(io.BytesIO(contenu))
    vus, sortie = set(), []
    from docx.table import Table
    from docx.text.paragraph import Paragraph
    textes = []                     # dans l'ordre du document
    for el in d.element.body.iterchildren():
        if el.tag.endswith('}p'):
            textes.append(Paragraph(el, d).text)
        elif el.tag.endswith('}tbl'):
            textes += [c.text for r in Table(el, d).rows for c in _cellules_uniques(r)]
    for t in textes:
        m = CODE_CRITERE.search(t or '')
        if m and m[1] not in vus and len(t) < 400:
            vus.add(m[1])
            sortie.append({'code': m[1], 'libelle': ' '.join(t.split())[:300]})
    return sortie


def remplir_cadre(contenu: bytes, reponses: dict, identite: dict) -> tuple[bytes, dict]:
    """Copie remplie du cadre : la réponse de chaque point noté va dans la première cellule vide qui suit son titre ;
    les champs d'identification (libellé | valeur vide) reçoivent les informations de SIE. Rien n'est écrasé."""
    from docx import Document
    d = Document(io.BytesIO(contenu))
    remplis, identite_remplie = [], []
    # points notés : code le plus précis du tableau, puis première cellule vide après le titre
    for t in d.tables:
        code = None
        for r in t.rows:
            cells = _cellules_uniques(r)
            texte = ' '.join(c.text for c in cells)
            m = CODE_CRITERE.search(texte)
            if m:
                code = m[1]
                continue
            if code and code in reponses and code not in remplis and len(cells) == 1 and _vide(cells[0]):
                _ecrire(cells[0], reponses[code])
                remplis.append(code)
        # identification : tableau à deux colonnes libellé / valeur
        for r in t.rows:
            cells = _cellules_uniques(r)
            if len(cells) == 2 and cells[0].text.strip() and _vide(cells[1]):
                lib = cells[0].text.strip().lower()
                for cle, motif in IDENTITE:
                    if identite.get(cle) and re.search(motif, lib) and cle not in identite_remplie:
                        _ecrire(cells[1], identite[cle])
                        identite_remplie.append(cle)
                        break
    # cadres sans tableau : réponse insérée sous le paragraphe titre du point noté
    if len(remplis) < len(reponses):
        paras = list(d.paragraphs)
        for i, p in enumerate(paras):
            m = CODE_CRITERE.search(p.text)
            if m and m[1] in reponses and m[1] not in remplis:
                from copy import deepcopy
                suivant = p._element
                for l in [x.strip() for x in reponses[m[1]].strip().split('\n') if x.strip()]:
                    el = deepcopy(p._element)
                    for r in list(el):
                        if r.tag.endswith('}r') or r.tag.endswith('}hyperlink'):
                            el.remove(r)
                    suivant.addnext(el)
                    suivant = el
                    from docx.text.paragraph import Paragraph
                    Paragraph(el, p._parent).add_run(re.sub(r'^#{1,4}\s+', '', re.sub(r'^[-•▪➢►*]\s+', '• ', l)))
                remplis.append(m[1])
    mem = io.BytesIO()
    d.save(mem)
    return mem.getvalue(), {'remplis': remplis, 'identite': identite_remplie}


# ---------------------------------------------------------------------------- contrôle de couverture (V3, F8)
_VIDES = set('avec dans pour sont leur leurs elle elles cette celui celle entre sans sous plus moins tous toutes faire doit devra '
             'lors avant apres travaux chantier lot lots site present presente marche titulaire entreprise'.split())


def _norm(t: str) -> str:
    import unicodedata
    t = str(t or '').replace('’', "'").lower()
    return ''.join(c for c in unicodedata.normalize('NFD', t) if unicodedata.category(c) != 'Mn')


def _cles(t: str) -> set:
    return {w for w in re.findall(r'[a-z]{5,}', _norm(t)) if w not in _VIDES}


def couverture(sections: list[dict], criteres: list[dict], vigilances: list[dict], rse: list[dict], equipe: list[dict],
               planning_valide: bool, pages: float, pages_max) -> list[dict]:
    """Ce que le mémoire doit couvrir et ce qu'il couvre : critères notés, vigilances du DCE, clauses RSE, équipe, planning,
    volume. Contrôle par règles (présence d'une section rédigée, mots-clés de chaque vigilance retrouvés dans le texte)."""
    texte = _norm(' '.join(x.get('contenu') or '' for x in sections))
    mots_texte = set(re.findall(r'[a-z]{5,}', texte))
    out = []
    for c in criteres or []:
        if re.search(r'\bprix\b|offre de prix|financi', c.get('libelle', ''), re.I):
            continue
        for f in c.get('sous_criteres') or [c]:
            sec = next((x for x in sections if x.get('critere') == f['code']), None)
            n = mots(sec['contenu']) if sec else 0
            out.append({'type': 'Critère noté', 'libelle': f"{f['code']} {f['libelle']}" + (f" ({f.get('poids')} {f.get('unite') or c.get('unite') or ''})".rstrip() if f.get('poids') is not None else ''),
                        'statut': 'manque' if not sec or not n else 'partiel' if n < 120 else 'ok', 'section': sec['id'] if sec else None,
                        'detail': 'Aucune section rattachée à ce point noté.' if not sec else 'Section vide.' if not n else f'{n} mots' + (' : développer' if n < 120 else '')})
    for v in vigilances or []:
        cles = _cles(v.get('titre', '') + ' ' + (v.get('detail') or '')[:160])
        if not cles:
            continue
        trouves = cles & mots_texte
        taux = len(trouves) / len(cles)
        out.append({'type': 'Vigilance du DCE', 'libelle': v.get('titre', ''), 'statut': 'ok' if taux >= .5 else 'partiel' if taux >= .25 else 'manque',
                    'detail': f"{len(trouves)}/{len(cles)} mot(s)-clé(s) retrouvé(s)", 'source': v.get('source'), 'page': v.get('page')})
    for theme, motif in (('Insertion sociale', r'insertion'), ('Environnement', r'dechet|environnement|carbone|reemploi')):
        if any(x['theme'] == theme for x in rse or []):
            ok = re.search(motif, texte)
            out.append({'type': 'Clause RSE', 'libelle': theme, 'statut': 'ok' if ok else 'manque',
                        'detail': 'Traité dans le texte.' if ok else 'Exigé par le DCE et absent du mémoire : engagements et justificatifs à présenter.'})
    if equipe:
        noms = [e['nom'] for e in equipe if e.get('nom')]
        cites = [n for n in noms if _norm(n.split()[-1]) in texte]
        out.append({'type': 'Équipe projet', 'libelle': f"{len(noms)} personne(s) confirmée(s)",
                    'statut': 'ok' if noms and len(cites) == len(noms) else 'partiel',
                    'detail': f"{len(cites)}/{len(noms)} nommée(s) dans le texte ; le tableau de l'équipe est ajouté à la section « Moyens humains » à l'export."})
    else:
        out.append({'type': 'Équipe projet', 'libelle': 'Équipe non confirmée', 'statut': 'manque', 'detail': "Composer et confirmer l'équipe à l'étape Équipe projet."})
    out.append({'type': 'Planning', 'libelle': 'Planning prévisionnel', 'statut': 'ok' if planning_valide else 'partiel',
                'detail': "Validé : ajouté à la section planning à l'export." if planning_valide else "Non validé à l'étape Planning."})
    if pages_max:
        out.append({'type': 'Forme', 'libelle': f'Volume : ≈ {pages:.1f} page(s) / {pages_max} maximum', 'statut': 'ok' if pages <= pages_max else 'manque',
                     'detail': 'Dans la limite du RC.' if pages <= pages_max else 'Au-delà de la limite du RC : réduire.'})
    return out


SYSTEME_RELECTURE = """Tu relis le mémoire technique de SIE, entreprise d'électricité, avant sa remise à un acheteur public.
Pour chaque critère noté, dis si la section qui y répond le couvre complètement, en partie ou pas, au regard du libellé du critère et
des exigences du DCE fournies. Liste ce qui manque, concrètement (sans inventer d'information sur SIE). Réponds en français, uniquement en JSON."""


def demande_relecture(criteres_sections: list[dict], vigilances: list[str]) -> str:
    blocs = '\n\n'.join(f"[{c['code']}] Critère : {c['libelle']}\nTexte de SIE :\n{(c['texte'] or '(vide)')[:3500]}" for c in criteres_sections)
    return f"""Exigences et vigilances du DCE à traiter dans le mémoire :
{chr(10).join('- ' + v for v in vigilances[:25]) or '- aucune'}

Format JSON attendu :
{{"criteres": [{{"code": "2.1", "couverture": "complete|partielle|absente", "manques": ["point manquant"], "points_forts": ["point fort"]}}],
 "general": ["remarque d'ensemble"]}}

SECTIONS DU MÉMOIRE :

{blocs}"""

