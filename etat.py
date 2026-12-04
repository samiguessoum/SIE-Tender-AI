"""Décomposition de l'état de l'application en données par consultation.

Les écrans échangent avec le serveur un seul objet JSON (« l'état »). Ce module le découpe :
- une *partie* par consultation (sa ligne dans la liste des consultations, sa fiche, son contexte de travail
  et ses entrées dans les autres magasins indexés par consultation) ;
- les *référentiels* partagés (fournisseurs, équipe, réglages) ;
- l'*interface* (vue ouverte, filtres, consultation sélectionnée…), sans valeur métier.

`assembler(decomposer(etat)) == etat` pour tout état : le découpage ne perd rien, y compris les clés inconnues.

Chaque partie de consultation se range ensuite en colonnes (`vers_ligne`) et se reconstruit (`depuis_ligne`) :
c'est ce qui permet d'enregistrer, de versionner et de verrouiller chaque consultation séparément.
"""
import copy
import hashlib
import json

# Magasins indexés par consultation : chemin dans l'état. Une clé appartient à la consultation C si elle vaut C
# ou commence par « C:: » (sieMemoStore utilise « C::lot::intitulé »).
MAGASINS = (
    ('state', 'fiches'),
    ('fiches',),
    ('sieContexts',),
    ('metresStore',),
    ('sieMemoStore',),
    ('sieMemoSettings',),
    ('sieMemoActiveLot',),
    ('sieSelected',),
    ('state', 'dceImports'),
)
# Référentiels partagés entre postes (le reste, hors consultations, est de l'interface)
REFERENTIELS = ('sieSettings', 'sieSuppliers', 'sieRequests', 'sieRanges', 'sieOffers', 'sieHistory',
                'sieLocalRagConfig', 'baseCases')

# Champs d'une consultation rangés en colonnes (valeur texte uniquement ; sinon conservée dans cas_autres)
CHAMPS_CAS = {'name': 'intitule', 'client': 'acheteur', 'deadline': 'date_limite', 'lot': 'lot_libelle',
              'status': 'statut'}
CHAMPS_LOT = ('numero', 'code', 'intitule')


def canon(valeur):
    return json.dumps(valeur, ensure_ascii=False, sort_keys=True, separators=(',', ':'))


def empreinte(valeur):
    return hashlib.sha256(canon(valeur).encode('utf-8')).hexdigest()


def _cle_magasin(chemin):
    return '.'.join(chemin)


def _conteneur(etat, chemin):
    obj = etat
    for cle in chemin:
        obj = obj.get(cle) if isinstance(obj, dict) else None
    return obj if isinstance(obj, dict) else None


def _appartient(cle, cid):
    return cle == cid or cle.startswith(cid + '::')


def ids_valides(etat):
    st = etat.get('state') if isinstance(etat, dict) else None
    cas = st.get('newCases') if isinstance(st, dict) else None
    vus, ids = set(), []
    for c in cas if isinstance(cas, list) else []:
        cid = c.get('id') if isinstance(c, dict) else None
        if isinstance(cid, str) and cid and cid not in vus:
            vus.add(cid)
            ids.append(cid)
    return ids


def decomposer(etat):
    """état → (consultations {id: partie} dans l'ordre, référentiels, interface)."""
    etat = copy.deepcopy(etat)
    ids = ids_valides(etat)
    parties = {cid: {'cas': None, 'magasins': {}} for cid in ids}
    if ids:
        restants = []
        for c in etat['state']['newCases']:
            cid = c.get('id') if isinstance(c, dict) else None
            if cid in parties and parties[cid]['cas'] is None:
                parties[cid]['cas'] = c
            else:
                restants.append(c)
        etat['state']['newCases'] = restants
        for chemin in MAGASINS:
            mag = _conteneur(etat, chemin)
            if not mag:
                continue
            for cle in list(mag):
                cid = next((i for i in ids if _appartient(cle, i)), None)
                if cid is not None:
                    parties[cid]['magasins'].setdefault(_cle_magasin(chemin), {})[cle] = mag.pop(cle)
    # « fiches » à la racine double « state.fiches » : on ne garde qu'une copie quand elles sont identiques
    for p in parties.values():
        m = p['magasins']
        if 'fiches' in m and m.get('fiches') == m.get('state.fiches'):
            m['fiches'] = '=state.fiches'
    referentiels = {k: etat.pop(k) for k in REFERENTIELS if k in etat}
    return parties, referentiels, etat


def assembler(parties, referentiels, interface):
    """Inverse de decomposer : parties est un dict ordonné {id: partie}."""
    etat = copy.deepcopy(interface) if isinstance(interface, dict) else {}
    etat.update(copy.deepcopy(referentiels or {}))
    if parties:
        st = etat.setdefault('state', {})
        restants = st.get('newCases') if isinstance(st.get('newCases'), list) else []
        st['newCases'] = [copy.deepcopy(p['cas']) for p in parties.values()] + restants
        for chemin in MAGASINS:
            cle_m = _cle_magasin(chemin)
            for p in parties.values():
                entrees = p['magasins'].get(cle_m)
                if entrees is None:
                    continue
                if entrees == '=state.fiches':
                    entrees = p['magasins']['state.fiches']
                obj = etat
                for cle in chemin:
                    obj = obj.setdefault(cle, {})
                obj.update(copy.deepcopy(entrees))
    return etat


# ------------------------------------------------------------------------------------------- partie ↔ colonnes
def vers_ligne(partie):
    """Partie → (colonnes de consultations, lots [dict], décision ou None)."""
    cas = dict(partie['cas'])
    autres = {}
    ligne = {}
    for cle_js, col in CHAMPS_CAS.items():
        v = cas.pop(cle_js, None) if isinstance(cas.get(cle_js), str) else None
        ligne[col] = v
    cas.pop('id', None)
    autres.update(cas)
    # colonnes de lecture seule, pratiques pour les requêtes (la valeur d'origine reste dans cas_autres)
    ligne['montant'] = float(cas['amount']) if isinstance(cas.get('amount'), (int, float)) and not isinstance(cas.get('amount'), bool) else None
    ligne['avancement'] = int(cas['progress']) if isinstance(cas.get('progress'), (int, float)) and not isinstance(cas.get('progress'), bool) else None
    ligne['cas_autres'] = canon(autres)

    magasins = copy.deepcopy(partie['magasins'])
    cid = partie['cas']['id']
    fiches = magasins.get('state.fiches') or {}
    fiche = fiches.pop(cid) if isinstance(fiches.get(cid), dict) else None
    lots, decision = [], None
    ligne['fiche_lots'] = 0
    ligne['decision'] = None
    if isinstance(fiche, dict):
        if isinstance(fiche.get('lots'), list) and all(isinstance(l, dict) for l in fiche['lots']):
            for i, l in enumerate(fiche.pop('lots')):
                l = dict(l)
                lot = {'ordre': i}
                for ch in CHAMPS_LOT:
                    lot[ch] = l.pop(ch) if isinstance(l.get(ch), str) else None
                lot['retenu'] = int(l.pop('retenu')) if isinstance(l.get('retenu'), bool) else None
                lot['autres'] = canon(l)
                lots.append(lot)
            ligne['fiche_lots'] = 1
        if isinstance(fiche.get('decision'), str):
            ligne['decision'] = fiche.pop('decision')
            decision = {'decision': ligne['decision'], 'commentaire': fiche.get('commentaire') if isinstance(fiche.get('commentaire'), str) else ''}
    ligne['fiche'] = None if fiche is None else canon(fiche)
    ligne['contexte'] = None
    ctx = magasins.get('sieContexts')
    if isinstance(ctx, dict) and cid in ctx:
        ligne['contexte'] = canon(ctx.pop(cid))
    ligne['donnees'] = canon(magasins)
    return ligne, lots, decision


def depuis_ligne(cid, ligne, lots):
    cas = {'id': cid}
    autres = json.loads(ligne['cas_autres'] or '{}')
    for cle_js, col in CHAMPS_CAS.items():
        if ligne[col] is not None:
            cas[cle_js] = ligne[col]
    cas.update(autres)
    magasins = json.loads(ligne['donnees'] or '{}')
    if ligne['fiche'] is not None:
        fiche = json.loads(ligne['fiche'])
        if ligne['decision'] is not None:
            fiche['decision'] = ligne['decision']
        if ligne['fiche_lots']:
            liste = []
            for l in sorted(lots, key=lambda x: x['ordre']):
                d = {}
                for ch in CHAMPS_LOT:
                    if l[ch] is not None:
                        d[ch] = l[ch]
                if l['retenu'] is not None:
                    d['retenu'] = bool(l['retenu'])
                d.update(json.loads(l['autres'] or '{}'))
                liste.append(d)
            fiche['lots'] = liste
        magasins.setdefault('state.fiches', {})[cid] = fiche
    if ligne['contexte'] is not None:
        magasins.setdefault('sieContexts', {})[cid] = json.loads(ligne['contexte'])
    return {'cas': cas, 'magasins': magasins}
