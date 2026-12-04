"""Connexion, sessions et droits par rôle, de bout en bout (mode comptes locaux, puis annuaire simulé)."""
import os

import pytest

TestClient = pytest.importorskip('fastapi.testclient').TestClient


@pytest.fixture()
def srv(tmp_path_factory):
    os.environ.setdefault('SIE_DATA_DIR', str(tmp_path_factory.mktemp('sie-auth')))
    import server
    import authentification as auth
    avant = server.MODE_AUTH
    server.MODE_AUTH = 'locale'
    server.LIMITEUR.echecs.clear()
    with server.db() as cx:
        cx.execute('DELETE FROM sessions')
        cx.execute("DELETE FROM comptes WHERE identifiant LIKE 'zt%'")
        for ident, role in (('ztadmin', 'admin'), ('ztcharge', 'charge'), ('ztlecture', 'lecture')):
            cx.execute("INSERT INTO comptes(identifiant,nom,email,role,source,mot_de_passe,actif,cree) VALUES(?,?,'',?,'locale',?,1,'2026')",
                       (ident, ident.upper(), role, auth.hacher('mot-de-passe-' + ident)))
    try:
        yield server
    finally:
        server.MODE_AUTH = avant


def _client(server, ident=None):
    c = TestClient(server.app)
    if ident:
        r = c.post('/api/auth/connexion', json={'identifiant': ident, 'mot_de_passe': 'mot-de-passe-' + ident})
        assert r.status_code == 200, r.text
    return c


def test_sans_session(srv):
    c = _client(srv)
    assert c.get('/api/health').status_code == 200
    assert c.get('/api/state').status_code == 401
    r = c.get('/', follow_redirects=False)
    assert r.status_code == 303 and r.headers['location'] == '/connexion'
    assert c.get('/connexion').status_code == 200 and c.get('/static/connexion.html').status_code == 200


def test_connexion_refusee_puis_limitee(srv):
    c = _client(srv)
    for _ in range(5):
        assert c.post('/api/auth/connexion', json={'identifiant': 'ztcharge', 'mot_de_passe': 'faux-mot-de-passe'}).status_code == 401
    assert c.post('/api/auth/connexion', json={'identifiant': 'ztcharge', 'mot_de_passe': 'mot-de-passe-ztcharge'}).status_code == 429


def test_roles(srv):
    a, ch, lec = _client(srv, 'ztadmin'), _client(srv, 'ztcharge'), _client(srv, 'ztlecture')
    assert ch.get('/api/auth/moi').json()['role'] == 'charge'
    etat = ch.get('/api/state').json()
    corps = {**(etat['data'] or {}), '_versions': etat['versions']}
    assert ch.put('/api/state', json=corps).status_code == 200                  # chargé : écrit
    r = lec.put('/api/state', json=corps)
    assert r.status_code == 403 and 'lecture seule' in r.json()['detail']        # lecture : refusé
    assert lec.get('/api/state').status_code == 200
    assert ch.get('/api/comptes').status_code == 403                              # réservé aux administrateurs
    assert ch.post('/api/integrite/corriger', json={}).status_code == 403
    assert a.get('/api/comptes').status_code == 200
    # écriture venant d'un autre site : refusée
    assert ch.put('/api/state', json=corps, headers={'Origin': 'https://pirate.exemple'}).status_code == 403


def test_comptes_et_coupure_d_acces(srv):
    a, ch = _client(srv, 'ztadmin'), _client(srv, 'ztcharge')
    r = a.post('/api/comptes', json={'identifiant': 'ztnouveau', 'nom': 'Nouveau', 'role': 'lecture', 'mot_de_passe': 'court'})
    assert r.status_code == 400
    r = a.post('/api/comptes', json={'identifiant': 'ztnouveau', 'nom': 'Nouveau', 'role': 'lecture', 'mot_de_passe': 'un-mot-de-passe-long'})
    assert r.status_code == 200 and any(x['identifiant'] == 'ztnouveau' for x in r.json()['comptes'])
    assert 'mot_de_passe' not in str(r.json())
    assert a.patch('/api/comptes/ztcharge', json={'actif': False}).status_code == 200
    assert ch.get('/api/state').status_code == 401                                # session coupée aussitôt
    assert a.patch('/api/comptes/ztadmin', json={'actif': False}).status_code == 400   # pas soi-même
    assert a.patch('/api/comptes/ztadmin', json={'role': 'lecture'}).status_code == 400


def test_auteur_dans_le_journal_et_interface_par_personne(srv):
    ch, lec = _client(srv, 'ztcharge'), _client(srv, 'ztlecture')
    etat = ch.get('/api/state').json()
    data = etat['data'] or {}
    data.setdefault('state', {})['view'] = 'planning'
    assert ch.put('/api/state', json={**data, '_versions': etat['versions']}).status_code == 200
    assert (ch.get('/api/state').json()['data'] or {}).get('state', {}).get('view') == 'planning'
    assert ((lec.get('/api/state').json()['data'] or {}).get('state') or {}).get('view') != 'planning'   # sa propre vue
    ch.post('/api/auth/deconnexion')
    with srv.db() as cx:
        r = cx.execute("SELECT auteur FROM journal WHERE action='connexion' ORDER BY id DESC LIMIT 1").fetchone()
        assert r['auteur'] in ('ztcharge', 'ztlecture')
    assert ch.get('/api/state').status_code == 401                                # déconnecté


def test_mode_annuaire(srv, monkeypatch):
    srv.MODE_AUTH = 'ldap'
    monkeypatch.setattr(srv.auth, 'ldap_authentifier',
                        lambda i, m: {'nom': 'Sami G', 'email': 's@x.test', 'role': 'admin'} if (i, m) == ('ztldap', 'Bon') else None)
    c = TestClient(srv.app)
    assert c.post('/api/auth/connexion', json={'identifiant': 'SIE\\ztldap', 'mot_de_passe': 'Mauvais'}).status_code == 401
    assert c.post('/api/auth/connexion', json={'identifiant': 'SIE\\ztldap', 'mot_de_passe': 'Bon'}).status_code == 200
    assert c.get('/api/auth/moi').json()['nom'] == 'Sami G'
    with srv.db() as cx:
        assert cx.execute("SELECT source, role FROM comptes WHERE identifiant='ztldap'").fetchone()['source'] == 'annuaire'
        cx.execute("DELETE FROM comptes WHERE identifiant='ztldap'")

    def panne(i, m):
        raise srv.auth.AnnuaireErreur('injoignable')
    monkeypatch.setattr(srv.auth, 'ldap_authentifier', panne)
    assert TestClient(srv.app).post('/api/auth/connexion', json={'identifiant': 'x', 'mot_de_passe': 'y'}).status_code == 503
