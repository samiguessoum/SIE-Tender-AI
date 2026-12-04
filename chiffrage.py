"""Chiffrage SIE : liste des articles d'un lot et calcul du prix de vente.

Règle de prix (validée avec SIE) :
    PU de vente = prix fournisseur × (1 + coefficient) + heures de main-d'œuvre × taux horaire
Trois niveaux de réglage : Paramètres de SIE (coefficient 30 % par défaut, taux horaire à saisir),
valeurs propres au dossier, et forçage article par article.

Les prix restent sur le serveur SIE : ils ne sont jamais envoyés à l'IA.
"""
from __future__ import annotations

import re
import unicodedata

COEF_DEFAUT = 0.30

# Familles d'articles (servent aux demandes de prix par fournisseur). Ordre = priorité de reconnaissance.
# Familles d'articles : listes de mots modifiables par SIE (Paramètres). L'article prend la famille dont le mot
# trouvé est le plus long (« détecteur de présence » -> Éclairage plutôt que « détecteur » -> SSI).
# Un mot couvre aussi son pluriel ; « * » en fin de mot couvre toutes les terminaisons (« interphon* »).
FAMILLES_DEFAUT = [
    ('Études, essais et prestations', "études, étude de couverture, plans d'exécution, DOE, dossier des ouvrages, mise à jour, essais, mise en service, "
                                      "recette, consignation, autocontrôle, formation, réception, coordination, synthèse, installation de chantier, "
                                      "nettoyage, dépose, curage, curage des équipements, démolition, repli, protection, paramétrage, licences"),
    ('Sécurité incendie (SSI)', "SSI, CMSI, SDI, ECS, détecteur, détection incendie, détecteurs automatiques, déclencheur manuel, DM, DAS, "
                                "dispositifs actionnés de sécurité, alarme incendie, diffuseur sonore, diffuseur visuel, diffuseurs, flash, "
                                "indicateur d'action, matériel déporté, matériels déportés, tableau de signalisation, évacuation sonore, issue de secours"),
    ('Éclairage de sécurité', "BAES, BAEH, BAPI, B.A.P.I, éclairage de sécurité, bloc autonome, bloc portatif, bloc d'évacuation, balisage, LSC, "
                              "bloc de télécommande, unité de contrôle"),
    ('Éclairage', "luminaire, éclairage, downlight, hublot, réglette, projecteur, spot, LED, ruban led, dalle led, applique, LUM1, LUM2, LUM3, LUM4, LUM5, LUM6, LUM7, LUM8, "
                  "détecteur de présence, commandes automatiques d'éclairage, gradation, DALI"),
    ('Tableaux et distribution', "TGBT, TGO, TGS, TD, TDN*, TDO*, tableau, armoire, coffret, coffret prises de courant, coffret commande, disjoncteur, interrupteur différentiel, jeu de barres, "
                                 "cellule HTA, transformateur, onduleur, batterie, armoires batteries, compteur, comptage, sous comptage, inverseur, "
                                 "groupe électrogène, parafoudre"),
    ('Câbles et cheminements', "câble, câblage, liaison, liaisons puissance, chemin de câble, goulotte, fourreau, conduit, tube, canalisation, "
                               "tranchée, passage de câble, nourrice, plinthe, colonne montante, terre, réseau de terre, liaison équipotentielle, "
                               "tresse, CEM, distribution capillaire"),
    ('Appareillage', "prise, prises de courant, PC, interrupteur, bouton poussoir, va-et-vient, socle, boîte, poste de travail, commande, "
                     "commandes étanches, interrupteur commande laser"),
    ('Courants faibles et VDI', "VDI, RJ45, prise RJ45, fibre, optique, baie, brassage, rocade, répartiteur, wifi, téléphonie, interphon*, "
                                "visiophon*, vidéophon*, sonorisation, courant faible, CFA"),
    ('Sûreté (accès, intrusion, vidéo)', "contrôle d'accès, contrôleur de porte, lecteur de badge, badge, intrusion, alarme intrusion, centrale d'alarme, "
                                         "clavier déporté, volumétrique, bi volumétrique, sirène, vidéosurveillance, vidéo, caméra, ventouse, gâche, "
                                         "contact magnétique, contacts magnétiques d'ouverture, barrière infrarouge"),
    ('GTB et automatismes', "GTB, GTC, automate, BACnet, KNX, Modbus, supervision, multicapteur, multi capteurs, régulation"),
    ('IRVE et énergie', "IRVE, BRVE, borne de recharge, photovoltaïque, panneau solaire"),
]


def _norm(t: str) -> str:
    t = ''.join(c for c in unicodedata.normalize('NFD', str(t or '').lower()) if unicodedata.category(c) != 'Mn')
    return re.sub(r"[’']", "'", t)


def regles_familles(familles=None) -> list:
    """[(nom, [(motif, longueur)])] à partir de listes de mots (texte séparé par des virgules)."""
    sortie = []
    for nom, mots in familles or FAMILLES_DEFAUT:
        motifs = []
        for m in str(mots or '').split(','):
            m = _norm(m).strip()
            if not m:
                continue
            joker = m.endswith('*')
            m = m.rstrip('*').strip()
            corps = r'[\s\-]+'.join(re.escape(x) for x in re.split(r'[\s\-]+', m))
            fin = r'\w*' if joker else r's?\b'
            debut = r'\b' if re.match(r'\w', m) else ''
            motifs.append((re.compile(debut + corps + fin), len(m)))
        sortie.append((nom, motifs))
    return sortie


_REGLES = regles_familles()
NOMS_FAMILLES = [n for n, _ in FAMILLES_DEFAUT] + ['Divers']


def famille(designation: str, section: str = '', regles=None) -> str:
    for texte in (designation, section):
        t = _norm(texte)
        meilleur, lg = None, 0
        for nom, motifs in regles or _REGLES:
            for motif, n in motifs:
                if n > lg and motif.search(t):
                    meilleur, lg = nom, n
        if meilleur:
            return meilleur
    return 'Divers'


def _nombre(v):
    if v is None or v == '':
        return None
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


def est_article(ligne: dict) -> bool:
    """Ligne « poste » de la DPGF qui est un vrai article (et non un titre mal typé ou une ligne vide)."""
    d = str(ligne.get('designation') or '').strip()
    if len(d) < 3:
        return False
    unite = str(ligne.get('unite') or '').strip().lower()
    if unite in ('', '0', '0.0') and not _nombre(ligne.get('qte')):
        # sans unité ni quantité : titre de chapitre (souvent en capitales) ou texte descriptif
        return False
    return True


def articles_depuis_dpgf(structure: dict, lot: str | None, doc_id: str, relpath: str, regles=None) -> list[dict]:
    """Articles d'un lot à partir de la structure lue par dpgf_acheteur.lire()."""
    out, titre = [], ''
    titres = {str(l.get('numero') or '').strip(): str(l.get('designation') or '').strip()
              for l in structure.get('lignes') or [] if l.get('type') == 'titre' and l.get('numero')}
    for i, l in enumerate(structure.get('lignes') or []):
        if l.get('type') == 'titre':
            titre = str(l.get('designation') or '').strip()
            continue
        if l.get('type') != 'poste':
            continue
        if not est_article(l):
            if str(l.get('designation') or '').strip():
                titre = str(l['designation']).strip()
            continue
        q = _nombre(l.get('qte'))
        out.append({
            'lot': lot or '', 'ordre': len(out) + 1,
            'section': ((f"{l['section']} — {titres[l['section']]}" if titres.get(str(l.get('section') or '')) else str(l.get('section') or ''))
                        or titre or '')[:200],
            'numero': str(l.get('numero') or '')[:40], 'designation': re.sub(r'^[\s•·▪■\-–*]+', '', str(l['designation'])).strip()[:600],
            'unite': str(l.get('unite') or '').strip()[:20], 'qte_dce': q,
            'famille': famille(l['designation'], titre, regles), 'origine': 'dpgf', 'source_doc': doc_id, 'source_row': l.get('row'),
            'source_relpath': relpath})
    return out


def parametres_effectifs(globaux: dict, dossier: dict | None) -> dict:
    g = {'coef': COEF_DEFAUT, 'taux_horaire': None, **{k: v for k, v in (globaux or {}).items() if v is not None}}
    d = {k: v for k, v in (dossier or {}).items() if v is not None}
    return {'coef': float(d.get('coef', g['coef'])), 'taux_horaire': d.get('taux_horaire', g.get('taux_horaire')),
            'coef_global': float(g['coef']), 'taux_horaire_global': g.get('taux_horaire')}


def calculer(article: dict, params: dict) -> dict:
    """Prix de vente d'un article. Rien n'est inventé : un élément manquant laisse le prix incomplet et le dit."""
    pf = _nombre(article.get('prix_fournisseur'))
    h = _nombre(article.get('heures'))
    coef = _nombre(article.get('coef'))
    coef = params['coef'] if coef is None else coef
    taux = _nombre(params.get('taux_horaire'))
    qte = _nombre(article.get('qte_sie'))
    qte = _nombre(article.get('qte_dce')) if qte is None else qte
    manque = []
    if pf is None and not h:
        manque.append('prix fournisseur')       # ni matériel ni main-d'œuvre : article non chiffré
    if h and taux is None:
        manque.append('taux horaire')
    materiel = None if pf is None else pf * (1 + coef)
    mo = None if not h else (None if taux is None else h * taux)
    pu = None if ('prix fournisseur' in manque or 'taux horaire' in manque) else round((materiel or 0.0) + (mo or 0.0), 2)
    if qte is None:
        manque.append('quantité')
    total = None if pu is None or qte is None else round(pu * qte, 2)
    ecart = None
    qd, qs = _nombre(article.get('qte_dce')), _nombre(article.get('qte_sie'))
    if qd not in (None, 0) and qs is not None:
        ecart = round((qs - qd) / qd * 100, 1)
    return {'coef_applique': coef, 'coef_force': _nombre(article.get('coef')) is not None, 'quantite': qte,
            'pu_materiel': None if materiel is None else round(materiel, 2), 'main_oeuvre': None if mo is None else round(mo, 2),
            'pu_vente': pu, 'total': total, 'manque': manque, 'ecart_qte_pct': ecart}


def totaux(articles: list[dict]) -> dict:
    par_lot = {}
    for a in articles:
        t = par_lot.setdefault(a.get('lot') or '', {'articles': 0, 'chiffres': 0, 'total': 0.0, 'incomplets': 0})
        t['articles'] += 1
        c = a.get('calcul') or {}
        if c.get('total') is not None:
            t['chiffres'] += 1
            t['total'] = round(t['total'] + c['total'], 2)
        else:
            t['incomplets'] += 1
    return par_lot


def _cle_designation(t: str) -> str:
    t = _norm(t)
    t = re.sub(r'[^a-z0-9]+', ' ', t)
    return ' '.join(m for m in t.split() if m not in ('de', 'du', 'des', 'la', 'le', 'les', 'et', 'en', 'a', 'y', 'compris', 'pour', 'sur', 'avec'))


def rapprocher_metre(articles: list[dict], lignes: list[dict], seuil: float = 0.78) -> list[dict]:
    """Associe chaque ligne d'un métré SIE à un article : même numéro, sinon désignation la plus proche (≥ seuil).
    Un article n'est pris qu'une fois ; une ligne sans correspondance est signalée (et pourra être ajoutée)."""
    from difflib import SequenceMatcher
    libres = {a['id']: a for a in articles}
    cles = {a['id']: _cle_designation(a['designation']) for a in articles}
    sortie = []
    for l in lignes:
        num = str(l.get('reference') or '').strip()
        cle = _cle_designation(l.get('designation') or '')
        choix, score = None, 0.0
        if num:
            choix = next((a for a in libres.values() if a.get('numero') and str(a['numero']).strip() == num), None)
            score = 1.0 if choix else 0.0
        if not choix and cle:
            for a in libres.values():
                s = SequenceMatcher(None, cle, cles[a['id']]).ratio()
                if s > score:
                    choix, score = a, s
            if score < seuil:
                choix = None
        if choix:
            libres.pop(choix['id'], None)
        sortie.append({'ligne': l, 'article_id': choix['id'] if choix else None, 'score': round(score, 2),
                       'designation_article': choix['designation'] if choix else None})
    return sortie
