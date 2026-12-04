/* Dossier & dépôt : pièces produites par l'outil (DPGF, cadre de réponse, mémoire, planning) réunies avec les pièces
   importées, contrôle final et export du dossier à déposer. Le dépôt sur la plateforme de l'acheteur reste humain. */

const pfDos={donnees:{},charge:{}};
const PF_TYPES_PIECE={dpgf:'DPGF remplie',cadre:'Cadre de réponse rempli',memoire:'Mémoire technique',planning:'Planning'};
function pfDosCharger(id,force){
 if(pfDos.charge[id]&&!force)return;pfDos.charge[id]=true;
 sieJson('/api/dossier/'+encodeURIComponent(id)+'/pieces').then(r=>{pfDos.donnees[id]=r;if(state.view==='final')render()}).catch(e=>{pfDos.donnees[id]={erreur:e.message};render()});
}
function pfDosCarte(id){
 pfDosCharger(id);const d=pfDos.donnees[id];
 if(!d)return pfCarte('Pièces produites par l’outil','','','<div class="card-body"><p class="muted">Lecture…</p></div>');
 if(d.erreur)return pfCarte('Pièces produites par l’outil','','',`<div class="card-body"><p class="pf-warn">${esc(d.erreur)}</p></div>`);
 const p=d.pieces,pretes=p.filter(x=>x.pret).length;
 const lignes=p.map(x=>`<tr><td><b>${PF_TYPES_PIECE[x.type]||x.type}</b>${x.lot?` <span class="muted">lot ${esc(x.lot)}</span>`:''}<div class="small muted">${esc(x.nom)}</div></td>
  <td><span class="badge ${x.pret?'green':'amber'}">${x.pret?'Prête':'À revoir'}</span><div class="small">${esc(x.detail)}</div></td>
  <td class="right nowrap">${x.url?`<a class="btn sm" href="${x.url}">↓</a>`:''} <button class="btn sm ghost" onclick="go('${x.etape}')">Ouvrir l’étape</button></td></tr>`).join('');
 // une pièce importée du même type qu'une pièce produite partirait deux fois
 const motifs={dpgf:/dpgf|\bdqe\b|\bbpu\b/i,cadre:/cadre de r[ée]ponse|\bcrt\b/i,memoire:/m[ée]moire technique/i,planning:/planning/i};
 const imp=(sieFiles()||[]).filter(f=>['reponse','memoire','autre'].includes(f.category)&&!/annexe/i.test(f.filename));
 const doublons=[...new Set(p.map(x=>x.type))].map(t=>[t,imp.filter(f=>motifs[t]&&motifs[t].test(f.filename))]).filter(([,l])=>l.length);
 const alerte=doublons.length?`<div class="card-body" style="padding-top:0"><p class="pf-warn">Doublon possible : ${doublons.map(([t,l])=>`${PF_TYPES_PIECE[t]} produite par l’outil <b>et</b> importée (${l.map(f=>esc(f.filename)).join(', ')})`).join(' ; ')}. Supprimez la version à ne pas déposer.</p></div>`:'';
 return pfCarte(`Pièces produites par l’outil (${pretes}/${p.length} prêtes)`,'Générées à jour à chaque export et placées dans le dossier à déposer : inutile de les télécharger puis de les réimporter. « Prête » = complète et validée à son étape.',
  `<button class="btn sm ghost" onclick="pfDosCharger('${id}',true)">↻ Actualiser</button>`,
  p.length?`<div class="table-wrap"><table class="pf-table"><tbody>${lignes}</tbody></table></div>${alerte}`:pfVide('Aucune pièce produite : cochez les lots retenus dans la fiche, puis chiffrez, rédigez et planifiez.'));
}
const pfDossierBase=pfDossier;
function pfDossierV2(){
 const id=sieCurrentId();if(!id)return pfVide('Choisissez une consultation.');
 let h=pfDossierBase();
 const i=h.indexOf('<section class="card">');
 h=i>=0?h.slice(0,i)+pfDosCarte(id)+h.slice(i):h+pfDosCarte(id);
 return h.replace('↓ Exporter le dossier (ZIP)','↓ Exporter le dossier à déposer (ZIP)')
  .replace('Pièces du dossier de réponse</h3>','Pièces importées (candidature, signatures, annexes)</h3>')
  .replace(/L’export ZIP contient[^<]*/,'L’export ZIP contient le dossier à déposer (pièces produites + pièces importées), le rapport de contrôle et les validations. Le DCE et les devis fournisseurs n’y sont pas recopiés.');
}
PF_VUES.final=pfDossierV2;
sieExportZip=async function(){try{await siePersist();location.href='/api/export/'+encodeURIComponent(sieCurrentId())+'/dossier.zip';toast('Préparation du dossier à déposer : les pièces sont générées à jour.')}catch(e){alert(e.message)}};
const pfDosGo=go;go=function(v){if(v==='final')pfDos.charge={};pfDosGo(v)};
