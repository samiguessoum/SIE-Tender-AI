"""Équipe projet : import du fichier Excel de SIE, contrôle de l'organisation proposée par l'IA, affectation nominative."""
import io
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import equipe as E  # noqa: E402


def _excel(lignes):
    from openpyxl import Workbook
    wb = Workbook()
    for r in lignes:
        wb.active.append(r)
    b = io.BytesIO()
    wb.save(b)
    return b.getvalue()


def _collabs():
    lus, _ = E.lire_excel(_excel([['Liste du personnel'], ['Nom et prénom', 'Poste', 'Habilitations', 'Ancienneté', 'Statut'],
                                  ['Paul MARTIN', 'Chargé d’affaires', 'B2V BR', '18', 'Actif'],
                                  ['Claire DUBOIS', 'Conducteur de travaux', 'B2V BR BC', '12', 'Actif'],
                                  ['Karim BENALI', 'Conducteur de travaux', 'B2V', '6', 'Actif'],
                                  ['Hugo LEROY', 'Électricien', 'B1V', '5', 'Actif'],
                                  ['Marc BLANC', 'Électricien', 'B1V', '9', 'Inactif']]))
    return [dict(c, id=i) for i, c in enumerate(lus, 1)]


def test_import_excel_colonnes_et_noms():
    c = _collabs()
    assert len(c) == 5 and c[0]['nom'] == 'MARTIN' and c[0]['prenom'] == 'Paul' and c[0]['fonction'] == 'Chargé d’affaires'
    assert c[4]['actif'] == 0
    f = {x['fonction']: x['nombre'] for x in E.fonctions_disponibles(c)}
    assert f == {'Chargé d’affaires': 1, 'Conducteur de travaux': 2, 'Électricien': 1}     # l'inactif ne compte pas


def test_organisation_ia_sans_invention():
    c = _collabs()
    fonctions = E.fonctions_disponibles(c)
    extraits = [{'texte': 'Un conducteur de travaux dédié', 'source': 'DCE/RC.pdf', 'page': 3}]
    roles, exig, manq, ctrl = E.verifier_organisation({'roles': [
        {'fonction': 'Conducteur de travaux', 'nombre': 5, 'phases': ['travaux', 'vacances'], 'sources': ['S1', 'S9']},
        {'fonction': 'Chargé QSE', 'nombre': 1},
        {'fonction': 'Electricien', 'nombre': 2}]}, fonctions, extraits)
    assert [r['fonction'] for r in roles] == ['Conducteur de travaux', 'Électricien']
    assert roles[0]['nombre'] == 2 and roles[0]['phases'] == ['travaux'] and roles[0]['sources'] == [{'source': 'DCE/RC.pdf', 'page': 3}]
    assert roles[1]['nombre'] == 1 and ctrl['fonctions_ecartees'] == ['Chargé QSE']
    texte = E.demande_organisation('Lot 5', '8 mois', [], fonctions, extraits)
    assert 'MARTIN' not in texte and 'Paul' not in texte                     # aucun nom envoyé à l'IA


def test_affectation_moins_charges_et_a_pourvoir():
    c = _collabs()
    roles = [{'fonction': 'Conducteur de travaux', 'nombre': 1, 'phases': ['travaux'], 'responsabilites': '', 'qualifications': ['BC'],
              'justification': '', 'sources': []},
             {'fonction': 'Électricien', 'nombre': 2, 'phases': ['travaux'], 'responsabilites': '', 'qualifications': [], 'justification': '', 'sources': []}]
    postes = E.affecter(roles, c, charge={2: 3})
    assert postes[0]['collaborateur_id'] == 2                    # BC demandé : priorité à la qualification
    assert [p['collaborateur_id'] for p in postes[1:]] == [4, None]   # un seul électricien actif : le second poste reste à pourvoir
    assert E.effectifs(postes)['travaux'] == 3


def test_encadrement_proportionne_et_charge_signalee():
    c = _collabs()
    fonctions = E.fonctions_disponibles(c, charge={2: 1})
    assert next(f for f in fonctions if f['fonction'] == 'Conducteur de travaux')['occupes'] == 1
    texte = E.demande_organisation('Lot 3', '8 mois', [], fonctions, [], 'CCTP du lot : 40 pages')
    assert "dont 1 déjà sur d'autres affaires" in texte and 'CCTP du lot : 40 pages' in texte
    roles, _, _, _ = E.verifier_organisation({'roles': [{'fonction': 'Conducteur de travaux', 'nombre': 2},
                                                        {'fonction': 'Conducteur de travaux', 'nombre': 2, 'sources': ['S1']}]},
                                             fonctions, [{'texte': 'Deux conducteurs de travaux', 'source': 'RC', 'page': 1}])
    assert [r['nombre'] for r in roles] == [1, 2]       # sans exigence citée : un seul ; exigé par le DCE : deux
