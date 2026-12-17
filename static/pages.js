/* SIE-Tender-AI — pages de la plateforme (réécriture des écrans hérités de la maquette).
   Chargé après plateforme.js : remplace les vues de PF_VUES. Aucun contenu fictif. */
'use strict';

// ---------------------------------------------------------------------------------------------- outils d'affichage
const pfCarte=(titre,sous,actions,corps,cls='')=>`<section class="card pf-card ${cls}"><div class="card-head"><div><h3>${titre}</h3>${sous?`<small>${sous}</small>`:''}</div>${actions?`<div class="pf-actions">${actions}</div>`:''}</div>${corps}</section>`;
const pfVide=(texte,action='')=>`<div class="pf-vide"><p>${texte}</p>${action}</div>`;
const pfNum=v=>{const n=Number(String(v??'').replace(/\s/g,'').replace(',','.'));return Number.isFinite(n)?n:null};
const pfAttr=v=>esc(String(v??'')).replace(/'/g,'&#39;');
function pfJs(v){return esc(JSON.stringify(String(v??''))).replace(/'/g,'&#39;')}
let pfOccupe={};   // actions longues en cours (analyse, suppression…)

// ---------------------------------------------------------------------------------------------- statut des consultations
const PF_STATUTS=['En préparation','Déposée','Gagnée','Perdue','Abandonnée'];
const pfStatutCas=c=>PF_STATUTS.includes(c.status)?c.status:'En préparation';
const PF_STATUT_COULEUR={'En préparation':'blue','Déposée':'amber','Gagnée':'green','Perdue':'red','Abandonnée':'gray'};
const pfBadgeStatut=c=>`<span class="badge ${PF_STATUT_COULEUR[pfStatutCas(c)]}">${esc(pfStatutCas(c))}</span>`;
function pfChangerStatut(i,v){const c=pfToutes()[i];if(!c)return;c.status=v;sieQueueSave();render()}

async function pfSupprimerConsultation(i){
 const c=pfToutes()[i];if(!c)return;
 const fichiers=(await sieJson('/api/files/'+encodeURIComponent(c.id)).catch(()=>({files:[]}))).files||[];
 if(!confirm(`Supprimer définitivement la consultation ${c.id} ?\n\n${fichiers.length} fichier(s), la fiche, le chiffrage et le mémoire seront effacés. Cette action est irréversible.`))return;
 if(prompt(`Pour confirmer, saisissez la référence ${c.id} :`)!==c.id){toast('Suppression annulée.');return}
 pfOccupe.suppression=true;render();
 try{
  // le serveur efface la consultation, toutes ses données de travail et ses fichiers, puis on aligne l'écran
  await sieApi('/api/consultations/'+encodeURIComponent(c.id)+'?confirmation='+encodeURIComponent(c.id),{method:'DELETE'});
  for(const arr of [cases,state.newCases]){const k=arr.findIndex(x=>x.id===c.id);if(k>=0)arr.splice(k,1)}
  for(const store of [sieContexts,state.fiches,metresStore,state.dceImports,sieMemoSettings,sieMemoActiveLot,sieAnalyses,sieDpgfA,sieControle,sieFileCache])if(store)delete store[c.id];
  for(const k of Object.keys(sieMemoStore))if(k.startsWith(c.id+'::'))delete sieMemoStore[k];
  delete sieVersions['c:'+c.id];
  state.selected=0;const n=pfCas();if(n)sieLoadContext(n.id);
  await siePersist();
  delete pfResume[c.id];toast('Consultation '+c.id+' supprimée.');
 }catch(e){alert('Suppression incomplète : '+e.message)}
 pfOccupe.suppression=false;render();
}

// ---------------------------------------------------------------------------------------------- tableau de bord
const pfDashboardBase=pfDashboard;
function pfDashboardV2(){
 const all=pfToutes();
 if(!all.length)return pfDashboardBase();
 if(all.some(c=>!pfResume[c.id]))pfRafraichirResume();
 const L=all.map((c,i)=>({c,i,e:pfEtats(c.id),ech:pfEcheance(c),dec:pfDecision(c.id),st:pfStatutCas(c)}));
 const enCours=L.filter(x=>x.st==='En préparation'&&x.dec!=='NO GO');
 const urgentes=enCours.filter(x=>x.ech.j!=null&&x.ech.j>=0&&x.ech.j<=7);
 const alertes=enCours.reduce((s,x)=>s+x.e._ouvertes,0);
 const deposees=L.filter(x=>['Déposée','Gagnée','Perdue'].includes(x.st));
 const gagnees=L.filter(x=>x.st==='Gagnée').length,perdues=L.filter(x=>x.st==='Perdue').length;
 enCours.sort((a,b)=>(a.ech.j??9999)-(b.ech.j??9999));
 const avance=e=>PF_ETAPES.filter(([k])=>e[k]==='fait').length;
 const ligne=x=>{const p=pfProchaine(x.c.id);return `<tr class="clickrow" onclick="pfOuvrir(${x.i})">
  <td><div class="pf-ref">${esc(x.c.id)} ${x.dec?`<span class="badge ${x.dec==='GO'?'green':'red'}">${esc(x.dec)}</span>`:''}</div><div class="pf-sub">${esc(x.c.name||'')}</div><div class="pf-sub muted">${esc(x.c.client||'')}</div></td>
  <td class="nowrap">${esc(x.ech.txt)}<div>${x.st==='En préparation'?pfBadgeJ(x.ech.j):pfBadgeStatut(x.c)}</div></td>
  <td><div class="pf-mini">${PF_ETAPES.map(([k,l])=>`<i class="${x.e[k]}" title="${esc(l)}"></i>`).join('')}</div><div class="pf-sub">${avance(x.e)}/8${x.e._ouvertes?` · <span class="pf-warn">${x.e._ouvertes} alerte(s)</span>`:''}</div></td>
  <td class="right">${x.st==='En préparation'&&x.ech.j!=null&&x.ech.j<0?`<select class="field sm" onclick="event.stopPropagation()" onchange="pfChangerStatut(${x.i},this.value)"><option>Remise passée : statut ?</option>${PF_STATUTS.slice(1).map(s=>`<option>${s}</option>`).join('')}</select>`:p&&x.st==='En préparation'?`<button class="btn sm" onclick="event.stopPropagation();pfOuvrir(${x.i},'${p[0]}')">${esc(p[1])} →</button>`:''}</td></tr>`};
 const table=rows=>`<div class="table-wrap"><table class="pf-table"><thead><tr><th>Consultation</th><th>Remise</th><th>Avancement</th><th></th></tr></thead><tbody>${rows.map(ligne).join('')}</tbody></table></div>`;
 const autres=L.filter(x=>!enCours.includes(x));
 const jour=new Date().toLocaleDateString('fr-FR',{weekday:'long',day:'numeric',month:'long'});
 return pfTete('Tableau de bord',`${jour.charAt(0).toUpperCase()+jour.slice(1)} · ${enCours.length} consultation(s) en préparation`,`<button class="btn primary" onclick="go('affaires')">＋ Nouvelle consultation</button>`)
 +`<div class="pf-kpis">
  <div class="pf-kpi"><span>En préparation</span><b>${enCours.length}</b><small>${all.length} au total</small></div>
  <div class="pf-kpi ${urgentes.length?'warn':''}"><span>Remises sous 7 jours</span><b>${urgentes.length}</b><small>${urgentes.length?esc(urgentes.map(x=>x.c.id).join(', ')):'Aucune urgence'}</small></div>
  <div class="pf-kpi ${alertes?'warn':''}"><span>Alertes DCE ouvertes</span><b>${alertes}</b><small>Sur les dossiers en préparation</small></div>
  <div class="pf-kpi"><span>Offres déposées</span><b>${deposees.length}</b><small>${gagnees} gagnée(s) · ${perdues} perdue(s)</small></div></div>`
 +pfCarte('En préparation','Triées par date de remise. Cliquez une ligne pour ouvrir la consultation à sa prochaine étape.','',enCours.length?table(enCours):pfVide('Aucune consultation en préparation.',`<button class="btn" onclick="go('affaires')">＋ Créer une consultation</button>`))
 +(autres.length?`<details class="pf-fold"><summary>Déposées, terminées ou NO GO (${autres.length})</summary>${table(autres)}</details>`:'');
}

// ---------------------------------------------------------------------------------------------- consultations
let pfFiltre={q:'',statut:''},pfNouveau=false;
function pfAffairesV2(){
 const all=pfToutes(),c=pfCas();
 if(all.some(x=>!pfResume[x.id]))pfRafraichirResume();
 const q=pfFiltre.q.toLowerCase();
 const liste=all.map((x,i)=>({x,i})).filter(({x})=>(!pfFiltre.statut||pfStatutCas(x)===pfFiltre.statut)&&(!q||[x.id,x.reference,x.name,x.client].join(' ').toLowerCase().includes(q)));
 const form=typeof pfCarteNouvelleV3==='function'?pfCarteNouvelleV3():pfCarte('Nouvelle consultation','La référence de l’acheteur sert d’identifiant : lettres, chiffres, points et tirets.','',`<div class="card-body"><form id="sie-create-case" onsubmit="event.preventDefault();pfCreer()">
  <div class="pf-grid2"><label class="pf-f"><span>Référence *</span><input class="field" name="id" required maxlength="60" pattern="[A-Za-z0-9._-]+" placeholder="ex. MX25-132"></label><label class="pf-f"><span>Date limite de remise</span><input class="field" type="date" name="deadline"></label>
  <label class="pf-f"><span>Intitulé du marché *</span><input class="field" name="name" required></label><label class="pf-f"><span>Acheteur *</span><input class="field" name="client" required></label></div>
  <div class="pf-row-end"><button class="btn primary">Créer et importer le DCE →</button></div></form></div>`);
 const table=all.length?pfCarte(`Consultations (${all.length})`,'',`<input class="field pf-search" placeholder="Rechercher…" value="${pfAttr(pfFiltre.q)}" oninput="pfFiltre.q=this.value;pfRafraichirListe()"><select class="field" onchange="pfFiltre.statut=this.value;render()"><option value="">Tous statuts</option>${PF_STATUTS.map(s=>`<option ${pfFiltre.statut===s?'selected':''}>${s}</option>`).join('')}</select>`,
  `<div class="table-wrap" id="pf-liste"><table class="pf-table"><thead><tr><th>Consultation</th><th>Remise</th><th>Statut</th><th>Étapes</th></tr></thead><tbody>${liste.map(({x,i})=>{const e=pfEtats(x.id),ech=pfEcheance(x);
  return `<tr class="clickrow${i===state.selected?' pf-sel':''}" onclick="pfChoisirLigne(${i})"><td><div class="pf-ref">${esc(typeof pfRef==='function'?pfRef(x):x.id)}</div><div class="pf-sub">${esc(x.name||'')} · ${esc(x.client||'')}</div></td><td class="nowrap">${esc(ech.txt)} ${pfStatutCas(x)==='En préparation'?pfBadgeJ(ech.j):''}</td><td>${pfBadgeStatut(x)}${pfDecision(x.id)?` <span class="badge ${pfDecision(x.id)==='GO'?'green':'red'}">${esc(pfDecision(x.id))}</span>`:''}</td><td><div class="pf-mini">${PF_ETAPES.map(([k,l])=>`<i class="${e[k]}" title="${esc(l)}"></i>`).join('')}</div></td></tr>`}).join('')||'<tr><td colspan="4" class="muted">Aucun résultat.</td></tr>'}</tbody></table></div>`):'';
 const ech=c&&pfDate(c.deadline);
 const detail=c?pfCarte(`${esc(c.reference||c.id)}`,c.autoCree?'Lues dans le DCE ; une correction faite ici est conservée.':'Informations générales de la consultation sélectionnée.',`<button class="btn primary sm" onclick="pfOuvrir(${state.selected})">Ouvrir le dossier →</button>`,`<div class="card-body"><div class="pf-grid2">
  <label class="pf-f span2"><span>Référence de l’acheteur</span><input class="field" value="${pfAttr(c.reference||'')}" placeholder="${pfAttr(c.id)}" onchange="sieEditCase('reference',this.value);setTimeout(render)"></label>
  <label class="pf-f span2"><span>Intitulé</span><input class="field" value="${pfAttr(c.name)}" onchange="sieEditCase('name',this.value);setTimeout(render)"></label>
  <label class="pf-f span2"><span>Acheteur</span><input class="field" value="${pfAttr(c.client)}" onchange="sieEditCase('client',this.value);setTimeout(render)"></label>
  <label class="pf-f"><span>Date limite de remise</span><input class="field" type="date" value="${ech?ech.toLocaleDateString('sv-SE'):''}" onchange="sieEditCase('deadline',this.value);render()"></label>
  <label class="pf-f"><span>Statut</span><select class="field" onchange="pfChangerStatut(${state.selected},this.value)">${PF_STATUTS.map(s=>`<option ${pfStatutCas(c)===s?'selected':''}>${s}</option>`).join('')}</select></label>
  <label class="pf-f"><span>Montant estimé HT (€)</span><input class="field" type="number" min="0" step="1000" value="${c.amount||''}" onchange="sieEditCase('amount',Number(this.value)||0)"></label></div>
  <div class="pf-danger"><span>Supprimer la consultation et tous ses fichiers.</span><button class="btn sm danger" ${pfOccupe.suppression?'disabled':''} onclick="pfSupprimerConsultation(${state.selected})">${pfOccupe.suppression?'Suppression…':'Supprimer'}</button></div></div>`):'';
 return pfTete('Consultations','Une consultation par appel d’offres : DCE, analyse, chiffrage, mémoire et dossier de réponse sont rangés à part.',all.length?`<button class="btn ${pfNouveau?'':'primary'}" onclick="pfNouveau=!pfNouveau;render();setTimeout(()=>document.querySelector('#sie-create-case input')?.focus(),30)">${pfNouveau?'Annuler':'＋ Nouvelle consultation'}</button>`:'')
  +(all.length?(pfNouveau?form:'')+`<div class="pf-split"><div>${table}</div><div>${detail}</div></div>`:form);
}
function pfChoisirLigne(i){sieSelectCase(Number(i))}
function pfRafraichirListe(){clearTimeout(pfRafraichirListe.t);pfRafraichirListe.t=setTimeout(()=>{const el=document.activeElement,pos=el&&el.selectionStart;render();const s=document.querySelector('.pf-search');if(s){s.focus();try{s.setSelectionRange(pos,pos)}catch(e){}}},180)}
function pfCreer(){
 const avant=pfToutes().length;sieCreateCase();
 if(pfToutes().length>avant){const c=pfCas();if(c){c.status='En préparation';c.lot=''}pfNouveau=false;sieQueueSave()}
}

// ---------------------------------------------------------------------------------------------- analyse du DCE
if(!SIE_CHAMPS.some(([k])=>k==='memoire_pages'))SIE_CHAMPS.push(['memoire_pages','Limite du mémoire technique']);
let pfAnaOnglet='synthese',pfAlerteFiltre='ouvertes';
async function pfAnalyser(){
 if(pfOccupe.analyse)return;pfOccupe.analyse=true;render();
 try{await sieScanDce()}finally{pfOccupe.analyse=false;delete pfResume[sieCurrentId()];pfSyncFiche(sieCurrentId());pfAnaResumeRecharger();render()}
}
// Unité d'un sous-critère : celle du critère si les sous-critères s'additionnent au critère, sinon « % du critère »
function pfUniteSous(c,x){if(x.unite)return x.unite==='%'?'% du critère':x.unite;const t=(c.sous_criteres||[]).reduce((a,y)=>a+(Number(y.poids)||0),0);
 if(Math.abs(t-Number(c.poids))<0.01)return c.unite==='%'?'%':(c.unite||'');return t===100?'% du critère':(c.unite==='points'?'points':'')}
// Correction / validation d'une information de l'analyse : enregistrée sur le serveur, reprise par la fiche et le contrôle final
let pfAnaEdit='';
function pfChampEditeur(k,c){
 const v=c.statut==='extrait'?c.valeur:'';
 const ph={date_limite:'JJ/MM/AAAA à HHhMM',date_limite_questions:'JJ/MM/AAAA à HHhMM',validite_offres:'ex. 120 jours',delai_execution:'ex. 6 mois'}[k]||'';
 const champ=k==='visite'?`<select class="field" id="pf-champ-v"><option value="oui" ${v==='oui'?'selected':''}>Obligatoire</option><option value="non" ${v==='non'?'selected':''}>Non obligatoire</option></select>`
  :k==='variantes'?`<select class="field" id="pf-champ-v">${['Autorisées','Non autorisées','Imposées'].map(x=>`<option ${v===x?'selected':''}>${x}</option>`).join('')}</select>`
  :`<input class="field" id="pf-champ-v" data-k="champ-${k}" value="${pfAttr(v)}" placeholder="${pfAttr(ph)}" onkeydown="if(event.key==='Enter')pfChampEnregistrer('${k}',this.value,true);if(event.key==='Escape'){pfAnaEdit='';render()}">`;
 return `<div class="pf-champ-edit">${champ}<button class="btn sm primary" onclick="pfChampEnregistrer('${k}',document.getElementById('pf-champ-v').value,true)">Enregistrer et valider</button><button class="btn sm" onclick="pfAnaEdit='';render()">Annuler</button>${c.corrige?`<button class="btn sm ghost" onclick="pfChampEnregistrer('${k}',null,false)">Revenir à la valeur du DCE</button>`:''}</div>${c.valeur_dce?`<div class="pf-sub muted">Valeur lue dans le DCE : ${esc(c.valeur_dce)}</div>`:''}`;
}
// Clés de la fiche de renseignement alimentées par chaque information
const PF_CHAMP_FICHE={reference:['reference'],objet:['objet','intitule'],lieu:['lieu'],date_limite:['dateLimite'],date_limite_questions:['questions'],acheteur:['acheteur'],contact:['contact'],moe:['moe'],architecte:['architecte'],sps:['sps'],ssi:['ssi']};
async function pfChampEnregistrer(k,valeur,verifie){
 const id=sieCurrentId();
 try{
  const r=await sieJson('/api/analyse/'+encodeURIComponent(id)+'/champs',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({champ:k,valeur:valeur===''?null:valeur,verifie,auteur:sieSettings.currentUser||''})});
  sieAnalyses[id]=r;pfAnaEdit='';
  const fi=r.fiche_interface||{},fd=ficheData();
  for(const cle of PF_CHAMP_FICHE[k]||[])if(fi[cle]!==undefined&&fi[cle]!=='')fd[cle]=fi[cle];
  if(k==='visite'&&fi.visiteObligatoire)fd.visiteObligatoire=fd.visiteCondition=fi.visiteObligatoire;
  sieQueueSave();pfAnaResumeRecharger();
 }catch(e){alert('Enregistrement impossible : '+e.message)}
 render();
}
function pfAnalyseV2(){
 const id=sieCurrentId(),a=sieAnalyses[id];
 if(!a){sieAnalyses[id]={chargement:true};sieLoadAnalyse(id).then(()=>{if(state.view==='analyse'&&sieCurrentId()===id)render()})}
 const nbDce=sieFiles().filter(f=>f.category==='dce').length;
 const btn=`<button class="btn ${a&&a.analyse?'':'primary'}" ${pfOccupe.analyse||!nbDce?'disabled':''} onclick="pfAnalyser()">${pfOccupe.analyse?'<span class="pf-spin"></span> Analyse en cours…':a&&a.analyse?'↻ Relancer l’analyse':'⌕ Analyser le DCE'}</button>`;
 const tete=pfTete('Analyse du DCE','Lecture des pièces par ordre de priorité (questions-réponses, RC, CCAP, cadre de réponse, CCTP). Chaque information indique la pièce et la page d’où elle vient.',btn+(a&&a.analyse?`<button class="btn primary" onclick="siePrefillFiche()">▧ Pré-remplir la fiche</button>`:''));
 if(!nbDce)return tete+pfCarte('Aucune pièce du DCE','','',pfVide('Importez d’abord le DCE de la consultation.',`<button class="btn primary" onclick="go('dce')">Importer le DCE →</button>`));
 if(!a||a.chargement)return tete+pfCarte('Chargement…','','','<div class="card-body"><p class="muted">Lecture de la dernière analyse…</p></div>');
 if(!a.analyse)return tete+pfCarte('Pas encore d’analyse','','',pfVide(`${nbDce} pièce(s) importée(s). Lancez l’analyse : comptez de quelques secondes à une minute selon la taille du DCE.`+(a.erreur?`<br><span class="pf-warn">${esc(a.erreur)}</span>`:'')));
 const an=a.analyse,f=an.fiche,s=an.synthese,al=a.alertes||[];
 const ouvertes=al.filter(x=>!['Traité','Sans objet'].includes(x.statut));
 const qr=(an.vigilances_qr||[]).filter(v=>v.motifs.length);
 const onglets=[['synthese','Synthèse'],['criteres','Critères & pièces exigées'],['alertes',`Alertes <b class="pf-count-b ${ouvertes.length?'warn':''}">${ouvertes.length}</b>`],['clauses','Clauses du CCAP'],['qr',`Questions-réponses <b class="pf-count-b">${qr.length}</b>`],['lot','Lot retenu']];
 if(pfAnaOnglet==='pieces')pfAnaOnglet='lot';
 const tabs=`<div class="pf-tabs">${onglets.map(([k,l])=>`<button class="${pfAnaOnglet===k?'on':''}" onclick="pfAnaOnglet='${k}';render()">${l}</button>`).join('')}</div>`;
 const date=a.date?new Date(a.date).toLocaleString('fr-FR',{dateStyle:'short',timeStyle:'short'}):'';
 const bandeau=`<div class="pf-kpis small4"><div class="pf-kpi"><span>Pièces lues</span><b>${s.documents_lus}</b><small>sur ${s.documents} (plans non lus)</small></div><div class="pf-kpi"><span>Informations trouvées</span><b>${s.champs_extraits.length}</b><small>sur ${s.champs_extraits.length+s.champs_a_verifier.length} · ${(s.champs_verifies||[]).length} vérifiée(s)</small></div><div class="pf-kpi ${ouvertes.length?'warn':''}"><span>Alertes ouvertes</span><b>${ouvertes.length}</b><small>sur ${al.length}</small></div><div class="pf-kpi"><span>Questions-réponses</span><b>${s.questions_reponses}</b><small>${qr.length} à lire${date?' · '+esc(date):''}</small></div></div>`;
 let corps='';
 if(pfAnaOnglet==='synthese'){
  const lib=Object.fromEntries(SIE_CHAMPS);
  const valeur=k=>{const c=f[k]||{};let v=c.valeur;
   if(k==='visite'&&c.statut==='extrait')v=(v==='oui'?'Obligatoire':'Non obligatoire')+(c.creneaux&&c.creneaux.length?' — '+c.creneaux.join(' ; '):'')+(c.rendez_vous?' — '+c.rendez_vous:'')+(c.contacts&&c.contacts.length?' — '+c.contacts.join(', '):'');
   return v};
  const bloc=(titre,cles)=>{const trouves=cles.filter(k=>(f[k]||{}).statut==='extrait'),manquants=cles.filter(k=>(f[k]||{}).statut!=='extrait'&&lib[k]);
   const ligne=k=>{const c=f[k]||{};
    if(pfAnaEdit===k)return `<tr class="pf-edit-row"><th>${lib[k]||k}</th><td colspan="2">${pfChampEditeur(k,c)}</td></tr>`;
    const etat=(c.verifie?`<span class="badge green" title="Vérifié${c.verifie_par?' par '+pfAttr(c.verifie_par):''}${c.verifie_le?' le '+pfAttr(new Date(c.verifie_le).toLocaleDateString('fr-FR')):''}">Vérifié</span>`:'')
     +(c.corrige?`<span class="badge blue" title="${c.valeur_dce?'Valeur lue dans le DCE : '+pfAttr(c.valeur_dce):'Saisie à la main'}">${c.saisie?'Saisi':'Corrigé'}</span>`:'');
    return `<tr class="${c.verifie?'pf-ok':''}"><th>${lib[k]||k}</th><td>${esc(valeur(k))} ${etat}${c.historique&&c.historique.length?`<div class="pf-sub muted">Remplace : ${c.historique.map(x=>esc(x.valeur)).join(', ')}</div>`:''}</td><td class="right nowrap">${c.saisie?'':sieSrc(c)}<button class="btn sm ghost pf-ico ${c.verifie?'on':''}" title="${c.verifie?'Retirer la validation':'Marquer comme vérifié dans la pièce'}" onclick="pfChampEnregistrer('${k}',${c.corrige?pfJs(c.valeur):'null'},${!c.verifie})">✓</button><button class="btn sm ghost pf-ico" title="Corriger" onclick="pfAnaEdit='${k}';render()">✎</button></td></tr>`};
   const lignes=trouves.map(ligne).join('')+manquants.filter(k=>pfAnaEdit===k).map(ligne).join('');
   const reste=manquants.filter(k=>pfAnaEdit!==k);
   return `<div class="pf-ana-bloc"><h4>${titre}</h4>${lignes?`<table class="pf-kv">${lignes}</table>`:''}${reste.length?`<div class="pf-manquants"><span class="badge amber">Non trouvé</span> ${reste.map(k=>`<button class="pf-lienbtn" title="Saisir cette information" onclick="pfAnaEdit='${k}';render()">${esc(lib[k])} ＋</button>`).join(' · ')}</div>`:''}</div>`};
  const blocs=bloc('Identification',['reference','objet','procedure','acheteur','contact','lieu'])
   +bloc('Calendrier',['date_limite','date_limite_questions','visite','delai_execution'])
   +bloc('Conditions de l’offre',['validite_offres','forme_prix','variantes','memoire_pages','trame_memoire'])
   +bloc('Intervenants',['moa','moe','architecte','sps','ssi','controleur_technique','opc']);
  const lots=(f.lots&&f.lots.valeur||[]);
  const retenus=new Set(((state.fiches[id]||{}).lots||[]).filter(l=>l.retenu).map(l=>String(l.numero)));
  corps=pfCarte('Informations de la consultation','Ouvrez la source (↗) pour vérifier dans la pièce, puis validez (✓) ou corrigez (✎). La fiche et le contrôle final reprennent ces valeurs.','',`<div class="card-body pf-ana-blocs">${blocs}</div>`)
   +pfCarte(`Lots (${lots.length})`,lots.length?'Les lots auxquels SIE répond se choisissent dans Sélection des lots.':'',lots.length?`<button class="btn sm" onclick="go('lots')">Sélection des lots →</button>`:'',lots.length?`<div class="table-wrap"><table class="pf-table">${lots.map(l=>`<tr><td class="nowrap"><b>${esc(l.numero)}</b> ${retenus.has(String(l.numero))?'<span class="badge green">Retenu</span>':''}</td><td>${l.sous_lots&&l.sous_lots.length?l.sous_lots.map(x=>esc(x.numero+' '+x.intitule)).join('<br>'):esc(l.intitule)}</td></tr>`).join('')}</table></div>`:pfVide('Aucun lot identifié : marché non alloti ou à vérifier dans le RC.'));
 }else if(pfAnaOnglet==='criteres'){
  const crit=(f.criteres&&f.criteres.valeur||[]);
  const pieces=(f.pieces_exigees&&f.pieces_exigees.valeur||[]);
  const heures=(f.heures_insertion&&f.heures_insertion.valeur||[]);
  corps=pfCarte('Critères de jugement des offres',f.criteres&&f.criteres.source?sieSrc(f.criteres):'','',crit.length?`<div class="card-body pf-crit">${crit.map(c=>`<div class="pf-crit-l"><div><b>${esc(c.code)}. ${esc(c.libelle)}</b></div><div class="pf-crit-p">${c.poids} ${esc(c.unite||'')}</div></div>${c.sous_criteres.map(x=>`<div class="pf-crit-l sub"><div>${esc(x.code)} ${esc(x.libelle)}</div><div class="pf-crit-p">${x.poids} ${esc(pfUniteSous(c,x))}</div></div>`).join('')}`).join('')}</div>`:pfVide('Critères non trouvés : à vérifier dans le RC.'))
   +pfCarte(`Pièces exigées par le RC (${pieces.length})`,'Le contrôle final vérifie leur présence dans le dossier de réponse.','',pieces.length?`<div class="table-wrap"><table class="pf-table"><thead><tr><th>Pièce</th><th>Groupe</th><th></th><th class="right">Source</th></tr></thead>${pieces.map(p=>`<tr><td>${esc(p.piece)}</td><td class="muted">${esc(p.groupe||'')}</td><td>${p.eliminatoire?'<span class="badge red">Éliminatoire</span>':''}${p.obligatoire?'':'<span class="badge gray">Facultatif</span>'}</td><td class="right">${sieSrc(p)}</td></tr>`).join('')}</table></div>`:pfVide('Liste non trouvée : à vérifier dans le RC.'))
   +pfReglesMemoire(an)
   +(heures.length?pfCarte('Clause d’insertion sociale','','',`<div class="card-body">${heures.map(h=>`<span class="pf-pill">${esc(h.element)} : <b>${h.heures} h</b></span>`).join(' ')}</div>`):'');
 }else if(pfAnaOnglet==='clauses'){
  corps=pfClauses(an);
 }else if(pfAnaOnglet==='alertes'){
  const liste=al.map((x,i)=>({x,i})).filter(({x})=>pfAlerteFiltre==='toutes'||(pfAlerteFiltre==='ouvertes'?!['Traité','Sans objet'].includes(x.statut):['Traité','Sans objet'].includes(x.statut)));
  corps=pfCarte('Alertes et points de vigilance','Chaque alerte se vérifie dans la pièce source puis se classe. Les alertes « Bloquant » apparaissent au contrôle final.',`<div class="pf-seg">${[['ouvertes','Ouvertes'],['traitees','Traitées'],['toutes','Toutes']].map(([k,l])=>`<button class="${pfAlerteFiltre===k?'on':''}" onclick="pfAlerteFiltre='${k}';render()">${l}</button>`).join('')}</div>`,
   liste.length?`<div class="card-body pf-alertes">${liste.map(({x})=>`<div class="pf-alerte ${x.statut==='Bloquant'?'bloq':x.priorite==='haute'?'haute':''}"><div class="pf-alerte-t"><span class="badge ${x.priorite==='haute'?'red':'amber'}">${esc(x.priorite||'normale')}</span> <span class="badge gray">${esc(x.categorie||'')}</span> <b>${esc(x.titre)}</b></div>${x.detail?`<div class="pf-sub">${esc(x.detail)}</div>`:''}<div class="pf-alerte-a">${sieSrc(x)}<select class="field sm" onchange="pfStatutAlerte(${x.id},this.value)">${SIE_STATUTS.map(t=>`<option${t===x.statut?' selected':''}>${t}</option>`).join('')}</select></div></div>`).join('')}</div>`:pfVide(pfAlerteFiltre==='ouvertes'?'Aucune alerte ouverte. ✓':'Aucune alerte.'));
 }else if(pfAnaOnglet==='qr'){
  const retenus=new Set(((state.fiches[id]||{}).lots||[]).filter(l=>l.retenu).map(l=>String(l.numero).replace(/^Lot\s*/,'').replace(/^Macro-lot\s*/,'ML')));
  const tri=[...qr].sort((x,y)=>(y.lots.some(l=>retenus.has(l))?1:0)-(x.lots.some(l=>retenus.has(l))?1:0));
  corps=pfCarte('Questions-réponses porteuses d’exigences','Les réponses de l’acheteur modifient le DCE. Celles qui citent un lot retenu sont en tête et surlignées.','',tri.length?`<div class="card-body">${tri.map(v=>{const cible=v.lots.some(l=>retenus.has(l));return `<div class="pf-qr ${cible?'cible':''}"><div><b>Q/R n°${v.question}</b> ${v.motifs.map(m=>`<span class="badge gray">${esc(m)}</span>`).join(' ')} ${v.lots.length?`<span class="badge ${cible?'amber':'blue'}">lot(s) ${esc(v.lots.join(', '))}</span>`:''} ${sieSrc(v)}</div><div class="pf-sub">${esc(v.texte)}</div></div>`}).join('')}</div>`:pfVide('Aucune question-réponse porteuse d’exigence.'));
 }else{
  corps=pfLotRetenu(id,an,al,qr);
 }
 return tete+bandeau+tabs+corps+`<p class="pf-note">Informations, clauses et alertes extraites par règles, sans IA ; seuls les blocs marqués ✦ IA sont lus par l’IA, à la demande. Chaque valeur porte sa source : la vérifier dans la pièce avant de l’utiliser.</p>`;
}
// Lectures IA du DCE (fiche du lot, consignes du mémoire, Q/R) : chaque élément cite la pièce et la page
const pfIALect={},pfIAChargees={};
const PF_IA_SECTIONS={fiche_lot:[['perimetre','Périmètre du lot'],['equipements','Principaux équipements'],['marques_imposees','Marques et références'],['exigences','Exigences, normes, essais'],['interfaces','Interfaces avec les autres lots'],['points_attention','Points d’attention']],
 regles_memoire:[['forme','Forme'],['plan_impose','Plan imposé'],['contenu_attendu','Contenu attendu']],qr_lot:[['qr','Ce que changent les questions-réponses']]};
function pfIACharger(id){if(pfIAChargees[id])return;pfIAChargees[id]=true;
 sieJson('/api/ia/'+encodeURIComponent(id)+'/analyses').then(r=>{for(const x of r.analyses||[])pfIALect[id+'|'+x.tache+'|'+(x.lot||'')]=x;if(['analyse','fiche','metres','planning'].includes(state.view))render()}).catch(()=>{})}
async function pfIALire(tache,lot,forcer){
 const id=sieCurrentId(),k=id+'|'+tache+'|'+(lot||'');
 pfIALect[k]={...(pfIALect[k]||{}),encours:true,erreur:''};render();
 try{const r=await sieJson('/api/ia/'+encodeURIComponent(id)+'/analyse/'+tache,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({lot:lot||null,forcer:!!forcer})});pfIALect[k]=r;
  if(!r.cache)toast('Lecture IA terminée : '+r.extraits+' extrait(s) envoyé(s).')}
 catch(e){pfIALect[k]={...(pfIALect[k]||{}),encours:false,erreur:e.message}}
 render();
}
function pfIABloc(tache,lot,libelleBouton){
 const id=sieCurrentId();pfIACharger(id);
 const r=pfIALect[id+'|'+tache+'|'+(lot||'')]||{};
 const bouton=`<button class="btn sm ${r.resultat?'ghost':'primary'}" ${r.encours?'disabled':''} onclick="pfIALire('${tache}',${pfJs(lot||'')},${!!r.resultat})">${r.encours?'<span class="pf-spin"></span> Lecture en cours…':r.resultat?'↻ Relire':'✦ '+libelleBouton}</button>`;
 const pied=r.resultat?`<div class="pf-note">Lu par ${esc(r.modele||'l’IA')} le ${esc(new Date(r.date).toLocaleString('fr-FR',{dateStyle:'short',timeStyle:'short'}))} · ${r.extraits} extrait(s) des pièces de l’acheteur, sans prix${r.controle&&r.controle.elements_ecartes_sans_source?` · ${r.controle.elements_ecartes_sans_source} élément(s) écarté(s) faute de source`:''}. À vérifier dans les pièces.</div>`:'';
 const corps=r.resultat?PF_IA_SECTIONS[tache].map(([k,l])=>{const arr=r.resultat[k]||[];if(!arr.length)return '';
   return `<h4 class="pf-h4">${l}</h4>${arr.map(x=>`<div class="pf-regle">${x.num?`<b>Q/R n°${esc(x.num)}</b> `:''}${x.impact&&x.impact!=='aucun'?`<span class="badge ${x.impact==='chiffrage'?'amber':'blue'}">${esc(x.impact)}</span> `:''}${esc(x.texte)} ${x.a_verifier?`<span class="badge red" title="Chiffre absent de l’extrait cité">${esc(x.a_verifier.join(', '))} à vérifier</span> `:''}${x.alerte?`<span class="badge red" title="${pfAttr(x.alerte)}">à vérifier</span> `:''}${(x.sources||[]).map(z=>sieSrc({source:z.source,page:z.page})).join(' ')}</div>`).join('')}`}).join('')||'<p class="muted">L’IA n’a rien trouvé de sourcé dans les extraits.</p>':'';
 return `<div class="pf-ia-bloc"><div class="pf-ia-tete"><span class="pf-ia-marque">✦ IA</span>${bouton}</div>${r.erreur?`<div class="pf-warn">${esc(r.erreur)}</div>`:''}${corps}${pied}</div>`;
}
// Clauses financières et pénalités du CCAP : valeur repérée + phrase source, à confirmer dans la pièce
function pfClauses(an){
 const cl=an.clauses;
 if(!cl)return pfCarte('Clauses du CCAP','','',pfVide('Relancez l’analyse pour lire les clauses du CCAP.'));
 const principales=cl.filter(x=>x.cle!=='autre_penalite'),autres=cl.filter(x=>x.cle==='autre_penalite');
 const THEMES=['Pénalités de retard','Plafond des pénalités','Retenue de garantie','Avance','Variation des prix','Délai de paiement','Sous-traitance','Assurances exigées'];
 const manquants=THEMES.filter(t=>!principales.some(x=>x.theme===t));
 const ligne=x=>`<tr><th>${esc(x.theme)}</th><td>${x.valeur?`<b>${esc(x.valeur)}</b>`:'<span class="badge amber">À lire</span>'}<div class="pf-sub muted">« ${esc(x.extrait)} »</div></td><td class="right">${sieSrc({source:x.source,page:x.page,extrait:x.extrait})}</td></tr>`;
 return pfCarte('Clauses financières et pénalités','Repérées dans le CCAP (ou le contrat valant AE et CCAP) du lot retenu. Chaque ligne cite sa phrase : ouvrez la source pour la confirmer.','',
   `<div class="table-wrap"><table class="pf-kv">${principales.map(ligne).join('')}</table></div>${manquants.length?`<div class="card-body"><div class="pf-manquants"><span class="badge amber">Non trouvé</span> ${manquants.map(esc).join(' · ')} — à lire dans le CCAP</div></div>`:''}`)
  +(autres.length?pfCarte(`Autres pénalités chiffrées (${autres.length})`,'Absences en réunion, retards de documents, propreté, sous-traitance non déclarée… À intégrer dans l’organisation du chantier.','',`<div class="table-wrap"><table class="pf-kv">${autres.map(ligne).join('')}</table></div>`):'');
}
// Consignes du RC et du cadre de réponse pour le mémoire technique
function pfReglesMemoire(an){
 const r=an.regles_memoire||[],f=an.fiche||{},pages=f.memoire_pages;
 const forme=r.filter(x=>x.type==='forme'),contenu=r.filter(x=>x.type==='contenu');
 const bloc=(t,arr)=>arr.length?`<h4 class="pf-h4">${t}</h4>${arr.map(x=>`<div class="pf-regle">« ${esc(x.texte)} » ${sieSrc({source:x.source,page:x.page,extrait:x.texte})}</div>`).join('')}`:'';
 const tete=pages&&pages.statut==='extrait'?`<div class="pf-pill">Limite : <b>${esc(pages.valeur)}</b> ${sieSrc(pages)}</div>`:'';
 return pfCarte('Consignes pour le mémoire technique','Phrases du RC et du cadre de réponse qui encadrent le mémoire. Elles serviront de plan et de liste de contrôle à l’étape Mémoire technique.','',
  `<div class="card-body">${tete}${bloc('Forme',forme)}${bloc('Contenu attendu',contenu)}${r.length||tete?'':'<p class="muted">Aucune consigne repérée par les règles : l’IA peut relire le RC et le cadre de réponse.</p>'}${pfIABloc('regles_memoire','','Relire le RC avec l’IA')}</div>`);
}
// Onglet « Lot retenu » : tout ce que le DCE dit du ou des lots auxquels SIE répond
function pfLotRetenu(id,an,al,qr){
 const f=an.fiche,lots=(f.lots&&f.lots.valeur)||[];
 const code=l=>String(l.code||String(l.numero||'').replace(/^\D+/,'')).replace(/^0+(?=\d)/,'');
 const retenus=((state.fiches[id]||{}).lots||[]).filter(l=>l.retenu).map(code);
 if(!lots.length)return pfCarte('Lot retenu','','',pfVide('Aucun lot identifié dans le RC : le marché n’est peut-être pas alloti.'));
 if(!retenus.length)return pfCarte('Lot retenu','','',pfVide('Aucun lot retenu. Choisissez dans Sélection des lots ceux auxquels SIE répond pour voir ici leurs pièces, seuils et questions-réponses.',`<button class="btn primary" onclick="go('lots')">Sélection des lots →</button>`));
 const inv=(an.inventaire||[]).filter(x=>!x.doublon_de&&!x.ancienne_version&&x.type!=='IGNORE');
 const ca=al.find(x=>/^Chiffre d.affaires minimum/.test(x.titre));
 const caSeuils=((an.alertes||[]).find(x=>x.seuils)||{}).seuils||{};
 const fichier=x=>{const fi=pfFichierParSource(x.relpath);return fi?`<a class="pf-lien" target="_blank" rel="noopener" href="${pfUrlFichier(id,fi)}">${esc(x.relpath.split('/').pop())}</a>`:esc(x.relpath.split('/').pop())};
 return retenus.map(lc=>{
  const l=lots.find(x=>code(x)===lc)||{numero:'Lot '+lc,intitule:''};
  const propres=inv.filter(x=>String(x.lot||'')===lc);
  const par=t=>propres.filter(x=>t.includes(x.type));
  const ecrits=par(['CCTP','DPGF','AE','PLANNING','NOTICE','CRT']),plans=par(['PLAN']);
  const qrs=qr.filter(v=>(v.lots||[]).map(String).includes(lc));
  const seuil=caSeuils[lc];
  const lignes=[
   ['Intitulé',esc(l.sous_lots&&l.sous_lots.length?l.sous_lots.map(x=>x.numero+' '+x.intitule).join(' / '):l.intitule||'—')],
   ['CA minimum exigé',seuil?`${Number(seuil).toLocaleString('fr-FR')} € HT ${sieSrc(ca||{})}`:'Aucun seuil propre au lot trouvé'],
   ['Pièces écrites du lot',ecrits.length?ecrits.map(x=>`<div>${fichier(x)} <span class="muted">· ${esc(x.type_libelle)}${x.lot_deduit?' (lot déduit)':''}</span></div>`).join(''):'<span class="badge amber">Aucune pièce propre au lot</span> les pièces communes s’appliquent'],
   ['Plans du lot',plans.length?`${plans.length} plan(s) <button class="btn sm ghost" onclick="state.pfDceFiltre={q:'',lot:'${lc}',type:'PLAN'};go('dce')">Voir dans Pièces du DCE →</button>`:'—'],
   ['Questions-réponses',qrs.length?`${qrs.length} question(s) citant ce lot <button class="btn sm ghost" onclick="pfAnaOnglet='qr';render()">Lire →</button>`:'Aucune question ne cite ce lot']];
  return pfCarte(esc(l.numero)+(l.intitule&&!(l.sous_lots&&l.sous_lots.length)?' — '+esc(l.intitule):''),'Ce que le DCE prévoit pour ce lot.','',`<div class="table-wrap"><table class="pf-kv">${lignes.map(([k,v])=>`<tr><th>${k}</th><td colspan="2">${v}</td></tr>`).join('')}</table></div>`)
   +pfCarte('Fiche du lot '+esc(lc)+' d’après le CCTP','Périmètre, équipements, marques imposées, exigences, interfaces et points d’attention, lus par l’IA dans le CCTP du lot. Chaque ligne renvoie à sa page.','',`<div class="card-body">${pfIABloc('fiche_lot',lc,'Lire le CCTP du lot avec l’IA')}</div>`)
   +pfCarte('Questions-réponses du lot '+esc(lc),'Une phrase par Q/R : ce que la réponse change, et son impact.','',`<div class="card-body">${pfIABloc('qr_lot',lc,'Résumer les Q/R avec l’IA')}</div>`);
 }).join('');
}
async function pfStatutAlerte(aid,statut){await sieAlerteStatut(aid,statut);delete pfResume[sieCurrentId()];render()}

// ---------------------------------------------------------------------------------------------- fiche & GO / NO GO
// La fiche reprend l'analyse (seule source, corrigée et validée dans « Analyse du DCE ») : plus de double saisie
const PF_FICHE_DEPUIS={reference:'reference',objet:'objet',intitule:'objet',lieu:'lieu',dateLimite:'date_limite',questions:'date_limite_questions',acheteur:'acheteur',moe:'moe',architecte:'architecte',sps:'sps',ssi:'ssi',contact:'contact'};
function pfSyncFiche(id){
 const a=sieAnalyses[id];if(!a||!a.fiche_interface)return;
 const fi=a.fiche_interface,f=state.fiches[id]||(state.fiches[id]=ficheData());let maj=false;
 for(const k of [...Object.keys(PF_FICHE_DEPUIS),'visiteDate','visiteObligatoire','ficheVisite','visiteRdv','visiteContact'])
  if(fi[k]!==undefined&&fi[k]!==''&&fi[k]!=='verifier'&&f[k]!==fi[k]){f[k]=fi[k];maj=true}
 // lots : la liste vient de l'analyse ; les cases « retenu » déjà cochées sont conservées
 const code=l=>String(l.code||String(l.numero||'').replace(/^\D+/,'')).replace(/^0+(?=\d)/,'');
 const src=(((a.analyse||{}).fiche||{}).lots||{}).valeur||[];
 if(src.length){const coches=new Set((f.lots||[]).filter(l=>l.retenu).map(code));
  const nv=src.map(l=>({numero:l.numero,intitule:l.sous_lots&&l.sous_lots.length?l.sous_lots.map(x=>x.numero+' '+x.intitule).join(' / '):l.intitule,code:code(l),retenu:coches.has(code(l))}));
  if(JSON.stringify(nv)!==JSON.stringify(f.lots)){f.lots=nv;maj=true}}
 if(maj)sieQueueSave();
}
function pfFicheLu(cle,label){
 const id=sieCurrentId(),an=(sieAnalyses[id]||{}).analyse;
 if(!an){const k=Object.keys(PF_FICHE_DEPUIS).find(x=>PF_FICHE_DEPUIS[x]===cle)||cle;return pfFicheChamp(k,label)}
 const c=(an.fiche||{})[cle]||{},ok=c.statut==='extrait';
 let v=c.valeur;if(cle==='visite'&&ok)v=(v==='oui'?'Obligatoire':'Non obligatoire')+(c.creneaux&&c.creneaux.length?' — '+c.creneaux.join(' ; '):'');
 const etat=(c.verifie?'<span class="badge green">Vérifié</span>':'')+(c.corrige?`<span class="badge blue">${c.saisie?'Saisi':'Corrigé'}</span>`:'');
 return `<div class="pf-f pf-lu"><span>${label}</span><div class="pf-lu-v">${ok?`${esc(v)} ${etat} ${c.saisie?'':sieSrc(c)}`:`<span class="badge amber">Non trouvé</span> <button class="pf-lienbtn" onclick="pfAnaEdit='${cle}';pfAnaOnglet='synthese';go('analyse')">Compléter dans l’analyse ＋</button>`}</div></div>`;
}
function pfFicheChamp(k,label,opts={}){
 const f=ficheData(),src=((sieAnalyses[sieCurrentId()]||{}).fiche_interface)||{};
 const v=f[k]??'',auto=v&&src[k]&&String(src[k])===String(v);
 const input=opts.zone?`<textarea class="field" rows="${opts.zone}" oninput="ficheSet('${k}',this.value);pfFicheCompteur()">${esc(v)}</textarea>`
  :opts.liste?`<input class="field" list="${opts.liste}" value="${pfAttr(v)}" oninput="ficheSet('${k}',this.value);pfFicheCompteur()">`
  :`<input class="field" value="${pfAttr(v)}" placeholder="À vérifier" oninput="ficheSet('${k}',this.value);pfFicheCompteur()">`;
 return `<label class="pf-f ${opts.large?'large':''}"><span>${label}${auto?' <i class="pf-auto" title="Repris du DCE par l’analyse">DCE</i>':''}</span>${input}</label>`;
}
function pfFicheOuiNon(k,label){const f=ficheData(),v=f[k]||'verifier';return `<div class="pf-f"><span>${label}</span><div class="pf-seg sm">${[['oui','Oui'],['non','Non'],['verifier','À vérifier']].map(([x,l])=>`<button type="button" class="${v===x?'on':''}" onclick="ficheSet('${k}','${x}');render()">${l}</button>`).join('')}</div></div>`}
const PF_FICHE_CHAMPS=['intitule','reference','objet','lieu','dateLimite','questions','visiteDate','acheteur','moe','architecte','sps','ssi'];
function pfFicheCompteur(){const f=ficheData(),n=PF_FICHE_CHAMPS.filter(k=>String(f[k]||'').trim()).length;const el=document.getElementById('pf-fiche-n');if(el)el.textContent=n+'/'+PF_FICHE_CHAMPS.length;sieQueueSave()}
// Métier de SIE : sert à signaler les lots qui la concernent (modifiable dans Paramètres › Système)
const PF_METIER_DEFAUT='électricité, électrique, CFO, CFA, courants forts, courants faibles, courant fort, courant faible, SSI, sécurité incendie, détection incendie, alarme, GTB, GTC, éclairage, relamping, sûreté, contrôle d’accès, vidéo, VDI, câblage, IRVE, bornes de recharge, photovoltaïque, électrification';
function pfEstLotSIE(intitule){const n=x=>String(x||'').normalize('NFD').replace(/[̀-ͯ]/g,'').toLowerCase();
 const mots=(sieSettings.metierSIE||PF_METIER_DEFAUT).split(',').map(x=>n(x).trim()).filter(Boolean);const t=' '+n(intitule).replace(/[^a-z0-9]+/g,' ')+' ';
 return mots.some(m=>t.includes(' '+m.replace(/[^a-z0-9]+/g,' ').trim()+' ')||(m.length>5&&t.includes(m.replace(/[^a-z0-9]+/g,' ').trim())))}
const PF_MOTIFS_NOGO=['Hors métier SIE','Capacité financière insuffisante','Qualification exigée manquante','Délai de réponse trop court','Charge de travail','Risque technique ou contractuel','Prix non compétitif attendu','Autre'];
function pfLotsCarte(id,f){
 const caSeuils=((((sieAnalyses[id]||{}).analyse||{}).alertes||[]).find(x=>x.seuils)||{}).seuils||{};
 const nbSIE=f.lots.filter(l=>pfEstLotSIE(l.intitule)).length,nbRet=f.lots.filter(l=>l.retenu).length;
 const liste=f.lots.length?`<div class="table-wrap"><table class="pf-table"><thead><tr><th style="width:80px">Répondre</th><th style="width:110px">Lot</th><th>Intitulé</th><th class="right" style="width:150px">CA minimum</th></tr></thead><tbody>${f.lots.map((l,i)=>{const sie=pfEstLotSIE(l.intitule),seuil=caSeuils[l.code||String(l.numero||'').replace(/^\D+/,'').replace(/^0+(?=\d)/,'')];
   return `<tr class="${l.retenu?'pf-sel':''} ${sie?'pf-lot-sie':''}"><td class="center"><input type="checkbox" class="pf-check-lg" ${l.retenu?'checked':''} onchange="ficheLot(${i},'retenu',this.checked);sieQueueSave();render()"></td><td class="nowrap"><b>${esc(l.numero)}</b></td><td>${esc(l.intitule)} ${sie?'<span class="badge green" title="Intitulé correspondant au métier de SIE">Lot SIE</span>':''}</td><td class="right muted">${seuil?Number(seuil).toLocaleString('fr-FR')+' € HT':'—'}</td></tr>`}).join('')}</tbody></table></div>`
  :pfVide('Aucun lot trouvé par l’analyse : marché non alloti, ou lots à vérifier dans le RC.');
 return pfCarte(`Lots du marché (${f.lots.length})`,f.lots.length?`${nbSIE} lot(s) dans le métier de SIE · ${nbRet} coché(s). Cochez les lots visés ; la décision porte sur cette sélection.`:'','',liste);
}
function pfDecisionCarte(id,f){
 const ret=f.lots.filter(l=>l.retenu).map(l=>l.numero),d=f.decision||'';
 const users=(sieSettings.users||[]).map(u=>[u.first,u.last].filter(Boolean).join(' ')).filter(Boolean);
 const ed=state.pfDecisionEdit;
 const resume=d?`<div class="pf-dec-res ${d==='GO'?'go':'nogo'}"><b>${esc(d)}</b>${d==='GO'&&f.decisionLots&&f.decisionLots.length?' sur '+esc(f.decisionLots.join(', ')):''}${f.decisionMotif?' — '+esc(f.decisionMotif):''}<div class="pf-sub muted">Décidé${f.decisionPar?' par '+esc(f.decisionPar):''}${f.decisionDate?' le '+esc(f.decisionDate):''}${f.decisionNote?' · « '+esc(f.decisionNote)+' »':''}</div></div>`:'<p class="muted">En attente : la direction décide après lecture de la fiche.</p>';
 const form=ed?`<div class="pf-dec-form">
   <div class="pf-dec-titre">${ed==='GO'?`GO sur ${ret.length?esc(ret.join(', ')):'<span class="pf-warn">aucun lot coché</span>'}`:'NO GO'}</div>
   ${ed==='NO GO'?`<label class="pf-f"><span>Motif (obligatoire)</span><select class="field" id="pf-dec-motif"><option value="">— Choisir —</option>${PF_MOTIFS_NOGO.map(m=>`<option ${f.decisionMotif===m?'selected':''}>${m}</option>`).join('')}</select></label>`:''}
   <label class="pf-f"><span>Décidé par</span><input class="field" id="pf-dec-par" list="pf-dec-users" value="${pfAttr(f.decisionPar||sieSettings.dernierDecideur||'')}" placeholder="Nom"><datalist id="pf-dec-users">${users.map(u=>`<option value="${pfAttr(u)}">`).join('')}</datalist></label>
   <label class="pf-f"><span>Commentaire</span><input class="field" id="pf-dec-note" value="" placeholder="Conditions, points à vérifier…"></label>
   <div class="pf-edit-actions"><button class="btn sm" onclick="state.pfDecisionEdit='';render()">Annuler</button><button class="btn sm ${ed==='GO'?'primary':'danger'}" onclick="pfDecisionValider('${ed}')">Enregistrer la décision</button></div></div>`:'';
 return `<section class="card pf-card pf-decision ${d==='GO'?'go':d==='NO GO'?'nogo':''}"><div class="card-body"><div style="flex:1"><h3>Décision de la direction</h3>${resume}</div>
  <div class="pf-seg lg">${[['GO','GO — répondre'],['NO GO','NO GO']].map(([x,l])=>`<button class="${d===x?'on':''} ${x==='GO'?'g':'r'}" onclick="state.pfDecisionEdit='${x}';render()">${l}</button>`).join('')}${d?`<button onclick="pfDecisionValider('')">Remettre en attente</button>`:''}</div></div>${form}
  ${(f.decisions||[]).length>1?`<details class="pf-hist"><summary>Historique des décisions (${f.decisions.length})</summary>${f.decisions.slice().reverse().map(x=>`<div class="pf-sub">${esc(x.date)} — <b>${esc(x.decision||'En attente')}</b>${x.lots&&x.lots.length?' ('+esc(x.lots.join(', '))+')':''}${x.motif?' · '+esc(x.motif):''}${x.par?' · '+esc(x.par):''}${x.note?' · « '+esc(x.note)+' »':''}</div>`).join('')}</details>`:''}</section>`;
}
// Aide à la décision : faits tirés de l'analyse et des paramètres de SIE, sans IA ni recommandation automatique
function pfAideDecision(id,f){
 const an=(sieAnalyses[id]||{}).analyse;if(!an)return '';
 const fi=an.fiche||{},al=an.alertes||[],cl=an.clauses||[],lignes=[];
 const L=(etat,titre,texte,src)=>lignes.push({etat,titre,texte,src});
 const code=l=>String(l.code||String(l.numero||'').replace(/^\D+/,'')).replace(/^0+(?=\d)/,'');
 // 1. délai
 const dl=fi.date_limite||{};
 if(dl.iso){const d=new Date(dl.iso),j=Math.ceil((d-new Date())/864e5);let ouvres=0;for(let t=new Date(),k=0;t<d&&k<400;k++){t.setDate(t.getDate()+1);if(t.getDay()%6)ouvres++}
  L(j<0?'gris':ouvres<7?'rouge':ouvres<15?'orange':'vert','Délai de réponse',j<0?`Remise passée (${esc(dl.valeur)}).`:`${ouvres} jour(s) ouvré(s) jusqu’au ${esc(dl.valeur)}.`,dl)}
 else L('orange','Délai de réponse','Date limite non trouvée : la compléter dans l’analyse.');
 // 2. visite
 const vi=fi.visite||{};
 if(vi.statut==='extrait'&&vi.valeur==='oui')L(f.responsable?'vert':'orange','Visite obligatoire',`${vi.creneaux&&vi.creneaux.length?'Créneaux : '+esc(vi.creneaux.join(' ; '))+'. ':''}${f.responsable?'Responsable SIE : '+esc(f.responsable)+'.':'Aucun responsable SIE désigné.'}`,vi);
 // 3. lots
 const sie=f.lots.filter(l=>pfEstLotSIE(l.intitule)),ret=f.lots.filter(l=>l.retenu);
 if(f.lots.length)L(sie.length?'vert':'rouge','Lots dans le métier de SIE',sie.length?esc(sie.map(l=>l.numero+' ('+l.intitule+')').join(' ; ')):'Aucun intitulé de lot ne correspond au métier de SIE.');
 // 4. capacité financière
 const caAl=al.find(x=>x.seuils);
 if(caAl){const vises=(ret.length?ret:sie).map(code).filter(c=>caAl.seuils[c]);
  const exige=vises.length?(caAl.cumul?vises.reduce((a,c)=>a+caAl.seuils[c],0):Math.max(...vises.map(c=>caAl.seuils[c]))):0;
  const cas=((sieSettings.entreprise||{}).ca||[]).filter(x=>x>0),w=caAl.ponderation;
  const ref=!cas.length?null:(w&&cas.length>=3?cas.slice(0,3).reduce((a,c,i)=>a+c*w[i]/100,0):caAl.pondere?cas.reduce((a,b)=>a+b,0)/cas.length:cas[0]);
  const m=n=>Math.round(n).toLocaleString('fr-FR')+' € HT';
  if(!vises.length)L('orange','Capacité financière','Seuils de CA par lot dans le RC : cocher les lots visés pour comparer.',caAl);
  else if(ref==null)L('orange','Capacité financière',`Exigé : ${m(exige)} (${vises.length>1&&caAl.cumul?'cumul des lots '+vises.join(', '):'lot '+vises.join(', ')}). Renseigner le CA de SIE dans Paramètres › Entreprise.`,caAl);
  else L(ref>=exige?'vert':'rouge','Capacité financière',`CA de référence ${m(ref)}${w&&cas.length>=3?' (pondéré '+w.join('/')+')':''} ${ref>=exige?'≥':'<'} exigé ${m(exige)} (${vises.length>1&&caAl.cumul?'cumul des lots '+vises.join(', '):'lot '+vises.join(', ')})${ref<exige?' : candidature rejetée en dessous du seuil.':'.'}`,caAl);
 }
 // 5. qualifications
 const qp=((fi.pieces_exigees||{}).valeur||[]).filter(p=>/qualif|certificat/i.test(p.piece));const qa=al.filter(x=>/^Qualification exigée/.test(x.titre));
 if(qp.length||qa.length){const mine=String((sieSettings.entreprise||{}).qualifications||'').trim();
  L(mine?'orange':'orange','Qualifications exigées',`${qa.map(x=>esc(x.detail||x.titre)).join(' ; ')||'Le RC demande des qualifications professionnelles.'} ${mine?'À comparer avec celles de SIE : '+esc(mine.split('\n').join(', '))+'.':'Renseigner les qualifications de SIE dans Paramètres › Entreprise.'}`,qa[0]||qp[0])}
 // 6. critères
 const cr=(fi.criteres||{}).valeur||[];const prix=cr.find(c=>/prix/i.test(c.libelle));
 if(cr.length)L('info','Critères de jugement',cr.map(c=>`${esc(c.libelle)} ${c.poids}${c.unite==='%'?' %':' pts'}`).join(' · ')+(prix?` — le prix pèse ${prix.poids}${prix.unite==='%'?' %':' pts'}.`:''),fi.criteres);
 // 7. clauses
 const v=k=>(cl.find(x=>x.cle===k)||{}).valeur;const pen=v('penalites_retard'),plaf=v('plafond_penalites'),ret_g=v('retenue_garantie'),av=v('avance');
 if(cl.length)L(plaf==='Non plafonnées'||av==='Aucune'?'orange':'info','Clauses financières',[pen&&'pénalités '+pen,plaf&&'plafond '+plaf,ret_g&&'retenue '+ret_g,av&&'avance '+av].filter(Boolean).map(esc).join(' · ')||'Voir l’onglet Clauses du CCAP.');
 // 8. alertes bloquantes
 const bloq=(sieAnalyses[id].alertes||[]).filter(x=>x.statut==='Bloquant');
 if(bloq.length)L('rouge','Alertes bloquantes',bloq.map(x=>esc(x.titre)).join(' ; '));
 const ico={vert:'✓',orange:'!',rouge:'✕',info:'i',gris:'–'};
 const n=k=>lignes.filter(x=>x.etat===k).length;
 return pfCarte('Éléments pour décider',`${n('rouge')} écart(s) · ${n('orange')} à vérifier · ${n('vert')} conforme(s). Constats tirés du DCE et des paramètres de SIE : la fiche informe, la direction décide.`,'',
  `<div class="card-body pf-aide">${lignes.map(x=>`<div class="pf-aide-l ${x.etat}" title="${{vert:'Conforme',orange:'À vérifier',rouge:'Écart',info:'Information',gris:'—'}[x.etat]}"><span>${ico[x.etat]}</span><div><b>${x.titre}</b><div class="pf-sub">${x.texte} ${x.src&&x.src.source?sieSrc(x.src):''}</div></div></div>`).join('')}</div>`);
}
// Fiche imprimable / PDF : informations de l'analyse (avec leur source), lots, aide à la décision et décision tracée
fichePrint=function(){
 const id=sieCurrentId(),c=dceCase(),f=ficheData(),an=(sieAnalyses[id]||{}).analyse;
 if(an)pfSyncFiche(id);
 const fi=(an&&an.fiche)||{};
 const val=k=>{const x=fi[k]||{};if(x.statut!=='extrait')return ['À vérifier',''];let v=x.valeur;if(k==='visite')v=(v==='oui'?'Obligatoire':'Non obligatoire')+(x.creneaux&&x.creneaux.length?' — '+x.creneaux.join(' ; '):'');
  return [v,(x.verifie?'Vérifié · ':'')+(x.saisie?'saisi':x.source?String(x.source).split('/').pop()+(x.page?' p. '+x.page:''):'')]};
 const sec=(t,rows)=>`<h2>${t}</h2><table>${rows.map(([l,v,src])=>`<tr><th>${esc(l)}</th><td>${esc(v||'À vérifier')}${src?`<span class="src">${esc(src)}</span>`:''}</td></tr>`).join('')}</table>`;
 const lignes=(arr)=>arr.map(([k,l])=>{const [v,src]=val(k);return [l,v,src]});
 const aide=document.createElement('div');aide.innerHTML=pfAideDecision(id,f)||'';
 const aideTxt=[...aide.querySelectorAll('.pf-aide-l')].map(x=>{const t=x.cloneNode(true);t.querySelectorAll('.sourcechip,.pf-src').forEach(z=>z.remove());const e={vert:'Conforme',orange:'À vérifier',rouge:'Écart',info:'Info',gris:'—'}[x.className.split(' ')[1]]||'';return [t.querySelector('b').innerText,e,t.querySelector('.pf-sub').innerText.trim()]});
 const html=`<!doctype html><html lang="fr"><head><meta charset="utf-8"><title>Fiche de renseignement SIE — ${esc(c.id)}</title><style>
 @page{size:A4;margin:14mm}*{box-sizing:border-box}body{font:11.5px Arial,sans-serif;color:#17263a;max-width:900px;margin:24px auto;padding:0 20px}h1{font-size:19px;margin:0 0 4px}h2{font-size:13px;margin:18px 0 6px;padding-bottom:4px;border-bottom:2px solid #1f4e8c;color:#1f4e8c;text-transform:uppercase;letter-spacing:.04em}
 table{width:100%;border-collapse:collapse}th,td{border:1px solid #d6dde8;padding:6px 8px;text-align:left;vertical-align:top}th{width:32%;background:#f4f6fa;font-weight:600}.src{display:block;color:#7a8597;font-size:10px;margin-top:2px}
 .sub{color:#5b6676;margin:0 0 10px}.toolbar{margin-bottom:14px;display:flex;gap:8px}.toolbar button{padding:7px 12px;border:1px solid #b9c6da;border-radius:6px;background:#fff;cursor:pointer}
 .Écart{color:#b42318;font-weight:700}.Conforme{color:#1c7c45;font-weight:700}.À.vérifier{color:#9a6700}.dec{font-size:15px;font-weight:700}.go{color:#1c7c45}.nogo{color:#b42318}
 @media print{.toolbar{display:none}body{margin:0;max-width:none}}</style></head><body>
 <div class="toolbar"><button onclick="window.print()">Imprimer / Enregistrer en PDF</button><button onclick="window.close()">Fermer</button></div>
 <h1>FICHE DE RENSEIGNEMENT — ${esc(c.id)}</h1><p class="sub">${esc(c.name||'')} · éditée le ${new Date().toLocaleString('fr-FR',{dateStyle:'short',timeStyle:'short'})} · informations issues de l’analyse du DCE (pièce et page indiquées)</p>
 ${sec('1. Identification',lignes([['reference','Consultation n°'],['objet','Objet du marché'],['procedure','Procédure'],['lieu','Lieu d’exécution']]))}
 ${sec('2. Acteurs',lignes([['acheteur','Acheteur'],['moa','Maître d’ouvrage'],['moe','Maître d’œuvre'],['architecte','Architecte'],['sps','Coordonnateur SPS'],['ssi','Coordonnateur SSI']]))}
 ${sec('3. Dates et visite',[...lignes([['date_limite','Date et heure limites de remise'],['date_limite_questions','Date limite des questions'],['delai_execution','Délai d’exécution'],['visite','Visite']]),['Responsable SIE de la visite',f.responsable||'À désigner','']])}
 <h2>4. Lots</h2><table><thead><tr><th style="width:12%">Lot</th><th style="width:auto">Intitulé</th><th style="width:14%">Métier SIE</th><th style="width:12%">Visé</th></tr></thead><tbody>${(f.lots||[]).map(l=>`<tr><td>${esc(l.numero)}</td><td>${esc(l.intitule)}</td><td>${pfEstLotSIE(l.intitule)?'Oui':''}</td><td>${l.retenu?'<b>Oui</b>':''}</td></tr>`).join('')||'<tr><td colspan="4">Aucun lot identifié</td></tr>'}</tbody></table>
 ${pfLotsPourFiche(f).map(l=>{const lc=l.code||String(l.numero||'').replace(/^\D+/,'').replace(/^0+(?=\d)/,'');const r=(pfIALect[id+'|fiche_lot|'+lc]||{}).resultat,q=((pfIALect[id+'|qr_lot|'+lc]||{}).resultat||{}).qr||[];if(!r&&!q.length)return '';
  const rows=r?PF_FICHE_IA.map(([k,t,n])=>{const arr=(r[k]||[]).slice(0,n);return arr.length?`<tr><th>${t}</th><td>${arr.map(x=>esc(x.texte)+((x.sources||[])[0]?`<span class="src">${esc(String(x.sources[0].source).split('/').pop())} p. ${x.sources[0].page}</span>`:'')).join('<br>')}</td></tr>`:''}).join(''):'';
  const qq=q.filter(x=>x.impact&&x.impact!=='aucun').slice(0,8);
  return `<h2>Ce que demande le ${esc(l.numero)} (lecture IA du CCTP)</h2><table>${rows}${qq.length?`<tr><th>Q/R qui changent l’offre</th><td>${qq.map(x=>'n°'+esc(x.num||'')+' ('+esc(x.impact)+') '+esc(x.texte)).join('<br>')}</td></tr>`:''}</table>`}).join('')}
 <h2>5. Éléments pour décider</h2><table>${aideTxt.map(([t,e,d])=>`<tr><th>${esc(t)}</th><td><span class="${esc(e)}">${esc(e)}</span> ${esc(d)}</td></tr>`).join('')||'<tr><td>Analyse du DCE non disponible.</td></tr>'}</table>
 <h2>6. Décision de la direction</h2><table><tr><th>Décision</th><td class="dec ${f.decision==='GO'?'go':f.decision?'nogo':''}">${esc(f.decision||'En attente')}${f.decision==='GO'&&(f.decisionLots||[]).length?' — '+esc(f.decisionLots.join(', ')):''}</td></tr>
 ${f.decisionMotif?`<tr><th>Motif</th><td>${esc(f.decisionMotif)}</td></tr>`:''}<tr><th>Décidé par / le</th><td>${esc(f.decisionPar||'—')} ${f.decisionDate?'· '+esc(f.decisionDate):''}</td></tr>${f.decisionNote?`<tr><th>Commentaire de décision</th><td>${esc(f.decisionNote)}</td></tr>`:''}<tr><th>Observations de la direction</th><td>${esc(f.commentaire||'—')}</td></tr></table>
 </body></html>`;
 const w=window.open('','_blank');if(!w){alert('Autorisez les fenêtres contextuelles pour ouvrir la fiche imprimable.');return}
 w.document.open();w.document.write(html);w.document.close();w.focus();
};
// Ce que demande le lot : lecture IA du CCTP et des Q/R, pour que le décideur se fasse une idée (sans avis GO / NO GO)
const PF_FICHE_IA=[['perimetre','Périmètre',4],['equipements','Principaux équipements',6],['marques_imposees','Marques et références',5],['points_attention','Points d’attention',6]];
function pfLotsPourFiche(f){const r=f.lots.filter(l=>l.retenu);return r.length?r:f.lots.filter(l=>pfEstLotSIE(l.intitule))}
function pfFicheLot(id,f){
 const lots=pfLotsPourFiche(f);if(!lots.length)return '';
 pfIACharger(id);
 return lots.map(l=>{const lc=l.code||String(l.numero||'').replace(/^\D+/,'').replace(/^0+(?=\d)/,'');
  const r=pfIALect[id+'|fiche_lot|'+lc]||{},q=pfIALect[id+'|qr_lot|'+lc]||{};
  const corps=r.resultat?PF_FICHE_IA.map(([k,t,n])=>{const arr=(r.resultat[k]||[]).slice(0,n);return arr.length?`<h4 class="pf-h4">${t}</h4>${arr.map(x=>`<div class="pf-regle">${esc(x.texte)}${x.alerte||x.a_verifier?' <span class="badge red">à vérifier</span>':''} ${(x.sources||[]).slice(0,1).map(z=>sieSrc({source:z.source,page:z.page})).join('')}</div>`).join('')}`:''}).join('')
   :`<div class="pf-ia-tete"><span class="muted">Le CCTP du lot n’a pas encore été lu.</span><button class="btn sm primary" ${r.encours?'disabled':''} onclick="pfIALire('fiche_lot','${lc}')">${r.encours?'<span class="pf-spin"></span> Lecture…':'✦ Lire le CCTP avec l’IA'}</button></div>${r.erreur?`<div class="pf-warn">${esc(r.erreur)}</div>`:''}`;
  const qrs=((q.resultat||{}).qr||[]).filter(x=>x.impact&&x.impact!=='aucun');
  const qrBloc=q.resultat?(qrs.length?`<h4 class="pf-h4">Questions-réponses qui changent l’offre</h4>${qrs.slice(0,8).map(x=>`<div class="pf-regle"><b>Q/R n°${esc(x.num||'')}</b> <span class="badge ${x.impact==='chiffrage'?'amber':'blue'}">${esc(x.impact)}</span> ${esc(x.texte)}</div>`).join('')}`:'')
   :`<div class="pf-ia-tete" style="margin-top:10px"><span class="muted">Questions-réponses du lot non résumées.</span><button class="btn sm" ${q.encours?'disabled':''} onclick="pfIALire('qr_lot','${lc}')">${q.encours?'<span class="pf-spin"></span> Lecture…':'✦ Résumer les Q/R'}</button></div>`;
  return pfCarte(`Ce que demande le ${esc(l.numero)}${l.intitule?' — '+esc(l.intitule):''}`,'Lu par l’IA dans le CCTP et les questions-réponses du lot, chaque ligne renvoie à sa page. Détail complet dans Analyse du DCE › Lot retenu.','',`<div class="card-body"><div class="pf-ia-bloc" style="margin-top:0"><span class="pf-ia-marque">✦ IA</span>${corps}${qrBloc}</div></div>`);
 }).join('');
}
function pfDecisionValider(d){
 const f=ficheData(),ret=f.lots.filter(l=>l.retenu).map(l=>l.numero);
 const motif=d==='NO GO'?(document.getElementById('pf-dec-motif')||{}).value:'';
 const par=((document.getElementById('pf-dec-par')||{}).value||'').trim(),note=((document.getElementById('pf-dec-note')||{}).value||'').trim();
 if(d==='GO'&&f.lots.length&&!ret.length){alert('Cochez d’abord le ou les lots auxquels SIE répond.');return}
 if(d==='NO GO'&&!motif){alert('Indiquez le motif du NO GO.');return}
 if(d&&!par){alert('Indiquez qui prend la décision.');return}
 const date=new Date().toLocaleString('fr-FR',{dateStyle:'short',timeStyle:'short'});
 Object.assign(f,{decision:d,decisionLots:d==='GO'?ret:[],decisionMotif:motif,decisionPar:par,decisionNote:note,decisionDate:d?date:''});
 (f.decisions=f.decisions||[]).push({decision:d,lots:d==='GO'?ret:[],motif,par,note,date});
 if(par)sieSettings.dernierDecideur=par;
 state.pfDecisionEdit='';sieQueueSave();if(typeof sieSettingsPersist==='function')sieSettingsPersist();render();
}
function pfDecider(d){const f=ficheData();if(d!=='GO'&&f.lots.some(l=>l.retenu)&&!confirm('Les lots cochés seront décochés. Continuer ?'))return;f.decision=d;if(d!=='GO')f.lots.forEach(l=>l.retenu=false);f.decisionDate=d?new Date().toLocaleDateString('fr-FR'):'';sieQueueSave();render()}
function pfFicheV2(){
 const id=sieCurrentId(),f=ficheData(),a=sieAnalyses[id];
 if(!a){sieAnalyses[id]={chargement:true};sieLoadAnalyse(id).then(()=>{pfSyncFiche(id);if(state.view==='fiche')render()})}
 else pfSyncFiche(id);
 const go=f.decision==='GO',nb=PF_FICHE_CHAMPS.filter(k=>String(f[k]||'').trim()).length;
 const vis=(sieSettings.visitors||[]).filter(v=>v.status!=='Inactif');
 const actions=`${a&&a.fiche_interface?`<button class="btn" onclick="go('analyse')">Vérifier dans l’analyse →</button>`:''}<button class="btn primary" onclick="fichePrint()">📄 Imprimer / PDF</button>`;
 const decision=pfAideDecision(id,f)+pfFicheLot(id,f)+pfDecisionCarte(id,f);
 const lots=pfLotsCarte(id,f);
 return pfTete('Fiche de renseignement & GO / NO GO','Fiche selon le modèle SIE. Les informations viennent de l’analyse du DCE, où elles se vérifient et se corrigent ; ici on décide.',actions)
 +decision
 +`<div class="pf-split eq"><div>`
 +pfCarte('Identification','','',`<div class="card-body pf-grid1">${pfFicheLu('reference','Consultation n°')}${pfFicheLu('objet','Objet du marché')}${pfFicheLu('lieu','Lieu d’exécution')}${pfFicheLu('procedure','Procédure')}</div>`)
 +pfCarte('Acteurs du projet','','',`<div class="card-body pf-grid1">${pfFicheLu('acheteur','Acheteur')}${pfFicheLu('moa','Maître d’ouvrage')}${pfFicheLu('moe','Maître d’œuvre')}${pfFicheLu('architecte','Architecte')}${pfFicheLu('sps','Coordonnateur SPS')}${pfFicheLu('ssi','Coordonnateur SSI')}</div>`)
 +`</div><div>`
 +pfCarte('Dates','','',`<div class="card-body pf-grid1">${pfFicheLu('date_limite','Date et heure limites de remise')}${pfFicheLu('date_limite_questions','Date limite des questions')}${pfFicheLu('delai_execution','Délai d’exécution')}</div>`)
 +pfCarte('Visite de site','','',`<div class="card-body pf-grid1">${pfFicheLu('visite','Visite')}${pfFicheChamp('responsable','Responsable SIE de la visite',{liste:'pf-visiteurs'})}<datalist id="pf-visiteurs">${vis.map(v=>`<option value="${pfAttr(v.name)}">`).join('')}</datalist></div>`)
 +`</div></div>`
 +lots
 +pfCarte('Commentaires de la direction','','',`<div class="card-body">${pfFicheChamp('commentaire','Observations, conditions de la décision, points à vérifier',{zone:3,large:true})}</div>`);
}

// ---------------------------------------------------------------------------------------------- métrés
const PF_COLS=[['designation','Désignation',/d[ée]signation|libell|description|article|ouvrage/i],['unite','Unité',/^u(nit[ée])?$|unit[ée]/i],['quantite','Quantité',/qt|quantit/i],['reference','Référence / code',/r[ée]f|code|^n[°o]|^poste|^art/i]];
function pfMetresAuto(p){
 const rows=p.sheets[p.active].rows||[];let best=0,score=-1;
 rows.slice(0,25).forEach((r,i)=>{const s=PF_COLS.filter(([,,re])=>r.some(c=>re.test(String(c).trim()))).length;if(s>score){score=s;best=i}});
 p.headers=best;const h=rows[best]||[];
 for(const [k,,re] of PF_COLS){const j=h.findIndex(c=>re.test(String(c).trim()));if(j>=0)p.columns[k]=j}
}
const pfMetresFileOrig=metresFile;
metresFile=async function(input){await pfMetresFileOrig(input);if(metresPending){pfMetresAuto(metresPending);render()}input.value=''};
function pfMetresFeuille(i){metresSetSheet(i);pfMetresAuto(metresPending);render()}
function pfMetresSupprimer(i){const l=metresStore[sieCurrentId()]||[];if(!l[i]||!confirm('Supprimer l’import « '+l[i].fileName+' » ?'))return;l.splice(i,1);sieQueueSave();render()}
let pfMetresVoir=-1;
function pfTransferer(i){const c=window.confirm;let ok=false;window.confirm=m=>ok=c(m);try{sieApplyMetres(i)}finally{window.confirm=c}if(ok){pfOnglets.metres='chiffrage';render()}}
function pfMetresV2(){
 const id=sieCurrentId(),saved=metresStore[id]||[],p=metresPending&&metresPending.caseId===id?metresPending:null;
 let apercu='';
 if(p){
  const rows=p.sheets[p.active].rows||[],ncol=Math.min(40,Math.max(4,...rows.slice(0,60).map(r=>r.length)));
  const h=rows[p.headers]||[];
  const opt=k=>Array.from({length:ncol},(_,j)=>`<option value="${j}" ${p.columns[k]===j?'selected':''}>${String.fromCharCode(65+(j%26))}${j>=26?Math.floor(j/26):''}${h[j]?' — '+esc(String(h[j]).slice(0,30)):''}</option>`).join('');
  const lignes=metresRows();const valides=lignes.filter(r=>pfNum(r.quantite)!=null&&r.designation.trim()).length;
  apercu=pfCarte(`Aperçu : ${esc(p.fileName)}`,`${lignes.length} ligne(s) lue(s), ${valides} avec désignation et quantité valides. Vérifiez la correspondance des colonnes.`,`<button class="btn" onclick="metresPending=null;render()">Annuler</button><button class="btn primary" onclick="metresSave();sieQueueSave()">✓ Enregistrer les métrés</button>`,
   `<div class="card-body"><div class="pf-grid4">${p.sheets.length>1?`<label class="pf-f"><span>Feuille</span><select class="field" onchange="pfMetresFeuille(this.value)">${p.sheets.map((s,i)=>`<option value="${i}" ${p.active===i?'selected':''}>${esc(s.name)}</option>`).join('')}</select></label>`:''}<label class="pf-f"><span>Ligne d’en-tête</span><select class="field" onchange="metresPending.headers=Number(this.value);render()">${rows.slice(0,25).map((r,i)=>`<option value="${i}" ${p.headers===i?'selected':''}>Ligne ${i+1} — ${esc(r.filter(Boolean).slice(0,3).join(' · ').slice(0,40))}</option>`).join('')}</select></label><label class="pf-f"><span>Lot concerné</span><input class="field" value="${pfAttr(p.lot)}" placeholder="ex. Lot 3" oninput="metresSetLot(this.value)"></label></div>
   <div class="pf-grid4">${PF_COLS.map(([k,l])=>`<label class="pf-f"><span>${l}</span><select class="field" onchange="metresSetCol('${k}',Number(this.value));render()">${opt(k)}</select></label>`).join('')}</div></div>
   <div class="table-wrap pf-scroll"><table class="pf-table"><thead><tr><th>Réf.</th><th>Désignation</th><th>U</th><th class="right">Qté</th></tr></thead><tbody>${lignes.slice(0,40).map(r=>`<tr class="${pfNum(r.quantite)==null||!r.designation.trim()?'pf-ko':''}"><td>${esc(r.reference)}</td><td>${esc(r.designation)}</td><td>${esc(r.unite)}</td><td class="right">${esc(r.quantite)}</td></tr>`).join('')}</tbody></table></div>${lignes.length>40?`<p class="pf-note">… et ${lignes.length-40} autres lignes.</p>`:''}`);
 }
 const liste=saved.length?pfCarte(`Métrés enregistrés (${saved.length})`,'Transférez les quantités vérifiées vers le chiffrage : les postes de même code sont mis à jour, les prix déjà saisis sont conservés.','',`<div class="card-body">${saved.map((x,i)=>{const ok=x.rows.filter(r=>pfNum(r.quantite)!=null&&String(r.designation||'').trim()).length;return `<div class="pf-import"><div><b>${esc(x.fileName)}</b><div class="pf-sub muted">${esc(x.lot||'Lot à affecter')} · feuille ${esc(x.sheet||'')} · ${x.rows.length} ligne(s), ${ok} exploitable(s) · ${esc(x.importedAt||'')}</div></div><div class="pf-actions"><button class="btn sm" onclick="pfMetresVoir=${pfMetresVoir===i?-1:i};render()">${pfMetresVoir===i?'Masquer':'Voir'}</button><button class="btn sm primary" onclick="pfTransferer(${i})">→ Chiffrage</button><button class="btn sm ghost" onclick="pfMetresSupprimer(${i})">✕</button></div></div>${pfMetresVoir===i?`<div class="table-wrap pf-scroll"><table class="pf-table"><thead><tr><th>Réf.</th><th>Désignation</th><th>U</th><th class="right">Qté</th></tr></thead><tbody>${x.rows.map(r=>`<tr><td>${esc(r.reference)}</td><td>${esc(r.designation)}</td><td>${esc(r.unite)}</td><td class="right">${esc(r.quantite)}</td></tr>`).join('')}</tbody></table></div>`:''}`}).join('')}</div>`):'';
 const onglet=pfOnglets.metres||(state.lines.length?'chiffrage':'metres');
 const tabs=`<div class="pf-tabs">${[['chiffrage',`Chiffrage <b class="pf-count-b">${state.lines.length}</b>`],['metres',`Métrés <b class="pf-count-b">${saved.length}</b>`]].map(([k,l])=>`<button class="${onglet===k?'on':''}" onclick="pfOnglets.metres='${k}';render()">${l}</button>`).join('')}</div>`;
 const tete=pfTete('Chiffrage & métrés','Importez les quantités de SIE (Excel ou CSV), puis chiffrez chaque poste. Le chiffrage alimente les demandes de prix et la DPGF de l’acheteur.',`<button class="btn" onclick="go('dpgf')">DPGF de l’acheteur →</button>`);
 if(onglet==='chiffrage')return tete+tabs+pfChiffrageInterne();
 return tete+tabs
 +pfCarte('Importer un fichier de métrés','Formats : .xlsx, .xlsm, .csv. Les colonnes sont reconnues automatiquement et restent modifiables.','',`<div class="card-body"><label class="pf-drop"><input type="file" accept=".xlsx,.xlsm,.csv" onchange="metresFile(this)"><b>⇧ Choisir un fichier</b><span>ou glissez-le ici</span></label></div>`)
 +apercu+liste+(!p&&!saved.length?`<p class="pf-note">Astuce : une ligne par ouvrage, avec au minimum une désignation et une quantité. Les colonnes Unité et Référence améliorent le rapprochement avec la DPGF de l’acheteur.</p>`:'');
}

// ---------------------------------------------------------------------------------------------- prix fournisseurs
let pfPrixOnglet='demandes',pfDemande={fournisseur:'',lignes:new Set(),q:''};
const pfFournisseurs=()=>(sieSettings.suppliers||[]).filter(s=>s.status!=='Inactif');
function pfFournisseurMail(s){const c=(s.contacts||[]).find(x=>x.email);return c?c.email:(s.email||'')}
function pfAjoutRapideFournisseur(){
 const nom=prompt('Nom du fournisseur :');if(!nom||!nom.trim())return;const mail=prompt('E-mail du contact (facultatif) :')||'';
 const o={id:sieSettingsId(),name:nom.trim(),specialties:'',status:'Actif',contacts:mail.trim()?[{id:sieSettingsId(),name:'',role:'',email:mail.trim(),phone:''}]:[]};
 sieSettings.suppliers.push(o);sieSettingsPersist();sieQueueSave();pfDemande.fournisseur=o.id;render();
}
function pfLigneDemande(i,on){on?pfDemande.lignes.add(i):pfDemande.lignes.delete(i);const el=document.getElementById('pf-dem-n');if(el)el.textContent=pfDemande.lignes.size}
function pfToutesLignes(on){const q=pfDemande.q.toLowerCase();state.lines.forEach((l,i)=>{if(!q||(l.id+' '+l.name).toLowerCase().includes(q))on?pfDemande.lignes.add(i):pfDemande.lignes.delete(i)});render()}
function pfCreerDemande(){
 const s=(sieSettings.suppliers||[]).find(x=>x.id===pfDemande.fournisseur);if(!s){alert('Choisissez un fournisseur.');return}
 const lignes=[...pfDemande.lignes].sort((a,b)=>a-b).map(i=>state.lines[i]).filter(Boolean);if(!lignes.length){alert('Cochez au moins un poste.');return}
 const r={id:'DP-'+Date.now(),consultation:sieCurrentId(),supplier:{id:s.id,name:s.name,mail:pfFournisseurMail(s),category:s.specialties||''},created:new Date().toLocaleDateString('fr-FR'),
  deadline:document.getElementById('pf-dem-date')?.value||'',notes:document.getElementById('pf-dem-notes')?.value.trim()||'',lines:lignes.map(l=>({ref:l.id,name:l.name,qty:l.qty,unit:l.unit})),ranges:[],cctp:'',status:'Brouillon'};
 sieRequests.push(r);pfDemande.lignes=new Set();sieQueueSave();render();toast('Demande préparée pour '+s.name+'.');sieOpenEmail(sieRequests.length-1);
}
function pfDemandeStatut(i,v){const r=sieRequests[i];if(r){r.status=v;sieQueueSave();render()}}
function pfSupprimerDemande(i){if(confirm('Supprimer cette demande de prix ?')){sieRequests.splice(i,1);sieQueueSave();render()}}
function pfMoinsCher(){let n=0;state.lines.forEach(l=>{const o=sieOffers.filter(o=>o.prices[l.id]!==undefined).sort((a,b)=>a.prices[l.id]-b.prices[l.id])[0];if(o){sieSelected[l.id]=o.id;n++}});sieQueueSave();render();toast(n+' poste(s) : offre la moins chère présélectionnée. Vérifiez conformité et délais.')}
function pfAjouterDevis(){
 const f=document.getElementById('pf-dev-f')?.value,fam=document.getElementById('pf-dev-fam')?.value.trim();
 const s=(sieSettings.suppliers||[]).find(x=>x.id===f);if(!s){alert('Choisissez le fournisseur du devis.');return}
 sieOffers.push({id:'OFF-'+Date.now(),supplier:s.name,family:fam||'Devis',fileName:document.getElementById('pf-dev-file')?.files[0]?.name||'',received:new Date().toLocaleDateString('fr-FR'),prices:{}});
 sieQueueSave();render();
}
function pfPrixDevis(id,ref,v){sieOfferPrice(id,ref,v);sieQueueSave()}
function pfRetirerDevis(id){if(!confirm('Retirer ce devis et ses prix ?'))return;sieOffers=sieOffers.filter(x=>x.id!==id);Object.keys(sieSelected).forEach(k=>{if(sieSelected[k]===id)delete sieSelected[k]});sieQueueSave();render()}
function pfAppliquerPrix(){
 let n=0;state.lines.forEach(l=>{const o=sieOffers.find(x=>x.id===sieSelected[l.id]);if(o&&o.prices[l.id]!==undefined){l.price=o.prices[l.id];l.sieSupplier=o.supplier;n++}});
 if(!n){alert('Aucun prix retenu à appliquer.');return}
 if(!confirm(n+' prix unitaire(s) vont être reportés dans le chiffrage. Confirmez que les devis ont été vérifiés (conformité, délais, conditions).'))return;
 sieQueueSave();render();toast(n+' prix reportés dans le chiffrage.');
}
function pfFournisseursV2(){
 const lignes=state.lines;
 const tete=pfTete('Prix fournisseurs','Demandez des prix pour les postes du chiffrage, puis comparez les devis reçus et retenez une offre par poste.');
 if(!lignes.length)return tete+pfCarte('Aucun poste à chiffrer','','',pfVide('Les demandes de prix partent des postes du chiffrage. Importez d’abord les métrés.',`<button class="btn primary" onclick="pfOnglets.metres='metres';go('metres')">Importer les métrés →</button> <button class="btn" onclick="pfOnglets.metres='chiffrage';go('metres')">Saisir des postes</button>`));
 const tabs=`<div class="pf-tabs">${[['demandes',`Demandes de prix <b class="pf-count-b">${sieRequests.filter(r=>r.consultation===sieCurrentId()).length}</b>`],['devis',`Devis reçus & comparatif <b class="pf-count-b">${sieOffers.length}</b>`]].map(([k,l])=>`<button class="${pfPrixOnglet===k?'on':''}" onclick="pfPrixOnglet='${k}';render()">${l}</button>`).join('')}</div>`;
 const fs=pfFournisseurs();
 let corps='';
 if(pfPrixOnglet==='demandes'){
  const q=pfDemande.q.toLowerCase();
  const demandes=sieRequests.map((r,i)=>({r,i})).filter(({r})=>r.consultation===sieCurrentId());
  corps=pfCarte('Nouvelle demande de prix','Choisissez le fournisseur, cochez les postes concernés : l’outil prépare l’e-mail et le tableau de quantités. Aucun envoi automatique.','',`<div class="card-body">
   <div class="pf-grid3"><label class="pf-f"><span>Fournisseur</span><div class="pf-inline"><select class="field" style="flex:1" onchange="pfDemande.fournisseur=this.value"><option value="">— Choisir —</option>${fs.map(s=>`<option value="${s.id}" ${pfDemande.fournisseur===s.id?'selected':''}>${esc(s.name)}${s.specialties?' · '+esc(s.specialties):''}</option>`).join('')}</select><button class="btn sm" onclick="pfAjoutRapideFournisseur()" title="Ajouter un fournisseur">＋</button></div></label>
   <label class="pf-f"><span>Retour souhaité avant le</span><input id="pf-dem-date" class="field" type="date"></label><label class="pf-f"><span>Consignes</span><input id="pf-dem-notes" class="field" placeholder="Équivalences acceptées, délais, fiches techniques…"></label></div>
   <div class="pf-inline" style="margin:14px 0 8px"><input class="field pf-search" placeholder="Filtrer les postes…" value="${pfAttr(pfDemande.q)}" oninput="pfDemande.q=this.value;pfRafraichirPostes()"><button class="btn sm" onclick="pfToutesLignes(true)">Tout cocher</button><button class="btn sm" onclick="pfToutesLignes(false)">Tout décocher</button><span class="muted"><b id="pf-dem-n">${pfDemande.lignes.size}</b> poste(s) sélectionné(s)</span></div>
   <div class="table-wrap pf-scroll" id="pf-postes"><table class="pf-table"><thead><tr><th></th><th>Code</th><th>Désignation</th><th class="right">Qté</th><th>U</th></tr></thead><tbody>${lignes.map((l,i)=>({l,i})).filter(({l})=>!q||(l.id+' '+l.name).toLowerCase().includes(q)).map(({l,i})=>`<tr><td><input type="checkbox" ${pfDemande.lignes.has(i)?'checked':''} onchange="pfLigneDemande(${i},this.checked)"></td><td class="nowrap">${esc(l.id)}</td><td>${esc(l.name)}</td><td class="right">${l.qty??'—'}</td><td>${esc(l.unit||'')}</td></tr>`).join('')}</tbody></table></div>
   <div class="pf-row-end"><button class="btn primary" onclick="pfCreerDemande()">✉ Préparer la demande</button></div></div>`)
  +pfCarte(`Demandes préparées (${demandes.length})`,'','',demandes.length?`<div class="card-body">${demandes.map(({r,i})=>`<div class="pf-import"><div><b>${esc(r.supplier.name)}</b> <span class="badge ${r.status==='Devis reçu'?'green':r.status==='Envoyée'?'blue':'gray'}">${esc(r.status&&r.status.startsWith('Brouillon')?'Brouillon':r.status||'Brouillon')}</span><div class="pf-sub muted">${r.lines.length} poste(s) · créée le ${esc(r.created)}${r.deadline?' · retour avant le '+esc(new Date(r.deadline).toLocaleDateString('fr-FR')):''}</div></div><div class="pf-actions"><select class="field sm" onchange="pfDemandeStatut(${i},this.value)">${['Brouillon','Envoyée','Devis reçu','Sans réponse'].map(s=>`<option ${(r.status||'').startsWith(s)?'selected':''}>${s}</option>`).join('')}</select><button class="btn sm" onclick="sieOpenEmail(${i})">✉ E-mail</button><button class="btn sm" onclick="sieMailCsv(${i})">↓ Quantités</button><button class="btn sm ghost" onclick="pfSupprimerDemande(${i})">✕</button></div></div>`).join('')}</div>`:pfVide('Aucune demande pour cette consultation.'));
 }else{
  const choisis=lignes.filter(l=>sieSelected[l.id]).length;
  corps=pfCarte('Enregistrer un devis reçu','Saisissez ensuite les prix unitaires HT du devis pour chaque poste proposé.','',`<div class="card-body"><div class="pf-grid4"><label class="pf-f"><span>Fournisseur</span><select id="pf-dev-f" class="field"><option value="">— Choisir —</option>${fs.map(s=>`<option value="${s.id}">${esc(s.name)}</option>`).join('')}</select></label><label class="pf-f"><span>Objet / famille</span><input id="pf-dev-fam" class="field" placeholder="ex. Éclairage"></label><label class="pf-f"><span>Fichier du devis (référence)</span><input id="pf-dev-file" class="field" type="file"></label><div class="pf-f"><span>&nbsp;</span><button class="btn primary" onclick="pfAjouterDevis()">＋ Ajouter le devis</button></div></div></div>`)
  +(sieOffers.length?pfCarte('Comparatif par poste',`${choisis}/${lignes.length} poste(s) avec une offre retenue. Le moins cher est en vert ; le choix reste le vôtre.`,`<button class="btn sm" onclick="pfMoinsCher()">Présélectionner le moins cher</button><button class="btn sm primary" onclick="pfAppliquerPrix()">Reporter au chiffrage</button>`,
   `<div class="table-wrap pf-scroll tall"><table class="pf-table pf-comp"><thead><tr><th>Poste</th><th class="right">Qté</th>${sieOffers.map(o=>`<th class="center">${esc(o.supplier)}<div class="pf-sub muted">${esc(o.family)} <button class="btn sm ghost" title="Retirer ce devis" onclick="pfRetirerDevis('${o.id}')">✕</button></div></th>`).join('')}<th>Retenu</th></tr></thead><tbody>${lignes.map(l=>{const prix=sieOffers.map(o=>o.prices[l.id]).filter(v=>v!==undefined);const min=prix.length?Math.min(...prix):null;
    return `<tr><td><b>${esc(l.id)}</b> ${esc(l.name)}</td><td class="right nowrap">${l.qty??'—'} ${esc(l.unit||'')}</td>${sieOffers.map(o=>`<td class="center"><input data-k="p-${o.id}-${pfAttr(l.id)}" class="field pf-prix ${o.prices[l.id]!==undefined&&o.prices[l.id]===min&&prix.length>1?'best':''} ${sieSelected[l.id]===o.id?'chosen':''}" type="number" min="0" step="0.01" value="${o.prices[l.id]??''}" placeholder="—" onchange="pfPrixDevis('${o.id}',${pfJs(l.id)},this.value);setTimeout(render)"></td>`).join('')}<td><select class="field sm" onchange="sieOfferChoose(${pfJs(l.id)},this.value);sieQueueSave();render()"><option value="">—</option>${sieOffers.filter(o=>o.prices[l.id]!==undefined).map(o=>`<option value="${o.id}" ${sieSelected[l.id]===o.id?'selected':''}>${esc(o.supplier)}</option>`).join('')}</select></td></tr>`}).join('')}</tbody></table></div>`):pfVide('Aucun devis enregistré.'));
 }
 return tete+tabs+corps+(fs.length?'':`<p class="pf-note">Aucun fournisseur dans le référentiel : ajoutez-les dans <a href="#" onclick="go('parametres');return false">Paramètres</a> ou avec le bouton ＋.</p>`);
}
function pfRafraichirPostes(){clearTimeout(pfRafraichirPostes.t);pfRafraichirPostes.t=setTimeout(()=>{const pos=document.activeElement&&document.activeElement.selectionStart;render();const s=document.querySelector('#app .pf-search');if(s){s.focus();try{s.setSelectionRange(pos,pos)}catch(e){}}},180)}

// ---------------------------------------------------------------------------------------------- chiffrage : DPGF par lot retenu
sieDpgfCharger=async function(docId){
 const id=sieCurrentId(),st=sieDA();st.chargement=true;
 try{
  if(!st.fichiers)st.fichiers=(await sieJson('/api/dpgf/'+encodeURIComponent(id))).fichiers;
  const retenus=((state.fiches[id]||{}).lots||[]).filter(l=>l.retenu).map(l=>String(l.numero).replace(/^Lot\s*/i,'').replace(/^Macro-lot\s*/i,'ML'));
  const dce=st.fichiers.filter(f=>f.category==='dce');      // la DPGF vierge de l'acheteur, pas un fichier de réponse
  const cible=docId||st.docId||(dce.find(f=>retenus.includes(String(f.lot)))||dce[0]||st.fichiers[0]||{}).id;
  if(cible){st.docId=cible;st.vue=await sieJson('/api/dpgf/'+encodeURIComponent(id)+'/'+cible);st.propositions=null}
 }catch(e){st.erreur=e.message}
 st.chargement=false;if(state.view==='dpgf'&&sieCurrentId()===id)render();
};

// ---------------------------------------------------------------------------------------------- paramètres
let pfParamOnglet='suppliers',pfParamOuvert='';
const PF_PARAM={suppliers:['Fournisseurs',[['name','Raison sociale'],['specialties','Spécialités / familles']]],users:['Équipe SIE',[['last','Nom'],['first','Prénom'],['email','E-mail'],['role','Rôle',['Administrateur','Chargé d’affaires','Bureau d’études','Direction','Lecture seule']]]],visitors:['Visites de site',[['name','Nom et prénom'],['role','Fonction'],['phone','Téléphone'],['email','E-mail'],['zones','Secteurs couverts']]]};
function pfParamAjouter(type){
 const o={id:sieSettingsId(),status:'Actif'};PF_PARAM[type][1].forEach(([k,,opts])=>o[k]=opts?opts[1]:'');if(type==='suppliers')o.contacts=[];
 sieSettings[type].push(o);pfParamOuvert=o.id;sieSettingsPersist();sieQueueSave();render();
 setTimeout(()=>document.querySelector('.pf-param-open input')?.focus(),50);
}
function pfParamSet(type,id,k,v){const o=sieSettings[type].find(x=>x.id===id);if(o){o[k]=v;sieSettingsPersist();sieQueueSave()}}
function pfParamSuppr(type,id){const o=sieSettings[type].find(x=>x.id===id);if(!o||!confirm('Supprimer « '+(o.name||[o.first,o.last].filter(Boolean).join(' ')||'cette fiche')+' » ?'))return;sieSettings[type]=sieSettings[type].filter(x=>x.id!==id);sieSettingsPersist();sieQueueSave();render()}
function pfParamFermer(type,id){const o=sieSettings[type].find(x=>x.id===id);if(o&&!PF_PARAM[type][1].some(([k,,opts])=>!opts&&String(o[k]||'').trim())){sieSettings[type]=sieSettings[type].filter(x=>x.id!==id);sieSettingsPersist();sieQueueSave()}pfParamOuvert='';render()}
function pfContact(id,cid,k,v){const o=sieSettings.suppliers.find(x=>x.id===id),c=o&&o.contacts.find(x=>x.id===cid);if(c){c[k]=v;sieSettingsPersist();sieQueueSave()}}
function pfContactAjout(id){const o=sieSettings.suppliers.find(x=>x.id===id);if(o){o.contacts=o.contacts||[];o.contacts.push({id:sieSettingsId(),name:'',role:'',email:'',phone:''});sieSettingsPersist();sieQueueSave();render()}}
function pfContactSuppr(id,cid){const o=sieSettings.suppliers.find(x=>x.id===id);if(o){o.contacts=o.contacts.filter(x=>x.id!==cid);sieSettingsPersist();sieQueueSave();render()}}
// Capacité financière de SIE : comparée par le contrôle final aux CA minimum par lot exigés dans les RC (reste sur le serveur SIE)
function pfCA(i,v){sieSettings.entreprise=sieSettings.entreprise||{};const ca=(sieSettings.entreprise.ca||[]).slice();const n=parseInt(String(v).replace(/\D/g,''),10);ca[i]=n>0?n:0;sieSettings.entreprise.ca=ca;sieSettingsPersist();sieQueueSave()}
function pfEntreprise(){
 const ca=(sieSettings.entreprise||{}).ca||[],an=new Date().getFullYear();
 const f=n=>n?Number(n).toLocaleString('fr-FR'):'';
 return pfCarte("Chiffre d'affaires de SIE",'','',`<div class="card-body pf-grid1"><div class="pf-grid3">${[0,1,2].map(i=>`<label class="pf-f"><span>CA HT exercice ${an-1-i}</span><input class="field" inputmode="numeric" data-k="ca${i}" placeholder="ex. 4 200 000" value="${pfAttr(f(ca[i]))}" oninput="pfCA(${i},this.value)" onchange="this.value=this.value?Number(this.value.replace(/\D/g,'')).toLocaleString('fr-FR'):''"></label>`).join('')}</div>
 <p class="pf-note">Utilisé par le contrôle « Dossier & dépôt » : si un RC fixe un chiffre d'affaires minimum par lot, l'outil le compare au dernier exercice (ou à la moyenne quand le RC parle de CA pondéré) et additionne les seuils des lots retenus quand le RC les cumule. Ces montants restent sur le serveur SIE et ne sont jamais envoyés à l'IA.</p></div>`);
}
function pfEntrepriseQualif(){
 const e=sieSettings.entreprise||{};
 return pfCarte('Qualifications et métier de SIE','Servent à l’aide à la décision GO / NO GO.','',`<div class="card-body pf-grid1">
  <label class="pf-f"><span>Qualifications et certifications détenues (une par ligne)</span><textarea class="field" rows="4" data-k="qualifs" placeholder="ex. Qualifelec E3 / SSI\nQualibat 5312\nSS4 amiante" oninput="sieSettings.entreprise=sieSettings.entreprise||{};sieSettings.entreprise.qualifications=this.value;sieSettingsPersist();sieQueueSave()">${esc(e.qualifications||'')}</textarea></label>
  <label class="pf-f"><span>Mots qui désignent le métier de SIE dans l’intitulé d’un lot (séparés par des virgules)</span><textarea class="field" rows="3" data-k="metier" oninput="sieSettings.metierSIE=this.value;sieSettingsPersist();sieQueueSave()">${esc(sieSettings.metierSIE||PF_METIER_DEFAUT)}</textarea></label></div>`);
}
function pfParametresV2(){
 const type=pfParamOnglet,[titre,champs]=PF_PARAM[type]||['',[]],liste=sieSettings[type]||[];
 const nom=o=>type==='users'?([o.first,o.last].filter(Boolean).join(' ')||'Nouvel utilisateur'):(o.name||(type==='suppliers'?'Nouveau fournisseur':'Nouvelle personne'));
 const resume=o=>type==='suppliers'?[o.specialties,(o.contacts||[]).length+' contact(s)'].filter(Boolean).join(' · '):type==='users'?[o.role,o.email].filter(Boolean).join(' · '):[o.role,o.phone,o.zones].filter(Boolean).join(' · ');
 const fiche=o=>`<div class="pf-param-open"><div class="pf-grid3">${champs.map(([k,l,opts])=>`<label class="pf-f"><span>${l}</span>${opts?`<select class="field" onchange="pfParamSet('${type}','${o.id}','${k}',this.value)">${opts.map(x=>`<option ${o[k]===x?'selected':''}>${esc(x)}</option>`).join('')}</select>`:`<input class="field" value="${pfAttr(o[k])}" oninput="pfParamSet('${type}','${o.id}','${k}',this.value)">`}</label>`).join('')}<label class="pf-f"><span>Statut</span><select class="field" onchange="pfParamSet('${type}','${o.id}','status',this.value);render()">${['Actif','Inactif'].map(x=>`<option ${o.status===x?'selected':''}>${x}</option>`).join('')}</select></label></div>
  ${type==='suppliers'?`<div class="pf-contacts"><b>Contacts</b>${(o.contacts||[]).map(c=>`<div class="pf-grid4 pf-contact">${[['name','Nom'],['role','Fonction'],['email','E-mail'],['phone','Téléphone']].map(([k,l])=>`<label class="pf-f"><span>${l}</span><input class="field" value="${pfAttr(c[k])}" oninput="pfContact('${o.id}','${c.id}','${k}',this.value)"></label>`).join('')}<button class="btn sm ghost" onclick="pfContactSuppr('${o.id}','${c.id}')">✕</button></div>`).join('')}<button class="btn sm" onclick="pfContactAjout('${o.id}')">＋ Contact</button></div>`:''}
  <div class="pf-row-end"><button class="btn sm danger" onclick="pfParamSuppr('${type}','${o.id}')">Supprimer</button><button class="btn sm primary" onclick="pfParamFermer('${type}','${o.id}')">Fermer</button></div></div>`;
 const ia=sieIA.statut||{};
 return pfTete('Paramètres','Référentiels partagés par toutes les consultations : fournisseurs, équipe et personnes disponibles pour les visites.')
 +`<div class="pf-tabs">${Object.entries(PF_PARAM).map(([k,[l]])=>`<button class="${type===k?'on':''}" onclick="pfParamOnglet='${k}';pfParamOuvert='';render()">${l} <b class="pf-count-b">${(sieSettings[k]||[]).length}</b></button>`).join('')}<button class="${type==='entreprise'?'on':''}" onclick="pfParamOnglet='entreprise';render()">Entreprise</button><button class="${type==='systeme'?'on':''}" onclick="pfParamOnglet='systeme';render()">Système</button></div>`
 +(type==='entreprise'?pfEntreprise()+(typeof pfParamChiffrage==='function'?pfParamChiffrage():'')+pfEntrepriseQualif():'')
 +(type==='entreprise'?'':type==='systeme'?pfCarte('Rédaction assistée par IA','','',`<div class="card-body pf-grid1"><div class="pf-kv-l"><span>État</span><b>${ia.configure?'<span class="badge green">Active</span>':'<span class="badge amber">Non configurée</span>'}</b></div><div class="pf-kv-l"><span>Modèle</span><b>${esc(ia.modele||'—')}</b></div><div class="pf-kv-l"><span>Point d’accès</span><b>${esc(ia.point_acces||'—')}</b></div><div class="pf-kv-l"><span>Mémoires dans la bibliothèque</span><b>${ia.archives_memoire??'—'}</b></div><p class="pf-note">La clé est lue dans le fichier ia.env du dossier de données du serveur ; elle n’est jamais affichée ni enregistrée dans la base.</p></div>`)
  +pfCarte('Données','','',`<div class="card-body pf-grid1"><div class="pf-kv-l"><span>Enregistrement</span><b>${esc(sieStorageStatus)}</b></div><div class="pf-kv-l"><span>Consultations</span><b>${pfToutes().length}</b></div><p class="pf-note">Toutes les données sont sur le serveur SIE. Un historique des 200 dernières versions est conservé pour restauration.</p></div>`)
 :pfCarte(titre,'',`<button class="btn primary sm" onclick="pfParamAjouter('${type}')">＋ Ajouter</button>`,liste.length?`<div class="card-body pf-param">${liste.map(o=>`<div class="pf-param-row ${o.status==='Inactif'?'off':''} ${pfParamOuvert===o.id?'open':''}"><div class="pf-param-h" onclick="${pfParamOuvert===o.id?`pfParamFermer('${type}','${o.id}')`:`pfParamOuvert='${o.id}';render()`}"><div><b>${esc(nom(o))}</b><div class="pf-sub muted">${esc(resume(o))}</div></div>${o.status==='Inactif'?'<span class="badge gray">Inactif</span>':''}<span class="muted">${pfParamOuvert===o.id?'▴':'▾'}</span></div>${pfParamOuvert===o.id?fiche(o):''}</div>`).join('')}</div>`:pfVide('Aucune fiche.',`<button class="btn" onclick="pfParamAjouter('${type}')">＋ Ajouter</button>`)));
}

// ---------------------------------------------------------------------------------------------- contrôle : libellés
const pfControleSectionOrig=sieControleSection;
sieControleSection=function(){return pfControleSectionOrig().replace('importées dans « Documents »','du dossier de réponse').replace('class="card sectiongap"','class="card pf-card"')};

// ---------------------------------------------------------------------------------------------- archives ZIP et import serveur
async function pfExtraireZips(categories){
 const id=sieCurrentId();await sieFetchFiles(id);
 const zips=sieFiles().filter(f=>categories.includes(f.category)&&/\.zip$/i.test(f.relpath));
 if(!zips.length)return;
 pfOccupe.zip=`Ouverture de ${zips.length} archive(s) ZIP…`;render();
 let n=0,err=[];
 for(const z of zips){try{const b=await sieJson('/api/files/'+encodeURIComponent(id)+'/'+z.id+'/extraire',{method:'POST'});n+=b.fichiers;err.push(...b.erreurs)}catch(e){err.push(z.relpath+' : '+e.message)}}
 pfOccupe.zip='';await sieFetchFiles(id);delete pfResume[id];render();
 toast(n+' fichier(s) extrait(s) des archives.');if(err.length)alert('Points à vérifier pendant l’extraction :\n'+err.slice(0,15).join('\n'));
}
const pfDceConfirmOrig=dceConfirm;
dceConfirm=async function(){await pfDceConfirmOrig();await pfExtraireZips(['dce'])};
const pfDeposerOrig=pfDeposer;
pfDeposer=async function(input){await pfDeposerOrig(input);await pfExtraireZips(['reponse','memoire','autre'])};
let pfImportServeur=null;
async function pfChargerImportServeur(){try{pfImportServeur=await sieJson('/api/import-serveur')}catch(e){pfImportServeur={elements:[],erreur:e.message}}render()}
async function pfImporterServeur(nom,category){
 const id=sieCurrentId();if(!confirm(`Importer « ${nom} » dans ${id} (${category==='dce'?'DCE':'dossier de réponse'}) ? Les archives ZIP seront dépliées.`))return;
 pfOccupe.zip=`Import de « ${nom} » depuis le serveur…`;render();
 try{const b=await sieJson('/api/files/'+encodeURIComponent(id)+'/import-serveur',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({chemin:nom,category})});
  toast(b.fichiers+' fichier(s) importé(s).');if(b.erreurs.length)alert('Points à vérifier :\n'+b.erreurs.slice(0,15).join('\n'))}
 catch(e){alert('Import impossible : '+e.message)}
 pfOccupe.zip='';await sieFetchFiles(id);delete pfResume[id];if(sieAnalyses[id]&&category==='dce')sieAnalyses[id].perimee=true;render();
}
function pfImportServeurCarte(category){
 if(pfImportServeur===null){pfChargerImportServeur();return ''}
 const el=pfImportServeur.elements||[];if(!el.length)return '';
 return pfCarte('Importer depuis le serveur',`Dossiers et archives déposés dans le dossier d’import du serveur (${esc(pfImportServeur.dossier||'')}). Pratique pour les DCE volumineux.`,`<button class="btn sm ghost" title="Actualiser" onclick="pfImportServeur=null;render()">↻</button>`,
  `<div class="pf-files">${el.map(e=>`<div class="pf-filerow"><span class="pf-ext ${e.type==='dossier'?'':'zip'}">${e.type==='dossier'?'DOS':pfIcone(e.nom)}</span><div class="pf-filename"><b>${esc(e.nom)}</b><small>${e.fichiers} fichier(s) · ${sieNiceSize(e.octets)}</small></div><button class="btn sm primary" ${pfOccupe.zip?'disabled':''} onclick="pfImporterServeur(${pfJs(e.nom)},'${category}')">Importer</button></div>`).join('')}</div>`);
}

// ---------------------------------------------------------------------------------------------- confort : le champ actif garde le focus après un rafraîchissement
const pfRenderSansFocus=render;
render=function(){
 const a=document.activeElement,k=a&&a.dataset&&a.dataset.k,pos=a&&typeof a.selectionStart==='number'?a.selectionStart:null;
 const sx=window.scrollX,sy=window.scrollY;
 pfRenderSansFocus();
 if(k){const b=document.querySelector(`[data-k="${CSS.escape(k)}"]`);if(b){b.focus({preventScroll:true});if(pos!=null)try{b.setSelectionRange(pos,pos)}catch(e){}window.scrollTo(sx,sy)}}
};

// ---------------------------------------------------------------------------------------------- branchement
Object.assign(PF_VUES,{dashboard:pfDashboardV2,affaires:pfAffairesV2,analyse:pfAnalyseV2,fiche:pfFicheV2,metres:pfMetresV2,fournisseurs:pfFournisseursV2,parametres:pfParametresV2});
// La fiche pré-remplie revient sur la page fiche sans casser la navigation
render();
