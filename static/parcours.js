/* SIE-Tender-AI — parcours V3 (cahier des charges SIE, décembre 2026).
   Chargé en dernier. Huit étapes : pièces du DCE, sélection des lots, analyse et synthèse, questions à la maîtrise
   d'ouvrage, affaires similaires (RAG), équipe projet, planning, mémoire technique.
   Les modules retirés du parcours (fiche GO / NO GO, chiffrage, fournisseurs, prix, DPGF, dossier & dépôt) ne sont plus
   accessibles depuis l'interface ; leur code et leurs données sont conservés tant que SIE n'a pas validé leur suppression. */
'use strict';

// ---------------------------------------------------------------------------------------------- étapes
PF_ETAPES.splice(0,PF_ETAPES.length,
 ['dce','Pièces du DCE'],['lots','Sélection des lots'],['analyse','Analyse et synthèse'],['questions','Questions à la MOA'],
 ['rag','Affaires similaires'],['equipe','Équipe projet'],['planning','Planning prévisionnel'],['memoire','Mémoire technique']);
Object.assign(PF_TITRES,Object.fromEntries(PF_ETAPES));
const PF_RETIRES=new Set(['fiche','metres','demandes','fournisseurs','dpgf','final','documents','chiffrage']);

const pfV3={};   // état des nouvelles étapes par consultation, renseigné par leurs modules
const pfCodeLot=l=>String(l.code||String(l.numero||'').replace(/^\D+/,'')).replace(/^0+(?=\d)/,'');
const pfFicheV3=id=>state.fiches[id]||(state.fiches[id]=Object.assign(ficheData(),{reference:id}));
function pfLotsRetenus(id){const f=state.fiches[id]||{};return (f.lots||[]).filter(l=>l.retenu)}
function pfPerimetreOk(id){const f=state.fiches[id]||{};return !!f.nonAlloti||pfLotsRetenus(id).length>0}

// Avancement de chaque étape. Les étapes encore en développement restent « à faire ».
const pfEtatsV2=pfEtats;
pfEtats=function(id){
 const e=pfEtatsV2(id),f=state.fiches[id]||{};
 const v3=pfV3[id]||{};
 return {...e,
  lots:pfPerimetreOk(id)?'fait':((f.lots||[]).length?'encours':'afaire'),
  questions:pfEtatQuestions(id),rag:v3.rag||'afaire',equipe:pfEtatEquipe(id)};
};
pfProchaine=function(id){const e=pfEtats(id);return PF_ETAPES.find(([k])=>e[k]!=='fait')||null};

// ---------------------------------------------------------------------------------------------- navigation
renderNav=function(){
 const nav=document.getElementById('nav');if(!nav)return;const c=pfCas(),e=c?pfEtats(c.id):{};
 const b=(v,ic,l,extra='')=>`<button class="${state.view===v?'active':''}" onclick="go('${v}')"><span class="ico">${ic}</span><span style="flex:1">${l}</span>${extra}</button>`;
 nav.innerHTML=b('dashboard','▦','Tableau de bord')+b('affaires','▤','Consultations',`<span class="pf-count">${pfToutes().length}</span>`)
  +(c?`<div class="navtitle">Traitement de la consultation</div><div class="navtitle pf-navcase" title="${esc(c.name||'')}">${esc(pfRef(c))}</div>`
   +PF_ETAPES.map(([k,l],i)=>b(k,String(i+1),l,`<span class="pf-dot ${e[k]}">${PF_PICTO[e[k]]}</span>`)).join(''):'')
  +`<div class="navtitle">Administration</div>`+b('parametres','⚙','Paramètres');
 const crumb=document.getElementById('crumb');if(crumb)crumb.textContent=(PF_TITRES[state.view]||'')+(c&&!['dashboard','affaires','parametres'].includes(state.view)?' · '+pfRef(c):'');
};

// Barre de la consultation : lots retenus à la place de la décision GO / NO GO
pfBarre=function(){
 const c=pfCas();if(!c)return '';const e=pfEtats(c.id),ech=pfEcheance(c),f=state.fiches[c.id]||{};
 const lots=f.nonAlloti?'Marché non alloti':pfLotsRetenus(c.id).map(l=>l.numero).join(', ');
 return `<section class="pf-bar"><div class="pf-bar-top">
  <select class="field pf-select" onchange="pfChoisir(this.value)" aria-label="Consultation active">${pfToutes().map((x,i)=>`<option value="${i}" ${i===state.selected?'selected':''}>${esc(x.id)} · ${esc(x.name||'')}</option>`).join('')}</select>
  <div class="pf-meta"><span>${esc(c.client||'Acheteur non trouvé')}</span><span>Remise : <b>${esc(ech.txt)}</b> ${pfBadgeJ(ech.j)}</span>${lots?`<span class="badge blue">${esc(lots)}</span>`:'<span class="badge amber">Lots à sélectionner</span>'}</div></div>
  <div class="pf-steps">${PF_ETAPES.map(([k,l],i)=>`<button class="pf-step ${e[k]} ${state.view===k?'on':''}" onclick="go('${k}')" title="${esc(l)}"><i>${e[k]==='fait'?'✓':i+1}</i><span>${esc(l)}</span></button>`).join('')}</div></section>`;
};

// ---------------------------------------------------------------------------------------------- tableau de bord
function pfDateQuestions(id){
 const a=(sieAnalyses[id]||{}).analyse,c=a&&a.fiche&&a.fiche.date_limite_questions;
 const brut=(c&&c.statut==='extrait'&&c.valeur)||(state.fiches[id]||{}).questions||'';
 const d=pfDate(brut);if(!d)return {txt:brut?String(brut):'—',j:null};
 return {txt:d.toLocaleDateString('fr-FR'),j:Math.ceil((d-new Date(new Date().toDateString()))/864e5)};
}
function pfDashboardV3(){
 const all=pfToutes();
 if(!all.length)return pfTete('Bienvenue','Importez un DCE pour démarrer une consultation.')+pfAccueilV3();
 if(all.some(c=>!pfResume[c.id]))pfRafraichirResume();
 const L=all.map((c,i)=>({c,i,e:pfEtats(c.id),ech:pfEcheance(c),q:pfDateQuestions(c.id),st:pfStatutCas(c),f:state.fiches[c.id]||{}}));
 const enCours=L.filter(x=>x.st==='En préparation');
 const urgentes=enCours.filter(x=>x.ech.j!=null&&x.ech.j>=0&&x.ech.j<=7);
 const questions=enCours.filter(x=>x.q.j!=null&&x.q.j>=0&&x.q.j<=7);
 const alertes=enCours.reduce((s,x)=>s+x.e._ouvertes,0);
 const hist=L.filter(x=>x.st!=='En préparation');
 enCours.sort((a,b)=>(a.ech.j??9999)-(b.ech.j??9999));
 const avance=e=>PF_ETAPES.filter(([k])=>e[k]==='fait').length;
 const lotsTxt=x=>x.f.nonAlloti?'Non alloti':(x.f.lots||[]).filter(l=>l.retenu).map(l=>l.numero).join(', ')||'<span class="pf-warn">À sélectionner</span>';
 const ligne=x=>{const p=pfProchaine(x.c.id);return `<tr class="clickrow" onclick="pfOuvrir(${x.i})">
  <td><div class="pf-ref">${esc(pfRef(x.c))}</div><div class="pf-sub">${esc(x.c.name||((pfAnaResume||{})[x.c.id]||{}).objet||'')}</div><div class="pf-sub muted">${esc(x.c.client||'')}</div></td>
  <td>${lotsTxt(x)}</td>
  <td class="nowrap">${esc(x.ech.txt)}<div>${x.st==='En préparation'?pfBadgeJ(x.ech.j):pfBadgeStatut(x.c)}</div></td>
  <td class="nowrap">${esc(x.q.txt)}<div>${x.q.j!=null&&x.st==='En préparation'?(x.q.j<0?'<span class="badge gray">Passée</span>':pfBadgeJ(x.q.j)):''}</div></td>
  <td><div class="pf-mini">${PF_ETAPES.map(([k,l])=>`<i class="${x.e[k]}" title="${esc(l)}"></i>`).join('')}</div><div class="pf-sub">${((pfAnaResume||{})[x.c.id]||{}).a_actualiser?'<span class="badge amber">Additif à analyser</span> ':''}${avance(x.e)}/${PF_ETAPES.length}${x.e._ouvertes?` · <span class="pf-warn">${x.e._ouvertes} alerte(s)</span>`:''}</div></td>
  <td class="right">${x.st==='En préparation'&&x.ech.j!=null&&x.ech.j<0?`<select class="field sm" onclick="event.stopPropagation()" onchange="pfChangerStatut(${x.i},this.value)"><option>Remise passée : statut ?</option>${PF_STATUTS.slice(1).map(s=>`<option>${s}</option>`).join('')}</select>`:p&&x.st==='En préparation'?`<button class="btn sm" onclick="event.stopPropagation();pfOuvrir(${x.i},'${p[0]}')">${esc(p[1])} →</button>`:''}</td></tr>`};
 const table=rows=>`<div class="table-wrap"><table class="pf-table"><thead><tr><th>Consultation</th><th>Lots retenus</th><th>Remise des offres</th><th>Limite des questions</th><th>Avancement</th><th></th></tr></thead><tbody>${rows.map(ligne).join('')}</tbody></table></div>`;
 const jour=new Date().toLocaleDateString('fr-FR',{weekday:'long',day:'numeric',month:'long'});
 return pfTete('Tableau de bord',`${jour.charAt(0).toUpperCase()+jour.slice(1)} · ${enCours.length} consultation(s) en préparation`,`<button class="btn primary" onclick="pfNouveau=true;go('affaires')">＋ Nouvelle consultation</button>`)
 +`<div class="pf-kpis">
  <div class="pf-kpi"><span>En préparation</span><b>${enCours.length}</b><small>${all.length} au total</small></div>
  <div class="pf-kpi ${urgentes.length?'warn':''}"><span>Remises sous 7 jours</span><b>${urgentes.length}</b><small>${urgentes.length?esc(urgentes.map(x=>pfRef(x.c)).join(', ')):'Aucune urgence'}</small></div>
  <div class="pf-kpi ${questions.length?'warn':''}"><span>Questions à transmettre sous 7 jours</span><b>${questions.length}</b><small>${questions.length?esc(questions.map(x=>pfRef(x.c)).join(', ')):'Aucune échéance proche'}</small></div>
  <div class="pf-kpi ${alertes?'warn':''}"><span>Alertes ouvertes</span><b>${alertes}</b><small>Points de vigilance des DCE en cours</small></div></div>`
 +pfCarte('En préparation','Triées par date de remise. Cliquez une ligne pour ouvrir la consultation à sa prochaine étape.','',enCours.length?table(enCours):pfVide('Aucune consultation en préparation.',`<button class="btn" onclick="pfNouveau=true;go('affaires')">＋ Nouvelle consultation</button>`))
 +(hist.length?`<details class="pf-fold"><summary>Historique : déposées, gagnées, perdues ou abandonnées (${hist.length})</summary>${table(hist)}</details>`:'');
}
function pfAccueilV3(){
 return `<section class="card"><div class="card-body pf-empty"><h3>Commencez par importer un DCE</h3><p>Une consultation par appel d’offres. L’outil vous accompagne dans la préparation de la réponse technique :</p>
 <ol class="pf-ol">${PF_ETAPES.map(([,l])=>`<li>${esc(l)}</li>`).join('')}</ol><button class="btn primary" onclick="pfNouveau=true;go('affaires')">＋ Importer un DCE</button></div></section>`;
}

// ---------------------------------------------------------------------------------------------- étape 2 : sélection des lots
async function pfLotsIdentifier(){await pfAnalyser();pfSyncFiche(sieCurrentId());render()}
function pfNonAlloti(v){const f=pfFicheV3(sieCurrentId());f.nonAlloti=!!v;if(v)(f.lots||[]).forEach(l=>l.retenu=false);sieQueueSave();render()}
function pfLotsTous(v){const f=pfFicheV3(sieCurrentId());(f.lots||[]).forEach(l=>l.retenu=!!v);if(v)f.nonAlloti=false;sieQueueSave();render()}
function pfLotCocher(i,v){const f=pfFicheV3(sieCurrentId());f.lots[i].retenu=!!v;if(v)f.nonAlloti=false;sieQueueSave();render()}
function pfLots(){
 const id=sieCurrentId(),f=pfFicheV3(id),a=sieAnalyses[id];
 const nbDce=((sieFileCache[id]||[]).filter(x=>x.category==='dce')).length||(pfResume[id]||{}).fichiers?.filter(x=>x.category==='dce').length||0;
 if(!a){sieAnalyses[id]={chargement:true};sieLoadAnalyse(id).then(()=>{pfSyncFiche(id);if(state.view==='lots')render()})}
 else if(a.analyse)pfSyncFiche(id);
 const tete=pfTete('Sélection des lots','Les lots sont repérés dans le DCE. Cochez ceux auxquels SIE répond : l’analyse, les questions, l’équipe, le planning et le mémoire porteront sur cette sélection. Les pièces communes et les autres lots restent lus pour les interfaces.',
  a&&a.analyse?`<button class="btn primary" onclick="go('analyse')" ${pfPerimetreOk(id)?'':'disabled'}>Analyse et synthèse →</button>`:'');
 if(a&&a.chargement)return tete+pfCarte('Lecture des lots…','','',pfVide('<span class="pf-spin"></span> Chargement de l’analyse du DCE.'));
 if(!a||!a.analyse)return tete+pfCarte('Lots non identifiés','','',pfVide(nbDce?'Le DCE est importé : lancez l’identification des lots (lecture du règlement de consultation et des pièces).':'Importez d’abord le DCE.',
  nbDce?`<button class="btn primary" ${pfOccupe.analyse?'disabled':''} onclick="pfLotsIdentifier()">${pfOccupe.analyse?'<span class="pf-spin"></span> Lecture du DCE…':'⌕ Identifier les lots'}</button>`:`<button class="btn primary" onclick="go('dce')">Importer le DCE →</button>`));
 const lots=f.lots||[],nbRet=lots.filter(l=>l.retenu).length;
 const liste=lots.length?`<div class="table-wrap"><table class="pf-table"><thead><tr><th style="width:90px">Répondre</th><th style="width:120px">Lot</th><th>Intitulé</th></tr></thead><tbody>${lots.map((l,i)=>{const sie=pfEstLotSIE(l.intitule);
   return `<tr class="${l.retenu?'pf-sel':''}"><td class="center"><input type="checkbox" class="pf-check-lg" ${l.retenu?'checked':''} onchange="pfLotCocher(${i},this.checked)"></td><td class="nowrap"><b>${esc(l.numero)}</b></td><td>${esc(l.intitule)} ${sie?'<span class="badge green" title="Intitulé correspondant au métier de SIE">Métier SIE</span>':''}</td></tr>`}).join('')}</tbody></table></div>`
  :pfVide('Aucun lot trouvé dans le DCE. S’il s’agit d’un marché non alloti, indiquez-le ci-dessous ; sinon, vérifiez le règlement de consultation.');
 const actions=lots.length?`<button class="btn sm" onclick="pfLotsTous(true)">Tout cocher</button><button class="btn sm ghost" onclick="pfLotsTous(false)">Tout décocher</button>`:'';
 return tete+pfCarte(`Lots du marché (${lots.length})`,lots.length?`${nbRet} lot(s) retenu(s). La sélection reste modifiable à tout moment.`:'',actions,liste
  +`<div class="card-body"><label class="pf-f" style="flex-direction:row;align-items:center;gap:10px"><input type="checkbox" class="pf-check-lg" ${f.nonAlloti?'checked':''} onchange="pfNonAlloti(this.checked)"><span>Marché non alloti : SIE répond à l’ensemble du marché</span></label></div>`)
  +(pfPerimetreOk(id)?'':`<p class="pf-note">Sélectionnez au moins un lot (ou indiquez un marché non alloti) pour passer à l’analyse.</p>`);
}

// ---------------------------------------------------------------------------------------------- étapes en cours de développement
function pfEtapeAVenir(titre,desc,points){
 return pfTete(titre,desc)+pfCarte('Étape en cours de développement','Cette étape du nouveau parcours arrive dans une prochaine version. Voici ce qu’elle fera.','',
  `<div class="card-body"><ul class="pf-ol">${points.map(p=>`<li>${esc(p)}</li>`).join('')}</ul></div>`);
}
const pfRagV3=()=>pfEtapeAVenir('Affaires similaires','Les affaires passées de SIE les plus proches de cette consultation, trouvées dans les archives par le moteur de l’équipe 1.',
 ['Recherche par nature des travaux, lots, typologie, contraintes, phasage et délais','Pour chaque affaire : similitudes, documents exploitables et justification','Sélection ou rejet des références par SIE']);


// ---------------------------------------------------------------------------------------------- étape 1 : consultation créée par l'import du DCE (F0) et additifs (F1)
// Plus de saisie manuelle : on dépose le DCE, l'outil crée la consultation, lit le DCE et renseigne la référence, l'objet,
// l'acheteur et les dates. Chaque import suivant (additif, nouvelle version, réponses aux questions) est historisé ;
// l'analyse est signalée « à actualiser » et ses changements (date de remise, lots…) sont affichés après relecture.
const pfRef=c=>c?(c.reference||c.id):'';
let pfCreation=null;   // {id, etape} pendant la création d'une consultation
const PF_NATURES={initial:'DCE initial',complement:'Complément du DCE',additif:'Additif',version:'Nouvelle version du DCE',reponses:'Réponses aux questions'};
const PF_CLES_VERSION=[['reference','Référence'],['objet','Objet'],['acheteur','Acheteur'],['date_limite','Remise des offres'],['date_limite_questions','Limite des questions'],['visite','Visite'],['lots','Lots']];
function pfNouvelId(){
 const d=new Date(),p=n=>String(n).padStart(2,'0'),b=`AO-${String(d.getFullYear()).slice(2)}${p(d.getMonth()+1)}${p(d.getDate())}-${p(d.getHours())}${p(d.getMinutes())}`;
 const ex=new Set(pfToutes().map(c=>c.id));let id=b,k=2;while(ex.has(id))id=b+'-'+k++;return id;
}
function pfCreerVide(){
 const id=pfNouvelId();
 sieSaveContext();state.newCases.push({id,name:'',client:'',deadline:'',lot:'',amount:0,progress:0,status:'En préparation',autoCree:true,auto:{},versions:[]});
 state.selected=cases.length+state.newCases.length-1;
 state.docs=initialDocs.map(d=>({...d,received:false,validated:false,required:'À vérifier',origin:'À vérifier dans le RC'}));
 state.lines=[];state.quotes=[];state.validations={tech:false,finance:false,admin:false};
 sieOffers=[];sieSelected={};sieAlerts=[];sieSaveContext();sieQueueSave();
 return id;
}
const pfCasParId=id=>pfToutes().find(c=>c.id===id);
const pfNbDce=id=>(sieFileCache[id]||[]).filter(f=>f.category==='dce'&&!/\.zip$/i.test(f.relpath)).length;
// Valeurs clés de l'analyse, pour comparer avant et après un additif
function pfCles(id){
 const f=(((sieAnalyses[id]||{}).analyse)||{}).fiche;if(!f)return null;
 const v=k=>{const c=f[k]||{};if(c.statut!=='extrait')return '';return k==='visite'?(c.valeur==='oui'?'Obligatoire':'Non obligatoire')+((c.creneaux||[]).length?' : '+c.creneaux.join(' ; '):''):String(c.valeur||'')};
 const o={};for(const [k] of PF_CLES_VERSION)o[k]=k==='lots'?((f.lots||{}).valeur||[]).map(l=>l.numero).join(', '):v(k);return o;
}
// Renseigne la consultation à partir du DCE. Une valeur corrigée à la main n'est jamais écrasée.
function pfRemplir(id){
 const c=pfCasParId(id),fi=(sieAnalyses[id]||{}).fiche_interface;if(!c||!c.autoCree||!fi)return;
 c.auto=c.auto||{};const date=(String(fi.dateLimite||'').match(/\d{1,2}\/\d{1,2}\/\d{4}/)||[''])[0];
 for(const [k,v] of [['reference',fi.reference],['name',fi.objet],['client',fi.acheteur],['deadline',date]])
  if(v&&(!c[k]||c[k]===c.auto[k])){c[k]=v;c.auto[k]=v}
 sieQueueSave();
}
function pfDiffVersion(id){
 const c=pfCasParId(id),apres=pfCles(id);if(!c||!apres)return;
 const v=(c.versions||[]).filter(x=>x.avant&&!x.changements).pop();if(!v)return;
 v.changements=PF_CLES_VERSION.filter(([k])=>(v.avant[k]||'')!==(apres[k]||'')).map(([k,l])=>({champ:l,avant:v.avant[k]||'—',apres:apres[k]||'—'}));
 v.analyse=new Date().toISOString();sieQueueSave();
}
// Toute analyse (bouton, création, actualisation) renseigne la consultation et date la version
const pfScanV2=sieScanDce;
sieScanDce=async function(){
 const id=sieCurrentId();await pfScanV2();const a=sieAnalyses[id];
 if(a&&a.analyse){a.dce_apres=[];delete a.perimee;pfRemplir(id);pfDiffVersion(id);delete pfResume[id];if(typeof pfAnaResumeRecharger==='function')pfAnaResumeRecharger();render()}
};
// Chaque import dans le DCE est une version : initiale, complément, additif, nouvelle version, réponses aux questions
const pfDceConfirmV2=dceConfirm;
dceConfirm=async function(){
 const id=sieCurrentId(),c=pfCas();if(!(state.dcePending||[]).length)return pfDceConfirmV2();
 await sieFetchFiles(id).catch(()=>{});const avant=pfNbDce(id);
 const nature=avant?(state.pfNature||'additif'):'initial',vs=c.versions||(c.versions=[]);
 const rang=vs.filter(x=>x.nature===nature).length+1,libre=String(state.pfNatureLibelle||'').trim();
 const libelle=libre||(nature==='additif'?'Additif n°'+rang:PF_NATURES[nature]+(rang>1&&nature!=='initial'?' n°'+rang:''));
 const entree={nature,libelle,date:new Date().toISOString(),avant:avant?pfCles(id):null};
 await pfDceConfirmV2();
 await sieFetchFiles(id).catch(()=>{});entree.fichiers=Math.max(0,pfNbDce(id)-avant);
 if(entree.fichiers||!avant)vs.push(entree);
 state.pfNature='';state.pfNatureLibelle='';sieQueueSave();
 if(avant&&sieAnalyses[id]&&sieAnalyses[id].analyse){await sieLoadAnalyse(id);toast(libelle+' importé : l’analyse est à actualiser.')}
 render();
};
// Nouvelle consultation : fichiers choisis sur le poste, ou dossier déposé dans le dossier d'import du serveur
async function pfNouvelleDepuisDce(files,depuisServeur){
 if(pfCreation)return;const liste=files?[...files]:[];if(!liste.length&&!depuisServeur)return;
 const id=pfCreerVide();pfNouveau=false;pfCreation={id,etape:'Import du DCE…'};state.view='dce';render();
 try{
  if(depuisServeur){
   const b=await sieJson('/api/files/'+encodeURIComponent(id)+'/import-serveur',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({chemin:depuisServeur,category:'dce'})});
   await sieFetchFiles(id);(pfCasParId(id).versions||[]).push({nature:'initial',libelle:'DCE initial',date:new Date().toISOString(),fichiers:pfNbDce(id),avant:null});
   if(b.erreurs&&b.erreurs.length)alert('Points à vérifier pendant l’import :\n'+b.erreurs.slice(0,15).join('\n'));
  }else{
   siePendingFiles=liste;state.dcePending=liste.map(f=>({path:f.webkitRelativePath||f.name,size:f.size,type:f.type||'inconnu'}));
   await dceConfirm();
  }
  if(!pfNbDce(id)){toast('Aucune pièce importée : choisissez à nouveau le DCE.');return}
  pfCreation.etape='Lecture du DCE : pièces, lots, dates et acheteur…';render();
  await pfAnalyser();pfRemplir(id);
  const c=pfCasParId(id);toast(`Consultation créée : ${pfRef(c)}${c.name?' · '+c.name.slice(0,60):''}`);
 }catch(e){alert('Création interrompue : '+e.message+'\nLa consultation '+id+' est conservée : vous pouvez reprendre l’import depuis « Pièces du DCE ».')}
 finally{pfCreation=null;sieQueueSave();render()}
}
function pfCarteNouvelleV3(){
 const el=(pfImportServeur&&pfImportServeur.elements)||[];if(pfImportServeur===null)pfChargerImportServeur();
 const fichiers=`<input type="file" multiple style="display:none" onchange="pfNouvelleDepuisDce(this.files)">`;
 return pfCarte('Nouvelle consultation','Déposez le DCE tel que reçu de l’acheteur : dossier complet, fichiers ou archive ZIP. La consultation est créée automatiquement ; la référence, l’objet, l’acheteur et les dates (remise des offres, visite, questions) sont lus dans le DCE, avec leur source.','',
  `<div class="card-body"><div class="pf-drop" ondragover="event.preventDefault();this.classList.add('on')" ondragleave="this.classList.remove('on')" ondrop="event.preventDefault();this.classList.remove('on');pfNouvelleDepuisDce(event.dataTransfer.files)">
  <b>Glissez ici les fichiers ou le ZIP du DCE</b><span class="muted">ou</span>
  <div class="pf-inline"><label class="btn primary" style="cursor:pointer">⇧ Choisir le dossier du DCE<input type="file" webkitdirectory multiple style="display:none" onchange="pfNouvelleDepuisDce(this.files)"></label><label class="btn" style="cursor:pointer">⇧ Fichiers ou ZIP${fichiers}</label></div></div>
  ${el.length?`<div class="pf-sub" style="margin:14px 0 6px">Ou à partir d’un dossier déposé sur le serveur (${esc(pfImportServeur.dossier||'')}) :</div><div class="pf-files">${el.map(e=>`<div class="pf-filerow"><span class="pf-ext ${e.type==='dossier'?'':'zip'}">${e.type==='dossier'?'DOS':pfIcone(e.nom)}</span><div class="pf-filename"><b>${esc(e.nom)}</b><small>${e.fichiers} fichier(s) · ${sieNiceSize(e.octets)}</small></div><button class="btn sm primary" ${pfCreation?'disabled':''} onclick="pfNouvelleDepuisDce(null,${pfJs(e.nom)})">Créer la consultation</button></div>`).join('')}</div>`:''}
  <p class="pf-note">Rien n’est à saisir. Les informations lues restent modifiables ; une valeur corrigée à la main n’est jamais remplacée par une nouvelle lecture.</p></div>`);
}
// Bandeau commun : additif importé après la dernière analyse
function pfAActualiser(id){const a=sieAnalyses[id];return a&&a.analyse?((a.dce_apres||[]).length||(a.perimee?1:0)):0}
async function pfActualiser(){await pfAnalyser()}
const pfBarreV3=pfBarre;
pfBarre=function(){
 const c=pfCas();if(!c)return '';const id=c.id,n=pfAActualiser(id);
 if(!sieAnalyses[id]&&!pfBarre.charge?.[id]){(pfBarre.charge=pfBarre.charge||{})[id]=1;sieLoadAnalyse(id).then(render)}
 const der=(c.versions||[]).filter(v=>v.nature!=='initial').pop();
 return pfBarreV3().replace(/<select class="field pf-select"[\s\S]*?<\/select>/,m=>m.replace(/>([^<>]*?) · /g,(x,ref)=>{const k=pfCasParId(ref);return '>'+esc(k?pfRef(k):ref)+' · '}))
  +(n?`<div class="callout pf-actualiser"><span>⚠ <b>${n} pièce(s) ajoutée(s) au DCE</b>${der?' ('+esc(der.libelle)+')':''} depuis la dernière analyse. L’analyse, les lots et les alertes ne les prennent pas encore en compte.</span><button class="btn sm primary" ${pfOccupe.analyse?'disabled':''} onclick="pfActualiser()">${pfOccupe.analyse?'<span class="pf-spin"></span> Lecture…':'↻ Actualiser l’analyse'}</button></div>`:'');
};
// Page « Pièces du DCE » : informations lues, versions, et choix de la nature d'un nouvel import
function pfInfosLues(id){
 const f=(((sieAnalyses[id]||{}).analyse)||{}).fiche;if(!f)return '';
 const ligne=(k,l)=>{const c=f[k]||{},ok=c.statut==='extrait';let v=c.valeur;
  if(k==='visite'&&ok)v=(v==='oui'?'Obligatoire':'Non obligatoire')+((c.creneaux||[]).length?' — '+c.creneaux.join(' ; '):'');
  return `<div class="pf-lu-l"><span>${l}</span><div>${ok?`${esc(v)} ${c.corrige?'<span class="badge blue">Corrigé</span>':''} ${c.saisie?'':sieSrc(c)}`:'<span class="badge amber">Non trouvé</span>'} <button class="pf-lienbtn" onclick="pfAnaEdit='${k}';pfAnaOnglet='synthese';go('analyse')">${ok?'Corriger':'Compléter'}</button></div></div>`};
 return pfCarte('Informations lues dans le DCE','Elles renseignent la consultation et le tableau de bord. Chaque valeur renvoie à sa pièce et à sa page.','',
  `<div class="card-body pf-lu-grid">${[['reference','Référence de l’acheteur'],['objet','Objet'],['acheteur','Acheteur'],['date_limite','Remise des offres'],['date_limite_questions','Limite des questions'],['visite','Visite']].map(([k,l])=>ligne(k,l)).join('')}</div>`);
}
function pfVersionsCarte(c){
 const vs=c.versions||[];if(!vs.length)return '';
 const d=x=>new Date(x).toLocaleString('fr-FR',{day:'2-digit',month:'2-digit',year:'numeric',hour:'2-digit',minute:'2-digit'});
 return pfCarte(`Versions du DCE (${vs.length})`,'Chaque import est conservé. Après un additif, l’analyse relue indique ce qui a changé.','',`<div class="card-body"><div class="pf-versions">${vs.slice().reverse().map(v=>`<div class="pf-version"><div><b>${esc(v.libelle)}</b> <span class="pf-sub">${d(v.date)} · ${v.fichiers||0} fichier(s)</span></div>
  ${v.nature==='initial'?'':v.changements?(v.changements.length?`<ul class="pf-chg">${v.changements.map(x=>`<li><b>${esc(x.champ)}</b> : <s>${esc(x.avant)}</s> → <span>${esc(x.apres)}</span></li>`).join('')}</ul>`:'<div class="pf-sub">Analyse relue : aucune information clé modifiée (vérifiez les alertes).</div>'):'<span class="badge amber">Analyse à actualiser</span>'}</div>`).join('')}</div></div>`);
}
function pfDceV3(){
 const c=pfCas();if(!c)return pfDce();const id=c.id;
 if(pfCreation&&pfCreation.id===id)return pfTete('Nouvelle consultation','Le DCE est importé et lu : la consultation se renseigne toute seule.')+pfCarte('Création en cours','','',pfVide(`<span class="pf-spin"></span> ${esc(pfCreation.etape)}`));
 let html=pfDce();const existe=pfNbDce(id)>0;
 if(existe){
  html=html.replace('<h3>Importer</h3><small>','<h3>Ajouter des pièces</h3><small>Additif, nouvelle version du DCE ou réponses de l’acheteur : chaque import est historisé et l’analyse est signalée à actualiser. ');
  const nat=state.pfNature||'additif';
  html=html.replace('<div class="two-btns" style="margin-top:8px"><button class="btn primary"',`<div class="pf-grid2" style="margin-top:10px"><label class="pf-f"><span>Nature de l’import</span><select class="field" onchange="state.pfNature=this.value">${Object.entries(PF_NATURES).filter(([k])=>k!=='initial').map(([k,l])=>`<option value="${k}" ${nat===k?'selected':''}>${esc(l)}</option>`).join('')}</select></label><label class="pf-f"><span>Libellé (facultatif)</span><input class="field" placeholder="ex. Additif n°2 du 12/01" value="${pfAttr(state.pfNatureLibelle||'')}" oninput="state.pfNatureLibelle=this.value"></label></div><div class="two-btns" style="margin-top:8px"><button class="btn primary"`);
 }
 const i=html.indexOf('<section class="card"><div class="card-head"><div><h3>');
 const extra=pfInfosLues(id)+pfVersionsCarte(c);
 return i<0?html+extra:html.slice(0,i)+extra+html.slice(i);
}


// ---------------------------------------------------------------------------------------------- étape 3 : analyse et synthèse par lot (F3)
// Analyse croisée : pour chaque lot retenu, points structurants, vigilances hiérarchisées (critique / important / informatif),
// clauses RSE et d'insertion, interfaces avec les autres lots, sources, et ce qui reste à vérifier. Lecture par règles, sourcée.
const PF_NIVEAUX=[['critique','Critique','red'],['important','Important','amber'],['informatif','Informatif','gray']];
function pfNiveau(a){if(a.statut==='Bloquant'||a.priorite==='haute')return 'critique';if(a.priorite==='moyenne')return 'important';return 'informatif'}
const pfCodeN=x=>String(x||'').replace(/^\D+/,'').replace(/^0+(?=\d)/,'');
function pfValeur(c,k){if(!c||c.statut!=='extrait')return '';let v=c.valeur;if(k==='visite')v=(v==='oui'?'Obligatoire':'Non obligatoire')+((c.creneaux||[]).length?' — '+c.creneaux.join(' ; '):'');return Array.isArray(v)?'':String(v)}
function pfPointsStructurants(an){
 const f=an.fiche||{},lib=Object.fromEntries(SIE_CHAMPS);
 const crit=(f.criteres&&f.criteres.valeur)||[],heures=(f.heures_insertion&&f.heures_insertion.valeur)||[];
 const lignes=[['objet'],['date_limite'],['delai_execution'],['visite'],['variantes'],['forme_prix'],['memoire_pages']].map(([k])=>{const c=f[k]||{},v=pfValeur(c,k);
   return `<tr><th>${esc(lib[k]||k)}</th><td>${v?esc(v):'<span class="badge amber">À vérifier</span>'}</td><td class="right">${v&&!c.saisie?sieSrc(c):''}</td></tr>`}).join('')
  +(crit.length?`<tr><th>Critères de jugement</th><td>${crit.map(c=>`<span class="pf-pill">${esc(c.libelle)} : <b>${c.poids} ${esc(c.unite||'')}</b></span>`).join(' ')}</td><td class="right">${sieSrc(f.criteres)}</td></tr>`:'')
  +(heures.length?`<tr><th>Heures d’insertion</th><td>${heures.map(h=>`<span class="pf-pill">${esc(h.element)} : <b>${h.heures} h</b></span>`).join(' ')}</td><td class="right">${sieSrc(heures[0])}</td></tr>`:'');
 const ctr=(an.contraintes||[]).filter(x=>!x.lot),themes=[...new Set(ctr.map(x=>x.theme))];
 return pfCarte('Points structurants de l’affaire','Ce qui conditionne la réponse : calendrier, conditions de l’offre, critères et contraintes du chantier. Chaque ligne renvoie à sa pièce.','',
  `<div class="table-wrap"><table class="pf-kv">${lignes}</table></div>`+(themes.length?`<div class="card-body"><h4 class="pf-h4">Contraintes d’exécution</h4>${themes.map(t=>`<div class="pf-ctr"><span class="badge blue">${esc(t)}</span>${ctr.filter(x=>x.theme===t).map(x=>`<div class="pf-regle">« ${esc(x.texte)} » ${sieSrc(x)}</div>`).join('')}</div>`).join('')}</div>`:''));
}
function pfCarteRse(an){
 const r=an.rse||[];
 if(!r.length)return pfCarte('Clauses RSE et d’insertion','','',`<div class="card-body"><p class="small"><span class="badge green">Aucune repérée</span> Aucune clause d’insertion sociale, environnementale ou RSE trouvée dans le RC, le CCAP, le cadre de réponse et les CCTP. À confirmer à la lecture.</p></div>`);
 const themes=[...new Set(r.map(x=>x.theme))];
 return pfCarte('⚠ Clauses RSE et d’insertion','Engagements à prendre et à justifier dans l’offre (heures d’insertion, gestion des déchets, démarche environnementale). Ils sont repris au mémoire technique.','',
  `<div class="card-body pf-rse">${themes.map(t=>`<h4 class="pf-h4">${esc(t)} <span class="badge red">${r.filter(x=>x.theme===t).length}</span></h4>${r.filter(x=>x.theme===t).map(x=>`<div class="pf-regle">${x.critere?`<b>${esc(x.texte)}</b>`:'« '+esc(x.texte)+' »'} ${sieSrc(x)}</div>`).join('')}`).join('')}</div>`,'pf-alerte-carte');
}
function pfSyntheseLot(id,an,lot,retenusCodes){
 const lc=lot?pfCodeN(lot.code||lot.numero):'';
 const al=((sieAnalyses[id]||{}).alertes||[]).filter(a=>!['Sans objet'].includes(a.statut)&&(!lc||!(a.lots||[]).length||(a.lots||[]).map(pfCodeN).includes(lc)));
 const groupes=PF_NIVEAUX.map(([k,l,c])=>({k,l,c,items:al.filter(a=>pfNiveau(a)===k)}));
 const vig=groupes.map(g=>`<div class="pf-niv ${g.k}"><div class="pf-niv-t"><span class="badge ${g.c}">${g.l}</span> <b>${g.items.length}</b></div>${g.items.length?g.items.map(a=>`<div class="pf-niv-i ${a.statut==='Traité'?'ok':''}"><div><b>${esc(a.titre)}</b> <span class="pf-sub">${esc(a.categorie||'')}</span></div>${a.detail?`<div class="pf-sub">${esc(a.detail)}</div>`:''}<div class="pf-alerte-a">${sieSrc(a)}<select class="field sm" onchange="pfStatutAlerte(${a.id},this.value)">${SIE_STATUTS.map(t=>`<option${t===a.statut?' selected':''}>${t}</option>`).join('')}</select></div></div>`).join(''):'<div class="pf-sub">Aucun point.</div>'}</div>`).join('');
 const inter=(an.interfaces||[]).filter(x=>lc&&x.lot===lc);
 const pieces=(an.inventaire||[]).filter(x=>lc&&String(x.lot||'')===lc&&x.lu&&!x.ancienne_version&&!x.doublon_de);
 const interfaces=!lc?'':inter.length?`<div class="table-wrap"><table class="pf-table"><thead><tr><th style="width:190px">Lot en interface</th><th style="width:90px">Mentions</th><th>Ce que dit le DCE</th></tr></thead><tbody>${inter.map(x=>`<tr><td><b>Lot ${esc(x.autre)}</b>${retenusCodes.includes(x.autre)?' <span class="badge green">Aussi retenu</span>':''}<div class="pf-sub">${esc(x.intitule_autre)}</div></td><td class="center">${x.mentions}</td><td>${x.extraits.map(e=>`<div class="pf-regle">« ${esc(e.texte)} » ${sieSrc(e)}</div>`).join('')}</td></tr>`).join('')}</tbody></table></div>`
  :`<div class="card-body"><p class="small"><span class="badge amber">À vérifier</span> ${pieces.length?'Aucun autre lot cité dans les pièces propres au lot ('+pieces.length+' lue(s)) : vérifier les interfaces à la lecture du CCTP.':'Aucune pièce propre au lot lue (CCTP, notice) : les interfaces n’ont pas pu être repérées.'}</p></div>`;
 const ctr=(an.contraintes||[]).filter(x=>lc&&String(x.lot||'')===lc);
 const f=an.fiche||{},cles=['objet','date_limite','date_limite_questions','delai_execution','visite','variantes','forme_prix','memoire_pages','criteres'];
 const lib=Object.fromEntries(SIE_CHAMPS),manq=cles.filter(k=>(f[k]||{}).statut!=='extrait');
 const aVerif=al.filter(a=>a.statut==='À vérifier').length;
 const titre=lot?`${esc(lot.numero)} — ${esc(lot.intitule||'')}`:'Marché non alloti';
 return `<section class="card pf-card pf-lotsyn"><div class="card-head"><div><h3>${titre}</h3><small>${al.length} point(s) de vigilance · ${inter.length} interface(s) repérée(s)${pieces.length?' · '+pieces.length+' pièce(s) propre(s) au lot':''}</small></div></div>
  <div class="card-body"><h4 class="pf-h4">Vigilances hiérarchisées</h4><div class="pf-nivs">${vig}</div></div>
  ${lc?`<div class="card-body" style="border-top:1px solid var(--line)"><h4 class="pf-h4">Interfaces avec les autres lots</h4></div>${interfaces}`:''}
  ${ctr.length?`<div class="card-body" style="border-top:1px solid var(--line)"><h4 class="pf-h4">Contraintes propres au lot</h4>${ctr.map(x=>`<div class="pf-regle"><span class="badge blue">${esc(x.theme)}</span> « ${esc(x.texte)} » ${sieSrc(x)}</div>`).join('')}</div>`:''}
  <div class="card-body pf-averif" style="border-top:1px solid var(--line)"><h4 class="pf-h4">À vérifier</h4><ul>${[
   aVerif?`<li>${aVerif} vigilance(s) encore au statut « À vérifier » : ouvrir la source et classer chacune.</li>`:'',
   manq.length?`<li>Non trouvé dans le DCE : ${manq.map(k=>`<button class="pf-lienbtn" onclick="pfAnaEdit='${k}';pfAnaOnglet='synthese';render()">${esc(lib[k]||k)}</button>`).join(' · ')}</li>`:'',
   pieces.some(x=>x.lot_deduit)?'<li>Certaines pièces sont rattachées au lot par déduction (dossier ou corps d’état) : vérifier dans Pièces du DCE.</li>':'',
   '<li>L’analyse est faite par règles : elle repère et cite, elle ne remplace pas la lecture du RC, du CCAP et du CCTP du lot.</li>'].join('')}</ul></div></section>`;
}
function pfSyntheseParLot(id,an){
 const fi=state.fiches[id]||{},lots=(an.fiche.lots&&an.fiche.lots.valeur)||[];
 const ret=(fi.lots||[]).filter(l=>l.retenu).map(l=>pfCodeN(l.code||l.numero));
 const cibles=fi.nonAlloti||!lots.length?[null]:lots.filter(l=>ret.includes(pfCodeN(l.code||l.numero)));
 if(!cibles.length)return pfCarte('Synthèse par lot','','',pfVide('Aucun lot retenu : choisissez les lots auxquels SIE répond pour obtenir leur analyse croisée.',`<button class="btn primary" onclick="go('lots')">Sélection des lots →</button>`));
 return pfPointsStructurants(an)+pfCarteRse(an)+cibles.map(l=>pfSyntheseLot(id,an,l,ret)).join('');
}
// Branchement sur la page d'analyse existante : nouvel onglet en tête, ouvert par défaut ; niveaux affichés dans l'onglet Alertes
pfAnaOnglet='parlot';
const pfAnalyseV2Base=PF_VUES.analyse;
function pfAnalyseV3(){
 const id=sieCurrentId(),a=sieAnalyses[id],par=pfAnaOnglet==='parlot';
 let html;
 if(par){const orig=pfLotRetenu;pfLotRetenu=()=>'<!--PF-CORPS-->';pfAnaOnglet='lot';try{html=pfAnalyseV2Base()}finally{pfLotRetenu=orig;pfAnaOnglet='parlot'}}
 else html=pfAnalyseV2Base();
 html=html.replace(/<button class="btn primary" onclick="siePrefillFiche\(\)">[^<]*<\/button>/,'').replace('<h1>Analyse du DCE</h1>','<h1>Analyse et synthèse</h1>')
  .replace('<div class="pf-tabs">',`<div class="pf-tabs"><button class="${par?'on':''}" onclick="pfAnaOnglet='parlot';render()">Synthèse par lot</button>`)
  .replace(/>(haute|moyenne|normale)<\/span>/g,(m,p)=>'>'+({haute:'Critique',moyenne:'Important',normale:'Informatif'})[p]+'</span>');
 if(a&&a.analyse){const carte=pfChampsIACarte(id,a.analyse);if(carte)html=html.replace('<div class="pf-tabs">',carte+'<div class="pf-tabs">')}
 if(par){html=html.replace(`<button class="on" onclick="pfAnaOnglet='lot';render()">`,`<button class="" onclick="pfAnaOnglet='lot';render()">`);
  html=html.replace('<!--PF-CORPS-->',a&&a.analyse?pfSyntheseParLot(id,a.analyse):'')}
 return html;
}


// ---------------------------------------------------------------------------------------------- étape 4 : questions à la maîtrise d'ouvrage (F4)
// Questions proposées par règles à partir de l'analyse (informations manquantes, incohérences, pièces absentes, interfaces
// floues, clause d'insertion incomplète), modifiables, validées ou écartées par SIE, exportées en Word ; l'envoi reste manuel.
// Les réponses reçues se saisissent ici et sont reprises dans la synthèse par lot.
const pfQ={};let pfQFiltre='atraiter',pfQEdit=null,pfQOcc='';
const PF_Q_FILTRES=[['atraiter','À traiter',q=>q.statut==='Proposée'],['validees','À transmettre',q=>q.statut==='Validée'],['transmises','Transmises',q=>q.statut==='Transmise'],['repondues','Répondues',q=>q.statut==='Répondue'],['ecartees','Écartées',q=>q.statut==='Écartée'],['toutes','Toutes',q=>true]];
function pfEtatQuestions(id){
 const l=pfQ[id]&&pfQ[id].questions;let t,a;
 if(l){const v=l.filter(q=>q.statut!=='Écartée');t=v.length;a=v.filter(q=>q.statut==='Proposée').length}
 else{const r=((typeof pfAnaResume!=='undefined'&&pfAnaResume)||{})[id];if(!r||!r.questions)return 'afaire';t=r.questions.total;a=r.questions.a_traiter}
 return t?(a?'encours':'fait'):'afaire';
}
async function pfQCharger(id){try{pfQ[id]=await sieJson('/api/questions/'+encodeURIComponent(id))}catch(e){pfQ[id]={questions:[],erreur:e.message}}if(state.view==='questions'||state.view==='analyse')render()}
async function pfQAppel(url,opts,msg){
 const id=sieCurrentId();
 try{const r=await sieJson('/api/questions/'+encodeURIComponent(id)+url,opts);pfQ[id]=r;if(msg)toast(typeof msg==='function'?msg(r):msg);if(typeof pfAnaResumeRecharger==='function')pfAnaResumeRecharger()}
 catch(e){alert(e.message)}
 pfQOcc='';render();
}
const pfQJson=(m,b)=>({method:m,headers:{'Content-Type':'application/json'},body:JSON.stringify(b)});
function pfQProposer(){pfQOcc='proposer';render();pfQAppel('/proposer',{method:'POST'},r=>r.ajoutees||r.retirees?`${r.ajoutees} question(s) proposée(s)${r.retirees?', '+r.retirees+' retirée(s) devenue(s) sans objet':''}.`:'Aucune nouvelle question : les propositions sont à jour.')}
function pfQIA(){pfQOcc='ia';render();pfQAppel('/ia',{method:'POST'},r=>`IA : ${r.ecartees} question(s) écartée(s) (réponse déjà dans le DCE ou les Q/R), ${r.reformulees} reformulée(s), ${r.ajoutees_ia} ajoutée(s).`)}
function pfQMaj(qid,champs,msg){pfQAppel('/'+qid,pfQJson('PUT',champs),msg)}
function pfQSuppr(qid){if(confirm('Supprimer cette question ?'))pfQAppel('/'+qid,{method:'DELETE'},'Question supprimée.')}
function pfQAjouter(){pfQEdit={id:0,lot:'',priorite:'moyenne',probleme:'',formulation:'',source:''};pfQFiltre='validees';render();setTimeout(()=>document.getElementById('pf-q-form')?.focus(),30)}
function pfQEnregistrerNouvelle(){
 const g=k=>document.getElementById('pf-qn-'+k)?.value||'';
 if(!g('formulation').trim()){alert('Saisissez la question.');return}
 pfQEdit=null;pfQAppel('',pfQJson('POST',{lot:g('lot'),priorite:g('priorite'),probleme:g('probleme'),formulation:g('formulation'),statut:'Validée'}),'Question ajoutée et validée.');
}
async function pfQTransmettre(){
 const id=sieCurrentId(),v=(pfQ[id].questions||[]).filter(q=>q.statut==='Validée');if(!v.length)return;
 if(!confirm(`Marquer ${v.length} question(s) comme transmises à l’acheteur ? (L’envoi se fait par vous, sur le profil acheteur.)`))return;
 for(const q of v)await sieJson('/api/questions/'+encodeURIComponent(id)+'/'+q.id,pfQJson('PUT',{statut:'Transmise'})).catch(()=>{});
 await pfQCharger(id);toast(v.length+' question(s) marquée(s) comme transmises.');
}
function pfQCopier(){
 const id=sieCurrentId(),v=(pfQ[id].questions||[]).filter(q=>['Validée','Transmise'].includes(q.statut));
 const txt=v.map((q,i)=>`${i+1}. ${q.lot?'Lot '+q.lot+' — ':''}${q.formulation}`).join('\n\n');
 (navigator.clipboard?navigator.clipboard.writeText(txt):Promise.reject()).then(()=>toast(v.length+' question(s) copiée(s) : collez-les sur le profil acheteur.')).catch(()=>{prompt('Copiez le texte :',txt)});
}
function pfQSource(q){
 if(!q.source)return '';const f=pfFichierParSource(q.source);
 return f?sieSrc({source:q.source,page:q.page}):`<span class="sourcechip">${esc(q.source)}</span>`;
}
function pfQCarte(q,lots){
 const pr={haute:'red',moyenne:'amber',basse:'gray'}[q.priorite]||'gray',st={Proposée:'amber',Validée:'blue',Transmise:'blue',Répondue:'green',Écartée:'gray'}[q.statut];
 const optLots=`<option value="">Tous lots</option>${lots.map(l=>`<option value="${pfAttr(l.c)}" ${String(q.lot)===l.c?'selected':''}>Lot ${esc(l.c)}</option>`).join('')}`;
 const actions=q.statut==='Proposée'?`<button class="btn sm primary" onclick="pfQMaj(${q.id},{statut:'Validée'},'Question validée.')">✓ Valider</button><button class="btn sm ghost" onclick="pfQMaj(${q.id},{statut:'Écartée'},'Question écartée.')">Écarter</button>`
  :q.statut==='Écartée'?`<button class="btn sm ghost" onclick="pfQMaj(${q.id},{statut:'Proposée'})">Rétablir</button>`
  :q.statut==='Validée'?`<button class="btn sm ghost" onclick="pfQMaj(${q.id},{statut:'Proposée'})">Annuler la validation</button><button class="btn sm" onclick="pfQMaj(${q.id},{statut:'Transmise'},'Marquée comme transmise.')">Marquer transmise</button>`:'';
 const repondre=['Transmise','Répondue'].includes(q.statut)?`<div class="pf-q-rep"><label class="pf-f"><span>Réponse de l’acheteur ${q.date_reponse?'· '+esc(new Date(q.date_reponse).toLocaleDateString('fr-FR')):''}</span><textarea class="field" rows="3" placeholder="Collez ici la réponse publiée par l’acheteur" onchange="pfQMaj(${q.id},{reponse:this.value,date_reponse:new Date().toISOString().slice(0,10)},'Réponse enregistrée : reprise dans la synthèse par lot.')">${esc(q.reponse||'')}</textarea></label></div>`:'';
 return `<div class="pf-q ${q.statut==='Écartée'?'off':''}"><div class="pf-q-t"><span class="badge ${pr}">Priorité ${esc(q.priorite)}</span> <span class="badge ${st}">${esc(q.statut)}</span> ${q.lot?`<span class="badge blue">Lot ${esc(q.lot)}</span>`:'<span class="badge gray">Tous lots</span>'} ${q.origine==='manuel'?'<span class="badge gray">Ajoutée par SIE</span>':q.origine==='ia'?'<span class="badge blue">✦ Proposée par l’IA</span>':q.modifie?'<span class="badge gray">Modifiée</span>':''}<span class="pf-q-a">${actions}<button class="btn sm ghost pf-ico" title="Supprimer" onclick="pfQSuppr(${q.id})">✕</button></span></div>
  ${q.probleme?`<div class="pf-q-p"><b>Problème identifié :</b> ${esc(q.probleme)} ${pfQSource(q)}</div>`:pfQSource(q)?`<div class="pf-q-p">${pfQSource(q)}</div>`:''}
  <label class="pf-f"><span>Question à transmettre</span><textarea class="field" rows="2" ${q.statut==='Transmise'||q.statut==='Répondue'?'readonly':''} onchange="pfQMaj(${q.id},{formulation:this.value},'Question modifiée.')">${esc(q.formulation)}</textarea></label>
  <div class="pf-inline pf-q-opts"><label>Priorité <select class="field sm" onchange="pfQMaj(${q.id},{priorite:this.value})">${['haute','moyenne','basse'].map(p=>`<option ${q.priorite===p?'selected':''}>${p}</option>`).join('')}</select></label><label>Lot <select class="field sm" onchange="pfQMaj(${q.id},{lot:this.value})">${optLots}</select></label></div>${repondre}</div>`;
}
function pfQuestionsV3(){
 const id=sieCurrentId(),d=pfQ[id],a=sieAnalyses[id];
 if(!d){pfQ[id]={chargement:true};pfQCharger(id)}
 if(!a){sieAnalyses[id]={chargement:true};sieLoadAnalyse(id).then(render)}
 const dq=pfDateQuestions(id);
 const tete=pfTete('Questions à la maîtrise d’ouvrage',`Questions de clarification à transmettre à l’acheteur avant la date limite${dq.txt&&dq.txt!=='—'?' du <b>'+esc(dq.txt)+'</b> '+(dq.j!=null?(dq.j<0?'<span class="badge gray">Passée</span>':pfBadgeJ(dq.j)):''):''}. L’outil les propose à partir de l’analyse ; vous les modifiez, validez et transmettez vous-même.`,
  a&&a.analyse?`<button class="btn ${d&&(d.questions||[]).length?'':'primary'}" ${pfQOcc?'disabled':''} onclick="pfQProposer()">${pfQOcc==='proposer'?'<span class="pf-spin"></span> Lecture…':d&&(d.questions||[]).length?'↻ Actualiser les propositions':'✦ Proposer les questions'}</button>${(sieIA.statut||{}).configure&&d&&(d.questions||[]).length?`<button class="btn" ${pfQOcc?'disabled':''} onclick="pfQIA()" title="L’IA relit le DCE et les questions-réponses : elle écarte ce qui est déjà répondu (source citée), reformule le reste et ajoute les vraies ambiguïtés">${pfQOcc==='ia'?'<span class="pf-spin"></span> Vérification…':'✦ Vérifier avec l’IA'}</button>`:''}<button class="btn" onclick="pfQAjouter()">＋ Ajouter</button>`:'');
 if(!a||a.chargement||!d||d.chargement)return tete+pfCarte('Chargement…','','',pfVide('<span class="pf-spin"></span>'));
 if(!a.analyse)return tete+pfCarte('Analyse du DCE nécessaire','','',pfVide('Les questions sont proposées à partir de l’analyse du DCE.',`<button class="btn primary" onclick="go('analyse')">Analyse et synthèse →</button>`));
 const qs=d.questions||[],fi=state.fiches[id]||{};
 const lots=((fi.lots||[]).filter(l=>l.retenu).map(l=>({c:pfCodeN(l.code||l.numero)}))).concat(((a.analyse.fiche.lots||{}).valeur||[]).filter(l=>!(fi.lots||[]).some(x=>x.retenu&&pfCodeN(x.code||x.numero)===pfCodeN(l.code||l.numero))).map(l=>({c:pfCodeN(l.code||l.numero)})));
 const n=k=>qs.filter(PF_Q_FILTRES.find(x=>x[0]===k)[2]).length;
 const kpis=`<div class="pf-kpis small4"><div class="pf-kpi ${n('atraiter')?'warn':''}"><span>À traiter</span><b>${n('atraiter')}</b><small>propositions à valider ou écarter</small></div><div class="pf-kpi"><span>À transmettre</span><b>${n('validees')}</b><small>validées par SIE</small></div><div class="pf-kpi"><span>Transmises</span><b>${n('transmises')}</b><small>en attente de réponse</small></div><div class="pf-kpi"><span>Répondues</span><b>${n('repondues')}</b><small>reprises dans l’analyse</small></div></div>`;
 const filtre=PF_Q_FILTRES.find(x=>x[0]===pfQFiltre)||PF_Q_FILTRES[0];
 const liste=qs.filter(filtre[2]).sort((x,y)=>['haute','moyenne','basse'].indexOf(x.priorite)-['haute','moyenne','basse'].indexOf(y.priorite)||x.ordre-y.ordre);
 const nouvelle=pfQEdit?`<div class="pf-q pf-q-new" id="pf-q-form" tabindex="-1"><div class="pf-q-t"><b>Nouvelle question</b></div><div class="pf-grid2"><label class="pf-f"><span>Lot</span><select class="field" id="pf-qn-lot"><option value="">Tous lots</option>${lots.map(l=>`<option value="${pfAttr(l.c)}">Lot ${esc(l.c)}</option>`).join('')}</select></label><label class="pf-f"><span>Priorité</span><select class="field" id="pf-qn-priorite"><option>haute</option><option selected>moyenne</option><option>basse</option></select></label></div>
  <label class="pf-f"><span>Problème identifié (interne, non transmis)</span><input class="field" id="pf-qn-probleme"></label><label class="pf-f"><span>Question à transmettre</span><textarea class="field" rows="3" id="pf-qn-formulation"></textarea></label><div class="pf-edit-actions"><button class="btn sm" onclick="pfQEdit=null;render()">Annuler</button><button class="btn sm primary" onclick="pfQEnregistrerNouvelle()">Ajouter</button></div></div>`:'';
 const outils=`<div class="pf-seg">${PF_Q_FILTRES.map(([k,l])=>`<button class="${pfQFiltre===k?'on':''}" onclick="pfQFiltre='${k}';render()">${l} <b class="pf-count-b">${n(k)}</b></button>`).join('')}</div>`;
 const aTrans=n('validees')+n('transmises');
 const transmettre=pfCarte('Transmettre à l’acheteur','Exportez la liste des questions validées (Word) ou copiez-la pour la coller sur le profil acheteur. Rien n’est envoyé par l’outil.','',`<div class="card-body pf-inline"><a class="btn ${aTrans?'primary':''}" ${aTrans?`href="/api/questions/${encodeURIComponent(id)}/export.docx"`:'aria-disabled="true" onclick="return false" style="opacity:.5"'}>↓ Exporter en Word</a><button class="btn" ${aTrans?'':'disabled'} onclick="pfQCopier()">⧉ Copier le texte</button><button class="btn ghost" ${n('validees')?'':'disabled'} onclick="pfQTransmettre()">Marquer les validées comme transmises</button></div>`);
 const vide=!qs.length?pfVide('Aucune question pour l’instant. Lancez les propositions : l’outil relit l’analyse (informations manquantes, incohérences, pièces absentes, interfaces imprécises, clause d’insertion).',`<button class="btn primary" onclick="pfQProposer()">✦ Proposer les questions</button>`):'';
 return tete+kpis+(qs.length||pfQEdit?pfCarte('Questions',filtre[0]==='atraiter'&&!liste.length&&qs.length?'Toutes les propositions ont été traitées.':'Triées par priorité. Les modifications sont enregistrées à la sortie du champ.',outils,`<div class="card-body pf-qs">${nouvelle}${liste.map(q=>pfQCarte(q,lots)).join('')||(pfQEdit?'':'<p class="small muted">Aucune question dans cette catégorie.</p>')}</div>`):pfCarte('Questions','','',vide))
  +(qs.length?transmettre:'')
  +(n('repondues')?`<p class="pf-note">Les réponses saisies apparaissent dans « Analyse et synthèse », lot par lot. Si l’acheteur publie un document de réponses, importez-le aussi dans Pièces du DCE (nature « Réponses aux questions ») puis actualisez l’analyse.</p>`:'');
}
// Réponses de la MOA reprises dans la synthèse par lot
const pfSyntheseLotQ=pfSyntheseLot;
pfSyntheseLot=function(id,an,lot,ret){
 const html=pfSyntheseLotQ(id,an,lot,ret);if(!pfQ[id]){pfQ[id]={chargement:true};pfQCharger(id);return html}
 const lc=lot?pfCodeN(lot.code||lot.numero):'';
 const rep=(pfQ[id].questions||[]).filter(q=>q.statut==='Répondue'&&(!lc||!q.lot||q.lot===lc));
 const att=(pfQ[id].questions||[]).filter(q=>q.statut==='Transmise'&&(!lc||!q.lot||q.lot===lc)).length;
 if(!rep.length&&!att)return html;
 const bloc=`<div class="card-body" style="border-top:1px solid var(--line)"><h4 class="pf-h4">Réponses de la maîtrise d’ouvrage ${att?`<span class="badge amber">${att} en attente</span>`:''}</h4>${rep.map(q=>`<div class="pf-regle"><b>Q :</b> ${esc(q.formulation)}<div><b>R :</b> ${esc(q.reponse)}</div></div>`).join('')||'<p class="small muted">Aucune réponse reçue pour l’instant.</p>'}</div>`;
 let out=html.replace(/<div class="card-body pf-averif"/,bloc+'<div class="card-body pf-averif"');
 // Information manquante à laquelle l'acheteur a répondu : à reporter dans l'analyse (Corriger / Compléter)
 for(const q of rep.filter(q=>String(q.cle||'').startsWith('champ:'))){const k=q.cle.slice(6);
  out=out.replace(new RegExp(`(<button class="pf-lienbtn" onclick="pfAnaEdit='${k}';[^"]*">[^<]*</button>)`),`$1 <span class="badge green" title="${pfAttr(q.reponse)}">réponse MOA reçue : à reporter</span>`)}
 return out;
};

// ---------------------------------------------------------------------------------------------- paramètres essentiels
const pfParametresV3Base=PF_VUES.parametres;
function pfParametresV3(){
 if(['suppliers','visitors','regles'].includes(pfParamOnglet))pfParamOnglet='users';
 return pfParametresV3Base().replace(/Référentiels partagés par toutes les consultations[^<]*/,'Comptes, équipe SIE, identité de l’entreprise, système et sauvegardes.').replace(/<button class="[^"]*" onclick="pfParamOnglet='(suppliers|visitors|regles)'[^>]*>[\s\S]*?<\/button>/g,'');
}


// ---------------------------------------------------------------------------------------------- étape 6 : équipe projet (F6)
// Collaborateurs réels importés du fichier Excel de SIE ; organisation proposée par l'IA à partir des exigences du DCE et des
// seules FONCTIONS disponibles (aucun nom envoyé) ; affectation nominative sur le serveur ; confirmation par SIE.
const pfCol={liste:null,fonctions:[],occ:''};const pfEq={donnees:{},lot:{},occ:''};
const PF_PHASES=[['preparation','Préparation'],['travaux','Travaux'],['reception','OPR et réception']];
function pfEtatEquipe(id){
 const loc=Object.entries(pfEq.donnees).filter(([k])=>k.startsWith(id+'|')).map(([,d])=>d).filter(d=>d&&d.postes);
 if(loc.length){const p=loc.flatMap(d=>d.postes);return !p.length?'afaire':p.every(x=>x.confirme&&x.collaborateur_id)?'fait':'encours'}
 const r=((typeof pfAnaResume!=='undefined'&&pfAnaResume)||{})[id];if(!r||!r.equipe||!r.equipe.postes)return 'afaire';
 return r.equipe.confirmes>=r.equipe.postes?'fait':'encours';
}
async function pfColCharger(force){if(pfCol.liste&&!force)return;pfCol.liste=pfCol.liste||[];try{const r=await sieJson('/api/collaborateurs');pfCol.liste=r.collaborateurs;pfCol.fonctions=r.fonctions}catch(e){}render()}
async function pfColImporter(input){
 const f=input.files&&input.files[0];if(!f)return;pfCol.occ='import';render();
 try{const form=new FormData();form.append('file',f,f.name);const r=await sieJson('/api/collaborateurs/import',{method:'POST',body:form});
  pfCol.liste=r.collaborateurs;pfCol.fonctions=r.fonctions;
  toast(`${r.lus} collaborateur(s) lu(s) : ${r.ajoutes} ajouté(s), ${r.mis_a_jour} mis à jour.`);
  const msg=[...(r.remarques||[]),...(r.absents&&r.absents.length?[`${r.absents.length} collaborateur(s) déjà connu(s) absent(s) du fichier, conservé(s) : ${r.absents.join(', ')}. Passez-les en inactif s’ils ont quitté SIE.`]:[])];
  if(msg.length)alert(msg.join('\n'));Object.keys(pfEq.donnees).forEach(k=>delete pfEq.donnees[k]);
 }catch(e){alert('Import impossible : '+e.message)}finally{pfCol.occ='';input.value='';render()}
}
async function pfColMaj(cid,champs){try{const r=await sieJson('/api/collaborateurs/'+cid,{method:'PUT',headers:{'Content-Type':'application/json'},body:JSON.stringify(champs)});pfCol.liste=r.collaborateurs;pfCol.fonctions=r.fonctions;render()}catch(e){alert(e.message)}}
function pfColCarte(replie){
 pfColCharger();const L=pfCol.liste||[],act=L.filter(c=>c.actif);
 const imp=`<label class="btn ${L.length?'':'primary'} sm" style="cursor:pointer">${pfCol.occ==='import'?'<span class="pf-spin"></span> Import…':'⇧ Importer le fichier Excel'}<input type="file" accept=".xlsx,.xlsm,.csv" style="display:none" onchange="pfColImporter(this)"></label><a class="btn sm ghost" href="/api/collaborateurs/modele.xlsx">↓ Modèle</a>`;
 const table=L.length?`<div class="table-wrap"><table class="pf-table"><thead><tr><th>Collaborateur</th><th>Fonction</th><th>Habilitations</th><th>Expérience</th><th>Actif</th></tr></thead><tbody>${L.map(c=>`<tr class="${c.actif?'':'pf-off'}"><td><b>${esc(c.prenom)} ${esc(c.nom)}</b>${c.matricule?`<div class="pf-sub">${esc(c.matricule)}</div>`:''}</td><td>${esc(c.fonction)||'<span class="badge amber">Fonction absente</span>'}</td><td class="small">${esc(c.habilitations)}</td><td class="small">${c.experience?esc(c.experience)+' ans':''}</td><td><input type="checkbox" ${c.actif?'checked':''} onchange="pfColMaj(${c.id},{actif:this.checked})"></td></tr>`).join('')}</tbody></table></div>`:pfVide('Aucun collaborateur. Importez le fichier Excel tenu par SIE (colonnes reconnues : Nom, Prénom ou « Nom et prénom », Fonction, Habilitations, Qualifications, Expérience, Spécialités, Références, Actif).');
 const corps=`<div class="card-body">${L.length?`<div class="pf-sub" style="margin-bottom:8px">${act.length} actif(s) sur ${L.length} · ${pfCol.fonctions.length} fonction(s) : ${esc(pfCol.fonctions.map(f=>f.fonction+' ('+f.nombre+')').join(', '))}</div>`:''}</div>${table}`;
 if(replie)return `<details class="pf-fold"><summary>Collaborateurs SIE (${act.length} actifs) — fichier Excel de SIE</summary>${pfCarte('Collaborateurs SIE','L’équipe projet n’affecte que ces personnes. Réimporter le fichier met à jour les fiches sans rien supprimer.',imp,corps)}</details>`;
 return pfCarte('Collaborateurs SIE','Importés du fichier Excel tenu par SIE. L’équipe projet n’affecte que ces personnes ; réimporter le fichier met à jour les fiches sans rien supprimer.',imp,corps);
}
const pfEqCle=(id,lot)=>id+'|'+lot;
function pfEqCharger(id,lot,force){const k=pfEqCle(id,lot);if(pfEq.donnees[k]&&!force)return;pfEq.donnees[k]=pfEq.donnees[k]||{chargement:true};
 sieJson('/api/equipe/'+encodeURIComponent(id)+'?lot='+encodeURIComponent(lot)).then(r=>{pfEq.donnees[k]=r;if(state.view==='equipe')render()}).catch(e=>{pfEq.donnees[k]={erreur:e.message};render()})}
async function pfEqAppel(lot,url,opts,msg){const id=sieCurrentId();try{pfEq.donnees[pfEqCle(id,lot)]=await sieJson('/api/equipe/'+encodeURIComponent(id)+url,opts);if(msg)toast(msg);if(typeof pfAnaResumeRecharger==='function')pfAnaResumeRecharger()}catch(e){alert(e.message)}pfEq.occ='';render()}
const pfEqJson=(m,b)=>({method:m,headers:{'Content-Type':'application/json'},body:JSON.stringify(b)});
function pfEqProposer(lot,ia){const d=pfEq.donnees[pfEqCle(sieCurrentId(),lot)]||{};if((d.postes||[]).some(p=>!p.confirme)&&!confirm('Remplacer les propositions non confirmées ? Les postes confirmés sont conservés.'))return;
 pfEq.occ='proposer';render();pfEqAppel(lot,'/proposer?lot='+encodeURIComponent(lot)+'&ia='+(ia?1:0),{method:'POST'},'Équipe proposée : vérifiez chaque affectation, puis confirmez.')}
function pfEqPoste(lot,pid,champs,msg){pfEqAppel(lot,'/postes/'+pid,pfEqJson('PUT',champs),msg)}
function pfEqPhase(lot,pid,ph,on){const p=(pfEq.donnees[pfEqCle(sieCurrentId(),lot)].postes||[]).find(x=>x.id===pid);if(!p)return;const s=new Set(p.phases||[]);on?s.add(ph):s.delete(ph);pfEqPoste(lot,p.id,{phases:PF_PHASES.map(x=>x[0]).filter(x=>s.has(x))})}
function pfEqAjouter(lot){const f=prompt('Fonction du poste (ex. Électricien, Chef de chantier) :');if(f&&f.trim())pfEqAppel(lot,'/postes',pfEqJson('POST',{lot,fonction:f.trim()}),'Poste ajouté.')}
function pfEqNiveau(f){const s=String(f||'').normalize('NFD').replace(/[\u0300-\u036f]/g,'').toLowerCase().replace(/’/g,"'");
 return /direct|gerant|responsable d'agence|charge d'affaires/.test(s)?1:/conduct|ingenieur travaux|responsable travaux|chef de projet/.test(s)?2:/chef de chantier|chef d'equipe|bureau d'etudes|\bbe\b|dessinat|projeteur|technicien|qse|securit|charge d'etudes/.test(s)?3:4}
function pfEquipeV3(){
 const id=sieCurrentId();pfColCharger();
 const fi=state.fiches[id]||{},lots=fi.nonAlloti?[{c:'',l:'Marché non alloti'}]:pfLotsRetenus(id).map(l=>({c:pfCodeN(l.code||l.numero),l:`${l.numero} — ${l.intitule||''}`}));
 const tete=pfTete('Équipe projet','Équipe nominative de l’affaire : l’organisation part des exigences du DCE, les personnes viennent du fichier des collaborateurs de SIE. Rien n’est inventé : un rôle sans collaborateur correspondant reste « à pourvoir ».');
 if(!lots.length)return tete+pfCarte('Lots à sélectionner','','',pfVide('Sélectionnez d’abord les lots auxquels SIE répond.',`<button class="btn primary" onclick="go('lots')">Sélection des lots →</button>`));
 if(pfCol.liste&&!pfCol.liste.length)return tete+pfColCarte(false);
 if(pfEq.lot[id]===undefined||!lots.some(l=>l.c===pfEq.lot[id]))pfEq.lot[id]=lots[0].c;
 const lot=pfEq.lot[id];pfEqCharger(id,lot);const d=pfEq.donnees[pfEqCle(id,lot)];
 const ong=lots.length>1?`<div class="pf-tabs">${lots.map(l=>`<button class="${l.c===lot?'on':''}" onclick="pfEq.lot['${id}']=${pfJs(l.c)};render()">${esc(l.l.length>60?l.l.slice(0,58)+'…':l.l)}</button>`).join('')}</div>`:'';
 if(!d||d.chargement)return tete+ong+pfCarte('Chargement…','','',pfVide('<span class="pf-spin"></span>'));
 if(d.erreur)return tete+ong+pfCarte('Indisponible','','',pfVide(esc(d.erreur)));
 const P=d.postes,C=Object.fromEntries((d.collaborateurs||[]).map(c=>[c.id,c])),ia=(sieIA.statut||{}).configure;
 const btns=`<button class="btn ${P.length?'':'primary'}" ${pfEq.occ?'disabled':''} onclick="pfEqProposer(${pfJs(lot)},true)">${pfEq.occ==='proposer'?'<span class="pf-spin"></span> Réflexion en cours…':P.length?'↻ Nouvelle proposition':'✦ Proposer l’équipe'+(ia?' (IA)':'')}</button>`+(P.length?`<button class="btn" onclick="pfEqAjouter(${pfJs(lot)})">＋ Poste</button>`:'');
 if(!P.length)return tete+ong+pfCarte('Organisation de l’équipe','L’IA lit dans le RC, le cadre de réponse, le CCAP et le CCTP ce qui est exigé (encadrement, qualifications, présence sur site), puis propose une organisation avec les seules fonctions présentes chez SIE. Les noms sont affectés ensuite, sur le serveur SIE, parmi vos collaborateurs.'+(ia?'':' <b>IA non configurée : une organisation type est proposée.</b>'),'',pfVide('Aucune équipe pour ce lot.',btns))+pfColCarte(true);
 const pourvus=P.filter(p=>p.collaborateur_id).length,conf=P.filter(p=>p.confirme&&p.collaborateur_id).length,e=d.effectifs;
 const kpis=`<div class="pf-kpis small4"><div class="pf-kpi"><span>Postes</span><b>${P.length}</b><small>${pourvus} pourvu(s)</small></div><div class="pf-kpi ${P.length-pourvus?'warn':''}"><span>À pourvoir</span><b>${P.length-pourvus}</b><small>aucun collaborateur disponible</small></div><div class="pf-kpi ${conf<pourvus?'warn':''}"><span>Confirmés</span><b>${conf}</b><small>sur ${pourvus} affectation(s)</small></div><div class="pf-kpi"><span>Effectif par phase</span><b>${e.preparation} · ${e.travaux} · ${e.reception}</b><small>préparation · travaux · réception</small></div></div>`;
 const niveaux=[1,2,3,4].map(n=>P.filter(p=>pfEqNiveau(p.fonction)===n)).filter(x=>x.length);
 const org=pfCarte('Organigramme','Repris dans le planning (responsables des tâches) et dans le mémoire technique (moyens humains).','',`<div class="card-body pf-org">${niveaux.map(r=>`<div class="pf-org-n">${r.map(p=>{const c=C[p.collaborateur_id];return `<div class="pf-org-c ${c?(p.confirme?'ok':''):'vide'}"><span>${esc(p.fonction)}</span><b>${c?esc(c.prenom+' '+c.nom):'À pourvoir'}</b>${p.confirme&&c?'<i>✓</i>':''}</div>`}).join('')}</div>`).join('<div class="pf-org-lien"></div>')}</div>`);
 const options=p=>{const meme=(d.collaborateurs||[]).filter(c=>c.actif&&pfEqNiveau(c.fonction)===pfEqNiveau(p.fonction)&&c.fonction===p.fonction),autres=(d.collaborateurs||[]).filter(c=>c.actif&&!meme.includes(c));
  const pris=new Set(P.filter(x=>x.id!==p.id&&x.collaborateur_id).map(x=>x.collaborateur_id));
  const o=c=>`<option value="${c.id}" ${c.id===p.collaborateur_id?'selected':''}>${esc(c.prenom+' '+c.nom)}${pris.has(c.id)?' (déjà dans l’équipe)':''}${d.charge[c.id]?` · ${d.charge[c.id]} autre(s) affaire(s)`:''}</option>`;
  return `<option value="">— À pourvoir —</option>${meme.length?`<optgroup label="${pfAttr(p.fonction)}">${meme.map(o).join('')}</optgroup>`:''}${autres.length?`<optgroup label="Autres fonctions">${autres.map(c=>o(c).replace('</option>',' — '+esc(c.fonction)+'</option>')).join('')}</optgroup>`:''}`};
 const lignes=P.slice().sort((a,b)=>pfEqNiveau(a.fonction)-pfEqNiveau(b.fonction)||a.ordre-b.ordre).map(p=>{const c=C[p.collaborateur_id];return `<tr class="${p.confirme&&c?'pf-sel':''}">
  <td><b>${esc(p.fonction)}</b>${p.origine==='manuel'?' <span class="badge gray">Ajouté</span>':''}<div class="pf-sub">${esc(p.responsabilites||'')}</div>${(p.qualifications||[]).length?`<div class="pf-sub">Qualifications : ${esc(p.qualifications.join(', '))}</div>`:''}</td>
  <td><select class="field sm" onchange="pfEqPoste(${pfJs(lot)},${p.id},{collaborateur_id:this.value?Number(this.value):null,confirme:false})">${options(p)}</select>${c&&c.habilitations?`<div class="pf-sub">${esc(c.habilitations)}${c.experience?' · '+esc(c.experience)+' ans':''}</div>`:''}</td>
  <td class="nowrap pf-eq-ph">${PF_PHASES.map(([k,l])=>`<label title="${l}"><input type="checkbox" ${(p.phases||[]).includes(k)?'checked':''} onchange="pfEqPhase(${pfJs(lot)},${p.id},'${k}',this.checked)">${({preparation:'Prépa',travaux:'Travaux',reception:'Réception'})[k]}</label>`).join('')}</td>
  <td class="small">${(p.sources||[]).length?(p.sources.map(s=>sieSrc(s)).join(' ')):''}${p.justification?`<div class="pf-sub">${esc(p.justification)}</div>`:''}</td>
  <td class="nowrap">${c?`<button class="btn sm ${p.confirme?'ghost':'primary'}" onclick="pfEqPoste(${pfJs(lot)},${p.id},{confirme:${!p.confirme}})">${p.confirme?'✓ Confirmé':'Confirmer'}</button>`:'<span class="badge amber">À pourvoir</span>'}<button class="btn sm ghost pf-ico" title="Supprimer le poste" onclick="if(confirm('Supprimer ce poste ?'))pfEqAppel(${pfJs(lot)},'/postes/${p.id}',{method:'DELETE'})">✕</button></td></tr>`}).join('');
 const tab=pfCarte('Postes et affectations','Choisissez la personne de chaque poste parmi les collaborateurs SIE (les moins chargés et les plus expérimentés sont proposés d’abord), puis confirmez.',
  `${btns}<button class="btn sm" ${pourvus>conf?'':'disabled'} onclick="pfEqAppel(${pfJs(lot)},'/confirmer?lot=${encodeURIComponent(lot)}',{method:'POST'},'Affectations confirmées.')">✓ Tout confirmer</button>`,
  `<div class="table-wrap"><table class="pf-table pf-eq-t"><thead><tr><th>Poste</th><th>Collaborateur</th><th>Phases</th><th>Fondement</th><th></th></tr></thead><tbody>${lignes}</tbody></table></div>`);
 const a=d.analyse||{};
 const fond=pfCarte('Exigences du DCE sur les moyens humains',a.mode==='ia'?`Lues par ${esc(a.modele||'l’IA')} dans ${a.extraits||0} extrait(s) du DCE. Seules les fonctions de SIE ont été transmises, aucun nom.`:'Organisation type SIE (sans IA) : vérifiez les exigences dans le RC et le cadre de réponse.','',
  `<div class="card-body">${a.erreur?`<p class="pf-warn">${esc(a.erreur)}</p>`:''}${(a.exigences||[]).map(x=>`<div class="pf-regle">${esc(x.texte)} ${(x.sources||[]).map(s=>sieSrc(s)).join(' ')}</div>`).join('')||'<p class="small muted">Aucune exigence particulière relevée.</p>'}
   ${(a.manques||[]).length?`<h4 class="pf-h4">Exigé par le DCE, absent chez SIE</h4>${a.manques.map(x=>`<div class="pf-regle"><span class="badge red">Manque</span> ${esc(x.texte)} ${(x.sources||[]).map(s=>sieSrc(s)).join(' ')}</div>`).join('')}`:''}
   ${((a.controle||{}).fonctions_ecartees||[]).length?`<p class="pf-note">Fonction(s) proposée(s) par l’IA mais absente(s) du fichier SIE, écartée(s) : ${esc(a.controle.fonctions_ecartees.join(', '))}.</p>`:''}</div>`);
 return tete+ong+kpis+org+tab+fond+pfColCarte(true);
}
// Paramètres : onglet « Collaborateurs »
const pfParametresV3Col=pfParametresV3;
pfParametresV3=function(){
 const col=pfParamOnglet==='collaborateurs';if(col)pfParamOnglet='users';
 let h=pfParametresV3Col();
 h=h.replace('<div class="pf-tabs">',`<div class="pf-tabs"><button class="${col?'on':''}" onclick="pfParamOnglet='collaborateurs';render()">Collaborateurs <b class="pf-count-b">${(pfCol.liste||[]).length}</b></button>`);
 if(!col)return h;
 pfParamOnglet='collaborateurs';h=h.replace(/<button class="on" onclick="pfParamOnglet='users'/,`<button class="" onclick="pfParamOnglet='users'`);
 const i=h.indexOf('</div>',h.indexOf('<div class="pf-tabs">'))+6;return h.slice(0,i)+pfColCarte(false);
};


// ---------------------------------------------------------------------------------------------- étape 8 : mémoire technique (F8)
// Contrôle de couverture (critères notés, vigilances, RSE, équipe, planning, volume), relecture par l'IA critère par critère,
// rédaction des sections vides en une fois (propositions sourcées à relire), insertion de l'équipe projet confirmée.
const pfCouv={donnees:{},occ:''};
function pfCouvCharger(id,lot,force){const k=id+'|'+lot;if(pfCouv.donnees[k]&&!force)return;pfCouv.donnees[k]=pfCouv.donnees[k]||{chargement:true};
 sieJson('/api/memoire/'+encodeURIComponent(id)+'/couverture?lot='+encodeURIComponent(lot)).then(r=>{pfCouv.donnees[k]=r;if(state.view==='memoire')render()}).catch(e=>{pfCouv.donnees[k]={erreur:e.message}})}
async function pfCouvRelire(lot){const id=sieCurrentId();pfCouv.occ='relecture';render();
 try{pfCouv.donnees[id+'|'+lot]=await sieJson('/api/memoire/'+encodeURIComponent(id)+'/relecture?lot='+encodeURIComponent(lot),{method:'POST'});toast('Relecture terminée : voir les manques par critère.')}catch(e){alert(e.message)}pfCouv.occ='';render()}
function pfCouvOuvrir(sid){pfMem.ouvertes[sid]=true;render();setTimeout(()=>document.querySelector(`[data-k="mem${sid}"]`)?.scrollIntoView({block:'center'}),60)}
async function pfMemToutRediger(lot){
 const id=sieCurrentId(),d=pfMem.donnees[pfMemCle(id,lot)],vides=(d.sections||[]).filter(s=>!String(s.contenu||'').trim());
 if(!vides.length){toast('Toutes les sections ont déjà un texte.');return}
 if(!confirm(`Demander à l’IA un premier jet pour ${vides.length} section(s) vide(s) ? Chaque texte est inséré dans sa section, marqué « Rédigé » et reste à relire.`))return;
 let n=0;pfCouv.occ='rediger';
 for(const s of vides){pfCouv.etape=`Section ${++n}/${vides.length} : ${s.titre}`;render();
  try{const r=await sieJson('/api/ia/'+encodeURIComponent(id)+'/rediger',pfMemJson('POST',{critere:s.critere||('S'+s.id),libelle:s.titre,consignes:s.aide||'',lot:lot||null,longueur:500}));
   const texte=String(r.texte||'').replace(/\s*\[S\d+(?:,\s*S\d+)*\]/g,'').trim();
   if(texte)pfMem.donnees[pfMemCle(id,lot)]=await sieJson('/api/memoire/'+encodeURIComponent(id)+'/sections/'+s.id,pfMemJson('PATCH',{contenu:texte,statut:'redige'}));
  }catch(e){if(!confirm(`Section « ${s.titre} » : ${e.message}\nContinuer avec les suivantes ?`))break}}
 pfCouv.occ='';pfCouv.etape='';pfCouvCharger(id,lot,true);render();toast('Premiers jets insérés : relisez chaque section avant de la valider.');
}
async function pfMemEquipe(lot){
 const id=sieCurrentId(),d=pfMem.donnees[pfMemCle(id,lot)],s=(d.sections||[]).find(x=>x.cle==='humains');
 if(!s){alert('Aucune section « Moyens humains » dans le plan.');return}
 try{const r=await sieJson('/api/equipe/'+encodeURIComponent(id)+'/texte-memoire?lot='+encodeURIComponent(lot));pfMemInserer(lot,s.id,r.texte);toast('Équipe projet insérée dans « '+s.titre+' ».')}
 catch(e){alert(e.message)}
}
function pfCouvCarte(id,lot){
 pfCouvCharger(id,lot);const d=pfCouv.donnees[id+'|'+lot];if(!d||d.chargement||d.erreur)return '';
 const B={ok:['green','Couvert'],partiel:['amber','Partiel'],manque:['red','Manque']},types=[...new Set(d.lignes.map(x=>x.type))];
 const R=d.relecture,rc=R?Object.fromEntries(R.criteres.map(x=>[x.code,x])):{};
 const ia=(sieIA.statut||{}).configure;
 const ligne=x=>{const code=x.type==='Critère noté'?x.libelle.split(' ')[0]:null,r=code&&rc[code];
  return `<div class="pf-couv-l"><span class="badge ${B[x.statut][0]}">${B[x.statut][1]}</span><div><b>${esc(x.libelle)}</b> <span class="pf-sub">${esc(x.detail||'')}</span> ${x.source?sieSrc(x):''}${x.section?` <button class="pf-lienbtn" onclick="pfCouvOuvrir(${x.section})">Ouvrir la section</button>`:''}
   ${r?`<div class="pf-couv-ia"><span class="badge ${({complete:'green',partielle:'amber',absente:'red'})[r.couverture]}">IA : ${esc(r.couverture)}</span> ${r.manques.map(m=>`<div>– ${esc(m)}</div>`).join('')}</div>`:''}</div></div>`};
 return pfCarte(`Contrôle de couverture — ${d.ok}/${d.total}`,'Chaque critère noté, chaque vigilance du DCE, les clauses RSE, l’équipe et le planning doivent se retrouver dans le mémoire. Contrôle par règles ; la relecture IA juge le fond, critère par critère.',
  `${ia?`<button class="btn sm" ${pfCouv.occ?'disabled':''} onclick="pfCouvRelire(${pfJs(lot)})">${pfCouv.occ==='relecture'?'<span class="pf-spin"></span> Relecture…':'✦ Relecture IA'}</button>`:''}<button class="btn sm ghost" onclick="pfCouvCharger('${id}',${pfJs(lot)},true)">↻</button>`,
  `<div class="card-body">${types.map(t=>`<h4 class="pf-h4">${esc(t)}</h4>${d.lignes.filter(x=>x.type===t).map(ligne).join('')}`).join('')}
   ${R&&R.general.length?`<h4 class="pf-h4">Remarques de la relecture (${esc(R.modele||'IA')}, ${esc(new Date(R.date).toLocaleDateString('fr-FR'))})</h4>${R.general.map(g=>`<div class="pf-regle">${esc(g)}</div>`).join('')}`:''}</div>`);
}
const pfMemoireV3Base=PF_VUES.memoire;
function pfMemoireV3(){
 let h=pfMemoireV3Base();const id=sieCurrentId(),lot=(pfChif.lot||{})[id];
 if(pfMem.onglet!=='redaction'||lot===undefined)return h;
 const d=pfMem.donnees[pfMemCle(id,lot)];if(!d||!(d.sections||[]).length)return h;
 const ia=(sieIA.statut||{}).configure,hum=(d.sections||[]).some(x=>x.cle==='humains');
 const outils=(pfCouv.occ==='rediger'?`<span class="pf-sub"><span class="pf-spin"></span> ${esc(pfCouv.etape||'')}</span>`:'')
  +(hum?`<button class="btn sm" onclick="pfMemEquipe(${pfJs(lot)})" title="Ajoute l’organisation de l’équipe confirmée à la section Moyens humains">＋ Équipe projet</button>`:'')
  +(ia?`<button class="btn sm" ${pfCouv.occ?'disabled':''} onclick="pfMemToutRediger(${pfJs(lot)})">✦ Rédiger les sections vides</button>`:'');
 h=h.replace('↓ Exporter en Word</a>','↓ Exporter en Word</a>'+outils);
 const k=h.indexOf('<h3>Mémoire — ');if(k<0)return h;const i=h.lastIndexOf('<section',k);
 return h.slice(0,i)+pfCouvCarte(id,lot)+h.slice(i);
}


// ---------------------------------------------------------------------------------------------- analyse : compléter avec l'IA
// Informations restées « À vérifier » après les règles : l'IA les cherche dans les pièces de l'acheteur. Chaque proposition cite
// son extrait ; SIE l'accepte (elle garde sa source) ou la rejette.
const PF_CHAMPS_IA=['reference','objet','procedure','acheteur','contact','lieu','date_limite','date_limite_questions','visite','validite_offres','delai_execution','forme_prix','variantes','memoire_pages','moa','moe','architecte','sps','ssi','controleur_technique','opc'];
const pfChampsIA={occ:'',rejetes:new Set()};
async function pfCompleterIA(){
 const id=sieCurrentId();pfChampsIA.occ='ia';render();
 try{const r=await sieJson('/api/analyse/'+encodeURIComponent(id)+'/completer-ia',{method:'POST'});pfIALect[id+'|champs|']={resultat:r,date:r.date};
  toast(r.propositions.length?`${r.propositions.length} information(s) trouvée(s) par l’IA sur ${r.manquants.length} : à accepter une par une.`:(r.message||'L’IA n’a rien trouvé de plus dans les pièces de l’acheteur.'))}
 catch(e){alert(e.message)}pfChampsIA.occ='';render();
}
async function pfChampAccepter(cle){
 const id=sieCurrentId(),p=((pfIALect[id+'|champs|']||{}).resultat||{}).propositions.find(x=>x.cle===cle);if(!p)return;
 try{const r=await sieJson('/api/analyse/'+encodeURIComponent(id)+'/champs',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({champ:cle,valeur:p.valeur,source:p.source,page:p.page,origine:'ia',verifie:false})});
  sieAnalyses[id]={...sieAnalyses[id],...r};pfSyncFiche(id);pfRemplir&&pfRemplir(id);delete pfResume[id];if(typeof pfAnaResumeRecharger==='function')pfAnaResumeRecharger();toast(p.libelle+' enregistré(e), avec sa source.')}
 catch(e){alert(e.message)}render();
}
function pfChampsIACarte(id,an){
 pfIACharger(id);const f=an.fiche||{},manq=PF_CHAMPS_IA.filter(k=>(f[k]||{}).statut!=='extrait'),R=((pfIALect[id+'|champs|']||{}).resultat)||null;
 const props=R?R.propositions.filter(p=>manq.includes(p.cle)&&!pfChampsIA.rejetes.has(id+'|'+p.cle)):[];
 if(!manq.length&&!props.length)return '';
 const ia=(sieIA.statut||{}).configure,lib=Object.fromEntries(SIE_CHAMPS);
 return pfCarte(`Informations non trouvées par la lecture automatique (${manq.length})`,`${manq.map(k=>lib[k]||k).join(' · ')}. ${ia?'L’IA peut les chercher dans le RC, le CCAP, l’acte d’engagement et le cadre de réponse : chaque valeur cite sa pièce, vous l’acceptez ou la rejetez.':''}`,
  ia?`<button class="btn sm ${props.length?'':'primary'}" ${pfChampsIA.occ?'disabled':''} onclick="pfCompleterIA()">${pfChampsIA.occ?'<span class="pf-spin"></span> Recherche…':R?'↻ Relancer':'✦ Compléter avec l’IA'}</button>`:'',
  props.length?`<div class="card-body">${props.map(p=>`<div class="pf-couv-l"><span class="badge blue">✦ IA</span><div><b>${esc(p.libelle)} :</b> ${esc(p.valeur)} ${sieSrc({source:p.source,page:p.page,extrait:p.citation})}<div class="pf-sub">« ${esc(p.citation)} »</div></div><span class="pf-q-a"><button class="btn sm primary" onclick="pfChampAccepter('${p.cle}')">Accepter</button><button class="btn sm ghost" onclick="pfChampsIA.rejetes.add('${id}|${p.cle}');render()">Rejeter</button></span></div>`).join('')}${R.rejetes?`<p class="pf-note">${R.rejetes} proposition(s) écartée(s) d’office : valeur absente de l’extrait cité.</p>`:''}</div>`
  :R?`<div class="card-body"><p class="small muted">Dernière recherche : rien de plus trouvé dans les pièces de l’acheteur${R.rejetes?` (${R.rejetes} proposition(s) écartée(s) faute de preuve)`:''}. Ces informations sont peut-être absentes du DCE : voir les questions à la MOA.</p></div>`:'');
}

// ---------------------------------------------------------------------------------------------- branchement
Object.assign(PF_VUES,{dce:pfDceV3,analyse:pfAnalyseV3,dashboard:pfDashboardV3,lots:pfLots,questions:pfQuestionsV3,rag:pfRagV3,equipe:pfEquipeV3,memoire:pfMemoireV3,parametres:pfParametresV3});
if(typeof sieIA!=='undefined'&&!sieIA.statut)sieJson('/api/ia/statut').then(r=>{sieIA.statut=r}).catch(()=>{});
const pfRenderV2=render;
render=function(){if(PF_RETIRES.has(state.view))state.view='dashboard';return pfRenderV2()};
render();
