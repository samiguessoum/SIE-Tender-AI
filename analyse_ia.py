"""Analyse du DCE assistée par IA : trois lectures ciblées, toujours sourcées.

1. fiche_lot      : ce que le CCTP du lot retenu demande (périmètre, équipements, marques imposées, exigences, interfaces).
2. regles_memoire : forme, plan imposé et contenu attendu du mémoire technique (RC et cadre de réponse).
3. qr_lot         : une phrase par question-réponse qui concerne le lot, et son impact.

Principes (mêmes règles que la rédaction du mémoire) :
- Seuls des extraits des pièces écrites de l'acheteur sont envoyés (RC, cadre de réponse, CCTP/CCTC, Q/R) :
  jamais de prix, de DPGF, de devis ni de pièce de candidature de SIE.
- Chaque élément renvoyé doit citer au moins un extrait [Sn] réellement envoyé ; sinon il est écarté.
- Un chiffre absent des extraits cités est signalé « à vérifier ».
- Le résultat est mis en cache : même lot + mêmes extraits = pas de nouvel appel.
"""
from __future__ import annotations

import hashlib
import json
import re

import redaction_ia

TACHES = {
    'fiche_lot': {
        'titre': 'Fiche du lot (CCTP)',
        'types': ('CCTP', 'CCTC'),
        'requetes': [
            "objet des travaux périmètre consistance des travaux du présent lot",
            "limites de prestations travaux à la charge du présent lot travaux exclus à la charge des autres lots interfaces",
            "matériel marque référence type ou équivalent fabricant gamme imposée",
            "tableau général basse tension armoire distribution éclairage prises courants faibles SSI alarme incendie GTB contrôle d'accès",
            "prescriptions particulières exigences normes NF C 15-100 conformité",
            "essais autocontrôles réception mise en service DOE dossier des ouvrages exécutés formation",
            "contraintes de site occupé horaires phasage nuisances coactivité",
            "dépose existant démolition réemploi évacuation déchets",
        ],
        'k': 5,
        'consigne': """Lis les extraits du CCTP et produis la fiche du lot pour l'équipe qui chiffre et rédige la réponse.
Réponds UNIQUEMENT en JSON valide, sans texte autour, au format :
{"perimetre": [...], "equipements": [...], "marques_imposees": [...], "exigences": [...], "interfaces": [...], "points_attention": [...]}
Chaque élément de liste est un objet {"texte": "phrase courte et précise", "sources": ["S3", "S7"]}.
- perimetre : ce que le lot doit réaliser (ouvrages, zones, nature des travaux).
- equipements : principaux équipements et ouvrages à fournir et poser, avec les quantités si les extraits les donnent.
- marques_imposees : marques, gammes ou références citées. Pour chacune, recopie exactement si l'extrait dit « ou équivalent » ; n'écris « sans équivalent » que si l'extrait l'exclut explicitement.
- exigences : normes, performances, essais, documents à fournir, garanties.
- interfaces : ce qui est à la charge des autres lots ou en coordination avec eux.
- points_attention : contraintes qui coûtent ou qui risquent (site occupé, travaux de nuit, phasage, dépose, délais).
Au plus 12 éléments par liste, les plus importants d'abord. N'écris rien qui ne soit pas dans les extraits.""",
    },
    'regles_memoire': {
        'titre': 'Consignes du mémoire technique',
        'types': ('RC', 'CRT', 'RC_ANNEXE'),
        'requetes': [
            "mémoire technique contenu pièces de l'offre le candidat devra",
            "nombre de pages maximum format police taille caractères annexes",
            "cadre de réponse trame imposée plan du mémoire chapitres",
            "critères sous-critères valeur technique méthodologie moyens planning sera apprécié",
        ],
        'k': 6,
        'consigne': """Lis les extraits du règlement de consultation et du cadre de réponse et dresse les consignes du mémoire technique.
Réponds UNIQUEMENT en JSON valide, sans texte autour, au format :
{"forme": [...], "plan_impose": [...], "contenu_attendu": [...]}
Chaque élément est un objet {"texte": "consigne courte et précise", "sources": ["S2"]}.
- forme : nombre de pages, format, police, annexes autorisées, format de fichier, signature.
- plan_impose : chapitres ou trame imposés, dans l'ordre (vide si aucun plan n'est imposé).
- contenu_attendu : ce que l'acheteur veut lire, critère par critère (ce qui sera apprécié).
N'écris rien qui ne soit pas dans les extraits ; si une liste n'a rien, laisse-la vide.""",
    },
    'articles_manquants': {
        'titre': 'Ouvrages du CCTP absents de la DPGF',
        'types': ('CCTP', 'CCTC'),
        'requetes': [
            "le présent lot comprend la fourniture et la pose de",
            "il sera prévu il est prévu l'entreprise devra prévoir fournir et poser",
            "tableau armoire coffret alimentation de",
            "éclairage luminaires blocs autonomes",
            "détection incendie déclencheurs diffuseurs alarme",
            "câblage VDI prises baie brassage fibre",
            "contrôle d'accès intrusion vidéosurveillance interphonie",
            "GTB comptage supervision",
            "essais mise en service DOE formation maintenance",
        ],
        'k': 4,
        'consigne': """On te donne (1) la liste des articles de la DPGF (décomposition du prix) du lot, et (2) des extraits du CCTP du même lot.
Relève les ouvrages, équipements ou prestations que le CCTP demande explicitement au lot et qui n'ont AUCUN article correspondant dans la DPGF.
Ne signale pas ce qui est couvert par un article, même formulé autrement ou regroupé (ex. « ensemble », « y compris »).
Réponds UNIQUEMENT en JSON valide, sans texte autour, au format :
{"manquants": [{"texte": "ouvrage demandé par le CCTP, avec la quantité si l'extrait la donne", "sources": ["S4"]}]}
Au plus 15 éléments, les plus coûteux d'abord. Liste vide si tout est couvert.""",
    },
    'planning': {
        'titre': 'Contraintes de planning',
        'types': ('CCTP', 'CCTC', 'CCAP', 'RC', 'PLANNING', 'AE'),
        'requetes': [
            "délai d'exécution global période de préparation durée des travaux",
            "phasage phases tranches ordre des interventions zones bâtiments niveaux",
            "site occupé maintien en exploitation continuité de service coupures",
            "horaires travaux de nuit week-end jours fériés nuisances sonores",
            "planning prévisionnel calendrier d'exécution jalons date de démarrage réception",
            "coactivité coordination autres lots ordonnancement OPC",
            "délais d'approvisionnement validation des matériels visa des études",
        ],
        'k': 4,
        'consigne': """Lis les extraits du dossier de consultation et relève tout ce qui contraint le planning des travaux du lot.
Réponds UNIQUEMENT en JSON valide, sans texte autour, au format :
{"delais": [...], "phases": [...], "contraintes": [...], "jalons": [...]}
Chaque élément est un objet {"texte": "phrase courte et précise", "sources": ["S2"]}.
- delais : délai global, période de préparation, délais partiels, délais de visa ou d'approvisionnement.
- phases : phasage, tranches, ordre imposé des zones ou bâtiments.
- contraintes : site occupé, coupures, horaires, travaux de nuit ou de week-end, coactivité.
- jalons : dates ou événements imposés (démarrage, réception partielle, mise en service, commission de sécurité).
N'écris rien qui ne soit pas dans les extraits ; si une liste n'a rien, laisse-la vide.""",
    },
    'equipe': {
        'titre': 'Moyens humains exigés (équipe projet)',
        'types': ('RC', 'CRT', 'CCAP', 'CCTC', 'CCTP'),
        'requetes': [
            "moyens humains encadrement affectés au chantier conducteur de travaux chef de chantier",
            "qualification habilitation électrique certification QUALIFELEC formation du personnel",
            "effectif équipe présence permanente sur site interlocuteur unique responsable",
            "organigramme organisation de l'équipe CV références du personnel",
            "site occupé phasage coactivité horaires travaux de nuit",
        ],
        'k': 4,
        'consigne': '',
    },
    'questions': {
        'titre': "Questions à la maîtrise d'ouvrage",
        'types': ('RC', 'CCAP', 'CRT', 'CCTC', 'CCTP'),
        'requetes': [
            "à préciser à définir sous réserve le cas échéant éventuellement si nécessaire",
            "limites de prestations à la charge de lot interfaces en coordination avec",
            "variante prestations supplémentaires éventuelles option tranche optionnelle",
            "visite obligatoire délai d'exécution période de préparation date limite",
            "quantités indicatives estimation non contractuelle à vérifier sur site",
            "contradiction différent incohérence en cas de discordance prévaut",
            "pénalités retenue de garantie avance révision des prix",
        ],
        'k': 3,
        'consigne': '',
    },
    'qr_lot': {
        'titre': 'Questions-réponses du lot',
        'types': ('QR',),
        'requetes': [],
        'k': 0,
        'consigne': """Voici des questions-réponses publiées par l'acheteur. Pour chacune, résume en une phrase ce que la réponse change pour l'entreprise, et classe son impact.
Réponds UNIQUEMENT en JSON valide, sans texte autour, au format :
{"qr": [{"num": "12", "texte": "une phrase", "impact": "chiffrage|technique|planning|administratif|aucun", "sources": ["S4"]}]}
La source est l'extrait [Sn] qui contient la question-réponse. Une réponse qui se contente de renvoyer au DCE a l'impact « aucun ».""",
    },
}

SYSTEME = """Tu assistes le service études de SIE, entreprise d'électricité (courants forts, courants faibles, sécurité incendie) qui répond à des marchés publics de travaux.
Tu lis des extraits de pièces du dossier de consultation, numérotés [S1], [S2]… Règles impératives :
1. Utilise UNIQUEMENT ces extraits. Chaque élément cite le ou les extraits d'où il vient.
2. N'invente aucun chiffre, quantité, marque, norme ou délai. Recopie-les tels qu'ils figurent dans l'extrait.
3. Sois bref et factuel, en français. Pas de conseil commercial."""

CHIFFRE = re.compile(r'(?<![\w])(\d{1,3}(?:[  ]\d{3})+|\d+(?:[,.]\d+)?)')


def selectionner(tache: str, inventaire: list[dict], lot: str | None, pages_de, qr_items: list | None = None,
                 lots_qr: dict | None = None, plafond: int = 26000) -> list[dict]:
    """Extraits à envoyer. inventaire : pièces de l'analyse (types et lots déjà corrigés) ; pages_de(relpath) → pages."""
    t = TACHES[tache]
    if tache == 'qr_lot':
        extraits = []
        for q in qr_items or []:
            lots = (lots_qr or {}).get(str(q.get('num')), [])
            if lot and lots and lot not in lots:
                continue
            texte = f"Q/R n°{q.get('num')} — Question : {q.get('question') or ''} Réponse : {q.get('reponse') or ''}"
            extraits.append({'texte': redaction_ia.analyse_dce.norm(texte)[:1200], 'source': q.get('source'), 'page': q.get('page'),
                             'num': str(q.get('num'))})
            if sum(len(e['texte']) for e in extraits) > plafond:
                break
        return extraits
    pieces = [e for e in inventaire if e['type'] in t['types'] and not e.get('doublon_de') and not e.get('ancienne_version')]
    if tache in ('fiche_lot', 'articles_manquants') and lot:
        propres = [e for e in pieces if str(e.get('lot') or '') == lot]
        pieces = propres or [e for e in pieces if not e.get('lot')]
    elif tache in ('planning', 'equipe', 'questions') and lot:
        pieces = [e for e in pieces if not e.get('lot') or str(e['lot']) == lot]      # pièces communes + pièces du lot
    extraits = []
    for e in pieces:
        extraits += redaction_ia.decouper(pages_de(e['relpath']), e['relpath'], 'dce')
    if not extraits:
        return []
    index = redaction_ia.IndexBM25(extraits)
    choisis, vus = [], set()
    for q in t['requetes']:
        for x in index.chercher(q, k=t['k']):
            cle = (x['source'], x['page'], x['texte'][:80])
            if cle not in vus:
                vus.add(cle)
                choisis.append(x)
    if not t['requetes']:
        choisis = extraits
    if tache in ('planning', 'equipe', 'questions') and qr_items:
        # Les réponses de l'acheteur précisent souvent délais, phasage et moyens : on joint celles qui en parlent
        motif = {'planning': r"d[ée]lai|planning|phas|jours|semaines|mois|d[ée]marrage|r[ée]ception|tranche",
                 'equipe': r"personnel|effectif|encadrement|habilitation|qualification|conducteur|chef de chantier",
                 'questions': r"."}[tache]
        for q in qr_items:
            lots = (lots_qr or {}).get(str(q.get('num')), [])
            if lot and lots and lot not in lots:
                continue
            texte = f"Q/R n°{q.get('num')} — Question : {q.get('question') or ''} Réponse : {q.get('reponse') or ''}"
            if tache != 'questions' and re.search(motif, texte, re.I):
                choisis.append({'texte': redaction_ia.analyse_dce.norm(texte)[:900], 'source': q.get('source') or 'Questions-réponses', 'page': q.get('page')})
    sortie, total = [], 0
    for x in choisis:
        if total + len(x['texte']) > plafond:
            break
        total += len(x['texte'])
        sortie.append({k: x[k] for k in ('texte', 'source', 'page')})
    return sortie


def demande(tache: str, extraits: list[dict], lot: str | None, intitule_lot: str = '', contexte: str = '') -> str:
    blocs = [f"[S{i}] {e['source'].rsplit('/', 1)[-1]} — page {e['page']}\n{e['texte']}" for i, e in enumerate(extraits, 1)]
    tete = f"Lot concerné : {lot} {intitule_lot}".strip() if lot else 'Marché non alloti ou lot non précisé.'
    ctx = f"\n\nARTICLES DE LA DPGF (désignations seules) :\n{contexte}" if contexte else ''
    return f"{tete}\n\n{TACHES[tache]['consigne']}{ctx}\n\nEXTRAITS DU CCTP :\n\n" + '\n\n'.join(blocs)


def empreinte(tache: str, extraits: list[dict], lot: str | None, modele: str, contexte: str = '') -> str:
    h = hashlib.sha256()
    h.update(json.dumps([tache, lot, modele, contexte, [(e['source'], e['page'], e['texte']) for e in extraits]], ensure_ascii=False).encode())
    return h.hexdigest()


def _json(texte: str) -> dict:
    t = texte.strip()
    t = re.sub(r'^```(?:json)?\s*|\s*```$', '', t)
    debut, fin = t.find('{'), t.rfind('}')
    if debut < 0 or fin < 0:
        raise ValueError("Réponse de l'IA illisible (JSON attendu)")
    return json.loads(t[debut:fin + 1])


def verifier(donnees: dict, extraits: list[dict]) -> tuple[dict, dict]:
    """Garde les éléments qui citent un extrait envoyé ; signale les chiffres absents des extraits cités."""
    propre, ecartes, suspects = {}, 0, 0
    for cle, liste in donnees.items():
        if not isinstance(liste, list):
            continue
        garde = []
        for el in liste[:60 if cle == 'qr' else 20]:      # toutes les Q/R du lot ; 20 éléments au plus ailleurs
            if not isinstance(el, dict) or not str(el.get('texte') or '').strip():
                continue
            ids = [int(m) for s in (el.get('sources') or []) for m in re.findall(r'\d+', str(s))]
            ids = [n for n in ids if 1 <= n <= len(extraits)]
            if not ids:
                ecartes += 1
                continue
            texte = re.sub(r'\s*\[S\d+\]', '', str(el['texte'])).strip()[:400]
            cites = ' '.join(extraits[n - 1]['texte'] for n in ids)
            nombres = {re.sub(r'[\s ]', '', n).replace(',', '.') for n in CHIFFRE.findall(cites)}
            douteux = [n for n in CHIFFRE.findall(texte) if re.sub(r'[\s ]', '', n).replace(',', '.') not in nombres
                       and not (len(n) == 1)]
            suspects += bool(douteux)
            sortie = {'texte': texte, 'sources': [{'source': extraits[n - 1]['source'], 'page': extraits[n - 1]['page']} for n in dict.fromkeys(ids)]}
            if douteux:
                sortie['a_verifier'] = douteux[:5]
            if cle == 'marques_imposees' and (re.search(r"sans mention d'[ée]quivalent|impos[ée]e?s?(?! ou)|sans [ée]quivalent", texte, re.I)
                                              or not re.search(r"[ée]quivalent", texte, re.I)):
                # l'IA dit « imposée » : vérifier que l'extrait cité ne dit pas « ou équivalent » juste après la marque
                for marque in re.findall(r"\b[A-Z][A-Za-z]{2,}\b", texte):
                    if _equivalent_admis(marque, texte, cites):
                        sortie['alerte'] = f"Le CCTP cité indique « {marque} … ou équivalent » : la marque n'est pas imposée."
                        suspects += 1
                        break
            for k in ('num', 'impact'):
                if el.get(k) is not None:
                    sortie[k] = str(el[k])[:20]
            garde.append(sortie)
        propre[cle] = garde
    return propre, {'elements_ecartes_sans_source': ecartes, 'elements_avec_chiffre_a_verifier': suspects}


def _equivalent_admis(marque: str, texte: str, cites: str) -> bool:
    """Vrai si, dans le passage cité, la phrase qui parle de CET équipement (même marque + mêmes références) dit « ou équivalent »."""
    reperes = {m.lower() for m in re.findall(r"\b[A-Za-z0-9][\w-]{2,}\b", texte) if m.lower() != marque.lower() and (any(c.isdigit() for c in m) or m[:1].isupper())}
    meilleure, score = None, -1
    for occ in re.finditer(r'\b' + re.escape(marque) + r'\b', cites):   # marque écrite telle quelle (pas « centrale » pour « Centrale »)
        debut = max(cites.rfind('.', 0, occ.start()), cites.rfind('•', 0, occ.start()), cites.rfind('■', 0, occ.start()), 0)
        fins = [i for i in (cites.find('.', occ.end()), cites.find('•', occ.end()), cites.find('■', occ.end())) if i >= 0]
        phrase = cites[debut:min(fins) if fins else len(cites)]
        sc = sum(1 for r in reperes if r in phrase.lower())
        if sc > score:
            meilleure, score = phrase, sc
    return bool(meilleure and re.search(r"ou (?:techniquement )?[ée]quivalent", meilleure, re.I))


def executer(fournisseur, tache: str, extraits: list[dict], lot: str | None, intitule_lot: str = '', contexte: str = '') -> dict:
    if not extraits:
        raise ValueError({'fiche_lot': "Aucun CCTP lisible pour ce lot.", 'articles_manquants': "Aucun CCTP lisible pour ce lot.", 'regles_memoire': "Aucun RC ni cadre de réponse lisible.",
                          'qr_lot': "Aucune question-réponse pour ce lot."}[tache])
    if tache == 'articles_manquants' and not contexte:
        raise ValueError("Reprendre d'abord les articles de la DPGF dans Chiffrage & métrés.")
    texte_demande = demande(tache, extraits, lot, intitule_lot, contexte)
    r = fournisseur.generer(SYSTEME, texte_demande)
    try:
        donnees = _json(r['texte'])
    except (ValueError, json.JSONDecodeError):
        raise RuntimeError("L'IA n'a pas renvoyé un résultat exploitable. Relancer.")
    propre, controle = verifier(donnees, extraits)
    return {'tache': tache, 'titre': TACHES[tache]['titre'], 'lot': lot, 'resultat': propre, 'controle': controle,
            'modele': r.get('modele'), 'fournisseur': getattr(fournisseur, 'nom', ''), 'usage': r.get('usage', {}),
            'extraits': len(extraits), 'caracteres_envoyes': len(texte_demande)}


# --------------------------------------------------------------------------- informations de la consultation non trouvées par les règles
CHAMPS = {   # clé : (libellé, format attendu, requête de recherche)
    'reference': ("Référence ou numéro de la consultation", "tel qu'écrit (ex. MX25-132, 2026-AO-041)", "référence numéro de la consultation marché procédure n°"),
    'objet': ("Objet du marché", "une phrase", "objet de la consultation du marché travaux de"),
    'procedure': ("Type de procédure", "ex. Appel d'offres ouvert, Procédure adaptée", "procédure adaptée appel d'offres ouvert article R2123 R2124 code de la commande publique"),
    'acheteur': ("Acheteur (pouvoir adjudicateur)", "nom de l'organisme", "pouvoir adjudicateur acheteur maître d'ouvrage identification de l'acheteur"),
    'contact': ("Contact de l'acheteur", "nom, fonction, téléphone ou courriel", "renseignements contact adresse courriel téléphone service"),
    'lieu': ("Lieu d'exécution", "adresse ou site", "lieu d'exécution adresse du site des travaux"),
    'date_limite': ("Date limite de remise des offres", "JJ/MM/AAAA à HHhMM", "date limite de remise des offres plis heure"),
    'date_limite_questions': ("Date limite des questions", "JJ/MM/AAAA ou « N jours avant la remise »", "questions des candidats renseignements complémentaires au plus tard jours avant"),
    'visite': ("Visite du site", "« oui » si obligatoire, « non » sinon, avec les modalités", "visite du site obligatoire facultative attestation de visite rendez-vous"),
    'validite_offres': ("Durée de validité des offres", "ex. 120 jours", "délai de validité des offres jours"),
    'delai_execution': ("Délai d'exécution", "ex. 18 mois", "délai d'exécution durée du marché mois période de préparation"),
    'forme_prix': ("Forme et variation des prix", "ex. Prix global et forfaitaire, révisable", "forme du prix global forfaitaire unitaire révisables actualisables fermes"),
    'variantes': ("Variantes", "« Autorisées », « Non autorisées » ou « Imposées »", "variantes autorisées interdites prestations supplémentaires éventuelles"),
    'memoire_pages': ("Limite du mémoire technique", "ex. 20 pages", "mémoire technique nombre de pages maximum limité"),
    'moa': ("Maître d'ouvrage", "nom", "maître d'ouvrage"),
    'moe': ("Maître d'œuvre", "nom", "maître d'œuvre maîtrise d'œuvre"),
    'architecte': ("Architecte", "nom", "architecte"),
    'sps': ("Coordonnateur SPS", "nom", "coordonnateur sécurité protection de la santé SPS"),
    'ssi': ("Coordonnateur SSI", "nom", "coordonnateur système de sécurité incendie SSI"),
    'controleur_technique': ("Contrôleur technique", "nom", "contrôleur technique contrôle technique bureau de contrôle"),
    'opc': ("OPC", "nom", "ordonnancement pilotage coordination OPC"),
}
TYPES_CHAMPS = ('RC', 'CCAP', 'AE', 'CRT', 'RC_ANNEXE')

SYSTEME_CHAMPS = """Tu relèves des informations dans le dossier de consultation d'un marché public de travaux, à partir d'extraits numérotés [S1], [S2]…
Règles impératives : la valeur est recopiée telle qu'elle figure dans l'extrait (chiffres, dates, noms) ; chaque valeur cite l'extrait
d'où elle vient et une citation exacte et courte de cet extrait ; si l'information n'est pas dans les extraits, renvoie null. Uniquement du JSON."""


def selectionner_champs(manquants: list[str], inventaire: list[dict], pages_de, plafond: int = 18000) -> list[dict]:
    pieces = [e for e in inventaire if e['type'] in TYPES_CHAMPS and not e.get('doublon_de') and not e.get('ancienne_version')]
    extraits = []
    for e in pieces:
        extraits += redaction_ia.decouper(pages_de(e['relpath']), e['relpath'], 'dce')
    if not extraits:
        return []
    index = redaction_ia.IndexBM25(extraits)
    choisis, vus, total = [], set(), 0
    for k in manquants:
        for x in index.chercher(CHAMPS[k][2], k=3):
            cle = (x['source'], x['page'], x['texte'][:80])
            if cle in vus or total + len(x['texte']) > plafond:
                continue
            vus.add(cle)
            total += len(x['texte'])
            choisis.append({k2: x[k2] for k2 in ('texte', 'source', 'page')})
    return choisis


def demande_champs(manquants: list[str], extraits: list[dict]) -> str:
    blocs = '\n\n'.join(f"[S{i}] {e['source'].rsplit('/', 1)[-1]} — page {e['page']}\n{e['texte']}" for i, e in enumerate(extraits, 1))
    liste = '\n'.join(f'- {k} : {CHAMPS[k][0]} ({CHAMPS[k][1]})' for k in manquants)
    return f"""Informations à relever :
{liste}

Format JSON attendu :
{{"champs": [{{"cle": "delai_execution", "valeur": "24 mois", "source": "S3", "citation": "délai d'exécution des travaux est fixé à vingt-quatre (24) mois"}}]}}
Une entrée par information trouvée ; n'écris pas les informations absentes des extraits.

EXTRAITS :

{blocs}"""


def _simple(t: str) -> str:
    return re.sub(r'\s+', ' ', redaction_ia.analyse_dce.sans_accents(str(t or '')).lower().replace('’', "'"))


def verifier_champs(donnees: dict, manquants: list[str], extraits: list[dict]) -> tuple[list[dict], int]:
    """Garde une valeur seulement si l'extrait cité existe, contient la citation, et contient ses chiffres et l'essentiel de ses mots."""
    out, rejetes = [], 0
    for c in donnees.get('champs') or []:
        if not isinstance(c, dict) or c.get('cle') not in manquants or not str(c.get('valeur') or '').strip():
            continue
        m = re.search(r'\d+', str(c.get('source') or ''))
        n = int(m.group(0)) if m else 0
        if not 1 <= n <= len(extraits):
            rejetes += 1
            continue
        ext, val, cit = _simple(extraits[n - 1]['texte']), str(c['valeur']).strip()[:300], _simple(c.get('citation'))
        v = _simple(val)
        chiffres_ok = all(x in re.sub(r'\s', '', ext) for x in re.findall(r'\d+', re.sub(r'\s', '', v)))
        mots = [w for w in re.findall(r"[a-z]{4,}", v) if w not in ('jours', 'mois', 'semaines', 'avant', 'remise', 'autorisees', 'non')]
        mots_ok = not mots or sum(w in ext for w in mots) / len(mots) >= 0.6
        cit_ok = len(cit) >= 12 and (cit in ext or sum(w in ext for w in cit.split()) / max(1, len(cit.split())) >= 0.8)
        if c['cle'] == 'visite':
            chiffres_ok, mots_ok = True, 'visite' in ext
        if c['cle'] == 'variantes':
            mots_ok = 'variante' in ext
        if not (chiffres_ok and mots_ok and cit_ok):
            rejetes += 1
            continue
        out.append({'cle': c['cle'], 'libelle': CHAMPS[c['cle']][0], 'valeur': val, 'source': extraits[n - 1]['source'],
                    'page': extraits[n - 1]['page'], 'citation': str(c.get('citation') or '')[:300]})
    return out, rejetes
