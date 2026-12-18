"""Tests de l'analyse structurée du DCE (module analyse_dce).

Le test « Polytechnique » utilise le vrai DCE rangé dans exemples/ (non versionné, confidentiel) :
il est ignoré automatiquement sur un poste qui ne l'a pas.
"""
import hashlib
import json
import os
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import analyse_dce as A  # noqa: E402

DCE_POLY = ROOT / 'exemples' / 'DCE_POLYTECHNIQUE_TEST' / 'V1 - MX25-132 DCE'
REFERENCE = json.loads((ROOT / 'tests' / 'fixtures' / 'MX25-132_reference.json').read_text('utf-8'))


@pytest.mark.parametrize('chemin,attendu', [
    ('DCE/MX25-132 RC.pdf', 'RC'),
    ('DCE/Annexe 3 au RC.docx', 'RC_ANNEXE'),
    ('DCE/Questions-réponses 06.10.2026.pdf', 'QR'),
    ('DCE/MX25-132 CCAP.pdf', 'CCAP'),
    ('DCE/MX25-132_Cadre de reponse technique.docx', 'CRT'),
    ('DCE/MX25-132_AE lot 3.docx', 'AE'),
    ('DCE/MX25-132 Attestation de visite du site.docx', 'ATTESTATION_VISITE'),
    ('DCE/DPGF/POLYTECHNIQUE_SACLAY AILE 3_DCE_Lot3_DPGF_V1.xlsm', 'DPGF'),
    ('DCE/CCTP-CCTC/CCTP et CCTC/LOT 3/POLYTECH_SACLAY_LABO AILE 3-DCE_LOT 3 ELECTRICITE CFO CFA V1.pdf', 'CCTP'),
    ('DCE/CCTP-CCTC/CCTP et CCTC/MACRO LOT 2/POLYTECH-DCE_MACRO LOT 2.2 CCTP PLOMBERIE V1.pdf', 'CCTP'),
    ('DCE/CCTP-CCTC/PLOMB AVANT TRAVAUX- AILE 3.pdf', 'DIAGNOSTIC'),
    ('DCE/PG Techniques/LOT 3/5101 - PLAN ELEC RDC.pdf', 'PLAN'),
    ('DCE/PG Architecte.zip', 'ARCHIVE'),
    ('DCE/DC1-2019.doc', 'FORMULAIRE'),
])
def test_classement_des_pieces(chemin, attendu):
    assert A.classer(chemin) == attendu


def test_lot_detecte_dans_le_chemin():
    assert A.detecter_lot('DCE/MX25-132_AE lot 3.docx') == '3'
    assert A.detecter_lot('DCE/MX25-132_AE macro lot 2.docx') == 'ML2'
    assert A.detecter_lot('DCE/DPGF/POLYTECHNIQUE_SACLAY AILE 3_DCE_ML1_DPGF_V1.xlsm') == 'ML1'


def test_fusion_qr_prefere_le_tableur():
    pdf = [{'num': 3, 'texte': 'texte du PDF qui a avalé la question 4 et bien plus encore', 'question': None, 'source': 'a.pdf', 'page': 1}]
    tab = [{'num': 3, 'texte': 'question trois réponse trois', 'question': 'q', 'reponse': 'r', 'source': 'b.xlsx', 'page': 1}]
    fusion = A.fusionner_qr([pdf, tab])
    assert len(fusion) == 1 and fusion[0]['source'] == 'b.xlsx'


def test_champ_absent_vaut_a_verifier():
    res = A.analyser([])
    assert res['fiche']['date_limite']['valeur'] == A.A_VERIFIER
    assert res['fiche']['date_limite']['statut'] == 'a_verifier'


def _documents_depuis_dossier(dossier: Path):
    docs = []
    for chemin in sorted(dossier.rglob('*')):
        if not chemin.is_file() or chemin.name == '.DS_Store':
            continue
        data = chemin.read_bytes()
        docs.append({'id': hashlib.md5(str(chemin).encode()).hexdigest(), 'relpath': str(chemin.relative_to(dossier.parent)),
                     'filename': chemin.name, 'storepath': str(chemin), 'size': len(data),
                     'sha256': hashlib.sha256(data).hexdigest()})
    return docs


@pytest.mark.skipif(not DCE_POLY.exists(), reason='DCE Polytechnique absent (exemples/ non versionné)')
def test_dce_polytechnique_conforme_a_la_reference(tmp_path):
    res = A.analyser(_documents_depuis_dossier(DCE_POLY), cache_dir=tmp_path / 'cache', lots_retenus=['3'])
    f, ref = res['fiche'], REFERENCE['fiche']

    # 1. Identification
    assert f['reference']['valeur'] == ref['reference']['valeur']
    assert f['reference']['source'].endswith('MX25-132 RC.pdf')
    assert 'aile 3' in f['objet']['valeur'].lower()
    assert f['procedure']['valeur'].lower().startswith("appel d'offres ouvert")

    # 2. Point de référence n°1 : la date limite est celle des Q/R, pas celle du RC
    assert f['date_limite']['iso'] == ref['date_limite_remise']['valeur']
    assert f['date_limite']['source'].endswith('Questions-réponses 06.10.2026.pdf')
    assert f['date_limite']['historique'][0]['valeur'].startswith('05/10/2026')
    assert f['date_limite_questions']['valeur'].startswith('30/09/2026')

    # 3. Point de référence n°2 : visite obligatoire, 4 créneaux, attestation
    assert f['visite']['valeur'] == 'oui'
    assert len(f['visite']['creneaux']) == len(ref['visite']['creneaux'])
    assert f['visite']['attestation'] is True
    assert f['visite']['rendez_vous']

    # 4. Point de référence n°3 : qualification amiante exigée (Q/R n°18)
    titres = [a['titre'] for a in res['alertes']]
    assert any('Qualification exigée' in t and '18' in t for t in titres)
    assert any('Date limite modifiée' in t for t in titres)
    assert any('Contradiction sur les variantes' in t for t in titres)
    assert any('Fichier vide' in t for t in titres)

    # 5. Clauses et intervenants
    assert f['validite_offres']['valeur'] == '180 jours'
    assert f['delai_execution']['valeur'] == '18 mois'
    assert f['variantes']['valeur'] == 'Non autorisées'
    assert 'ALTEREA' in f['moe']['valeur'] and f['architecte']['valeur'] == 'CODA Architectes'
    assert f['sps']['valeur'] == 'BTP Consultants' and f['controleur_technique']['valeur'] == 'SOCOTEC'
    assert f['ssi']['statut'] == 'a_verifier'  # non nommé dans le DCE : doit rester « À vérifier »
    assert 'Palaiseau' in f['lieu']['valeur']

    # 6. Lots : tous, y compris ceux que SIE ne retiendra pas
    codes = [l['code'] for l in f['lots']['valeur']]
    assert codes == ['ML1', 'ML2', '3', '4']
    assert len(f['lots']['valeur'][0]['sous_lots']) == 8 and len(f['lots']['valeur'][1]['sous_lots']) == 4
    assert 'lectricit' in f['lots']['valeur'][2]['intitule']

    # 7. Critères : total 100 points, sous-critères conformes
    crit = f['criteres']['valeur']
    assert sum(c['poids'] for c in crit) == 100
    attendu = {k[:3]: v for k, v in ref.get('criteres', REFERENCE['criteres'])['technique']['sous_criteres'].items()}
    obtenu = {s['code']: s['poids'] for c in crit for s in c['sous_criteres'] if c['code'] == '1'}
    assert obtenu == attendu

    # 8. Pièces : attestation de visite et cadre de réponse éliminatoires, mémoire facultatif
    pieces = {p['piece']: p for p in f['pieces_exigees']['valeur']}
    assert pieces['Attestation de visite signée']['eliminatoire']
    assert pieces['Cadre de réponse technique']['eliminatoire']
    assert not pieces['Mémoire technique']['obligatoire']
    assert pieces['DPGF']['obligatoire']

    # 9. Clause sociale : 180 h pour le lot 3
    assert {'Lot 3': 180}.items() <= {h['element']: h['heures'] for h in f['heures_insertion']['valeur']}.items()

    # 10. Questions-réponses : toutes les questions publiées sont découpées, sans doublon
    nums = [q['num'] for q in res['questions_reponses']]
    assert len(nums) == len(set(nums)) and len(nums) >= 55

    # 11. Les plans ne sont pas lus pour la fiche ; le RC, le CCAP et les Q/R le sont
    lus = {e['type'] for e in res['inventaire'] if e.get('lu')}
    assert {'RC', 'CCAP', 'QR', 'CRT'} <= lus and 'PLAN' not in lus

    # 12. Format interface : la fiche peut être pré-remplie
    ui = A.fiche_pour_interface(res)
    assert ui['reference'] == 'MX25-132' and ui['visiteCondition'] == 'oui' and len(ui['lots']) == 4


@pytest.mark.parametrize('texte', [
    # restitution ligne par ligne (pdftotext)
    "Le nombre d'heures est fixé à : Elément du contrat Nombre d'heures d'insertion Macro lot 1 (sous-lots 1 à 8) 1 000 heures "
    "Macro lot 2 (sous-lots 9 à 12) 600 heures Lot 3 180 heures Lot 4 20 heures ■",
    # restitution colonne par colonne (PyMuPDF) : deux libellés avant leurs valeurs
    "Le nombre d'heures est fixé à :\nElément du contrat\nNombre d'heures d'insertion\nMacro lot 1 (sous-lots 1 à 8)\n1 000 heures\n"
    "Macro lot 2 (sous-lots 9 à 12)\nLot 3\n600 heures\n180 heures\nLot 4\n20 heures\n■",
])
def test_heures_insertion_independantes_de_l_ordre_de_lecture(tmp_path, texte):
    f = tmp_path / 'ccap.txt'
    f.write_text(texte, encoding='utf-8')
    res = A.analyser([{'id': '1', 'relpath': 'DCE/X CCAP.txt', 'filename': 'X CCAP.txt', 'storepath': str(f),
                       'size': f.stat().st_size, 'sha256': None}])
    h = {x['element']: x['heures'] for x in res['fiche']['heures_insertion']['valeur']}
    assert h == {'Macro lot 1 (sous-lots 1 à 8)': 1000, 'Macro lot 2 (sous-lots 9 à 12)': 600, 'Lot 3': 180, 'Lot 4': 20}


def test_visite_sans_formulaire_d_attestation_dans_le_dce(tmp_path):
    # Régression : sans pièce « attestation de visite » dans le DCE, la recherche dans le RC ne doit pas planter
    f = tmp_path / 'rc.txt'
    f.write_text("Consultation n° X-1. Les candidats doivent obligatoirement effectuer une visite. Joindre l'attestation de visite.", 'utf-8')
    res = A.analyser([{'id': '1', 'relpath': 'DCE/X-1 RC.txt', 'filename': 'X-1 RC.txt', 'storepath': str(f), 'size': 10, 'sha256': None}])
    assert res['fiche']['visite']['valeur'] == 'oui' and res['fiche']['visite']['attestation'] is True


RC_STYLE_MINISTERE = """Ministère de l'Intérieur
- - - - - -
Travaux de rénovation de la salle des fêtes
REGLEMENT DE CONSULTATION (RC)
Date et heure limites de remise des candidatures et des offres :
Vendredi 8 novembre 2024 à 12h00
SOMMAIRE
ARTICLE 1 OBJET ............................................. 3
Article 1 OBJET DE LA CONSULTATION
La présente consultation a pour objet la rénovation de la salle des fêtes communale.
LOT 01 – TRAVAUX D'AMENAGEMENT ;
LOT 02 – PLOMBERIE ;
LOT 03 – COURANTS FORTS et COURANTS FAIBLES ;
Maîtrise d'œuvre
Le type de la mission confiée au maître d'œuvre est la mission de base, dont le titulaire est :
ACME INGENIERIE
12, rue des Lilas 75000 Paris
Le mémoire technique aura un maximum de 25 pages (hors annexes utiles).
Un extrait K Bis de moins de 3 mois ; un relevé d'identité bancaire.
Article 5 JUGEMENT DES CANDIDATURES ET DES OFFRES
L'offre économiquement la plus avantageuse appréciée en fonction des critères énoncés ci-dessous :
- Valeur technique de l'offre (60%) appréciée au regard :
o Du mémoire technique, ventilé comme suit :
Organisation et tenue de chantier : 40%
Moyens techniques, matériels, matériaux et produits proposés : 20%.
- Le prix des prestations (40%).
La référence de la consultation est TRAVX24;
Pour obtenir tous les renseignements complémentaires qui leur seraient nécessaires, les concurrents devront
contacter le maître d'ouvrage au plus tard 6 jours avant la date limite de remise des offres.
"""


def test_rc_autres_formulations(tmp_path):
    # Formulations d'un autre acheteur que Polytechnique : mois en lettres, « dont le titulaire est »,
    # lots « LOT 01 – … », critères en pourcentages avec sous-critères, limite de pages du mémoire.
    d = tmp_path / 'DCE'
    d.mkdir()
    (d / 'XX - RC.txt').write_text(RC_STYLE_MINISTERE, encoding='utf-8')
    res = A.analyser(_documents_depuis_dossier(d), cache_dir=tmp_path / 'cache')
    f = res['fiche']
    assert f['date_limite']['iso'] == '2024-11-08T12:00'
    assert f['date_limite_questions']['valeur'].startswith('02/11/2024')
    assert f['objet']['valeur'].startswith('La rénovation de la salle des fêtes')
    assert f['acheteur']['valeur'] == "Ministère de l'Intérieur"
    assert f['reference']['valeur'] == 'TRAVX24'
    assert f['moe']['valeur'] == 'ACME INGENIERIE'
    assert [l['intitule'] for l in f['lots']['valeur']] == ["Travaux d'amenagement", 'Plomberie', 'Courants forts et courants faibles']
    c = f['criteres']['valeur']
    assert [(x['libelle'], x['poids']) for x in c] == [("Valeur technique de l'offre", 60), ('Le prix des prestations', 40)]
    assert [s['poids'] for s in c[0]['sous_criteres']] == [40, 20]
    assert f['memoire_pages']['valeur'] == '25 pages maximum'
    pieces = [p['piece'] for p in f['pieces_exigees']['valeur']]
    assert 'Extrait Kbis' in pieces and "Relevé d'identité bancaire" in pieces


def test_classement_annexes_et_plans():
    assert A.classer('DCE/TF057 - Annexe CCAP - RAT.pdf') == 'DIAGNOSTIC'
    assert A.classer('DCE/TF057 - Annexe CCAP - PIC.pdf') == 'PLAN'
    assert A.classer('DCE/I23110_DCE_Depot_TNI-RDC-A.pdf') == 'PLAN'
    assert A.classer('DCE/TF057 - CCAP.pdf') == 'CCAP'


def test_ae_validite_et_delai(tmp_path):
    d = tmp_path / 'DCE'
    d.mkdir()
    (d / 'XX - RC.txt').write_text('REGLEMENT DE CONSULTATION', encoding='utf-8')
    (d / 'XX - AE - LOT 1.txt').write_text(
        "L'offre ne nous lie que si son acceptation nous est notifiée dans un délai de cent quatre-vingt (180) jours "
        "à compter de la date limite. ARTICLE 5 - DÉLAIS Le délai total d’exécution de l’ensemble des travaux "
        "(période de préparation comprise) est fixé à 5 mois. Il commence à courir.", encoding='utf-8')
    f = A.analyser(_documents_depuis_dossier(d), cache_dir=tmp_path / 'cache')['fiche']
    assert f['validite_offres']['valeur'] == '180 jours'
    assert f['delai_execution']['valeur'] == '5 mois'


RC_STYLE_SEM = """REGLEMENT DE CONSULTATION
OBJET DU MARCHE : Travaux de modernisation des parcs
N° DOSSIER D'AFFAIRES : 2026-01-01-TEST
Pouvoir adjudicateur : SOCIETE TEST
Activité : Stationnement
Adresse : 1 rue de la Paix 75002 Paris
Date limite de réception des candidatures et offres pour les lots 2, 3 : 8 avril 2026 - 12h00
Date limite de réception des candidatures et offres pour les lots 1 et 5 : 13 avril 2026 -12h00
Date limite de dépôt des questions sur la plateforme : 1er avril 2026 - 12h00
☒ 2.3.A La proposition de variantes par les candidats n'est pas autorisée.
☐ 2.3.B La proposition de variantes par les candidats est autorisée.
- Lot n° 1 : Curage et Plomberie Parcs
Nature et étendue des prestations : Travaux de curage
- Lot n° 2 : Chauffage, Ventilation et Climatisation
Nature et étendue des prestations : Travaux de chauffage
une candidature doit être déposée par un candidat ayant réalisé en 2025 un chiffre d'affaires au moins égal à :
- 1 100 000€ HT pour le lot 1 :
- 215 000€ HT pour le lot 2 ;
Le nombre maximal de lots pouvant être attribués au même soumissionnaire est fixé à 2.
1/ Prix : critère noté sur 45 points
2/ Qualité et adéquation de l'offre : critère noté sur 50 points selon la répartition suivante :
- Contenu du mémoire méthodologique – 30 points ;
- Moyens techniques et humains – 15 points ;
- Planning – 5 points ;
3/ Contribution au développement durable : critère noté sur 5 points
Se présenter à la visite prévue le 27 mars 2026 à 9h00 sur le parc. Les candidats doivent obligatoirement effectuer une visite.
"""


def test_rc_dates_par_lot_points_et_cases_a_cocher(tmp_path):
    d = tmp_path / 'DCE'
    d.mkdir()
    (d / 'TEST _ Reglement de consultation v2.txt').write_text(RC_STYLE_SEM, encoding='utf-8')
    (d / 'TEST _ Reglement de consultation.txt').write_text('REGLEMENT DE CONSULTATION ancienne version', encoding='utf-8')
    res = A.analyser(_documents_depuis_dossier(d), cache_dir=tmp_path / 'cache', lots_retenus=['5'])
    f, titres = res['fiche'], [a['titre'] for a in res['alertes']]
    assert f['reference']['valeur'] == '2026-01-01-TEST' and f['reference']['source'].endswith('v2.txt')
    assert f['objet']['valeur'] == 'Travaux de modernisation des parcs'
    assert f['acheteur']['valeur'] == 'SOCIETE TEST'
    assert f['date_limite']['iso'] == '2026-04-13T12:00'          # date du lot retenu (5), pas la plus proche
    assert len(f['date_limite']['par_lot']) == 2 and 'Dates limites différentes selon les lots' in titres
    assert f['date_limite_questions']['valeur'] == '01/04/2026 à 12h00'
    assert f['variantes']['valeur'] == 'Non autorisées'         # l'option non cochée est ignorée
    assert [l['code'] for l in f['lots']['valeur']] == ['1', '2']
    assert f['lots']['valeur'][1]['intitule'] == 'Chauffage, Ventilation et Climatisation'
    c = f['criteres']['valeur']
    assert [(x['code'], x['poids']) for x in c] == [('1', 45), ('2', 50), ('3', 5)] and len(c[1]['sous_criteres']) == 3
    assert "Chiffre d'affaires minimum exigé par lot" in titres and 'Au plus 2 lot(s) par candidat' in titres
    assert f['visite']['creneaux'] == ['27 mars 2026 à 9h00']


RC_STYLE_TABLEAU = """RÈGLEMENT DE LA CONSULTATION
Appel d’offres ouvert – Consultation n° 2026-XX-04 à 12
Le présent règlement de la consultation concerne la rénovation d’un immeuble de bureaux. Il est établi en application des textes.
La date limite de réception des plis (candidatures et offres) est fixée au : 30 juillet 2026 – 11h00
Le délai de validité des offres est fixé à 6 mois à compter de la date limite de réception des offres.
2.3. Variantes Aucune variante n'est autorisée.
la consultation est décomposée en 3 lots : n° du lot Description 2026-XX-04 – Lot n°01 Installation de chantier
2026-XX-05 – Lot n°02 Démolitions Gros œuvre 2026-XX-06 – Lot n°03 Espaces Verts 1.5. Prestations supplémentaires
Un mémoire technique – limité à 30* pages hors annexes
Les critères retenus pour le jugement des offres sont pondérés : N° Critères Pondération Principales pièces
1 Offre de prix Incluant le respect du montant global. 40% AE / DPGF
2 Qualité de la méthodologie Le candidat doit présenter une méthodologie. 45% Mémoire technique
"""


def test_rc_criteres_en_tableau_sur_deux_pages(tmp_path):
    d = tmp_path / 'DCE'
    d.mkdir()
    (d / 'XX-RC.txt').write_text(RC_STYLE_TABLEAU, encoding='utf-8')
    docs = _documents_depuis_dossier(d)
    corpus_pages = [RC_STYLE_TABLEAU, 'Page 10 sur 12 3 Qualité sur les dispositifs QHSE Le candidat doit démontrer 15% Mémoire']
    cache = tmp_path / 'cache'
    cache.mkdir()
    import json as _j
    (cache / f"{docs[0]['sha256']}.json").write_text(_j.dumps(corpus_pages), encoding='utf-8')
    f = A.analyser(docs, cache_dir=cache)['fiche']
    assert f['objet']['valeur'].startswith('La rénovation d’un immeuble') or f['objet']['valeur'].startswith("La rénovation d'un immeuble")
    assert f['date_limite']['iso'] == '2026-07-30T11:00'
    assert f['validite_offres']['valeur'] == '6 mois'
    assert f['variantes']['valeur'] == 'Non autorisées'
    assert [l['intitule'] for l in f['lots']['valeur']] == ['Installation de chantier', 'Démolitions Gros œuvre', 'Espaces Verts']
    assert f['memoire_pages']['valeur'] == '30 pages maximum'
    assert [(c['libelle'], c['poids']) for c in f['criteres']['valeur']] == [
        ('Offre de prix', 40), ('Qualité de la méthodologie', 45), ('Qualité sur les dispositifs QHSE', 15)]


RC_STYLE_PLACE = """REGLEMENT DE LA CONSULTATION
N° de procédure : P9999-AOO-TEST
La présente consultation porte sur des travaux de réaménagement du siège social.
Date et heure limites de remise des plis : jeudi 12 février 2026 à 12h00
mardi 17 février 2026 à 14h00
Une visite préalable obligatoire sur site est organisée.
Les candidats ne sont pas autorisés à présenter de solution variante.
CRITERE 1 : Prix des prestations (50 %)
CRITERE 2 : Performance environnementale (10 %)
CRITERE 3 : Valeur technique (40 %)
Sous critère 1 : Méthodologie 20 %
Sous critère 2 : Moyens humains 20 %
Le chiffre d'affaires pondéré minimum exigé est le suivant :
Lot n°01 400 000 € H.T.
Lot n°06 3 500 000 € H.T.
En cas de candidature à plusieurs lots, les seuils se cumulent.
"""


def test_rc_style_place_deux_dates_criteres_et_ca(tmp_path):
    d = tmp_path / 'DCE'
    d.mkdir()
    (d / 'RC.txt').write_text(RC_STYLE_PLACE, encoding='utf-8')
    res = A.analyser(_documents_depuis_dossier(d), cache_dir=tmp_path / 'cache')
    f, titres = res['fiche'], [a['titre'] for a in res['alertes']]
    assert f['reference']['valeur'] == 'P9999-AOO-TEST'
    assert f["objet"]["valeur"].lower().startswith("des travaux de réaménagement")
    assert f['date_limite']['iso'] == '2026-02-17T14:00' and 'Deux dates limites dans le RC' in titres
    assert f['variantes']['valeur'] == 'Non autorisées'
    assert 'Visite obligatoire' in titres
    c = f['criteres']['valeur']
    assert [(x['code'], x['poids']) for x in c] == [('1', 50), ('2', 10), ('3', 40)] and len(c[2]['sous_criteres']) == 2
    assert "Chiffre d'affaires minimum exigé par lot" in titres


def test_registre_questions_reponses_tableur():
    pages = ["Entité d'Achat : ACOSS\nQuestions | Réponses\n"
             "La date limite est-elle bien le 17/02 ? | Oui, la date limite de remise des offres est fixée au 17/02/2026.\n"
             "Peut-on visiter le site un autre jour ? | Non."]
    q = A.parser_qr(pages, 'Questions réponses.xls')
    assert [x['num'] for x in q] == [1, 2] and q[0]['reponse'].startswith('Oui')


def test_classement_par_dossiers_et_lot_par_corps_d_etat():
    assert A.classer('DCE/02_Pièces graphiques/04_Electricité CFO Cfa/01_Sols/URSSAF_PRO_PG_ELEC_N0.pdf') == 'PLAN'
    assert A.classer('DCE/Structure/1-Rapports de diagnostic/e_2025-10-20_milton.pdf') == 'DIAGNOSTIC'
    assert A.classer('DCE/Pièces écrites/659_ANJOU_DCE_NOT_ARC_07002_Notice architecturale.pdf') == 'NOTICE'
    assert A.classer('DCE/Admin/Acte spécial sous-traitance rang 1.pdf') == 'FORMULAIRE'
    assert A.classer('DCE/Pièces écrites/659_ANJOU_DCE_NOT_OPC_22001_Calendrier directeur.pdf') in ('NOTICE', 'PLANNING')
    lots = [{'numero': '6', 'intitule': 'Courants forts/faibles, SSI et GTB'}, {'numero': '7', 'intitule': 'CVC / plomberie – sanitaires'},
            {'numero': '4', 'intitule': 'Peinture Parcs Milton et Montholon'}, {'numero': '5', 'intitule': 'Electricité Parcs Milton et Montholon'}]
    assert A.lot_par_corps_etat('Plans lots techniques/04_Electricité CFO Cfa Sureté SSI GTB/plan.pdf', lots) == '6'
    assert A.lot_par_corps_etat('Plans lots techniques/03_Plomberies sanitaires/Plan R+1.pdf', lots) == '7'
    assert A.lot_par_corps_etat('DCE Milton/PE/Admin/plan.pdf', lots) is None      # « Milton » est dans deux intitulés


def test_versions_et_fichiers_techniques():
    assert A.classer('DCE/PG/SPK/plot.log') == 'IGNORE' and A.classer('DCE/Plans/GaAP_000-CTB-001.ctb') == 'IGNORE'
    assert A.classer('DCE/~$CCTP lot 5.docx') == 'IGNORE'
    b1, r1 = A.cle_version('DCE/P2539-A00-DRH-RC.pdf')
    b2, r2 = A.cle_version('DCE/P2539-A00-DRH-RC modifie bis.pdf')
    b3, r3 = A.cle_version('DCE/P2539-A00-DRH-RC modifie.pdf')
    assert b1 == b2 == b3 and r1 < r3 < r2
    assert A.cle_version('Reglement de consultation.pdf')[1] < A.cle_version('Reglement de consultation v2.pdf')[1]
    assert A.cle_version('p_2026-01-30_cctp_lot_03.pdf')[0] == A.cle_version('p_2026-02-12_cctp_lot_03.pdf')[0]


def test_corrections_manuelles_du_classement(tmp_path):
    d = tmp_path / 'DCE'
    (d / 'Divers').mkdir(parents=True)
    (d / 'Divers' / 'document 12.txt').write_text(RC_STYLE_PLACE, encoding='utf-8')
    (d / 'Divers' / 'plan elec.pdf').write_bytes(b'')
    docs = _documents_depuis_dossier(d)
    avant = A.analyser(docs, cache_dir=tmp_path / 'c')
    assert avant['fiche']['reference']['statut'] != 'extrait'          # pièce non reconnue : le RC n'est pas lu
    corr = {'DCE/Divers/document 12.txt': {'type': 'RC', 'lot': None}, 'DCE/Divers/plan elec.pdf': {'type': None, 'lot': '6'}}
    apres = A.analyser(docs, cache_dir=tmp_path / 'c', corrections=corr)
    assert apres['fiche']['reference']['valeur'] == 'P9999-AOO-TEST'
    inv = {e['relpath']: e for e in apres['inventaire']}
    assert inv['DCE/Divers/document 12.txt']['corrige'] and inv['DCE/Divers/plan elec.pdf']['lot'] == '6'


def test_champs_corriges_et_valides(tmp_path):
    d = tmp_path / 'DCE'
    d.mkdir()
    (d / 'RC.txt').write_text(RC_STYLE_PLACE, encoding='utf-8')
    res = A.analyser(_documents_depuis_dossier(d), cache_dir=tmp_path / 'c')
    out = A.appliquer_champs(res, {'date_limite': {'valeur': '20/02/2026 à 10h00', 'verifie': True, 'auteur': 'Sami'},
                                   'reference': {'valeur': None, 'verifie': True},
                                   'lieu': {'valeur': 'Montreuil', 'verifie': False}})
    f = out['fiche']
    assert f['date_limite']['valeur'] == '20/02/2026 à 10h00' and f['date_limite']['iso'] == '2026-02-20T10:00'
    assert f['date_limite']['valeur_dce'] == '17/02/2026 à 14h00' and f['date_limite']['verifie']
    assert f['reference']['valeur'] == 'P9999-AOO-TEST' and f['reference']['verifie'] and not f['reference'].get('corrige')
    assert f['lieu']['valeur'] == 'Montreuil' and f['lieu']['saisie'] and 'lieu' in out['synthese']['champs_extraits']
    assert res['fiche']['date_limite']['valeur'] == '17/02/2026 à 14h00'          # le résultat brut n'est pas modifié


CCAP_TEST = """CAHIER DES CLAUSES ADMINISTRATIVES PARTICULIERES
ARTICLE 5 - PRIX
Les prix du marché sont révisables selon les modalités ci-après.
Retenue de garantie : les règlements sont diminués d'une retenue de garantie d'un taux de 5,0% calculée sur le montant TTC.
Avance : une avance est prévue. Le taux de cette avance est fixé à 5 % du montant initial.
Délai de paiement : le délai de paiement est de 30 jours à compter de la réception de la demande de paiement.
ARTICLE 9 - PENALITES
En cas de retard dans l'exécution, le titulaire subit une pénalité journalière de 300 € HT par jour calendaire de retard.
Le montant total des pénalités ne peut excéder 10 % du montant du marché.
En cas d'absence aux réunions de chantier, il sera passible d'une pénalité de 150 € par absence constatée.
"""


def test_clauses_du_ccap(tmp_path):
    d = tmp_path / 'DCE'
    d.mkdir()
    (d / 'CCAP.txt').write_text(CCAP_TEST, encoding='utf-8')
    (d / 'RC.txt').write_text(RC_STYLE_PLACE + "\nLe mémoire technique ne devra pas dépasser 20 pages au format A4, police Arial 11.\n", encoding='utf-8')
    res = A.analyser(_documents_depuis_dossier(d), cache_dir=tmp_path / 'c')
    v = {c['cle']: c['valeur'] for c in res['clauses']}
    assert v['penalites_retard'] == '300 € par jour' and v['plafond_penalites'] == '10 % du montant'
    assert v['retenue_garantie'] == '5,0 %' and v['avance'] == '5 %' and v['delai_paiement'] == '30 jours'
    assert v['variation_prix'].lower().startswith('révisable')
    assert any(c['cle'] == 'autre_penalite' and c['valeur'].startswith('150 €') for c in res['clauses'])
    assert any(r['type'] == 'forme' and '20 pages' in r['texte'] for r in res['regles_memoire'])


def test_versions_avec_code_de_consultation_et_type_de_piece():
    ig = {'dirtq'}
    a = A.cle_version('2026_01_01_DIRTQ _ CDPGF_cfo_cfa_montholon.xlsx', ig)
    b = A.cle_version('p_2026-02-06_cdpgf_cfo_cfa_montholon.xlsx', ig)
    c = A.cle_version('p_2026-01-30_cdpgf_cfo_cfa_milton.xlsx', ig)
    assert a[0] == b[0] != c[0] and a[1] < b[1]
    assert A.cle_version('DPGF Lot 6.xlsx')[0] != A.cle_version('DPGF Lot 7.xlsx')[0]


def test_additif_la_version_recente_l_emporte(tmp_path):
    # Un additif remplace le RC (« _V2 ») : la date de remise lue est celle du RC récent, l'ancien reste dans l'inventaire.
    d = tmp_path / 'DCE'
    (d / 'Additif_1').mkdir(parents=True)
    (d / '01_RC_Reglement_de_consultation.txt').write_text(
        "REGLEMENT DE LA CONSULTATION\nDate limite de remise des offres : 15/01/2027 à 12h00\n", encoding='utf-8')
    (d / 'Additif_1' / '01_RC_Reglement_de_consultation_V2.txt').write_text(
        "REGLEMENT DE LA CONSULTATION\nDate limite de remise des offres : 29/01/2027 à 12h00\n", encoding='utf-8')
    r = A.analyser(_documents_depuis_dossier(d), cache_dir=tmp_path / 'c')
    inv = {e['relpath']: e for e in r['inventaire']}
    assert inv['DCE/01_RC_Reglement_de_consultation.txt'].get('ancienne_version')
    assert r['fiche']['date_limite']['valeur'].startswith('29/01/2027')
    assert r['fiche']['date_limite']['source'].endswith('_V2.txt')


def test_analyse_croisee_interfaces_rse_contraintes(tmp_path):
    d = tmp_path / 'DCE'
    d.mkdir()
    (d / 'RC.txt').write_text(
        "REGLEMENT DE LA CONSULTATION\nLot 1 : Gros œuvre\nLot 3 : Plâtrerie, faux plafonds\nLot 5 : Électricité\n"
        "Le titulaire réalisera 350 heures d'insertion au titre de la clause d'insertion sociale. "
        "Les travaux se déroulent en site occupé.\n", encoding='utf-8')
    (d / 'CCTP lot 5 Electricite.txt').write_text(
        "Les trappes en faux plafond sont réalisées par le lot plâtrerie (lot 3). "
        "Les réservations sont à la charge du lot 1. Les travaux de nuit sont interdits.\n", encoding='utf-8')
    r = A.analyser(_documents_depuis_dossier(d), cache_dir=tmp_path / 'c')
    inter = {(x['lot'], x['autre']): x for x in r['interfaces']}
    assert ('5', '3') in inter and inter[('5', '3')]['mentions'] == 1 and ('5', '1') in inter
    assert any(x['theme'] == 'Insertion sociale' for x in r['rse'])
    assert any(a['categorie'] == 'RSE / insertion' and a['priorite'] == 'haute' for a in r['alertes'])
    assert {'Site occupé', 'Horaires et accès'} <= {x['theme'] for x in r['contraintes']}


def test_dossier_de_reponse_de_l_entreprise_ecarte():
    # Le dossier de réponse de SIE glissé avec le DCE (offre, candidature, pièces financières) n'est ni lu ni envoyé à l'IA
    for chemin in ('X/Dossier de réponse/Offre/04-01 - Cadre de reponse technique SIE.pdf', 'X/Dossier de réponse/Candidature/1-Formulaire DC1.pdf',
                   'Candidature/RIB CA Certifié.pdf', 'Offre/AE lot 3 signé.pdf', 'Réponses/Mémoire.docx', 'Divers/BILAN 31.12.2024.pdf'):
        assert A.classer(chemin) == 'REPONSE_SIE', chemin
    for chemin, attendu in (('DCE/Offre/AE.pdf', 'AE'), ('DCE/Candidature/DC1.doc', 'FORMULAIRE'), ('DCE/MX25-132 RC.pdf', 'RC'),
                            ('DCE/Questions-réponses 06.10.2026.pdf', 'QR'), ('DCE/Bilan carbone.pdf', 'AUTRE')):
        assert A.classer(chemin) == attendu, chemin
    assert 'REPONSE_SIE' in A.NON_LUS


def test_criteres_sans_doublon_ni_libelle_coupe():
    sc = [{'code': '1.1', 'libelle': 'Méthodologie', 'poids': 15}, {'code': '1.2', 'libelle': 'Délai (moyens associés)', 'poids': 15}]
    c = A.nettoyer_criteres([{'code': '1', 'libelle': 'Valeur technique', 'poids': 50, 'sous_criteres': sc + sc},
                             {'code': '2', 'libelle': 'Prix (critère pondéré à', 'poids': 40, 'sous_criteres': []},
                             {'code': '1', 'libelle': 'Valeur technique', 'poids': 50, 'sous_criteres': []},
                             {'code': '3', 'libelle': 'Démarche environnementale (critère pondéré à', 'poids': 10, 'sous_criteres': []}])
    assert [x['code'] for x in c] == ['1', '2', '3'] and [x['code'] for x in c[0]['sous_criteres']] == ['1.1', '1.2']
    assert c[1]['libelle'] == 'Prix' and c[2]['libelle'] == 'Démarche environnementale'
    assert c[0]['sous_criteres'][1]['libelle'] == 'Délai (moyens associés)'


def test_points_structurants_sans_bruit():
    for bruit in ("SOMMAIRE PRESCRIPTIONS COMMUNES 6 PRESENTATION DU PROJET 6 CLASSEMENT INCENDIE 6",
                  "Qualibat : https://www.qualibat.com/nomenclature-qualibat Lien Qualifelec",
                  "DELAI D'EXECUTION DES TRAVAUX 4.2", "Horaires de travail Erreur ! Signet non défini",
                  "3.1.3 Travaux de protection des ouvrages existants 3.1.4 Etudes d'exécution",
                  "CCTP Lot 2 – Kardham Page 13 / 55 RAPPEL SUR LES RESPONSABILITE RSE"):
        assert A._bruit(bruit), bruit
    for phrase in ("Les travaux auront lieu en site occupé", "Le délai d'exécution est de 8 mois, période de préparation de 1 mois incluse",
                   "PRESENCE DE MATERIAUX ET PRODUITS CONTENANT DE L'AMIANTE"):
        assert not A._bruit(phrase), phrase
    vus = []
    assert not A._deja_vu("Structure 2 macro lots Délai 18 mois Développement durable Clause sociale", vus)
    assert A._deja_vu("2 macro lots Délai 18 mois Développement durable Clause sociale - Clause environnementale", vus)


def test_clause_d_insertion_niee_non_retenue(tmp_path):
    d = tmp_path / 'DCE'
    d.mkdir()
    (d / 'CCAP.txt').write_text("CLAUSE D'INSERTION SOCIALE. Le marché ne fait pas l'objet d'une clause de réinsertion sociale.\n", encoding='utf-8')
    r = A.analyser(_documents_depuis_dossier(d), cache_dir=tmp_path / 'c')
    assert not any(x['theme'] == 'Insertion sociale' for x in r['rse'])


def test_interfaces_depuis_les_questions_reponses():
    class C:
        def de_type(self, *t):
            return []
    lots = [{'numero': 'Macro-lot 2', 'code': 'ML2', 'sous_lots': [{'numero': '2.1', 'intitule': 'Réalisation de travaux de chauffage, ventilation - CVC'},
                                                                   {'numero': '2.4', 'intitule': 'Gaz spéciaux'}]},
            {'numero': 'Lot 3', 'code': '3', 'intitule': 'Electricité CFO CFA', 'sous_lots': []},
            {'numero': 'Lot 4', 'code': '4', 'intitule': "Pose d'ascenseur", 'sous_lots': []}]
    qr = [{'num': '29', 'question': 'CCTP Gaz spéciaux p.15 : le lot 3 doit-il fournir les attentes des centrales gaz ?', 'reponse': 'Oui.', 'source': 'QR.pdf', 'page': 2},
          {'num': '32', 'question': 'Sous-comptages des ventilateurs ?', 'reponse': 'À prévoir au lot CVC, compteurs dans les armoires du lot 3.', 'source': 'QR.pdf', 'page': 3},
          {'num': '34', 'question': "CCTP Ascenseur : ligne téléphonique ?", 'reponse': 'Prévoir la ligne au lot 3.', 'source': 'QR.pdf', 'page': 3}]
    inter = {(x['lot'], x['autre']): x for x in A.interfaces_lots(C(), lots, qr)}
    assert {('3', '2.4'), ('3', '2.1'), ('3', '4')} <= set(inter)
    assert inter[('3', '2.4')]['extraits'][0]['qr'] == '29'


def test_delai_ecrit_en_lettres_et_en_chiffres(tmp_path):
    d = tmp_path / 'DCE'
    d.mkdir()
    (d / 'RC.txt').write_text("REGLEMENT DE LA CONSULTATION\nDurée du marché ou délai d'exécution : Le délai d'exécution des travaux est fixé "
                              "à vingt-quatre (24) mois y compris période de préparation de trois (3) mois.\n", encoding='utf-8')
    r = A.analyser(_documents_depuis_dossier(d), cache_dir=tmp_path / 'c')
    assert r['fiche']['delai_execution']['valeur'] == '24 mois'
