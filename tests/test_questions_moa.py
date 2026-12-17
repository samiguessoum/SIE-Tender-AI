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
