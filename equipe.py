"""Équipe projet (cahier des charges V3, F6).

- Les collaborateurs viennent du fichier Excel tenu par SIE (import, colonnes reconnues par leur intitulé).
- L'organisation proposée part des exigences du DCE (encadrement, qualifications, effectifs, organisation), lues par l'IA
  avec leurs sources, puis d'une réflexion de l'IA qui ne connaît que les FONCTIONS disponibles chez SIE, jamais les noms.
- L'affectation nominative se fait ici, sur le serveur, parmi les collaborateurs réels : rien n'est inventé. Un rôle sans
  collaborateur correspondant reste « à pourvoir ». SIE confirme chaque affectation.
"""
from __future__ import annotations

import io
import json
import re
import unicodedata

PHASES = [('preparation', 'Préparation'), ('travaux', 'Travaux'), ('reception', 'OPR et réception')]
NIVEAUX = [  # rang dans l'organigramme, d'après la fonction
    (1, r"direct|g[ée]rant|responsable d'agence|charg[ée] d'affaires"),
    (2, r"conduct|ing[ée]nieur travaux|responsable travaux|chef de projet"),
    (3, r"chef de chantier|chef d'[ée]quipe|bureau d'[ée]tudes|\bbe\b|dessinat|projeteur|technicien|qse|s[ée]curit|charg[ée] d'[ée]tudes"),
    (4, r"."),
]

# Colonnes du fichier Excel de SIE : intitulés acceptés (sans accents, minuscules)
COLONNES = {
    'matricule': ('matricule', 'id', 'identifiant', 'code'),
    'nom': ('nom', 'nom de famille'),
    'prenom': ('prenom',),
    'nom_complet': ('nom et prenom', 'nom prenom', 'collaborateur', 'salarie', 'nom complet'),
    'fonction': ('fonction', 'poste', 'emploi', 'metier', 'qualification professionnelle'),
    'habilitations': ('habilitations', 'habilitation', 'habilitations electriques', 'caces'),
    'qualifications': ('qualifications', 'certifications', 'formations', 'diplomes', 'competences'),
    'experience': ('experience', 'anciennete', "annees d'experience", 'experience (ans)'),
    'specialites': ('specialites', 'specialite', 'domaines', "domaines d'intervention"),
    'references': ('references', 'chantiers', 'references chantiers', 'principaux chantiers'),
    'telephone': ('telephone', 'tel', 'portable'),
    'email': ('email', 'e-mail', 'courriel', 'mail'),
    'actif': ('actif', 'statut', 'present'),
}
CHAMPS = ('matricule', 'nom', 'prenom', 'fonction', 'habilitations', 'qualifications', 'experience', 'specialites', 'references',
          'telephone', 'email')


def sans_accents(s: str) -> str:
    s = str(s or '').replace('’', "'").replace('‘', "'").replace('\xa0', ' ')
    return ''.join(c for c in unicodedata.normalize('NFD', s) if unicodedata.category(c) != 'Mn').lower().strip()


_GENERIQUES = {'des', 'les', 'aux', 'pour', 'chef', 'responsable', 'charge', 'chargee', 'technicien', 'technicienne', 'agent',
               'assistant', 'assistante', 'adjoint', 'adjointe', 'principal', 'senior', 'junior'}


def mots(s: str) -> set:
    return {w for w in re.findall(r"[a-z]{3,}", sans_accents(s)) if w not in _GENERIQUES}


def niveau(fonction: str) -> int:
    f = sans_accents(fonction)
    return next(n for n, motif in NIVEAUX if re.search(motif, f))

# --------------------------------------------------------------------------- import du fichier Excel de SIE


def lire_excel(contenu: bytes) -> tuple[list[dict], list[str]]:
    """Collaborateurs d'un fichier .xlsx ou .csv (première feuille dont l'en-tête contient une colonne de nom).
    Renvoie (collaborateurs, remarques)."""
    lignes = []
    try:
        from openpyxl import load_workbook
        wb = load_workbook(io.BytesIO(contenu), read_only=True, data_only=True)
        for ws in wb.worksheets:
            lignes = [[('' if v is None else str(v).strip()) for v in r] for r in ws.iter_rows(values_only=True)]
            if _entete(lignes)[0] is not None:
                break
    except Exception:
        texte = contenu.decode('utf-8-sig', errors='replace')
        sep = ';' if texte.count(';') > texte.count(',') else ','
        import csv
        lignes = [[c.strip() for c in r] for r in csv.reader(io.StringIO(texte), delimiter=sep)]
    i, cols = _entete(lignes)
    if i is None:
        raise ValueError("Colonnes non reconnues : le fichier doit avoir une ligne d'en-tête avec au moins « Nom » (ou « Nom et prénom ») et « Fonction ».")
    remarques, out = [], []
    for n, r in enumerate(lignes[i + 1:], i + 2):
        v = {k: (r[j] if j < len(r) else '').strip() for k, j in cols.items()}
        if v.get('nom_complet') and not v.get('nom'):
            parties = v['nom_complet'].split()
            maj = [p for p in parties if p.isupper() and len(p) > 1]
            v['nom'] = ' '.join(maj) or parties[-1]
            v['prenom'] = ' '.join(p for p in parties if p not in maj) if maj else ' '.join(parties[:-1])
        if not (v.get('nom') or '').strip():
            continue
        if not v.get('fonction'):
            remarques.append(f"Ligne {n} ({v['nom']}) : fonction absente, collaborateur importé sans fonction.")
        actif = sans_accents(v.get('actif', ''))
        out.append({k: (v.get(k) or '')[:500] for k in CHAMPS} | {'actif': 0 if actif in ('non', 'inactif', 'sorti', 'parti', '0', 'false') else 1})
    return out, remarques


def _entete(lignes):
    for i, r in enumerate(lignes[:15]):
        noms = [sans_accents(c) for c in r]
        cols = {}
        for k, alias in COLONNES.items():
            for j, c in enumerate(noms):
                if c in alias and j not in cols.values():
                    cols[k] = j
                    break
        if ('nom' in cols or 'nom_complet' in cols) and 'fonction' in cols:
            return i, cols
    return None, {}


def modele_excel() -> bytes:
    from openpyxl import Workbook
    from openpyxl.styles import Font, PatternFill
    wb = Workbook()
    ws = wb.active
    ws.title = 'Collaborateurs'
    tete = ['Matricule', 'Nom', 'Prénom', 'Fonction', 'Habilitations', 'Qualifications', 'Expérience (ans)', 'Spécialités',
            'Références chantiers', 'Téléphone', 'E-mail', 'Actif']
    ws.append(tete)
    ws.append(['', 'EXEMPLE', 'Ligne', "Conducteur de travaux", 'B2V BR BC H0V', 'SST, AIPR encadrant', '12',
               'Courants forts, SSI', 'Groupe scolaire (2024), EHPAD (2023)', '', '', 'Oui'])
    for c in ws[1]:
        c.font = Font(bold=True, color='FFFFFF')
        c.fill = PatternFill('solid', fgColor='1D4E89')
    for col, w in zip('ABCDEFGHIJKL', (12, 18, 16, 28, 22, 28, 14, 24, 40, 16, 26, 8)):
        ws.column_dimensions[col].width = w
    flux = io.BytesIO()
    wb.save(flux)
    return flux.getvalue()

# --------------------------------------------------------------------------- organisation proposée


def fonctions_disponibles(collaborateurs: list[dict], charge: dict | None = None) -> list[dict]:
    """Fonctions présentes chez SIE (sans aucun nom) : nombre, nombre déjà affecté à d'autres affaires, habilitations."""
    par, charge = {}, charge or {}
    for c in collaborateurs:
        if not c.get('actif') or not c.get('fonction'):
            continue
        f = c['fonction'].strip()
        e = par.setdefault(sans_accents(f), {'fonction': f, 'nombre': 0, 'occupes': 0, 'habilitations': set()})
        e['nombre'] += 1
        e['occupes'] += 1 if charge.get(c.get('id')) else 0
        e['habilitations'] |= set(re.findall(r'\b[A-Z0-9]{1,4}V?\b', c.get('habilitations') or ''))
    return [{'fonction': e['fonction'], 'nombre': e['nombre'], 'occupes': e['occupes'], 'habilitations': sorted(e['habilitations'])[:12]}
            for e in par.values()]


SYSTEME = """Tu es conducteur de travaux senior chez SIE, entreprise d'électricité (courants forts, courants faibles, sécurité incendie) qui répond à des marchés publics.
Tu proposes l'organisation de l'équipe projet d'une affaire. Règles impératives :
1. Les fonctions proposées sont UNIQUEMENT prises dans la liste des fonctions disponibles chez SIE fournie (copie leur libellé exact). Si une exigence du DCE demande une fonction absente de cette liste, signale-la dans "manques".
2. Dimensionne au plus juste, comme pour une vraie affaire : SIE mène plusieurs chantiers à la fois. Encadrement : une personne par fonction utile, sauf exigence chiffrée du DCE (cite-la). Équipes de chantier : selon le volume et le délai du lot, jamais toutes les personnes disponibles par défaut. N'ajoute une fonction que si le lot en a besoin.
2 bis. Le nombre par fonction ne dépasse jamais le nombre disponible ; préfère les personnes libres (non déjà affectées ailleurs).
3. Une exigence tirée du DCE cite l'extrait [Sn]. Une proposition qui relève de ta pratique (non exigée) l'indique dans "justification".
4. Tu n'inventes aucun nom de personne, aucune référence, aucun engagement chiffré absent des extraits.
Réponds en français, uniquement en JSON."""


def demande_organisation(lot_libelle: str, delai: str, contraintes: list[str], fonctions: list[dict], extraits: list[dict], volume: str = '') -> str:
    blocs = '\n\n'.join(f"[S{i}] {e['source'].rsplit('/', 1)[-1]} — page {e['page']}\n{e['texte']}" for i, e in enumerate(extraits, 1))
    f = '\n'.join(f"- {x['fonction']} (disponibles : {x['nombre']}" + (f", dont {x['occupes']} déjà sur d'autres affaires" if x.get('occupes') else '')
                  + (f"; habilitations : {', '.join(x['habilitations'])}" if x['habilitations'] else '') + ')' for x in fonctions)
    c = '\n'.join(f'- {x}' for x in contraintes[:12]) or '- aucune relevée'
    return f"""Affaire : {lot_libelle or 'marché non alloti'}
Délai d'exécution : {delai or 'non trouvé dans le DCE'}
Volume du lot : {volume or 'non estimé'}
Contraintes relevées dans le DCE :
{c}

FONCTIONS DISPONIBLES CHEZ SIE :
{f}

Propose l'équipe projet. Format JSON attendu :
{{"roles": [{{"fonction": "libellé exact de la liste", "nombre": 1, "phases": ["preparation", "travaux", "reception"],
  "responsabilites": "phrase courte", "qualifications": ["B2V", "SST"], "justification": "pourquoi ce rôle, exigé par le DCE ou pratique SIE", "sources": ["S2"]}}],
 "exigences": [{{"texte": "exigence du DCE sur les moyens humains", "sources": ["S1"]}}],
 "manques": [{{"texte": "fonction ou qualification exigée absente chez SIE", "sources": ["S3"]}}]}}
Les phases possibles : preparation, travaux, reception. Commence par l'encadrement, puis le bureau d'études, puis les équipes de chantier.

EXTRAITS DU DCE (moyens humains, encadrement, qualifications) :

{blocs or 'Aucun extrait pertinent : organise selon la pratique SIE pour ce type de lot.'}"""


def _cite(el, extraits):
    ids = [int(m) for s in (el.get('sources') or []) for m in re.findall(r'\d+', str(s))]
    return [{'source': extraits[n - 1]['source'], 'page': extraits[n - 1]['page']} for n in dict.fromkeys(ids) if 1 <= n <= len(extraits)]


def verifier_organisation(donnees: dict, fonctions: list[dict], extraits: list[dict]) -> tuple[list[dict], list[dict], list[dict], dict]:
    """Ne garde que des fonctions existant chez SIE, plafonne les nombres, rattache les sources réellement envoyées."""
    dispo = {sans_accents(f['fonction']): f for f in fonctions}
    roles, ecartes = [], []
    for r in (donnees.get('roles') or [])[:20]:
        if not isinstance(r, dict):
            continue
        f = dispo.get(sans_accents(r.get('fonction', '')))
        if not f:  # libellé approché : meilleure correspondance de mots, sinon écarté (jamais de fonction inventée)
            # libellé approché : les mots distinctifs de l'un contiennent ceux de l'autre (« Électricien » / « Electricien
            # courants forts ») ; « Chargé QSE » ne devient jamais « Chargé d'affaires »
            m = mots(r.get('fonction', ''))
            proches = [x for x in dispo.values() if m and (mx := mots(x['fonction'])) and (mx <= m or m <= mx)]
            f = proches[0] if len(proches) == 1 else None
        if not f:
            ecartes.append(str(r.get('fonction', ''))[:80])
            continue
        try:
            n = max(1, min(int(r.get('nombre') or 1), f['nombre']))
        except (TypeError, ValueError):
            n = 1
        if niveau(f['fonction']) <= 3 and n > 1 and not _cite(r, extraits):
            n = 1               # encadrement : une personne par fonction, sauf exigence du DCE citée
        phases = [p for p in (r.get('phases') or []) if p in dict(PHASES)] or ['travaux']
        roles.append({'fonction': f['fonction'], 'nombre': n, 'phases': phases,
                      'responsabilites': str(r.get('responsabilites') or '')[:300],
                      'qualifications': [str(q)[:30] for q in (r.get('qualifications') or [])][:8],
                      'justification': str(r.get('justification') or '')[:300], 'sources': _cite(r, extraits)})
    simples = lambda k: [{'texte': str(e.get('texte'))[:300], 'sources': _cite(e, extraits)} for e in (donnees.get(k) or [])[:12]
                         if isinstance(e, dict) and e.get('texte')]
    return roles, simples('exigences'), simples('manques'), {'fonctions_ecartees': ecartes}


def organisation_regles(fonctions: list[dict], lot_libelle: str, contraintes: list[str]) -> list[dict]:
    """Sans IA : encadrement et équipe types d'un lot électricité, limités aux fonctions présentes chez SIE."""
    voulus = [
        (r"charg[ée] d'affaires", 1, ['preparation', 'travaux', 'reception'], "Interlocuteur du maître d'ouvrage, pilotage contractuel et financier."),
        (r"conduct", 1, ['preparation', 'travaux', 'reception'], "Organisation, planning, coordination avec les autres lots, sécurité."),
        (r"bureau d'[ée]tudes|projeteur|dessinat|charg[ée] d'[ée]tudes", 1, ['preparation'], "Plans d'exécution, notes de calcul, synoptiques, visas."),
        (r"chef de chantier|chef d'[ée]quipe", 1, ['travaux', 'reception'], "Encadrement des équipes, qualité d'exécution, autocontrôles."),
        (r"ssi|s[ée]curit[ée] incendie", 1 if re.search(r'ssi|incendie', sans_accents(lot_libelle)) else 0, ['travaux', 'reception'], "Système de sécurité incendie : pose, essais, mise en service."),
        (r"[ée]lectricien|monteur|compagnon|ouvrier", 2, ['travaux'], "Réalisation des travaux."),
        (r"apprenti", 0, ['travaux'], ''),
    ]
    out = []
    for motif, n, phases, resp in voulus:
        f = next((x for x in fonctions if re.search(motif, sans_accents(x['fonction']))), None)
        if f and n:
            out.append({'fonction': f['fonction'], 'nombre': min(n, f['nombre']), 'phases': phases, 'responsabilites': resp,
                        'qualifications': [], 'justification': 'Organisation type SIE (proposition sans IA).', 'sources': []})
    return out


def affecter(roles: list[dict], collaborateurs: list[dict], charge: dict | None = None) -> list[dict]:
    """Postes nominatifs : chaque rôle est décliné en `nombre` postes, pourvus par les collaborateurs actifs de même fonction,
    les moins chargés d'abord (charge = nombre d'affectations confirmées sur d'autres affaires en préparation), puis les plus
    expérimentés, avec les qualifications demandées en priorité. Un poste sans candidat reste à pourvoir."""
    charge = charge or {}
    pris, postes = set(), []
    for r in roles:
        cible = sans_accents(r['fonction'])
        quals = {sans_accents(q) for q in r.get('qualifications') or []}
        cands = [c for c in collaborateurs if c.get('actif') and sans_accents(c.get('fonction')) == cible]

        def score(c):
            h = sans_accents((c.get('habilitations') or '') + ' ' + (c.get('qualifications') or ''))
            couverts = sum(1 for q in quals if q and q in h)
            try:
                xp = float(re.sub(r'[^\d.,]', '', str(c.get('experience') or '0')).replace(',', '.') or 0)
            except ValueError:
                xp = 0
            return (-couverts, charge.get(c['id'], 0), -xp, c.get('nom') or '')
        cands.sort(key=score)
        for _ in range(r['nombre']):
            c = next((x for x in cands if x['id'] not in pris), None)
            if c:
                pris.add(c['id'])
            postes.append({**{k: r[k] for k in ('fonction', 'phases', 'responsabilites', 'qualifications', 'justification', 'sources')},
                           'collaborateur_id': c['id'] if c else None})
    return postes


def effectifs(postes: list[dict]) -> dict:
    return {p: sum(1 for x in postes if p in (x.get('phases') or [])) for p, _ in PHASES}


def texte_memoire(postes: list[dict], collaborateurs: dict) -> str:
    """Paragraphe « Moyens humains » pour le mémoire, à partir de l'équipe confirmée (rien d'autre)."""
    lignes = ["## Organisation de l'équipe dédiée à l'affaire", '']
    for p in sorted(postes, key=lambda x: niveau(x['fonction'])):
        c = collaborateurs.get(p.get('collaborateur_id'))
        qui = f"{c['prenom']} {c['nom']}".strip() if c else 'à désigner'
        det = [x for x in (p.get('responsabilites'), (c or {}).get('habilitations') and 'habilitations ' + c['habilitations'],
                           (c or {}).get('experience') and f"{c['experience']} ans d'expérience") if x]
        lignes.append(f"- {p['fonction']} : {qui}" + (f" — {' ; '.join(det)}" if det else ''))
    e = effectifs(postes)
    lignes += ['', f"Effectif affecté : {e['preparation']} personne(s) en préparation, {e['travaux']} en travaux, "
                   f"{e['reception']} en OPR et réception."]
    return '\n'.join(lignes)


def parse_json(texte: str) -> dict:
    t = re.sub(r'^```(?:json)?\s*|\s*```$', '', (texte or '').strip())
    a, b = t.find('{'), t.rfind('}')
    if a < 0 or b < 0:
        raise ValueError('JSON attendu')
    return json.loads(t[a:b + 1])
