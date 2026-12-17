"""Questions à la maîtrise d'ouvrage (cahier des charges V3, F4).

À partir de l'analyse du DCE, propose les questions de clarification à transmettre avant la date limite des questions :
informations manquantes, incohérences entre pièces, pièces absentes pour un lot retenu, interfaces floues, clauses
d'insertion incomplètes, contradictions repérées. Chaque question porte son lot, sa source, le problème identifié, une
formulation prête à transmettre et une priorité. Règles seulement : rien n'est inventé, tout renvoie à une pièce ou à
l'absence d'une information. SIE modifie, valide ou écarte chaque question ; l'envoi reste manuel.
"""
from __future__ import annotations

import re

PRIORITES = ('haute', 'moyenne', 'basse')
STATUTS = ('Proposée', 'Validée', 'Écartée', 'Transmise', 'Répondue')

# Informations attendues dans le RC : si l'analyse ne les trouve pas, la question est proposée
_CHAMPS = [
    ('criteres', 'haute', "Les critères de jugement des offres et leur pondération n'ont pas été trouvés dans le RC.",
     "Pouvez-vous préciser les critères de jugement des offres et leur pondération, sous-critères compris ?"),
    ('delai_execution', 'haute', "Le délai d'exécution des travaux n'est pas indiqué dans les pièces lues.",
     "Pouvez-vous préciser le délai global d'exécution des travaux, la durée de la période de préparation et la date prévisionnelle de démarrage ?"),
    ('visite', 'moyenne', "Le RC ne dit pas clairement si la visite du site est obligatoire.",
     "La visite du site est-elle obligatoire ? Si oui, pouvez-vous indiquer les modalités de prise de rendez-vous et le contact à joindre ?"),
    ('forme_prix', 'moyenne', "La forme du prix n'a pas été trouvée (global et forfaitaire, unitaire, mixte).",
     "Pouvez-vous préciser la forme du prix (global et forfaitaire, unitaire ou mixte) et les modalités de variation des prix ?"),
    ('variantes', 'moyenne', "Le RC ne précise pas si les variantes sont autorisées.",
     "Les variantes sont-elles autorisées ? Des prestations supplémentaires éventuelles (PSE) sont-elles prévues ?"),
    ('memoire_pages', 'basse', "Aucune limite ni cadre imposé n'a été trouvé pour le mémoire technique.",
     "Le mémoire technique est-il soumis à une limite de pages ou à un cadre de réponse imposé ?"),
]

_DELAI_MARCHE = re.compile(r"d[ée]lais? (?:global |globaux )?d'ex[ée]cution(?: des travaux| du march[ée])?\s*(?:est|sont|de|:|fix[ée]s?(?: [àa])?)[^.]{0,40}?(\d{1,2})\s*mois", re.I)
_MOTS_CHAMP = {'criteres': r'crit[èe]res?|pond[ée]ration', 'delai_execution': r"d[ée]lai d'ex[ée]cution|dur[ée]e des travaux",
               'visite': r'visite', 'forme_prix': r'forme du prix|forfaitaire|prix unitaire|r[ée]vision', 'variantes': r'variante|\bpse\b',
               'memoire_pages': r'm[ée]moire|cadre de r[ée]ponse'}


def _nom(chemin) -> str:
    return str(chemin or '').rsplit('/', 1)[-1]


def _dans_le_texte(k: str, analyse: dict) -> bool:
    if k == 'delai_execution':
        return any(_DELAI_MARCHE.search(c['texte']) or re.search(r"(?:d[ée]lai|dur[ée]e)[^.]{0,80}\b\d{1,3}\s*(?:mois|semaines|jours)", c['texte'], re.I)
                   for c in analyse.get('contraintes') or [] if c['theme'] == 'Délais')
    return False


_FLOU = re.compile(r"en coordination|[àa] d[ée]finir|le cas [ée]ch[ée]ant|[ée]ventuellement|en accord avec|si n[ée]cessaire|"
                   r"selon (?:les )?besoins?|ou (?:par )?le lot|[àa] pr[ée]ciser", re.I)


def _code(x) -> str:
    s = re.sub(r'^\D+', '', str(x or ''))
    return s.lstrip('0') or ('0' if s else '')


def _q(cle, lot, priorite, probleme, formulation, source=None, page=None):
    return {'cle': cle, 'lot': lot or '', 'priorite': priorite, 'probleme': probleme, 'formulation': formulation,
            'source': source or '', 'page': page}


def proposer(analyse: dict, lots_retenus: list[str] | None = None) -> list[dict]:
    """Questions proposées pour une analyse. `lots_retenus` : codes des lots auxquels SIE répond (vide = tous / non alloti)."""
    f = analyse.get('fiche') or {}
    retenus = [_code(l) for l in (lots_retenus or []) if _code(l)]
    lots = {_code(l.get('code') or l.get('numero')): l for l in ((f.get('lots') or {}).get('valeur') or [])}
    nom = lambda c: f"lot {c}" + (f" ({lots[c]['intitule']})" if c in lots and lots[c].get('intitule') else '')
    out = []

    # 1. Informations manquantes
    cadre = (f.get('trame_memoire') or {}).get('statut') == 'extrait' or any(e.get('type') == 'CRT' for e in analyse.get('inventaire') or [])
    qr = analyse.get('questions_reponses') or []
    for k, prio, probleme, formulation in _CHAMPS:
        if k == 'memoire_pages' and cadre:
            continue
        if (f.get(k) or {}).get('statut') == 'extrait':
            continue
        if _dans_le_texte(k, analyse):
            continue            # l'information est dans une pièce lue (règle d'extraction à revoir), pas une question à l'acheteur
        deja = [q for q in qr if re.search(_MOTS_CHAMP.get(k, r'$^'), (q.get('question') or '') + ' ' + (q.get('reponse') or ''), re.I)]
        if deja:
            continue            # l'acheteur a déjà répondu sur ce point dans les questions-réponses
        out.append(_q('champ:' + k, '', prio, probleme, formulation, 'Règlement de consultation (information absente)'))

    # 2. Incohérences entre pièces : délais d'exécution différents
    delais = {}
    for c in analyse.get('contraintes') or []:
        if c['theme'] == 'Délais' and not c.get('lot'):
            m = _DELAI_MARCHE.search(c['texte'])
            if m and not re.search(r"sup[ée]rieur|inf[ée]rieur|au moins|plus de|moins de|\bsi\b|avance|p[ée]nalit|prolong", c['texte'], re.I):
                delais.setdefault(int(m.group(1)), c)
    if len(delais) > 1:
        vals = sorted(delais)
        a, b = delais[vals[0]], delais[vals[-1]]
        out.append(_q('incoherence:delai', '', 'haute',
                      "Délais d'exécution différents selon les pièces : " + ', '.join(f"{v} mois ({_nom(delais[v]['source'])})" for v in vals) + '.',
                      f"Les pièces du DCE indiquent des délais d'exécution différents ({' et '.join(f'{v} mois' for v in vals)}). "
                      "Pouvez-vous confirmer le délai contractuel à retenir et la pièce qui prévaut ?", a['source'], a['page']))

    # 3. Alertes de l'analyse qui appellent une question
    for a in analyse.get('alertes') or []:
        t = a.get('titre') or ''
        piece = (a.get('source') or '').rsplit('/', 1)[-1]
        if t == 'Contradiction sur les variantes':
            out.append(_q('alerte:variantes', '', 'haute', a.get('detail') or t,
                          "Le RC n'autorise pas les variantes, mais certaines réponses aux questions semblent les admettre. "
                          "Pouvez-vous confirmer si des variantes peuvent être proposées et, le cas échéant, sous quelles conditions ?",
                          a.get('source'), a.get('page')))
        elif t == 'Fichier vide dans le DCE':
            out.append(_q('vide:' + piece, '', 'haute', a.get('detail') or t,
                          f"La pièce « {piece} » du DCE est vide (0 octet). Pouvez-vous la remettre à disposition sur le profil acheteur ?",
                          a.get('source'), a.get('page')))

    # 4. Pièces absentes pour un lot retenu (CCTP, DPGF)
    inv = [e for e in analyse.get('inventaire') or [] if not e.get('doublon_de') and not e.get('ancienne_version')]
    communs = {e['type'] for e in inv if not e.get('lot')}
    for c in retenus:
        propres = {e['type'] for e in inv if _code(e.get('lot')) == c}
        for t, libelle in (('CCTP', 'CCTP'), ('DPGF', 'DPGF ou bordereau de prix')):
            if t not in propres and t not in communs:
                out.append(_q(f'piece:{t}:{c}', c, 'haute', f"Aucun {libelle} propre au {nom(c)} dans le DCE importé.",
                              f"Nous ne trouvons pas de {libelle} pour le {nom(c)} dans le DCE téléchargé. "
                              "Pouvez-vous le mettre à disposition ou préciser la pièce qui en tient lieu ?",
                              'Inventaire du DCE (pièce absente)'))

    # 5. Interfaces imprécises entre un lot retenu et un autre lot
    for i in analyse.get('interfaces') or []:
        if retenus and i['lot'] not in retenus:
            continue
        flou = next((e for e in i['extraits'] if _FLOU.search(e['texte'])), None)
        if flou:
            out.append(_q(f"interface:{i['lot']}:{i['autre']}", i['lot'], 'moyenne',
                          f"Répartition imprécise entre le {nom(i['lot'])} et le {nom(i['autre'])} : « {flou['texte'][:220]} »",
                          f"Concernant l'interface entre le {nom(i['lot'])} et le {nom(i['autre'])}, pouvez-vous préciser quel lot "
                          f"réalise et chiffre la prestation suivante : « {flou['texte'][:220]} » ?", flou['source'], flou['page']))

    # 6. Clause d'insertion sans volume d'heures
    ins = [x for x in analyse.get('rse') or [] if x['theme'] == 'Insertion sociale' and not x.get('critere')]
    if ins and not ((f.get('heures_insertion') or {}).get('valeur')):
        x = ins[0]
        cible = ', '.join(nom(c) for c in retenus) or 'le marché'
        out.append(_q('insertion:heures', '', 'moyenne', "Une clause d'insertion sociale est prévue, sans nombre d'heures repéré par lot.",
                      f"Une clause d'insertion sociale est prévue. Pouvez-vous préciser le nombre d'heures d'insertion attendu pour {cible}, "
                      "les publics éligibles et les modalités de suivi (facilitateur) ?", x['source'], x['page']))

    vues, uniques = set(), []
    for q in out:
        if q['cle'] not in vues:
            vues.add(q['cle'])
            uniques.append(q)
    return uniques


# --------------------------------------------------------------------------- vérification et compléments par l'IA
SYSTEME_IA = """Tu prépares les questions qu'une entreprise d'électricité (SIE) va poser à un acheteur public avant la date limite.
Tu disposes d'extraits du dossier de consultation [S1], [S2]… et des questions-réponses déjà publiées [Q1], [Q2]… Règles impératives :
1. Écarte une question proposée si la réponse figure déjà dans un extrait ou une Q/R publiée : cite cet extrait.
2. Garde les autres et reformule-les si besoin : courtes, précises, polies, en citant la pièce et l'article ou la page.
3. Ajoute au plus 6 questions nouvelles sur de vraies ambiguïtés, contradictions ou informations manquantes des extraits,
   chacune avec l'extrait qui la justifie. Pas de question sur le prix de SIE ni sur des choix internes à SIE.
4. N'invente rien. Réponds en français, uniquement en JSON."""


def demande_ia(questions: list[dict], extraits: list[dict], qr: list[dict], lots: str) -> str:
    blocs = '\n\n'.join(f"[S{i}] {_nom(e['source'])} — page {e['page']}\n{e['texte']}" for i, e in enumerate(extraits, 1))
    blocs_qr = '\n'.join(f"[Q{i}] Q/R n°{q.get('num')} : {(q.get('question') or '')[:300]} — Réponse : {(q.get('reponse') or '')[:400]}"
                         for i, q in enumerate(qr, 1))
    props = '\n'.join(f"- id {q['id']} (lot {q['lot'] or 'tous'}, {q['priorite']}) : {q['formulation']}" for q in questions)
    return f"""Lots auxquels SIE répond : {lots or 'tous (marché non alloti)'}

QUESTIONS PROPOSÉES PAR LES RÈGLES :
{props or '- aucune'}

Format JSON attendu :
{{"verdicts": [{{"id": 12, "decision": "garder|ecarter", "raison": "phrase courte", "formulation": "question reformulée", "sources": ["S3"]}}],
 "nouvelles": [{{"lot": "3 ou vide", "probleme": "ce qui est ambigu", "formulation": "question prête à transmettre", "priorite": "haute|moyenne|basse", "sources": ["S5"]}}]}}

QUESTIONS-RÉPONSES DÉJÀ PUBLIÉES :
{blocs_qr or 'aucune'}

EXTRAITS DU DCE :

{blocs or 'aucun'}"""


def verifier_ia(donnees: dict, ids: set, extraits: list[dict], qr: list[dict]) -> tuple[list[dict], list[dict]]:
    def sources(el):
        out = []
        for x in el.get('sources') or []:
            m = re.match(r'\s*([SQ])(\d+)', str(x))
            if not m:
                continue
            n = int(m.group(2))
            if m.group(1) == 'S' and 1 <= n <= len(extraits):
                out.append({'source': extraits[n - 1]['source'], 'page': extraits[n - 1]['page']})
            elif m.group(1) == 'Q' and 1 <= n <= len(qr):
                out.append({'source': qr[n - 1].get('source') or 'Questions-réponses', 'page': qr[n - 1].get('page'), 'qr': str(qr[n - 1].get('num'))})
        return out
    verdicts = []
    for v in donnees.get('verdicts') or []:
        try:
            qid = int(v.get('id'))
        except (TypeError, ValueError):
            continue
        if qid in ids and v.get('decision') in ('garder', 'ecarter'):
            src = sources(v)
            if v['decision'] == 'ecarter' and not src:
                continue            # écarter exige la preuve que la réponse existe déjà
            verdicts.append({'id': qid, 'decision': v['decision'], 'raison': str(v.get('raison') or '')[:300],
                             'formulation': str(v.get('formulation') or '').strip()[:1000], 'sources': src})
    nouvelles = []
    for n in (donnees.get('nouvelles') or [])[:6]:
        src = sources(n)
        if not src or not str(n.get('formulation') or '').strip():
            continue                # une question nouvelle doit s'appuyer sur un extrait réellement envoyé
        nouvelles.append({'lot': _code(n.get('lot')), 'probleme': str(n.get('probleme') or '')[:400], 'formulation': str(n['formulation']).strip()[:1000],
                          'priorite': n.get('priorite') if n.get('priorite') in PRIORITES else 'moyenne', 'sources': src})
    return verdicts, nouvelles

