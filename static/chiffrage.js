/* Chiffrage & métrés : liste des articles par lot (base de données du serveur), métrés SIE et prix de vente.
   PU de vente = prix fournisseur × (1 + coefficient) + heures × taux horaire. Chargé après pages.js. */

const pfChif={donnees:{},charge:{},lot:{},filtre:{q:'',famille:'',etat:''},occupe:'',ouvert:{}};
const pfNb=(v,d=2)=>v==null||v===''?'':Number(v).toLocaleString('fr-FR',{maximumFractionDigits:d});
const pfEur=v=>v==null?'—':Number(v).toLocaleString('fr-FR',{style:'currency',currency:'EUR',maximumFractionDigits:2});
function pfChifCharger(id,force){
 if(pfChif.charge[id]&&!force)return;pfChif.charge[id]=true;
 return sieJson('/api/chiffrage/'+encodeURIComponent(id)).then(r=>{pfChif.donnees[id]=r;if(state.view==='metres')render()}).catch(e=>{pfChif.donnees[id]={erreur:e.message};render()});
}
function pfChifLots(id){
 const f=state.fiches[id]||{},lots=(f.lots||[]);
 const code=l=>String(l.code||String(l.numero||'').replace(/^\D+/,'')).replace(/^0+(?=\d)/,'');
 const ret=lots.filter(l=>l.retenu),sie=lots.filter(l=>typeof pfEstLotSIE==='function'&&pfEstLotSIE(l.intitule));
 const choix=(ret.length?ret:sie).map(l=>({code:code(l),libelle:l.numero+(l.intitule?' — '+l.intitule:'')}));
 const d=pfChif.donnees[id];
 for(const a of (d&&d.articles)||[])if(!choix.some(x=>x.code===a.lot))choix.push({code:a.lot,libelle:a.lot?'Lot '+a.lot:'Sans lot'});
 if(!choix.length)choix.push({code:'',libelle:lots.length?'Aucun lot coché':'Marché non alloti'});
 return choix;
}
async function pfChifDepuisDpgf(lot){
 const id=sieCurrentId();pfChif.occupe='dpgf';render();
 try{const r=await sieJson('/api/chiffrage/'+encodeURIComponent(id)+'/depuis-dpgf',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({lot})});
  pfChif.donnees[id]=r;const i=r.import||{};toast(`${i.articles} article(s) repris de ${i.fichiers} DPGF${i.erreurs&&i.erreurs.length?' — '+i.erreurs.length+' fichier(s) illisible(s)':''}.`)}
 catch(e){alert(e.message)}finally{pfChif.occupe='';render()}
}
let pfChifMinuteur={};
function pfChifSaisir(aid,champ,brut){
 const id=sieCurrentId(),d=pfChif.donnees[id];if(!d)return;
 const a=d.articles.find(x=>x.id===aid);if(!a)return;
 let v=String(brut).trim();if(champ==='coef')v=v===''?null:Number(v.replace(',','.'))/100;else if(champ!=='designation'&&champ!=='commentaire'&&champ!=='famille'&&champ!=='unite')v=v===''?null:v.replace(',','.');
 a[champ]=v;
 clearTimeout(pfChifMinuteur[aid+champ]);
 pfChifMinuteur[aid+champ]=setTimeout(async()=>{
  try{const r=await sieJson('/api/chiffrage/'+encodeURIComponent(id)+'/articles/'+aid,{method:'PATCH',headers:{'Content-Type':'application/json'},body:JSON.stringify({[champ]:v})});
   Object.assign(a,r.article);pfChifMajLigne(a);pfChifMajTotaux(id)}
  catch(e){toast('Valeur refusée : '+e.message);pfChifCharger(id,true)}
 },350);
}
function pfChifMajLigne(a){
 const tr=document.querySelector(`tr[data-art="${a.id}"]`);if(!tr)return;
 const c=a.calcul||{};
 const set=(k,h)=>{const el=tr.querySelector(`[data-c="${k}"]`);if(el)el.innerHTML=h};
 set('pu',c.pu_vente==null?`<span class="muted" title="Manque : ${pfAttr((c.manque||[]).join(', '))}">—</span>`:pfEur(c.pu_vente));
 set('total',c.total==null?'—':pfEur(c.total));
 set('ecart',pfChifEcart(c));
 tr.classList.toggle('pf-incomplet',c.total==null);
}
function pfChifEcart(c){const e=c.ecart_qte_pct;if(e==null||Math.abs(e)<0.05)return '';return `<span class="badge ${Math.abs(e)>=10?'red':'amber'}" title="Écart entre le métré SIE et la quantité du DCE">${e>0?'+':''}${pfNb(e,1)} %</span>`}
function pfChifMajTotaux(id){
 const d=pfChif.donnees[id];if(!d)return;
 const lot=pfChif.lot[id]??'';const arts=d.articles.filter(a=>(a.lot||'')===lot);
 const tot=arts.reduce((s,a)=>s+((a.calcul||{}).total||0),0),ok=arts.filter(a=>(a.calcul||{}).total!=null).length;
 const el=document.getElementById('pf-chif-total');if(el)el.textContent=pfEur(tot);
 const el2=document.getElementById('pf-chif-ok');if(el2)el2.textContent=`${ok} / ${arts.length}`;
}
async function pfChifParamDossier(k,brut){
 const id=sieCurrentId(),d=pfChif.donnees[id]||{},cur={...(d.dossier||{})};
 let v=String(brut).trim();v=v===''?null:Number(v.replace(',','.'));if(k==='coef'&&v!=null)v=v/100;
 cur[k]=v;
 try{pfChif.donnees[id]=await sieJson('/api/chiffrage/'+encodeURIComponent(id)+'/parametres',{method:'PUT',headers:{'Content-Type':'application/json'},body:JSON.stringify({coef:cur.coef??null,taux_horaire:cur.taux_horaire??null})});render()}
 catch(e){alert(e.message)}
}
async function pfChifAjouter(lot){
 const id=sieCurrentId(),des=prompt('Désignation de l’article :');if(!des||!des.trim())return;
 try{pfChif.donnees[id]=await sieJson('/api/chiffrage/'+encodeURIComponent(id)+'/articles',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({lot,designation:des.trim(),unite:'U'})});render()}
 catch(e){alert(e.message)}
}
async function pfChifSupprimer(aid){
 const id=sieCurrentId();if(!confirm('Supprimer cet article du chiffrage ?'))return;
 try{await sieJson('/api/chiffrage/'+encodeURIComponent(id)+'/articles/'+aid,{method:'DELETE'});pfChifCharger(id,true)}catch(e){alert(e.message)}
}
function pfChiffrageV2(){
 const id=sieCurrentId();if(!id)return pfVide('Choisissez une consultation.');
 pfChifCharger(id);
 const d=pfChif.donnees[id];
 const tete=pfTete('Chiffrage & métrés','Une ligne par article du lot, reprise de la DPGF de l’acheteur. SIE saisit ses métrés, les heures et les prix ; le prix de vente se calcule : prix fournisseur × (1 + coefficient) + heures × taux horaire.',`<button class="btn" onclick="go('dpgf')">DPGF de l’acheteur →</button>`);
 if(!d)return tete+pfCarte('Chargement…','','','<div class="card-body"><p class="muted">Lecture du chiffrage…</p></div>');
 if(d.erreur)return tete+pfCarte('Chiffrage indisponible','','',`<div class="card-body"><p class="pf-warn">${esc(d.erreur)}</p></div>`);
 const lots=pfChifLots(id);
 if(pfChif.lot[id]===undefined||!lots.some(l=>l.code===pfChif.lot[id]))pfChif.lot[id]=lots[0].code;
 const lot=pfChif.lot[id],p=d.parametres||{},dos=d.dossier||{};
 const onglets=`<div class="pf-tabs">${lots.map(l=>{const n=d.articles.filter(a=>(a.lot||'')===l.code).length;return `<button class="${l.code===lot?'on':''}" onclick="pfChif.lot['${id}']=${pfJs(l.code)};render()">${esc(l.libelle.length>60?l.libelle.slice(0,58)+'…':l.libelle)} <b class="pf-count-b">${n}</b></button>`}).join('')}</div>`;
 const reglages=`<div class="pf-chif-params">
  <label class="pf-f"><span>Coefficient du dossier</span><div class="pf-unite"><input class="field" inputmode="decimal" data-k="chif-coef" value="${dos.coef!=null?pfNb(dos.coef*100):''}" placeholder="${pfNb(p.coef_global*100)} (Paramètres)" onchange="pfChifParamDossier('coef',this.value)"><span>%</span></div></label>
  <label class="pf-f"><span>Taux horaire du dossier</span><div class="pf-unite"><input class="field" inputmode="decimal" data-k="chif-taux" value="${dos.taux_horaire!=null?pfNb(dos.taux_horaire):''}" placeholder="${p.taux_horaire_global!=null?pfNb(p.taux_horaire_global)+' (Paramètres)':'à saisir'}" onchange="pfChifParamDossier('taux_horaire',this.value)"><span>€/h</span></div></label>
  <div class="pf-chif-kpi"><span>Articles chiffrés</span><b id="pf-chif-ok"></b></div><div class="pf-chif-kpi"><span>Total HT du lot</span><b id="pf-chif-total"></b></div>
  ${p.taux_horaire==null?`<div class="pf-warn" style="flex-basis:100%">Taux horaire non renseigné : les heures de main-d’œuvre ne peuvent pas être chiffrées. <button class="pf-lienbtn" onclick="pfParamOnglet='entreprise';go('parametres')">Le saisir dans Paramètres ＋</button></div>`:''}</div>`;
 const arts=d.articles.filter(a=>(a.lot||'')===lot);
 if(!arts.length)return tete+onglets+pfCarte('Paramètres de prix','','',`<div class="card-body">${reglages}</div>`)
  +pfCarte('Aucun article pour ce lot','','',pfVide('Reprenez la liste des articles de la DPGF de l’acheteur pour ce lot. Les quantités du DCE sont reprises ; SIE complète ses métrés, ses heures et ses prix.',
   `<button class="btn primary" ${pfChif.occupe?'disabled':''} onclick="pfChifDepuisDpgf(${pfJs(lot)})">${pfChif.occupe==='dpgf'?'<span class="pf-spin"></span> Lecture de la DPGF…':'⇩ Reprendre les articles de la DPGF'}</button> <button class="btn" onclick="pfChifAjouter(${pfJs(lot)})">＋ Ajouter un article</button>`));
 const F=pfChif.filtre,n=x=>String(x||'').normalize('NFD').replace(/[̀-ͯ]/g,'').toLowerCase(),mots=n(F.q).split(/\s+/).filter(Boolean);
 const vis=arts.filter(a=>(!mots.length||mots.every(m=>n(a.designation+' '+a.section+' '+a.numero).includes(m)))&&(!F.famille||a.famille===F.famille)
  &&(!F.etat||(F.etat==='incomplet'?(a.calcul||{}).total==null:F.etat==='ecart'?Math.abs((a.calcul||{}).ecart_qte_pct||0)>=10:F.etat==='sansqte'?(a.calcul||{}).quantite==null:true)));
 const familles=[...new Set(arts.map(a=>a.famille))].sort();
 const barre=`<div class="pf-filtres"><input class="field" data-k="chif-q" placeholder="Rechercher un article…" value="${pfAttr(F.q)}" oninput="pfChif.filtre.q=this.value;render()">
  <select class="field" onchange="pfChif.filtre.famille=this.value;render()"><option value="">Toutes les familles</option>${familles.map(x=>`<option ${F.famille===x?'selected':''}>${esc(x)}</option>`).join('')}</select>
  <select class="field" onchange="pfChif.filtre.etat=this.value;render()">${[['','Tous les articles'],['incomplet','Non chiffrés'],['sansqte','Sans quantité'],['ecart','Écart de métré ≥ 10 %']].map(([k,l])=>`<option value="${k}" ${F.etat===k?'selected':''}>${l}</option>`).join('')}</select>
  <span class="muted">${vis.length} / ${arts.length}</span>
  <button class="btn sm" onclick="pfChifAjouter(${pfJs(lot)})">＋ Article</button>
  <button class="btn sm ghost" ${pfChif.occupe?'disabled':''} title="Relire la DPGF : nouvelles lignes ajoutées, saisies SIE conservées" onclick="pfChifDepuisDpgf(${pfJs(lot)})">↻ Relire la DPGF</button></div>`;
 const champ=(a,k,ph='',w='')=>`<input class="field pf-cell ${w}" inputmode="decimal" data-k="a${a.id}${k}" value="${k==='coef'?(a.coef!=null?pfNb(a.coef*100):''):pfAttr(pfNb(a[k],4))}" placeholder="${ph}" onchange="pfChifSaisir(${a.id},'${k}',this.value)">`;
 let section=null;
 const lignes=vis.map(a=>{const c=a.calcul||{};let h='';
  if(a.section!==section){section=a.section;h+=`<tr class="pf-sec"><td colspan="11">${esc(section||'Sans section')}</td></tr>`}
  return h+`<tr data-art="${a.id}" class="${c.total==null?'pf-incomplet':''}">
   <td class="muted nowrap">${esc(a.numero||'')}</td>
   <td class="pf-des"><div>${esc(a.designation)}</div><span class="pf-fam">${esc(a.famille)}</span>${a.origine!=='dpgf'?` <span class="badge gray">${a.origine==='saisie'?'ajouté':esc(a.origine)}</span>`:''}</td>
   <td class="center">${esc(a.unite||'')}</td>
   <td class="right muted">${a.qte_dce==null?'—':pfNb(a.qte_dce)}</td>
   <td>${champ(a,'qte_sie',a.qte_dce==null?'à métrer':pfNb(a.qte_dce))}</td><td data-c="ecart">${pfChifEcart(c)}</td>
   <td>${champ(a,'heures','0')}</td>
   <td>${champ(a,'prix_fournisseur','€')}</td>
   <td>${champ(a,'coef',pfNb(p.coef*100),'xs')}</td>
   <td class="right nowrap" data-c="pu">${c.pu_vente==null?`<span class="muted" title="Manque : ${pfAttr((c.manque||[]).join(', '))}">—</span>`:pfEur(c.pu_vente)}</td>
   <td class="right nowrap"><b data-c="total">${c.total==null?'—':pfEur(c.total)}</b> <button class="btn sm ghost pf-ico" title="Supprimer l’article" onclick="pfChifSupprimer(${a.id})">✕</button></td></tr>`}).join('');
 setTimeout(()=>pfChifMajTotaux(id));
 return tete+onglets+pfCarte('Paramètres de prix','Laissez vide pour reprendre les valeurs de Paramètres. Un coefficient saisi sur une ligne prime sur celui du dossier.','',`<div class="card-body">${reglages}</div>`)
  +pfCarte(`Articles du lot (${arts.length})`,'Qté SIE vide = quantité du DCE. Heures = main-d’œuvre par unité. Le prix fournisseur viendra des devis (étape Prix fournisseurs) ou se saisit ici.','',
   `${barre}<div class="table-wrap pf-chif"><table class="pf-table"><thead><tr><th>N°</th><th>Désignation</th><th>U</th><th class="right">Qté DCE</th><th>Qté SIE</th><th></th><th>Heures / u</th><th>Prix fourn. HT</th><th>Coef %</th><th class="right">PU vente HT</th><th class="right">Total HT</th></tr></thead><tbody>${lignes||'<tr><td colspan="11" class="muted">Aucun article ne correspond au filtre.</td></tr>'}</tbody></table></div>`);
}
PF_VUES.metres=pfChiffrageV2;

// Paramètres › Entreprise : coefficient et taux horaire par défaut (enregistrés sur le serveur)
let pfParamChif=null;
function pfParamChiffrage(){
 if(!pfParamChif){pfParamChif={};sieJson('/api/parametres/chiffrage').then(r=>{pfParamChif=r;render()}).catch(()=>{})}
 const p=pfParamChif||{};
 return pfCarte('Chiffrage : valeurs par défaut','Reprises dans chaque dossier, où elles restent modifiables, puis article par article.','',`<div class="card-body pf-grid3">
  <label class="pf-f"><span>Coefficient sur le prix fournisseur</span><div class="pf-unite"><input class="field" inputmode="decimal" data-k="pchif-coef" value="${p.coef!=null?pfNb(p.coef*100):''}" onchange="pfParamChifEnr('coef',this.value)"><span>%</span></div></label>
  <label class="pf-f"><span>Taux horaire de main-d’œuvre</span><div class="pf-unite"><input class="field" inputmode="decimal" data-k="pchif-taux" value="${p.taux_horaire!=null?pfNb(p.taux_horaire):''}" placeholder="à saisir" onchange="pfParamChifEnr('taux_horaire',this.value)"><span>€/h</span></div></label>
  <p class="pf-note" style="grid-column:1/-1">PU de vente = prix fournisseur × (1 + coefficient) + heures × taux horaire. Ces montants restent sur le serveur SIE et ne sont jamais envoyés à l’IA.</p></div>`);
}
async function pfParamChifEnr(k,brut){
 let v=String(brut).trim();v=v===''?null:Number(v.replace(',','.'));if(k==='coef'&&v!=null)v=v/100;
 try{pfParamChif=await sieJson('/api/parametres/chiffrage',{method:'PUT',headers:{'Content-Type':'application/json'},body:JSON.stringify({[k]:v})});pfChif.charge={};toast('Paramètre enregistré.');render()}
 catch(e){alert(e.message)}
}
