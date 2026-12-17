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
  questions:v3.questions||'afaire',rag:v3.rag||'afaire',equipe:v3.equipe||'afaire'};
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
const pfQuestionsV3=()=>pfEtapeAVenir('Questions à la maîtrise d’ouvrage','Dès l’analyse du DCE, les questions de clarification à transmettre avant la date limite.',
 ['Questions proposées par lot à partir des alertes, incohérences, risques et informations manquantes','Pour chacune : lot, source, problème identifié, formulation prête à transmettre, priorité','Modification, validation et export de la liste ; envoi manuel par SIE','Intégration des réponses reçues et actualisation de l’analyse']);
const pfRagV3=()=>pfEtapeAVenir('Affaires similaires','Les affaires passées de SIE les plus proches de cette consultation, trouvées dans les archives par le moteur de l’équipe 1.',
 ['Recherche par nature des travaux, lots, typologie, contraintes, phasage et délais','Pour chaque affaire : similitudes, documents exploitables et justification','Sélection ou rejet des références par SIE']);
const pfEquipeV3=()=>pfEtapeAVenir('Équipe projet','Une équipe nominative dimensionnée pour l’affaire, à partir des collaborateurs réels de SIE.',
 ['Organigramme nominatif, fonctions, responsabilités et effectifs par phase et par lot','Uniquement des collaborateurs et des CV réels, importés depuis le fichier tenu par SIE','Affectations confirmées et modifiables par SIE, puis reprises dans le planning et le mémoire']);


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

// ---------------------------------------------------------------------------------------------- paramètres essentiels
const pfParametresV3Base=PF_VUES.parametres;
function pfParametresV3(){
 if(['suppliers','visitors','regles'].includes(pfParamOnglet))pfParamOnglet='users';
 return pfParametresV3Base().replace(/Référentiels partagés par toutes les consultations[^<]*/,'Comptes, équipe SIE, identité de l’entreprise, système et sauvegardes.').replace(/<button class="[^"]*" onclick="pfParamOnglet='(suppliers|visitors|regles)'[^>]*>[\s\S]*?<\/button>/g,'');
}

// ---------------------------------------------------------------------------------------------- branchement
Object.assign(PF_VUES,{dce:pfDceV3,dashboard:pfDashboardV3,lots:pfLots,questions:pfQuestionsV3,rag:pfRagV3,equipe:pfEquipeV3,parametres:pfParametresV3});
const pfRenderV2=render;
render=function(){if(PF_RETIRES.has(state.view))state.view='dashboard';return pfRenderV2()};
render();
