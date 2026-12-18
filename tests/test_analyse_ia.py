"""Lectures IA du DCE : sélection des extraits, contrôle des sources et des chiffres (sans réseau)."""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import analyse_ia as I  # noqa: E402

CCTP = ["Article 1 – Objet. Le présent lot comprend la fourniture et la pose de l'installation électrique courants forts et courants faibles. "
        "Le TGBT sera de marque Schneider type Prisma ou équivalent. Il est prévu 120 blocs autonomes d'éclairage de sécurité.",
        "Article 5 – Limites de prestations. Les réservations sont à la charge du lot gros œuvre. Les essais COPREC sont à réaliser."]
INVENTAIRE = [{'relpath': 'DCE/CCTP lot 6.pdf', 'type': 'CCTP', 'lot': '6'}, {'relpath': 'DCE/CCTP lot 7.pdf', 'type': 'CCTP', 'lot': '7'},
              {'relpath': 'DCE/DPGF lot 6.xlsx', 'type': 'DPGF', 'lot': '6'}]


class Faux:
    nom, modele = 'faux', 'faux-1'

    def __init__(self, reponse):
        self.reponse, self.demandes = reponse, []

    def generer(self, systeme, utilisateur):
        self.demandes.append(utilisateur)
        return {'texte': self.reponse, 'modele': self.modele, 'usage': {'total_tokens': 10}}


def pages_de(rel):
    return CCTP if rel == 'DCE/CCTP lot 6.pdf' else ['Lot 7 : chauffage, ventilation. ' * 20] if 'lot 7' in rel else ['Prix 1 000 €']


def test_selection_limitee_au_cctp_du_lot_sans_prix():
    ex = I.selectionner('fiche_lot', INVENTAIRE, '6', pages_de)
    assert ex and {e['source'] for e in ex} == {'DCE/CCTP lot 6.pdf'}          # ni le CCTP du lot 7, ni la DPGF


def test_elements_sans_source_ecartes_et_chiffres_inventes_signales():
    ex = I.selectionner('fiche_lot', INVENTAIRE, '6', pages_de)
    rep = json.dumps({'perimetre': [{'texte': 'Courants forts et faibles', 'sources': ['S1']}],
                      'equipements': [{'texte': '120 blocs autonomes', 'sources': ['S1']}, {'texte': '300 prises', 'sources': ['S1']}],
                      'marques_imposees': [{'texte': 'TGBT Schneider Prisma ou équivalent', 'sources': ['S1']}],
                      'interfaces': [{'texte': 'Réservations au lot gros œuvre', 'sources': []}]})
    f = Faux('```json\n' + rep + '\n```')
    r = I.executer(f, 'fiche_lot', ex, '6', 'Courants forts/faibles')
    eq = r['resultat']['equipements']
    assert 'a_verifier' not in eq[0] and eq[1]['a_verifier'] == ['300']
    assert r['resultat']['interfaces'] == [] and r['controle']['elements_ecartes_sans_source'] == 1
    assert r['resultat']['marques_imposees'][0]['sources'][0] == {'source': 'DCE/CCTP lot 6.pdf', 'page': 1}
    assert 'Prix 1 000' not in f.demandes[0] and 'Lot concerné : 6' in f.demandes[0]


def test_qr_du_lot_et_reponse_illisible():
    qr = [{'num': 1, 'question': 'Lot 6 : quelle marque pour le SSI ?', 'reponse': 'Marque libre.', 'source': 'QR.xls', 'page': 1},
          {'num': 2, 'question': 'Lot 2 : faux plafonds ?', 'reponse': 'Voir CCTP.', 'source': 'QR.xls', 'page': 1}]
    ex = I.selectionner('qr_lot', [], '6', pages_de, qr, {'1': ['6'], '2': ['2']})
    assert [e['num'] for e in ex] == ['1']
    try:
        I.executer(Faux('pas de json'), 'qr_lot', ex, '6')
        assert False
    except RuntimeError:
        pass
    try:
        I.executer(Faux('{}'), 'fiche_lot', [], '6')
        assert False
    except ValueError:
        pass


def test_marque_dite_imposee_alors_que_le_cctp_admet_un_equivalent():
    ex = [{'texte': 'Le système alarme intrusion sera de marque Vanderbilt ou équivalent, constitué de une centrale.', 'source': 'CCTP.pdf', 'page': 64}]
    rep = json.dumps({'marques_imposees': [{'texte': "Centrale intrusion : Vanderbilt, gamme SPC, sans mention d'équivalent.", 'sources': ['S1']}]})
    r = I.executer(Faux(rep), 'fiche_lot', ex, '3')
    assert 'Vanderbilt' in r['resultat']['marques_imposees'][0]['alerte']


def test_marque_sans_mention_de_l_equivalent():
    ex = [{'texte': 'Le système alarme intrusion sera de marque Vanderbilt ou équivalent, gamme SPC.', 'source': 'CCTP.pdf', 'page': 64}]
    rep = json.dumps({'marques_imposees': [{'texte': 'Centrale intrusion : marque Vanderbilt gamme SPC.', 'sources': ['S1']},
                                           {'texte': 'Commandes Legrand Mosaic ou équivalent.', 'sources': ['S1']}]})
    m = I.executer(Faux(rep), 'fiche_lot', ex, '3')['resultat']['marques_imposees']
    assert 'alerte' in m[0] and 'alerte' not in m[1]


def test_equivalent_d_une_autre_phrase_ignore():
    ex = [{'texte': "Tableau de marque Schneider, Legrand, ABB ou équivalent, • Jeu de barres principal 1000A. "
                    "Les compteurs de type PM800 de chez Schneider ou Countis de chez Socomec.", 'source': 'CCTP.pdf', 'page': 28}]
    rep = json.dumps({'marques_imposees': [{'texte': 'Compteurs du TGBT : PM800 de chez Schneider ou Countis de chez Socomec.', 'sources': ['S1']},
                                           {'texte': 'TGBT : Schneider, Legrand, ABB.', 'sources': ['S1']}]})
    m = I.executer(Faux(rep), 'fiche_lot', ex, '7')['resultat']['marques_imposees']
    assert 'alerte' not in m[0] and 'alerte' in m[1]


def test_articles_manquants_envoie_les_designations_sans_prix():
    ex = I.selectionner('articles_manquants', INVENTAIRE, '6', pages_de)
    f = Faux(json.dumps({'manquants': [{'texte': '120 blocs autonomes d’éclairage de sécurité', 'sources': ['S1']}]}))
    r = I.executer(f, 'articles_manquants', ex, '6', '', contexte='- TGBT Schneider Prisma\n- Essais COPREC')
    assert r['resultat']['manquants'][0]['texte'].startswith('120 blocs') and 'ARTICLES DE LA DPGF' in f.demandes[0]
    try:
        I.executer(f, 'articles_manquants', ex, '6', '')
        assert False
    except ValueError:
        pass


def test_completer_les_informations_exige_la_preuve():
    import analyse_ia as I
    ext = [{'texte': "Le délai d'exécution des travaux est fixé à vingt-quatre (24) mois y compris période de préparation.", 'source': 'DCE/RC.pdf', 'page': 7},
           {'texte': 'Consultation n° 2026PFTVXNRBON - Rénovation énergétique', 'source': 'DCE/RC.pdf', 'page': 1}]
    props, rejetes = I.verifier_champs({'champs': [
        {'cle': 'delai_execution', 'valeur': '24 mois', 'source': 'S1', 'citation': "délai d'exécution des travaux est fixé à vingt-quatre (24) mois"},
        {'cle': 'reference', 'valeur': '2026PFTVXNRBON', 'source': 'S2', 'citation': 'Consultation n° 2026PFTVXNRBON'},
        {'cle': 'validite_offres', 'valeur': '120 jours', 'source': 'S1', 'citation': 'validité des offres de 120 jours'},   # inventé
        {'cle': 'objet', 'valeur': 'Rénovation', 'source': 'S9', 'citation': 'x'},                                          # extrait inexistant
        {'cle': 'acheteur', 'valeur': 'UPEC', 'source': 'S2', 'citation': 'Consultation'}]},                                # hors liste demandée
        ['delai_execution', 'reference', 'validite_offres', 'objet'], ext)
    assert {p['cle']: p['valeur'] for p in props} == {'delai_execution': '24 mois', 'reference': '2026PFTVXNRBON'}
    assert props[0]['page'] == 7 and rejetes == 2


def test_citation_trop_courte_refusee():
    import analyse_ia as I
    ext = [{'texte': 'Le marché est traité à prix global et forfaitaire. Les variantes ne sont pas autorisées.', 'source': 'RC', 'page': 2}]
    props, rej = I.verifier_champs({'champs': [{'cle': 'variantes', 'valeur': 'Non autorisées', 'source': 'S1', 'citation': 'x'}]}, ['variantes'], ext)
    assert not props and rej == 1
