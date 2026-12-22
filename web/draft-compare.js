/* Two studies side by side: what is shared and what differs. */
import {make} from './study-draft.js';
const $=id=>document.getElementById('draft-'+id);
let scope=null,wired=false,run=0;
export const shareText=p=>{const all=p.shared.length+p.left.length+p.right.length;return all?`${p.shared.length} of ${all} shared`:'None in either'};
export function setCompareScope(next){scope=next;run++;$('compare-body').replaceChildren();if(!wired){wired=true;$('other').addEventListener('change',load)}}
async function load(){
 const mine=++run,box=$('compare-body'),[other,other_version]=$('other').value.split('|');box.replaceChildren();if(!other)return;box.append(make('p','Comparing…',{class:'mini'}));
 try{const r=await fetch('/api/study-draft/compare?'+new URLSearchParams({...scope,other,other_version})),d=await r.json();if(mine!==run)return;if(!r.ok)throw Error(d.detail??'HTTP '+r.status);show(box,d,other)}catch(e){if(mine===run)box.replaceChildren(make('p',e.message,{class:'mini'}))}
}
function show(box,d,other){
 const sizes=make('table'),head=make('tr');head.append(...['',scope.study,other].map(t=>make('th',t,{scope:'col'})));sizes.append(head,...d.sizes.map(s=>{const tr=make('tr');tr.append(make('th',s.part,{scope:'row'}),make('td',String(s.left)),make('td',String(s.right)));return tr}));const wrap=make('div',null,{class:'draft-grid'});wrap.append(sizes);
 box.replaceChildren(wrap,...d.parts.map(p=>{const x=make('details');x.append(make('summary',`${p.part}: ${shareText(p)}`));for(const [t,rows] of [['In both',p.shared],['Only in '+scope.study,p.left],['Only in '+other,p.right]])if(rows.length){const ul=make('ul');ul.append(...rows.slice(0,40).map(r=>make('li',r)));if(rows.length>40)ul.append(make('li',`and ${rows.length-40} more`));x.append(make('h4',`${t} (${rows.length})`),ul)}return x}),make('p','Shared means the same library item, not the same clinical use.',{class:'hint'}));
}
