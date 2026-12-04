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
