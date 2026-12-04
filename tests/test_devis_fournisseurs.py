import io
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import devis_fournisseurs as df


def test_nombres():
    assert df.nombre('1 419,34 €') == 1419.34 and df.nombre('35,01') == 35.01 and df.nombre('1.234,5') == 1234.5
    assert df.nombre(12) == 12.0 and df.nombre('Non proposé') is None and df.nombre('') is None


def test_excel_d_un_fournisseur_et_rapprochement():
    from openpyxl import Workbook
    wb = Workbook(); ws = wb.active
    ws.append(['Devis 2026-17']); ws.append([])
    ws.append(['Réf.', 'Libellé', 'Qté', 'U', 'Prix unit. HT', 'Montant HT'])
    ws.append(['A1', 'Détecteur optique de fumée adressable', 128, 'U', '32,38', 4144.64])
    ws.append(['A2', 'BAES sous-sol', 31, 'U', None, 2081.03])                      # PU déduit du montant
    ws.append([None, 'Total HT', None, None, None, 6225.67])
    mem = io.BytesIO(); wb.save(mem)
    lignes = df.lire('devis.xlsx', mem.getvalue())
    assert [(l['designation'], l['pu']) for l in lignes] == [('Détecteur optique de fumée adressable', 32.38), ('BAES sous-sol', 67.13)]
    arts = [{'id': 1, 'designation': 'Détecteurs automatique incendie', 'qte_sie': 128}, {'id': 2, 'designation': 'BAES SSOL', 'qte_sie': 31},
            {'id': 3, 'designation': 'Bloc de télécommande', 'qte_sie': None}]
    df.rapprocher(lignes, arts)
    assert [l['article_id'] for l in lignes] == [1, 2]


def test_word_et_pdf_mots():
    from docx import Document
    d = Document(); t = d.add_table(rows=1, cols=4)
    for c, h in zip(t.rows[0].cells, ['Désignation', 'Unité', 'Quantité', 'Prix unitaire HT']): c.text = h
    for c, v in zip(t.add_row().cells, ['Goulottes', 'ml', '500', '11,34 €']): c.text = v
    mem = io.BytesIO(); d.save(mem)
    assert [(l['designation'], l['quantite'], l['pu']) for l in df.lire('o.docx', mem.getvalue())] == [('Goulottes', 500.0, 11.34)]
    # PDF : mots positionnés ; désignation sur deux lignes et montant « 1 419,34 » en deux mots
    m = lambda x, y, t: (x, y, x + 5 * len(t), y + 8, t, 0)
    mots = [m(10, 100, 'Réf.'), m(70, 100, 'Désignation'), m(300, 100, 'Qté'), m(350, 100, 'PU'), m(363, 100, 'HT'), m(440, 100, 'Montant')]
    mots += [m(70, 112, 'Déclencheur'), m(130, 112, 'manuel'), m(165, 112, 'vert'), m(10, 120, 'SFS-1'), m(310, 120, '4'), m(355, 120, '35,01'), m(450, 120, '140,04'),
             m(70, 128, '(porte)'), m(10, 140, 'SFS-2'), m(70, 140, 'Détecteur'), m(305, 140, '26'), m(355, 140, '54,59'), m(450, 140, '1'), m(457, 140, '419,34')]
    lu = df.lignes_depuis_mots(mots)
    assert [(l['designation'], l['quantite'], l['pu'], l['total']) for l in lu] == [('Déclencheur manuel vert (porte)', 4.0, 35.01, 140.04), ('Détecteur', 26.0, 54.59, 1419.34)]
