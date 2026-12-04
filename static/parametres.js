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
 if(o==='regles'||o==='echanges'||o==='comptes'){pfParamOnglet='entreprise';let h=pfParamV2Avant();pfParamOnglet=o;
  const i=h.indexOf('</div>',h.indexOf('class="pf-tabs"'));const tete=h.slice(0,i).replace('class="on" onclick="pfParamOnglet=\'entreprise\'','class="" onclick="pfParamOnglet=\'entreprise\'');
  return pfParamOnglets(tete+'</div>')+(o==='regles'?pfRegles():o==='comptes'?pfComptesOnglet():pfImportExport())}
 let h=pfParamV2Avant();
 if(o==='systeme')h=h+(sieMoi.role==='admin'?pfIntegrite():'');
 if(o==='entreprise')h=h+pfCarte('Identité de SIE','Reportée dans les cadres de réponse des acheteurs et sur les documents produits.','',`<div class="card-body">${pfMemIdentite()}</div>`);
 return pfParamOnglets(h);
};
function pfParamOnglets(h){
 const i=h.indexOf('</div>',h.indexOf('class="pf-tabs"'));if(i<0)return h;
 const plus=[['regles','Règles et modèles'],['echanges','Import / export'],...(sieMoi.role==='admin'&&sieMoi.mode!=='aucune'?[['comptes','Comptes']]:[])].map(([k,l])=>`<button class="${pfParamOnglet===k?'on':''}" onclick="pfParamOnglet='${k}';render()">${l}</button>`).join('');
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

// ---------------------------------------------------------------------------------------------- personne connectée
// Pastille en haut à droite : initiales ; un clic ouvre le menu du compte (nom, rôle, déconnexion).
const pfInitiales=n=>(n||'').split(/[\s.]+/).filter(Boolean).slice(0,2).map(x=>x[0]).join('').toUpperCase()||'?';
async function pfDeconnexion(){try{clearTimeout(sieSaveTimer);await siePersist()}catch(e){}await fetch('/api/auth/deconnexion',{method:'POST'});location.href='/connexion'}
function pfMenuCompte(ev){
 ev&&ev.stopPropagation();
 const m=document.getElementById('pf-menu-compte');if(m){m.remove();return}
 const nom=sieMoi.nom||sieMoi.identifiant;
 document.body.insertAdjacentHTML('beforeend',`<div id="pf-menu-compte" class="pf-menu-compte" onclick="event.stopPropagation()">
  <div class="pf-mc-tete"><span class="pf-mc-av">${esc(pfInitiales(nom))}</span><div><b>${esc(nom)}</b><small>${esc(sieMoi.identifiant)}</small></div></div>
  <div class="pf-mc-role"><span class="pf-role pf-role-${esc(sieMoi.role)}">${esc(sieMoi.libelle_role||'')}</span><small>Session de 10 h</small></div>
  ${sieMoi.role==='admin'?`<button class="pf-mc-lien" onclick="pfParamOnglet='comptes';go('parametres');document.getElementById('pf-menu-compte')?.remove()">👥 Gérer les comptes</button>`:''}
  <button class="pf-mc-sortir" onclick="pfDeconnexion()">⏻ Se déconnecter</button></div>`);
}
document.addEventListener('click',()=>document.getElementById('pf-menu-compte')?.remove());
document.addEventListener('keydown',e=>{if(e.key==='Escape')document.getElementById('pf-menu-compte')?.remove()});
const pfStatutAvantMoi=pfStatut;
pfStatut=function(){
 pfStatutAvantMoi();
 if(sieMoi.mode==='aucune')return;
 const nom=sieMoi.nom||sieMoi.identifiant||'';
 const av=document.querySelector('.top-right .avatar');
 if(av&&!av.dataset.compte){av.dataset.compte='1';av.classList.add('pf-av-bouton');av.setAttribute('role','button');av.tabIndex=0;
  av.addEventListener('click',pfMenuCompte);av.addEventListener('keydown',e=>{if(e.key==='Enter')pfMenuCompte(e)})}
 if(av){av.textContent=pfInitiales(nom);av.title=nom+' · '+(sieMoi.libelle_role||'')+' — cliquer pour le menu du compte'}
 const pill=document.querySelector('.top-right .pill');if(pill&&sieLectureSeule()){pill.textContent='● Lecture seule';pill.title='Votre compte consulte sans modifier'}
 const foot=document.querySelector('.side-foot');
 if(foot&&!foot.querySelector('.pf-moi'))foot.insertAdjacentHTML('afterbegin',`<button class="pf-moi" onclick="pfDeconnexion()" title="Se déconnecter">⏻ ${esc(nom)} · Déconnexion</button>`);
};

// ---------------------------------------------------------------------------------------------- comptes (administrateurs)
const pfComptes={donnees:null,charge:false,q:'',form:false,cree:null};
function pfComptesCharger(){pfComptes.charge=true;sieJson('/api/comptes').then(r=>{pfComptes.donnees=r;if(state.view==='parametres')render()}).catch(e=>{pfComptes.donnees={erreur:e.message};render()})}
async function pfCompteMaj(id,champs,msg){try{pfComptes.donnees=await sieJson('/api/comptes/'+encodeURIComponent(id),{method:'PATCH',headers:{'Content-Type':'application/json'},body:JSON.stringify(champs)});toast(msg||'Enregistré.');render()}catch(e){alert(e.message)}}
function pfMdpAleatoire(){const a='abcdefghjkmnpqrstuvwxyzABCDEFGHJKLMNPQRSTUVWXYZ23456789',t=new Uint32Array(16);crypto.getRandomValues(t);return [...t].map((x,i)=>(i&&i%4===0?'-':'')+a[x%a.length]).join('')}
function pfMdpGenerer(){const i=document.getElementById('pf-nc-mdp');if(i){i.value=pfMdpAleatoire();i.type='text';i.select()}}
async function pfCompteCreer(f){
 const d=Object.fromEntries(new FormData(f));
 try{pfComptes.donnees=await sieJson('/api/comptes',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(d)});
  pfComptes.form=false;pfComptes.cree={identifiant:d.identifiant.trim().toLowerCase(),mdp:d.mot_de_passe,role:d.role};render()}catch(e){alert(e.message)}
}
async function pfCompteMdp(id){
 const m=pfMdpAleatoire();
 if(!confirm(`Donner un nouveau mot de passe à ${id} ? Sa session en cours sera fermée.`))return;
 try{pfComptes.donnees=await sieJson('/api/comptes/'+encodeURIComponent(id),{method:'PATCH',headers:{'Content-Type':'application/json'},body:JSON.stringify({mot_de_passe:m})});
  pfComptes.cree={identifiant:id,mdp:m,reinit:true};render()}catch(e){alert(e.message)}
}
function pfDepuis(iso){if(!iso)return 'Jamais connecté';const s=(Date.now()-new Date(iso))/1000;
 if(s<90)return 'À l’instant';if(s<3600)return `Il y a ${Math.round(s/60)} min`;if(s<86400)return `Il y a ${Math.round(s/3600)} h`;if(s<86400*30)return `Il y a ${Math.round(s/86400)} j`;return new Date(iso).toLocaleDateString('fr-FR')}
function pfComptesOnglet(){
 if(!pfComptes.charge)pfComptesCharger();
 const D=pfComptes.donnees;if(!D)return pfCarte('Comptes','','','<div class="card-body"><p class="muted">Chargement…</p></div>');
 if(D.erreur)return pfCarte('Comptes','','',`<div class="card-body"><p>${esc(D.erreur)}</p></div>`);
 const R=D.roles,loc=D.mode==='locale',q=pfComptes.q.trim().toLowerCase();
 const L=D.comptes.filter(c=>!q||(c.nom+' '+c.identifiant+' '+c.email).toLowerCase().includes(q));
 const n=r=>D.comptes.filter(c=>c.actif&&c.role===r).length;
 const resume=`<div class="pf-cpt-resume">${Object.entries(R).map(([k,l])=>`<div><b>${n(k)}</b><span class="pf-role pf-role-${k}">${esc(l)}</span></div>`).join('')}<div><b>${D.comptes.filter(c=>!c.actif).length}</b><span class="pf-role pf-role-off">Accès coupé</span></div></div>`;
 const cree=pfComptes.cree?`<div class="pf-cpt-cree"><b>${pfComptes.cree.reinit?'Nouveau mot de passe':'Compte créé'} : ${esc(pfComptes.cree.identifiant)}</b>
   <p>Transmettez ce mot de passe à la personne de vive voix ou par un canal sûr (pas par e-mail). Il ne sera plus affiché.</p>
   <div class="pf-cpt-mdp"><code>${esc(pfComptes.cree.mdp)}</code><button class="btn sm" onclick="navigator.clipboard.writeText(${esc(JSON.stringify(pfComptes.cree.mdp))}).then(()=>toast('Copié.'))">Copier</button><button class="btn sm ghost" onclick="pfComptes.cree=null;render()">C’est noté</button></div></div>`:'';
 const form=loc&&pfComptes.form?`<form class="pf-cpt-form" onsubmit="event.preventDefault();pfCompteCreer(this)" autocomplete="off">
   <div class="pf-grid3"><label class="pf-f"><span>Identifiant</span><input class="field" name="identifiant" required placeholder="ex. j.dupont" pattern="[A-Za-z0-9][A-Za-z0-9._\-]{0,63}"></label>
   <label class="pf-f"><span>Nom affiché</span><input class="field" name="nom" placeholder="Jean Dupont"></label>
   <label class="pf-f"><span>E-mail (facultatif)</span><input class="field" name="email" type="email"></label></div>
   <span class="pf-f"><span>Rôle</span></span><div class="pf-cpt-roles">${Object.entries(R).map(([k,l])=>`<label class="pf-cpt-role"><input type="radio" name="role" value="${k}" ${k==='charge'?'checked':''}><b>${esc(l)}</b><small>${{admin:'Paramètres, comptes, suppressions, sauvegardes',charge:'Prépare les réponses : DCE, chiffrage, mémoire, dossier',lecture:'Consulte tout, ne modifie rien'}[k]}</small></label>`).join('')}</div>
   <label class="pf-f"><span>Mot de passe (12 caractères minimum)</span><div class="pf-cpt-mdp"><input class="field" id="pf-nc-mdp" name="mot_de_passe" type="password" minlength="12" required autocomplete="new-password"><button type="button" class="btn sm" onclick="pfMdpGenerer()">Générer</button></div></label>
   <div class="pf-row-end"><button type="button" class="btn sm ghost" onclick="pfComptes.form=false;render()">Annuler</button><button class="btn sm primary" type="submit">Créer le compte</button></div></form>`:'';
 const info=loc?'':`<div class="pf-cpt-info"><b>Comptes Windows.</b> Pour donner accès à quelqu’un, ajoutez-le dans l’annuaire à l’un de ces groupes ; il apparaît ici à sa première connexion.
   <div class="pf-cpt-groupes">${Object.entries(R).map(([k,l])=>`<span><span class="pf-role pf-role-${k}">${esc(l)}</span> <code>${esc(D.groupes[k])}</code></span>`).join('')}</div></div>`;
 const ligne=c=>{const moi=c.identifiant===D.moi;return `<div class="pf-cpt-ligne ${c.actif?'':'off'}">
   <span class="pf-mc-av">${esc(pfInitiales(c.nom||c.identifiant))}</span>
   <div class="pf-cpt-qui"><b>${esc(c.nom||c.identifiant)}${moi?' <span class="muted">(vous)</span>':''}</b><small>${esc(c.identifiant)}${c.email?' · '+esc(c.email):''} · ${c.source==='locale'?'compte local':'compte Windows'}</small></div>
   <div>${c.source==='locale'&&!moi?`<select class="field pf-cpt-sel" onchange="pfCompteMaj('${esc(c.identifiant)}',{role:this.value},'Rôle modifié.')">${Object.entries(R).map(([k,l])=>`<option value="${k}" ${c.role===k?'selected':''}>${esc(l)}</option>`).join('')}</select>`:`<span class="pf-role pf-role-${esc(c.role)}">${esc(R[c.role]||c.role)}</span>`}</div>
   <small class="muted pf-cpt-date" title="${esc(c.derniere_connexion||'')}">${c.actif?esc(pfDepuis(c.derniere_connexion)):'<span class="pf-role pf-role-off">Accès coupé</span>'}</small>
   <div class="pf-cpt-actions">${c.source==='locale'?`<button class="btn sm ghost" onclick="pfCompteMdp('${esc(c.identifiant)}')">Nouveau mot de passe</button>`:''}
    ${moi?'':`<button class="btn sm ${c.actif?'ghost danger-t':''}" onclick="pfCompteMaj('${esc(c.identifiant)}',{actif:${c.actif?'false':'true'}},'${c.actif?'Accès coupé : la personne est déconnectée.':'Accès rétabli.'}')">${c.actif?'Couper l’accès':'Rétablir'}</button>`}</div></div>`};
 return pfCarte('Comptes',loc?'Comptes locaux (essai sans annuaire Windows). Sur le serveur de SIE, les comptes viendront de Windows.':'Personnes qui ont accès à l’outil. « Couper l’accès » retire l’accès à l’outil sans toucher au compte Windows.',
  loc&&!pfComptes.form?`<button class="btn primary sm" onclick="pfComptes.form=true;pfComptes.cree=null;render()">＋ Nouveau compte</button>`:'',
  `<div class="card-body pf-grid1">${resume}${cree}${form}${info}
   <input class="field" data-k="cpt-q" placeholder="Rechercher un nom, un identifiant…" value="${pfAttr(pfComptes.q)}" oninput="pfComptes.q=this.value;render()">
   <div class="pf-cpt-liste">${L.map(ligne).join('')||'<p class="muted">Aucun compte.</p>'}</div></div>`);
}
// ---------------------------------------------------------------------------------------------- écrans en lecture seule
// Le serveur refuse toute modification d'un compte « Lecture seule » ; ici, l'écran le montre : champs grisés,
// boutons d'action désactivés. Restent actifs : navigation, onglets, recherche, filtres, tris, exports et téléchargements.
const PF_LECTURE_OK=/go\(|pfOuvrir|nglet|[Oo]uvert|[Ff]iltre|\.q=|query|[Tt]ri\b|[Tt]rier|[Rr]echerch|[Ii]mprim|[Ee]xport|[Tt][ée]l[ée]charg|location\.href|window\.open|pfIntegCharger|pfDeconnexion|sieSearchArchives|render\(\)\s*$/;
function pfVerrouLecture(){
 const app=document.getElementById('app');if(!app||!sieLectureSeule())return;
 if(!app.querySelector('.pf-lecture-bandeau'))app.insertAdjacentHTML('afterbegin','<div class="pf-lecture-bandeau">👁 <b>Lecture seule</b> — votre compte consulte sans pouvoir modifier. Pour un accès en modification, demandez à un administrateur.</div>');
 for(const el of app.querySelectorAll('input,select,textarea')){
  const h=(el.getAttribute('oninput')||'')+(el.getAttribute('onchange')||'');
  if(el.type==='search'||/[Rr]echerch/.test(el.placeholder||'')||(h&&PF_LECTURE_OK.test(h)&&!/Persist|QueueSave|sieJson|fetch|Enr\(|Maj\(|Set\(|Edit/.test(h)))continue;
  el.disabled=true;el.title='Lecture seule';
 }
 for(const b of app.querySelectorAll('button,label.btn')){
  const h=b.getAttribute('onclick')||'';
  if(h&&PF_LECTURE_OK.test(h)&&!/Supprim|Suppr|Persist|QueueSave|Ajout|Creer|Créer|Enr\(|Maj\(|Valider|valider|Retenir|Importer/.test(h))continue;
  if(b.closest('.pf-tabs'))continue;
  b.disabled=true;b.title='Lecture seule';b.classList.add('pf-lecture-off');
 }
}
const pfRenderAvantLecture=render;
render=function(){pfRenderAvantLecture();try{pfVerrouLecture()}catch(e){console.warn('Lecture seule',e)}};
