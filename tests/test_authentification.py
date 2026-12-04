"""Connexion et rôles : logique pure, annuaire simulé (aucun vrai contrôleur de domaine n'est appelé)."""
import sys
import types

import pytest

import authentification as auth


def test_mots_de_passe():
    h = auth.hacher('un mot de passe long')
    assert h.startswith('scrypt$') and 'un mot de passe' not in h
    assert auth.verifier('un mot de passe long', h) and not auth.verifier('autre', h) and not auth.verifier('x', 'nimporte')
    assert auth.mot_de_passe_valable('court') and auth.mot_de_passe_valable('douze caract') is None


@pytest.mark.parametrize('saisie, attendu', [('SIE\\SGuessoum', 'sguessoum'), ('sguessoum@sie.local', 'sguessoum'),
                                             (' j.dupont ', 'j.dupont'), ('a)(cn=*', ''), ('', '')])
def test_identifiant(saisie, attendu):
    assert auth.normaliser_identifiant(saisie) == attendu


def test_role_depuis_groupes():
    g = {'admin': 'SIE-Tender-Admin', 'charge': 'SIE-Tender-Charge', 'lecture': 'SIE-Tender-Lecture'}
    assert auth.role_depuis_groupes(['CN=SIE-Tender-Lecture,OU=G,DC=sie,DC=local', 'CN=sie-tender-admin,OU=G,DC=sie,DC=local'], g) == 'admin'
    assert auth.role_depuis_groupes(['CN=SIE-Tender-Charge,OU=G,DC=sie,DC=local'], g) == 'charge'
    assert auth.role_depuis_groupes(['CN=Compta,OU=G,DC=sie,DC=local'], g) is None


def test_limiteur():
    L = auth.Limiteur(essais=3, fenetre=60)
    for _ in range(3):
        assert not L.bloque('u:a')
        L.echec('u:a')
    assert L.bloque('u:a') and not L.bloque('u:b')
    L.reussite('u:a')
    assert not L.bloque('u:a')


def test_mode(monkeypatch):
    monkeypatch.delenv('SIE_AUTH', raising=False)
    assert auth.mode(True) == 'locale' and auth.mode(False) == 'aucune'
    monkeypatch.setenv('SIE_AUTH', 'LDAP')
    assert auth.mode(False) == 'ldap'
    monkeypatch.setenv('SIE_AUTH', 'ouvert')
    with pytest.raises(RuntimeError):
        auth.mode(True)


# ------------------------------------------------------------------------------------- annuaire simulé (ldap3)
def _faux_ldap3(monkeypatch, comptes, injoignable=False):
    class Entree:
        def __init__(self, d):
            self.entry_attributes_as_dict = d

    class Connection:
        def __init__(self, pool, user, password, **k):
            self.user, self.password, self.entries, self.result = user, password, [], {}
            Connection.dernier = self

        def bind(self):
            if injoignable:
                raise LDAPException('socket timeout')
            c = comptes.get(self.user)
            if c and c['mdp'] == self.password:
                return True
            self.result = {'result': 49, 'description': 'invalidCredentials'}
            return False

        def search(self, base, filtre, **k):
            self.filtre = filtre
            self.entries = [Entree(comptes[self.user]['attrs'])]

        def unbind(self):
            pass

    class LDAPException(Exception):
        pass

    class Server:
        def __init__(self, url, use_ssl=False, **k):
            self.ssl = use_ssl

    m = types.ModuleType('ldap3')
    m.Tls = lambda **k: None
    m.Server, m.Connection = Server, Connection
    m.ServerPool = lambda *a, **k: a[0]
    m.FIRST, m.SIMPLE, m.NONE = 'FIRST', 'SIMPLE', 'NONE'
    core = types.ModuleType('ldap3.core')
    exc = types.ModuleType('ldap3.core.exceptions')
    exc.LDAPException = LDAPException
    core.exceptions = exc
    utils = types.ModuleType('ldap3.utils')
    conv = types.ModuleType('ldap3.utils.conv')
    conv.escape_filter_chars = lambda s: s.replace('*', '\\2a').replace('(', '\\28').replace(')', '\\29')
    utils.conv = conv
    for nom, mod in (('ldap3', m), ('ldap3.core', core), ('ldap3.core.exceptions', exc), ('ldap3.utils', utils), ('ldap3.utils.conv', conv)):
        monkeypatch.setitem(sys.modules, nom, mod)
    monkeypatch.setenv('SIE_LDAP_URL', 'ldaps://dc1.sie.local')
    monkeypatch.setenv('SIE_LDAP_DOMAINE', 'sie.local')
    monkeypatch.setenv('SIE_LDAP_BASE', 'DC=sie,DC=local')
    return Connection


def test_annuaire(monkeypatch):
    comptes = {'sguessoum@sie.local': {'mdp': 'Bon-mot-de-passe', 'attrs': {
        'displayName': ['Sami Guessoum'], 'mail': ['sg@sie.test'], 'userAccountControl': [512],
        'memberOf': ['CN=SIE-Tender-Charge,OU=Groupes,DC=sie,DC=local']}},
        'inactif@sie.local': {'mdp': 'x', 'attrs': {'userAccountControl': [514], 'memberOf': ['CN=SIE-Tender-Admin,DC=x']}},
        'compta@sie.local': {'mdp': 'y', 'attrs': {'userAccountControl': [512], 'memberOf': ['CN=Compta,DC=x']}}}
    _faux_ldap3(monkeypatch, comptes)
    assert auth.ldap_authentifier('sguessoum', 'Bon-mot-de-passe') == {'nom': 'Sami Guessoum', 'email': 'sg@sie.test', 'role': 'charge'}
    assert auth.ldap_authentifier('sguessoum', 'faux') is None
    assert auth.ldap_authentifier('sguessoum', '') is None           # jamais de connexion anonyme
    assert auth.ldap_authentifier('inactif', 'x') is None              # compte désactivé
    assert auth.ldap_authentifier('compta', 'y') is None               # dans aucun groupe de l'outil


def test_annuaire_injoignable_ou_non_chiffre(monkeypatch):
    _faux_ldap3(monkeypatch, {}, injoignable=True)
    with pytest.raises(auth.AnnuaireErreur):
        auth.ldap_authentifier('a', 'b')
    monkeypatch.setenv('SIE_LDAP_URL', 'ldap://dc1.sie.local')
    with pytest.raises(auth.AnnuaireErreur, match='ldaps'):
        auth.ldap_authentifier('a', 'b')
    monkeypatch.delenv('SIE_LDAP_BASE')
    with pytest.raises(auth.AnnuaireErreur, match='non configuré'):
        auth.ldap_authentifier('a', 'b')
