import io
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import memoire


def test_plan_depuis_les_criteres_hors_prix():
    cr = [{'code': '1', 'libelle': "Valeur technique", 'poids': 50, 'unite': 'points', 'sous_criteres': [
        {'code': '1.1', 'libelle': 'Méthodologie de réalisation des travaux', 'poids': 15},
        {'code': '1.2', 'libelle': 'Respect du délai et justification', 'poids': 15},
        {'code': '1.3', 'libelle': 'Pertinence des produits, matériaux et équipements', 'poids': 10}]},
        {'code': '2', 'libelle': 'Prix', 'poids': 40, 'sous_criteres': []}]
    p = memoire.plan_criteres(cr)
    assert [(s['critere'], s['cle']) for s in p] == [('', 'entreprise'), ('1.1', 'travaux'), ('1.2', 'planning'), ('1.3', 'produits')]
    assert memoire.pages_max([{'texte': 'Le mémoire ne devra pas excéder 20 pages hors annexes'}]) == 20
    assert memoire.plan_impose([{'texte': '1. Organisation du chantier :'}])[0]['titre'] == 'Organisation du chantier'


def test_export_word():
    from docx import Document
    x = memoire.export_docx({'objet': 'Rénovation', 'lot': 'Lot 3'}, [{'titre': 'Planning', 'cle': 'planning', 'contenu': 'Texte.\n\n### Phasage\n- point\n[À COMPLÉTER : zones]'}],
                            [{'nom': 'Relevés', 'debut': 0, 'duree': 2}], '2027-03-01')
    d = Document(io.BytesIO(x))
    textes = [p.text for p in d.paragraphs]
    assert 'MÉMOIRE TECHNIQUE' in textes and '1. Planning' in textes and 'point' in textes and 'Phasage' in textes
    assert any(r.font.highlight_color for p in d.paragraphs for r in p.runs if 'COMPLÉTER' in r.text)
    assert d.tables[0].rows[1].cells[0].text == 'Relevés' and d.tables[0].rows[1].cells[1].text == '01/03/2027'
