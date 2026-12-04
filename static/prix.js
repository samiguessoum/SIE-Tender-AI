/* Prix fournisseurs : import des devis reçus (Excel, Word, PDF lus par algorithme, sans IA), vérification des
   rattachements, comparatif par article et prix retenu (reporté dans le chiffrage). Chargé après demandes.js. */

const pfPrix={donnees:{},charge:{},ouvert:null,tri:'section',filtre:'',q:'',imp:{demande:'',fournisseur:''},occupe:''};
function pfPrixCharger(id,force){
 if(pfPrix.charge[id]&&!force)return;pfPrix.charge[id]=true;
 return sieJson('/api/devis/'+encodeURIComponent(id)).then(r=>{pfPrix.donnees[id]=r;if(state.view==='fournisseurs')render()}).catch(e=>{pfPrix.donnees[id]={erreur:e.message};render()});
}
async function pfPrixImporter(input){
 const f=input.files[0];if(!f)return;const id=sieCurrentId(),lot=pfChif.lot[id]??'',I=pfPrix.imp;
 if(!I.demande&&!I.fournisseur.trim()){alert('Choisissez la demande de prix concernée, ou saisissez le nom du fournisseur.');input.value='';return}
 const fd=new FormData();fd.append('file',f);fd.append('demande_id',I.demande||'');fd.append('fournisseur',I.fournisseur||'');fd.append('lot',lot);
 pfPrix.occupe='import';render();
 try{const r=await fetch('/api/devis/'+encodeURIComponent(id),{method:'POST',body:fd});const j=await r.json().catch(()=>({}));
  if(!r.ok)throw new Error(j.detail||('Erreur '+r.status));
  pfPrix.donnees[id]=j;pfPrix.ouvert=j.importe;pfDem.charge={};
  const d=j.devis.find(x=>x.id===j.importe);toast(`${d.lignes.length} ligne(s) lue(s), ${d.rattachees} rattachée(s) à un article. Vérifiez les rattachements.`);
  pfPrix.imp={demande:'',fournisseur:''};
  setTimeout(()=>document.getElementById('pf-prix-verif')?.scrollIntoView({behavior:'smooth',block:'start'}),80)}
 catch(e){alert(e.message)}finally{pfPrix.occupe='';render()}
}
async function pfPrixLigne(lid,champs){
 const id=sieCurrentId();
 try{pfPrix.donnees[id]=await sieJson('/api/devis/'+encodeURIComponent(id)+'/lignes/'+lid,{method:'PATCH',headers:{'Content-Type':'application/json'},body:JSON.stringify(champs)});
  pfChifCharger(id,true);render()}catch(e){alert(e.message);render()}
}
async function pfPrixSupprimer(did){
 if(!confirm('Supprimer ce devis ? Les prix retenus qui en viennent seront retirés du chiffrage.'))return;const id=sieCurrentId();
 try{pfPrix.donnees[id]=await sieJson('/api/devis/'+encodeURIComponent(id)+'/'+did,{method:'DELETE'});if(pfPrix.ouvert===did)pfPrix.ouvert=null;pfChifCharger(id,true);render()}catch(e){alert(e.message)}
}
async function pfPrixRetenir(corps){
 const id=sieCurrentId();
 try{const r=await sieJson('/api/devis/'+encodeURIComponent(id)+'/retenir',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(corps)});
  pfChif.donnees[id]=r;if(corps.moins_cher)toast(r.retenus+' prix retenu(s) : le moins cher par article. Les prix saisis à la main sont conservés.');render()}
 catch(e){alert(e.message)}
}
function pfPrixScore(l){
 if(!l.article_id)return '<span class="badge amber">à rattacher</span>';
 if(l.rattachement==='manuel')return '<span class="badge green">vérifié</span>';
 return l.score>=0.8?`<span class="badge green" title="Rattachement automatique (${Math.round(l.score*100)} %)">auto</span>`:`<span class="badge amber" title="Proximité ${Math.round(l.score*100)} %">à vérifier</span>`;
}
function pfPrixVerif(id,dv,arts){
 const opts=arts.map(a=>`<option value="${a.id}">${esc((a.numero?a.numero+' ':'')+a.designation.slice(0,70))}</option>`).join('');
 const lignes=dv.lignes.map(l=>`<tr class="${l.article_id?'':'pf-ko'}"><td class="pf-des"><div>${esc(l.designation)}</div>${l.marque||l.remarque||l.delai?`<span class="pf-fam">${esc([l.marque,l.delai,l.remarque].filter(Boolean).join(' · '))}</span>`:''}</td>
  <td class="right nowrap">${l.quantite==null?'—':pfNb(l.quantite)} ${esc(l.unite||'')}</td>
  <td><input class="field pf-cell" inputmode="decimal" value="${l.pu==null?'':pfNb(l.pu,4)}" placeholder="—" onchange="pfPrixLigne(${l.id},{pu:this.value})"></td>
  <td><select class="field pf-prix-art" onchange="pfPrixLigne(${l.id},{article_id:this.value||null})"><option value="">— non rattachée —</option>${opts.replace(`value="${l.article_id}"`,`value="${l.article_id}" selected`)}</select></td>
  <td class="nowrap">${pfPrixScore(l)}${l.article_id&&l.rattachement!=='manuel'&&l.score<0.8?` <button class="btn sm" title="Le rattachement est juste" onclick="pfPrixLigne(${l.id},{article_id:${l.article_id}})">✓</button>`:''}</td></tr>`).join('');
 const nv=dv.lignes.filter(l=>!l.article_id||(l.rattachement!=='manuel'&&l.score<0.8)).length;
 return pfCarte(`Vérifier le devis — ${esc(dv.fournisseur)}`,`${esc(dv.fichier)} · ${dv.lignes.length} ligne(s) lue(s) · ${dv.rattachees} rattachée(s)${nv?` · <b>${nv} à vérifier</b>`:''}. Corrigez l’article ou le prix si besoin : la correction est enregistrée aussitôt.`,
  `<a class="btn sm" href="/api/files/${encodeURIComponent(id)}/${dv.doc_id}/download?inline=1" target="_blank">Ouvrir le devis</a><button class="btn sm ghost" onclick="pfPrix.ouvert=null;render()">Fermer</button>`,
  `<div class="table-wrap pf-chif" id="pf-prix-verif"><table class="pf-table"><thead><tr><th>Ligne du devis</th><th class="right">Qté</th><th>PU HT</th><th>Article du chiffrage</th><th></th></tr></thead><tbody>${lignes}</tbody></table></div>`,'pf-dem-ouverte');
}
function pfPrixV2(){
 const id=sieCurrentId();if(!id)return pfVide('Choisissez une consultation.');
 pfChifCharger(id);pfDemCharger(id);pfPrixCharger(id);
 const tete=pfTete('Prix fournisseurs','Importez les devis reçus : l’application lit les prix (Excel, Word ou PDF) et les rattache aux articles. Comparez, retenez un prix par article : il part dans le chiffrage.',`<button class="btn" onclick="go('metres')">Chiffrage & métrés →</button>`);
 const c=pfChif.donnees[id],dd=pfDem.donnees[id],pd=pfPrix.donnees[id];
 if(!c||!dd||!pd)return tete+pfCarte('Chargement…','','','<div class="card-body"><p class="muted">Lecture des devis…</p></div>');
 const err=c.erreur||dd.erreur||pd.erreur;if(err)return tete+pfCarte('Indisponible','','',`<div class="card-body"><p class="pf-warn">${esc(err)}</p></div>`);
 const lots=pfChifLots(id);
 if(pfChif.lot[id]===undefined||!lots.some(l=>l.code===pfChif.lot[id]))pfChif.lot[id]=lots[0].code;
 const lot=pfChif.lot[id];
 const devis=pd.devis.filter(d=>(d.lot||'')===lot),arts=c.articles.filter(a=>(a.lot||'')===lot);
 const onglets=lots.length>1?`<div class="pf-tabs">${lots.map(l=>`<button class="${l.code===lot?'on':''}" onclick="pfChif.lot['${id}']=${pfJs(l.code)};render()">${esc(l.libelle.length>60?l.libelle.slice(0,58)+'…':l.libelle)} <b class="pf-count-b">${pd.devis.filter(d=>(d.lot||'')===l.code).length}</b></button>`).join('')}</div>`:'';
 if(!arts.length)return tete+onglets+pfCarte('Aucun article dans ce lot','','',pfVide('Reprenez d’abord les articles de la DPGF à l’étape Chiffrage & métrés.',`<button class="btn primary" onclick="go('metres')">Chiffrage & métrés →</button>`));
 // offres par article
 const offres={};devis.forEach(d=>d.lignes.forEach(l=>{if(l.article_id&&l.pu!=null)(offres[l.article_id]=offres[l.article_id]||[]).push({l,d})}));
 const qte=a=>(a.calcul||{}).quantite;
 const retenus=arts.filter(a=>a.prix_fournisseur!=null).length;
 const achat=arts.reduce((s,a)=>s+(a.prix_fournisseur!=null&&qte(a)!=null?a.prix_fournisseur*qte(a):0),0);
 const kpis=`<div class="pf-dem-kpis"><div class="pf-chif-kpi"><span>Articles avec prix retenu</span><b>${retenus} / ${arts.length}</b></div><div class="pf-chif-kpi"><span>Articles avec au moins une offre</span><b>${arts.filter(a=>offres[a.id]).length}</b></div><div class="pf-chif-kpi"><span>Devis reçus</span><b>${devis.length}</b></div><div class="pf-chif-kpi"><span>Total achat retenu HT</span><b>${pfEur(achat)}</b></div></div>`;
 // import
 const demLot=(dd.demandes||[]).filter(d=>(d.lot||'')===lot&&d.statut!=='brouillon');
 const dejaLu=new Set(pd.devis.map(d=>d.demande_id));
 const I=pfPrix.imp;
 const imp=pfCarte('Importer un devis reçu','Excel (le tableau envoyé avec la demande se rattache tout seul), Word ou PDF avec un tableau de prix. Les prix restent sur le serveur SIE : aucune IA.','',`<div class="card-body"><div class="pf-grid3">
  <label class="pf-f"><span>Réponse à la demande</span><select class="field" onchange="pfPrix.imp.demande=this.value;render()"><option value="">— Autre fournisseur —</option>${demLot.map(d=>`<option value="${d.id}" ${String(I.demande)===String(d.id)?'selected':''}>${esc(d.fournisseur)} — ${d.articles.length} art.${dejaLu.has(d.id)?' (devis déjà importé)':''}</option>`).join('')}</select></label>
  ${I.demande?'':`<label class="pf-f"><span>Fournisseur</span><input class="field" data-k="prix-four" list="pf-prix-fours" value="${pfAttr(I.fournisseur)}" placeholder="Nom du fournisseur" oninput="pfPrix.imp.fournisseur=this.value"><datalist id="pf-prix-fours">${(sieSettings.suppliers||[]).map(s=>`<option value="${pfAttr(s.name)}">`).join('')}</datalist></label>`}
  <label class="pf-drop pf-prix-drop"><input type="file" accept=".xlsx,.xlsm,.docx,.pdf" ${pfPrix.occupe?'disabled':''} onchange="pfPrixImporter(this)"><b>${pfPrix.occupe==='import'?'<span class="pf-spin"></span> Lecture…':'⇧ Choisir le devis'}</b><span>.xlsx · .docx · .pdf</span></label></div></div>`);
 // liste des devis
 const liste=devis.length?`<div class="table-wrap"><table class="pf-table"><thead><tr><th>Fournisseur</th><th>Fichier</th><th class="right">Lignes</th><th class="right">Rattachées</th><th class="right">Total offre HT</th><th></th></tr></thead><tbody>${devis.map(d=>{
   const tot=d.lignes.reduce((s,l)=>{const a=arts.find(x=>x.id===l.article_id);return s+(l.pu!=null&&a&&qte(a)!=null?l.pu*qte(a):0)},0);const av=d.lignes.filter(l=>!l.article_id||(l.rattachement!=='manuel'&&l.score<0.8)).length;
   return `<tr class="${pfPrix.ouvert===d.id?'pf-sel':''}"><td><b>${esc(d.fournisseur)}</b><div class="small">${new Date(d.created).toLocaleDateString('fr-FR')}</div></td><td class="small">${esc(d.fichier)}</td><td class="right">${d.lignes.length}</td>
   <td class="right">${d.rattachees}${av?` <span class="badge amber">${av} à vérifier</span>`:''}</td><td class="right nowrap">${pfEur(tot)}</td>
   <td class="right nowrap"><button class="btn sm" onclick="pfPrix.ouvert=${d.id};render();setTimeout(()=>document.getElementById('pf-prix-verif')?.scrollIntoView({behavior:'smooth'}),60)">Vérifier</button> <button class="btn sm ghost pf-ico" title="Supprimer" onclick="pfPrixSupprimer(${d.id})">✕</button></td></tr>`}).join('')}</tbody></table></div>`:pfVide('Aucun devis importé pour ce lot.');
 const ouvert=devis.find(d=>d.id===pfPrix.ouvert);
 // comparatif
 const n=x=>String(x||'').normalize('NFD').replace(/[̀-ͯ]/g,'').toLowerCase(),mots=n(pfPrix.q).split(/\s+/).filter(Boolean);
 let vis=arts.filter(a=>(!mots.length||mots.every(m=>n(a.designation+' '+a.section).includes(m)))&&(pfPrix.filtre===''||(pfPrix.filtre==='sans'?a.prix_fournisseur==null:pfPrix.filtre==='offres'?offres[a.id]:(offres[a.id]||[]).length>1)));
 const T=pfPrix.tri,cmp=(a,b)=>a.localeCompare(b,'fr');
 if(T==='alpha')vis=[...vis].sort((a,b)=>cmp(a.designation,b.designation));
 else if(T==='fournisseur')vis=[...vis].sort((a,b)=>(a.prix_fournisseur==null)-(b.prix_fournisseur==null)||cmp(a.fournisseur||'',b.fournisseur||'')||a.ordre-b.ordre);
 else if(T==='famille')vis=[...vis].sort((a,b)=>cmp(a.famille,b.famille)||a.ordre-b.ordre);
 const groupe=a=>T==='section'?(a.section||'Sans section'):T==='fournisseur'?(a.fournisseur?'Retenu chez '+a.fournisseur:'Sans prix retenu'):T==='famille'?a.famille:null;
 let g0=null;
 const cols=devis;
 const lignes=vis.map(a=>{const of=offres[a.id]||[],min=of.length?Math.min(...of.map(o=>o.l.pu)):null;let h='';
  const g=groupe(a);if(g!==null&&g!==g0){g0=g;h=`<tr class="pf-sec"><td colspan="${cols.length+3}">${esc(g)}</td></tr>`}
  return h+`<tr><td class="pf-des"><div>${esc(a.designation)}</div><span class="pf-fam">${esc(T==='section'?a.famille:a.section)}</span></td><td class="right nowrap">${qte(a)==null?'—':pfNb(qte(a))} ${esc(a.unite||'')}</td>
   ${cols.map(d=>{const o=of.find(x=>x.d.id===d.id);if(!o)return '<td class="center muted">—</td>';const choisi=a.prix_ligne===o.l.id;
    return `<td class="center"><button class="pf-offre ${o.l.pu===min&&of.length>1?'min':''} ${choisi?'on':''}" title="${choisi?'Prix retenu':'Retenir ce prix'}${o.l.remarque?' — '+pfAttr(o.l.remarque):''}" onclick="pfPrixRetenir({choix:[{article_id:${a.id},ligne_id:${choisi?'null':o.l.id}}]})">${pfEur(o.l.pu)}${o.l.remarque?' <sup>ⓘ</sup>':''}</button></td>`}).join('')}
   <td class="nowrap">${a.prix_fournisseur!=null?`<b>${pfEur(a.prix_fournisseur)}</b><div class="small">${esc(a.fournisseur||(a.prix_ligne?'':'saisi au chiffrage'))}</div>`:'<span class="muted">—</span>'}</td></tr>`}).join('');
 const comp=pfCarte('Comparatif et prix retenu','Cliquez sur un prix pour le retenir (cliquez à nouveau pour l’enlever). En vert : le moins cher quand plusieurs offres existent. Le prix retenu devient le prix fournisseur du chiffrage.',
  `<button class="btn sm primary" ${devis.length?'':'disabled'} onclick="pfPrixRetenir({moins_cher:true,lot:${pfJs(lot)}})" title="Ne remplace pas les prix saisis à la main au chiffrage">Retenir le moins cher</button>`,
  `<div class="pf-filtres"><input class="field" data-k="prix-q" placeholder="Rechercher un article…" value="${pfAttr(pfPrix.q)}" oninput="pfPrix.q=this.value;render()">
   <select class="field" onchange="pfPrix.tri=this.value;render()">${[['section','Ordre du DCE (sections)'],['alpha','Alphabétique'],['fournisseur','Par fournisseur retenu'],['famille','Par famille']].map(([k,l])=>`<option value="${k}" ${T===k?'selected':''}>${l}</option>`).join('')}</select>
   <select class="field" onchange="pfPrix.filtre=this.value;render()">${[['','Tous les articles'],['offres','Avec au moins une offre'],['plusieurs','Plusieurs offres'],['sans','Sans prix retenu']].map(([k,l])=>`<option value="${k}" ${pfPrix.filtre===k?'selected':''}>${l}</option>`).join('')}</select>
   <span class="muted">${vis.length} / ${arts.length}</span></div>
   <div class="table-wrap pf-chif pf-prix-comp"><table class="pf-table"><thead><tr><th>Article</th><th class="right">Qté</th>${cols.map(d=>`<th class="center">${esc(d.fournisseur)}</th>`).join('')}<th>Retenu</th></tr></thead><tbody>${lignes||`<tr><td colspan="${cols.length+3}" class="muted">Aucun article ne correspond.</td></tr>`}</tbody></table></div>`);
 return tete+onglets+kpis+imp+(ouvert?pfPrixVerif(id,ouvert,arts):'')+pfCarte(`Devis reçus (${devis.length})`,'','',liste)+comp;
}
PF_VUES.fournisseurs=pfPrixV2;
