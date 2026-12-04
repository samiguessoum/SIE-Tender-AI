/* Mémoire technique : plan tiré du DCE (critères notés, plan imposé ou trame SIE), une section par point noté,
   contenus SIE réutilisables, rédaction IA sourcée (branchement prévu pour le futur moteur SIE), export Word. */

const pfMem={donnees:{},charge:{},cadre:{},identite:null,blocs:null,onglet:'redaction',ia:{},minuteurs:{},ouvertes:{}};
const PF_STATUT_SEC={a_rediger:['À rédiger','gray'],redige:['Rédigé','blue'],valide:['Validé','green']};
const pfMemCle=(id,lot)=>id+'|'+lot;
function pfMemCharger(id,lot,force){
 const k=pfMemCle(id,lot);if(pfMem.charge[k]&&!force)return;pfMem.charge[k]=true;
 sieJson('/api/memoire/'+encodeURIComponent(id)+'?lot='+encodeURIComponent(lot)).then(r=>{pfMem.donnees[k]=r;if(state.view==='memoire')render()}).catch(e=>{pfMem.donnees[k]={erreur:e.message};render()});
 pfMemCadre(id,lot);
}
function pfMemCadre(id,lot){sieJson('/api/memoire/'+encodeURIComponent(id)+'/cadre?lot='+encodeURIComponent(lot)).then(r=>{pfMem.cadre[pfMemCle(id,lot)]=r;if(state.view==='memoire')render()}).catch(()=>{})}
const PF_IDENTITE=[['raison_sociale','Raison sociale'],['adresse','Adresse postale'],['telephone','Téléphone'],['courriel','Courriel'],['site','Site internet'],['siret','N° SIRET'],['horaires','Horaires d’ouverture'],['referent','Interlocuteur référent (nom, qualité, coordonnées)'],['fermeture','Période(s) de fermeture annuelle']];
function pfMemCadreCarte(id,lot){
 const c=pfMem.cadre[pfMemCle(id,lot)];if(!c||!c.document)return '';
 const rub=c.rubriques.filter(r=>!r.prix&&!c.rubriques.some(x=>x.code.startsWith(r.code+'.'))),ok=rub.filter(r=>r.section&&r.section.mots).length;
 return pfCarte('Cadre de réponse de l’acheteur',`<b>${esc(c.document.filename)}</b> — document noté, à remettre complété. Le texte de chaque section rattachée à un point noté est recopié dans la case prévue ; l’identité de SIE remplit le tableau d’identification. Le fichier de l’acheteur n’est jamais modifié : l’outil en remplit une copie.`,
  `<a class="btn sm primary" href="/api/memoire/${encodeURIComponent(id)}/cadre.docx?lot=${encodeURIComponent(lot)}" onclick="setTimeout(()=>pfMemCadre('${id}',${pfJs(lot)}),800)">↓ Cadre rempli (Word)</a>`,
  `<div class="card-body"><div class="pf-mem-rubs">${rub.map(r=>`<div class="pf-mem-rub"><span class="badge ${r.section?(r.section.mots?'green':'amber'):'gray'}">${esc(r.code)}</span> <span>${esc(r.libelle.replace(/^\s*(sous[- ]?)?crit[èe]re\s*[\d.]+\s*[:–-]?\s*/i,''))}</span>
   <span class="small muted">${r.section?(r.section.mots?r.section.mots+' mots':'section vide'):'aucune section rattachée'}</span></div>`).join('')}</div>
   <p class="small">${ok} / ${rub.length} point(s) noté(s) rédigé(s).${c.identite_vide.length?` Identité SIE incomplète (${c.identite_vide.length} champ(s)) : <a href="#" onclick="pfMem.onglet='blocs';render();return false">la compléter</a>.`:''}</p></div>`);
}
function pfMemBlocs(force){if(pfMem.blocs&&!force)return;pfMem.blocs={blocs:[],pied:'',trame:[]};sieJson('/api/memoire-blocs').then(r=>{pfMem.blocs=r;if(state.view==='memoire')render()}).catch(()=>{})}
async function pfMemAppel(lot,url,opt){
 const id=sieCurrentId();
 try{pfMem.donnees[pfMemCle(id,lot)]=await sieJson('/api/memoire/'+encodeURIComponent(id)+url,opt);render()}catch(e){alert(e.message);pfMemCharger(id,lot,true)}
}
const pfMemJson=(m,b)=>({method:m,headers:{'Content-Type':'application/json'},body:JSON.stringify(b)});
function pfMemPlan(lot,source){
 const d=pfMem.donnees[pfMemCle(sieCurrentId(),lot)];
 if((d.sections||[]).length&&!confirm('Reconstruire le plan ? Le texte déjà rédigé est conservé (dans sa section, ou en fin de mémoire si la section disparaît).'))return;
 pfMemAppel(lot,'/plan',pfMemJson('POST',{lot,source}));
}
function pfMemSection(lot,sid,champs,silencieux){
 const id=sieCurrentId();
 if(silencieux){const loc=(pfMem.donnees[pfMemCle(id,lot)].sections||[]).find(x=>x.id===sid);if(loc)Object.assign(loc,champs);
  clearTimeout(pfMem.minuteurs[sid]);pfMem.minuteurs[sid]=setTimeout(async()=>{try{pfMem.donnees[pfMemCle(id,lot)]=await sieJson('/api/memoire/'+encodeURIComponent(id)+'/sections/'+sid,pfMemJson('PATCH',champs));pfMemMajCompteurs(lot)}catch(e){alert(e.message)}},700);return}
 pfMemAppel(lot,'/sections/'+sid,pfMemJson('PATCH',champs));
}
function pfMemMajCompteurs(lot){
 const d=pfMem.donnees[pfMemCle(sieCurrentId(),lot)];const el=document.getElementById('pf-mem-pages');
 if(el&&d)el.innerHTML=pfMemPages(d);
 (d.sections||[]).forEach(s=>{const x=document.getElementById('pf-mem-mots-'+s.id);if(x)x.textContent=s.mots+' mots'});
}
function pfMemPages(d){const e=d.pages_estimees,m=d.pages_max;return `<b class="${m&&e>m?'pf-rouge':''}">≈ ${pfNb(e,1)} page(s)</b>${m?` / ${m} maximum`:''}`}
function pfMemEntete(lot,champs){const d=pfMem.donnees[pfMemCle(sieCurrentId(),lot)],m=d.memoire||{};pfMemAppel(lot,'',pfMemJson('PUT',{lot,statut:m.statut||'Brouillon',responsable:m.responsable||'',pages_max:d.pages_max||'',...champs}))}
function pfMemInserer(lot,sid,texte){
 const d=pfMem.donnees[pfMemCle(sieCurrentId(),lot)],s=d.sections.find(x=>x.id===sid);if(!s||!texte)return;
 const contenu=(s.contenu.trim()?s.contenu.trimEnd()+'\n\n':'')+texte.trim();pfMem.ouvertes[sid]=true;pfMemSection(lot,sid,{contenu});
}
function pfMemBloc(lot,sid,bid){const b=(pfMem.blocs.blocs||[]).find(x=>x.id===+bid);if(b)pfMemInserer(lot,sid,b.contenu)}
async function pfMemIA(lot,sid){
 const id=sieCurrentId(),d=pfMem.donnees[pfMemCle(id,lot)],s=d.sections.find(x=>x.id===sid);
 pfMem.ia[sid]={encours:true};render();
 try{const r=await sieJson('/api/ia/'+encodeURIComponent(id)+'/rediger',pfMemJson('POST',{critere:s.critere||('S'+s.id),libelle:s.titre,consignes:s.aide||'',lot:lot||null,longueur:500}));
  pfMem.ia[sid]={texte:r.texte,sources:r.sources||[],controle:r.controle||{},archives:r.archives_disponibles}}
 catch(e){pfMem.ia[sid]={erreur:e.message}}render();
}
function pfMemIABloc(lot,s){
 const r=pfMem.ia[s.id];if(!r)return '';
 if(r.encours)return '<p class="muted"><span class="pf-spin"></span> Rédaction en cours (extraits du DCE et des anciens mémoires SIE)…</p>';
 if(r.erreur)return `<p class="pf-warn">${esc(r.erreur)}</p>`;
 const ns=(r.controle.chiffres_non_sources||[]).length;
 return `<div class="pf-mem-ia"><div class="pf-mem-ia-t"><b>Proposition de l’IA</b> — à relire et adapter${ns?` · <span class="badge amber">${ns} chiffre(s) sans source</span>`:''}${r.archives?'':' · <span class="small muted">aucun ancien mémoire SIE dans la bibliothèque</span>'}</div>
  <div class="pf-mem-ia-x">${esc(r.texte).replace(/\n/g,'<br>')}</div>
  <details class="small"><summary>${r.sources.length} source(s)</summary>${r.sources.map(x=>`<div>[${x.id}] ${x.origine==='dce'?'DCE':'Mémoire SIE'} — ${esc(x.fichier)}${x.page?' p. '+x.page:''}</div>`).join('')}</details>
  <div class="pf-edit-actions"><button class="btn sm primary" onclick="pfMemInserer(${pfJs(lot)},${s.id},pfMem.ia[${s.id}].texte.replace(/\\s*\\[S\\d+(?:,\\s*S\\d+)*\\]/g,''));delete pfMem.ia[${s.id}]">Insérer dans la section</button><button class="btn sm ghost" onclick="delete pfMem.ia[${s.id}];render()">Écarter</button></div></div>`;
}
function pfMemSectionCarte(lot,s,i,n,blocs){
 const st=PF_STATUT_SEC[s.statut]||PF_STATUT_SEC.a_rediger,ouv=pfMem.ouvertes[s.id]??(!s.contenu.trim()&&i<3);
 const blocsSec=blocs.filter(b=>!b.cle||b.cle===s.cle).concat(blocs.filter(b=>b.cle&&b.cle!==s.cle));
 return `<details class="pf-section pf-mem-sec" ${ouv?'open':''} ontoggle="pfMem.ouvertes[${s.id}]=this.open"><summary><span class="pf-mem-num">${i+1}</span> <span class="pf-mem-titre">${esc(s.titre)}</span>
  ${s.critere?`<span class="badge blue" title="Critère de jugement">${esc(s.critere)}${s.poids!=null?' · '+pfNb(s.poids)+' pts':''}</span>`:''}<span class="badge ${st[1]}">${st[0]}</span><span class="small muted" id="pf-mem-mots-${s.id}">${s.mots} mots</span></summary>
  <div class="pf-mem-corps">${s.aide?`<p class="small muted">À traiter : ${esc(s.aide)}</p>`:''}
  <div class="pf-inline pf-mem-outils"><input class="field" value="${pfAttr(s.titre)}" onchange="pfMemSection(${pfJs(lot)},${s.id},{titre:this.value})" title="Titre de la section">
   <select class="field" onchange="pfMemSection(${pfJs(lot)},${s.id},{statut:this.value})">${Object.entries(PF_STATUT_SEC).map(([k,[l]])=>`<option value="${k}" ${s.statut===k?'selected':''}>${l}</option>`).join('')}</select>
   <button class="pf-lienbtn" title="Monter" onclick="pfMemSection(${pfJs(lot)},${s.id},{sens:-1})" ${i?'':'disabled'}>↑</button><button class="pf-lienbtn" title="Descendre" onclick="pfMemSection(${pfJs(lot)},${s.id},{sens:1})" ${i<n-1?'':'disabled'}>↓</button>
   <button class="pf-lienbtn" title="Supprimer la section" onclick="if(confirm('Supprimer cette section et son texte ?'))pfMemAppel(${pfJs(lot)},'/sections/${s.id}',{method:'DELETE'})">✕</button></div>
  <textarea class="field pf-mem-txt" data-k="mem${s.id}" rows="${Math.min(28,Math.max(6,(s.contenu.match(/\n/g)||[]).length+3))}" placeholder="Rédigez ici, insérez un contenu SIE ou demandez une proposition à l’IA. « - » en début de ligne = puce ; « ## » = sous-titre." oninput="pfMemSection(${pfJs(lot)},${s.id},{contenu:this.value},true)">${esc(s.contenu)}</textarea>
  ${s.cle==='planning'?'<p class="small muted">Le planning validé à l’étape Planning est ajouté automatiquement à cette section dans l’export Word.</p>':''}
  <div class="pf-inline"><button class="btn sm" ${pfMem.ia[s.id]&&pfMem.ia[s.id].encours?'disabled':''} onclick="pfMemIA(${pfJs(lot)},${s.id})">✦ Proposer un texte (IA)</button>
   ${blocs.length?`<select class="field" onchange="pfMemBloc(${pfJs(lot)},${s.id},this.value);this.value=''"><option value="">＋ Insérer un contenu SIE…</option>${blocsSec.map(b=>`<option value="${b.id}">${b.cle===s.cle?'★ ':''}${esc(b.titre)}</option>`).join('')}</select>`:`<button class="pf-lienbtn" onclick="pfMem.onglet='blocs';render()">＋ Créer des contenus SIE réutilisables</button>`}</div>
  ${pfMemIABloc(lot,s)}</div></details>`;
}
function pfMemBlocsVue(){
 pfMemBlocs();const B=pfMem.blocs||{blocs:[],trame:[]};
 const ligne=b=>`<details class="pf-section"><summary>${esc(b.titre)} <span class="badge gray">${esc((B.trame.find(t=>t.cle===b.cle)||{}).titre||'Toutes sections')}</span></summary><div class="pf-mem-corps">
  ${pfMemBlocForm(b,B)}</div></details>`;
 return pfCarte('Contenus SIE réutilisables','Rédigés une fois, insérés dans chaque mémoire : présentation de l’entreprise, bureau d’études, moyens humains et matériels, démarche qualité, sécurité, déchets, RSE… Une étoile ★ signale ceux qui correspondent à la section.','',
  `<div class="card-body">${(B.blocs||[]).map(ligne).join('')||'<p class="muted">Aucun contenu pour l’instant.</p>'}
   <details class="pf-section" ${(B.blocs||[]).length?'':'open'}><summary>＋ Nouveau contenu</summary><div class="pf-mem-corps">${pfMemBlocForm({},B)}</div></details>
   <h4 style="margin:18px 0 6px">Identité de SIE (reportée dans les cadres de réponse)</h4>${pfMemIdentite()}
   <label class="pf-f" style="margin-top:14px"><span>Pied de page des mémoires (raison sociale, adresse, SIRET…)</span><input class="field" data-k="mem-pied" value="${pfAttr(B.pied||'')}" onchange="sieJson('/api/memoire-blocs',pfMemJson('POST',{pied:this.value})).then(r=>{pfMem.blocs=r;toast('Pied de page enregistré.')})"></label></div>`);
}
function pfMemIdentite(){
 if(!pfMem.identite){pfMem.identite={};sieJson('/api/parametres/identite').then(r=>{pfMem.identite=r;render()}).catch(()=>{})}
 const I=pfMem.identite;
 return `<div class="pf-grid3">${PF_IDENTITE.map(([k,l])=>`<label class="pf-f"><span>${l}</span><input class="field" data-k="id-${k}" value="${pfAttr(I[k]||'')}" onchange="sieJson('/api/parametres/identite',pfMemJson('PUT',{${k}:this.value})).then(r=>{pfMem.identite=r;pfMem.cadre={};toast('Enregistré.')})"></label>`).join('')}</div>`;
}
function pfMemBlocForm(b,B){
 const f='pf-bloc-'+(b.id||'n');
 return `<div class="pf-grid1"><div class="pf-grid3"><label class="pf-f"><span>Titre</span><input class="field" id="${f}-t" value="${pfAttr(b.titre||'')}"></label>
  <label class="pf-f"><span>Section concernée</span><select class="field" id="${f}-c"><option value="">Toutes</option>${(B.trame||[]).map(t=>`<option value="${t.cle}" ${b.cle===t.cle?'selected':''}>${esc(t.titre)}</option>`).join('')}</select></label></div>
  <textarea class="field pf-mem-txt" id="${f}-x" rows="8">${esc(b.contenu||'')}</textarea>
  <div class="pf-edit-actions"><button class="btn sm primary" onclick="pfMemBlocEnr(${b.id||0},'${f}')">Enregistrer</button>${b.id?`<button class="btn sm ghost" onclick="if(confirm('Supprimer ce contenu ?'))sieJson('/api/memoire-blocs/${b.id}',{method:'DELETE'}).then(r=>{pfMem.blocs=r;render()})">Supprimer</button>`:''}</div></div>`;
}
async function pfMemBlocEnr(bid,f){
 const v=k=>document.getElementById(f+'-'+k).value;
 try{pfMem.blocs=await sieJson('/api/memoire-blocs',pfMemJson('POST',{id:bid||null,titre:v('t'),cle:v('c'),contenu:v('x')}));toast('Contenu enregistré.');render()}catch(e){alert(e.message)}
}
function pfMemoireV2(){
 const id=sieCurrentId();if(!id)return pfVide('Choisissez une consultation.');
 pfChifCharger(id);pfMemBlocs();
 const tete=pfTete('Mémoire technique','Plan construit à partir du DCE (une section par critère noté), contenus SIE réutilisables, propositions de l’IA à relire, export Word.','');
 const onglets=pfTabsMem();
 if(pfMem.onglet==='blocs')return tete+onglets+pfMemBlocsVue();
 if(pfMem.onglet==='archives'){pfOnglets.memoire='archives';const h=pfMemoire(),i=h.indexOf('<section class="card"><div class="card-head"><div><h3>Bibliothèque');return tete+onglets+(i>=0?h.slice(i):'')}
 const lots=pfChifLots(id);
 if(pfChif.lot[id]===undefined||!lots.some(l=>l.code===pfChif.lot[id]))pfChif.lot[id]=lots[0].code;
 const lot=pfChif.lot[id];pfMemCharger(id,lot);
 const d=pfMem.donnees[pfMemCle(id,lot)];
 const ongLots=lots.length>1?`<div class="pf-tabs">${lots.map(l=>`<button class="${l.code===lot?'on':''}" onclick="pfChif.lot['${id}']=${pfJs(l.code)};render()">${esc(l.libelle.length>60?l.libelle.slice(0,58)+'…':l.libelle)}</button>`).join('')}</div>`:'';
 if(!d)return tete+onglets+ongLots+pfCarte('Chargement…','','','<div class="card-body"><p class="muted">Lecture…</p></div>');
 if(d.erreur)return tete+onglets+ongLots+pfCarte('Indisponible','','',`<div class="card-body"><p class="pf-warn">${esc(d.erreur)}</p></div>`);
 const P=d.plans,secs=d.sections,m=d.memoire||{},blocs=(pfMem.blocs||{}).blocs||[];
 const choixPlan=[['impose','Plan imposé par le cadre de réponse',P.impose],['criteres','Une section par critère noté',P.criteres],['trame','Trame habituelle des mémoires SIE',P.trame]];
 const plans=pfCarte(secs.length?'Changer de plan':'Construire le plan','Le plan imposé est lu par l’IA dans le RC et le cadre de réponse (lecture ci-dessous). À défaut, une section par critère noté garantit que chaque point est traité.','',
  `<div class="card-body pf-mem-plans">${choixPlan.map(([k,l,p])=>`<div class="pf-mem-plan ${m.source_plan===k?'on':''}"><b>${l}</b><span class="small muted">${p.length?p.length+' section(s) : '+esc(p.slice(0,4).map(x=>x.titre).join(' · '))+(p.length>4?'…':''):k==='impose'?'aucun plan imposé relevé — lancez la lecture des consignes ci-dessous':'aucun critère dans l’analyse'}</span>
   <button class="btn sm ${!secs.length&&k==='criteres'&&p.length?'primary':''}" ${p.length?'':'disabled'} onclick="pfMemPlan(${pfJs(lot)},'${k}')">${m.source_plan===k?'Reconstruire':'Utiliser'}</button></div>`).join('')}</div>`);
 const consignes=pfCarte('Consignes du RC pour le mémoire','Forme (pages, police, annexes), plan imposé et contenu attendu, chacun avec sa page.','',`<div class="card-body">${pfIABloc('regles_memoire',null,'Lire les consignes du RC')}</div>`);
 if(!secs.length)return tete+onglets+ongLots+pfMemCadreCarte(id,lot)+plans+consignes;
 const faites=secs.filter(s=>s.statut!=='a_rediger').length,val=secs.filter(s=>s.statut==='valide').length;
 const entete=`<div class="pf-dem-kpis"><div class="pf-chif-kpi"><span>Sections rédigées</span><b>${faites} / ${secs.length}</b></div><div class="pf-chif-kpi"><span>Sections validées</span><b>${val}</b></div><div class="pf-chif-kpi"><span>Volume estimé</span><span id="pf-mem-pages">${pfMemPages(d)}</span></div>
  <div class="pf-chif-kpi"><span>Statut du mémoire</span><select class="field" onchange="pfMemEntete(${pfJs(lot)},{statut:this.value})">${['Brouillon','En relecture','Validé par SIE'].map(x=>`<option ${m.statut===x?'selected':''}>${x}</option>`).join('')}</select></div></div>`;
 const corps=pfCarte(`Mémoire — ${secs.length} section(s)`,'Le texte est enregistré au fil de la frappe.',
  `<a class="btn sm primary" href="/api/memoire/${encodeURIComponent(id)}/export.docx?lot=${encodeURIComponent(lot)}">↓ Exporter en Word</a>`,
  `<div class="card-body">${secs.map((s,i)=>pfMemSectionCarte(lot,s,i,secs.length,blocs)).join('')}
   <div class="pf-edit-actions"><button class="btn sm" onclick="pfMemAppel(${pfJs(lot)},'/sections',pfMemJson('POST',{lot:${pfJs(lot)},titre:'Nouvelle section'}))">＋ Ajouter une section</button>
   <label class="pf-inline small">Pages maximum (RC) <input class="field pf-pl-n" type="number" min="1" value="${d.pages_max||''}" onchange="pfMemEntete(${pfJs(lot)},{pages_max:this.value})"></label></div></div>`);
 return tete+onglets+ongLots+entete+pfMemCadreCarte(id,lot)+corps+consignes+plans;
}
function pfTabsMem(){return `<div class="pf-tabs pf-tabs-main">${[['redaction','Rédaction'],['blocs','Contenus SIE réutilisables']].map(([k,l])=>`<button class="${pfMem.onglet===k?'on':''}" onclick="pfMem.onglet='${k}';render()">${l}</button>`).join('')}<button class="${pfMem.onglet==='archives'?'on':''}" onclick="pfMem.onglet='archives';render()">Bibliothèque des anciens mémoires</button></div>`}
PF_VUES.memoire=pfMemoireV2;
