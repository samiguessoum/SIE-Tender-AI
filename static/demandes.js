/* Consultation des fournisseurs : choisir des articles du chiffrage et un fournisseur, préparer la demande de prix
   (message + tableau Excel à compléter) et l'envoyer depuis l'application. Chargé après chiffrage.js. */

const pfDem={donnees:{},charge:{},sel:{},form:{fournisseur:'',contact:'',echeance:'',consignes:''},filtre:{q:'',famille:'',statut:''},ouverte:null,occupe:''};
const PF_STATUT_DEM={brouillon:['Brouillon','gray'],envoyee:['Envoyée','blue'],repondue:['Devis reçu','green'],sans_reponse:['Sans réponse','amber']};
function pfDemCharger(id,force){
 if(pfDem.charge[id]&&!force)return;pfDem.charge[id]=true;
 return sieJson('/api/demandes/'+encodeURIComponent(id)).then(r=>{pfDem.donnees[id]=r;if(state.view==='demandes')render()}).catch(e=>{pfDem.donnees[id]={erreur:e.message};render()});
}
const pfDemSel=id=>pfDem.sel[id]||(pfDem.sel[id]=new Set());
function pfDemCocher(aid,on){const s=pfDemSel(sieCurrentId());on?s.add(aid):s.delete(aid);render()}
function pfDemPlier(nom){const o=pfDem.ouverts||(pfDem.ouverts=new Set());o.has(nom)?o.delete(nom):o.add(nom);render()}
function pfDemCocherListe(ids,on){const s=pfDemSel(sieCurrentId());ids.forEach(i=>on?s.add(i):s.delete(i));render()}
function pfDemMajCompte(){const el=document.getElementById('pf-dem-n');if(el)el.textContent=pfDemSel(sieCurrentId()).size;
 const b=document.getElementById('pf-dem-go');if(b)b.disabled=!pfDemSel(sieCurrentId()).size}
const pfDemNorm=x=>String(x||'').normalize('NFD').replace(/[̀-ͯ]/g,'').toLowerCase();
// fournisseurs du référentiel, ceux dont les spécialités recoupent les familles cochées en tête
function pfDemFournisseurs(familles){
 const mots=familles.flatMap(f=>pfDemNorm(f).split(/[^a-z0-9]+/).filter(m=>m.length>3));
 return (sieSettings.suppliers||[]).filter(s=>s.status!=='Inactif'&&s.name).map(s=>{const sp=pfDemNorm(s.specialties);return {s,score:mots.filter(m=>sp.includes(m)).length}})
  .sort((a,b)=>b.score-a.score||a.s.name.localeCompare(b.s.name,'fr'));
}
function pfDemContacts(s){return (s&&s.contacts||[]).filter(c=>c.email)}
async function pfDemCreer(){
 const id=sieCurrentId(),F=pfDem.form,lot=pfChif.lot[id]??'';
 const s=(sieSettings.suppliers||[]).find(x=>x.id===F.fournisseur);if(!s){alert('Choisissez un fournisseur.');return}
 const contacts=pfDemContacts(s),c=contacts.find(x=>x.id===F.contact)||contacts[0];
 const ids=[...pfDemSel(id)];if(!ids.length){alert('Cochez au moins un article.');return}
 const lib=(pfChifLots(id).find(l=>l.code===lot)||{}).libelle||'';
 pfDem.occupe='creer';render();
 try{const r=await sieJson('/api/demandes/'+encodeURIComponent(id),{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({
   fournisseur:s.name,fournisseur_id:s.id,email:c?c.email:'',contact:c?c.name:'',lot,articles:ids,echeance:F.echeance,consignes:F.consignes,
   objet_marche:((pfAnaResume||{})[id]||{}).objet||(state.newCases||[]).find(x=>x.id===id)?.name||'',intitule_lot:lib.replace(/^[^—]*—\s*/,''),
   signature:sieSettings.signatureDemandes||''})});
  pfDem.donnees[id]=r;pfDem.ouverte=r.demande;pfDem.sel[id]=new Set();toast('Demande préparée pour '+s.name+' : relisez le message puis envoyez-la.');
  setTimeout(()=>document.getElementById('pf-dem-editeur')?.scrollIntoView({behavior:'smooth',block:'start'}),60)}
 catch(e){alert(e.message)}finally{pfDem.occupe='';render()}
}
async function pfDemMaj(did,champs,silencieux){
 const id=sieCurrentId();
 try{pfDem.donnees[id]=await sieJson('/api/demandes/'+encodeURIComponent(id)+'/'+did,{method:'PATCH',headers:{'Content-Type':'application/json'},body:JSON.stringify(champs)});
  if(!silencieux)render();else toast('Enregistré.')}
 catch(e){alert(e.message);pfDemCharger(id,true)}
}
async function pfDemSupprimer(did){
 if(!confirm('Supprimer cette demande de prix ?'))return;const id=sieCurrentId();
 try{pfDem.donnees[id]=await sieJson('/api/demandes/'+encodeURIComponent(id)+'/'+did,{method:'DELETE'});if(pfDem.ouverte===did)pfDem.ouverte=null;render()}catch(e){alert(e.message)}
}
async function pfDemEnvoyer(did){
 const id=sieCurrentId(),d=(pfDem.donnees[id].demandes||[]).find(x=>x.id===did);if(!d)return;
 if(!d.email){alert('Renseignez l’adresse e-mail du fournisseur.');return}
 if(!confirm(`Envoyer maintenant la demande à ${d.fournisseur} (${d.email}) avec le tableau de ${d.articles.length} article(s) ?`))return;
 pfDem.occupe='envoi'+did;render();
 try{pfDem.donnees[id]=await sieJson('/api/demandes/'+encodeURIComponent(id)+'/'+did+'/envoyer',{method:'POST'});toast('Demande envoyée à '+d.fournisseur+'.')}
 catch(e){alert(e.message)}finally{pfDem.occupe='';render()}
}
function pfDemBrouillon(did){
 const id=sieCurrentId();const a=document.createElement('a');a.href='/api/demandes/'+encodeURIComponent(id)+'/'+did+'/brouillon.eml';a.click();
 setTimeout(()=>{if(confirm('Le brouillon (avec le tableau joint) s’ouvre dans votre messagerie : vérifiez-le et envoyez-le.\n\nMarquer la demande comme envoyée ?'))pfDemMaj(did,{statut:'envoyee',mode_envoi:'messagerie'})},600);
}

function pfDemEditeur(id,d,arts,smtp){
 const lignes=arts.filter(a=>d.articles.includes(a.id));
 const base='/api/demandes/'+encodeURIComponent(id)+'/'+d.id;
 const sansQte=lignes.filter(a=>(a.calcul||{}).quantite==null);
 return pfCarte(`Demande à ${esc(d.fournisseur)}`,`${d.articles.length} article(s)${d.lot?' · lot '+esc(d.lot):''} · ${d.envoyee?'envoyée le '+new Date(d.envoyee).toLocaleDateString('fr-FR'):'brouillon à relire'}`,
  `<button class="btn sm ghost" onclick="pfDem.ouverte=null;render()">Fermer</button>`,
  `<div class="card-body" id="pf-dem-editeur"><div class="pf-grid3">
   <label class="pf-f"><span>À</span><input class="field" type="email" data-k="dem-a" value="${pfAttr(d.email)}" placeholder="adresse du fournisseur" onchange="pfDemMaj(${d.id},{email:this.value},true)"></label>
   <label class="pf-f"><span>Copie (facultatif)</span><input class="field" data-k="dem-cc" value="${pfAttr(d.copie)}" placeholder="ex. collègue@sie.fr" onchange="pfDemMaj(${d.id},{copie:this.value},true)"></label>
   <label class="pf-f"><span>Retour souhaité avant le</span><input class="field" type="date" value="${pfAttr(d.echeance)}" onchange="pfDemMaj(${d.id},{echeance:this.value},true)"></label></div>
   <label class="pf-f"><span>Objet</span><input class="field" data-k="dem-objet" value="${pfAttr(d.objet)}" onchange="pfDemMaj(${d.id},{objet:this.value},true)"></label>
   <label class="pf-f"><span>Message</span><textarea class="field pf-dem-msg" data-k="dem-msg" rows="13" onchange="pfDemMaj(${d.id},{message:this.value},true)">${esc(d.message)}</textarea></label>
   <details class="pf-dem-pj"><summary>📎 Pièce jointe : tableau Excel de ${lignes.length} article(s) à compléter (désignation, unité, quantité ; colonnes prix, marque, délai à remplir)</summary>
    <ul>${lignes.map(a=>`<li>${a.numero?`<span class="muted">${esc(a.numero)}</span> `:''}${esc(a.designation)} <span class="muted">— ${pfNb((a.calcul||{}).quantite)} ${esc(a.unite||'')}</span> <button class="pf-lienbtn" title="Retirer de la demande" onclick="pfDemMaj(${d.id},{articles:${JSON.stringify(d.articles.filter(x=>x!==a.id))}})">retirer</button></li>`).join('')}</ul></details>
   ${sansQte.length?`<p class="pf-warn">${sansQte.length} article(s) sans quantité dans le tableau (${sansQte.slice(0,3).map(a=>esc(a.designation)).join(', ')}${sansQte.length>3?'…':''}) : saisissez la Qté SIE au chiffrage ou laissez le fournisseur chiffrer à l’unité.</p>`:''}
   <div class="pf-edit-actions pf-dem-envoi">
    <a class="btn sm" href="${base}/tableau.xlsx">↓ Tableau Excel</a>
    <button class="btn ${smtp.configure?'':'primary'}" onclick="pfDemBrouillon(${d.id})" title="Fichier e-mail complet, tableau joint, qui s’ouvre comme brouillon dans Outlook ou Mail">✉ Ouvrir dans ma messagerie</button>
    ${smtp.configure?`<button class="btn primary" ${pfDem.occupe?'disabled':''} onclick="pfDemEnvoyer(${d.id})">${pfDem.occupe==='envoi'+d.id?'<span class="pf-spin"></span> Envoi…':'➤ Envoyer maintenant'}</button>`:''}
    ${d.statut==='brouillon'?`<button class="btn sm ghost" onclick="pfDemMaj(${d.id},{statut:'envoyee',mode_envoi:'manuel'})">Marquer comme envoyée</button>`:''}</div>
   <p class="pf-note">${smtp.configure?`Envoi direct depuis <b>${esc(smtp.expediteur)}</b>${smtp.copie?' (copie cachée à '+esc(smtp.copie)+')':''}.`:'Envoi direct non configuré : « Ouvrir dans ma messagerie » prépare l’e-mail complet avec le tableau joint, à envoyer depuis Outlook ou Mail. L’envoi direct se règle dans Paramètres › Système.'} Le tableau ne contient ni prix SIE, ni coefficient, ni heures.</p></div>`,'pf-dem-ouverte');
}

function pfDemandesV2(){
 const id=sieCurrentId();if(!id)return pfVide('Choisissez une consultation.');
 pfChifCharger(id);pfDemCharger(id);
 const tete=pfTete('Consultation des fournisseurs','Cochez les articles à faire chiffrer, choisissez un fournisseur : l’application prépare l’e-mail et le tableau Excel à compléter, puis l’envoie. Les réponses s’importent à l’étape Prix fournisseurs.',`<button class="btn" onclick="go('fournisseurs')">Prix fournisseurs →</button>`);
 const c=pfChif.donnees[id],dd=pfDem.donnees[id];
 if(!c||!dd)return tete+pfCarte('Chargement…','','','<div class="card-body"><p class="muted">Lecture des articles et des demandes…</p></div>');
 if(c.erreur||dd.erreur)return tete+pfCarte('Indisponible','','',`<div class="card-body"><p class="pf-warn">${esc(c.erreur||dd.erreur)}</p></div>`);
 const lots=pfChifLots(id);
 if(pfChif.lot[id]===undefined||!lots.some(l=>l.code===pfChif.lot[id]))pfChif.lot[id]=lots[0].code;
 const lot=pfChif.lot[id],smtp=dd.smtp||{};
 const demandes=dd.demandes||[],demLot=demandes.filter(d=>(d.lot||'')===lot);
 const onglets=lots.length>1?`<div class="pf-tabs">${lots.map(l=>`<button class="${l.code===lot?'on':''}" onclick="pfChif.lot['${id}']=${pfJs(l.code)};render()">${esc(l.libelle.length>60?l.libelle.slice(0,58)+'…':l.libelle)} <b class="pf-count-b">${demandes.filter(d=>(d.lot||'')===l.code).length}</b></button>`).join('')}</div>`:'';
 const arts=c.articles.filter(a=>(a.lot||'')===lot);
 if(!arts.length)return tete+onglets+pfCarte('Aucun article dans ce lot','','',pfVide('Les demandes de prix partent des articles du chiffrage. Reprenez d’abord les articles de la DPGF à l’étape Chiffrage & métrés.',`<button class="btn primary" onclick="go('metres')">Chiffrage & métrés →</button>`));
 // qui a déjà été sollicité pour chaque article
 const parArt={};demandes.forEach(d=>d.articles.forEach(a=>(parArt[a]=parArt[a]||[]).push(d)));
 const couverts=arts.filter(a=>(parArt[a.id]||[]).some(d=>d.statut!=='brouillon')).length;
 const sel=pfDemSel(id);for(const x of [...sel])if(!arts.some(a=>a.id===x))sel.delete(x);
 const F=pfDem.filtre,mots=pfDemNorm(F.q).split(/\s+/).filter(Boolean);
 const familles=[...new Set(arts.map(a=>a.famille))].sort((a,b)=>a.localeCompare(b,'fr'));
 const vis=arts.filter(a=>(!mots.length||mots.every(m=>pfDemNorm(a.designation+' '+a.section+' '+a.numero).includes(m)))&&(!F.famille||a.famille===F.famille)
  &&(!F.statut||(F.statut==='non'?!(parArt[a.id]||[]).length:(parArt[a.id]||[]).length)));
 const selFam=[...new Set(arts.filter(a=>sel.has(a.id)).map(a=>a.famille))];
 const fs=pfDemFournisseurs(selFam),Fm=pfDem.form,four=(sieSettings.suppliers||[]).find(s=>s.id===Fm.fournisseur),contacts=pfDemContacts(four);
 const formulaire=`<div class="pf-dem-form"><div class="pf-grid4">
  <label class="pf-f"><span>Fournisseur</span><div class="pf-inline"><select class="field" style="flex:1" onchange="pfDem.form.fournisseur=this.value;pfDem.form.contact='';render()"><option value="">— Choisir —</option>${fs.map(({s,score})=>`<option value="${s.id}" ${Fm.fournisseur===s.id?'selected':''}>${score?'★ ':''}${esc(s.name)}${s.specialties?' · '+esc(s.specialties.slice(0,40)):''}</option>`).join('')}</select><button class="btn sm" onclick="pfAjoutRapideFournisseur();pfDem.form.fournisseur=pfDemande.fournisseur;render()" title="Nouveau fournisseur">＋</button></div></label>
  <label class="pf-f"><span>Contact</span><select class="field" ${four?'':'disabled'} onchange="pfDem.form.contact=this.value">${contacts.length?contacts.map(x=>`<option value="${x.id}" ${Fm.contact===x.id?'selected':''}>${esc(x.name||x.email)} — ${esc(x.email)}</option>`).join(''):`<option>${four?'aucun e-mail : à saisir ensuite':'—'}</option>`}</select></label>
  <label class="pf-f"><span>Retour souhaité avant le</span><input class="field" type="date" value="${pfAttr(Fm.echeance)}" onchange="pfDem.form.echeance=this.value"></label>
  <label class="pf-f"><span>Consignes (facultatif)</span><input class="field" data-k="dem-consignes" value="${pfAttr(Fm.consignes)}" placeholder="Équivalences, fiches techniques, délais…" oninput="pfDem.form.consignes=this.value"></label></div>
  <div class="pf-edit-actions"><span class="muted"><b id="pf-dem-n">${sel.size}</b> article(s) coché(s)${selFam.length&&fs.some(x=>x.score)?' · ★ spécialité correspondante':''}</span>
  <label class="pf-f pf-dem-sig"><span>Signature</span><input class="field" data-k="dem-sig" value="${pfAttr(sieSettings.signatureDemandes||'')}" placeholder="Nom, fonction, téléphone — SIE" onchange="sieSettings.signatureDemandes=this.value;sieSettingsPersist();sieQueueSave()"></label>
  <button class="btn primary" id="pf-dem-go" ${sel.size&&!pfDem.occupe?'':'disabled'} onclick="pfDemCreer()">${pfDem.occupe==='creer'?'<span class="pf-spin"></span> Préparation…':'✉ Préparer la demande'}</button></div>
  ${(sieSettings.suppliers||[]).length?'':`<p class="pf-note">Aucun fournisseur dans le référentiel : ajoutez-les avec leurs spécialités et contacts dans <a href="#" onclick="pfParamOnglet='suppliers';go('parametres');return false">Paramètres › Fournisseurs</a>, ou avec le bouton ＋.</p>`}</div>`;
 const barre=`<div class="pf-filtres"><input class="field" data-k="dem-q" placeholder="Rechercher un article…" value="${pfAttr(F.q)}" oninput="pfDem.filtre.q=this.value;render()">
  <select class="field" onchange="pfDem.filtre.famille=this.value;render()"><option value="">Toutes les familles</option>${familles.map(x=>`<option ${F.famille===x?'selected':''}>${esc(x)}</option>`).join('')}</select>
  <select class="field" onchange="pfDem.filtre.statut=this.value;render()">${[['','Tous les articles'],['non','Jamais demandés'],['oui','Déjà demandés']].map(([k,l])=>`<option value="${k}" ${F.statut===k?'selected':''}>${l}</option>`).join('')}</select>
  <span class="muted">${vis.length} / ${arts.length}</span><button class="btn sm ghost" onclick="pfDem.ouverts=new Set(pfDem.noms||[]);render()">Tout déplier</button><button class="btn sm ghost" onclick="pfDem.ouverts=new Set();render()">Tout replier</button><button class="btn sm ghost" onclick="pfDemCocherListe(${JSON.stringify(arts.map(a=>a.id))},false)">Tout décocher</button></div>`;
 // liste groupée : une case par famille (ou section du DCE) qui coche tout le groupe, dépliable pour cocher article par article
 const G=pfDem.grouper||'famille',cle=a=>G==='famille'?a.famille:(a.section||'Sans section');
 const groupes=[];for(const a of vis){let g=groupes.find(x=>x.nom===cle(a));if(!g)groupes.push(g={nom:cle(a),arts:[]});g.arts.push(a)}
 if(G==='famille')groupes.sort((a,b)=>a.nom.localeCompare(b.nom,'fr'));
 pfDem.noms=groupes.map(g=>g.nom);
 const filtre=!!(mots.length||F.famille||F.statut),ouv=pfDem.ouverts||(pfDem.ouverts=new Set());
 const ligneArt=a=>{const dem=parArt[a.id]||[];
  return `<tr class="pf-dem-art"><td><input type="checkbox" ${sel.has(a.id)?'checked':''} onchange="pfDemCocher(${a.id},this.checked)"></td><td class="muted nowrap">${esc(a.numero||'')}</td>
   <td class="pf-des"><div>${esc(a.designation)}</div><span class="pf-fam">${esc(G==='famille'?(a.section||''):a.famille)}</span></td><td class="right nowrap">${(a.calcul||{}).quantite==null?'<span class="muted">—</span>':pfNb(a.calcul.quantite)} ${esc(a.unite||'')}</td>
   <td>${dem.map(d=>`<span class="badge ${PF_STATUT_DEM[d.statut][1]}" title="${PF_STATUT_DEM[d.statut][0]}">${esc(d.fournisseur)}</span>`).join(' ')}</td></tr>`};
 const lignes=groupes.map(g=>{const ids=g.arts.map(a=>a.id),n=ids.filter(i=>sel.has(i)).length,env=ids.filter(i=>(parArt[i]||[]).some(d=>d.statut!=='brouillon')).length,ouvert=filtre||ouv.has(g.nom);
  return `<tr class="pf-dem-grp ${n?'on':''}"><td><input type="checkbox" class="pf-check-lg" ${n===ids.length?'checked':''} data-ind="${n&&n<ids.length?1:0}" title="Cocher / décocher tout le groupe" onchange="pfDemCocherListe(${JSON.stringify(ids)},this.checked)"></td>
   <td colspan="4"><button class="pf-dem-pli" onclick="pfDemPlier(${pfJs(g.nom)})">${ouvert?'▾':'▸'} <b>${esc(g.nom)}</b></button> <span class="muted">${ids.length} article(s)${n?` · <b class="pf-dem-nsel">${n} coché(s)</b>`:''}${env?` · ${env} déjà envoyé(s)`:''}</span></td></tr>`+(ouvert?g.arts.map(ligneArt).join(''):'')}).join('');
 setTimeout(()=>document.querySelectorAll('#app input[data-ind="1"]').forEach(x=>x.indeterminate=true));
 const liste=demandes.length?`<div class="table-wrap"><table class="pf-table"><thead><tr><th>Fournisseur</th><th>Lot</th><th class="right">Articles</th><th>Retour avant</th><th>État</th><th></th></tr></thead><tbody>${demandes.map(d=>`<tr class="${pfDem.ouverte===d.id?'pf-sel':''}">
   <td><b class="linklike" onclick="pfDem.ouverte=${d.id};render();setTimeout(()=>document.getElementById('pf-dem-editeur')?.scrollIntoView({behavior:'smooth'}),60)">${esc(d.fournisseur)}</b><div class="small">${esc(d.email||'adresse à saisir')}</div></td>
   <td>${esc(d.lot||'—')}</td><td class="right">${d.articles.length}</td><td class="nowrap">${d.echeance?new Date(d.echeance).toLocaleDateString('fr-FR'):'—'}</td>
   <td><select class="field sm" onchange="pfDemMaj(${d.id},{statut:this.value})">${Object.entries(PF_STATUT_DEM).map(([k,[l]])=>`<option value="${k}" ${d.statut===k?'selected':''}>${l}</option>`).join('')}</select>${d.envoyee?`<div class="small">le ${new Date(d.envoyee).toLocaleDateString('fr-FR')}${d.mode_envoi==='smtp'?' (envoi direct)':''}</div>`:''}</td>
   <td class="right nowrap"><button class="btn sm" onclick="pfDem.ouverte=${d.id};render()">Ouvrir</button> <button class="btn sm ghost pf-ico" title="Supprimer" onclick="pfDemSupprimer(${d.id})">✕</button></td></tr>`).join('')}</tbody></table></div>`:pfVide('Aucune demande pour l’instant.');
 const ouverte=demandes.find(d=>d.id===pfDem.ouverte);
 return tete+onglets
  +`<div class="pf-dem-kpis"><div class="pf-chif-kpi"><span>Articles du lot</span><b>${arts.length}</b></div><div class="pf-chif-kpi"><span>Articles envoyés à au moins un fournisseur</span><b>${couverts} / ${arts.length}</b></div><div class="pf-chif-kpi"><span>Demandes du lot</span><b>${demLot.length}</b></div><div class="pf-chif-kpi"><span>Devis reçus</span><b>${demLot.filter(d=>d.statut==='repondue').length}</b></div></div>`
  +(ouverte?pfDemEditeur(id,ouverte,c.articles,smtp):'')
  +pfCarte('Nouvelle demande de prix','Cochez une famille entière, ou dépliez-la (▸) pour choisir article par article. Puis choisissez le fournisseur.',
   `<div class="pf-seg">${[['famille','Par famille'],['section','Par section du DCE']].map(([k,l])=>`<button class="${G===k?'on':''}" onclick="pfDem.grouper='${k}';pfDem.ouverts=new Set();render()">${l}</button>`).join('')}</div>`,
   `<div class="pf-dem-etape">① Articles à faire chiffrer</div>${barre}<div class="table-wrap pf-chif pf-dem-liste"><table class="pf-table"><thead><tr><th></th><th>N°</th><th>Désignation</th><th class="right">Qté</th><th>Déjà demandé à</th></tr></thead><tbody>${lignes||'<tr><td colspan="5" class="muted">Aucun article ne correspond au filtre.</td></tr>'}</tbody></table></div>
   <div class="card-body"><div class="pf-dem-etape">② Fournisseur et envoi</div>${formulaire}</div>`)
  +pfCarte(`Demandes de la consultation (${demandes.length})`,'Le suivi de chaque demande : brouillon, envoyée, devis reçu ou sans réponse.','',liste);
}
PF_VUES.demandes=pfDemandesV2;

// Paramètres › Système : état de l'envoi direct des e-mails
let pfMailStatut=null;
function pfParamMail(){
 if(!pfMailStatut){pfMailStatut={};const id=sieCurrentId()||'x';sieJson('/api/demandes/'+encodeURIComponent(id)).then(r=>{pfMailStatut=r.smtp||{};render()}).catch(()=>{})}
 const m=pfMailStatut||{};
 return pfCarte('Envoi des demandes de prix par e-mail','','',`<div class="card-body pf-grid1"><div class="pf-kv-l"><span>Envoi direct</span><b>${m.configure?'<span class="badge green">Actif</span>':'<span class="badge gray">Non configuré</span>'}</b></div>
  ${m.configure?`<div class="pf-kv-l"><span>Serveur</span><b>${esc(m.serveur)}</b></div><div class="pf-kv-l"><span>Expéditeur</span><b>${esc(m.expediteur)}</b></div>`:''}
  <p class="pf-note">Sans configuration, chaque demande s’ouvre comme brouillon complet (tableau joint) dans Outlook ou Mail. Pour envoyer directement depuis l’application, créer le fichier <code>mail.env</code> dans le dossier de données du serveur (~/SIE_data) avec les lignes <code>SMTP_HOST=</code>, <code>SMTP_PORT=587</code>, <code>SMTP_USER=</code>, <code>SMTP_PASSWORD=</code>, <code>SMTP_FROM=</code> et, si souhaité, <code>SMTP_COPIE=</code> (copie cachée de chaque envoi). Le mot de passe n’est jamais affiché ni enregistré dans la base.</p></div>`);
}
const pfParametresV2Base=pfParametresV2;
pfParametresV2=function(){const h=pfParametresV2Base();return pfParamOnglet==='systeme'?h+pfParamMail():h};
PF_VUES.parametres=pfParametresV2;
