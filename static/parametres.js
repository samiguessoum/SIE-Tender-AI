/* Paramètres : SIE règle elle-même l'outil (familles d'articles, modèle des demandes de prix, planning, identité)
   et sauvegarde ou transfère ses données (fournisseurs Excel, paramètres, base complète). Chargé en dernier. */

const pfReg={donnees:null,familles:null};
function pfRegCharger(force){if(pfReg.donnees&&!force)return;pfReg.donnees={};sieJson('/api/parametres/regles').then(r=>{pfReg.donnees=r;pfReg.familles=r.familles.map(x=>({...x}));if(state.view==='parametres')render()}).catch(()=>{})}
async function pfRegEnr(champs,msg){try{const r=await sieJson('/api/parametres/regles',pfMemJson('PUT',champs));pfReg.donnees=r;if('familles' in champs)pfReg.familles=r.familles.map(x=>({...x}));toast(msg||'Enregistré.');render()}catch(e){alert(e.message)}}
async function pfRegReclasser(){
 if(!confirm('Reclasser tous les articles de toutes les consultations avec ces familles ? Les familles choisies à la main sur un article seront remplacées.'))return;
 try{const r=await sieJson('/api/parametres/familles/reclasser',{method:'POST'});pfChif.charge={};pfChif.donnees={};toast(`${r.reclasses} article(s) reclassé(s) sur ${r.articles}.`)}catch(e){alert(e.message)}
}
function pfRegles(){
 pfRegCharger();const R=pfReg.donnees||{};if(!R.familles)return pfCarte('Chargement…','','','<div class="card-body"><p class="muted">Lecture…</p></div>');
 const F=pfReg.familles;
 const fam=pfCarte('Familles d’articles','Servent à regrouper les articles (chiffrage, demandes aux fournisseurs, planning). Une famille = une liste de mots séparés par des virgules ; un mot couvre son pluriel, « * » en fin de mot couvre toutes les terminaisons. Quand plusieurs familles correspondent, le mot le plus long l’emporte (« détecteur de présence » → Éclairage plutôt que « détecteur » → SSI).',
  `<button class="btn sm ghost" onclick="pfReg.familles=pfReg.donnees.familles_defaut.map(x=>({...x}));render()">Valeurs d’origine</button><button class="btn sm primary" onclick="pfRegEnr({familles:pfReg.familles},'Familles enregistrées. Les nouveaux articles les utilisent.')">Enregistrer</button>`,
  `<div class="card-body pf-grid1">${F.map((f,i)=>`<div class="pf-reg-fam"><input class="field" value="${pfAttr(f.nom)}" oninput="pfReg.familles[${i}].nom=this.value"><textarea class="field" rows="4" oninput="pfReg.familles[${i}].mots=this.value">${esc(f.mots)}</textarea><button class="pf-lienbtn" title="Supprimer" onclick="pfReg.familles.splice(${i},1);render()">✕</button></div>`).join('')}
   <div class="pf-edit-actions"><button class="btn sm" onclick="pfReg.familles.push({nom:'Nouvelle famille',mots:''});render()">＋ Famille</button><button class="btn sm ghost" onclick="pfRegReclasser()">Reclasser les articles existants</button><span class="small muted">Les articles qui ne correspondent à aucune famille vont dans « Divers ».</span></div></div>`);
 const M=R.modele_demande_defaut||{};
 const dem=pfCarte('Message des demandes de prix','Modèle proposé pour chaque nouvelle demande (toujours modifiable avant l’envoi). Repères remplacés automatiquement : {affaire} {affaire_courte} {lot} {intitule_lot} {nb} {date} {contact} {consignes} {signature}. Laisser vide pour le modèle d’origine.','',
  `<div class="card-body pf-grid1"><label class="pf-f"><span>Objet</span><input class="field" data-k="reg-objet" value="${pfAttr(R.demandes_objet||'')}" placeholder="${pfAttr(M.objet||'')}" onchange="pfRegEnr({demandes_objet:this.value})"></label>
  <label class="pf-f"><span>Message</span><textarea class="field pf-mem-txt" data-k="reg-msg" rows="10" placeholder="${pfAttr(M.message||'')}" onchange="pfRegEnr({demandes_message:this.value})">${esc(R.demandes_message||'')}</textarea></label>
  <label class="pf-f"><span>Signature des demandes</span><input class="field" data-k="reg-sig" value="${pfAttr(sieSettings.signatureDemandes||'')}" placeholder="Nom, fonction, téléphone — SIE" onchange="sieSettings.signatureDemandes=this.value;sieSettingsPersist();sieQueueSave();toast('Enregistré.')"></label></div>`);
 const pl=pfCarte('Planning proposé','Part de la durée totale réservée à la préparation (relevés, études, commandes) et à la fin de chantier (essais, OPR, DOE).','',
  `<div class="card-body pf-grid3"><label class="pf-f"><span>Préparation (% de la durée)</span><input class="field" type="number" min="1" max="59" value="${R.planning_preparation}" onchange="pfRegEnr({planning_preparation:this.value})"></label>
  <label class="pf-f"><span>OPR et réception (% de la durée)</span><input class="field" type="number" min="1" max="59" value="${R.planning_reception}" onchange="pfRegEnr({planning_reception:this.value})"></label></div>`);
 return fam+dem+pl;
}
async function pfImpFournisseurs(input){
 const f=input.files[0];if(!f)return;const fd=new FormData();fd.append('file',f);
 try{const r=await fetch('/api/fournisseurs/lire',{method:'POST',body:fd});const j=await r.json();if(!r.ok)throw new Error(j.detail);
  let n=0,m=0;sieSettings.suppliers=sieSettings.suppliers||[];
  for(const x of j.fournisseurs){let s=sieSettings.suppliers.find(y=>(y.name||'').trim().toLowerCase()===x.name.toLowerCase());
   if(!s){s={id:sieSettingsId(),name:x.name,specialties:x.specialties,status:'Actif',contacts:[]};sieSettings.suppliers.push(s);n++}else{if(!s.specialties)s.specialties=x.specialties;m++}
   for(const c of x.contacts)if(!(s.contacts||[]).some(y=>(c.email&&y.email===c.email)||(!c.email&&y.name===c.name)))(s.contacts=s.contacts||[]).push({id:sieSettingsId(),...c})}
  sieSettingsPersist();sieQueueSave();toast(`${n} fournisseur(s) ajouté(s), ${m} complété(s).`);render()}catch(e){alert(e.message)}finally{input.value=''}
}
async function pfImpParametres(input){
 const f=input.files[0];if(!f)return;if(!confirm('Importer ces paramètres ? Les règles et l’identité seront remplacées, les référentiels (fournisseurs, équipe, visites) fusionnés.')){input.value='';return}
 const fd=new FormData();fd.append('file',f);
 try{const r=await fetch('/api/parametres/import.json',{method:'POST',body:fd});const j=await r.json();if(!r.ok)throw new Error(j.detail);
  const S=j.sieSettings||{};for(const k of ['suppliers','users','visitors']){const loc=sieSettings[k]=sieSettings[k]||[];for(const o of S[k]||[])if(!loc.some(x=>x.id===o.id||((x.name||x.last)&&(x.name||x.last)===(o.name||o.last))))loc.push(o)}
  for(const k of ['entreprise','signatureDemandes','metierSIE'])if(S[k]!==undefined&&!sieSettings[k])sieSettings[k]=S[k];
  sieSettingsPersist();sieQueueSave();pfReg.donnees=null;pfMem.blocs=null;pfMem.identite=null;toast(`${j.parametres} réglage(s) et ${j.blocs_ajoutes} contenu(s) importé(s).`);render()}catch(e){alert(e.message)}finally{input.value=''}
}
function pfImportExport(){
 return pfCarte('Fournisseurs','Échange avec Excel : une ligne par contact (Raison sociale, Spécialités, Contact, Fonction, E-mail, Téléphone). À l’import, les fournisseurs existants sont complétés, jamais supprimés.','',
  `<div class="card-body pf-edit-actions"><a class="btn sm" href="/api/fournisseurs/export.xlsx">↓ Exporter en Excel</a><label class="btn sm primary" style="cursor:pointer">⇧ Importer un Excel<input type="file" accept=".xlsx,.xlsm" style="display:none" onchange="pfImpFournisseurs(this)"></label></div>`)
 +pfCarte('Paramètres de SIE','Tous les réglages en un fichier : fournisseurs, équipe, visites, identité, coefficient et taux horaire, familles, modèles, contenus du mémoire. Pour une sauvegarde ou pour installer l’outil sur un autre poste.','',
  `<div class="card-body pf-edit-actions"><a class="btn sm" href="/api/parametres/export.json">↓ Exporter les paramètres</a><label class="btn sm" style="cursor:pointer">⇧ Importer des paramètres<input type="file" accept=".json" style="display:none" onchange="pfImpParametres(this)"></label></div>`)
 +pfCarte('Sauvegarde complète de la base','Copie de toutes les consultations, analyses, chiffrages, devis, mémoires et paramètres. Les fichiers importés (DCE, devis, pièces) restent dans le dossier de données du serveur et se sauvegardent avec lui.','',
  `<div class="card-body pf-edit-actions"><a class="btn sm primary" href="/api/sauvegarde.zip">↓ Télécharger une sauvegarde</a><span class="small muted">À faire au moins une fois par semaine, et avant toute mise à jour.</span></div>`);
}
const pfParamV2Avant=pfParametresV2;
pfParametresV2=function(){
 const o=pfParamOnglet;
 if(o==='regles'||o==='echanges'){pfParamOnglet='entreprise';let h=pfParamV2Avant();pfParamOnglet=o;
  const i=h.indexOf('</div>',h.indexOf('class="pf-tabs"'));const tete=h.slice(0,i).replace('class="on" onclick="pfParamOnglet=\'entreprise\'','class="" onclick="pfParamOnglet=\'entreprise\'');
  return pfParamOnglets(tete+'</div>')+(o==='regles'?pfRegles():pfImportExport())}
 let h=pfParamV2Avant();
 if(o==='systeme')h=h+pfIntegrite();
 if(o==='entreprise')h=h+pfCarte('Identité de SIE','Reportée dans les cadres de réponse des acheteurs et sur les documents produits.','',`<div class="card-body">${pfMemIdentite()}</div>`);
 return pfParamOnglets(h);
};
function pfParamOnglets(h){
 const i=h.indexOf('</div>',h.indexOf('class="pf-tabs"'));if(i<0)return h;
 const plus=[['regles','Règles et modèles'],['echanges','Import / export']].map(([k,l])=>`<button class="${pfParamOnglet===k?'on':''}" onclick="pfParamOnglet='${k}';render()">${l}</button>`).join('');
 return h.slice(0,i)+plus+h.slice(i);
}
PF_VUES.parametres=pfParametresV2;

// ---------------------------------------------------------------------------------------------- contrôle d'intégrité
const pfInteg={donnees:null,charge:false};
function pfIntegCharger(){pfInteg.charge=true;sieJson('/api/integrite').then(r=>{pfInteg.donnees=r;if(state.view==='parametres')render()}).catch(e=>{pfInteg.donnees={erreur:e.message};render()})}
async function pfIntegCorriger(code,cle,libelle,action){
 if(!confirm(`${action} : ${libelle} ?`+(code==='consultation_absente'?'\n\nCes données et leurs fichiers seront effacés définitivement.':'')))return;
 try{await sieJson('/api/integrite/corriger',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({code,cle})});toast('Corrigé.');pfIntegCharger()}catch(e){alert(e.message)}
}
function pfIntegrite(){
 if(!pfInteg.charge)pfIntegCharger();
 const D=pfInteg.donnees,act=`<button class="btn sm" onclick="pfIntegCharger()">↻ Relancer le contrôle</button>`;
 if(!D)return pfCarte('Contrôle de la base','','',`<div class="card-body"><p class="muted">Contrôle en cours…</p></div>`);
 if(D.erreur)return pfCarte('Contrôle de la base','','',`<div class="card-body"><p>${esc(D.erreur)}</p>${act}</div>`);
 const g=D.groupes.filter(x=>x.elements.length);
 return pfCarte('Contrôle de la base','Vérifie que chaque donnée est rattachée à une consultation, un lot, un fournisseur et un fichier qui existent. Rien n’est corrigé sans votre accord.',act,
  `<div class="card-body pf-grid1">${g.length?g.map(x=>`<div><b>${esc(x.titre)}</b> <span class="badge amber">${x.elements.length}</span><p class="pf-note">${esc(x.explication)}</p>
   ${x.elements.slice(0,50).map(e=>`<div class="pf-kv-l"><span>${esc(e.libelle)}<br><small class="muted">${esc(e.detail)}</small></span>${x.action?`<button class="btn sm" onclick='pfIntegCorriger(${JSON.stringify(x.code)},${JSON.stringify(e.cle)},${JSON.stringify(e.libelle).replace(/'/g,"&#39;")},${JSON.stringify(x.action)})'>${esc(x.action)}</button>`:''}</div>`).join('')}
   ${x.elements.length>50?`<p class="small muted">… et ${x.elements.length-50} autre(s).</p>`:''}</div>`).join(''):'<p><span class="badge green">Aucun problème</span> Toutes les données sont rattachées correctement.</p>'}</div>`);
}
