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
  +(c?`<div class="navtitle">Traitement de la consultation</div><div class="navtitle pf-navcase" title="${esc(c.name||'')}">${esc(c.id)}</div>`
   +PF_ETAPES.map(([k,l],i)=>b(k,String(i+1),l,`<span class="pf-dot ${e[k]}">${PF_PICTO[e[k]]}</span>`)).join(''):'')
  +`<div class="navtitle">Administration</div>`+b('parametres','⚙','Paramètres');
 const crumb=document.getElementById('crumb');if(crumb)crumb.textContent=(PF_TITRES[state.view]||'')+(c&&!['dashboard','affaires','parametres'].includes(state.view)?' · '+c.id:'');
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
  <td><div class="pf-ref">${esc(x.c.id)}</div><div class="pf-sub">${esc(x.c.name||'')}</div><div class="pf-sub muted">${esc(x.c.client||'')}</div></td>
  <td>${lotsTxt(x)}</td>
  <td class="nowrap">${esc(x.ech.txt)}<div>${x.st==='En préparation'?pfBadgeJ(x.ech.j):pfBadgeStatut(x.c)}</div></td>
  <td class="nowrap">${esc(x.q.txt)}<div>${x.q.j!=null&&x.st==='En préparation'?(x.q.j<0?'<span class="badge gray">Passée</span>':pfBadgeJ(x.q.j)):''}</div></td>
  <td><div class="pf-mini">${PF_ETAPES.map(([k,l])=>`<i class="${x.e[k]}" title="${esc(l)}"></i>`).join('')}</div><div class="pf-sub">${avance(x.e)}/${PF_ETAPES.length}${x.e._ouvertes?` · <span class="pf-warn">${x.e._ouvertes} alerte(s)</span>`:''}</div></td>
  <td class="right">${x.st==='En préparation'&&x.ech.j!=null&&x.ech.j<0?`<select class="field sm" onclick="event.stopPropagation()" onchange="pfChangerStatut(${x.i},this.value)"><option>Remise passée : statut ?</option>${PF_STATUTS.slice(1).map(s=>`<option>${s}</option>`).join('')}</select>`:p&&x.st==='En préparation'?`<button class="btn sm" onclick="event.stopPropagation();pfOuvrir(${x.i},'${p[0]}')">${esc(p[1])} →</button>`:''}</td></tr>`};
 const table=rows=>`<div class="table-wrap"><table class="pf-table"><thead><tr><th>Consultation</th><th>Lots retenus</th><th>Remise des offres</th><th>Limite des questions</th><th>Avancement</th><th></th></tr></thead><tbody>${rows.map(ligne).join('')}</tbody></table></div>`;
 const jour=new Date().toLocaleDateString('fr-FR',{weekday:'long',day:'numeric',month:'long'});
 return pfTete('Tableau de bord',`${jour.charAt(0).toUpperCase()+jour.slice(1)} · ${enCours.length} consultation(s) en préparation`,`<button class="btn primary" onclick="go('affaires')">＋ Nouvelle consultation</button>`)
 +`<div class="pf-kpis">
  <div class="pf-kpi"><span>En préparation</span><b>${enCours.length}</b><small>${all.length} au total</small></div>
  <div class="pf-kpi ${urgentes.length?'warn':''}"><span>Remises sous 7 jours</span><b>${urgentes.length}</b><small>${urgentes.length?esc(urgentes.map(x=>x.c.id).join(', ')):'Aucune urgence'}</small></div>
  <div class="pf-kpi ${questions.length?'warn':''}"><span>Questions à transmettre sous 7 jours</span><b>${questions.length}</b><small>${questions.length?esc(questions.map(x=>x.c.id).join(', ')):'Aucune échéance proche'}</small></div>
  <div class="pf-kpi ${alertes?'warn':''}"><span>Alertes ouvertes</span><b>${alertes}</b><small>Points de vigilance des DCE en cours</small></div></div>`
 +pfCarte('En préparation','Triées par date de remise. Cliquez une ligne pour ouvrir la consultation à sa prochaine étape.','',enCours.length?table(enCours):pfVide('Aucune consultation en préparation.',`<button class="btn" onclick="go('affaires')">＋ Nouvelle consultation</button>`))
 +(hist.length?`<details class="pf-fold"><summary>Historique : déposées, gagnées, perdues ou abandonnées (${hist.length})</summary>${table(hist)}</details>`:'');
}
function pfAccueilV3(){
 return `<section class="card"><div class="card-body pf-empty"><h3>Commencez par importer un DCE</h3><p>Une consultation par appel d’offres. L’outil vous accompagne dans la préparation de la réponse technique :</p>
 <ol class="pf-ol">${PF_ETAPES.map(([,l])=>`<li>${esc(l)}</li>`).join('')}</ol><button class="btn primary" onclick="go('affaires')">＋ Nouvelle consultation</button></div></section>`;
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

// ---------------------------------------------------------------------------------------------- paramètres essentiels
const pfParametresV3Base=PF_VUES.parametres;
function pfParametresV3(){
 if(['suppliers','visitors','regles'].includes(pfParamOnglet))pfParamOnglet='users';
 return pfParametresV3Base().replace(/Référentiels partagés par toutes les consultations[^<]*/,'Comptes, équipe SIE, identité de l’entreprise, système et sauvegardes.').replace(/<button class="[^"]*" onclick="pfParamOnglet='(suppliers|visitors|regles)'[^>]*>[\s\S]*?<\/button>/g,'');
}

// ---------------------------------------------------------------------------------------------- branchement
Object.assign(PF_VUES,{dashboard:pfDashboardV3,lots:pfLots,questions:pfQuestionsV3,rag:pfRagV3,equipe:pfEquipeV3,parametres:pfParametresV3});
const pfRenderV2=render;
render=function(){if(PF_RETIRES.has(state.view))state.view='dashboard';return pfRenderV2()};
render();
