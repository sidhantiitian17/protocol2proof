/* From the protocol to every output and back, one element at a time. All text is written with textContent. */
import {make} from './study-draft.js';
const $=id=>document.getElementById('draft-map-'+id);
let scope=null,elements=[],wired=false,run=0;
const url=extra=>'/api/study-draft/map?'+new URLSearchParams({study:scope.study,version:scope.version,...extra});
export const matching=(list,text,limit=30)=>{const words=text.toLowerCase().split(/\s+/).filter(Boolean);return words.length?list.filter(e=>{const all=`${e.kind} ${e.id} ${e.label}`.toLowerCase();return words.every(w=>all.includes(w))}).slice(0,limit):[]};
export const countText=g=>`${g.kind} (${g.total})`;
export function setMapScope(next){
 scope=next;elements=[];run++;if(!wired){wired=true;$('panel').addEventListener('toggle',load);$('find').addEventListener('input',list)}
 $('find').value='';$('found').replaceChildren();$('view').replaceChildren();if($('panel').open)load();
}
async function read(extra){const r=await fetch(url(extra)),body=await r.json().catch(()=>({}));if(!r.ok)throw Error(typeof body.detail==='string'?body.detail:'The map could not be read.');return body}
async function load(){
 if(!$('panel').open||elements.length)return;const mine=++run;
 try{const got=await read({});if(mine!==run)return;elements=got.elements;const first=elements.find(e=>e.kind==='Endpoint')??elements.find(e=>e.kind==='Activity');if(first)await show(first.id)}
 catch(e){if(mine===run)$('view').replaceChildren(make('p',e.message))}
}
function list(){
 const text=$('find').value,found=matching(elements,text);
 $('found').replaceChildren(...found.map(e=>{const li=make('li'),b=make('button',e.label,{type:'button'});b.append(make('small',`${e.kind} · ${e.id.slice(e.kind.length+1)}`.slice(0,90)));b.addEventListener('click',()=>show(e.id));li.append(b);return li}));
 if(text.trim()&&!found.length)$('found').append(make('li','Nothing matches.'));
}
function column(title,groups,none){
 const col=make('div',null,{class:'map-col'});col.append(make('h4',title));if(!groups.length)col.append(make('p',none,{class:'hint'}));
 for(const g of groups){const d=make('details',null,g===groups[0]?{open:''}:{});d.append(make('summary',countText(g)));
  for(const n of g.nodes){const b=make('button',n.label,{type:'button',class:'map-node'});if(n.detail)b.append(make('small',n.detail));b.addEventListener('click',()=>show(n.id));d.append(b)}
  if(g.total>g.nodes.length)d.append(make('p',`and ${g.total-g.nodes.length} more. The lineage file in the download lists all.`,{class:'mini'}));col.append(d)}
 return col;
}
async function show(id){
 const mine=++run;
 try{const got=await read({element:id});if(mine!==run)return;const here=make('div',null,{class:'map-col map-here'});here.append(make('h4','Selected'),make('strong',got.focus.label),make('small',[got.focus.kind,got.focus.detail].filter(Boolean).join(' · ')));
  $('view').replaceChildren(column('Comes from',got.from,'This is where the protocol starts.'),here,column('Leads to',got.to,'Nothing follows from this.'));$('found').replaceChildren();$('find').value='';
 }catch(e){if(mine===run)$('view').replaceChildren(make('p',e.message))}
}
