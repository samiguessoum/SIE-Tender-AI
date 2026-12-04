"""État décomposé en tables : aller-retour sans perte et enregistrement concurrent de plusieurs postes."""
import copy
import json
import os

import pytest

import etat


def _etat_type():
    fiche = {'reference': 'MX', 'objet': 'Rénovation', 'decision': '', 'commentaire': '',
             'lots': [{'numero': 'Lot 3', 'intitule': 'Électricité', 'code': 'L3', 'retenu': True},
                      {'numero': 'Lot 4', 'intitule': 'CVC', 'code': 'L4', 'retenu': False, 'note': 'x'}]}
    return {
        'state': {'view': 'final', 'selected': 0, 'newCases': [
            {'id': 'MX', 'name': 'Rénovation', 'client': 'X', 'deadline': '12/10/2026', 'lot': 'Lot 3', 'amount': 0, 'progress': 0, 'status': 'Nouveau'},
            {'id': 'TF', 'name': 'Souricière', 'client': 'Y', 'deadline': '', 'lot': '', 'amount': 12.5, 'progress': 10, 'status': 'En cours'}],
            'fiches': {'MX': fiche, 'TF': {'reference': 'TF', 'decision': 'GO'}}, 'dceImports': {}, 'lines': []},
        'fiches': {'MX': copy.deepcopy(fiche), 'TF': {'reference': 'TF', 'decision': 'GO'}},
        'sieContexts': {'MX': {'docs': [{'id': 'd1'}], 'validations': {'tech': True}}, 'TF': {'docs': []}},
        'sieMemoStore': {'MX::Lot 3::Électricité': {'texte': 'a'}}, 'sieMemoSettings': {'MX': {'mode': 'criteres'}},
        'metresStore': {}, 'sieSettings': {'suppliers': [{'id': 'F1', 'name': 'Fournisseur'}], 'users': []},
        'sieAlerts': [], 'sieLocalRagConfig': {'mode': 'off'},
    }


def _aller_retour(e):
    parties, ref, itf = etat.decomposer(e)
    reconstruites = {}
    for cid, p in parties.items():
        ligne, lots, _ = etat.vers_ligne(p)
        reconstruites[cid] = etat.depuis_ligne(cid, ligne, lots)
    return etat.assembler(reconstruites, ref, itf)


@pytest.mark.parametrize('e', [
    {}, _etat_type(),
    {'state': {'lines': []}, 'sieContexts': {'AO1': {}}, 'fiches': {}},
    {'state': {'newCases': [{'id': 'A'}, {'id': 'A'}, {'x': 1}, {'id': ''}], 'fiches': {'A': None, 'B': {}}}, 'fiches': {'A': {'decision': 'GO'}}},
    {'state': {'newCases': [{'id': 'A', 'name': 5, 'amount': True, 'lot': None}],
               'fiches': {'A': {'lots': [{'retenu': 'oui', 'numero': 3}, {'retenu': False}], 'decision': None}}},
     'sieMemoStore': {'A::1': {}, 'AB::2': 1}, 'sieContexts': {'A': None}},
])
def test_decomposition_sans_perte(e):
    assert etat.canon(_aller_retour(e)) == etat.canon(e)


def test_lignes_et_lots():
    parties, ref, _ = etat.decomposer(_etat_type())
    ligne, lots, decision = etat.vers_ligne(parties['MX'])
    assert ligne['intitule'] == 'Rénovation' and ligne['acheteur'] == 'X' and ligne['fiche_lots'] == 1
    assert [(l['numero'], l['retenu']) for l in lots] == [('Lot 3', 1), ('Lot 4', 0)]
    assert decision == {'decision': '', 'commentaire': ''}
    assert ref['sieSettings']['suppliers'][0]['id'] == 'F1'


# ------------------------------------------------------------------------------- enregistrement par consultation
@pytest.fixture()
def serveur(tmp_path_factory):
    os.environ.setdefault('SIE_DATA_DIR', str(tmp_path_factory.mktemp('sie-etat')))
    import server
    with server.db() as cx:
        for t in ('lots', 'decisions', 'consultations', 'fournisseur_contacts', 'fournisseurs', 'utilisateurs', 'visiteurs',
                  'etat_global', 'etat_versions', 'app_state_historique'):
            cx.execute('DELETE FROM ' + t)
    return server


def _put(server, e, base=None, confirme=False):
    with server.LOCK, server.db() as cx:
        return server._etat_enregistrer(cx, copy.deepcopy(e), base, confirme)


def _get(server):
    with server.db() as cx:
        return server._etat_charger(cx)


def test_deux_postes_sur_deux_consultations(serveur):
    _put(serveur, _etat_type())
    a, va = _get(serveur)
    b, vb = _get(serveur)
    a['sieContexts']['MX']['validations']['tech'] = False           # poste A : MX
    r = _put(serveur, a, va)
    assert r['ecrites'] == ['c:MX'] and not r['conflits']
    b['state']['fiches']['TF']['objet'] = 'Palais'                  # poste B : TF, avec une copie périmée de MX
    b['fiches']['TF']['objet'] = 'Palais'
    r = _put(serveur, b, vb)
    assert r['ecrites'] == ['c:TF'] and not r['conflits']
    final, _ = _get(serveur)
    assert final['sieContexts']['MX']['validations']['tech'] is False and final['state']['fiches']['TF']['objet'] == 'Palais'


def test_conflit_sur_la_meme_consultation(serveur):
    _put(serveur, _etat_type())
    a, va = _get(serveur)
    b, vb = _get(serveur)
    a['state']['newCases'][0]['name'] = 'Version A'
    assert _put(serveur, a, va)['ecrites'] == ['c:MX']
    b['state']['newCases'][0]['name'] = 'Version B'
    r = _put(serveur, b, vb)
    assert r['conflits'] == ['c:MX'] and r['ecrites'] == []
    assert _get(serveur)[0]['state']['newCases'][0]['name'] == 'Version A'


def test_creation_et_suppression_par_un_autre_poste(serveur):
    _put(serveur, _etat_type())
    a, va = _get(serveur)
    b, vb = _get(serveur)
    a['state']['newCases'].append({'id': 'NV', 'name': 'Nouvelle'})
    assert _put(serveur, a, va)['ecrites'] == ['c:NV']
    _put(serveur, b, vb)                                            # B ne connaît pas NV : elle reste
    ids = [c['id'] for c in _get(serveur)[0]['state']['newCases']]
    assert ids == ['MX', 'TF', 'NV']
    a, va = _get(serveur)
    a['state']['newCases'] = [c for c in a['state']['newCases'] if c['id'] != 'TF']
    del a['state']['fiches']['TF'], a['fiches']['TF'], a['sieContexts']['TF']
    assert 'c:TF' in _put(serveur, a, va)['ecrites']
    assert not _put(serveur, b, vb)['ecrites']                       # B, inchangé, ne la recrée pas
    assert [c['id'] for c in _get(serveur)[0]['state']['newCases']] == ['MX', 'NV']


def test_garde_fou_fichiers_et_historique(serveur):
    _put(serveur, _etat_type())
    with serveur.db() as cx:
        cx.execute("INSERT INTO documents(id,consultation,category,relpath,filename,storepath,size,sha256,created) "
                   "VALUES('ztest','TF','dce','RC.pdf','RC.pdf','/x',1,'s','2026')")
    try:
        e, v = _get(serveur)
        e['state']['newCases'] = e['state']['newCases'][:1]
        with pytest.raises(serveur.HTTPException) as err:
            _put(serveur, e, v)
        assert err.value.status_code == 409
        _put(serveur, e, v, confirme=True)
        with serveur.db() as cx:
            assert cx.execute("SELECT COUNT(*) AS n FROM app_state_historique").fetchone()['n'] >= 1
    finally:
        with serveur.db() as cx:
            cx.execute("DELETE FROM documents WHERE id='ztest'")


def test_decisions_historisees(serveur):
    _put(serveur, _etat_type())
    for d in ('GO', 'NO GO', 'NO GO'):
        e, v = _get(serveur)
        e['state']['fiches']['MX']['decision'] = d
        e['fiches']['MX']['decision'] = d
        _put(serveur, e, v)
    with serveur.db() as cx:
        assert [r['decision'] for r in cx.execute("SELECT decision FROM decisions WHERE consultation='MX' ORDER BY id")] == ['GO', 'NO GO']
        assert cx.execute("SELECT decision FROM consultations WHERE id='MX'").fetchone()['decision'] == 'NO GO'
        assert cx.execute("SELECT COUNT(*) AS n FROM lots WHERE consultation='MX'").fetchone()['n'] == 2


def test_migration_depuis_l_ancien_etat(serveur):
    with serveur.db() as cx:
        cx.execute('CREATE TABLE IF NOT EXISTS app_state (id INTEGER PRIMARY KEY CHECK (id = 1), payload TEXT NOT NULL, updated TEXT NOT NULL)')
        cx.execute("INSERT INTO app_state(id,payload,updated) VALUES(1,?,'2026')", (json.dumps(_etat_type()),))
    serveur._migrer_app_state()
    assert etat.canon(_get(serveur)[0]) == etat.canon(_etat_type())
    with serveur.db() as cx:
        assert not cx.colonnes('app_state')                                  # ancienne table retirée…
        h = cx.execute('SELECT payload FROM app_state_historique ORDER BY id DESC LIMIT 1').fetchone()
        assert json.loads(h['payload']) == _etat_type()                     # … après archivage dans l'historique


@pytest.mark.parametrize('ref', [
    {}, {'sieSettings': {}}, _etat_type(),
    {'sieSettings': {'suppliers': [{'id': 'F1', 'name': 'A', 'contacts': [{'id': 'c', 'name': 'N', 'x': 1}, {'phone': 3}]},
                                   {'id': 'F2', 'contacts': 'texte'}, {'id': 'F1', 'name': 'doublon'}, {'name': 'sans id'}],
                     'users': [{'id': 'U1', 'first': 'Sami', 'last': 'G', 'login': 'sg'}], 'visitors': [], 'entreprise': {'ca': [1]}}},
])
def test_listes_sans_perte(ref):
    # (les éléments sans identifiant ou en double, que l'interface ne crée pas, sont replacés en fin de liste)
    elements, reste = etat.decomposer_listes(ref)
    reconstruits = {}
    for cle, el in elements.items():
        p, xid = cle.split(':', 1)
        ligne, enfants = etat.element_vers_ligne(p, el)
        reconstruits[cle] = etat.element_depuis_ligne(p, xid, ligne, enfants)
    assert etat.canon(etat.assembler_listes(reconstruits, reste)) == etat.canon(ref)


def _avec_referentiels():
    e = _etat_type()
    e['sieSettings'] = {'suppliers': [
        {'id': 'F1', 'name': 'Lumi Distribution', 'specialties': 'Éclairage', 'status': 'Actif',
         'contacts': [{'id': 'F1c', 'name': 'Claire', 'role': 'Devis', 'email': 'c@x.test', 'phone': ''}]},
        {'id': 'F2', 'name': 'Câbles & Co', 'specialties': 'Câbles', 'status': 'Actif', 'contacts': []}],
        'users': [{'id': 'U1', 'first': 'Sami', 'last': 'G', 'login': 'sguessoum', 'role': 'Chargé d’affaires', 'status': 'Actif'}],
        'visitors': [], 'entreprise': {'raison': 'SIE'}}
    return e


def test_fournisseurs_en_tables_et_deux_postes(serveur):
    _put(serveur, _avec_referentiels())
    with serveur.db() as cx:
        assert [r['nom'] for r in cx.execute('SELECT nom FROM fournisseurs ORDER BY ordre')] == ['Lumi Distribution', 'Câbles & Co']
        assert cx.execute("SELECT email FROM fournisseur_contacts WHERE fournisseur_id='F1'").fetchone()['email'] == 'c@x.test'
        assert cx.execute("SELECT identifiant FROM utilisateurs WHERE id='U1'").fetchone()['identifiant'] == 'sguessoum'
    a, va = _get(serveur)
    b, vb = _get(serveur)
    assert 'f:F1' in va and 'u:U1' in va
    a['sieSettings']['suppliers'][0]['contacts'][0]['phone'] = '01 02'       # A : contact de F1
    assert _put(serveur, a, va)['ecrites'] == ['f:F1']
    b['sieSettings']['suppliers'].append({'id': 'F3', 'name': 'Nouveau', 'contacts': []})   # B : nouveau fournisseur
    b['sieSettings']['entreprise']['raison'] = 'S.I.E'                                     # et réglage entreprise
    r = _put(serveur, b, vb)
    assert sorted(r['ecrites']) == ['f:F3', 'referentiels'] and not r['conflits']
    final, _ = _get(serveur)
    s = final['sieSettings']
    assert [f['id'] for f in s['suppliers']] == ['F1', 'F2', 'F3'] and s['suppliers'][0]['contacts'][0]['phone'] == '01 02'
    assert s['entreprise']['raison'] == 'S.I.E'
    b['sieSettings']['suppliers'][0]['name'] = 'Autre nom'                    # B modifie F1 avec une copie périmée
    assert 'f:F1' in _put(serveur, b, r['versions'] | {'f:F1': vb['f:F1']})['conflits']


def test_devis_relies_a_la_fiche_fournisseur(serveur):
    _put(serveur, _avec_referentiels())
    with serveur.db() as cx:
        cx.execute("DELETE FROM devis WHERE consultation='ZREL'")
        cx.execute("INSERT INTO devis(consultation,lot,fournisseur,created) VALUES('ZREL','3','  lumi   DISTRIBUTION ','2026')")
        cx.execute("INSERT INTO devis(consultation,lot,fournisseur,created) VALUES('ZREL','3','Inconnu SARL','2026')")
        serveur._relier_fournisseurs(cx)
        assert [r['fournisseur_id'] for r in cx.execute("SELECT fournisseur_id FROM devis WHERE consultation='ZREL' ORDER BY id")] == ['F1', None]
        cx.execute("DELETE FROM devis WHERE consultation='ZREL'")


def test_migration_des_referentiels_deja_dans_etat_global(serveur):
    # base mise à jour à l'étape précédente : fournisseurs encore dans le JSON des référentiels
    e = _avec_referentiels()
    _put(serveur, {k: v for k, v in e.items() if k != 'sieSettings'})
    with serveur.db() as cx:
        cx.execute("UPDATE etat_global SET contenu=? WHERE cle='referentiels'",
                   (etat.canon({**json.loads(cx.execute("SELECT contenu FROM etat_global WHERE cle='referentiels'").fetchone()['contenu']),
                                'sieSettings': e['sieSettings']}),))
    serveur._migrer_app_state()
    with serveur.db() as cx:
        assert cx.execute('SELECT COUNT(*) AS n FROM fournisseurs').fetchone()['n'] == 2
        assert 'suppliers' not in json.loads(cx.execute("SELECT contenu FROM etat_global WHERE cle='referentiels'").fetchone()['contenu'])['sieSettings'] or \
            json.loads(cx.execute("SELECT contenu FROM etat_global WHERE cle='referentiels'").fetchone()['contenu'])['sieSettings']['suppliers'] == []
    assert etat.canon(_get(serveur)[0]) == etat.canon(e)


# ------------------------------------------------------------------------------------------------ intégrité
class _Req:
    def __init__(self, corps):
        self.corps = corps

    async def json(self):
        return self.corps


def _corriger(server, code, cle):
    import asyncio
    return asyncio.run(server.integrite_corriger(_Req({'code': code, 'cle': cle})))


def test_lots_gardent_leur_identifiant(serveur):
    _put(serveur, _etat_type())
    with serveur.db() as cx:
        avant = {r['code']: r['id'] for r in cx.execute("SELECT id, code FROM lots WHERE consultation='MX'")}
    e, v = _get(serveur)
    lots = e['state']['fiches']['MX']['lots']
    lots.reverse()                                       # ordre inversé, lot 3 renommé, un lot ajouté
    lots[1]['intitule'] = 'Électricité CFO/CFA'
    lots.append({'numero': 'Lot 9', 'code': 'L9', 'intitule': 'Nouveau', 'retenu': False})
    e['fiches']['MX'] = e['state']['fiches']['MX']
    _put(serveur, e, v)
    with serveur.db() as cx:
        apres = {r['code']: r['id'] for r in cx.execute("SELECT id, code FROM lots WHERE consultation='MX'")}
    assert apres['L3'] == avant['L3'] and apres['L4'] == avant['L4'] and 'L9' in apres


def test_suppression_complete_d_une_consultation(serveur):
    _put(serveur, _etat_type())
    with serveur.db() as cx:
        cx.execute("INSERT INTO articles(consultation,lot,ordre,designation,updated) VALUES('TF','3',1,'Câble','2026')")
        cx.execute("INSERT INTO plannings(consultation,lot,duree,updated) VALUES('TF','3',10,'2026')")
    (serveur.FILES / 'TF').mkdir(parents=True, exist_ok=True)
    (serveur.FILES / 'TF' / 'x').write_bytes(b'x')
    with pytest.raises(serveur.HTTPException):
        serveur.consultation_supprimer('TF', confirmation='autre')
    r = serveur.consultation_supprimer('TF', confirmation='TF')
    assert r['supprime']['articles'] == 1 and r['supprime']['plannings'] == 1
    assert not (serveur.FILES / 'TF').exists()
    e, v = _get(serveur)
    assert [c['id'] for c in e['state']['newCases']] == ['MX'] and 'TF' not in e['sieContexts'] and 'c:TF' not in v
    with serveur.db() as cx:
        assert cx.execute("SELECT COUNT(*) AS n FROM lots WHERE consultation='TF'").fetchone()['n'] == 0


def test_controle_d_integrite_et_corrections(serveur):
    _put(serveur, _avec_referentiels())
    with serveur.db() as cx:
        for t in ('articles', 'demandes_prix', 'devis', 'documents'):
            cx.execute(f"DELETE FROM {t} WHERE consultation IN ('MX','ZORPH')")
        cx.execute("INSERT INTO articles(consultation,lot,ordre,designation,updated) VALUES('ZORPH','1',1,'Reste','2026')")
        cx.execute("INSERT INTO articles(consultation,lot,ordre,designation,updated) VALUES('MX','7',1,'Lot inconnu','2026')")
        did = cx.execute("INSERT INTO demandes_prix(consultation,lot,fournisseur_id,fournisseur,created,updated) "
                         "VALUES('MX','L3','DISPARU','Azertop','2026','2026')").lastrowid
        cx.execute("INSERT INTO documents(id,consultation,category,relpath,filename,storepath,size,sha256,created) "
                   "VALUES('zmanque','MX','dce','RC.pdf','RC.pdf','MX/zmanque',1,'s','2026')")
        cx.execute("INSERT INTO documents(id,consultation,category,relpath,filename,storepath,size,sha256,created) "
                   "VALUES('zarch','ARCHIVES-SIE','memoire','M.pdf','M.pdf','ARCHIVES-SIE/zarch',1,'s','2026')")
    groupes = {g['code']: g for g in serveur.integrite()['groupes']}
    assert 'ARCHIVES-SIE' not in [e['cle'] for e in groupes['consultation_absente']['elements']]   # bibliothèque des mémoires
    assert 'ZORPH' in [e['cle'] for e in groupes['consultation_absente']['elements']]
    assert any(e['cle'] == 'MX|articles|7' for e in groupes['lot_inconnu']['elements'])
    assert f'demande|{did}' in [e['cle'] for e in groupes['fournisseur_introuvable']['elements']]
    assert 'zmanque' in [e['cle'] for e in groupes['fichier_manquant']['elements']]
    assert _corriger(serveur, 'consultation_absente', 'ZORPH')['corrige'] == {'articles': 1}
    _corriger(serveur, 'fournisseur_introuvable', f'demande|{did}')
    _corriger(serveur, 'fichier_manquant', 'zmanque')
    with pytest.raises(serveur.HTTPException):
        _corriger(serveur, 'lot_inconnu', 'MX|articles|7')            # signalé seulement, jamais corrigé d'office
    groupes = {g['code']: g for g in serveur.integrite()['groupes']}
    assert not groupes['consultation_absente']['elements'] or 'ZORPH' not in [e['cle'] for e in groupes['consultation_absente']['elements']]
    assert not any(e['cle'] == f'demande|{did}' for e in groupes['fournisseur_introuvable']['elements'])
    with serveur.db() as cx:
        assert cx.execute('SELECT fournisseur FROM demandes_prix WHERE id=?', (did,)).fetchone()['fournisseur'] == 'Azertop'
        cx.execute("DELETE FROM articles WHERE consultation='MX'")
        cx.execute('DELETE FROM demandes_prix WHERE id=?', (did,))
        cx.execute("DELETE FROM documents WHERE id='zarch'")


def test_chemins_de_fichiers_relatifs(serveur):
    import pathlib
    src = pathlib.Path(serveur.TEMP) / 'essai.txt'
    src.write_bytes(b'abc')
    row = serveur.record_document('MX', 'dce', 'DCE/essai.txt', src)
    with serveur.db() as cx:
        d = cx.execute('SELECT * FROM documents WHERE id=?', (row['id'],)).fetchone()
        assert d['storepath'] == f"MX/{row['id']}" and serveur._chemin(d).read_bytes() == b'abc'
        cx.execute('DELETE FROM documents WHERE id=?', (row['id'],))
