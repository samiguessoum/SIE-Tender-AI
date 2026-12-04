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
        for t in ('lots', 'decisions', 'consultations', 'etat_global', 'etat_versions', 'app_state_historique'):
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
        cx.execute("INSERT INTO app_state(id,payload,updated) VALUES(1,?,'2026') ON CONFLICT(id) DO UPDATE SET payload=excluded.payload",
                   (json.dumps(_etat_type()),))
    serveur._migrer_app_state()
    assert etat.canon(_get(serveur)[0]) == etat.canon(_etat_type())
