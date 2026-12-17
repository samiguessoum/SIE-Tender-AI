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


def test_cadre_de_reponse_rempli_sans_rien_ecraser():
    from docx import Document
    d = Document()
    t = d.add_table(rows=2, cols=2)
    t.cell(0, 0).text, t.cell(1, 0).text, t.cell(1, 1).text = 'Nom ou raison sociale', 'N° SIRET', 'déjà saisi'
    c = d.add_table(rows=3, cols=1)
    c.cell(0, 0).text = 'Sous-critère 1.1 : Méthodologie (15 points)'
    c.cell(2, 0).text = 'Autres remarques'
    d.add_paragraph('Sous-critère 2.1 : Déchets')
    mem = io.BytesIO(); d.save(mem)
    assert [r['code'] for r in memoire.rubriques_cadre(mem.getvalue())] == ['1.1', '2.1']
    x, rap = memoire.remplir_cadre(mem.getvalue(), {'1.1': '## Études\n- relevés', '2.1': 'Tri sélectif.'}, {'raison_sociale': 'SIE', 'siret': '424'})
    r = Document(io.BytesIO(x))
    assert r.tables[0].cell(0, 1).text == 'SIE' and r.tables[0].cell(1, 1).text == 'déjà saisi'
    assert r.tables[1].cell(1, 0).text == 'Études\n• relevés' and r.tables[1].cell(2, 0).text == 'Autres remarques'
    assert 'Tri sélectif.' in [p.text for p in r.paragraphs] and rap == {'remplis': ['1.1', '2.1'], 'identite': ['raison_sociale']}


def test_v3_couverture_du_memoire():
    import memoire as M
    criteres = [{'code': '1', 'libelle': 'Prix', 'poids': 40, 'unite': '%', 'sous_criteres': []},
                {'code': '2', 'libelle': 'Valeur technique', 'poids': 60, 'unite': '%', 'sous_criteres': [
                    {'code': '2.1', 'libelle': 'Méthodologie en site occupé', 'poids': 30},
                    {'code': '2.2', 'libelle': 'Moyens humains', 'poids': 30}]}]
    sections = [{'id': 1, 'critere': '2.1', 'contenu': 'Travaux en site occupé : interventions bruyantes hors horaires scolaires. ' * 20},
                {'id': 2, 'critere': '2.2', 'contenu': ''}]
    vig = [{'titre': 'Site occupé : interventions bruyantes interdites en période scolaire', 'source': 'DCE/CCAP.pdf', 'page': 3}]
    rse = [{'theme': 'Insertion sociale', 'texte': "clause d'insertion"}]
    eq = [{'fonction': 'Conducteur de travaux', 'nom': 'Claire DUBOIS'}]
    L = M.couverture(sections, criteres, vig, rse, eq, False, 12.4, 10)
    par = {(x['type'], x['libelle'].split(' ')[0]): x['statut'] for x in L}
    assert par[('Critère noté', '2.1')] == 'ok' and par[('Critère noté', '2.2')] == 'manque'
    assert ('Critère noté', '1') not in par                                   # le prix n'est pas traité dans le mémoire
    assert par[('Vigilance du DCE', 'Site')] == 'ok'
    assert par[('Clause RSE', 'Insertion')] == 'manque'
    assert par[('Équipe projet', '1')] == 'partiel' and par[('Planning', 'Planning')] == 'partiel'
    assert par[('Forme', 'Volume')] == 'manque'
