/* Planning prévisionnel : proposé par algorithme (délai du DCE, poids des familles du chiffrage), corrigé par SIE,
   exporté en Excel au format des plannings SIE. Contraintes de phasage lisibles par l'IA (extraits du DCE cités). */

const pfPl={donnees:{},charge:{},minuteur:null,occupe:''};
const PF_BLOCS=[['preparation','Préparation'],['travaux','Travaux d’exécution'],['reception','OPR et réception']];
PF_IA_SECTIONS.planning=[['delais','Délais'],['phases','Phasage imposé'],['contraintes','Contraintes de chantier'],['jalons','Jalons imposés']];
const pfPlCle=(id,lot)=>id+'|'+lot;
function pfPlCharger(id,lot,force){
 const k=pfPlCle(id,lot);if(pfPl.charge[k]&&!force)return;pfPl.charge[k]=true;
 sieJson('/api/planning/'+encodeURIComponent(id)+'?lot='+encodeURIComponent(lot)).then(r=>{pfPl.donnees[k]=r;if(state.view==='planning')render()}).catch(e=>{pfPl.donnees[k]={erreur:e.message};render()});
}
async function pfPlProposer(lot,ia){
 const id=sieCurrentId(),d=pfPl.donnees[pfPlCle(id,lot)]||{};
 if((d.taches||[]).length&&!confirm('Remplacer le planning actuel par une nouvelle proposition ?'))return;
 const duree=document.getElementById('pf-pl-duree')?.value,date_debut=document.getElementById('pf-pl-debut')?.value||'';
 pfPl.occupe='proposer';render();
 try{pfPl.donnees[pfPlCle(id,lot)]=await sieJson('/api/planning/'+encodeURIComponent(id)+'/proposer',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({lot,duree:Number(duree)||null,date_debut,ia:!!ia})});
  const r=pfPl.donnees[pfPlCle(id,lot)],e=r.planning&&r.planning.ia;toast(e&&e.erreur?e.erreur:'Planning proposé : ajustez les tâches, puis validez.')}catch(e){alert(e.message)}finally{pfPl.occupe='';render()}
}
function pfPlSauver(lot,valide,immediat){
 const id=sieCurrentId(),d=pfPl.donnees[pfPlCle(id,lot)];if(!d)return;
 const p=d.planning||(d.planning={});p.valide=valide?1:0;
 clearTimeout(pfPl.minuteur);
 const envoi=async()=>{try{const r=await sieJson('/api/planning/'+encodeURIComponent(id),{method:'PUT',headers:{'Content-Type':'application/json'},
   body:JSON.stringify({lot,date_debut:p.date_debut||'',duree:p.duree||null,effectif:p.effectif??null,valide:!!valide,taches:d.taches})});
   pfPl.donnees[pfPlCle(id,lot)]=r;if(valide)toast('Planning validé.');if(immediat)render()}catch(e){alert(e.message);pfPlCharger(id,lot,true)}};
 if(immediat)envoi();else pfPl.minuteur=setTimeout(envoi,600);
}
function pfPlModifier(lot,i,champ,v){
 const d=pfPl.donnees[pfPlCle(sieCurrentId(),lot)],t=d.taches[i];if(!t)return;
 if(champ==='debut')v=Math.max(0,(parseInt(v,10)||1)-1);else if(champ==='duree')v=Math.max(1,parseInt(v,10)||1);
 t[champ]=v;pfPlSauver(lot,false);render();
}
function pfPlParam(lot,champ,v){const d=pfPl.donnees[pfPlCle(sieCurrentId(),lot)];const p=d.planning||(d.planning={});p[champ]=champ==='date_debut'?v:(v===''?null:Number(String(v).replace(',','.')));pfPlSauver(lot,false);render()}
function pfPlDeplacer(lot,i,sens){const t=pfPl.donnees[pfPlCle(sieCurrentId(),lot)].taches,j=i+sens;if(j<0||j>=t.length||t[j].bloc!==t[i].bloc)return;[t[i],t[j]]=[t[j],t[i]];pfPlSauver(lot,false,true)}
function pfPlSupprimer(lot,i){const t=pfPl.donnees[pfPlCle(sieCurrentId(),lot)].taches;t.splice(i,1);pfPlSauver(lot,false,true)}
function pfPlAjouter(lot,bloc){
 const d=pfPl.donnees[pfPlCle(sieCurrentId(),lot)],t=d.taches;const der=[...t].reverse().find(x=>x.bloc===bloc);
 const n={bloc,nom:'Nouvelle tâche',debut:der?der.debut:0,duree:2,jalon:false};
 const k=der?t.lastIndexOf(der)+1:(bloc==='preparation'?0:t.length);t.splice(k,0,n);pfPlSauver(lot,false,true);
}
function pfPlCliquer(lot,i,ev,W){const r=ev.currentTarget.getBoundingClientRect();const s=Math.floor((ev.clientX-r.left)/W);pfPlModifier(lot,i,'debut',s+1)}
function pfPlanningV2(){
 const id=sieCurrentId();if(!id)return pfVide('Choisissez une consultation.');
 pfChifCharger(id);
 const tete=pfTete('Planning prévisionnel','Proposé à partir du délai, du phasage et des contraintes du DCE et de l’équipe projet, sur le modèle des plannings de SIE. Ajustez chaque tâche (responsable, début, durée), validez, puis exportez-le ; il est repris dans le mémoire technique.','');
 const c=pfChif.donnees[id];if(!c)return tete+pfCarte('Chargement…','','','<div class="card-body"><p class="muted">Lecture…</p></div>');
 const lots=pfChifLots(id);
 if(pfChif.lot[id]===undefined||!lots.some(l=>l.code===pfChif.lot[id]))pfChif.lot[id]=lots[0].code;
 const lot=pfChif.lot[id];pfPlCharger(id,lot);
 const d=pfPl.donnees[pfPlCle(id,lot)];
 const onglets=lots.length>1?`<div class="pf-tabs">${lots.map(l=>`<button class="${l.code===lot?'on':''}" onclick="pfChif.lot['${id}']=${pfJs(l.code)};render()">${esc(l.libelle.length>60?l.libelle.slice(0,58)+'…':l.libelle)}</button>`).join('')}</div>`:'';
 if(!d)return tete+onglets+pfCarte('Chargement…','','','<div class="card-body"><p class="muted">Lecture du planning…</p></div>');
 if(d.erreur)return tete+onglets+pfCarte('Indisponible','','',`<div class="card-body"><p class="pf-warn">${esc(d.erreur)}</p></div>`);
 const p=d.planning||{},t=d.taches||[];
 const duree=p.duree||d.semaines_dce||26;
 const params=pfCarte('Paramètres','La durée vient du délai d’exécution lu dans le DCE ; modifiez-la si besoin avant de proposer.','',`<div class="card-body pf-grid4">
  <div class="pf-kv-l"><span>Délai du DCE</span><b>${d.delai_dce?esc(d.delai_dce)+(d.semaines_dce?` (${d.semaines_dce} semaines)`:''):'<span class="muted">non trouvé</span>'}</b></div>
  <label class="pf-f"><span>Durée totale (semaines)</span><input class="field" id="pf-pl-duree" type="number" min="4" max="520" value="${duree}" ${t.length?`onchange="pfPlParam(${pfJs(lot)},'duree',this.value)"`:''}></label>
  <label class="pf-f"><span>Démarrage prévisionnel</span><input class="field" id="pf-pl-debut" type="date" value="${pfAttr(p.date_debut||'')}" ${t.length?`onchange="pfPlParam(${pfJs(lot)},'date_debut',this.value)"`:''}></label>
  <label class="pf-f"><span>Effectif moyen (personnes)</span><input class="field" inputmode="decimal" value="${p.effectif??''}" placeholder="d’après l’équipe" ${t.length?`onchange="pfPlParam(${pfJs(lot)},'effectif',this.value)"`:'disabled'}></label>
  <div class="pf-edit-actions" style="grid-column:1/-1"><button class="btn ${t.length?'':'primary'}" ${pfPl.occupe?'disabled':''} onclick="pfPlProposer(${pfJs(lot)},${!!(sieIA.statut||{}).configure})">${pfPl.occupe==='proposer'?'<span class="pf-spin"></span> Réflexion en cours…':t.length?'↻ Nouvelle proposition':'✦ Proposer un planning'+((sieIA.statut||{}).configure?' (IA)':'')}</button>${(sieIA.statut||{}).configure?`<button class="btn ghost sm" ${pfPl.occupe?'disabled':''} onclick="pfPlProposer(${pfJs(lot)},false)" title="Sans IA : préparation, corps d’état du lot, réception">Sans IA</button>`:''}
  ${p.base&&t.length?`<span class="muted">${p.base==='ia'?'Proposé par l’IA à partir des délais, du phasage et des contraintes du DCE et des fonctions de l’équipe projet.':p.base==='intitule'?'Corps d’état déduits de l’intitulé du lot, à ajuster.':'Durées des travaux pondérées par '+(p.base==='heures'?'les heures de main-d’œuvre':p.base==='montant'?'le montant chiffré':'le nombre d’articles')+' de chaque famille.'}</span>`:''}</div></div>`);
 const eqL=d.equipe||[],E=d.effectifs_equipe;
 const eqCarte=pfCarte('Équipe projet du lot',eqL.length?`${eqL.filter(x=>x.collaborateur_id).length} personne(s) · effectif ${E.preparation} en préparation, ${E.travaux} en travaux, ${E.reception} en réception. Chaque tâche a un responsable de l’équipe.`:'Aucune équipe pour ce lot : composez-la à l’étape Équipe projet pour affecter les responsables des tâches.',eqL.length?'':`<button class="btn sm" onclick="go('equipe')">Équipe projet →</button>`,'');
 const iaInfo=p.ia&&(p.ia.hypotheses||[]).length?pfCarte('Hypothèses de la proposition','Choix de planning non imposés par le DCE : à confirmer ou corriger.','',`<div class="card-body">${p.ia.hypotheses.map(h=>`<div class="pf-regle">${esc(h)}</div>`).join('')}${p.ia.controle&&p.ia.controle.taches_recadrees?`<p class="pf-note">${p.ia.controle.taches_recadrees} tâche(s) recadrée(s) dans le délai.</p>`:''}</div>`):'';
 const ia=pfCarte('Contraintes de planning dans le DCE','L’IA relève dans le RC, le CCAP et le CCTP les délais, le phasage, les contraintes de chantier et les jalons, chacun avec sa page. À reporter dans le planning.','',`<div class="card-body">${pfIABloc('planning',lot,'Lire les contraintes du DCE')}</div>`);
 if(!t.length)return tete+onglets+eqCarte+params+ia;
 const fin=Math.max(duree,...t.map(x=>x.debut+x.duree)),W=fin>60?11:fin>30?16:22;
 let d0=null;try{if(p.date_debut)d0=new Date(p.date_debut+'T00:00:00')}catch(e){}
 const mois=Array.from({length:Math.ceil(fin/4)},(_,m)=>`<div style="width:${Math.min(4,fin-m*4)*W}px">M${m+1}</div>`).join('');
 const sem=Array.from({length:fin},(_,s)=>`<div style="width:${W}px" title="S${s+1}${d0?' — '+new Date(d0.getTime()+s*7*864e5).toLocaleDateString('fr-FR'):''}">${W>=16||s%4===0?s+1:''}</div>`).join('');
 const ligne=(x,i)=>`<tr><td class="pf-pl-nom"><input class="field" value="${pfAttr(x.nom)}" onchange="pfPlModifier(${pfJs(lot)},${i},'nom',this.value)"></td>
  <td><select class="field sm pf-pl-resp" onchange="pfPlModifier(${pfJs(lot)},${i},'responsable',this.value?Number(this.value):null)"><option value="">—</option>${eqL.filter(e=>e.collaborateur_id).map(e=>`<option value="${e.collaborateur_id}" ${e.collaborateur_id===x.responsable?'selected':''}>${esc(e.nom)} · ${esc(e.fonction)}</option>`).join('')}</select>${(x.sources||[]).length?`<div>${x.sources.map(z=>sieSrc(z)).join(' ')}</div>`:''}</td>
  <td><input class="field pf-pl-n" type="number" min="1" value="${x.debut+1}" onchange="pfPlModifier(${pfJs(lot)},${i},'debut',this.value)"></td>
  <td><input class="field pf-pl-n" type="number" min="1" value="${x.duree}" onchange="pfPlModifier(${pfJs(lot)},${i},'duree',this.value)"></td>
  <td class="pf-pl-track" title="Cliquez dans la frise pour déplacer le début"><div class="pf-pl-grille" style="width:${fin*W}px;background-size:${W*4}px 100%" onclick="pfPlCliquer(${pfJs(lot)},${i},event,${W})"><div class="pf-pl-barre ${x.bloc} ${x.jalon?'jalon':''}" style="left:${x.debut*W}px;width:${x.jalon?W:x.duree*W}px"></div></div></td>
  <td class="nowrap"><button class="pf-lienbtn" title="Monter" onclick="pfPlDeplacer(${pfJs(lot)},${i},-1)">↑</button><button class="pf-lienbtn" title="Descendre" onclick="pfPlDeplacer(${pfJs(lot)},${i},1)">↓</button><button class="pf-lienbtn" title="Jalon" onclick="pfPlModifier(${pfJs(lot)},${i},'jalon',${!x.jalon})">◆</button><button class="pf-lienbtn" title="Supprimer" onclick="pfPlSupprimer(${pfJs(lot)},${i})">✕</button></td></tr>`;
 const corps=PF_BLOCS.map(([b,l])=>`<tr class="pf-sec"><td colspan="5">${l}</td><td><button class="pf-lienbtn" onclick="pfPlAjouter(${pfJs(lot)},'${b}')">＋ Tâche</button></td></tr>`+t.map((x,i)=>x.bloc===b?ligne(x,i):'').join('')).join('');
 const gantt=pfCarte(`Planning — ${duree} semaines${p.valide?' <span class="badge green">validé</span>':''}`,'Début et durée en semaines (S1 = semaine du démarrage). Les modifications sont enregistrées aussitôt.',
  `<a class="btn sm" href="/api/planning/${encodeURIComponent(id)}/export.xlsx?lot=${encodeURIComponent(lot)}">↓ Exporter en Excel</a>${p.valide?'':`<button class="btn sm primary" onclick="pfPlSauver(${pfJs(lot)},true,true)">✓ Valider le planning</button>`}`,
  `<div class="table-wrap pf-pl"><table class="pf-table"><thead><tr><th>Tâche</th><th>Responsable</th><th>Début</th><th>Durée</th><th><div class="pf-pl-axe">${mois}</div><div class="pf-pl-axe s">${sem}</div></th><th></th></tr></thead><tbody>${corps}</tbody></table></div>
   ${p.effectif?`<p class="pf-note">Effectif moyen : ${pfNb(p.effectif,1)} personne(s).</p>`:''}`);
 return tete+onglets+eqCarte+params+gantt+iaInfo+ia;
}
PF_VUES.planning=pfPlanningV2;
