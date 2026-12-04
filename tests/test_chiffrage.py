"""Chiffrage : familles, articles issus de la DPGF, calcul du prix de vente (prix fournisseur × (1 + coef) + heures × taux)."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import chiffrage as C  # noqa: E402

P = C.parametres_effectifs({'coef': 0.30, 'taux_horaire': 50}, None)


def test_familles():
    assert C.famille('Disjoncteur débrochable 1000A') == 'Tableaux et distribution'
    assert C.famille('Bloc autonome d’éclairage de sécurité') == 'Éclairage de sécurité'
    assert C.famille('Détecteur optique de fumée') == 'Sécurité incendie (SSI)'
    assert C.famille('Prise RJ45 cat 6A') == 'Courants faibles et VDI'        # fournisseur CFA
    assert C.famille('Détecteur de présence plafond') == 'Éclairage'          # le mot le plus long l'emporte
    assert C.famille('Détecteur bi volumétrique') == 'Sûreté (accès, intrusion, vidéo)'
    assert C.famille('Diffuseurs visuels d’alarme feu') == 'Sécurité incendie (SSI)'
    assert C.famille('Coffret prises de courants (type 3-1)') == 'Tableaux et distribution'
    assert C.famille('Signalisation lumineuse (Verrine)') == 'Divers'
    perso = C.regles_familles([('Éclairage', 'verrine, luminaire*')])
    assert C.famille('Signalisation lumineuse (Verrine)', regles=perso) == 'Éclairage' and C.famille('Luminaires LED', regles=perso) == 'Éclairage'
    assert C.famille('Réalisation des études d’exécution') == 'Études, essais et prestations'
    assert C.famille('Truc inconnu') == 'Divers'


def test_prix_de_vente():
    a = C.calculer({'prix_fournisseur': 100, 'heures': 2, 'qte_dce': 3}, P)
    assert a['pu_materiel'] == 130 and a['main_oeuvre'] == 100 and a['pu_vente'] == 230 and a['total'] == 690
    b = C.calculer({'prix_fournisseur': 100, 'coef': 0.5, 'qte_dce': 1, 'qte_sie': 2}, P)    # coef forcé, quantité SIE prioritaire
    assert b['pu_vente'] == 150 and b['total'] == 300 and b['coef_force'] and b['ecart_qte_pct'] == 100.0
    c = C.calculer({'heures': 4, 'qte_dce': 1}, P)                                              # prestation sans matériel
    assert c['pu_vente'] == 200 and c['manque'] == []
    d = C.calculer({'heures': 4, 'qte_dce': 1}, C.parametres_effectifs({'coef': 0.3}, None))     # taux horaire non saisi
    assert d['pu_vente'] is None and 'taux horaire' in d['manque']
    e = C.calculer({'qte_dce': 5}, P)
    assert e['pu_vente'] is None and 'prix fournisseur' in e['manque']


def test_parametres_du_dossier_prioritaires():
    p = C.parametres_effectifs({'coef': 0.30, 'taux_horaire': 50}, {'coef': 0.25, 'taux_horaire': None})
    assert p['coef'] == 0.25 and p['taux_horaire'] == 50 and p['coef_global'] == 0.30
    assert C.parametres_effectifs({}, None)['coef'] == 0.30


def test_articles_depuis_dpgf_sans_titres():
    structure = {'lignes': [
        {'type': 'poste', 'designation': 'ETUDES D\'EXECUTION', 'unite': '0', 'qte': 0, 'row': 15},
        {'type': 'poste', 'designation': 'Réalisation des études d\'exécution', 'unite': 'Ens', 'qte': None, 'row': 16},
        {'type': 'poste', 'designation': '', 'unite': '0', 'qte': 0, 'row': 17},
        {'type': 'titre', 'designation': 'ECLAIRAGE', 'row': 18},
        {'type': 'poste', 'designation': 'Downlight LED 10 W', 'unite': 'U', 'qte': 24, 'row': 19}]}
    arts = C.articles_depuis_dpgf(structure, '6', 'doc1', 'DCE/DPGF Lot 6.xlsx')
    assert [a['designation'] for a in arts] == ["Réalisation des études d'exécution", 'Downlight LED 10 W']
    assert arts[0]['section'] == "ETUDES D'EXECUTION" and arts[1]['qte_dce'] == 24 and arts[1]['famille'] == 'Éclairage'


def test_rapprochement_d_un_metre():
    arts = [{'id': 1, 'numero': '1.1', 'designation': 'Downlight LED 10 W'},
            {'id': 2, 'numero': '', 'designation': 'Câble U1000R2V 3G2,5'},
            {'id': 3, 'numero': '', 'designation': 'Bloc autonome d’éclairage de sécurité'}]
    lignes = [{'reference': '1.1', 'designation': 'Spot', 'quantite': 24},
              {'reference': '', 'designation': 'cable U1000 R2V 3G2.5', 'quantite': 120},
              {'reference': '', 'designation': 'Bloc autonome eclairage securite', 'quantite': 8},
              {'reference': '', 'designation': 'Chemin de câbles 200 mm', 'quantite': 40}]
    r = C.rapprocher_metre(arts, lignes)
    assert [x['article_id'] for x in r] == [1, 2, 3, None]


def test_section_numerotee_avec_son_titre():
    s = {'lignes': [{'type': 'titre', 'numero': '5.2.1', 'designation': 'TGBT'},
                    {'type': 'poste', 'designation': 'Sous comptage dédié', 'unite': 'ENS', 'qte': 1, 'section': '5.2.1', 'row': 3}]}
    assert C.articles_depuis_dpgf(s, '3', 'd', 'x')[0]['section'] == '5.2.1 — TGBT'
