"""Demandes de prix aux fournisseurs : message, tableau Excel à compléter, brouillon .eml et envoi SMTP.

Le tableau joint ne contient que des désignations, unités et quantités : jamais de prix SIE, de coefficient ni d'heures.
Une colonne ID masquée permet de réimporter le tableau rempli par le fournisseur (étape Prix fournisseurs).
La configuration SMTP est lue dans le fichier mail.env du dossier de données ; le mot de passe n'est jamais renvoyé.
"""
from __future__ import annotations

import io
import re
import smtplib
import ssl
from datetime import date
from email.message import EmailMessage
from email.utils import formataddr, formatdate, make_msgid
from pathlib import Path

STATUTS = ('brouillon', 'envoyee', 'repondue', 'sans_reponse')
LIBELLES_STATUT = {'brouillon': 'Brouillon', 'envoyee': 'Envoyée', 'repondue': 'Devis reçu', 'sans_reponse': 'Sans réponse'}
MAIL_RE = re.compile(r'^[^\s@,;<>]+@[^\s@,;<>]+\.[^\s@,;<>]+$')


def date_fr(iso: str) -> str:
    try:
        return date.fromisoformat(str(iso)[:10]).strftime('%d/%m/%Y')
    except ValueError:
        return ''


def quantite(article: dict):
    return article.get('qte_sie') if article.get('qte_sie') is not None else article.get('qte_dce')


def message_defaut(consultation: str, objet_marche: str, lot: str, intitule_lot: str, n_articles: int, echeance: str,
                   consignes: str, contact: str, signature: str) -> tuple[str, str]:
    """Objet et corps du message proposés ; SIE les relit et les modifie avant l'envoi."""
    lot_txt = f'lot {lot}' + (f' — {intitule_lot}' if intitule_lot else '') if lot else ''
    objet = f'Demande de prix — {objet_marche or consultation}' + (f' — {lot_txt}' if lot_txt else '')
    lignes = [f'Bonjour{" " + contact if contact else ""},', '',
              f'Dans le cadre de notre réponse à l’appel d’offres « {objet_marche or consultation} »' + (f' ({lot_txt})' if lot_txt else '')
              + f', nous vous remercions de nous transmettre votre meilleure offre de prix pour les {n_articles} article(s) du tableau joint.', '',
              'Merci de compléter dans le tableau le prix unitaire HT, la marque et la référence proposées ainsi que le délai, '
              'en indiquant toute variante ou équivalence technique.']
    if echeance and date_fr(echeance):
        lignes += ['', f'Nous souhaitons recevoir votre offre avant le {date_fr(echeance)}.']
    if consignes.strip():
        lignes += ['', consignes.strip()]
    lignes += ['', 'Nous restons à votre disposition pour toute précision.', '', 'Cordialement,', signature or 'SIE']
    return objet, '\n'.join(lignes)


def tableau_xlsx(consultation: str, objet_marche: str, lot: str, fournisseur: str, echeance: str, articles: list[dict]) -> bytes:
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
    from openpyxl.utils import get_column_letter
    wb = Workbook()
    ws = wb.active
    ws.title = 'Demande de prix'
    ws['B1'] = 'Demande de prix'
    ws['B1'].font = Font(bold=True, size=14)
    infos = [('Affaire', objet_marche or consultation), ('Lot', lot or '—'), ('Fournisseur', fournisseur),
             ('Réponse souhaitée avant le', date_fr(echeance) or '—')]
    for i, (k, v) in enumerate(infos, 2):
        ws.cell(i, 2, k).font = Font(bold=True)
        ws.cell(i, 3, v)
    entetes = ['ID', 'N°', 'Désignation', 'Unité', 'Quantité', 'Prix unitaire HT', 'Total HT', 'Marque / référence proposée', 'Délai', 'Remarques']
    h = len(infos) + 3
    for j, t in enumerate(entetes, 1):
        c = ws.cell(h, j, t)
        c.font = Font(bold=True, color='FFFFFF')
        c.fill = PatternFill('solid', fgColor='1F4E8C')
        c.alignment = Alignment(wrap_text=True, vertical='center')
    saisie = PatternFill('solid', fgColor='FFF7D6')
    fin = Side(style='thin', color='C9D3E0')
    section = None
    r = h
    for a in articles:
        if a.get('section') and a['section'] != section:
            section = a['section']
            r += 1
            ws.cell(r, 3, section).font = Font(bold=True, color='1F4E8C')
        r += 1
        ws.cell(r, 1, a['id'])
        ws.cell(r, 2, a.get('numero') or '')
        ws.cell(r, 3, a['designation']).alignment = Alignment(wrap_text=True, vertical='top')
        ws.cell(r, 4, a.get('unite') or '')
        ws.cell(r, 5, quantite(a))
        ws.cell(r, 7, f'=IF(OR(E{r}="",F{r}=""),"",E{r}*F{r})')
        for j in (6, 8, 9, 10):
            ws.cell(r, j).fill = saisie
        for j in range(1, 11):
            ws.cell(r, j).border = Border(bottom=fin)
        ws.cell(r, 6).number_format = ws.cell(r, 7).number_format = '#,##0.00 €'
    r += 1
    ws.cell(r, 6, 'Total HT').font = Font(bold=True)
    ws.cell(r, 7, f'=SUM(G{h + 1}:G{r - 1})').font = Font(bold=True)
    ws.cell(r, 7).number_format = '#,##0.00 €'
    for i, w in enumerate([6, 9, 62, 8, 10, 15, 15, 30, 12, 30], 1):
        ws.column_dimensions[get_column_letter(i)].width = w
    ws.column_dimensions['A'].hidden = True
    ws.freeze_panes = ws.cell(h + 1, 4)
    mem = io.BytesIO()
    wb.save(mem)
    return mem.getvalue()


def nom_tableau(consultation: str, lot: str, fournisseur: str) -> str:
    base = f'Demande_prix_{consultation}' + (f'_lot{lot}' if lot else '') + f'_{fournisseur}'
    return re.sub(r'[^\w.-]+', '_', base, flags=re.UNICODE).strip('_')[:120] + '.xlsx'


def construire_mail(expediteur: str, destinataire: str, copie: str, objet: str, corps: str, piece: bytes, nom_piece: str,
                    brouillon: bool) -> EmailMessage:
    m = EmailMessage()
    if expediteur:
        m['From'] = expediteur
    m['To'] = destinataire
    if copie:
        m['Cc'] = copie
    m['Subject'] = objet
    m['Date'] = formatdate(localtime=True)
    m['Message-ID'] = make_msgid(domain='sie-tender.local')
    if brouillon:
        m['X-Unsent'] = '1'          # Outlook et Apple Mail ouvrent le fichier comme un brouillon prêt à envoyer
    m.set_content(corps)
    m.add_attachment(piece, maintype='application', subtype='vnd.openxmlformats-officedocument.spreadsheetml.sheet', filename=nom_piece)
    return m


# ---------------------------------------------------------------------------- envoi SMTP (facultatif)

def config_smtp(dossier: Path) -> dict | None:
    """Lit mail.env (SMTP_HOST, SMTP_PORT, SMTP_USER, SMTP_PASSWORD, SMTP_FROM, SMTP_FROM_NAME, SMTP_SECURITE=starttls|ssl|aucune, SMTP_COPIE)."""
    f = Path(dossier) / 'mail.env'
    if not f.is_file():
        return None
    cfg = {}
    for ligne in f.read_text(encoding='utf-8', errors='replace').splitlines():
        ligne = ligne.strip()
        if not ligne or ligne.startswith('#') or '=' not in ligne:
            continue
        k, v = ligne.split('=', 1)
        cfg[k.strip().upper()] = v.strip().strip('"').strip("'")
    if not cfg.get('SMTP_HOST') or not (cfg.get('SMTP_FROM') or cfg.get('SMTP_USER')):
        return None
    cfg.setdefault('SMTP_SECURITE', 'starttls')
    cfg['SMTP_PORT'] = int(cfg.get('SMTP_PORT') or (465 if cfg['SMTP_SECURITE'] == 'ssl' else 587))
    return cfg


def statut_smtp(dossier: Path) -> dict:
    cfg = config_smtp(dossier)
    if not cfg:
        return {'configure': False}
    return {'configure': True, 'serveur': cfg['SMTP_HOST'], 'expediteur': cfg.get('SMTP_FROM') or cfg.get('SMTP_USER'),
            'copie': cfg.get('SMTP_COPIE', '')}


def expediteur(cfg: dict) -> str:
    adr = cfg.get('SMTP_FROM') or cfg.get('SMTP_USER')
    return formataddr((cfg['SMTP_FROM_NAME'], adr)) if cfg.get('SMTP_FROM_NAME') else adr


def envoyer(cfg: dict, message: EmailMessage, timeout: int = 30):
    sec = cfg.get('SMTP_SECURITE', 'starttls').lower()
    if sec == 'ssl':
        serveur = smtplib.SMTP_SSL(cfg['SMTP_HOST'], cfg['SMTP_PORT'], timeout=timeout, context=ssl.create_default_context())
    else:
        serveur = smtplib.SMTP(cfg['SMTP_HOST'], cfg['SMTP_PORT'], timeout=timeout)
    with serveur:
        if sec == 'starttls':
            serveur.starttls(context=ssl.create_default_context())
        if cfg.get('SMTP_USER') and cfg.get('SMTP_PASSWORD'):
            serveur.login(cfg['SMTP_USER'], cfg['SMTP_PASSWORD'])
        destinataires = [a for h in ('To', 'Cc', 'Bcc') for a in re.split(r'[,;]\s*', message.get(h, '') or '') if a]
        if cfg.get('SMTP_COPIE'):
            destinataires.append(cfg['SMTP_COPIE'])   # copie cachée à SIE pour garder une trace
        serveur.send_message(message, to_addrs=destinataires)
