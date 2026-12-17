"""Questions à la maîtrise d'ouvrage proposées à partir de l'analyse du DCE (module questions_moa)."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import questions_moa as Q  # noqa: E402


def _analyse(**fiche):
    base = {k: {'statut': 'extrait', 'valeur': 'x'} for k in ('criteres', 'delai_execution', 'visite', 'forme_prix', 'variantes', 'memoire_pages')}
    base['lots'] = {'valeur': [{'numero': 'Lot 3', 'code': '3', 'intitule': 'Plâtrerie'}, {'numero': 'Lot 5', 'code': '5', 'intitule': 'Électricité'}]}
    base['heures_insertion'] = {'valeur': []}
    base.update(fiche)
    return {'fiche': base, 'alertes': [], 'inventaire': [], 'contraintes': [], 'interfaces': [], 'rse': []}


def test_information_manquante_et_cadre_de_reponse():
    a = _analyse(forme_prix={'statut': 'a_verifier'}, memoire_pages={'statut': 'a_verifier'})
    cles = {q['cle'] for q in Q.proposer(a)}
    assert 'champ:forme_prix' in cles and 'champ:memoire_pages' in cles
    a['inventaire'] = [{'type': 'CRT', 'lot': None, 'relpath': 'DCE/cadre.docx'}]
    assert 'champ:memoire_pages' not in {q['cle'] for q in Q.proposer(a)}     # un cadre de réponse existe : pas de question


def test_incoherence_piece_absente_interface_insertion():
    a = _analyse()
    a['contraintes'] = [{'theme': 'Délais', 'texte': "Le délai d'exécution est de 8 mois", 'source': 'DCE/RC.pdf', 'page': 2},
                        {'theme': 'Délais', 'texte': "Le délai global d'exécution est de 10 mois", 'source': 'DCE/CCAP.pdf', 'page': 4}]
    a['inventaire'] = [{'type': 'CCTP', 'lot': '5', 'relpath': 'DCE/CCTP lot 5.pdf'}]
    a['interfaces'] = [{'lot': '5', 'autre': '3', 'intitule_autre': 'Plâtrerie', 'mentions': 1,
                        'extraits': [{'texte': 'Les trappes sont réalisées en coordination avec le lot 3', 'source': 'DCE/CCTP lot 5.pdf', 'page': 7}]}]
    a['rse'] = [{'theme': 'Insertion sociale', 'texte': "Une clause d'insertion sociale s'applique", 'source': 'DCE/CCAP.pdf', 'page': 9}]
    qs = {q['cle']: q for q in Q.proposer(a, ['Lot 5'])}
    assert qs['incoherence:delai']['priorite'] == 'haute' and '8 mois' in qs['incoherence:delai']['formulation']
    assert 'piece:DPGF:5' in qs and 'piece:CCTP:5' not in qs
    assert qs['interface:5:3']['lot'] == '5' and qs['interface:5:3']['page'] == 7
    assert 'insertion:heures' in qs
    assert all(q['formulation'].endswith('?') for q in qs.values())


def test_pas_de_fausse_incoherence_ni_de_question_deja_traitee():
    a = _analyse(delai_execution={'statut': 'a_verifier'}, variantes={'statut': 'a_verifier'})
    a['contraintes'] = [{'theme': 'Délais', 'texte': "Les délais d'exécution sont fixés à 18 mois et comprennent la période de préparation", 'source': 'CCAP.pdf', 'page': 6},
                        {'theme': 'Délais', 'texte': "une avance est prévue si le montant est supérieur à 50 000 € HT et le délai d'exécution supérieur à 2 mois", 'source': 'CCAP.pdf', 'page': 9}]
    a['questions_reponses'] = [{'num': '6', 'question': 'Une variante est-elle possible ?', 'reponse': 'Non.'}]
    cles = {q['cle'] for q in Q.proposer(a)}
    assert 'incoherence:delai' not in cles          # « supérieur à 2 mois » (clause d'avance) n'est pas un délai du marché
    assert 'champ:delai_execution' not in cles      # le délai figure dans le texte
    assert 'champ:variantes' not in cles            # l'acheteur a déjà répondu dans les Q/R


def test_verification_ia_exige_des_preuves():
    extraits = [{'texte': 'Les variantes sont interdites.', 'source': 'DCE/RC.pdf', 'page': 4}]
    qr = [{'num': '12', 'question': 'Visite ?', 'reponse': 'Obligatoire.', 'source': 'DCE/QR.pdf', 'page': 2}]
    v, n = Q.verifier_ia({'verdicts': [{'id': 1, 'decision': 'ecarter', 'raison': 'déjà dit', 'sources': ['S1']},
                                       {'id': 2, 'decision': 'ecarter', 'raison': 'sans preuve'},
                                       {'id': 3, 'decision': 'garder', 'formulation': 'Q ?', 'sources': ['Q1']},
                                       {'id': 99, 'decision': 'ecarter', 'sources': ['S1']}],
                          'nouvelles': [{'lot': 'Lot 05', 'formulation': 'Quelle pièce prévaut ?', 'priorite': 'haute', 'sources': ['S1']},
                                        {'formulation': 'Sans source ?'}]}, {1, 2, 3}, extraits, qr)
    assert [x['id'] for x in v] == [1, 3] and v[1]['sources'][0]['qr'] == '12'
    assert len(n) == 1 and n[0]['lot'] == '5' and n[0]['sources'][0]['page'] == 4
