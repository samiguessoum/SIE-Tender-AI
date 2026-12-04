import io
import os
import sys
import zipfile
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from openpyxl import Workbook,load_workbook

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))


@pytest.fixture(scope='module')
def client(tmp_path_factory):
    os.environ['SIE_DATA_DIR']=str(tmp_path_factory.mktemp('sie-data'))
    import server
    with TestClient(server.app) as test:
        yield test


def test_health_and_state(client):
    assert client.get('/api/health').json()['status']=='ok'
    body={'state':{'lines':[{'id':'L1','name':'Cheminement','qty':5,'unit':'ml','price':24.5}],'docs':[]},
          'sieContexts':{'AO1':{'lines':[{'id':'L1','name':'Cheminement','qty':5,'unit':'ml','price':24.5}]}},
          'fiches':{},'metresStore':{},'sieMemoStore':{}}
    assert client.put('/api/state',json=body).status_code==200
    assert client.get('/api/state').json()['data']==body


def test_files_and_analysis(client):
    data=b'Date limite de remise : 15 novembre 2026\nVisite obligatoire.\nGestion des dechets du chantier.\n'
    response=client.post('/api/files/AO1/upload',files={'file':('RC.txt',data,'text/plain')},data={'category':'dce','relpath':'DCE/RC.txt'})
    assert response.status_code==200,response.text
    doc_id=response.json()['file']['id']
    assert client.get('/api/files/AO1').json()['files'][0]['id']==doc_id
    findings=client.post('/api/analyse/AO1').json()['findings']
    assert len(findings)>=2
    assert any(f['source']=='DCE/RC.txt' for f in findings)
    assert client.get(f'/api/files/AO1/{doc_id}/download').content==data
    assert client.delete(f'/api/files/AO1/{doc_id}').status_code==200


def test_excel_and_export(client):
    wb=Workbook();wb.active.append(['Désignation','Unité','Quantité']);wb.active.append(['Tableau','U',3]);mem=io.BytesIO();wb.save(mem)
    response=client.post('/api/spreadsheet/parse',files={'file':('metres.xlsx',mem.getvalue(),'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet')})
    assert response.status_code==200
    assert response.json()['sheets'][0]['rows'][1][0]=='Tableau'
    excel=client.get('/api/export/AO1/dpgf.xlsx')
    assert excel.status_code==200
    wb=load_workbook(io.BytesIO(excel.content))
    assert wb['DPGF ST']['D27'].value==5
    data=client.get('/api/export/AO1/dossier.zip')
    assert data.status_code==200
    with zipfile.ZipFile(io.BytesIO(data.content)) as z:
        assert '00_A_LIRE_AVANT_DEPOT.txt' in z.namelist()
        assert '2_TRAVAIL_INTERNE/controle_final.json' in z.namelist()
        assert 'action humaine' in z.read('00_A_LIRE_AVANT_DEPOT.txt').decode('utf-8')


def test_archive_search(client):
    data=b'Nous garantissons une bonne gestion des dechets et la limitation des nuisances du chantier.'
    response=client.post('/api/files/AO2/upload',files={'file':('memoire.txt',data,'text/plain')},data={'category':'memoire'})
    assert response.status_code==200
    results=client.get('/api/history/search',params={'q':'dechets'}).json()['results']
    assert len(results)>=1
    assert results[0]['filename']=='memoire.txt'


def test_security_paths(client):
    resp=client.post('/api/files/../upload',files={'file':('x.txt',b'file','text/plain')},data={'category':'dce'})
    assert resp.status_code in (400,404,405)
    resp=client.post('/api/files/AO1/upload',files={'file':('x.txt',b'file','text/plain')},data={'category':'dce','relpath':'../../x.txt'})
    assert resp.status_code==400


def test_analyse_structuree_et_alertes(client):
    rc=('Règlement de la consultation\nConsultation n° TEST-42\n'
        'Date limite de remise des plis 15 / 11 / 2026 à 12 heures\n'
        'Les candidats doivent obligatoirement effectuer une visite du site.\n').encode('utf-8')
    r=client.post('/api/files/AO3/upload',files={'file':('RC.txt',rc,'text/plain')},data={'category':'dce','relpath':'DCE/TEST-42 RC.txt'})
    assert r.status_code==200,r.text
    body=client.post('/api/analyse/AO3').json()
    fiche=body['analyse']['fiche']
    assert fiche['reference']['valeur']=='TEST-42'
    assert fiche['date_limite']['valeur']=='15/11/2026 à 12h00'
    assert fiche['date_limite']['source']=='DCE/TEST-42 RC.txt'
    assert fiche['visite']['valeur']=='oui'
    assert body['fiche_interface']['visiteCondition']=='oui'
    # Les alertes sont persistées et suivies par un humain
    alertes=client.get('/api/alertes/AO3').json()['alertes']
    visite=next(a for a in alertes if a['titre']=='Visite obligatoire')
    assert visite['statut']=='À vérifier'
    assert client.patch(f"/api/alertes/AO3/{visite['id']}",json={'statut':'Traité','responsable':'Chargé d’affaires'}).status_code==200
    assert client.patch(f"/api/alertes/AO3/{visite['id']}",json={'statut':'N’importe quoi'}).status_code==400
    # Relancer l'analyse ne réinitialise pas le suivi humain
    client.post('/api/analyse/AO3')
    visite=next(a for a in client.get('/api/alertes/AO3').json()['alertes'] if a['titre']=='Visite obligatoire')
    assert visite['statut']=='Traité' and visite['responsable']=='Chargé d’affaires'
    # Dernière analyse relisible, journal alimenté
    assert client.get('/api/analyse/AO3').json()['analyse']['fiche']['reference']['valeur']=='TEST-42'
    actions=[j['action'] for j in client.get('/api/journal/AO3').json()['journal']]
    assert 'import_fichier' in actions and 'analyse_dce' in actions and 'alerte_modifiee' in actions


def test_pas_de_melange_entre_consultations_proches(client):
    # AO1 ne doit pas récupérer les pièces d'AO10 (identifiants proches)
    assert client.post('/api/files/AO10/upload',files={'file':('AE AO10.pdf',b'%PDF-1.4 x','application/pdf')},data={'category':'reponse'}).status_code==200
    data=client.get('/api/export/AO1/dossier.zip')
    with zipfile.ZipFile(io.BytesIO(data.content)) as z:
        assert not any('AO10' in n for n in z.namelist())


def test_import_par_blocs_rattache_a_sa_consultation(client):
    uid='a'*32
    r=client.post('/api/files/AO4/chunk',params={'upload_id':uid,'filename':'gros.txt','relpath':'DCE/gros.txt','index':0,'total':2},content=b'debut ')
    assert r.json()=={'complete':False,'next':1}
    # un autre dossier ne peut pas terminer cet import
    r=client.post('/api/files/AO5/chunk',params={'upload_id':uid,'filename':'gros.txt','relpath':'DCE/gros.txt','index':1,'total':2},content=b'fin')
    assert r.status_code==409
    r=client.post('/api/files/AO4/chunk',params={'upload_id':uid,'filename':'gros.txt','relpath':'DCE/gros.txt','index':1,'total':2},content=b'fin')
    assert r.json()['complete'] is True
    doc=r.json()['file']
    assert client.get(f"/api/files/AO4/{doc['id']}/download").content==b'debut fin'


def test_dpgf_acheteur_de_bout_en_bout(client, tmp_path):
    from openpyxl import Workbook
    wb=Workbook(); ws=wb.active; ws.title='Lot 3'
    ws.append(['N°','DESIGNATION','Unité','Qté','PU HT','Prix Total HT'])
    ws.append(['1','COURANT FORT']); ws.append(['1.1','Tableau','U']); ws.append(['1.2','Câbles','ml'])
    ws.append([None,'=CONCATENATE("Sous Total ",A2,".",B2)']); ws.append([None,'TOTAL BASE HT'])
    mem=io.BytesIO(); wb.save(mem)
    r=client.post('/api/files/AO6/upload',files={'file':('DPGF lot 3.xlsx',mem.getvalue(),'application/octet-stream')},data={'category':'dce','relpath':'DCE/DPGF/AO6 DPGF lot 3.xlsx'})
    assert r.status_code==200,r.text
    fichiers=client.get('/api/dpgf/AO6').json()['fichiers']
    assert len(fichiers)==1 and fichiers[0]['lot']=='3'
    doc=fichiers[0]['id']
    vue=client.get(f'/api/dpgf/AO6/{doc}').json()
    assert vue['controles']['postes']==2 and not vue['controles']['pret']
    # une ligne qui n'est pas un poste est refusée
    assert client.put(f'/api/dpgf/AO6/{doc}/saisies',json={'saisies':[{'ligne':2,'qte':1}]}).status_code==400
    assert client.put(f'/api/dpgf/AO6/{doc}/saisies',json={'saisies':[{'ligne':3,'qte':-1}]}).status_code==400
    vue=client.put(f'/api/dpgf/AO6/{doc}/saisies',json={'saisies':[{'ligne':3,'qte':2,'pu':150},{'ligne':4,'qte':12.5,'pu':4}]}).json()
    assert vue['controles']['pret'] and vue['controles']['total_general']==350
    # mise à jour partielle : seul le PU change, la quantité est conservée
    vue=client.put(f'/api/dpgf/AO6/{doc}/saisies',json={'saisies':[{'ligne':4,'pu':5}]}).json()
    assert vue['saisies']['4']['qte']==12.5 and vue['controles']['total_general']==362.5
    props=client.post(f'/api/dpgf/AO6/{doc}/rapprocher',json={'lignes':[{'reference':'1.2','designation':'x','quantite':20}]}).json()['propositions']
    assert props[0]['row']==4
    exp=client.get(f'/api/dpgf/AO6/{doc}/export')
    assert exp.status_code==200 and exp.headers['x-sie-total']=='362.5'
    out=load_workbook(io.BytesIO(exp.content))['Lot 3']
    assert out['D3'].value==2 and out['E3'].value==150 and out['F3'].value=='=D3*E3' and out['F6'].value=='=SUMPRODUCT(D2:D5,E2:E5)'
    assert 'dpgf_export' in [j['action'] for j in client.get('/api/journal/AO6').json()['journal']]


def test_controle_final_et_derogation(client):
    rc=('Règlement de la consultation\nConsultation n° CTL-1\nDate limite de remise des plis 15 / 12 / 2099 à 12 heures\n'
        'Les candidats doivent obligatoirement effectuer une visite du site.\n'
        'Le candidat remet l’attestation de visite signée et le cadre de réponse, sous peine de rejet de l’offre.\n').encode('utf-8')
    assert client.post('/api/files/AO7/upload',files={'file':('RC.txt',rc,'text/plain')},data={'category':'dce','relpath':'DCE/CTL-1 RC.txt'}).status_code==200
    client.post('/api/analyse/AO7')
    r=client.get('/api/controle/AO7').json()
    assert r['verdict']=='vide'
    assert client.post('/api/files/AO7/upload',files={'file':('Cadre de reponse.pdf',b'%PDF-1.4 x','application/pdf')},data={'category':'reponse','relpath':'Offre/Cadre de reponse.pdf'}).status_code==200
    r=client.get('/api/controle/AO7').json()
    visite=next(p for p in r['points'] if p['titre'].startswith('Attestation de visite'))
    assert visite['niveau']=='bloquant' and r['verdict']=='bloque'
    assert client.post('/api/controle/AO7/derogations',json={'code':visite['code'],'justification':'court'}).status_code==400
    r=client.post('/api/controle/AO7/derogations',json={'code':visite['code'],'justification':'Attestation remise en main propre le 12/12','auteur':'Directeur'}).json()
    assert not any(p['niveau']=='bloquant' for p in r['points'] if p['code']==visite['code'])
    data=client.get('/api/export/AO7/dossier.zip')
    with zipfile.ZipFile(io.BytesIO(data.content)) as z:
        assert '2_TRAVAIL_INTERNE/controle_final.json' in z.namelist() and '1_A_DEPOSER/Offre/Cadre de reponse.pdf' in z.namelist()
        assert 'DÉROGATION' in z.read('00_A_LIRE_AVANT_DEPOT.txt').decode('utf-8')
    assert client.delete('/api/controle/AO7/derogations',params={'code':visite['code']}).status_code==200
    assert 'controle_derogation' in [j['action'] for j in client.get('/api/journal/AO7').json()['journal']]


def test_redaction_ia_simulee(client, monkeypatch):
    monkeypatch.delenv('OPENAI_API_KEY', raising=False)
    monkeypatch.delenv('SIE_IA_FOURNISSEUR', raising=False)
    assert client.get('/api/ia/statut').json()['configure'] is False
    assert client.post('/api/ia/AO7/rediger', json={'critere': '1.1', 'libelle': 'x'}).status_code == 503
    monkeypatch.setenv('SIE_IA_FOURNISSEUR', 'simule')
    cctp = 'CCTP Lot 3 Electricite. Gestion des dechets de chantier : tri selectif et bordereaux de suivi. Site occupe.\n'.encode()
    assert client.post('/api/files/AO7/upload', files={'file': ('CCTP_Lot3.txt', cctp, 'text/plain')},
                       data={'category': 'dce', 'relpath': 'DCE/CCTP_Lot3.txt'}).status_code == 200
    memo = 'Memoire technique SIE. Nos equipes trient les dechets dans des bennes dediees et tiennent un registre.\n'.encode()
    assert client.post('/api/files/AO6/upload', files={'file': ('Memoire_2024.txt', memo, 'text/plain')},
                       data={'category': 'memoire', 'relpath': 'Memoire_2024.txt'}).status_code == 200
    st = client.get('/api/ia/statut').json()
    assert st['configure'] and st['fournisseur'] == 'simule' and st['archives_memoire'] >= 1 and 'sk-' not in str(st)
    r = client.post('/api/ia/AO7/rediger', json={'critere': '2.3', 'libelle': 'Gestion des déchets', 'lot': '3'})
    assert r.status_code == 200, r.text
    body = r.json()
    assert {s['origine'] for s in body['sources']} == {'dce', 'archive'}
    assert client.get('/api/ia/AO7/redactions').json()['redactions'][0]['critere']['code'] == '2.3'
    journal = client.get('/api/journal/AO7').json()
    assert 'Gestion des dechets de chantier' not in str(journal)   # le journal ne garde pas le texte


def test_etat_protege_contre_la_perte_d_une_consultation(client):
    etat = {'state': {'newCases': [{'id': 'AO42', 'name': 'x'}]}, 'baseCases': []}
    assert client.put('/api/state', json=etat).status_code == 200
    assert client.post('/api/files/AO42/upload', files={'file': ('RC.txt', b'reglement', 'text/plain')},
                       data={'category': 'dce', 'relpath': 'RC.txt'}).status_code == 200
    vide = {'state': {'newCases': []}, 'baseCases': []}
    r = client.put('/api/state', json=vide)
    assert r.status_code == 409 and 'AO42' in r.json()['detail']
    assert client.get('/api/state').json()['data']['state']['newCases'][0]['id'] == 'AO42'
    assert client.put('/api/state', json=vide, headers={'X-SIE-Suppression': 'confirmee'}).status_code == 200
    versions = client.get('/api/state/historique').json()['versions']
    assert 'AO42' in versions[0]['consultations']
    assert client.post(f"/api/state/historique/{versions[0]['id']}/restaurer").status_code == 200
    assert client.get('/api/state').json()['data']['state']['newCases'][0]['id'] == 'AO42'


class _InfoWindows(zipfile.ZipInfo):
    # Archive sans le drapeau UTF-8 (fréquent avec les outils Windows/macOS) : noms en UTF-8 « bruts ».
    def _encodeFilenameFlags(self):
        return self.filename.encode('utf-8'), self.flag_bits & ~0x800


def _zip(fichiers, utf8=True):
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, 'w') as z:
        for nom, contenu in fichiers.items():
            info = zipfile.ZipInfo(nom) if utf8 else _InfoWindows(nom)
            z.writestr(info, contenu)
    return buf.getvalue()


def test_extraction_zip_imbriquee(client):
    lot = _zip({'CCTP lot 1.txt': 'cctp', 'Thumbs.db': 'x'})
    dce = _zip({'DCE/RC é.txt': 'reglement', 'DCE/LOT-1.zip': lot, '__MACOSX/._RC': 'x'}, utf8=False)
    r = client.post('/api/files/AO77/upload', files={'file': ('2. DCE.zip', dce, 'application/zip')}, data={'category': 'dce', 'relpath': '2. DCE.zip'})
    doc = r.json()['file']['id']
    bilan = client.post(f'/api/files/AO77/{doc}/extraire').json()
    assert bilan['fichiers'] == 2 and not bilan['erreurs']
    chemins = sorted(f['relpath'] for f in client.get('/api/files/AO77').json()['files'])
    assert chemins == ['2. DCE/DCE/LOT-1/CCTP lot 1.txt', '2. DCE/DCE/RC é.txt']   # accents relus, zip parent retiré


def test_import_depuis_le_dossier_serveur(client):
    import server
    dossier = server.IMPORT_SERVEUR / 'PALAIS'
    dossier.mkdir(parents=True, exist_ok=True)
    (dossier / 'RC.txt').write_text('reglement')
    (dossier / 'pieces.zip').write_bytes(_zip({'CCAP.txt': 'ccap'}))
    assert any(e['nom'] == 'PALAIS' for e in client.get('/api/import-serveur').json()['elements'])
    bilan = client.post('/api/files/AO78/import-serveur', json={'chemin': 'PALAIS', 'category': 'dce'}).json()
    assert bilan['fichiers'] == 2
    assert client.post('/api/files/AO78/import-serveur', json={'chemin': '../sie.db'}).status_code == 400


def test_correction_manuelle_d_une_piece(client):
    rc = 'Règlement de la consultation\nN° de procédure : CORR-1\n'.encode('utf-8')
    assert client.post('/api/files/AO9/upload', files={'file': ('doc.txt', rc, 'text/plain')},
                       data={'category': 'dce', 'relpath': 'DCE/Divers/doc.txt'}).status_code == 200
    inv = client.post('/api/analyse/AO9').json()['analyse']['inventaire']
    assert inv[0]['type'] == 'AUTRE'
    assert client.post('/api/pieces/AO9/corrections', json={'relpath': 'DCE/Divers/doc.txt', 'type': 'INCONNU'}).status_code == 400
    assert client.post('/api/pieces/AO9/corrections', json={'relpath': 'DCE/Absent.pdf', 'type': 'RC'}).status_code == 404
    assert client.post('/api/pieces/AO9/corrections', json={'relpath': 'DCE/Divers/doc.txt', 'type': 'RC', 'lot': '6'}).status_code == 200
    a = client.post('/api/analyse/AO9').json()['analyse']
    assert a['inventaire'][0]['type'] == 'RC' and a['inventaire'][0]['lot'] == '6' and a['fiche']['reference']['valeur'] == 'CORR-1'
    client.post('/api/pieces/AO9/corrections', json={'relpath': 'DCE/Divers/doc.txt', 'type': None, 'lot': None})
    assert client.post('/api/analyse/AO9').json()['analyse']['inventaire'][0]['type'] == 'AUTRE'


def test_correction_et_validation_d_une_information(client):
    rc = 'Règlement de la consultation\nN° de procédure : CHAMP-1\nDate limite de remise des plis 15 / 12 / 2099 à 12 heures\n'.encode('utf-8')
    client.post('/api/files/AO10/upload', files={'file': ('RC.txt', rc, 'text/plain')}, data={'category': 'dce', 'relpath': 'DCE/RC.txt'})
    client.post('/api/analyse/AO10')
    assert client.post('/api/analyse/AO10/champs', json={'champ': 'inconnu', 'valeur': 'x'}).status_code == 400
    assert client.post('/api/analyse/AO10/champs', json={'champ': 'date_limite', 'valeur': 'demain'}).status_code == 400
    r = client.post('/api/analyse/AO10/champs', json={'champ': 'date_limite', 'valeur': '16/12/2099 à 10h00', 'verifie': True}).json()
    f = r['analyse']['fiche']['date_limite']
    assert f['valeur'] == '16/12/2099 à 10h00' and f['iso'] == '2099-12-16T10:00' and f['verifie']
    assert client.get('/api/analyse/AO10').json()['analyse']['fiche']['date_limite']['verifie']
    assert 'Date limite : 16/12/2099' in ' '.join(p['titre'] for p in client.get('/api/controle/AO10').json()['points'])
    client.post('/api/analyse/AO10/champs', json={'champ': 'date_limite', 'valeur': None, 'verifie': False})
    assert client.get('/api/analyse/AO10').json()['analyse']['fiche']['date_limite']['valeur'].startswith('15/12/2099')


def test_chiffrage_depuis_la_dpgf_et_calcul(client):
    from openpyxl import Workbook
    wb=Workbook(); ws=wb.active; ws.title='Lot 6'
    ws.append(['N°','DESIGNATION','Unité','Qté','PU HT','Prix Total HT'])
    ws.append(['1','ECLAIRAGE']); ws.append(['1.1','Downlight LED 10 W','U',24]); ws.append(['1.2','Câble U1000R2V 3G2,5','ml'])
    ws.append([None,'TOTAL BASE HT'])
    mem=io.BytesIO(); wb.save(mem)
    client.post('/api/files/AO11/upload',files={'file':('DPGF lot 6.xlsx',mem.getvalue(),'application/octet-stream')},data={'category':'dce','relpath':'DCE/DPGF lot 6.xlsx'})
    assert client.post('/api/chiffrage/AO11/depuis-dpgf',json={'lot':'6'}).status_code==409          # analyse d'abord
    client.post('/api/analyse/AO11')
    r=client.post('/api/chiffrage/AO11/depuis-dpgf',json={'lot':'6'}).json()
    arts=r['articles']
    assert [a['designation'] for a in arts]==['Downlight LED 10 W','Câble U1000R2V 3G2,5'] and arts[0]['qte_dce']==24
    assert arts[0]['famille']=='Éclairage' and r['parametres']['coef']==0.3 and r['parametres']['taux_horaire'] is None
    # paramètres SIE puis saisies : PU = 10 × 1,3 + 0,5 h × 60 € = 43 ; total = 43 × 20 (métré SIE prioritaire)
    client.put('/api/parametres/chiffrage',json={'taux_horaire':60})
    a=client.patch(f"/api/chiffrage/AO11/articles/{arts[0]['id']}",json={'prix_fournisseur':10,'heures':0.5,'qte_sie':20}).json()['article']
    assert a['calcul']['pu_vente']==43 and a['calcul']['total']==860 and a['calcul']['ecart_qte_pct']==-16.7
    assert client.patch(f"/api/chiffrage/AO11/articles/{arts[0]['id']}",json={'prix_fournisseur':-1}).status_code==400
    # réglage du dossier, puis réimport de la DPGF : les saisies SIE sont conservées
    r=client.put('/api/chiffrage/AO11/parametres',json={'coef':0.2}).json()
    assert r['parametres']['coef']==0.2 and r['articles'][0]['calcul']['pu_vente']==42
    r=client.post('/api/chiffrage/AO11/depuis-dpgf',json={'lot':'6'}).json()
    assert r['articles'][0]['prix_fournisseur']==10 and r['articles'][0]['qte_sie']==20 and r['import']['retires']==0
    r=client.post('/api/chiffrage/AO11/articles',json={'lot':'6','designation':'Bloc autonome BAES','unite':'U','qte_sie':8}).json()
    assert r['articles'][-1]['famille']=='Éclairage de sécurité' and r['totaux']['6']['articles']==3
    client.put('/api/parametres/chiffrage',json={'taux_horaire':None})


def test_chiffrage_metre_et_export(client):
    from openpyxl import Workbook, load_workbook
    wb=Workbook(); ws=wb.active
    ws.append(['N°','DESIGNATION','Unité','Qté','PU HT','Prix Total HT'])
    ws.append(['1.1','Downlight LED 10 W','U']); ws.append(['1.2','Câble U1000R2V 3G2,5','ml'])
    mem=io.BytesIO(); wb.save(mem)
    client.post('/api/files/AO12/upload',files={'file':('DPGF lot 3.xlsx',mem.getvalue(),'application/octet-stream')},data={'category':'dce','relpath':'DCE/DPGF lot 3.xlsx'})
    client.post('/api/analyse/AO12'); client.post('/api/chiffrage/AO12/depuis-dpgf',json={'lot':'3'})
    lignes=[{'reference':'1.1','designation':'Spot','quantite':'24'},{'designation':'cable U1000 R2V 3G2.5','quantite':'120,5'},
            {'designation':'Chemin de câbles 200 mm','quantite':40}]
    r=client.post('/api/chiffrage/AO12/metre',json={'lot':'3','lignes':lignes}).json()           # aperçu : rien n'est écrit
    assert r['rapprochees']==2 and 'articles' not in r
    r=client.post('/api/chiffrage/AO12/metre',json={'lot':'3','lignes':lignes,'appliquer':True,'ajouter_manquants':True}).json()
    q={a['designation']:a['qte_sie'] for a in r['articles']}
    assert q['Downlight LED 10 W']==24 and q['Câble U1000R2V 3G2,5']==120.5 and q['Chemin de câbles 200 mm']==40
    x=client.get('/api/chiffrage/AO12/export.xlsx?lot=3')
    assert x.status_code==200 and 'Chiffrage_SIE_AO12_lot3.xlsx' in x.headers['content-disposition']
    ws=load_workbook(io.BytesIO(x.content)).active
    rows=[r for r in ws.iter_rows(values_only=True)]
    h=next(i for i,r in enumerate(rows) if r and r[0]=='ID')
    assert rows[h+1][4]=='Downlight LED 10 W' and str(rows[h+1][12]).startswith('=IF(')
    # réimport du classeur : l'ID retrouve l'article, prix et heures repris
    ident=rows[h+1][0]
    r=client.post('/api/chiffrage/AO12/metre',json={'lot':'3','appliquer':True,'lignes':[{'id':ident,'designation':'Downlight LED 10 W','quantite':30,'prix_fournisseur':'12,5','heures':'0,25'}]}).json()
    a=next(a for a in r['articles'] if a['id']==ident)
    assert a['qte_sie']==30 and a['prix_fournisseur']==12.5 and a['heures']==0.25


def test_demande_de_prix_fournisseur(client, monkeypatch):
    import email, email.policy
    import server
    arts=client.get('/api/chiffrage/AO12').json()['articles']
    ids=[a['id'] for a in arts if a['lot']=='3'][:2]
    assert client.post('/api/demandes/AO12',json={'fournisseur':'Rexel','articles':[]}).status_code==400
    assert client.post('/api/demandes/AO12',json={'fournisseur':'Rexel','articles':ids,'email':'pas-une-adresse'}).status_code==400
    r=client.post('/api/demandes/AO12',json={'fournisseur':'Rexel','fournisseur_id':'S1','email':'devis@rexel.test','contact':'M. Martin','lot':'3',
        'articles':ids,'echeance':'2027-01-15','objet_marche':'Réhabilitation du gymnase','intitule_lot':'Électricité','signature':'SIE'}).json()
    d=r['demandes'][0]
    assert d['statut']=='brouillon' and sorted(d['articles'])==sorted(ids) and r['smtp']['configure'] is False
    assert d['objet']=='Demande de prix — Réhabilitation du gymnase — Lot 3' and 'avant le 15/01/2027' in d['message'] and 'Bonjour M. Martin,' in d['message']
    # tableau à compléter : désignations et quantités, ID masqué, aucun prix SIE
    x=client.get(f"/api/demandes/AO12/{d['id']}/tableau.xlsx")
    ws=load_workbook(io.BytesIO(x.content)).active
    rows=[r for r in ws.iter_rows(values_only=True)]
    h=next(i for i,r in enumerate(rows) if r and r[0]=='ID')
    corps=[r for r in rows[h+1:] if r[0]]
    assert {r[0] for r in corps}==set(ids) and ws.column_dimensions['A'].hidden and all(r[5] is None for r in corps)
    assert 30 in [r[4] for r in corps]                                                    # Qté SIE prioritaire sur la Qté DCE
    # brouillon .eml : destinataire, objet et tableau joint
    m=email.message_from_bytes(client.get(f"/api/demandes/AO12/{d['id']}/brouillon.eml").content,policy=email.policy.default)
    assert m['To']=='devis@rexel.test' and m['X-Unsent']=='1' and [p.get_filename() for p in m.iter_attachments()]==['Demande_prix_AO12_lot3_Rexel.xlsx']
    # modification, envoi direct impossible sans configuration, puis envoi simulé
    r=client.patch(f"/api/demandes/AO12/{d['id']}",json={'objet':'DP gymnase','articles':ids[:1]}).json()
    assert r['demandes'][0]['objet']=='DP gymnase' and r['demandes'][0]['articles']==ids[:1]
    assert client.post(f"/api/demandes/AO12/{d['id']}/envoyer").status_code==503
    (server.DATA/'mail.env').write_text('SMTP_HOST=smtp.sie.test\nSMTP_FROM=etudes@sie.test\nSMTP_PASSWORD=secret\n')
    envoyes=[]
    monkeypatch.setattr(server.demandes_prix,'envoyer',lambda cfg,msg:envoyes.append(msg))
    r=client.get('/api/demandes/AO12').json()
    assert r['smtp']=={'configure':True,'serveur':'smtp.sie.test','expediteur':'etudes@sie.test','copie':''} and 'secret' not in str(r)
    r=client.post(f"/api/demandes/AO12/{d['id']}/envoyer").json()
    assert envoyes and envoyes[0]['From']=='etudes@sie.test' and 'X-Unsent' not in envoyes[0]
    assert r['demandes'][0]['statut']=='envoyee' and r['demandes'][0]['mode_envoi']=='smtp' and r['demandes'][0]['envoyee']
    (server.DATA/'mail.env').unlink()
    # l'article supprimé du chiffrage disparaît de la demande ; la demande se supprime
    client.delete(f'/api/chiffrage/AO12/articles/{ids[0]}')
    assert client.get('/api/demandes/AO12').json()['demandes'][0]['articles']==[]
    assert client.delete(f"/api/demandes/AO12/{d['id']}").json()['demandes']==[]


def test_devis_fournisseurs_import_comparatif_et_prix_retenu(client):
    arts=[a for a in client.get('/api/chiffrage/AO11').json()['articles'] if a['lot']=='6']
    ids=[a['id'] for a in arts]
    dem=lambda nom:client.post('/api/demandes/AO11',json={'fournisseur':nom,'lot':'6','articles':ids}).json()['demande']
    d1,d2=dem('Rexel'),dem('Sonepar')
    def rempli(did,prix):
        wb=load_workbook(io.BytesIO(client.get(f'/api/demandes/AO11/{did}/tableau.xlsx').content));ws=wb.active
        for r in ws.iter_rows():
            if isinstance(r[0].value,int) and r[0].value in prix: r[5].value=prix[r[0].value]
        mem=io.BytesIO();wb.save(mem);return mem.getvalue()
    r=client.post('/api/devis/AO11',files={'file':('Rexel.xlsx',rempli(d1,{ids[0]:12.5,ids[1]:'3,20'}),'application/octet-stream')},data={'demande_id':str(d1)}).json()
    dv=r['devis'][0]
    assert dv['fournisseur']=='Rexel' and dv['rattachees']==3 and dv['avec_prix']==2
    assert client.get('/api/demandes/AO11').json()['demandes'][1]['statut']=='repondue'
    client.post('/api/devis/AO11',files={'file':('Sonepar.xlsx',rempli(d2,{ids[0]:11,ids[1]:4}),'application/octet-stream')},data={'demande_id':str(d2)})
    # sans tableau de prix : refus explicite
    assert client.post('/api/devis/AO11',files={'file':('note.txt',b'texte','text/plain')},data={'fournisseur':'X','lot':'6'}).status_code==415
    assert client.post('/api/devis/AO11',files={'file':('casse.docx',b'pas un docx','application/octet-stream')},data={'fournisseur':'X','lot':'6'}).status_code==422
    # moins cher : Sonepar pour l'article 0, Rexel pour l'article 1 ; prix saisi à la main conservé
    client.patch(f'/api/chiffrage/AO11/articles/{ids[0]}',json={'prix_fournisseur':None})                # prix saisi par un test précédent
    client.patch(f'/api/chiffrage/AO11/articles/{ids[2]}',json={'prix_fournisseur':99})
    r=client.post('/api/devis/AO11/retenir',json={'moins_cher':True,'lot':'6'}).json()
    p={a['id']:(a['prix_fournisseur'],a['fournisseur']) for a in r['articles']}
    assert p[ids[0]]==(11,'Sonepar') and p[ids[1]]==(3.2,'Rexel') and p[ids[2]][0]==99
    # choix manuel, correction du prix lu, suppression d'un devis
    dvs=client.get('/api/devis/AO11').json()['devis']
    lr=next(l for l in dvs[0]['lignes'] if l['article_id']==ids[0])
    r=client.post('/api/devis/AO11/retenir',json={'choix':[{'article_id':ids[0],'ligne_id':lr['id']}]}).json()
    assert next(a for a in r['articles'] if a['id']==ids[0])['prix_fournisseur']==12.5
    client.patch(f"/api/devis/AO11/lignes/{lr['id']}",json={'pu':'12'})
    assert next(a for a in client.get('/api/chiffrage/AO11').json()['articles'] if a['id']==ids[0])['prix_fournisseur']==12
    client.delete(f"/api/devis/AO11/{dvs[0]['id']}")
    a=next(a for a in client.get('/api/chiffrage/AO11').json()['articles'] if a['id']==ids[0])
    assert a['prix_fournisseur'] is None and a['prix_ligne'] is None


def test_dpgf_reprend_le_chiffrage_et_garde_les_saisies_manuelles(client):
    doc=client.get('/api/dpgf/AO11').json()['fichiers'][0]['id']
    a=next(a for a in client.get('/api/chiffrage/AO11').json()['articles'] if a['designation']=='Downlight LED 10 W')
    client.patch(f"/api/chiffrage/AO11/articles/{a['id']}",json={'prix_fournisseur':10,'heures':None,'qte_sie':20})
    v=client.get(f'/api/dpgf/AO11/{doc}').json()
    row=str(a['source_row'])
    assert v['saisies'][row]['pu']==12 and v['saisies'][row]['qte']==20 and v['saisies'][row]['origine_pu']=='chiffrage'   # 10 × (1 + 20 %)
    assert v['chiffrage'][row]['article_id']==a['id']
    # négociation : PU forcé à la main, la quantité reste celle du chiffrage
    v=client.put(f'/api/dpgf/AO11/{doc}/saisies',json={'saisies':[{'ligne':int(row),'pu':11.5,'origine_pu':'Saisie manuelle'}]}).json()
    assert v['saisies'][row]['pu']==11.5 and v['saisies'][row]['origine_pu']=='Saisie manuelle' and v['saisies'][row]['qte']==20
    client.patch(f"/api/chiffrage/AO11/articles/{a['id']}",json={'prix_fournisseur':20})
    assert client.get(f'/api/dpgf/AO11/{doc}').json()['saisies'][row]['pu']==11.5                     # la saisie manuelle prime
    v=client.put(f'/api/dpgf/AO11/{doc}/saisies',json={'saisies':[{'ligne':int(row),'pu':None}]}).json()
    assert v['saisies'][row]['pu']==24 and v['controles']['montants'][row]==480                       # retour au chiffrage


def test_planning_propose_modifie_exporte(client):
    r=client.post('/api/planning/AO11/proposer',json={'lot':'6','duree':20,'date_debut':'2027-03-01'}).json()
    assert r['planning']['duree']==20 and r['taches'][0]['nom']=='Relevés sur site' and r['taches'][-1]['jalon'] is True
    t=r['taches'];t[0]['duree']=3;t.append({'bloc':'travaux','nom':'Travaux de nuit zone B','debut':10,'duree':2})
    r=client.put('/api/planning/AO11',json={'lot':'6','date_debut':'2027-03-01','duree':20,'taches':t,'valide':True}).json()
    assert r['planning']['valide']==1 and r['taches'][0]['duree']==3 and r['taches'][-1]['nom']=='Travaux de nuit zone B'
    assert client.put('/api/planning/AO11',json={'lot':'6','taches':[{'nom':'x','debut':-1,'duree':1}]}).status_code==400
    x=client.get('/api/planning/AO11/export.xlsx?lot=6')
    assert x.status_code==200 and 'Planning_SIE_AO11_lot6.xlsx' in x.headers['content-disposition']


def test_memoire_plan_sections_blocs_export(client):
    r=client.post('/api/memoire/AO11/plan',json={'lot':'6','source':'trame'}).json()
    sec=r['sections'];assert sec[0]['titre']=="Présentation de l'entreprise" and len(sec)==11 and r['memoire']['source_plan']=='trame'
    r=client.patch(f"/api/memoire/AO11/sections/{sec[0]['id']}",json={'contenu':'SIE est une entreprise d’électricité.'}).json()
    assert r['sections'][0]['statut']=='redige' and r['sections'][0]['mots']==6
    r=client.patch(f"/api/memoire/AO11/sections/{sec[1]['id']}",json={'sens':-1}).json()
    assert r['sections'][0]['id']==sec[1]['id']
    # reconstruire le plan ne perd pas le texte rédigé
    r=client.post('/api/memoire/AO11/plan',json={'lot':'6','source':'trame'}).json()
    assert r['sections'][0]['contenu'].startswith('SIE est')
    b=client.post('/api/memoire-blocs',json={'cle':'qhse','titre':'Gestion des déchets SIE','contenu':'Tri sélectif.'}).json()
    assert b['blocs'][0]['titre']=='Gestion des déchets SIE'
    client.post('/api/memoire-blocs',json={'pied':'SIE — 93130 Noisy-le-Sec'})
    assert client.put('/api/memoire/AO11',json={'lot':'6','statut':'Validé par SIE','pages_max':'20'}).json()['pages_max']==20
    x=client.get('/api/memoire/AO11/export.docx?lot=6')
    assert x.status_code==200 and 'Memoire_technique_SIE_AO11_lot6.docx' in x.headers['content-disposition']


def test_dossier_a_deposer_reunit_les_pieces_produites(client):
    pieces=client.get('/api/dossier/AO11/pieces').json()['pieces']
    types={(p['type'],p['lot']) for p in pieces}
    assert ('dpgf','6') in types and ('memoire','6') in types and ('planning','6') in types
    data=client.get('/api/export/AO11/dossier.zip')
    with zipfile.ZipFile(io.BytesIO(data.content)) as z:
        noms=z.namelist()
        assert any(n.startswith('1_A_DEPOSER/') and n.endswith('_SIE.xlsx') for n in noms)
        assert '1_A_DEPOSER/Memoire_technique_SIE_AO11_lot6.docx' in noms and '1_A_DEPOSER/Planning_SIE_AO11_lot6.xlsx' in noms
        assert 'PIÈCES PRODUITES' in z.read('00_A_LIRE_AVANT_DEPOT.txt').decode('utf-8')
    assert not any('Devis' in n for n in noms)


def test_parametres_regles_import_export(client):
    r=client.get('/api/parametres/regles').json()
    assert r['planning_preparation']==18 and r['familles'][0]['nom']=='Études, essais et prestations'
    fam=r['familles']+[{'nom':'Signalétique','mots':'verrine, signalisation lumineuse'}]
    r=client.put('/api/parametres/regles',json={'planning_preparation':25,'demandes_objet':'DP {affaire_courte} lot {lot}','familles':fam}).json()
    assert r['planning_preparation']==25 and r['familles'][-1]['nom']=='Signalétique'
    assert client.put('/api/parametres/regles',json={'planning_reception':80}).status_code==400
    assert client.post('/api/chiffrage/AO12/articles',json={'lot':'3','designation':'Verrine rouge'}).json()['articles'][-1]['famille']=='Signalétique'
    assert client.post('/api/parametres/familles/reclasser').json()['articles']>0
    d=client.post('/api/demandes/AO12',json={'fournisseur':'X','lot':'3','articles':[a['id'] for a in client.get('/api/chiffrage/AO12').json()['articles']][:1],'objet_marche':'Gymnase'}).json()
    assert d['demandes'][0]['objet']=='DP Gymnase lot 3'
    exp=client.get('/api/parametres/export.json')
    assert exp.status_code==200 and exp.json()['parametres']['regles.planning_preparation']=='25.0'
    client.put('/api/parametres/regles',json={'planning_preparation':18,'demandes_objet':'','familles':None})
    r=client.post('/api/parametres/import.json',files={'file':('p.json',exp.content,'application/json')}).json()
    assert r['parametres']>=3 and client.get('/api/parametres/regles').json()['planning_preparation']==25
    client.put('/api/parametres/regles',json={'planning_preparation':18,'demandes_objet':'','familles':None})
    from openpyxl import Workbook
    wb=Workbook();ws=wb.active;ws.append(['Raison sociale','Spécialités','Contact','E-mail']);ws.append(['Rexel','CFO','Jean','j@rexel.test']);ws.append(['Rexel','CFO','Paul','p@rexel.test'])
    mem=io.BytesIO();wb.save(mem)
    f=client.post('/api/fournisseurs/lire',files={'file':('f.xlsx',mem.getvalue(),'application/octet-stream')}).json()['fournisseurs']
    assert f==[{'name':'Rexel','specialties':'CFO','contacts':[{'name':'Jean','role':'','email':'j@rexel.test','phone':''},{'name':'Paul','role':'','email':'p@rexel.test','phone':''}]}]
    z=client.get('/api/sauvegarde.zip')
    with zipfile.ZipFile(io.BytesIO(z.content)) as a:
        assert 'sie.db' in a.namelist() or 'sie.dump' in a.namelist()
