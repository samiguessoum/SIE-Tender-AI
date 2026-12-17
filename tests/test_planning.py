import io
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import planning


def test_duree_et_proposition():
    assert planning.semaines('18 mois') == 78 and planning.semaines('20 semaines') == 20 and planning.semaines('150 jours') == 22
    assert planning.semaines('À vérifier') is None
    arts = [{'designation': 'Curage des équipements', 'famille': 'Divers'}, {'designation': 'Chemin de câble', 'famille': 'Câbles et cheminements'},
            {'designation': 'TGBT', 'famille': 'Tableaux et distribution', 'heures': 40, 'calcul': {'quantite': 1}},
            {'designation': 'Détecteur', 'famille': 'Sécurité incendie (SSI)', 'heures': 0.5, 'calcul': {'quantite': 100}}]
    p = planning.proposer(26, arts)
    noms = [t['nom'] for t in p['taches']]
    assert p['base'] == 'heures' and p['effectif'] >= 1
    assert "Études d'exécution CFA / SSI" in noms and 'Système de sécurité incendie' in noms and noms[-1] == 'Réception des travaux'
    assert all(t['debut'] + t['duree'] <= 26 for t in p['taches'])
    x = planning.export_xlsx('Planning', '2027-03-01', 26, p['taches'], p['effectif'])
    from openpyxl import load_workbook
    ws = load_workbook(io.BytesIO(x)).active
    assert ws['B5'].value == 'S01' and ws['B4'].value == 'Mois 1'


def test_v3_sans_chiffrage_corps_d_etat_du_lot():
    import planning as P
    r = P.proposer(35, [], intitule='Électricité courants forts et courants faibles, SSI')
    noms = [t['nom'] for t in r['taches'] if t['bloc'] == 'travaux']
    assert 'Système de sécurité incendie' in noms and 'Tableaux, TGBT et coffrets' in noms and len(noms) >= 6
    assert all(t['debut'] + t['duree'] <= 35 for t in r['taches'])


def test_v3_proposition_ia_recadree_et_responsables():
    import planning as P
    extraits = [{'texte': 'Période de préparation de 1 mois', 'source': 'DCE/RC.pdf', 'page': 2}]
    taches, hyp, ctrl = P.verifier_ia({'taches': [
        {'bloc': 'preparation', 'nom': 'Préparation', 'debut': 1, 'duree': 4, 'responsable': 'Conducteur de travaux', 'sources': ['S1']},
        {'bloc': 'reception', 'nom': 'Réception', 'debut': 40, 'duree': 2, 'jalon': True, 'responsable': 'Directeur'},
        {'bloc': 'autre', 'nom': 'Pose', 'debut': 10, 'duree': 30, 'responsable': 'Chef de chantier'}],
        'hypotheses': ['Travaux bruyants hors heures scolaires']}, 35, ['Conducteur de travaux', 'Chef de chantier'], extraits)
    assert [t['bloc'] for t in taches] == ['preparation', 'travaux', 'reception']
    assert all(t['debut'] + t['duree'] <= 35 for t in taches) and ctrl['taches_recadrees'] == 2
    assert taches[0]['responsable_fonction'] == 'Conducteur de travaux' and taches[0]['sources'][0]['page'] == 2
    assert taches[2]['responsable_fonction'] is None and ctrl['responsables_inconnus'] == 1     # « Directeur » hors équipe
    assert P.responsable_defaut('reception', 'OPR', ['Chef de chantier', 'Conducteur de travaux']) == 'Conducteur de travaux'
