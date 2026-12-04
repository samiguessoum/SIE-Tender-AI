"""Créer ou réinitialiser un compte local (mode SIE_AUTH=locale : essai sans annuaire Windows).

    docker compose exec app python outils/compte_local.py <identifiant> --role admin [--nom "Prénom Nom"]

Le mot de passe est demandé au clavier (12 caractères minimum) ; il n'est jamais affiché ni enregistré en clair.
En mode annuaire (SIE_AUTH=ldap), les comptes viennent de Windows : cet outil ne sert pas.
"""
import argparse
import getpass
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import authentification as auth  # noqa: E402
import server  # noqa: E402

p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
p.add_argument('identifiant')
p.add_argument('--role', choices=sorted(auth.ROLES), default='charge')
p.add_argument('--nom', default='')
a = p.parse_args()
ident = auth.normaliser_identifiant(a.identifiant)
if not ident:
    sys.exit('Identifiant invalide (lettres, chiffres, . _ -)')
mdp = getpass.getpass('Mot de passe : ')
if (err := auth.mot_de_passe_valable(mdp)):
    sys.exit('Mot de passe refusé : ' + err)
if getpass.getpass('Confirmer : ') != mdp:
    sys.exit('Les deux saisies diffèrent')
with server.LOCK, server.db() as cx:
    existe = cx.execute('SELECT 1 FROM comptes WHERE identifiant=?', (ident,)).fetchone()
    if existe:
        cx.execute("UPDATE comptes SET mot_de_passe=?, role=?, source='locale', actif=1, nom=CASE WHEN ?<>'' THEN ? ELSE nom END WHERE identifiant=?",
                   (auth.hacher(mdp), a.role, a.nom, a.nom, ident))
        cx.execute('DELETE FROM sessions WHERE identifiant=?', (ident,))
    else:
        cx.execute("INSERT INTO comptes(identifiant,nom,email,role,source,mot_de_passe,actif,cree) VALUES(?,?,'',?,'locale',?,1,?)",
                   (ident, a.nom, a.role, auth.hacher(mdp), server.timestamp()))
print(f"Compte {ident} {'mis à jour' if existe else 'créé'} : {auth.ROLES[a.role]}. Mode de connexion du serveur : {server.MODE_AUTH}.")
