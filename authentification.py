"""Connexion des utilisateurs et rôles.

Modes (variable SIE_AUTH) :
- « ldap »    : identifiant et mot de passe Windows vérifiés par l'annuaire de SIE (Active Directory, LDAPS) ;
                le rôle vient des groupes Windows de la personne (SIE_GROUPE_ADMIN / _CHARGE / _LECTURE).
- « locale »  : comptes créés dans l'application (essai sans annuaire) : outils/compte_local.py.
- « aucune »  : pas de connexion (poste unique, lancement local) ; tout le monde est administrateur.
Par défaut : « locale » sur PostgreSQL (serveur), « aucune » sur SQLite (poste local).

Le mot de passe Windows n'est jamais enregistré : il est seulement transmis à l'annuaire, en LDAPS (chiffré).
"""
import hashlib
import hmac
import os
import re
import secrets
import time

ROLES = {'admin': 'Administrateur', 'charge': 'Chargé d’affaires', 'lecture': 'Lecture seule'}
NIVEAU = {'lecture': 1, 'charge': 2, 'admin': 3}
DUREE_SESSION = 10 * 3600            # une journée de travail
COOKIE = 'sie_session'


def mode(postgres: bool) -> str:
    m = (os.environ.get('SIE_AUTH') or ('locale' if postgres else 'aucune')).strip().lower()
    if m not in ('ldap', 'locale', 'aucune'):
        raise RuntimeError(f'SIE_AUTH inconnu : {m} (ldap, locale ou aucune)')
    return m


# ------------------------------------------------------------------------------------------- mots de passe locaux
def hacher(mot_de_passe: str) -> str:
    sel = secrets.token_bytes(16)
    h = hashlib.scrypt(mot_de_passe.encode('utf-8'), salt=sel, n=2 ** 14, r=8, p=1, dklen=32)
    return f'scrypt${sel.hex()}${h.hex()}'


def verifier(mot_de_passe: str, empreinte: str) -> bool:
    try:
        algo, sel, h = empreinte.split('$')
        if algo != 'scrypt':
            return False
        calc = hashlib.scrypt(mot_de_passe.encode('utf-8'), salt=bytes.fromhex(sel), n=2 ** 14, r=8, p=1, dklen=32)
        return hmac.compare_digest(calc.hex(), h)
    except (ValueError, AttributeError):
        return False


def mot_de_passe_valable(mdp: str) -> str | None:
    if len(mdp) < 12:
        return 'Au moins 12 caractères'
    return None


# ------------------------------------------------------------------------------------------------- identifiant
def normaliser_identifiant(saisie: str) -> str:
    """« SIE\\sguessoum », « sguessoum@sie.local » ou « sguessoum » → « sguessoum » (minuscules)."""
    s = (saisie or '').strip()
    if '\\' in s:
        s = s.split('\\', 1)[1]
    if '@' in s:
        s = s.split('@', 1)[0]
    s = s.lower()
    return s if re.fullmatch(r'[a-z0-9][a-z0-9._-]{0,63}', s) else ''


# --------------------------------------------------------------------------------------------- annuaire (LDAP)
class AnnuaireErreur(Exception):
    """L'annuaire est injoignable ou mal configuré (différent d'un mot de passe refusé)."""


def config_ldap() -> dict:
    c = {
        'url': os.environ.get('SIE_LDAP_URL', ''),                 # ldaps://dc1.sie.local (plusieurs : séparés par des espaces)
        'domaine': os.environ.get('SIE_LDAP_DOMAINE', ''),         # suffixe des comptes : sie.local
        'base': os.environ.get('SIE_LDAP_BASE', ''),               # DC=sie,DC=local
        'ca': os.environ.get('SIE_LDAP_CA', ''),                   # certificat de l'autorité interne (PEM), si non public
        'groupes': {r: os.environ.get(f'SIE_GROUPE_{k}', d) for r, k, d in
                    (('admin', 'ADMIN', 'SIE-Tender-Admin'), ('charge', 'CHARGE', 'SIE-Tender-Charge'),
                     ('lecture', 'LECTURE', 'SIE-Tender-Lecture'))},
    }
    manque = [k for k in ('url', 'domaine', 'base') if not c[k]]
    if manque:
        raise AnnuaireErreur('Annuaire non configuré : ' + ', '.join('SIE_LDAP_' + m.upper() for m in manque))
    return c


def role_depuis_groupes(member_of: list[str], groupes: dict) -> str | None:
    """Le rôle le plus élevé parmi les groupes Windows de la personne (comparaison sur le nom du groupe, CN)."""
    cns = set()
    for dn in member_of or []:
        m = re.match(r'\s*CN=((?:\\,|[^,])+)', str(dn), re.I)
        if m:
            cns.add(m.group(1).replace('\\,', ',').strip().casefold())
    for role in ('admin', 'charge', 'lecture'):
        if groupes[role].strip().casefold() in cns:
            return role
    return None


def ldap_authentifier(identifiant: str, mot_de_passe: str) -> dict | None:
    """Vérifie le compte auprès de l'annuaire. Renvoie {nom, email, role} ; None si refusé (mot de passe faux,
    compte désactivé ou dans aucun groupe de l'outil). Lève AnnuaireErreur si l'annuaire ne répond pas."""
    import ssl
    try:
        import ldap3
        from ldap3.core import exceptions as lx
        from ldap3.utils.conv import escape_filter_chars
    except ImportError:
        raise AnnuaireErreur('Module ldap3 absent (requirements-serveur.txt)')
    c = config_ldap()
    if not mot_de_passe:
        return None                       # un mot de passe vide ouvrirait une connexion anonyme : toujours refusé
    tls = ldap3.Tls(validate=ssl.CERT_REQUIRED, ca_certs_file=c['ca'] or None, version=ssl.PROTOCOL_TLS_CLIENT)
    serveurs = [ldap3.Server(u, use_ssl=u.lower().startswith('ldaps://'), tls=tls, connect_timeout=5, get_info=ldap3.NONE)
                for u in c['url'].split()]
    if any(not s.ssl for s in serveurs):
        raise AnnuaireErreur('Utilisez ldaps:// : le mot de passe ne doit pas circuler en clair')
    upn = f"{identifiant}@{c['domaine']}"
    try:
        cx = ldap3.Connection(ldap3.ServerPool(serveurs, ldap3.FIRST, active=1), user=upn, password=mot_de_passe,
                              authentication=ldap3.SIMPLE, receive_timeout=10, raise_exceptions=False, read_only=True)
        if not cx.bind():
            if cx.result.get('result') == 49:      # invalidCredentials (mot de passe, compte désactivé ou expiré)
                return None
            raise AnnuaireErreur(f"Annuaire : {cx.result.get('description')} {cx.result.get('message', '')}".strip())
        filtre = f'(&(objectClass=user)(userPrincipalName={escape_filter_chars(upn)}))'
        cx.search(c['base'], filtre, attributes=['displayName', 'mail', 'memberOf', 'userAccountControl'], size_limit=1)
        if not cx.entries:
            return None
        e = cx.entries[0].entry_attributes_as_dict
        cx.unbind()
    except lx.LDAPException as exc:
        raise AnnuaireErreur(f'Annuaire injoignable : {exc}')
    if int((e.get('userAccountControl') or [0])[0] or 0) & 2:      # ACCOUNTDISABLE
        return None
    role = role_depuis_groupes(e.get('memberOf') or [], c['groupes'])
    if not role:
        return None
    return {'nom': (e.get('displayName') or [identifiant])[0], 'email': (e.get('mail') or [''])[0], 'role': role}


# --------------------------------------------------------------------------------------- limitation des essais
class Limiteur:
    """5 échecs en 10 minutes pour un même identifiant ou une même adresse : pause de 10 minutes."""

    def __init__(self, essais=5, fenetre=600):
        self.essais, self.fenetre, self.echecs = essais, fenetre, {}

    def bloque(self, *cles) -> bool:
        maintenant = time.monotonic()
        for k in cles:
            self.echecs[k] = [t for t in self.echecs.get(k, []) if maintenant - t < self.fenetre]
            if len(self.echecs[k]) >= self.essais:
                return True
        return False

    def echec(self, *cles):
        for k in cles:
            self.echecs.setdefault(k, []).append(time.monotonic())

    def reussite(self, *cles):
        for k in cles:
            self.echecs.pop(k, None)


def nouveau_jeton() -> tuple[str, str]:
    """(jeton pour le cookie, empreinte enregistrée en base) : la base ne contient jamais le jeton lui-même."""
    j = secrets.token_urlsafe(32)
    return j, hashlib.sha256(j.encode()).hexdigest()


def empreinte_jeton(j: str) -> str:
    return hashlib.sha256((j or '').encode()).hexdigest()
