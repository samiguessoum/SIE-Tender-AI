/* DPGF de l'acheteur : quantités et PU de vente repris du chiffrage par défaut, modifiables poste par poste
   (négociation, prix selon quantité). L'outil remplit une copie du classeur de l'acheteur. Chargé après prix.js. */

const pfDp={filtre:'',q:''};
function pfDpRecharger(){const st=sieDA();if(st.docId)sieJson('/api/dpgf/'+encodeURIComponent(sieCurrentId())+'/'+st.docId).then(v=>{st.vue=v;if(state.view==='dpgf')render()}).catch(e=>{st.erreur=e.message;render()})}
function pfDpRetour(ligne,champ){sieDpgfEnvoyer([{ligne,[champ]:null}])}
function pfDpgfV2(){
 const id=sieCurrentId();if(!id)return pfVide('Choisissez une consultation.');
 pfChifCharger(id);
 const st=sieDA(),c0=pfChif.donnees[id];
 const tete=pfTete('DPGF de l’acheteur','Seul fichier de prix remis avec l’offre. Chaque poste reprend la quantité et le PU de vente du chiffrage ; SIE peut forcer un prix ou une quantité ligne par ligne (négociation). L’outil remplit une copie du classeur de l’acheteur, formules et totaux compris.',
  `<button class="btn" onclick="go('metres')">← Chiffrage & métrés</button>`);
 if(!c0)return tete+pfCarte('Chargement…','','','<div class="card-body"><p class="muted">Lecture du chiffrage…</p></div>');
 if(!st.fichiers&&!st.chargement){
  // DPGF du lot affiché au chiffrage : celle d'où viennent ses articles
  const lot=pfChif.lot[id]??'',arts=((c0&&c0.articles)||[]).filter(a=>(a.lot||'')===lot&&a.source_doc);
  const freq={};arts.forEach(a=>freq[a.source_doc]=(freq[a.source_doc]||0)+1);
  const doc=Object.keys(freq).sort((a,b)=>freq[b]-freq[a])[0];sieDpgfCharger(doc);
 }
 else if(st.fichiers&&!st._frais&&!st.chargement){st._frais=true;pfDpRecharger()}
 if(st.chargement||!st.fichiers)return tete+pfCarte('Chargement…','','','<div class="card-body"><p class="muted">Lecture de la DPGF…</p></div>');
 if(!st.fichiers.length)return tete+pfCarte('Aucune DPGF','','',pfVide('Aucun classeur de prix (.xlsx / .xlsm) de l’acheteur dans le DCE de cette consultation.'));
 const v=st.vue;if(!v)return tete+pfCarte('DPGF illisible','','',`<div class="card-body"><p class="pf-warn">${esc(st.erreur||'Chargement…')}</p></div>`);
 const choix=`<select class="field" onchange="sieDA()._frais=true;sieDpgfCharger(this.value)">${st.fichiers.map(f=>`<option value="${f.id}" ${f.id===st.docId?'selected':''}>${f.lot?'Lot '+esc(String(f.lot).replace('ML','macro-lot ')):''} — ${esc(f.filename)}</option>`).join('')}</select>`;
 const c=v.controles,sz=v.saisies,ch=v.chiffrage||{},man=v.manuel||{},lignes=v.structure.lignes;
 const postes=lignes.filter(l=>l.type==='poste');
 const nMan=postes.filter(l=>man[l.row]&&(man[l.row].pu!=null||man[l.row].qte!=null)).length;
 const sansArt=postes.filter(l=>!ch[l.row]).length;
 const kpis=`<div class="pf-dem-kpis"><div class="pf-chif-kpi"><span>Postes complets</span><b>${c.postes_complets} / ${c.postes}</b></div><div class="pf-chif-kpi"><span>Total HT de la DPGF</span><b>${pfEur(c.total_general)}</b></div><div class="pf-chif-kpi"><span>Prix ou quantités forcés à la main</span><b>${nMan}</b></div><div class="pf-chif-kpi"><span>Postes sans prix</span><b>${c.sans_prix.length}</b></div></div>`;
 const n=x=>String(x||'').normalize('NFD').replace(/[̀-ͯ]/g,'').toLowerCase(),mots=n(pfDp.q).split(/\s+/).filter(Boolean);
 const garde=l=>{if(!['poste','mention'].includes(l.type))return !mots.length&&!pfDp.filtre;
  if(mots.length&&!mots.every(m=>n(l.numero+' '+l.designation).includes(m)))return false;
  const s=sz[l.row]||{};return !pfDp.filtre||(pfDp.filtre==='sans'?(l.type==='poste'&&(s.pu==null||s.qte==null)):pfDp.filtre==='manuel'?!!man[l.row]:true)};
 const champ=(l,k)=>{const s=sz[l.row]||{},m=man[l.row]&&man[l.row][k]!=null,d=ch[l.row]&&ch[l.row][k];
  return `<div class="pf-dp-cell"><input class="field pf-cell ${m?'pf-dp-man':''}" inputmode="decimal" data-k="dp${l.row}${k}" value="${s[k]==null?'':pfNb(s[k],k==='pu'?2:3)}" placeholder="${l.type==='mention'?'—':'à saisir'}" onchange="sieDpgfSaisir(${l.row},'${k}',this.value)">
   ${m?`<button class="pf-lienbtn" title="Revenir à la valeur du chiffrage${d!=null?' ('+pfAttr(pfNb(d))+')':''}" onclick="pfDpRetour(${l.row},'${k}')">↺</button>`:''}</div>${m&&d!=null?`<div class="small muted">chiffrage : ${k==='pu'?pfEur(d):pfNb(d)}${k==='pu'&&s.pu!=null&&d?` (${s.pu>=d?'+':''}${pfNb((s.pu/d-1)*100,1)} %)`:''}</div>`:''}`};
 const corps=lignes.filter(garde).map(l=>{const r=l.row,s=sz[r]||{},a=ch[r];
  if(l.type==='titre')return `<tr class="pf-sec"><td>${esc(l.numero||'')}</td><td colspan="5">${esc(l.designation)}</td></tr>`;
  if(l.type==='texte')return `<tr><td></td><td colspan="5" class="small muted">${esc(l.designation)}</td></tr>`;
  if(['sous_total','rappel','total'].includes(l.type))return `<tr class="pf-dp-tot ${l.type==='total'?'fin':''}"><td></td><td colspan="4">${esc(l.designation)}</td><td class="right nowrap">${pfEur(c.totaux[r])}</td></tr>`;
  const manque=l.type==='poste'&&(s.qte==null||s.pu==null);
  const info=!a?'<span class="badge amber" title="Aucun article du chiffrage pour ce poste">hors chiffrage</span>':s.pu==null&&a.manque&&a.manque.length?`<span class="small muted">manque au chiffrage : ${esc(a.manque.join(', '))}</span>`:a.fournisseur?`<span class="small muted">${esc(a.fournisseur)}</span>`:'';
  return `<tr class="${manque?'pf-incomplet':''}"><td class="muted nowrap">${esc(l.numero||'')}</td><td class="pf-des"><div>${esc(l.designation)}${l.type==='mention'?` <span class="badge gray">${esc(l.unite)}</span>`:''}</div>${info}</td><td class="center">${esc(l.type==='mention'?'':l.unite||'')}</td>
   <td>${champ(l,'qte')}</td><td>${champ(l,'pu')}</td><td class="right nowrap"><b>${c.montants[r]==null?'—':pfEur(c.montants[r])}</b></td></tr>`}).join('');
 // articles du chiffrage absents de la DPGF (ajoutés par SIE ou repérés dans le CCTP)
 const lotDoc=v.lot!=null?String(v.lot):'';
 const hors=((c0&&c0.articles)||[]).filter(a=>!a.source_doc&&(a.lot||'')===(pfChif.lot[id]??lotDoc));
 const horsCarte=hors.length?pfCarte(`Articles du chiffrage hors DPGF (${hors.length})`,'Ajoutés par SIE ou repérés dans le CCTP : ils n’ont pas de ligne dans le classeur de l’acheteur. À intégrer dans le prix d’un poste existant, ou à signaler (variante, option).','',
  `<div class="table-wrap"><table class="pf-table"><tbody>${hors.map(a=>`<tr><td class="pf-des">${esc(a.designation)}</td><td class="right nowrap">${(a.calcul||{}).total==null?'<span class="muted">non chiffré</span>':pfEur(a.calcul.total)}</td></tr>`).join('')}</tbody></table></div>`):'';
 const barre=`<div class="pf-filtres"><input class="field" data-k="dp-q" placeholder="Rechercher un poste…" value="${pfAttr(pfDp.q)}" oninput="pfDp.q=this.value;render()">
  <select class="field" onchange="pfDp.filtre=this.value;render()">${[['','Toute la DPGF'],['sans','Postes incomplets'],['manuel','Valeurs forcées à la main']].map(([k,l])=>`<option value="${k}" ${pfDp.filtre===k?'selected':''}>${l}</option>`).join('')}</select>
  ${sansArt?`<span class="muted">${sansArt} poste(s) hors chiffrage</span>`:''}</div>`;
 return tete+kpis+pfCarte(esc(v.document.filename),`Les valeurs du chiffrage s’affichent par défaut ; une valeur saisie ici est forcée (fond jaune) et ↺ revient au chiffrage. Le fichier de l’acheteur n’est jamais modifié : l’outil en remplit une copie.`,
  `${st.fichiers.length>1?choix:''}<button class="btn primary" onclick="sieDpgfExporter()">↓ Télécharger la DPGF remplie</button>`,
  `${barre}<div class="table-wrap pf-chif"><table class="pf-table pf-dp"><thead><tr><th>N°</th><th>Désignation</th><th>U</th><th>Qté</th><th>PU HT</th><th class="right">Montant HT</th></tr></thead><tbody>${corps||'<tr><td colspan="6" class="muted">Aucun poste ne correspond.</td></tr>'}</tbody></table></div>`)+horsCarte;
}
PF_VUES.dpgf=pfDpgfV2;
const pfDpGo=go;go=function(v){if(v==='dpgf'){const st=sieDA();st._frais=false}pfDpGo(v)};
